using System.Collections;
using System.Collections.Generic;
using System.IO;
using UnityEngine;

/// <summary>
/// 幸福里 5-2002 五层：15 个真实房间的整层白盒。
/// 几何、接口全部来自 spec.py 唯一数据源（WbRoomsData.cs 自动生成）。
///
/// 坐标：数据用毫米，X 由西向东 0..14860，Z 由南向北 -995..22292；
/// 世界坐标 x = X/1000 - 7.43，z = Z/1000 - 11.6435。
/// 墙、门洞、探测点一律经 Local() 换算，任何地方都不再私加半墙厚。
/// </summary>
public class WbRooms : MonoBehaviour
{
    const float R = 0.3f;          // 胶囊半径
    const float ProbeY = 0.9f;     // 探测高度
    const float Clearance = 0.65f; // 探测点离墙中心线

    static float Wx(float x) => x / 1000f - 7.43f;
    static float Wz(float z) => z / 1000f - 11.6435f;
    static Vector3 Local(float x, float y, float z) => new Vector3(Wx(x), y, Wz(z));

    readonly List<string> _rows = new List<string>();
    string _dir;

    [RuntimeInitializeOnLoadMethod(RuntimeInitializeLoadType.AfterSceneLoad)]
    static void Boot()
    {
        // 同工程里还有 WbMap / WbFull / WbSlice，各自只服务自己的场景
        if (UnityEngine.SceneManagement.SceneManager.GetActiveScene().name != "WbRooms") return;
        if (FindObjectOfType<WbRooms>() != null) return;   // 防重复实例
        new GameObject("WbRooms").AddComponent<WbRooms>();
    }

    static void Box(string n, Vector3 c, Vector3 s)
    {
        var g = GameObject.CreatePrimitive(PrimitiveType.Cube);
        g.name = n;
        g.transform.position = c;
        g.transform.localScale = s;
    }

    void BuildGeometry()
    {
        // 楼板（分四块拼出 L 形楼板）
        Floor("Floor_L", 0, 10423, -995, 9927);
        Floor("Floor_R", 10187, 14865, 0, 12995);
        Floor("Floor_U", 1626, 7853, 9631, 22292);
        Floor("Floor_M", 7853, 10430, -995, 12746);
        Floor("Floor_Landing", 7850, 10500, 12746, 13450);   // 入户门外公共走道（入户门的落脚面）

        var B = WbRoomsData.Boxes;
        var N = WbRoomsData.BoxNames;
        for (int i = 0; i < N.Length; i++)
        {
            int k = i * 6;
            float x0 = B[k], x1 = B[k + 1], z0 = B[k + 2], z1 = B[k + 3], y0 = B[k + 4], y1 = B[k + 5];
            var c = Local((x0 + x1) / 2f, (y0 + y1) / 2000f, (z0 + z1) / 2f);
            var s = new Vector3((x1 - x0) / 1000f, (y1 - y0) / 1000f, (z1 - z0) / 1000f);
            if (s.x < 0.001f || s.y < 0.001f || s.z < 0.001f) continue;
            Box(N[i], c, s);
        }

        // 房间标签（仅空物体，便于在场景里区分 15 个房间）
        var R4 = WbRoomsData.Rooms;
        var RN = WbRoomsData.RoomNames;
        for (int i = 0; i < RN.Length; i++)
        {
            int k = i * 4;
            var g = new GameObject("ROOM_" + RN[i]);
            g.transform.position = Local((R4[k] + R4[k + 1]) / 2f, 0.02f, (R4[k + 2] + R4[k + 3]) / 2f);
        }
    }

    void Floor(string n, float x0, float x1, float z0, float z1)
    {
        Box(n, Local((x0 + x1) / 2f, -0.1f, (z0 + z1) / 2f),
            new Vector3((x1 - x0) / 1000f, 0.2f, (z1 - z0) / 1000f));
    }

    // 一次探测：垂直穿墙，双向胶囊扫掠 + 落脚面
    void Probe(string id, int axis, float line, float at, float expectPass, float width)
    {
        Vector3 center = axis == 0 ? Local(at, ProbeY, line) : Local(line, ProbeY, at);
        Vector3 dir = axis == 0 ? Vector3.forward : Vector3.right;
        Vector3 up = Vector3.up * R;
        Vector3 a = center - dir * Clearance;
        Vector3 b = center + dir * Clearance;
        float dist = Clearance * 2f;

        bool hitF = Physics.CapsuleCast(a + up, a - up, R, dir, out var hf, dist);
        bool hitR = Physics.CapsuleCast(b + up, b - up, R, -dir, out var hr, dist);
        bool floorOk = Physics.Raycast(new Vector3(center.x, 2f, center.z), Vector3.down, 4f);

        string f = hitF ? "block" : "pass";
        string r = hitR ? "block" : "pass";
        if (hitF) Debug.Log($"[ROOMS] {id} forward 被 {hf.collider.name} 挡住 @{hf.distance:0.000}");
        if (hitR) Debug.Log($"[ROOMS] {id} reverse 被 {hr.collider.name} 挡住 @{hr.distance:0.000}");

        string file = $"evidence/{id}.txt";
        File.WriteAllText(Path.Combine(_dir, file),
            $"{id}\n" +
            $"axis={(axis == 0 ? "墙沿X(探测沿Z)" : "墙沿Z(探测沿X)")}  墙中心线={(line / 1000f):0.000}m  洞口中心={(at / 1000f):0.000}m  洞口宽={(width / 1000f):0.000}m\n" +
            $"探测: CapsuleCast r=0.300 y=0.900 起止=中心±0.650m\n" +
            $"forward={f}  reverse={r}  floor={floorOk}\n" +
            $"forward hit={(hitF ? hf.collider.name + " @" + hf.distance.ToString("0.000") : "-")}\n" +
            $"reverse hit={(hitR ? hr.collider.name + " @" + hr.distance.ToString("0.000") : "-")}\n" +
            $"expect={(expectPass > 0.5f ? "pass" : "block")}\n");

        _rows.Add($"{{\"level\":\"5F\",\"id\":\"{id}\",\"forward\":\"{f}\",\"reverse\":\"{r}\"," +
                  $"\"floor\":{floorOk.ToString().ToLower()},\"evidence\":\"{file}\"}}");
    }

    // 反向自检：实墙必须挡住，证明“pass”不是因为碰撞体缺失
    void SolidCheck()
    {
        var S = WbRoomsData.Solids;
        var N = WbRoomsData.SolidNames;
        int ok = 0;
        var log = new List<string>();
        for (int i = 0; i < N.Length; i++)
        {
            int k = i * 3;
            int axis = (int)S[k];
            float line = S[k + 1], at = S[k + 2];
            Vector3 center = axis == 0 ? Local(at, ProbeY, line) : Local(line, ProbeY, at);
            Vector3 dir = axis == 0 ? Vector3.forward : Vector3.right;
            Vector3 up = Vector3.up * R;
            Vector3 a = center - dir * Clearance;
            bool hit = Physics.CapsuleCast(a + up, a - up, R, dir, out var h, Clearance * 2f);
            if (hit) ok++;
            var txt = $"{N[i]} {(hit ? "block" : "LEAK")} (expect block) hit={(hit ? h.collider.name : "-")} @" +
                      $"({Wx(at):0.00},{Wz(line):0.00})";
            log.Add(txt);
            Debug.Log("[ROOMS] SOLID " + txt);
        }
        File.WriteAllText(Path.Combine(_dir, "evidence/5F-SOLID-selftest.txt"),
            "实墙反向自检（必须全部 block）\n" + string.Join("\n", log) +
            $"\n合计 {ok}/{N.Length} 判阻挡\n");
        Debug.Log($"[ROOMS] 实墙自检 {ok}/{N.Length}");
    }

    IEnumerator Start()
    {
        _dir = Path.Combine(Application.persistentDataPath, "wbrooms");
        Directory.CreateDirectory(Path.Combine(_dir, "evidence"));

        BuildGeometry();
        yield return null; yield return null; yield return null;
        Physics.SyncTransforms();

        // 诊断：碰撞体数量
        var all = FindObjectsOfType<Collider>();
        Debug.Log($"[ROOMS] DIAG colliders={all.Length}");

        SolidCheck();

        var P = WbRoomsData.Probes;
        for (int i = 0; i < WbRoomsData.ProbeIds.Length; i++)
        {
            int k = i * 6;
            Probe(WbRoomsData.ProbeIds[i], (int)P[k + 0], P[k + 1], P[k + 2], P[k + 4], P[k + 5]);
        }

        File.WriteAllText(Path.Combine(_dir, "measured.json"),
            "[\n" + string.Join(",\n", _rows) + "\n]");
        Debug.Log($"[ROOMS] {_rows.Count} interfaces -> {_dir}");
        Application.Quit();
    }
}
