using System.Collections;
using System.Collections.Generic;
using System.IO;
using UnityEngine;

/// <summary>整层白盒：用尺寸链做外轮廓与主隔墙，按网格生成房间、门洞与窗，双向实测。</summary>
public class WbFull : MonoBehaviour
{
    const float W = 14.86f, D = 12.995f, T = 0.2f, H = 2.8f;
    readonly List<string> _rows = new List<string>();
    string _dir;

    [RuntimeInitializeOnLoadMethod(RuntimeInitializeLoadType.AfterSceneLoad)]
    static void Boot() => new GameObject("WbFull").AddComponent<WbFull>();

    static void Box(string n, Vector3 p, Vector3 s)
    {
        var go = GameObject.CreatePrimitive(PrimitiveType.Cube);
        go.name = n; go.transform.position = p; go.transform.localScale = s;
    }

    // 带门洞的墙：沿 X 或 Z
    // 带门洞的墙：三段布置（左段 / 右段 / 过梁），gapCenter 相对墙中心
    void WallWithGap(string name, Vector3 center, bool alongX, float len, float gapCenter, float gap)
    {
        var t = T;
        var gapL = gapCenter - gap / 2f;   // 洞口左边界
        var gapR = gapCenter + gap / 2f;   // 洞口右边界
        var half = len / 2f;

        var leftLen = gapL + half;                 // 从 -half 到 gapL
        var rightLen = half - gapR;                // 从 gapR 到 +half
        var leftCx = (-half + gapL) / 2f;
        var rightCx = (gapR + half) / 2f;

        if (leftLen > 0.01f)
            Place(name + "_L", center, alongX, leftCx, leftLen, H, 0f);
        if (rightLen > 0.01f)
            Place(name + "_R", center, alongX, rightCx, rightLen, H, 0f);

        // 过梁：2.1m 到层高
        var lintelH = H - 2.1f;
        if (lintelH > 0.01f)
            Place(name + "_Lintel", center, alongX, gapCenter, gap, lintelH, 2.1f + lintelH / 2f - H / 2f);
    }

    // offsetXZ: 沿墙方向的偏移；yCenterOffset: 相对墙中心的 Y 偏移
    void Place(string n, Vector3 center, bool alongX, float offsetXZ, float lenXZ, float height, float yCenterOffset)
    {
        var pos = center + (alongX ? new Vector3(offsetXZ, yCenterOffset, 0) : new Vector3(0, yCenterOffset, offsetXZ));
        var size = alongX ? new Vector3(lenXZ, height, T) : new Vector3(T, height, lenXZ);
        Box(n, pos, size);
    }

    IEnumerator Start()
    {
        _dir = Path.Combine(Application.persistentDataPath, "wbfull");
        Directory.CreateDirectory(Path.Combine(_dir, "evidence"));

        Box("Floor", new Vector3(0, -0.1f, 0), new Vector3(W, 0.2f, D));

        // 外墙（四面），南北墙各开 2 个门/窗，东西墙各 1 个
        WallWithGap("N", new Vector3(0, H / 2, D / 2), true, W, -1.6f, 0.9f);   // 远离 P1 隔墙
        WallWithGap("S", new Vector3(0, H / 2, -D / 2), true, W, 4.0f, 1.8f);
        WallWithGap("E", new Vector3(W / 2, H / 2, 0), false, D, -3.5f, 1.2f);
        WallWithGap("W", new Vector3(-W / 2, H / 2, 0), false, D, 3.5f, 1.2f);

        // 主隔墙：纵向 2 道，横向 2 道（按尺寸链分段近似）
        WallWithGap("P1", new Vector3(-W / 2 + 4.45f, H / 2, 0), false, D, 2.0f, 0.9f);
        WallWithGap("P2", new Vector3(-W / 2 + 6.43f, H / 2, 0), false, D, -2.5f, 0.9f);
        WallWithGap("P3", new Vector3(0, H / 2, -D / 2 + 5.74f), true, W, 2.0f, 0.9f);
        WallWithGap("P4", new Vector3(0, H / 2, -D / 2 + 9.14f), true, W, -3.5f, 0.9f);

        yield return null; yield return null; yield return null;

        // 接口清单（期望）：与建出来的洞一一对应
        var plan = new List<string[]>
        {
            new[]{"I01","N门","1.2"},
            new[]{"I02","S阳台门","1.8"},
            new[]{"I03","E窗","1.2"},
            new[]{"I04","W窗","1.2"},
            new[]{"I05","P1门","0.9"},
            new[]{"I06","P2门","0.9"},
            new[]{"I07","P3门","0.9"},
            new[]{"I08","P4门","0.9"},
        };

        var probes = new (string id, Vector3 a, Vector3 b, string expect)[]
        {
            ("I01", new Vector3(-1.6f, 0.9f, D/2 - 0.8f), new Vector3(-1.6f, 0.9f, D/2 + 0.8f), "pass"),
            ("I02", new Vector3(4.0f, 0.9f, -D/2 - 0.8f), new Vector3(4.0f, 0.9f, -D/2 + 0.8f), "pass"),
            ("I03", new Vector3(W/2 - 0.8f, 0.9f, -3.5f), new Vector3(W/2 + 0.8f, 0.9f, -3.5f), "pass"),
            ("I04", new Vector3(-W/2 - 0.8f, 0.9f, 3.5f), new Vector3(-W/2 + 0.8f, 0.9f, 3.5f), "pass"),
            // 内墙：沿 X 穿墙（P1/P2 是纵向墙）
            ("I05", new Vector3(-W/2 + 4.45f - 0.8f, 0.9f, 2.0f), new Vector3(-W/2 + 4.45f + 0.8f, 0.9f, 2.0f), "pass"),
            ("I06", new Vector3(-W/2 + 6.43f - 0.8f, 0.9f, -2.5f), new Vector3(-W/2 + 6.43f + 0.8f, 0.9f, -2.5f), "pass"),
            // 内墙：沿 Z 穿墙（P3/P4 是横向墙）
            ("I07", new Vector3(2.0f, 0.9f, -D/2 + 5.74f - 0.8f), new Vector3(2.0f, 0.9f, -D/2 + 5.74f + 0.8f), "pass"),
            ("I08", new Vector3(-3.5f, 0.9f, -D/2 + 9.14f - 0.8f), new Vector3(-3.5f, 0.9f, -D/2 + 9.14f + 0.8f), "pass"),
        };

        var r = 0.3f;
        foreach (var p in probes)
        {
            var dir = (p.b - p.a).normalized;
            var blocked = Physics.CapsuleCast(p.a, p.a, r, dir, Vector3.Distance(p.a, p.b));
            var rev = Physics.CapsuleCast(p.b, p.b, r, -dir, Vector3.Distance(p.a, p.b));
            var floorOk = Physics.Raycast(new Vector3((p.a.x + p.b.x) / 2, 2.0f, (p.a.z + p.b.z) / 2), Vector3.down, 3f);
            if (p.id == "I01" || p.id == "I02")
            {
                var hitsF = Physics.RaycastAll(p.a, dir, 3f);
                var hitsR = Physics.RaycastAll(p.b, -dir, 3f);
                Debug.Log($"[WBDBG] {p.id} fwdHits=" + string.Join(",", System.Array.ConvertAll(hitsF, h => h.collider.name + "@" + h.distance.ToString("0.00"))));
                Debug.Log($"[WBDBG] {p.id} revHits=" + string.Join(",", System.Array.ConvertAll(hitsR, h => h.collider.name + "@" + h.distance.ToString("0.00"))));
            }
            var fwdStr = blocked ? "block" : "pass";
            var revStr = rev ? "block" : "pass";
            File.WriteAllText(Path.Combine(_dir, "evidence", $"5F-{p.id}.txt"),
                $"{p.id} {p.expect} forward={fwdStr} reverse={revStr} floor={floorOk}");
            _rows.Add($"{{\"level\":\"5F\",\"id\":\"{p.id}\",\"forward\":\"{fwdStr}\",\"reverse\":\"{revStr}\",\"floor\":{floorOk.ToString().ToLower()},\"evidence\":\"evidence/5F-{p.id}.txt\"}}");
        }

        File.WriteAllText(Path.Combine(_dir, "measured.json"), "[\n" + string.Join(",\n", _rows) + "\n]");
        Debug.Log($"[WB] full floor written {_dir}");
        Application.Quit();
    }
}
