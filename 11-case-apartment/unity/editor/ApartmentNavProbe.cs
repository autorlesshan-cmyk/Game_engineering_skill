using System.Collections.Generic;
using UnityEditor;
using UnityEngine;

/// <summary>
/// 导航/几何探针（编辑器批处理，只读场景不打包）：
///
///   Unity -batchmode -nographics -quit -projectPath &lt;proj&gt; \
///         -executeMethod ApartmentNavProbe.Run -logFile probe.log
///
/// 用来在不开播放器的情况下核对：关键点是否可走、A* 路径是否穿门洞、
/// 平滑后的线段是否与墙相交。产出的 [NAV] 行可以直接进 evidence。
/// </summary>
public static class ApartmentNavProbe
{
    public static void Run()
    {
        var sp = new ApartmentSpatial { NavRadius = 0.30f, NavMargin = 0.02f };
        var root = new GameObject("Probe");
        sp.BuildGeometry(root.transform);
        sp.LoadInterfaces();
        sp.LoadRooms();
        sp.BuildNav(0.05f);

        Debug.Log(string.Format("[NAV] grid={0}x{1} walkable={2} walls={3} boxes={4} colliders={5}",
            sp.Nav.NX, sp.Nav.NZ, sp.Nav.WalkableCount, sp.Walls.Count, sp.BuiltBoxes, sp.ColliderCount));

        // 关键点：门框附近 / 房间中心 / 玩家卡点
        ProbePoint(sp, "公卫中心", 13689f, 7571.5f);
        ProbePoint(sp, "玩家卡点", 13118.21f, 6700.785f);
        ProbePoint(sp, "D04门中心", 13062f, 6564f);
        ProbePoint(sp, "D04门东侧1.2m", 13262f, 6564f);
        ProbePoint(sp, "电竞房中心", 13137f, 4761f);

        ProbePath(sp, "公卫中心", 13689f, 7571.5f, "电竞房中心", 13137f, 4761f);
        ProbePath(sp, "玩家卡点", 13118.21f, 6700.785f, "电竞房中心", 13137f, 4761f);
        ProbePath(sp, "洗手区", 11535.5f, 7571.5f, "电竞房", 13137f, 4761f);
        ProbePath(sp, "入户", 9037.5f, 11231.5f, "主卫", 3913f, 20714.5f);
        ProbePath(sp, "次卫门M2", 3727.978f, 11429.16f, "玩家终点", 2664f, 10396f);
        ProbePath(sp, "次卫门M4", 3731f, 11415f, "玩家终点", 2664f, 10396f);
        ProbePath(sp, "次卫内", 3410.5f, 10611f, "玩家终点", 2664f, 10396f);
        EditorApplication.Exit(0);
    }

    static Vector2 W(float xmm, float zmm)
    {
        return new Vector2(ApartmentSpatial.Wx(xmm), ApartmentSpatial.Wz(zmm));
    }

    static void ProbePoint(ApartmentSpatial sp, string name, float xmm, float zmm)
    {
        var p = W(xmm, zmm);
        bool blocked = sp.CircleBlocked(p.x, p.y, 0.32f);
        float pen = sp.MaxPenetration(p.x, p.y, 0.30f);
        Debug.Log(string.Format("[NAV] point {0} mm=({1:0},{2:0}) blocked(r=0.32)={3} penetration(r=0.30)={4:0.000}m",
            name, xmm, zmm, blocked, pen));
    }

    static void ProbePath(ApartmentSpatial sp, string an, float ax, float az, string bn, float bx, float bz)
    {
        var a = W(ax, az);
        var b = W(bx, bz);
        var path = sp.Nav.FindPath(a, b);
        float len = 0f;
        bool clear = true;
        for (int i = 0; i < path.Count - 1; i++)
        {
            len += Vector2.Distance(path[i], path[i + 1]);
            if (!sp.SegmentClear(path[i], path[i + 1], 0.32f)) clear = false;
        }
        var sb = new System.Text.StringBuilder();
        for (int i = 0; i < path.Count && i < 12; i++)
            sb.Append(string.Format("({0:0.00},{1:0.00}) ", path[i].x, path[i].y));
        Debug.Log(string.Format("[NAV] path {0}->{1} points={2} len={3:0.00}m segmentClear={4} | {5}",
            an, bn, path.Count, len, clear, sb));
        Debug.Log(string.Format("[NAV] direct clear {0}->{1} = {2}",
            an, bn, sp.SegmentClear(a, b, 0.32f)));
        // 解析采样（和移动钳制同口径）：整条折线上是否存在圆心离墙 <0.32 的点
        bool exact = true;
        int bad = 0;
        for (int i = 0; i < path.Count - 1; i++)
        {
            float d = Vector2.Distance(path[i], path[i + 1]);
            int n = Mathf.Max(1, Mathf.CeilToInt(d / 0.02f));
            for (int k = 0; k <= n; k++)
            {
                Vector2 q = Vector2.Lerp(path[i], path[i + 1], k / (float)n);
                if (sp.CircleBlocked(q.x, q.y, 0.32f)) { exact = false; bad++; }
            }
        }
        Debug.Log(string.Format("[NAV] exact-sampled clear {0}->{1} = {2} (bad samples {3})", an, bn, exact, bad));
    }
}
