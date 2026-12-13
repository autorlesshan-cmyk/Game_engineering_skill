using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Text;
using UnityEngine;

/// <summary>全案例共用的仿真时钟（秒）。与 Time.time 同步推进，方便事件与采样对齐。</summary>
public static class CaseClock
{
    public static float Time;
}

/// <summary>
/// 案例运行器：一块楼板、15 个房间、8 只怪 + 1 个目标替身，跑固定时长，
/// 每帧做独立校验（穿墙/物理重叠/门洞穿越/房间），每 0.1s 采样，
/// 结束时把 run-raw.json 写到 -caseout 参数指定的目录。
///
/// 校验口径**独立于移动逻辑**：
///   - 穿墙：用白盒盒体做解析圆-矩形穿透深度（与移动用的网格不是同一份代码路径）；
///   - 物理：Physics.OverlapCapsuleNonAlloc 直接查Unity碰撞体；
///   - 窗：跨窗洞也算违规（白盒 22 条接口里 6 条窗必须 block）。
/// </summary>
[DefaultExecutionOrder(100)]
public sealed class ApartmentRun : MonoBehaviour
{
    public ApartmentSpatial Space;
    public PlayerProxy Player;
    public readonly List<ApartmentAgent> Agents = new List<ApartmentAgent>();

    // ---- 输出 ----
    string _outDir;
    readonly List<string> _events = new List<string>();
    readonly List<float> _fpsPerSecond = new List<float>();
    readonly List<float> _sampleTimes = new List<float>();
    readonly List<float[]> _sampleAgents = new List<float[]>();
    readonly List<float[]> _samplePlayer = new List<float[]>();

    // ---- 帧统计 ----
    int _frames;
    int _warmup;
    float _maxFrameMs;
    int _secondFrames;
    float _secondTime;
    float _startRealtime;
    bool _finished;

    // ---- 校验统计 ----
    int _wallPenetrationFrames, _physicsOverlapFrames, _windowCrossings, _nanFrames;
    float _maxPenetration;
    readonly Dictionary<string, int> _monsterDoor = new Dictionary<string, int>();
    readonly Dictionary<string, int> _playerDoor = new Dictionary<string, int>();
    readonly Dictionary<string, int> _monsterRoom = new Dictionary<string, int>();
    readonly Dictionary<string, int> _playerRoom = new Dictionary<string, int>();
    readonly List<string> _distinctMonsterDoors = new List<string>();

    Vector2[] _prevMmAgents;
    Vector2 _prevMmPlayer;
    string[] _lastRoomAgents;
    string _lastRoomPlayer;

    // 玩家卡住检测（与怪物同一口径：有移动意图但 1s 内位移 < 6cm）
    float _playerProgressTime;
    Vector2 _playerProgressPos;
    bool _playerStuckActive;
    int _playerStuckEvents;
    float _playerStuckSeconds;

    readonly Collider[] _capsuleHits = new Collider[12];
    float _sampleAcc;
    const float SampleDt = 0.1f;
    const float AgentRadiusCheck = 0.30f;

    // ------------------------------------------------------------ 启动

    void Start()
    {
        DurationOverride = ParseFloatArg("-caseduration", -1f);
        Application.targetFrameRate = CaseConfig.TargetFrameRate;
        QualitySettings.vSyncCount = 0;
        Application.runInBackground = true;

        _outDir = ParseOutDir();
        Directory.CreateDirectory(_outDir);

        Space = new ApartmentSpatial
        {
            NavRadius = CaseConfig.NavRadiusMm / 1000f,
            NavMargin = CaseConfig.WallMarginMm / 1000f,
        };
        Space.BuildGeometry(transform);
        Space.LoadInterfaces();
        Space.LoadRooms();
        Space.BuildNav(CaseConfig.NavCellMm / 1000f);

        var playerGo = new GameObject("PlayerProxy");
        playerGo.transform.SetParent(transform, false);
        Player = playerGo.AddComponent<PlayerProxy>();
        Player.Init(Space);

        for (int i = 0; i < CaseConfig.MonsterCount; i++)
        {
            var go = new GameObject("Monster_" + CaseConfig.Monsters.Id[i]);
            go.transform.SetParent(transform, false);
            var a = go.AddComponent<ApartmentAgent>();
            a.Init(Space, Player, this, i);
            Agents.Add(a);
        }
        Physics.SyncTransforms();

        _prevMmAgents = new Vector2[Agents.Count];
        _lastRoomAgents = new string[Agents.Count];
        for (int i = 0; i < Agents.Count; i++)
        {
            _prevMmAgents[i] = Agents[i].PosMm();
            _lastRoomAgents[i] = Space.RoomAt(Agents[i].Pos.x, Agents[i].Pos.y);
        }
        _prevMmPlayer = Player.PosMm();
        _lastRoomPlayer = Space.RoomAt(Player.Pos.x, Player.Pos.y);

        _playerProgressPos = Player.Pos;
        _playerProgressTime = 0f;
        _startRealtime = Time.realtimeSinceStartup;
        CaseClock.Time = 0f;

        Debug.Log(string.Format(
            "[CASE] start case={0} v{1} unity={2} monsters={3} duration={4}s out={5}",
            CaseConfig.CaseId, CaseConfig.Version, Application.unityVersion,
            Agents.Count, CaseConfig.DurationSeconds, _outDir));
        Debug.Log(string.Format(
            "[CASE] nav grid={0}x{1} cell={2}mm walkable={3} boxes={4} colliders={5} interfaces={6}",
            Space.Nav.NX, Space.Nav.NZ, CaseConfig.NavCellMm, Space.Nav.WalkableCount,
            Space.BuiltBoxes, Space.ColliderCount, Space.Doors.Count));
    }

    static float DurationOverride = -1f;

    static string ParseOutDir()
    {
        var args = Environment.GetCommandLineArgs();
        for (int i = 0; i < args.Length - 1; i++)
            if (args[i] == "-caseout") return args[i + 1];
        return Path.Combine(Application.persistentDataPath, "case-monster-apartment");
    }

    // ------------------------------------------------------------ 每帧

    void Update()
    {
        if (_finished) return;
        float dt = Time.deltaTime;
        if (dt <= 0f) return;

        CaseClock.Time += dt;
        _warmup++;
        if (_warmup > 8)
        {
            _frames++;
            float ms = dt * 1000f;
            if (ms > _maxFrameMs) _maxFrameMs = ms;
        }
        _secondFrames++;
        _secondTime += dt;
        if (_secondTime >= 1f)
        {
            _fpsPerSecond.Add(_secondFrames / _secondTime);
            _secondFrames = 0;
            _secondTime = 0f;
        }

        for (int i = 0; i < Agents.Count; i++) ValidateAgent(i, Agents[i], dt);
        ValidatePlayer(dt);

        _sampleAcc += dt;
        while (_sampleAcc >= SampleDt)
        {
            _sampleAcc -= SampleDt;
            RecordSample();
        }

        if (CaseClock.Time >= ActiveDuration) Finish(false);
        else if (Time.realtimeSinceStartup - _startRealtime > ActiveDuration * 2f + 120f) Finish(true);
    }

    void ValidateAgent(int index, ApartmentAgent a, float dt)
    {
        Vector2 p = a.Pos;
        if (IsBad(p.x) || IsBad(p.y))
        {
            _nanFrames++;
            a.MarkNan();
            return;
        }

        float depth = Space.MaxPenetration(p.x, p.y, AgentRadiusCheck);
        if (depth > 0.005f)
        {
            a.MarkPenetration(depth);
            _wallPenetrationFrames++;
            if (depth > _maxPenetration) _maxPenetration = depth;
        }

        Vector3 p0 = new Vector3(p.x, 0.31f, p.y);
        Vector3 p1 = new Vector3(p.x, 1.49f, p.y);
        int n = Physics.OverlapCapsuleNonAlloc(p0, p1, AgentRadiusCheck, _capsuleHits, ~0, QueryTriggerInteraction.Ignore);
        bool overlap = false;
        for (int k = 0; k < n; k++)
        {
            var c = _capsuleHits[k];
            if (c == null) continue;
            if (c.name.StartsWith("FLOOR_", StringComparison.Ordinal)) continue;
            overlap = true;
            break;
        }
        if (overlap) { a.MarkPhysicsOverlap(); _physicsOverlapFrames++; }

        Vector2 curMm = a.PosMm();
        var door = Space.Crossing(_prevMmAgents[index], curMm);
        if (door != null)
        {
            a.CountDoor(door.Id);
            int cnt;
            _monsterDoor.TryGetValue(door.Id, out cnt);
            _monsterDoor[door.Id] = cnt + 1;
            if (!_distinctMonsterDoors.Contains(door.Id)) _distinctMonsterDoors.Add(door.Id);
            Emit(CaseClock.Time, a.AgentId, "door", door.Id + " " + door.SpaceA + "<->" + door.SpaceB);
        }
        var win = Space.CrossingWindow(_prevMmAgents[index], curMm);
        if (win != null)
        {
            _windowCrossings++;
            Emit(CaseClock.Time, a.AgentId, "window_violation", win.Id);
        }
        _prevMmAgents[index] = curMm;

        string room = Space.RoomAt(p.x, p.y);
        if (!string.Equals(room, _lastRoomAgents[index]))
        {
            if (!string.IsNullOrEmpty(room))
            {
                a.CountRoom(room);
                int cnt;
                _monsterRoom.TryGetValue(room, out cnt);
                _monsterRoom[room] = cnt + 1;
                Emit(CaseClock.Time, a.AgentId, "room_enter", room);
            }
            _lastRoomAgents[index] = room;
        }
    }

    void ValidatePlayer(float dt)
    {
        Vector2 p = Player.Pos;
        if (IsBad(p.x) || IsBad(p.y)) return;

        float depth = Space.MaxPenetration(p.x, p.y, AgentRadiusCheck);
        if (depth > 0.005f)
        {
            _wallPenetrationFrames++;
            if (depth > _maxPenetration) _maxPenetration = depth;
            Emit(CaseClock.Time, "PLAYER", "player_wall", string.Format("depth={0:0.000}m", depth));
        }

        Vector2 curMm = Player.PosMm();
        var door = Space.Crossing(_prevMmPlayer, curMm);
        if (door != null)
        {
            int cnt;
            _playerDoor.TryGetValue(door.Id, out cnt);
            _playerDoor[door.Id] = cnt + 1;
            Emit(CaseClock.Time, "PLAYER", "door", door.Id);
        }
        var win = Space.CrossingWindow(_prevMmPlayer, curMm);
        if (win != null)
        {
            _windowCrossings++;
            Emit(CaseClock.Time, "PLAYER", "window_violation", win.Id);
        }
        _prevMmPlayer = curMm;

        string room = Space.RoomAt(p.x, p.y);
        if (!string.Equals(room, _lastRoomPlayer))
        {
            if (!string.IsNullOrEmpty(room))
            {
                int cnt;
                _playerRoom.TryGetValue(room, out cnt);
                _playerRoom[room] = cnt + 1;
                Emit(CaseClock.Time, "PLAYER", "room_enter", room);
            }
            _lastRoomPlayer = room;
        }

        // 玩家卡住：路线未走完且有移动意图时，1s 内位移 < 6cm
        bool wants = !Player.RouteDone;
        if (wants)
        {
            float moved = Vector2.Distance(p, _playerProgressPos);
            if (moved > 0.06f)
            {
                _playerProgressPos = p;
                _playerProgressTime = CaseClock.Time;
                _playerStuckActive = false;
            }
            else if (CaseClock.Time - _playerProgressTime > 1.0f)
            {
                if (!_playerStuckActive)
                {
                    _playerStuckEvents++;
                    _playerStuckActive = true;
                    Emit(CaseClock.Time, "PLAYER", "stuck", "no progress");
                }
                _playerStuckSeconds += dt;
                _playerProgressTime = CaseClock.Time;
            }
        }
        else
        {
            _playerProgressPos = p;
            _playerProgressTime = CaseClock.Time;
        }
    }

    static float ActiveDuration
    {
        get { return DurationOverride > 0f ? DurationOverride : CaseConfig.DurationSeconds; }
    }

    static float ParseFloatArg(string name, float fallback)
    {
        var args = Environment.GetCommandLineArgs();
        for (int i = 0; i < args.Length - 1; i++)
            if (args[i] == name) { float v; if (float.TryParse(args[i + 1], NumberStyles.Float, CultureInfo.InvariantCulture, out v)) return v; }
        return fallback;
    }

    static bool IsBad(float v) { return float.IsNaN(v) || float.IsInfinity(v); }

    void RecordSample()
    {
        _sampleTimes.Add(CaseClock.Time);
        var arr = new float[Agents.Count * 2];
        for (int i = 0; i < Agents.Count; i++)
        {
            var mm = Agents[i].PosMm();
            arr[i * 2] = Mathf.Round(mm.x);
            arr[i * 2 + 1] = Mathf.Round(mm.y);
        }
        _sampleAgents.Add(arr);
        var pm = Player.PosMm();
        _samplePlayer.Add(new[] { Mathf.Round(pm.x), Mathf.Round(pm.y) });
    }

    // ------------------------------------------------------------ 事件

    public void Emit(float t, string agent, string type, string detail)
    {
        if (_events.Count >= 8000) return;
        _events.Add("{\"t\":" + N(t) + ",\"agent\":" + S(agent) + ",\"type\":" + S(type) +
                    ",\"detail\":" + S(detail) + "}");
    }

    // ------------------------------------------------------------ 收尾

    void Finish(bool timeout)
    {
        _finished = true;
        float sim = CaseClock.Time;
        int frames = _frames;
        float fpsAvg = sim > 0f ? frames / sim : 0f;
        float fpsMin = 0f;
        for (int i = 0; i < _fpsPerSecond.Count; i++)
            if (i == 0 || _fpsPerSecond[i] < fpsMin) fpsMin = _fpsPerSecond[i];

        try
        {
            WriteRaw(sim, frames, fpsAvg, fpsMin, timeout);
        }
        catch (Exception e)
        {
            Debug.LogError("[CASE] write metrics failed: " + e);
        }

        int totalCasts = 0, totalHits = 0, totalStuck = 0;
        for (int i = 0; i < Agents.Count; i++)
        {
            totalCasts += Agents[i].CastCount;
            totalHits += Agents[i].HitCount;
            totalStuck += Agents[i].StuckEvents;
        }
        Debug.Log(string.Format(
            "[CASE] SUMMARY sim={0:0.00}s frames={1} fpsAvg={2:0.0} fpsMin1s={3:0.0} maxFrameMs={4:0.0}",
            sim, frames, fpsAvg, fpsMin, _maxFrameMs));
        Debug.Log(string.Format(
            "[CASE] CHECK wallPenetrationFrames={0} physicsOverlapFrames={1} windowCrossings={2} maxDepth={3:0.000}m stuckEvents={4} distinctDoorsByMonsters={5}",
            _wallPenetrationFrames, _physicsOverlapFrames, _windowCrossings, _maxPenetration,
            totalStuck, _distinctMonsterDoors.Count));
        Debug.Log(string.Format("[CASE] CHECK casts={0} hits={1} playerRouteDone={2} waypoints={3}",
            totalCasts, totalHits, Player.RouteDone, Player.WaypointsReached));
        Debug.Log("[CASE] quit");
        Application.Quit(0);
    }

    // ------------------------------------------------------------ JSON

    void WriteRaw(float sim, int frames, float fpsAvg, float fpsMin, bool timeout)
    {
        var sb = new StringBuilder(1 << 20);
        sb.Append('{');
        Field(sb, "case", S(CaseConfig.CaseId), false);
        Field(sb, "version", S(CaseConfig.Version), true);
        Field(sb, "unity", S(Application.unityVersion), true);
        Field(sb, "platform", S(Application.platform.ToString()), true);
        Field(sb, "started_utc", S(DateTime.UtcNow.ToString("yyyy-MM-ddTHH:mm:ssZ")), true);
        Field(sb, "out_dir", S(_outDir), true);
        Field(sb, "duration_target", N(CaseConfig.DurationSeconds), true);
        Field(sb, "sim_seconds", N(sim), true);
        Field(sb, "frames", frames.ToString(CultureInfo.InvariantCulture), true);
        Field(sb, "fps_avg", N(fpsAvg), true);
        Field(sb, "fps_min_1s", N(fpsMin), true);
        Field(sb, "max_frame_ms", N(_maxFrameMs), true);
        Field(sb, "target_frame_rate", CaseConfig.TargetFrameRate.ToString(CultureInfo.InvariantCulture), true);
        Field(sb, "timeout", timeout ? "true" : "false", true);

        // fps 序列
        sb.Append(",\"fps_per_second\":[");
        for (int i = 0; i < _fpsPerSecond.Count; i++)
        {
            if (i > 0) sb.Append(',');
            sb.Append(N(_fpsPerSecond[i]));
        }
        sb.Append(']');

        Field(sb, "nav_cell_mm", N(CaseConfig.NavCellMm), true);
        Field(sb, "nav_radius_mm", N(CaseConfig.NavRadiusMm), true);
        Field(sb, "nav_wall_margin_mm", N(CaseConfig.WallMarginMm), true);
        Field(sb, "nav_grid", "[" + Space.Nav.NX + "," + Space.Nav.NZ + "]", true);
        Field(sb, "nav_walkable_cells", Space.Nav.WalkableCount.ToString(CultureInfo.InvariantCulture), true);
        Field(sb, "boxes_built", Space.BuiltBoxes.ToString(CultureInfo.InvariantCulture), true);
        Field(sb, "colliders", Space.ColliderCount.ToString(CultureInfo.InvariantCulture), true);
        Field(sb, "monster_count", Agents.Count.ToString(CultureInfo.InvariantCulture), true);

        int totalCasts = 0, totalHits = 0, totalMiss = 0, totalStuck = 0;
        float totalStuckSec = 0f, totalPath = 0f;
        for (int i = 0; i < Agents.Count; i++)
        {
            totalCasts += Agents[i].CastCount;
            totalHits += Agents[i].HitCount;
            totalMiss += Agents[i].MissCount;
            totalStuck += Agents[i].StuckEvents;
            totalStuckSec += Agents[i].StuckSeconds;
            totalPath += Agents[i].PathMeters;
        }
        Field(sb, "totals", "{\"casts\":" + totalCasts + ",\"hits\":" + totalHits +
              ",\"misses\":" + totalMiss + ",\"stuck_events\":" + totalStuck +
              ",\"stuck_seconds\":" + N(totalStuckSec) + ",\"monster_path_m\":" + N(totalPath) + "}", true);

        // 墙校验
        sb.Append(",\"wall_check\":{");
        sb.Append("\"penetration_frames\":").Append(_wallPenetrationFrames);
        sb.Append(",\"physics_overlap_frames\":").Append(_physicsOverlapFrames);
        sb.Append(",\"window_crossings\":").Append(_windowCrossings);
        sb.Append(",\"nan_frames\":").Append(_nanFrames);
        sb.Append(",\"max_depth_m\":").Append(N(_maxPenetration));
        sb.Append(",\"agents\":[");
        for (int i = 0; i < Agents.Count; i++)
        {
            if (i > 0) sb.Append(',');
            var a = Agents[i];
            sb.Append("{\"id\":").Append(S(a.AgentId))
              .Append(",\"penetration_frames\":").Append(a.PenetrationFrames)
              .Append(",\"physics_overlap_frames\":").Append(a.PhysicsOverlapFrames)
              .Append(",\"max_depth_m\":").Append(N(a.MaxPenetration))
              .Append(",\"nan_frames\":").Append(a.NanFrames)
              .Append('}');
        }
        sb.Append("]}");

        // 卡住
        sb.Append(",\"stuck\":[");
        for (int i = 0; i < Agents.Count; i++)
        {
            if (i > 0) sb.Append(',');
            sb.Append("{\"id\":").Append(S(Agents[i].AgentId))
              .Append(",\"events\":").Append(Agents[i].StuckEvents)
              .Append(",\"seconds\":").Append(N(Agents[i].StuckSeconds))
              .Append('}');
        }
        sb.Append(']');
        Field(sb, "player_stuck", "{\"events\":" + _playerStuckEvents + ",\"seconds\":" + N(_playerStuckSeconds) + "}", true);

        // 门洞
        sb.Append(",\"doors\":[");
        bool firstDoor = true;
        foreach (var g in Space.Doors)
        {
            if (!g.Passable) continue;
            int mCnt, pCnt;
            _monsterDoor.TryGetValue(g.Id, out mCnt);
            _playerDoor.TryGetValue(g.Id, out pCnt);
            if (!firstDoor) sb.Append(',');
            firstDoor = false;
            sb.Append("{\"id\":").Append(S(g.Id))
              .Append(",\"kind\":").Append(S(g.Kind))
              .Append(",\"spaces\":[").Append(S(g.SpaceA)).Append(',').Append(S(g.SpaceB)).Append(']')
              .Append(",\"monster_crossings\":").Append(mCnt)
              .Append(",\"player_crossings\":").Append(pCnt)
              .Append(",\"distinct_by_monsters\":").Append(_distinctMonsterDoors.Contains(g.Id) ? "true" : "false")
              .Append('}');
        }
        sb.Append(']');
        sb.Append(",\"door_summary\":{");
        sb.Append("\"monster_crossings\":").Append(Sum(_monsterDoor));
        sb.Append(",\"player_crossings\":").Append(Sum(_playerDoor));
        sb.Append(",\"distinct_by_monsters\":").Append(_distinctMonsterDoors.Count);
        sb.Append(",\"distinct_by_monsters_list\":[");
        for (int i = 0; i < _distinctMonsterDoors.Count; i++)
        {
            if (i > 0) sb.Append(',');
            sb.Append(S(_distinctMonsterDoors[i]));
        }
        sb.Append(']');
        var allDistinct = new HashSet<string>(_distinctMonsterDoors);
        foreach (var kv in _playerDoor) if (kv.Value > 0) allDistinct.Add(kv.Key);
        sb.Append(",\"distinct_including_player\":").Append(allDistinct.Count);
        sb.Append('}');

        // 房间
        sb.Append(",\"rooms\":{\"names\":[");
        for (int i = 0; i < WbRoomsData.RoomNames.Length; i++)
        {
            if (i > 0) sb.Append(',');
            sb.Append(S(WbRoomsData.RoomNames[i]));
        }
        sb.Append("],\"monster_visits\":").Append(DictJson(_monsterRoom));
        sb.Append(",\"player_visits\":").Append(DictJson(_playerRoom));
        sb.Append('}');

        // 每只怪
        sb.Append(",\"agents\":[");
        for (int i = 0; i < Agents.Count; i++)
        {
            if (i > 0) sb.Append(',');
            var a = Agents[i];
            var spawn = CaseConfig.Monsters.Spawn[i];
            sb.Append("{\"id\":").Append(S(a.AgentId))
              .Append(",\"name\":").Append(S(a.DisplayName))
              .Append(",\"color\":").Append(S(a.ColorHex))
              .Append(",\"spawn\":[").Append(N(spawn[0])).Append(',').Append(N(spawn[1])).Append(']')
              .Append(",\"final\":[").Append(N(a.FinalMmX)).Append(',').Append(N(a.FinalMmZ)).Append(']')
              .Append(",\"casts\":").Append(a.CastCount)
              .Append(",\"hits\":").Append(a.HitCount)
              .Append(",\"misses\":").Append(a.MissCount)
              .Append(",\"stuck_events\":").Append(a.StuckEvents)
              .Append(",\"stuck_seconds\":").Append(N(a.StuckSeconds))
              .Append(",\"path_m\":").Append(N(a.PathMeters))
              .Append(",\"repaths\":").Append(a.RepathCount)
              .Append(",\"door_crossings\":").Append(Sum(a.DoorCounts))
              .Append(",\"doors\":").Append(DictJson(a.DoorCounts))
              .Append(",\"rooms\":").Append(DictJson(a.RoomVisits))
              .Append(",\"state_seconds\":").Append(DictJson(a.StateSeconds))
              .Append(",\"tree_source\":").Append(S(a.TreeSource))
              .Append('}');
        }
        sb.Append(']');

        // 玩家
        sb.Append(",\"player\":{");
        sb.Append("\"name\":").Append(S(Player.DisplayName))
          .Append(",\"route_done\":").Append(Player.RouteDone ? "true" : "false")
          .Append(",\"waypoints_reached\":").Append(Player.WaypointsReached)
          .Append(",\"waypoints_total\":").Append(CaseConfig.PlayerRoute.Length)
          .Append(",\"final\":[").Append(N(Player.PosMm().x)).Append(',').Append(N(Player.PosMm().y)).Append(']')
          .Append(",\"distance_m\":").Append(N(Player.PathMeters))
          .Append(",\"door_crossings\":").Append(Sum(_playerDoor))
          .Append(",\"doors\":").Append(DictJson(_playerDoor))
          .Append(",\"waypoint_times\":[").Append(ListNums(Player.WaypointTimes)).Append(']')
          .Append(",\"waypoint_rooms\":[").Append(ListStrings(Player.WaypointRooms)).Append(']')
          .Append('}');

        // 事件
        sb.Append(",\"events\":[");
        for (int i = 0; i < _events.Count; i++)
        {
            if (i > 0) sb.Append(',');
            sb.Append(_events[i]);
        }
        sb.Append(']');

        // 采样
        sb.Append(",\"samples\":{\"dt\":").Append(N(SampleDt)).Append(",\"t\":[");
        for (int i = 0; i < _sampleTimes.Count; i++)
        {
            if (i > 0) sb.Append(',');
            sb.Append(N(_sampleTimes[i]));
        }
        sb.Append("],\"agents\":[");
        for (int i = 0; i < _sampleAgents.Count; i++)
        {
            if (i > 0) sb.Append(',');
            var arr = _sampleAgents[i];
            sb.Append('[');
            for (int k = 0; k < arr.Length; k++)
            {
                if (k > 0) sb.Append(',');
                sb.Append(arr[k].ToString("0", CultureInfo.InvariantCulture));
            }
            sb.Append(']');
        }
        sb.Append("],\"player\":[");
        for (int i = 0; i < _samplePlayer.Count; i++)
        {
            if (i > 0) sb.Append(',');
            var arr = _samplePlayer[i];
            sb.Append('[').Append(arr[0].ToString("0", CultureInfo.InvariantCulture)).Append(',')
              .Append(arr[1].ToString("0", CultureInfo.InvariantCulture)).Append(']');
        }
        sb.Append("]}}");

        string path = Path.Combine(_outDir, "run-raw.json");
        File.WriteAllText(path, sb.ToString(), new UTF8Encoding(false));
        Debug.Log("[CASE] wrote " + path + " (" + sb.Length + " chars)");
    }

    static int Sum(Dictionary<string, int> d)
    {
        int s = 0;
        foreach (var kv in d) s += kv.Value;
        return s;
    }

    static string DictJson(Dictionary<string, int> d)
    {
        var sb = new StringBuilder("{");
        bool first = true;
        foreach (var kv in d)
        {
            if (kv.Value <= 0) continue;
            if (!first) sb.Append(',');
            first = false;
            sb.Append(S(kv.Key)).Append(':').Append(kv.Value);
        }
        sb.Append('}');
        return sb.ToString();
    }

    static string DictJson(Dictionary<string, float> d)
    {
        var sb = new StringBuilder("{");
        bool first = true;
        foreach (var kv in d)
        {
            if (!first) sb.Append(',');
            first = false;
            sb.Append(S(kv.Key)).Append(':').Append(N(kv.Value));
        }
        sb.Append('}');
        return sb.ToString();
    }

    static string ListNums(List<float> list)
    {
        var sb = new StringBuilder();
        for (int i = 0; i < list.Count; i++)
        {
            if (i > 0) sb.Append(',');
            sb.Append(N(list[i]));
        }
        return sb.ToString();
    }

    static string ListStrings(List<string> list)
    {
        var sb = new StringBuilder();
        for (int i = 0; i < list.Count; i++)
        {
            if (i > 0) sb.Append(',');
            sb.Append(S(list[i]));
        }
        return sb.ToString();
    }

    static void Field(StringBuilder sb, string key, string rawValue, bool comma)
    {
        if (comma) sb.Append(',');
        sb.Append(S(key)).Append(':').Append(rawValue);
    }

    public static string N(float v)
    {
        if (float.IsNaN(v) || float.IsInfinity(v)) return "0";
        return v.ToString("0.####", CultureInfo.InvariantCulture);
    }

    public static string S(string s)
    {
        if (s == null) return "null";
        var sb = new StringBuilder(s.Length + 2);
        sb.Append('"');
        foreach (char c in s)
        {
            switch (c)
            {
                case '"': sb.Append("\\\""); break;
                case '\\': sb.Append("\\\\"); break;
                case '\n': sb.Append("\\n"); break;
                case '\r': sb.Append("\\r"); break;
                case '\t': sb.Append("\\t"); break;
                default:
                    if (c < 0x20) sb.Append("\\u").Append(((int)c).ToString("x4"));
                    else sb.Append(c);
                    break;
            }
        }
        sb.Append('"');
        return sb.ToString();
    }
}
