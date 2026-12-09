using System.Collections;
using System.Collections.Generic;
using System.IO;
using UnityEngine;

/// <summary>
/// 整层白盒（幸福里 5-2002）：按横向 14860 / 纵向 12995 两条真实尺寸链布置
/// 4 道外墙 + 6 道主隔墙，每道墙开一个门洞，再逐接口双向胶囊扫掠实测。
///
/// 坐标约定（全程只有这一套）：
///   · 尺寸链坐标（local）：x ∈ [0, W]，z ∈ [0, D]，原点在平面图左下角；
///     尺寸链给出的分格线是"墙的边线"，墙 = 相邻两条边线之间的那段；
///   · 世界坐标（world）：x = localX - W/2，z = localZ - D/2。
///   墙、门洞、探测点一律先用 local 定义，最后统一经 Local() 转 world，
///   绝不在某一层里偷偷再减一次半宽/半深。
/// </summary>
public class WbMap : MonoBehaviour
{
    const float W = 14.86f, D = 12.995f, H = 2.8f;
    const float DoorTop = 2.1f;   // 门洞上沿，2.1~2.8 为过梁
    const float R = 0.3f;         // 胶囊半径
    const float Clearance = 0.65f; // 探测点离墙中心线的距离（> 半墙厚 + 半径 + 余量）

    // 尺寸链分格线（米）
    // X: 0 |240| 2185 |300| 7460 |235| 3390 |240| 810 | 14860
    static readonly float[] X =
    {
        0f, 0.24f, 2.425f, 2.725f, 10.185f, 10.42f, 13.81f, 14.05f, 14.86f
    };
    // Z: 0 |240| 2900 |105| 1480 |110| 1490 |215| 3390 |235| 2590 |240| 12995
    static readonly float[] Z =
    {
        0f, 0.24f, 3.14f, 3.245f, 4.725f, 4.835f, 6.325f, 6.54f, 9.93f, 10.165f, 12.755f, 12.995f
    };

    readonly List<string> _rows = new List<string>();
    string _dir;

    // 只在 WbMap 场景启动（同工程还有 WbFull / WbSlice，各自只服务自己的场景）
    [RuntimeInitializeOnLoadMethod(RuntimeInitializeLoadType.AfterSceneLoad)]
    static void Boot()
    {
        if (UnityEngine.SceneManagement.SceneManager.GetActiveScene().name != "WbMap") return;
        if (FindObjectOfType<WbMap>() != null) return;
        new GameObject("WbMap").AddComponent<WbMap>();
    }

    // local -> world 的唯一换算入口
    static Vector3 Local(float x, float y, float z) => new Vector3(x - W / 2f, y, z - D / 2f);

    static void Box(string n, Vector3 pos, Vector3 size)
    {
        var g = GameObject.CreatePrimitive(PrimitiveType.Cube);
        g.name = n; g.transform.position = pos; g.transform.localScale = size;
    }

    // 墙段：alongX=true 表示沿 X 延伸（横墙），x∈[x0,x1]、z∈[z0,z1] 均为 local
    void Wall(string name, bool alongX, float x0, float x1, float z0, float z1, float doorAt, float door)
    {
        var t = alongX ? (z1 - z0) : (x1 - x0);     // 墙厚
        var line = alongX ? (z0 + z1) / 2f : (x0 + x1) / 2f;  // 墙中心线（local）
        var a0 = alongX ? x0 : z0;
        var a1 = alongX ? x1 : z1;

        var dL = doorAt - door / 2f;
        var dR = doorAt + door / 2f;
        if (dL - a0 > 0.01f) Part(name + "_A", alongX, line, (a0 + dL) / 2f, dL - a0, H / 2f, H, t);
        if (a1 - dR > 0.01f) Part(name + "_B", alongX, line, (dR + a1) / 2f, a1 - dR, H / 2f, H, t);

        var lintelH = H - DoorTop;
        if (lintelH > 0.01f)
            Part(name + "_L", alongX, line, doorAt, door, DoorTop + lintelH / 2f, lintelH, t);
    }

    // along：墙的延伸方向上的位置；line：墙中心线；cy/h：竖向
    void Part(string n, bool alongX, float line, float along, float len, float cy, float h, float t)
    {
        var pos = alongX ? Local(along, cy, line) : Local(line, cy, along);
        var size = alongX ? new Vector3(len, h, t) : new Vector3(t, h, len);
        Box(n, pos, size);
    }

    // 接口探测：alongX 表示墙沿 X（穿墙方向为 Z），line 为墙中心线，along 为洞口中心
    void Probe(string id, bool alongX, float line, float along, float door)
    {
        var center = alongX ? Local(along, 0.9f, line) : Local(line, 0.9f, along);
        var dir = alongX ? Vector3.forward : Vector3.right;
        var a = center - dir * Clearance;
        var b = center + dir * Clearance;
        var dist = Clearance * 2f;

        var hitF = Physics.CapsuleCast(a, a, R, dir, out var hf, dist);
        var hitR = Physics.CapsuleCast(b, b, R, -dir, out var hr, dist);
        var floorOk = Physics.Raycast(new Vector3(center.x, 2f, center.z), Vector3.down, 3f);
        var f = hitF ? "block" : "pass";
        var r = hitR ? "block" : "pass";
        if (hitF) Debug.Log($"[WBMAP] {id} forward 被 {hf.collider.name} 挡住 @{hf.distance:0.000}");
        if (hitR) Debug.Log($"[WBMAP] {id} reverse 被 {hr.collider.name} 挡住 @{hr.distance:0.000}");

        File.WriteAllText(Path.Combine(_dir, "evidence", $"5F-{id}.txt"),
            $"{id} forward={f} reverse={r} floor={floorOk} 门洞={door:0.00}m 中心=({along:0.000},{line:0.000})");
        _rows.Add($"{{\"level\":\"5F\",\"id\":\"{id}\",\"forward\":\"{f}\",\"reverse\":\"{r}\",\"floor\":{floorOk.ToString().ToLower()},\"evidence\":\"evidence/5F-{id}.txt\"}}");
    }

    // 反向自检：每道墙在"没有门洞"的位置必须判 block。
    // 只写日志、不写 measured.json，用来证明"pass"不是因为碰撞体缺失而空过。
    void Sanity()
    {
        var cases = new (string name, bool alongX, float line, float along)[]
        {
            ("N外墙", true, 12.875f, 2.0f), ("S外墙", true, 0.12f, 12.0f),
            ("W外墙", false, 0.12f, 2.0f),  ("E外墙", false, 13.93f, 2.0f),
            ("V1", false, 2.575f, 2.0f),    ("V2", false, 10.3025f, 2.0f),
            ("H1", true, 3.1925f, 2.0f),    ("H2", true, 4.78f, 2.0f),
            ("H3", true, 6.4325f, 2.0f),    ("H4", true, 10.0475f, 2.0f),
        };
        var ok = 0;
        foreach (var c in cases)
        {
            var center = c.alongX ? Local(c.along, 0.9f, c.line) : Local(c.line, 0.9f, c.along);
            var dir = c.alongX ? Vector3.forward : Vector3.right;
            var hit = Physics.CapsuleCast(center - dir * Clearance, center - dir * Clearance, R, dir, Clearance * 2f);
            if (hit) ok++;
            Debug.Log($"[WBMAP] SOLID {c.name} {(hit ? "block" : "LEAK")} (expect block)");
        }
        Debug.Log($"[WBMAP] 实墙自检 {ok}/{cases.Length} 判阻挡");
    }

    IEnumerator Start()
    {
        _dir = Path.Combine(Application.persistentDataPath, "wbmap");
        Directory.CreateDirectory(Path.Combine(_dir, "evidence"));

        Box("Floor", new Vector3(0, -0.1f, 0), new Vector3(W, 0.2f, D));

        // —— 外墙 4 道（分格线两端：0 与墙厚） ——
        Wall("S外墙", true, 0f, W, Z[0], Z[1], 6.0f, 1.2f);            // 0.00~0.24
        Wall("N外墙", true, 0f, W, Z[10], Z[11], 6.0f, 1.0f);          // 12.755~12.995
        Wall("W外墙", false, X[0], X[1], 0f, D, 8.0f, 1.0f);           // 0.00~0.24
        Wall("E外墙", false, X[6], X[7], 0f, D, 8.0f, 1.0f);           // 13.81~14.05（东侧 810 为外挂平台）

        // —— 主隔墙 6 道（每条尺寸链上"墙"的那一段） ——
        Wall("V1", false, X[2], X[3], Z[1], Z[10], 5.6f, 0.9f);        // 2.425~2.725
        Wall("V2", false, X[4], X[5], Z[1], Z[10], 5.6f, 0.9f);        // 10.185~10.42
        Wall("H1", true, X[1], X[6], Z[2], Z[3], 6.0f, 0.9f);          // 3.14~3.245
        Wall("H2", true, X[1], X[6], Z[4], Z[5], 6.0f, 0.9f);          // 4.725~4.835
        Wall("H3", true, X[1], X[6], Z[6], Z[7], 6.0f, 0.9f);          // 6.325~6.54
        Wall("H4", true, X[1], X[6], Z[8], Z[9], 6.0f, 0.9f);          // 9.93~10.165

        yield return null; yield return null; yield return null;
        Physics.SyncTransforms();
        Sanity();

        // 接口清单：4 外墙 + 6 主隔墙，各一个门洞
        Probe("I01", true, 12.875f, 6.0f, 1.0f);    // N 外墙
        Probe("I02", true, 0.12f, 6.0f, 1.2f);      // S 外墙
        Probe("I03", false, 13.93f, 8.0f, 1.0f);    // E 外墙（通东侧平台）
        Probe("I04", false, 0.12f, 8.0f, 1.0f);     // W 外墙
        Probe("I05", false, 2.575f, 5.6f, 0.9f);    // V1
        Probe("I06", false, 10.3025f, 5.6f, 0.9f);  // V2
        Probe("I07", true, 3.1925f, 6.0f, 0.9f);    // H1
        Probe("I08", true, 4.78f, 6.0f, 0.9f);      // H2
        Probe("I09", true, 6.4325f, 6.0f, 0.9f);    // H3
        Probe("I10", true, 10.0475f, 6.0f, 0.9f);   // H4

        File.WriteAllText(Path.Combine(_dir, "measured.json"), "[\n" + string.Join(",\n", _rows) + "\n]");
        Debug.Log($"[WBMAP] {_rows.Count} interfaces written to {_dir}");
        Application.Quit();
    }
}
