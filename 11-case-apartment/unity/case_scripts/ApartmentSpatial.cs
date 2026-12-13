using System;
using System.Collections.Generic;
using UnityEngine;

/// <summary>
/// 案例的空间层：把白盒数据（WbRoomsData.cs，唯一数据源）铺成 Unity 几何，
/// 并提供"点/圆/线段 vs 墙"的解析查询。整条链路里**所有**穿墙判定都用这里，
/// 不依赖渲染、不依赖 NavMesh（batchmode -nographics 下也能完整运行）。
///
/// 坐标约定（与白盒 WbRooms.cs 完全一致）：
///   数据：图纸毫米，X 由西向东 0..14860，Z 由南向北 -995..22292；
///   世界：x = X/1000 - 7.43，z = Z/1000 - 11.6435，y 向上（米）。
/// 本类内部一律用世界米；出 metrics 时再转回图纸毫米。
/// </summary>
public sealed class ApartmentSpatial
{
    public const float WX0 = 7.43f;
    public const float WZ0 = 11.6435f;

    public static float Wx(float mm) { return mm / 1000f - WX0; }
    public static float Wz(float mm) { return mm / 1000f - WZ0; }
    public static float MmX(float worldX) { return (worldX + WX0) * 1000f; }
    public static float MmZ(float worldZ) { return (worldZ + WZ0) * 1000f; }

    // 楼板：与白盒 WbRooms.cs 的 Floor() 调用逐块一致（L 形楼板 + 入户外落脚面）
    static readonly float[] FloorRects = new float[]
    {
        0f, 10423f, -995f, 9927f,
        10187f, 14865f, 0f, 12995f,
        1626f, 7853f, 9631f, 22292f,
        7853f, 10430f, -995f, 12746f,
        7850f, 10500f, 12746f, 13450f,
    };

    public struct WallBox
    {
        public float X0, X1, Z0, Z1;   // 世界米（XZ 平面）
        public float Y0, Y1;           // 世界米
        public string Name;
    }

    public sealed class DoorInfo
    {
        public string Id;
        public string Kind;            // door / open / win
        public int Axis;               // 0=墙沿X（穿越沿Z，Line=Z）；1=墙沿Z（穿越沿X，Line=X）
        public float Line;             // 世界米
        public float At;               // 世界米
        public float Width;            // 世界米
        public string SpaceA, SpaceB;
        public bool Passable { get { return Kind != "win"; } }
    }

    public sealed class RoomInfo
    {
        public string Name;
        public float X0, X1, Z0, Z1;
        public float Area;
        public bool Contains(float x, float z) { return x >= X0 && x <= X1 && z >= Z0 && z <= Z1; }
    }

    public readonly List<WallBox> Walls = new List<WallBox>();
    public readonly List<WallBox> AllBoxes = new List<WallBox>();
    public readonly List<DoorInfo> Doors = new List<DoorInfo>();
    public readonly List<RoomInfo> Rooms = new List<RoomInfo>();

    public NavGrid Nav;
    public int BuiltBoxes;
    public int ColliderCount;
    public float NavRadius;          // 导航用胶囊半径（米）
    public float NavMargin;          // 导航额外余量（米）

    // ------------------------------------------------------------ 建几何

    /// <summary>按白盒数据铺墙/窗/过梁 + 楼板。与白盒 BuildWbRooms/WbRooms.BuildGeometry 同一套盒体。</summary>
    public void BuildGeometry(Transform parent)
    {
        var B = WbRoomsData.Boxes;
        var N = WbRoomsData.BoxNames;
        var root = new GameObject("Whitebox_5F").transform;
        root.SetParent(parent, false);

        for (int i = 0; i < N.Length; i++)
        {
            int k = i * 6;
            float x0 = B[k], x1 = B[k + 1], z0 = B[k + 2], z1 = B[k + 3];
            float y0 = B[k + 4] / 1000f, y1 = B[k + 5] / 1000f;
            float sx = (x1 - x0) / 1000f, sy = y1 - y0, sz = (z1 - z0) / 1000f;
            if (sx < 0.002f || sy < 0.002f || sz < 0.002f) continue;

            var g = GameObject.CreatePrimitive(PrimitiveType.Cube);
            g.name = N[i];
            g.transform.SetParent(root, false);
            g.transform.position = new Vector3(Wx((x0 + x1) / 2f), (y0 + y1) / 2f, Wz((z0 + z1) / 2f));
            g.transform.localScale = new Vector3(sx, sy, sz);
            BuiltBoxes++;

            var wb = new WallBox
            {
                X0 = Wx(x0), X1 = Wx(x1), Z0 = Wz(z0), Z1 = Wz(z1),
                Y0 = y0, Y1 = y1, Name = N[i]
            };
            AllBoxes.Add(wb);
            // 与白盒胶囊探测同口径：竖直范围与 [0, 1.79] 相交的盒体才算"挡人"
            if (wb.Y0 < 1.79f && wb.Y1 > 0.02f) Walls.Add(wb);
        }

        // 楼板：顶面压到 y=-0.02，避免与站在 y=0 的胶囊底发生物理接触误报
        for (int f = 0; f < FloorRects.Length; f += 4)
        {
            float x0 = FloorRects[f], x1 = FloorRects[f + 1], z0 = FloorRects[f + 2], z1 = FloorRects[f + 3];
            var g = GameObject.CreatePrimitive(PrimitiveType.Cube);
            g.name = "FLOOR_" + (f / 4);
            g.transform.SetParent(root, false);
            g.transform.position = new Vector3(Wx((x0 + x1) / 2f), -0.12f, Wz((z0 + z1) / 2f));
            g.transform.localScale = new Vector3((x1 - x0) / 1000f, 0.2f, (z1 - z0) / 1000f);
        }

        Physics.SyncTransforms();
        ColliderCount = parent.GetComponentsInChildren<Collider>().Length;
    }

    /// <summary>接口清单：由 scripts/run_case.py 从白盒 plan.json 生成的 CaseDoorData.cs。</summary>
    public void LoadInterfaces()
    {
        for (int i = 0; i < CaseDoorData.Count; i++)
        {
            int axis = CaseDoorData.Axis[i];
            float lineMm = CaseDoorData.Line[i], atMm = CaseDoorData.At[i], wMm = CaseDoorData.Width[i];
            Doors.Add(new DoorInfo
            {
                Id = CaseDoorData.Id[i],
                Kind = CaseDoorData.Kind[i],
                Axis = axis,
                Line = axis == 0 ? Wz(lineMm) : Wx(lineMm),
                At = axis == 0 ? Wx(atMm) : Wz(atMm),
                Width = wMm / 1000f,
                SpaceA = CaseDoorData.SpaceA[i],
                SpaceB = CaseDoorData.SpaceB[i],
            });
        }
    }

    /// <summary>15 个房间矩形：直接来自白盒 WbRoomsData.Rooms（毫米 → 世界）。</summary>
    public void LoadRooms()
    {
        var R = WbRoomsData.Rooms;
        var N = WbRoomsData.RoomNames;
        for (int i = 0; i < N.Length; i++)
        {
            int k = i * 4;
            var r = new RoomInfo
            {
                Name = N[i],
                X0 = Wx(R[k]), X1 = Wx(R[k + 1]), Z0 = Wz(R[k + 2]), Z1 = Wz(R[k + 3]),
            };
            r.Area = (r.X1 - r.X0) * (r.Z1 - r.Z0);
            Rooms.Add(r);
        }
        // 小房间优先：生活阳台在客厅矩形内，先命中阳台
        Rooms.Sort((a, b) => a.Area.CompareTo(b.Area));
    }

    public void BuildNav(float cellMeters)
    {
        // 网格按"通行半径 + 余量 + 5mm"生成：格子中心比实际钳制半径再宽松一点，
        // 保证沿格子中心走的折线在拐角处也不会低于实际碰撞半径。
        Nav = new NavGrid(this, cellMeters, NavRadius + NavMargin + 0.005f);
        Nav.Build();
    }

    // ------------------------------------------------------------ 查询

    /// <summary>圆心 (x,z) 半径 r 是否与任一墙块相交（2D，墙按竖直范围过滤）。</summary>
    public bool CircleBlocked(float x, float z, float r)
    {
        for (int i = 0; i < Walls.Count; i++)
        {
            var w = Walls[i];
            float cx = Mathf.Clamp(x, w.X0, w.X1);
            float cz = Mathf.Clamp(z, w.Z0, w.Z1);
            float dx = x - cx, dz = z - cz;
            if (dx * dx + dz * dz < r * r) return true;
        }
        return false;
    }

    /// <summary>返回挡路的墙块名字（诊断用；没有返回 null）。</summary>
    public string BlockingWall(float x, float z, float r)
    {
        for (int i = 0; i < Walls.Count; i++)
        {
            var w = Walls[i];
            float cx = Mathf.Clamp(x, w.X0, w.X1);
            float cz = Mathf.Clamp(z, w.Z0, w.Z1);
            float dx = x - cx, dz = z - cz;
            if (dx * dx + dz * dz < r * r) return w.Name;
        }
        return null;
    }

    /// <summary>穿墙深度（米）：圆与墙块的最小间隙的相反数，&lt;=0 表示没接触。校验口径。</summary>
    public float MaxPenetration(float x, float z, float r)
    {
        float worst = 0f;
        for (int i = 0; i < Walls.Count; i++)
        {
            var w = Walls[i];
            float cx = Mathf.Clamp(x, w.X0, w.X1);
            float cz = Mathf.Clamp(z, w.Z0, w.Z1);
            float dx = x - cx, dz = z - cz;
            float d = Mathf.Sqrt(dx * dx + dz * dz);
            float p = r - d;
            if (p > worst) worst = p;
        }
        return worst;
    }

    /// <summary>线段 p→q 对半径 r 的圆是否一直可通行。保守判定：把墙块按 r 膨胀后做线段-AABB 相交。</summary>
    public bool SegmentClear(Vector2 p, Vector2 q, float r)
    {
        for (int i = 0; i < Walls.Count; i++)
        {
            var w = Walls[i];
            if (SegmentAabb(p, q, w.X0 - r, w.X1 + r, w.Z0 - r, w.Z1 + r)) return false;
        }
        return true;
    }

    /// <summary>视线：线段是否被墙挡住（r=0.05 时只关心"有没有墙"，不关心贴墙）。</summary>
    public bool LineOfSight(Vector2 p, Vector2 q, float r)
    {
        return SegmentClear(p, q, r);
    }

    /// <summary>房间名；点落在过道/开放区等未命名空间时返回 null。</summary>
    public string RoomAt(float x, float z)
    {
        for (int i = 0; i < Rooms.Count; i++)
            if (Rooms[i].Contains(x, z)) return Rooms[i].Name;
        return null;
    }

    /// <summary>
    /// 门洞穿越判定：上一位置与当前位置跨过门洞中心线，且跨线点落在洞宽内。
    /// 位置用**图纸毫米**（x=X, y=Z）。穿越窗、墙时不返回。
    /// </summary>
    public DoorInfo Crossing(Vector2 prevMm, Vector2 curMm)
    {
        for (int i = 0; i < Doors.Count; i++)
        {
            var g = Doors[i];
            if (!g.Passable) continue;
            if (g.Axis == 0)
            {
                // 墙沿 X：沿 Z 穿越，Line 是 Z
                float a = prevMm.y - MmZ(g.Line);
                float b = curMm.y - MmZ(g.Line);
                if (a == 0f || b == 0f || (a > 0f) == (b > 0f)) continue;
                float t = a / (a - b);
                float x = prevMm.x + (curMm.x - prevMm.x) * t;
                if (Mathf.Abs(x - MmX(g.At)) <= g.Width * 1000f * 0.5f) return g;
            }
            else
            {
                // 墙沿 Z：沿 X 穿越，Line 是 X
                float a = prevMm.x - MmX(g.Line);
                float b = curMm.x - MmX(g.Line);
                if (a == 0f || b == 0f || (a > 0f) == (b > 0f)) continue;
                float t = a / (a - b);
                float z = prevMm.y + (curMm.y - prevMm.y) * t;
                if (Mathf.Abs(z - MmZ(g.At)) <= g.Width * 1000f * 0.5f) return g;
            }
        }
        return null;
    }

    /// <summary>窗洞穿越判定（白盒 6 条窗必须 block；跑到窗洞也算穿越）。</summary>
    public DoorInfo CrossingWindow(Vector2 prevMm, Vector2 curMm)
    {
        for (int i = 0; i < Doors.Count; i++)
        {
            var g = Doors[i];
            if (g.Kind != "win") continue;
            if (g.Axis == 0)
            {
                float a = prevMm.y - MmZ(g.Line);
                float b = curMm.y - MmZ(g.Line);
                if (a == 0f || b == 0f || (a > 0f) == (b > 0f)) continue;
                float t = a / (a - b);
                float x = prevMm.x + (curMm.x - prevMm.x) * t;
                if (Mathf.Abs(x - MmX(g.At)) <= g.Width * 1000f * 0.5f) return g;
            }
            else
            {
                float a = prevMm.x - MmX(g.Line);
                float b = curMm.x - MmX(g.Line);
                if (a == 0f || b == 0f || (a > 0f) == (b > 0f)) continue;
                float t = a / (a - b);
                float z = prevMm.y + (curMm.y - prevMm.y) * t;
                if (Mathf.Abs(z - MmZ(g.At)) <= g.Width * 1000f * 0.5f) return g;
            }
        }
        return null;
    }

    public static bool SegmentAabb(Vector2 p, Vector2 q, float x0, float x1, float z0, float z1)
    {
        // Liang-Barsky
        float t0 = 0f, t1 = 1f;
        float dx = q.x - p.x, dz = q.y - p.y;
        float[] pd = { -dx, dx, -dz, dz };
        float[] qd = { p.x - x0, x1 - p.x, p.y - z0, z1 - p.y };
        for (int i = 0; i < 4; i++)
        {
            if (Mathf.Abs(pd[i]) < 1e-9f)
            {
                if (qd[i] < 0f) return false;
            }
            else
            {
                float t = qd[i] / pd[i];
                if (pd[i] < 0f) { if (t > t1) return false; if (t > t0) t0 = t; }
                else { if (t < t0) return false; if (t < t1) t1 = t; }
            }
        }
        return t0 <= t1;
    }

    /// <summary>导航/移动的碰撞钳制：把一次位移拆成小步，逐段用解析圆-墙检测；被挡则尝试单轴滑动。</summary>
    public static Vector2 MoveClamped(ApartmentSpatial sp, Vector2 from, Vector2 to, float radius)
    {
        Vector2 delta = to - from;
        float dist = delta.magnitude;
        if (dist < 1e-6f) return from;
        int steps = Mathf.Max(1, Mathf.CeilToInt(dist / 0.04f));
        Vector2 cur = from;
        Vector2 step = delta / steps;
        for (int s = 0; s < steps; s++)
        {
            Vector2 next = cur + step;
            if (!sp.CircleBlocked(next.x, next.y, radius)) { cur = next; continue; }
            Vector2 slideX = new Vector2(next.x, cur.y);
            if (!sp.CircleBlocked(slideX.x, slideX.y, radius)) { cur = slideX; continue; }
            Vector2 slideZ = new Vector2(cur.x, next.y);
            if (!sp.CircleBlocked(slideZ.x, slideZ.y, radius)) { cur = slideZ; continue; }
            break;
        }
        return cur;
    }
}
