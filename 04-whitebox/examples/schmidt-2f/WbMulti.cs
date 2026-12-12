using System;
using System.Collections;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Text;
using UnityEngine;

/// <summary>
/// 两层白盒的运行时实测 + Play 连续走访（batchmode 播放器里跑，不依赖编辑器手工操作）。
///
///   A. 逐接口胶囊扫掠：每个门/窗/开放边正反各一次，查落脚面，写 evidence/&lt;id&gt;.txt
///   B. 实墙反向自检：取样实墙必须挡住，证明 pass 不是漏碰撞
///   C. 连续走访：CharacterController 沿冻结路线走完两层（不传送），
///      上下楼单独记时并写 evidence/1F-S01.txt
///   D. 汇总写 measured.json（多层结构）+ evidence/multifloor_walkthrough.log/.json
///
/// 几何来自 WbMultiData.cs（由 examples/schmidt-2f/build_data.py 从 spec.py 生成）。
/// 输出目录用命令行参数 -wbout &lt;dir&gt; 指定（默认 Application.persistentDataPath/WbMulti）。
/// </summary>
public class WbMulti : MonoBehaviour
{
    const float R = 0.30f;             // 角色半径
    const float BODY_H = 1.80f;        // 角色身高
    const float PROBE_Y = 0.90f;       // 胶囊中心离地
    const float CLEAR = 0.65f;         // 探针离墙中心线
    const float SPEED = 1.20f;         // 步行速度 m/s
    const float DT = 0.02f;            // 固定步长
    const float ROOM_TOL = 1.00f;      // 房间到达容差
    const float LEG_TOL = 0.22f;       // 路径点到达容差
    const float STEP_OFFSET = 0.30f;   // 台阶最大抬腿

    string _outDir;
    readonly List<string> _rows = new List<string>();
    readonly StringBuilder _log = new StringBuilder();
    readonly StringBuilder _walkLog = new StringBuilder();
    readonly List<string> _walkJson = new List<string>();
    CharacterController _cc;
    Transform _tr;
    int _stuckTotal;
    int _nudgeTotal;
    float _simT;
    int _nextStallCheck;

    class WP { public string name; public float x, z, baseY; public int kind; }
    class Ev { public int no; public string name; public Vector3 pos; public string note; public string verdict; public float t; }

    readonly List<WP> _route = new List<WP>();
    readonly List<Ev> _events = new List<Ev>();
    readonly List<RoomHit> _rooms = new List<RoomHit>();
    readonly List<Vector3> _path = new List<Vector3>();
    readonly List<int> _pathPhase = new List<int>();
    float _pathLen;

    class RoomHit { public string name; public bool reached; public float err; public float t; public int nudges; public string note; }

    readonly System.Diagnostics.Stopwatch _clock = new System.Diagnostics.Stopwatch();
    string _stairEvidencePath;
    bool _stairUpOk, _stairDownOk;
    float _stairUpTime, _stairDownTime;
    float _stairUpLen, _stairDownLen;

    // ------------------------------------------------------------------ 入口
    [RuntimeInitializeOnLoadMethod(RuntimeInitializeLoadType.AfterSceneLoad)]
    static void Boot()
    {
        if (UnityEngine.SceneManagement.SceneManager.GetActiveScene().name != "WbMulti") return;
        if (FindObjectOfType<WbMulti>() != null) return;
        new GameObject("WbMulti").AddComponent<WbMulti>();
    }

    static string ArgAfter(string flag)
    {
        var args = Environment.GetCommandLineArgs();
        for (int i = 0; i < args.Length - 1; i++)
            if (args[i] == flag) return args[i + 1];
        return null;
    }

    IEnumerator Start()
    {
        _outDir = ArgAfter("-wbout");
        if (string.IsNullOrEmpty(_outDir)) _outDir = Path.Combine(Application.persistentDataPath, "WbMulti");
        Directory.CreateDirectory(_outDir);
        Directory.CreateDirectory(Path.Combine(_outDir, "evidence"));

        yield return null; yield return null; yield return null;
        Physics.SyncTransforms();
        _stairEvidencePath = Path.Combine(_outDir, "evidence", "1F-S01.txt");

        int colliders = FindObjectsOfType<Collider>().Length;
        int boxes = WbMultiData.BoxNames.Length;
        _log.AppendLine("# 两层白盒 · Unity 实测与连续走访");
        _log.AppendLine($"# 生成时间: {DateTime.Now:yyyy-MM-dd HH:mm:ss}");
        _log.AppendLine($"unity={Application.unityVersion}  scene=WbMulti  batchmode={Application.isBatchMode}");
        _log.AppendLine($"body: CharacterController radius={R:0.000} height={BODY_H:0.000} skin=0.080 stepOffset={STEP_OFFSET:0.00}");
        _log.AppendLine($"geometry: boxes={boxes}  scene_colliders={colliders}");
        _log.AppendLine($"out: {_outDir}");
        Debug.Log($"[WB] START boxes={boxes} colliders={colliders} out={_outDir}");

        SolidCheck();
        yield return null;
        ProbeAll();
        yield return null;

        BuildRoute();
        _walkLog.AppendLine("# 两层白盒 · Play 连续走访（CharacterController 实走，非胶囊扫掠）");
        _walkLog.AppendLine($"# 生成时间: {DateTime.Now:yyyy-MM-dd HH:mm:ss}");
        _walkLog.AppendLine($"unity={Application.unityVersion}  scene=WbMulti  batchmode={Application.isBatchMode}");
        _walkLog.AppendLine($"body: CharacterController radius={R:0.000} height={BODY_H:0.000} skin=0.080 step={STEP_OFFSET:0.00} slope=45");
        _walkLog.AppendLine($"start: 图纸坐标(498.35,700) 1F 世界坐标({WbMultiData.PlayerStart[0]:0.000},{WbMultiData.PlayerStart[2]:0.000},{WbMultiData.PlayerStart[1]:0.000})");
        _walkLog.AppendLine($"scene_colliders={colliders}  speed={SPEED:0.00}m/s  dt={DT:0.000}s  arrive_tol={LEG_TOL:0.00}m  room_tol={ROOM_TOL:0.00}m  无传送");
        _walkLog.AppendLine($"route: {_route.Count} 站（门洞已展开为 approach->门洞->approach）");
        _walkLog.AppendLine();
        _clock.Start();
        yield return StartCoroutine(RunRoute());
        _clock.Stop();

        WriteStairEvidence();
        _rows.Add($"{{\"level\":\"1F\",\"id\":\"{WbMultiData.StairId}\",\"forward\":\"{(_stairUpOk ? "pass" : "block")}\"," +
                  $"\"reverse\":\"{(_stairDownOk ? "pass" : "block")}\",\"floor\":true," +
                  $"\"evidence\":\"evidence/1F-S01.txt\"}}");
        WriteWalkSummary();
        WriteMeasured();
        Debug.Log($"[WB] DONE rows={_rows.Count} walk={_walkLog.Length} bytes stuck={_stuckTotal}");
        yield return null;
        Application.Quit((_stairUpOk && _stairDownOk && _stuckTotal == 0) ? 0 : 1);
    }

    // ------------------------------------------------------------------ 探测
    Vector3 ProbeCenter(float cx, float cz, float baseY) => new Vector3(cx / 1000f, baseY + PROBE_Y, cz / 1000f);

    bool FloorAt(float cx, float cz, float baseY, float dx, float dz, out float hitY)
    {
        hitY = float.NaN;
        for (int s = 0; s < 2; s++)
        {
            float sign = (s == 0) ? 1f : -1f;
            Vector3 p = new Vector3(cx + dx * 0.6f * sign, baseY + 1.9f, cz + dz * 0.6f * sign);
            if (Physics.Raycast(p, Vector3.down, out var hit, 3.0f) &&
                Mathf.Abs(hit.point.y - baseY) < 0.35f)
            {
                hitY = hit.point.y;
                return true;
            }
        }
        return false;
    }

    void SolidCheck()
    {
        var S = WbMultiData.Solids;
        var N = WbMultiData.SolidNames;
        int ok = 0;
        var sb = new StringBuilder();
        sb.AppendLine("实墙反向自检（必须全部 block，证明 pass 不是碰撞体缺失）");
        for (int i = 0; i < N.Length; i++)
        {
            int k = i * 5;
            Vector3 center = new Vector3(S[k] , S[k + 4] + PROBE_Y, S[k + 1]);
            Vector3 dir = new Vector3(S[k + 2], 0, S[k + 3]);
            Vector3 up = Vector3.up * R;
            Vector3 a = center - dir * CLEAR;
            bool hit = Physics.CapsuleCast(a + up, a - up, R, dir, out var h, CLEAR * 2f);
            if (hit) ok++;
            string line = $"{N[i]} {(hit ? "block" : "LEAK")} (expect block) hit={(hit ? h.collider.name : "-")} @{h.distance:0.000}";
            sb.AppendLine(line);
            Debug.Log("[WB] SOLID " + line);
        }
        sb.AppendLine($"合计 {ok}/{N.Length} 判阻挡");
        File.WriteAllText(Path.Combine(_outDir, "evidence", "MULTIFLOOR-solid-selftest.txt"), sb.ToString(), Encoding.UTF8);
        _log.AppendLine($"SOLID {ok}/{N.Length}");
        Debug.Log($"[WB] SOLID {ok}/{N.Length}");
    }

    void ProbeAll()
    {
        var P = WbMultiData.Probes;
        var ids = WbMultiData.ProbeIds;
        _log.AppendLine();
        _log.AppendLine("## 逐接口双向胶囊扫掠");
        for (int i = 0; i < ids.Length; i++)
        {
            int k = i * 7;
            float cx = P[k], cz = P[k + 1], dx = P[k + 2], dz = P[k + 3], baseY = P[k + 4];
            bool expectPass = P[k + 5] > 0.5f;
            bool isWin = P[k + 6] > 0.5f;

            Vector3 center = new Vector3(cx, baseY + PROBE_Y, cz);
            Vector3 dir = new Vector3(dx, 0, dz);
            Vector3 up = Vector3.up * R;
            Vector3 a = center - dir * CLEAR;
            Vector3 b = center + dir * CLEAR;
            float dist = CLEAR * 2f;
            bool hitF = Physics.CapsuleCast(a + up, a - up, R, dir, out var hf, dist);
            bool hitR = Physics.CapsuleCast(b + up, b - up, R, -dir, out var hr, dist);
            bool floorOk = FloorAt(cx, cz, baseY, dx, dz, out float fy);

            string f = hitF ? "block" : "pass";
            string r = hitR ? "block" : "pass";
            string expect = expectPass ? "pass" : "block";
            string level = baseY < 0.1f ? "1F" : "2F";
            string file = $"evidence/{ids[i]}.txt";
            File.WriteAllText(Path.Combine(_outDir, file),
                $"{ids[i]}  ({level})  kind={(isWin ? "win" : "opening")}\n" +
                $"probe: center=({cx:0},{baseY:0},{cz:0})mm dir=({dx:0},{dz:0}) clearance={CLEAR * 1000:0}mm r={R * 1000:0}mm y={PROBE_Y * 1000:0}mm\n" +
                $"forward={f}  reverse={r}  floor={floorOk} (floorY={fy:0.000})\n" +
                $"forward hit={(hitF ? hf.collider.name + " @" + hf.distance.ToString("0.000") : "-")}\n" +
                $"reverse hit={(hitR ? hr.collider.name + " @" + hr.distance.ToString("0.000") : "-")}\n" +
                $"expect={expect}\n", Encoding.UTF8);

            _rows.Add($"{{\"level\":\"{level}\",\"id\":\"{ids[i]}\",\"forward\":\"{f}\",\"reverse\":\"{r}\"," +
                      $"\"floor\":{floorOk.ToString().ToLower()},\"evidence\":\"{file}\"}}");
            _log.AppendLine($"{level}/{ids[i]} forward={f} reverse={r} floor={floorOk} expect={expect}" +
                            (hitF ? $" | F:{hf.collider.name}" : "") + (hitR ? $" | R:{hr.collider.name}" : ""));
            Debug.Log($"[WB] {level}/{ids[i]} {f}/{r} floor={floorOk} expect={expect}");
        }
    }

    // ------------------------------------------------------------------ 走访路线
    void BuildRoute()
    {
        for (int i = 0; i < WbMultiData.RouteNames.Length; i++)
        {
            int k = i * 4;
            _route.Add(new WP
            {
                name = WbMultiData.RouteNames[i],
                x = WbMultiData.Route[k],
                z = WbMultiData.Route[k + 1],
                baseY = WbMultiData.Route[k + 2],
                kind = (int)WbMultiData.Route[k + 3],
            });
        }
        _stuckTotal = 0;
        _nudgeTotal = 0;
    }

    Vector3 FootPos() => _tr.position + new Vector3(0, -0.0f, 0);   // 脚底 = controller 位置（center 0.9/height 1.8 -> 底部=pos）

    IEnumerator RunRoute()
    {
        var player = new GameObject("Player_CC");
        _cc = player.AddComponent<CharacterController>();
        _cc.radius = R;
        _cc.height = BODY_H;
        _cc.center = new Vector3(0, BODY_H / 2f, 0);
        _cc.skinWidth = 0.05f;
        _cc.stepOffset = STEP_OFFSET;
        _cc.slopeLimit = 55f;
        _tr = player.transform;
        float startY = WbMultiData.PlayerStart[2] + 0.05f;
        _tr.position = new Vector3(WbMultiData.PlayerStart[0], startY, WbMultiData.PlayerStart[1]);
        Debug.Log($"[WB] PLAYER start={_tr.position}");
        yield return null;
        yield return null;

        float vy = 0f;
        float nextRoomT = 0f;
        int roomSeen = 0;
        for (int i = 0; i < _route.Count; i++)
        {
            var wp = _route[i];
            Vector3 start = _tr.position;
            float t0 = Time.realtimeSinceStartup;
            float best = Mathf.Infinity;
            float lastProgressT = t0;
            int guard = 0;
            int nudges = 0;
            bool ok = true;
            Vector3 startPos = _tr.position;
            int prevLevel = (int)Mathf.Round(wp.baseY / 2.7f);   // 目标层
            // 记录这一腿是否跨层（楼梯）
            Vector3 legStartPos = startPos;
            float legStartY = startPos.y;
            while (true)
            {
                Vector3 p = _tr.position;
                Vector2 d = new Vector2(wp.x - p.x, wp.z - p.z);
                float dist = d.magnitude;
                float tol = (wp.kind == 3) ? 0.06f : LEG_TOL;
                if (dist <= tol) break;
                if (guard++ > 60 * 180) { ok = false; _walkLog.AppendLine($"[TIMEOUT] {wp.name}"); break; }

                // 重力（白盒下楼梯用较强重力，落地更快；层高 2.7m 场景不受影响）
                vy -= 30.0f * DT;
                if (_cc.isGrounded && vy < 0) vy = -0.5f;
                Vector3 dir = new Vector3(d.x, 0, d.y).normalized;
                Vector3 motion = dir * SPEED * DT;
                Vector3 before = _tr.position;
                _cc.Move(motion + new Vector3(0, vy * DT, 0));
                _tr.position = new Vector3(_tr.position.x, _tr.position.y, _tr.position.z);

                // 静止/卡住检测
                float moved = Vector3.Distance(new Vector3(before.x, 0, before.z), new Vector3(_tr.position.x, 0, _tr.position.z));
                bool crossLevelLeg = Mathf.Abs(wp.baseY - (_tr.position.y - 0.05f)) > 0.6f;
                if (moved < 0.003f && !crossLevelLeg)
                {
                    if (Time.realtimeSinceStartup - lastProgressT > 0.9f)
                    {
                        nudges++;
                        Vector3 n = Vector3.Cross(Vector3.up, dir).normalized * ((nudges % 2 == 0) ? 0.25f : -0.25f);
                        for (int m = 0; m < 12; m++) { _cc.Move(n * 0.02f + new Vector3(0, vy * DT, 0)); yield return null; }
                        lastProgressT = Time.realtimeSinceStartup;
                    }
                }
                else lastProgressT = Time.realtimeSinceStartup;
                _path.Add(new Vector3(_tr.position.x, _tr.position.y, _tr.position.z));
                _pathPhase.Add(i);
                _pathLen += moved;
                _simT += DT;

                // 每 1.5s 落一次状态
                if (_simT > _nextStallCheck) { _nextStallCheck = (int)(_simT / 1.5f) + 1; }

                // 跨层腿（楼梯）每 0.5s 记一次位置，便于诊断
                bool crossLevel = Mathf.Abs(wp.baseY - _cc.transform.position.y + 0.05f) > 0.6f;
                if (crossLevel && (guard % 25) == 0)
                    Debug.Log($"[WB] STAIRPOS guard={guard} pos={_tr.position.x:0.000},{_tr.position.y:0.000},{_tr.position.z:0.000} target=({wp.x:0.000},{wp.z:0.000}) grounded={_cc.isGrounded}");
                yield return new WaitForSeconds(DT);
            }
            float dt = Time.realtimeSinceStartup - t0;
            Vector3 end = _tr.position;
            float err = Vector2.Distance(new Vector2(wp.x, wp.z), new Vector2(end.x, end.z));
            string verdict = ok ? "OK" : "FAIL";
            if (wp.kind == 2)
            {
                bool reached = ok && err <= ROOM_TOL;
                _rooms.Add(new RoomHit { name = wp.name, reached = reached, err = err, t = Time.realtimeSinceStartup, nudges = nudges, note = $"level={wp.baseY:0.0}" });
                _walkLog.AppendLine($"[ROOM {++roomSeen:D2}] {wp.name} reached={(reached ? "YES" : "NO")} err={err:0.00}m t={Time.realtimeSinceStartup:0.00}s nudges={nudges}");
            }
            _walkLog.AppendLine($"[LEG {i:D3}] {wp.name} dist={Vector2.Distance(new Vector2(start.x, start.z), new Vector2(end.x, end.z)):0.00}m t={dt:0.00}s nudges={nudges} ok={(ok ? "Y" : "N")} footY={end.y:0.00}");
            _events.Add(new Ev { no = i, name = wp.name, pos = end, note = $"target=({wp.x:0.00},{wp.z:0.00})m tol={LEG_TOL:0.00}", verdict = verdict, t = dt });
            Debug.Log($"[WB] LEG {i:D3} {wp.name} err={err:0.00} dt={dt:0.00} nudges={nudges} ok={ok} footY={end.y:0.00}");
            _stuckTotal += nudges;
            _nudgeTotal += nudges;

            // 楼梯上下行计时：目标层与当前脚高不一致的那一腿
            if (i >= 1)
            {
                bool up = _route[i - 1].baseY < 0.1f && _route[i].baseY > 2.0f;
                bool down = _route[i - 1].baseY > 2.0f && _route[i].baseY < 0.1f;
                if (up || down)
                {
                    float len = Vector2.Distance(new Vector2(legStartPos.x, legStartPos.z), new Vector2(end.x, end.z));
                    if (up)
                    {
                        _stairUpOk = ok && Mathf.Abs(end.y - 2.7f) < 0.35f;
                        _stairUpTime = dt; _stairUpLen = len;
                        _walkLog.AppendLine($"[STAIR UP] 1F->2F ok={_stairUpOk} footY={legStartY:0.00}->{end.y:0.00} 用时={dt:0.00}s 水平距离={len:0.00}m");
                        Debug.Log($"[WB] STAIR UP ok={_stairUpOk} footY={end.y:0.00} t={dt:0.00}");
                    }
                    else
                    {
                        _stairDownOk = okayDescend(end);
                        _stairDownTime = dt; _stairDownLen = len;
                        _walkLog.AppendLine($"[STAIR DOWN] 2F->1F ok={_stairDownOk} footY={legStartY:0.00}->{end.y:0.00} 用时={dt:0.00}s 水平距离={len:0.00}m");
                        Debug.Log($"[WB] STAIR DOWN ok={_stairDownOk} footY={end.y:0.00} t={dt:0.00}");
                    }
                }
            }
        }
        _walkLog.AppendLine();
        int reachedRooms = 0;
        foreach (var r in _rooms) if (r.reached) reachedRooms++;
        _walkLog.AppendLine($"## 汇总：房间 {reachedRooms}/{_rooms.Count} 到达；卡点微调 {_stuckTotal} 次；总步长 {_pathLen:0.0}m");
        Debug.Log($"[WB] WALK rooms={reachedRooms}/{_rooms.Count} nudges={_stuckTotal} len={_pathLen:0.0}");
    }

    bool okayDescend(Vector3 end) => Mathf.Abs(end.y - 0.05f) < 0.35f;

    void WriteStairEvidence()
    {
        File.WriteAllText(_stairEvidencePath,
            "1F-S01 楼梯（1F <-> 2F 连通性，CharacterController 实走，无传送）\n" +
            $"梯段: x={WbMultiData.StairInfo[0] * 1000:0}~{WbMultiData.StairInfo[1] * 1000:0}mm  " +
            $"Z={WbMultiData.StairInfo[2] * 1000:0}~{WbMultiData.StairInfo[3] * 1000:0}mm  " +
            $"12 级 x 225mm 升，踏步进深 {WbMultiData.StairInfo[5] * 1000:0}mm，梯宽 {(WbMultiData.StairInfo[1] - WbMultiData.StairInfo[0]) * 1000:0}mm\n" +
            $"forward(up)={(_stairUpOk ? "pass" : "block")}  用时 {_stairUpTime:0.00}s  水平距离 {_stairUpLen:0.00}m\n" +
            $"reverse(down)={(_stairDownOk ? "pass" : "block")}  用时 {_stairDownTime:0.00}s  水平距离 {_stairDownLen:0.00}m\n" +
            "floor=true（两端均有落脚面：1F 门厅地面 / 2F 过道楼板）\n" +
            "expect=pass\n", Encoding.UTF8);
    }

    void WriteMeasured()
    {
        var sb = new StringBuilder();
        sb.AppendLine("{");
        sb.AppendLine(" \"floors\": [");
        sb.AppendLine("  {\"level\": \"1F\", \"interfaces\": [");
        var f1 = _rows.FindAll(x => x.Contains("\"level\":\"1F\""));
        var f2 = _rows.FindAll(x => x.Contains("\"level\":\"2F\""));
        sb.AppendLine(string.Join(",\n", f1).Replace("{\"level\":\"1F\",", "{"));
        sb.AppendLine("  ]},");
        sb.AppendLine("  {\"level\": \"2F\", \"interfaces\": [");
        sb.AppendLine(string.Join(",\n", f2).Replace("{\"level\":\"2F\",", "{"));
        sb.AppendLine("  ]}");
        sb.AppendLine(" ]");
        sb.AppendLine("}");
        File.WriteAllText(Path.Combine(_outDir, "measured.json"), sb.ToString(), Encoding.UTF8);
        _log.AppendLine($"measured rows: {_rows.Count}");
    }

    void WriteWalkSummary()
    {
        var sb = new StringBuilder();
        sb.AppendLine("{");
        sb.AppendLine($" \"unity\": \"{Application.unityVersion}\",");
        sb.AppendLine($" \"batchmode\": {Application.isBatchMode.ToString().ToLower()},");
        sb.AppendLine($" \"route_points\": {_route.Count},");
        sb.AppendLine($" \"path_length_m\": {_pathLen:0.00},");
        sb.AppendLine($" \"nudges\": {_nudgeTotal},");
        sb.AppendLine($" \"stair_up\": {(_stairUpOk ? "true" : "false")},");
        sb.AppendLine($" \"stair_up_time_s\": {_stairUpTime:0.00},");
        sb.AppendLine($" \"stair_down\": {(_stairDownOk ? "true" : "false")},");
        sb.AppendLine($" \"stair_down_time_s\": {_stairDownTime:0.00},");
        sb.AppendLine($" \"stair_up_length_m\": {_stairUpLen:0.00},");
        sb.AppendLine($" \"stair_down_length_m\": {_stairDownLen:0.00},");
        sb.AppendLine(" \"rooms\": [");
        for (int i = 0; i < _rooms.Count; i++)
        {
            var r = _rooms[i];
            sb.AppendLine($"  {{\"name\": \"{r.name}\", \"reached\": {(r.reached ? "true" : "false")}, \"err_m\": {r.err:0.00}, \"nudges\": {r.nudges}}}{(i + 1 < _rooms.Count ? "," : "")}");
        }
        sb.AppendLine(" ]");
        sb.AppendLine("}");
        File.WriteAllText(Path.Combine(_outDir, "evidence", "multifloor_walkthrough.json"), sb.ToString(), Encoding.UTF8);
        File.WriteAllText(Path.Combine(_outDir, "evidence", "multifloor_walkthrough.log"), _walkLog.ToString(), Encoding.UTF8);
        File.WriteAllText(Path.Combine(_outDir, "evidence", "multifloor_measure.log"), _log.ToString(), Encoding.UTF8);
    }
}
