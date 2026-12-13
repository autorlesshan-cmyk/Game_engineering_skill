using System.Collections.Generic;
using DSH.BT;
using UnityEngine;

/// <summary>
/// 一只怪：行为树（behavior-skill-v2/runtime，未改一行）+ 技能运行时（同上）
/// + 本案例的空间/移动适配层。
///
/// 行为链：巡逻 → 发现目标（视线/听觉）→ 追击（走 NavGrid 路径，穿门洞）
///        → 进入距离后施放技能（skill_a，1.7s，冷却 3s）→ 目标丢失/追击超时 → 回出生点 → 巡逻。
///
/// 这里只实现行为树运行时的宿主接口，不复制运行时逻辑。
/// </summary>
[DefaultExecutionOrder(-100)]
public sealed class ApartmentAgent : ApartmentMover, IBtAgent, ISkillHost, ISkillStateSource, ISkillMotionHost
{
    // ---- 身份 / 配置 ----
    public string AgentId;
    public string DisplayName;
    public string ColorHex;
    public float Speed = 2.35f;
    public Vector2 SpawnWorld;
    Vector2[] _patrol;

    // ---- AI 参数 ----
    public float DetectRadius = 14f;
    public float HearingRadius = 5f;
    public float LoseAfter = 6f;
    public float GiveUpAfter = 20f;
    public float ReDetectDelay = 2f;
    public float StopDistance = 1.5f;
    public float HitRadius = 2f;

    // ---- 运行统计（写 metrics） ----
    public int CastCount, HitCount, MissCount, StuckEvents, NanFrames;
    public int PhysicsOverlapFrames, PenetrationFrames;
    public float StuckSeconds, MaxPenetration, PathMetersOut;
    public readonly Dictionary<string, int> DoorCounts = new Dictionary<string, int>();
    public readonly Dictionary<string, int> RoomVisits = new Dictionary<string, int>();
    public readonly Dictionary<string, float> StateSeconds = new Dictionary<string, float>();
    public string State = "patrol";
    public int Repaths;
    public float LastHitTime = -1f;

    // ---- 内部 ----
    ApartmentSpatial _space;
    PlayerProxy _player;
    BtRunner _bt;
    SkillBook _book;
    string _treeSource = "-";
    int _logCount;

    object _currentTarget;
    bool _visible;
    float _lastSeenTime = -999f;
    float _chaseStart = -1f;
    float _reDetectUntil = -1f;
    Vector2 _lastKnown;
    bool _wantsMove;
    bool _returning;
    int _patrolIndex;
    float _stunUntil;

    Vector2 _progressPos;
    float _progressTime;
    bool _stuckActive;
    string _lastSkillId;

    ApartmentRun _run;

    public bool IsAlive { get { return true; } }
    public bool IsStunned { get { return CaseClock.Time < _stunUntil; } }
    public bool IsLocked { get; set; }
    public bool IsSkillRunning { get { return _book != null && _book.IsRunning; } }
    public object CurrentTarget
    {
        get { return _currentTarget; }
        set { _currentTarget = value; }
    }
    public Vector2 LastKnown { get { return _lastKnown; } }
    public bool TargetVisible { get { return _visible; } }
    public string TreeSource { get { return _treeSource; } }

    // ------------------------------------------------------------ 初始化

    public void Init(ApartmentSpatial space, PlayerProxy player, ApartmentRun run, int index)
    {
        _space = space;
        _player = player;
        _run = run;
        AgentId = CaseConfig.Monsters.Id[index];
        DisplayName = CaseConfig.Monsters.Name[index];
        ColorHex = CaseConfig.Monsters.Color[index];
        Speed = CaseConfig.Monsters.Speed[index];
        DetectRadius = CaseConfig.Monsters.DetectRadius[index];
        GiveUpAfter = CaseConfig.Monsters.GiveUpAfter[index];
        HearingRadius = CaseConfig.HearingRadius;
        LoseAfter = CaseConfig.LoseAfter;
        ReDetectDelay = CaseConfig.ReDetectDelay;
        StopDistance = CaseConfig.StopDistance;
        HitRadius = CaseConfig.HitRadius;

        var s = CaseConfig.Monsters.Spawn[index];
        SpawnWorld = new Vector2(ApartmentSpatial.Wx(s[0]), ApartmentSpatial.Wz(s[1]));
        InitMover(space, SpawnWorld, (CaseConfig.NavRadiusMm + CaseConfig.WallMarginMm) / 1000f);

        var p = CaseConfig.Monsters.Patrol[index];
        _patrol = new Vector2[p.Length];
        for (int i = 0; i < p.Length; i++)
            _patrol[i] = new Vector2(ApartmentSpatial.Wx(p[i][0]), ApartmentSpatial.Wz(p[i][1]));
        _patrolIndex = 0;

        _progressPos = Pos;
        _progressTime = CaseClock.Time;

        _book = new SkillBook(this);
        foreach (var path in CaseConfig.SkillResources)
        {
            var asset = Resources.Load<TextAsset>(path);
            if (asset == null)
            {
                Debug.LogError("[CASE] skill resource not found: " + path);
                continue;
            }
            _book.AddJson(asset.text);
        }

        var treeAsset = Resources.Load<TextAsset>(CaseConfig.TreeResource);
        if (treeAsset == null)
        {
            Debug.LogError("[CASE] tree resource not found: " + CaseConfig.TreeResource);
            _bt = null;
            _treeSource = "missing";
        }
        else
        {
            _bt = new BtRunner(treeAsset.text, this);
            _treeSource = "Resources:" + CaseConfig.TreeResource;
        }

        Debug.Log(string.Format("[CASE] agent {0} spawn=({1:0},{2:0})mm skills={3} tree={4}",
            AgentId, s[0], s[1], _book.Count, _treeSource));
    }

    // ------------------------------------------------------------ 每帧

    void Update()
    {
        float dt = Time.deltaTime;
        if (dt <= 0f) return;
        _wantsMove = false;
        if (_book != null) _book.Tick(dt);
        if (_bt != null) _bt.Tick(dt);

        // 技能位移（skill 里若有 move 事件）
        if (_motionActive)
        {
            _motionElapsed += dt;
            float t = _motionDuration <= 0f ? 1f : Mathf.Clamp01(_motionElapsed / _motionDuration);
            float step = _motionDistance * (t - _motionApplied);
            _motionApplied = t;
            if (Mathf.Abs(step) > 1e-5f)
            {
                Vector2 want = Pos + Facing * step;
                Pos = ApartmentSpatial.MoveClamped(_space, Pos, want, NavRadius);
                _wantsMove = true;
            }
            if (t >= 1f) _motionActive = false;
        }

        UpdateState(dt);
        UpdateStuck(dt);
    }


    void UpdateState(float dt)
    {
        string next;
        if (_book != null && _book.IsRunning) next = "cast";
        else if (_currentTarget != null) next = _visible ? "chase" : "search";
        else if (_returning) next = "return";
        else next = "patrol";

        if (!StateSeconds.ContainsKey(next)) StateSeconds[next] = 0f;
        StateSeconds[next] += dt;

        if (next != State)
        {
            if (_run != null) _run.Emit(CaseClock.Time, AgentId, "state", next);
            State = next;
        }
    }

    void UpdateStuck(float dt)
    {
        if (_wantsMove && !IsSkillRunning)
        {
            float moved = Vector2.Distance(Pos, _progressPos);
            if (moved > 0.06f)
            {
                _progressPos = Pos;
                _progressTime = CaseClock.Time;
                _stuckActive = false;
            }
            else if (CaseClock.Time - _progressTime > 1.0f)
            {
                if (!_stuckActive)
                {
                    StuckEvents++;
                    _stuckActive = true;
                    if (_run != null)
                        _run.Emit(CaseClock.Time, AgentId, "stuck",
                            string.Format("no progress @({0:0},{1:0})mm", PosMm().x, PosMm().y));
                }
                StuckSeconds += dt;
                _progressTime = CaseClock.Time;
            }
        }
        else
        {
            _progressPos = Pos;
            _progressTime = CaseClock.Time;
            _stuckActive = false;
        }
    }

    // ------------------------------------------------------------ IBtAgent

    public bool IsTargetValid(object target)
    {
        if (_player == null || !_player.IsAlive) return false;
        if (!ReferenceEquals(target, _player)) return false;
        return CaseClock.Time - _lastSeenTime <= LoseAfter;
    }

    public object SelectTarget()
    {
        if (_player == null || !_player.IsAlive) return null;
        if (CaseClock.Time < _reDetectUntil) return null;

        Vector2 pp = _player.Pos;
        float dist = Vector2.Distance(Pos, pp);
        bool los = dist <= DetectRadius && _space.LineOfSight(Pos, pp, 0.05f);
        bool heard = dist <= HearingRadius;

        if (los || heard)
        {
            _visible = true;
            _lastSeenTime = CaseClock.Time;
            _lastKnown = pp;
            if (_chaseStart < 0f)
            {
                _chaseStart = CaseClock.Time;
                if (_run != null) _run.Emit(CaseClock.Time, AgentId, "detect",
                    string.Format(dist <= HearingRadius && !los ? "heard d={0:0.0}m" : "seen d={0:0.0}m", dist));
            }
            return _player;
        }

        _visible = false;
        if (_chaseStart >= 0f && CaseClock.Time - _lastSeenTime <= LoseAfter)
        {
            if (CaseClock.Time - _chaseStart > GiveUpAfter && dist > StopDistance + 2f)
            {
                DropTarget("give_up");
                return null;
            }
            return _player;   // 追最后已知位置
        }
        if (_chaseStart >= 0f) DropTarget("lost");
        return null;
    }

    void DropTarget(string why)
    {
        _chaseStart = -1f;
        _currentTarget = null;
        IsLocked = false;
        _reDetectUntil = CaseClock.Time + ReDetectDelay;
        if (_run != null) _run.Emit(CaseClock.Time, AgentId, "lose_target", why);
    }

    public bool MoveTowards(object target, float stopDistance)
    {
        if (!(target is PlayerProxy)) return false;
        Vector2 dest = _visible ? _player.Pos : _lastKnown;
        float distToPlayer = Vector2.Distance(Pos, _player.Pos);
        if (!_visible && Vector2.Distance(Pos, dest) <= 0.5f)
        {
            // 在最后已知位置搜索：原地等，放弃时机由 SelectTarget 的 LoseAfter 决定
            return false;
        }
        if (!_visible && distToPlayer <= stopDistance) return true;
        _wantsMove = true;
        return FollowTo(dest, stopDistance, Speed, Time.deltaTime);
    }

    public bool TryCastSkill(string skillId, object target)
    {
        if (_book == null || !_book.HasSkill(skillId)) return false;
        if (_currentTarget == null) return false;
        if (!_visible && Vector2.Distance(Pos, _player.Pos) > 2.5f) return false;
        if (!_book.TryCast(skillId, target)) return false;
        Repaths += 0;
        CastCount++;
        _lastSkillId = skillId;
        return true;
    }

    public void InterruptSkill()
    {
        if (_book != null) _book.Interrupt();
    }

    public int ApplyHit(float radius, float forwardOffset, float damage, int maxTargets)
    {
        if (_player == null) return 0;
        Vector2 origin = Pos + Facing * forwardOffset;
        if (Vector2.Distance(origin, _player.Pos) > radius) return 0;
        HitCount++;
        LastHitTime = CaseClock.Time;
        return 1;
    }

    public void EnterStun(float seconds) { _stunUntil = CaseClock.Time + seconds; }
    public void Die() { }
    public void Log(string message)
    {
        _logCount++;
        if (_logCount <= 40) Debug.Log(string.Format("[BT {0}] {1}", AgentId, message));
    }

    public bool PatrolStep(float arriveDistance)
    {
        _returning = false;
        if (_patrol == null || _patrol.Length == 0)
        {
            _wantsMove = false;
            return false;
        }
        _wantsMove = true;
        Vector2 target = _patrol[_patrolIndex];
        if (FollowTo(target, arriveDistance, Speed * 0.55f, Time.deltaTime))
        {
            _patrolIndex = (_patrolIndex + 1) % _patrol.Length;
            return true;
        }
        return false;
    }

    public bool ReturnToSpawn(float arriveDistance)
    {
        _returning = true;
        _wantsMove = true;
        return FollowTo(SpawnWorld, arriveDistance, Speed, Time.deltaTime);
    }

    // ------------------------------------------------------------ ISkillHost

    public void OnSkillStart(SkillDefinition skill)
    {
        if (_run != null) _run.Emit(CaseClock.Time, AgentId, "cast_start", skill.Id);
    }

    public void OnPhaseEnter(SkillDefinition skill, SkillPhase phase, int index) { }
    public void OnPhaseExit(SkillDefinition skill, SkillPhase phase, int index) { }

    public void OnSkillEvent(SkillDefinition skill, SkillPhase phase, SkillEvent evt)
    {
        if (evt.Type != "hitbox") return;
        if (_player == null) return;
        float radius = evt.Num("radius", HitRadius);
        float fwd = evt.Num("forwardOffset", CaseConfig.HitForward);
        Vector2 origin = Pos + Facing * fwd;
        float d = Vector2.Distance(origin, _player.Pos);
        if (d <= radius)
        {
            HitCount++;
            LastHitTime = CaseClock.Time;
            if (_run != null)
                _run.Emit(CaseClock.Time, AgentId, "hit", string.Format("{0} d={1:0.00}m", skill.Id, d));
        }
        else
        {
            MissCount++;
            if (_run != null)
                _run.Emit(CaseClock.Time, AgentId, "miss", string.Format("{0} d={1:0.00}m", skill.Id, d));
        }
    }

    public void OnSkillEnd(SkillDefinition skill, bool interrupted) { }

    // ------------------------------------------------------------ ISkillStateSource

    public bool HasSkill(string skillId) { return _book != null && _book.HasSkill(skillId); }
    public bool IsSkillCoolingDown(string skillId) { return _book != null && _book.IsCoolingDown(skillId); }
    public float GetSkillCooldownRemaining(string skillId) { return _book == null ? 0f : _book.GetSkillCooldownRemaining(skillId); }

    // ------------------------------------------------------------ ISkillMotionHost

    bool _motionActive;
    float _motionDistance, _motionDuration, _motionElapsed, _motionApplied;

    public bool IsSkillMotionActive { get { return _motionActive; } }

    public void BeginSkillMotion(float distance, float duration)
    {
        _motionActive = true;
        _motionDistance = distance;
        _motionDuration = Mathf.Max(1e-3f, duration);
        _motionElapsed = 0f;
        _motionApplied = 0f;
    }

    // ------------------------------------------------------------ 给 ApartmentRun 用

    public void MarkPenetration(float depth)
    {
        PenetrationFrames++;
        if (depth > MaxPenetration) MaxPenetration = depth;
    }

    public void MarkPhysicsOverlap() { PhysicsOverlapFrames++; }
    public void MarkNan()
    {
        NanFrames++;
        Pos = SpawnWorld;
        _lastKnown = SpawnWorld;
    }

    public void CountDoor(string doorId)
    {
        int n;
        DoorCounts.TryGetValue(doorId, out n);
        DoorCounts[doorId] = n + 1;
    }

    public void CountRoom(string room)
    {
        if (string.IsNullOrEmpty(room)) return;
        int n;
        RoomVisits.TryGetValue(room, out n);
        RoomVisits[room] = n + 1;
    }

    public float FinalMmX { get { return ApartmentSpatial.MmX(Pos.x); } }
    public float FinalMmZ { get { return ApartmentSpatial.MmZ(Pos.y); } }
    public float NavRadiusUsed { get { return NavRadius; } }
}
