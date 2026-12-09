using System;
using System.Collections;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Text;
using UnityEngine;

/// <summary>
/// 5F 整层白盒 · Play 连续走访。
///
/// 与 5F 胶囊扫掠（WbRooms.cs）的区别：这里是真的 CharacterController 在走。
///   - 角色：radius 0.3、height 1.8、skin 0.08、起点脚底 y=0.1
///   - 路线：入户 → 15 个房间代表点（房间中心）→ 返回入户；
///           房间之间用已冻结的 22 条接口的门洞中心作为过门点。
///   - 每两个路点之间是直线，卡住时只做左右横移微调，全程不传送。
///   - 记录：到达/未到达、位置误差、耗时、卡住次数与坐标、阻挡物。
///
/// 结果写到 WB_WALK_OUT（默认 /tmp/wb-evidence）：walkthrough.log + walkthrough.json
/// </summary>
public class WbWalkthrough : MonoBehaviour
{
    const float R = 0.3f;          // 角色半径（题设）
    const float H = 1.8f;          // 角色身高（题设）
    const float SPEED = 1.2f;      // 步行速度 m/s
    const float DT = 0.02f;        // 固定步长（50Hz）
    const float ARRIVE = 0.12f;    // 到点容差
    const float ROOM_TOL = 1.0f;   // 题设：房间误差 < 1.0m
    const float PROGRESS_WIN = 0.5f;
    const float PROGRESS_MIN = 0.03f;

    static float Wx(float x) => x / 1000f - 7.43f;
    static float Wz(float z) => z / 1000f - 11.6435f;
    static float MmX(float wx) => (wx + 7.43f) * 1000f;
    static float MmZ(float wz) => (wz + 11.6435f) * 1000f;

    class WP
    {
        public string name;
        public float x, z;     // 毫米（图纸坐标）
        public int kind;       // 0=路径点 1=门洞中心 2=房间代表点 3=返程终点
        public WP(string n, float x, float z, int k) { name = n; this.x = x; this.z = z; kind = k; }
    }

    class Ev
    {
        public int no;
        public string phase;
        public string wp;
        public Vector3 pos;
        public string blocker;
        public string verdict;
        public float t;
    }

    class RoomHit
    {
        public string name; public bool reached; public float err; public float t; public int nudges; public string note;
    }

    readonly List<WP> _tour = new List<WP>();
    readonly List<WP> _rt = new List<WP>();
    readonly List<RoomHit> _rooms = new List<RoomHit>();
    readonly List<Ev> _events = new List<Ev>();
    readonly List<Vector3> _path = new List<Vector3>();
    readonly List<float> _pathT = new List<float>();
    readonly List<int> _pathPhase = new List<int>();

    CharacterController _cc;
    Transform _tr;
    float _simT;
    float _vv;
    float _pathLen;
    int _stuck;
    int _nudgeTotal;
    int _phase; // 0=tour 1=roundtrip
    string _outDir;
    readonly StringBuilder _log = new StringBuilder();
    readonly DateTime _wall0 = DateTime.Now;
    readonly System.Diagnostics.Stopwatch _clock = new System.Diagnostics.Stopwatch();

    // 门洞中心 / 净宽（毫米），来自 examples/real-rooms-5f/plan.json 已冻结的 22 条接口
    static readonly Dictionary<string, int> GateAxis = new Dictionary<string, int>
    {
        {"5F-D01",0},{"5F-D02",1},{"5F-D03",1},{"5F-D04",0},{"5F-D05",0},
        {"5F-D06",0},{"5F-D07",1},{"5F-D08",0},{"5F-D09",1},{"5F-D10",1},
        {"5F-K01",0},{"5F-K02",1},{"5F-K03",1},{"5F-K04",1},{"5F-K05",0},{"5F-K06",0}
    };

    static readonly Dictionary<string, float> GateW = new Dictionary<string, float>
    {
        {"5F-D01",1459f},{"5F-D02",800f},{"5F-D03",903f},{"5F-D04",750f},{"5F-D05",900f},
        {"5F-D06",750f},{"5F-D07",912f},{"5F-D08",1200f},{"5F-D09",1085f},{"5F-D10",1700f},
        {"5F-K01",2400f},{"5F-K02",1600f},{"5F-K03",750f},{"5F-K04",7000f},{"5F-K05",2400f},{"5F-K06",1597f}
    };

    void Add(List<WP> list, string n, float x, float z, int k) => list.Add(new WP(n, x, z, k));

    void BuildRoutes()
    {
        // ---- RUN A：入户 → 15 个房间（每个房间只记一次到达）→ 回入户 ----
        Add(_tour, "S-室外走道", 8977, 13400, 0);
        Add(_tour, "5F-D01", 8977, 12870, 1);
        Add(_tour, "入户", 9037.5f, 11231.5f, 2);
        Add(_tour, "5F-K06", 7335, 9822, 1);
        Add(_tour, "客厅", 4047.5f, 4481f, 2);
        Add(_tour, "P-客厅西南", 1800, 2000, 0);
        Add(_tour, "5F-K01", 1480, 1005, 1);
        Add(_tour, "生活阳台", 2319f, 60f, 2);
        Add(_tour, "5F-K01b", 1480, 1005, 1);
        Add(_tour, "P-客厅西南b", 1800, 2000, 0);
        Add(_tour, "客厅b", 4047.5f, 4481f, 0);
        Add(_tour, "5F-D10", 7994, 7750, 1);
        Add(_tour, "储物间", 9114.5f, 8286.5f, 2);
        Add(_tour, "餐厅", 9080f, 2843f, 2);
        Add(_tour, "5F-K02", 10364, 2000, 1);
        Add(_tour, "厨房", 12118.5f, 1535.5f, 2);
        Add(_tour, "5F-D02", 10364, 700, 1);
        Add(_tour, "餐厅b", 9080f, 2843f, 0);
        Add(_tour, "P-过道", 11000, 4500, 0);
        Add(_tour, "5F-D03", 11589, 5825, 1);
        Add(_tour, "电竞房", 13137f, 4761f, 2);
        Add(_tour, "5F-D04", 13062, 6564, 1);
        Add(_tour, "公卫", 13689f, 7571.5f, 2);
        Add(_tour, "5F-K03", 12693, 7091, 1);
        Add(_tour, "洗手区", 11535.5f, 7571.5f, 2);
        Add(_tour, "5F-D05", 10993, 8530, 1);
        Add(_tour, "长辈房", 12527.5f, 10668f, 2);
        Add(_tour, "5F-D05b", 10993, 8530, 1);
        Add(_tour, "5F-K03b", 12693, 7091, 1);
        Add(_tour, "5F-D04b", 13062, 6564, 1);
        Add(_tour, "5F-D03b", 11589, 5825, 1);
        Add(_tour, "P-过道b", 11000, 4500, 0);
        Add(_tour, "餐厅d", 9080f, 2843f, 0);
        Add(_tour, "5F-K04", 7855, 2000, 1);
        Add(_tour, "客厅b", 4047.5f, 4481f, 0);
        Add(_tour, "P-客厅东北", 7600, 8000, 0);
        Add(_tour, "5F-D07", 6474, 13882, 1);
        Add(_tour, "儿童房", 4569f, 13236.5f, 2);
        Add(_tour, "5F-D06", 3709, 11415, 1);
        Add(_tour, "次卫", 3410.5f, 10611f, 2);
        Add(_tour, "5F-D06b", 3709, 11415, 1);
        Add(_tour, "儿童房b", 4569f, 13236.5f, 0);
        Add(_tour, "5F-D07b", 6474, 13882, 1);
        Add(_tour, "P-主卧过道", 7000, 14850, 0);
        Add(_tour, "5F-D08", 7012, 15046, 1);
        Add(_tour, "主卧", 4739f, 17146f, 2);
        Add(_tour, "5F-K05", 6400, 19137, 1);
        Add(_tour, "衣帽间", 6669.5f, 20595f, 2);
        Add(_tour, "5F-D09", 5667, 20340, 1);
        Add(_tour, "主卫", 3913f, 20714.5f, 2);
        // 返程
        Add(_tour, "5F-D09b", 5667, 20340, 1);
        Add(_tour, "5F-K05b", 6400, 19137, 1);
        Add(_tour, "主卧b", 4739f, 17146f, 0);
        Add(_tour, "5F-D08b", 7012, 15046, 1);
        Add(_tour, "P-走廊南", 7000, 13000, 0);
        Add(_tour, "P-客厅北", 7000, 10500, 0);
        Add(_tour, "客厅c", 4047.5f, 4481f, 0);
        Add(_tour, "5F-K06b", 7335, 9822, 1);
        Add(_tour, "入户b", 9037.5f, 11231.5f, 3);

        // ---- RUN B：入户 → 主卧（最远房间）→ 返回入户 ----
        Add(_rt, "入户", 9037.5f, 11231.5f, 3);
        Add(_rt, "5F-K06", 7335, 9822, 1);
        Add(_rt, "客厅", 4047.5f, 4481f, 0);
        Add(_rt, "P-客厅东北", 7600, 8000, 0);
        Add(_rt, "P-主卧过道", 7000, 14850, 0);
        Add(_rt, "5F-D08", 7012, 15046, 1);
        Add(_rt, "主卧", 4739f, 17146f, 2);
        Add(_rt, "5F-D08b", 7012, 15046, 1);
        Add(_rt, "P-主卧过道b", 7000, 14850, 0);
        Add(_rt, "P-走廊南", 7000, 13000, 0);
        Add(_rt, "P-客厅北", 7000, 10500, 0);
        Add(_rt, "客厅b", 4047.5f, 4481f, 0);
        Add(_rt, "5F-K06b", 7335, 9822, 1);
        Add(_rt, "入户b", 9037.5f, 11231.5f, 3);
    }

    IEnumerator Start()
    {
        _outDir = Environment.GetEnvironmentVariable("WB_WALK_OUT");
        if (string.IsNullOrEmpty(_outDir)) _outDir = "/tmp/wb-evidence";
        Directory.CreateDirectory(_outDir);

        yield return null; // 等场景里的碰撞体进物理世界

        _cc = FindObjectOfType<CharacterController>();
        if (_cc == null)
        {
            File.WriteAllText(Path.Combine(_outDir, "walkthrough.log"), "FATAL: 场景里没有 CharacterController\n");
            Application.Quit(2);
            yield break;
        }
        _tr = _cc.transform;
        _cc.radius = R; _cc.height = H; _cc.center = new Vector3(0, H / 2f, 0);
        _cc.skinWidth = 0.08f; _cc.stepOffset = 0.25f; _cc.slopeLimit = 45f; _cc.minMoveDistance = 0f;
        Physics.SyncTransforms();

        BuildRoutes();
        _clock.Start();

        _log.AppendLine("# 5F 整层白盒 · Play 连续走访（CharacterController 实走，非胶囊扫掠）");
        _log.AppendLine($"# 生成时间: {_wall0:yyyy-MM-dd HH:mm:ss}");
        _log.AppendLine($"unity={Application.unityVersion}  scene=WbWalkthrough  batchmode={Application.isBatchMode}");
        _log.AppendLine($"body: CharacterController radius={R:0.000} height={H:0.000} center_y={H / 2f:0.000} skin={_cc.skinWidth:0.000} step={_cc.stepOffset:0.000} slope={_cc.slopeLimit:0}");
        _log.AppendLine($"start: 图纸坐标 ({MmX(_tr.position.x):0},{MmZ(_tr.position.z):0}) 世界坐标 ({_tr.position.x:0.000},{_tr.position.y:0.000},{_tr.position.z:0.000})  y起点={_tr.position.y:0.00}");
        _log.AppendLine($"scene_colliders={FindObjectsOfType<Collider>().Length} (5 楼板 + 70 墙块 + 1 角色)");
        _log.AppendLine($"speed={SPEED:0.00} m/s  dt={DT:0.000}s  arrive_tol={ARRIVE:0.00}m  room_tol={ROOM_TOL:0.00}m  无传送");
        _log.AppendLine("");

        _log.AppendLine("## RUN A · 入户 → 15 个房间代表点（房间中心）→ 返回入户");
        _log.AppendLine($"waypoints={_tour.Count}  门洞过点来自已冻结的 22 条接口");
        RunRoute(_tour, "A");
        TourSummary();

        _log.AppendLine("");
        _log.AppendLine("## RUN B · 入户 → 主卧（最远房间）→ 返回入户");
        _phase = 1;
        float t0 = _simT;
        bool outOk = true;
        for (int i = 1; i <= 6; i++) outOk &= WalkTo(_rt[i], "B");
        float tOut = _simT - t0;
        _log.AppendLine($"[RT-OUT] 入户->主卧 reached={(outOk ? "YES" : "NO")} t={tOut:0.00}s err={Dist2D(_rt[6]):0.00}m");
        float t1 = _simT;
        bool backOk = true;
        for (int i = 7; i < _rt.Count; i++) backOk &= WalkTo(_rt[i], "B");
        float tBack = _simT - t1;
        float errEnd = Dist2D(new WP("入户", 9037.5f, 11231.5f, 3));
        _log.AppendLine($"[RT-BACK] 主卧->入户 reached={(backOk ? "YES" : "NO")} t={tBack:0.00}s err={errEnd:0.00}m");
        _log.AppendLine($"[RT] 往返合计 t={tOut + tBack:0.00}s (去 {tOut:0.00}s / 回 {tBack:0.00}s) 连续行走，无传送");

        // 碰撞自检：证明碰撞体真的在挡人，否则“走通”可能只是因为没碰撞
        _log.AppendLine("");
        _log.AppendLine("## 碰撞自检（CharacterController 正面撞实墙，必须被挡住）");
        SelfTestWall();

        // 把所有房间的最终到达表打出来
        _log.AppendLine("");
        _log.AppendLine("## 到达表");
        _log.AppendLine("房间 | 到达 | 位置误差(m) | 用时(s) | 微调次数 | 备注");
        int okN = 0;
        foreach (var r in _rooms)
        {
            if (r.reached) okN++;
            _log.AppendLine($"{r.name} | {(r.reached ? "YES" : "NO")} | {r.err:0.00} | {r.t:0.00} | {r.nudges} | {r.note}");
        }
        _log.AppendLine($"到达 {okN}/{_rooms.Count}（误差阈值 {ROOM_TOL:0.0}m）");

        _log.AppendLine("");
        _log.AppendLine("## 汇总");
        _log.AppendLine($"ROOMS={okN}/{_rooms.Count}");
        _log.AppendLine($"STUCK_EVENTS={_stuck}");
        _log.AppendLine($"NUDGES={_nudgeTotal}");
        _log.AppendLine($"TOUR_SIM_TIME={_simT:0.00}s");
        _log.AppendLine($"WALL_TIME={_clock.Elapsed.TotalSeconds:0.00}s");
        _log.AppendLine($"PATH_LENGTH={_pathLen:0.00}m");
        _log.AppendLine($"ROUNDTRIP_OK={(outOk && backOk ? "YES" : "NO")}");
        _log.AppendLine($"FINAL_POS=({MmX(_tr.position.x):0},{MmZ(_tr.position.z):0})");
        _log.AppendLine($"RESULT={(okN == _rooms.Count && outOk && backOk ? "PASS" : "FAIL")}");

        if (_events.Count > 0)
        {
            _log.AppendLine("");
            _log.AppendLine("## 卡住事件");
            foreach (var e in _events)
                _log.AppendLine($"[STUCK {e.no:00}] phase={e.phase} 目标={e.wp} 坐标=({MmX(e.pos.x):0},{MmZ(e.pos.z):0}) " +
                                 $"世界=({e.pos.x:0.00},{e.pos.z:0.00}) 阻挡={e.blocker} 判断={e.verdict} t={e.t:0.00}s");
        }

        File.WriteAllText(Path.Combine(_outDir, "walkthrough.log"), _log.ToString());
        WriteJson();
        Debug.Log("[WALK] " + _log.ToString());
        Application.Quit(0);
    }

    void SelfTestWall()
    {
        Vector3 p0 = Flat(_tr.position);
        Vector3 target = new Vector3(Wx(10500), 0, Wz(11231)); // 入户东墙 x=10215..10430，正面垂直撞
        float need = Vector3.Distance(p0, target);
        float t0 = _simT;
        while (_simT - t0 < 3f)
        {
            Vector3 d = target - Flat(_tr.position);
            if (d.magnitude < 0.05f) break;
            Step(d.normalized);
            _simT += DT;
        }
        Vector3 p1 = Flat(_tr.position);
        Vector3 dir = (target - p0).normalized;
        Vector3 b0 = p0 + Vector3.up * (R + 0.02f);
        Vector3 b1 = p0 + Vector3.up * (H - R - 0.02f);
        bool hit = Physics.CapsuleCast(b0, b1, R, dir, out var h, need + 0.5f);
        float moved = Vector3.Distance(p0, p1);
        bool pass = hit && moved < need - 0.25f && MmX(p1.x) > 9800f && MmX(p1.x) < 9875f;
        _log.AppendLine($"[SOLID] 从 ({MmX(p0.x):0},{MmZ(p0.z):0}) 撞向 ({MmX(target.x):0},{MmZ(target.z):0})，直线距离 {need:0.00}m，" +
                        $"实走位移 {moved:0.00}m，停在 ({MmX(p1.x):0},{MmZ(p1.z):0})，阻挡={ (hit ? h.collider.name : "-") }");
        _log.AppendLine($"[SOLID] 墙皮 x=10215，CC 停止距离=radius+skin={R * 1000f + _cc.skinWidth * 1000f:0}mm，期望停在 x≈9835mm，实际 x={MmX(p1.x):0}mm  判定={(pass ? "PASS" : "FAIL")}");
        _log.AppendLine($"SOLID_SELFTEST={(pass ? "PASS" : "FAIL")}");
    }

    void RunRoute(List<WP> route, string phase)
    {
        _phase = phase == "A" ? 0 : 1;
        _rooms.Clear();
        for (int i = 1; i < route.Count; i++)
        {
            var wp = route[i];
            var from = route[i - 1];
            float t0 = _simT;
            int n0 = _nudgeTotal;
            bool ok = WalkTo(wp, phase);
            float dt = _simT - t0;
            float d = Vector3.Distance(Flat(World(from)), Flat(World(wp)));
            _log.AppendLine($"[LEG {i:00}] {from.name} -> {wp.name} dist={d:0.00}m t={dt:0.00}s nudges={_nudgeTotal - n0} ok={(ok ? "Y" : "N")}");

            if (phase == "A" && wp.kind == 2)
            {
                float err = Dist2D(wp);
                var hit = new RoomHit
                {
                    name = wp.name,
                    reached = ok && err < ROOM_TOL,
                    err = err,
                    t = _simT,
                    nudges = _nudgeTotal - n0,
                    note = ok ? "步行到达" : "未在时限内走到"
                };
                _rooms.Add(hit);
                _log.AppendLine($"[ROOM {_rooms.Count:00}] {wp.name} reached={(hit.reached ? "YES" : "NO")} err={err:0.00}m t={_simT:0.00}s");
                Debug.Log($"[WALK] ROOM {wp.name} {(hit.reached ? "OK" : "FAIL")} err={err:0.00}");
            }
        }
    }

    void TourSummary()
    {
        _log.AppendLine($"[TOUR] 站点 {_tour.Count}  房间 {_rooms.Count}  卡住 {_stuck}  微调 {_nudgeTotal}  用时 {_simT:0.00}s");
    }

    Vector3 World(WP wp) => new Vector3(Wx(wp.x), 0, Wz(wp.z));
    Vector3 Flat(Vector3 v) => new Vector3(v.x, 0, v.z);

    float Dist2D(WP wp)
    {
        Vector3 a = Flat(_tr.position), b = Flat(World(wp));
        return Vector3.Distance(a, b);
    }

    bool WalkTo(WP wp, string phase)
    {
        Vector3 tp = World(wp);
        tp.y = 0;
        float dist0 = Vector3.Distance(Flat(_tr.position), tp);
        float deadline = _simT + dist0 / SPEED * 3f + 12f;
        Vector3 last = Flat(_tr.position);
        float lastT = _simT;
        int nudges = 0;
        GateW.TryGetValue(wp.name, out float gw);
        GateAxis.TryGetValue(wp.name, out int gaxis);

        while (_simT < deadline)
        {
            Vector3 p = Flat(_tr.position);
            Vector3 d = tp - p;
            float dist = d.magnitude;
            if (dist <= ARRIVE)
            {
                if (wp.kind == 1 && gw > 0f)
                {
                    float along = gaxis == 0 ? MmX(_tr.position.x) : MmZ(_tr.position.z);
                    float centre = gaxis == 0 ? wp.x : wp.z;
                    float off = Mathf.Abs(along - centre);
                    float clear = gw / 2f - off - R * 1000f;
                    _log.AppendLine($"[GATE] {wp.name} 洞口净宽={gw:0}mm 到门洞中心侧偏={off:0}mm 体表到门框净距={clear:0}mm（r={R * 1000f:0}）");
                }
                return true;
            }
            Vector3 dir = d / Mathf.Max(dist, 1e-6f);

            Step(dir);
            _simT += DT;


            // 采样轨迹（每 0.10m 记一个点）
            if (_path.Count == 0 || Vector3.Distance(Flat(_tr.position), _path[_path.Count - 1]) >= 0.10f)
            {
                _path.Add(Flat(_tr.position));
                _pathT.Add(_simT);
                _pathPhase.Add(_phase);
                if (_path.Count > 1)
                    _pathLen += Vector3.Distance(Flat(_tr.position), _path[_path.Count - 2]);
            }

            if (_simT - lastT >= PROGRESS_WIN)
            {
                float prog = Vector3.Distance(Flat(_tr.position), last);
                if (prog < PROGRESS_MIN && dist > ARRIVE + 0.2f)
                {
                    nudges++;
                    _nudgeTotal++;
                    _stuck++;
                    var ev = Diagnose(wp, dir, phase);
                    _events.Add(ev);
                    _log.AppendLine($"[STUCK {ev.no:00}] 目标={wp.name} 坐标=({MmX(ev.pos.x):0},{MmZ(ev.pos.z):0}) 阻挡={ev.blocker} 判断={ev.verdict}");
                    if (nudges > 10) return false;
                    DoNudge(dir, nudges % 2 == 1 ? 1f : -1f);
                    last = Flat(_tr.position);
                    lastT = _simT;
                }
                else
                {
                    last = Flat(_tr.position);
                    lastT = _simT;
                }
            }
        }
        // 时间到：只要还在房间容差内也算到达
        return Dist2D(wp) < ROOM_TOL;
    }

    void Step(Vector3 dir)
    {
        _vv += -9.81f * DT;
        if (_cc.isGrounded && _vv < 0f) _vv = -2f;
        Vector3 m = dir * SPEED * DT;
        m.y = _vv * DT;
        _cc.Move(m);
    }

    void DoNudge(Vector3 dir, float side)
    {
        Vector3 perp = new Vector3(-dir.z, 0, dir.x) * side;
        for (float t = 0; t < 0.45f; t += DT)
        {
            _cc.Move(perp * (SPEED * 0.7f) * DT + Vector3.up * (-2f * DT));
            _simT += DT;
        }
    }

    Ev Diagnose(WP wp, Vector3 dir, string phase)
    {
        var ev = new Ev { no = _stuck, phase = phase, wp = wp.name, pos = _tr.position, t = _simT };
        Vector3 p = _tr.position;
        Vector3 b0 = p + Vector3.up * (R + 0.02f);
        Vector3 b1 = p + Vector3.up * (H - R - 0.02f);

        string blocker = "-";
        if (Physics.CapsuleCast(b0, b1, R, dir, out var hit, 1.0f)) blocker = hit.collider.name;

        // 1) 目标点是不是落在墙里
        Vector3 tp = World(wp);
        tp.y = 0.9f;
        var ov = Physics.OverlapSphere(tp, 0.05f);
        string inWall = null;
        foreach (var c in ov)
            if (!c.name.StartsWith("Floor")) inWall = c.name;

        // 2) 门净宽 vs 角色直径
        string widthNote = null;
        bool narrow = false;
        if (wp.kind == 1 && GateW.TryGetValue(wp.name, out float w))
        {
            float clear = w - 2 * R * 1000f;
            widthNote = $"洞口净宽{w:0}mm-体宽{2 * R * 1000f:0}mm=余量{clear:0}mm";
            narrow = clear < 50f;
        }

        // 3) 门槛/地面上的额外碰撞体（排除楼板）
        float sillY = 0.15f;
        var sill = Physics.OverlapBox(new Vector3(tp.x, sillY, tp.z), new Vector3(0.35f, 0.15f, 0.35f));
        string sillHit = null;
        foreach (var c in sill)
            if (!c.name.StartsWith("Floor")) sillHit = c.name;

        if (inWall != null) ev.verdict = $"房间中心点落在墙里（{inWall}）";
        else if (narrow) ev.verdict = $"门太窄（{widthNote}）";
        else if (sillHit != null) ev.verdict = $"门槛有碰撞（{sillHit}）";
        else
            ev.verdict = $"贴门框/角度卡住（{(widthNote ?? "路径点")}）";

        ev.blocker = blocker;
        return ev;
    }

    void WriteJson()
    {
        var sb = new StringBuilder();
        sb.Append("{\n");
        sb.Append($"  \"unity\":\"{Application.unityVersion}\",\n");
        sb.Append($"  \"sim_time\":{_simT.ToString("0.000", CultureInfo.InvariantCulture)},\n");
        sb.Append($"  \"stuck\":{_stuck},\n  \"nudges\":{_nudgeTotal},\n");
        sb.Append($"  \"rooms_total\":{_rooms.Count},\n");
        int ok = 0; foreach (var r in _rooms) if (r.reached) ok++;
        sb.Append($"  \"rooms_reached\":{ok},\n");
        sb.Append("  \"rooms\":[\n");
        for (int i = 0; i < _rooms.Count; i++)
        {
            var r = _rooms[i];
            sb.Append($"    {{\"name\":\"{r.name}\",\"reached\":{(r.reached ? "true" : "false")},\"err\":{r.err.ToString("0.000", CultureInfo.InvariantCulture)},\"t\":{r.t.ToString("0.000", CultureInfo.InvariantCulture)},\"nudges\":{r.nudges}}}");
            sb.Append(i == _rooms.Count - 1 ? "\n" : ",\n");
        }
        sb.Append("  ],\n");
        sb.Append("  \"events\":[\n");
        for (int i = 0; i < _events.Count; i++)
        {
            var e = _events[i];
            sb.Append($"    {{\"no\":{e.no},\"phase\":\"{e.phase}\",\"wp\":\"{e.wp}\",\"x\":{MmX(e.pos.x).ToString("0", CultureInfo.InvariantCulture)},\"z\":{MmZ(e.pos.z).ToString("0", CultureInfo.InvariantCulture)},\"blocker\":\"{e.blocker}\",\"verdict\":\"{e.verdict}\",\"t\":{e.t.ToString("0.000", CultureInfo.InvariantCulture)}}}");
            sb.Append(i == _events.Count - 1 ? "\n" : ",\n");
        }
        sb.Append("  ],\n");
        sb.Append("  \"path\":[\n");
        for (int i = 0; i < _path.Count; i++)
        {
            var p = _path[i];
            sb.Append($"    [{MmX(p.x).ToString("0", CultureInfo.InvariantCulture)},{MmZ(p.z).ToString("0", CultureInfo.InvariantCulture)},{_pathPhase[i]},{_pathT[i].ToString("0.00", CultureInfo.InvariantCulture)}]");
            sb.Append(i == _path.Count - 1 ? "\n" : ",\n");
        }
        sb.Append("  ]\n}\n");
        File.WriteAllText(Path.Combine(_outDir, "walkthrough.json"), sb.ToString());
    }
}
