using System;
using System.Collections.Generic;
using UnityEngine;

/// <summary>
/// 白盒空间上的 2D 可行走网格 + A*。
///
/// 为什么自己做导航：案例要求在 batchmode -nographics 下跑完整链路，且怪物必须**真的穿过门洞**。
/// 白盒没有烘焙 NavMesh（上游 8 怪同屏测试里 NavMeshAgent 也是回退成直线移动，直接穿墙）。
/// 这里用白盒盒体数据生成"半径感知的可行走网格"，A* 出来的路径天然只走门洞/开放边；
/// 再叠一层解析碰撞钳制，保证任何一帧都不会穿墙。
///
/// 网格坐标 = 世界 XZ（米），cell 默认 50mm。格子中心可行走 = 胶囊圆不与任何墙块相交。
/// </summary>
public sealed class NavGrid
{
    public readonly float Cell;
    public readonly int NX, NZ;
    public readonly float MinX, MinZ;
    public readonly byte[] Walk;
    public readonly float Radius;
    public int WalkableCount;

    readonly float[] _g;
    readonly int[] _parent;
    readonly int[] _stamp;
    int _stampId;
    int[] _heapItem;
    float[] _heapF;
    int _heapCount;

    public NavGrid(ApartmentSpatial sp, float cell, float radius)
    {
        Cell = cell;
        Radius = radius;
        // 覆盖图纸范围并留 0.5m 余量
        MinX = ApartmentSpatial.Wx(-900f);
        MinZ = ApartmentSpatial.Wz(-1900f);
        float maxX = ApartmentSpatial.Wx(15800f);
        float maxZ = ApartmentSpatial.Wz(23600f);
        NX = Mathf.CeilToInt((maxX - MinX) / Cell);
        NZ = Mathf.CeilToInt((maxZ - MinZ) / Cell);
        Walk = new byte[NX * NZ];
        _g = new float[NX * NZ];
        _parent = new int[NX * NZ];
        _stamp = new int[NX * NZ];
        _heapItem = new int[4096];
        _heapF = new float[4096];
        _space = sp;
    }

    readonly ApartmentSpatial _space;

    public void Build()
    {
        int n = 0;
        for (int j = 0; j < NZ; j++)
        {
            float z = MinZ + (j + 0.5f) * Cell;
            for (int i = 0; i < NX; i++)
            {
                float x = MinX + (i + 0.5f) * Cell;
                if (!_space.CircleBlocked(x, z, Radius))
                {
                    Walk[j * NX + i] = 1;
                    n++;
                }
            }
        }
        WalkableCount = n;
    }

    public Vector2 CellCenter(int i, int j)
    {
        return new Vector2(MinX + (i + 0.5f) * Cell, MinZ + (j + 0.5f) * Cell);
    }

    public bool Walkable(int i, int j)
    {
        return i >= 0 && j >= 0 && i < NX && j < NZ && Walk[j * NX + i] != 0;
    }

    int IndexOf(float x, float z, out bool ok)
    {
        int i = Mathf.FloorToInt((x - MinX) / Cell);
        int j = Mathf.FloorToInt((z - MinZ) / Cell);
        i = Mathf.Clamp(i, 0, NX - 1);
        j = Mathf.Clamp(j, 0, NZ - 1);
        ok = Walk[j * NX + i] != 0;
        return j * NX + i;
    }

    int NearestWalkable(float x, float z)
    {
        int ci = Mathf.Clamp(Mathf.FloorToInt((x - MinX) / Cell), 0, NX - 1);
        int cj = Mathf.Clamp(Mathf.FloorToInt((z - MinZ) / Cell), 0, NZ - 1);
        if (Walk[cj * NX + ci] != 0) return cj * NX + ci;
        for (int rad = 1; rad <= 80; rad++)
        {
            for (int dj = -rad; dj <= rad; dj++)
            {
                for (int di = -rad; di <= rad; di++)
                {
                    if (Math.Max(Math.Abs(di), Math.Abs(dj)) != rad) continue;
                    int ii = ci + di, jj = cj + dj;
                    if (Walkable(ii, jj)) return jj * NX + ii;
                }
            }
        }
        return -1;
    }

    // ------------------------------------------------------------ A*

    /// <summary>世界坐标路径（已做视线简化），不可达返回空列表。</summary>
    public List<Vector2> FindPath(Vector2 start, Vector2 goal)
    {
        var outPath = new List<Vector2>();
        int sIdx = NearestWalkable(start.x, start.y);
        int gIdx = NearestWalkable(goal.x, goal.y);
        if (sIdx < 0 || gIdx < 0) return outPath;

        int si = sIdx % NX, sj = sIdx / NX;
        int gi = gIdx % NX, gj = gIdx / NX;
        if (sIdx == gIdx)
        {
            outPath.Add(start);
            outPath.Add(goal);
            return outPath;
        }

        _stampId++;
        _heapCount = 0;
        Push(sIdx, 0f);
        _stamp[sIdx] = _stampId;
        _g[sIdx] = 0f;
        _parent[sIdx] = -1;

        bool found = false;
        int expansions = 0;
        while (_heapCount > 0 && expansions < 240000)
        {
            int cur = Pop();
            if (cur == gIdx) { found = true; break; }
            expansions++;
            int ci = cur % NX, cj = cur / NX;
            for (int k = 0; k < 8; k++)
            {
                int di = DirI[k], dj = DirJ[k];
                int ii = ci + di, jj = cj + dj;
                if (!Walkable(ii, jj)) continue;
                if (di != 0 && dj != 0)
                {
                    // 斜向不许切墙角
                    if (!Walkable(ci + di, cj) || !Walkable(ci, cj + dj)) continue;
                }
                int nIdx = jj * NX + ii;
                float nd = _g[cur] + (di != 0 && dj != 0 ? 1.41421356f : 1f);
                bool seen = _stamp[nIdx] == _stampId;
                if (!seen)
                {
                    _stamp[nIdx] = _stampId;
                    _g[nIdx] = float.MaxValue;
                }
                if (nd < _g[nIdx] - 1e-6f)
                {
                    _g[nIdx] = nd;
                    _parent[nIdx] = cur;
                    float h = Heuristic(ii, jj, gi, gj);
                    Push(nIdx, nd + h);
                }
            }
        }

        if (!found) return outPath;

        var cells = new List<int>();
        int walk = gIdx;
        while (walk != -1)
        {
            cells.Add(walk);
            if (walk == sIdx) break;
            walk = _parent[walk];
        }
        cells.Reverse();

        var pts = new List<Vector2>(cells.Count);
        for (int i = 0; i < cells.Count; i++)
        {
            int ci = cells[i] % NX, cj = cells[i] / NX;
            pts.Add(CellCenter(ci, cj));
        }
        pts[0] = start;
        pts[pts.Count - 1] = goal;
        var smoothed = Smooth(pts);
        // 平滑后的路径必须逐段做"解析采样"校验（步长 2cm，用比移动半径再小 5mm 的圆）；
        // 有任一段擦墙就退回未平滑的格子路径——格子中心有 0.325m 净空，格子间折线的下探极小，移动钳制一定过得去。
        if (PathExactClear(smoothed)) return smoothed;
        return pts;
    }

    bool PathExactClear(List<Vector2> pts)
    {
        float r = Radius - 0.005f;
        for (int i = 0; i < pts.Count - 1; i++)
        {
            float d = Vector2.Distance(pts[i], pts[i + 1]);
            int n = Mathf.Max(1, Mathf.CeilToInt(d / 0.02f));
            for (int k = 0; k <= n; k++)
            {
                Vector2 q = Vector2.Lerp(pts[i], pts[i + 1], k / (float)n);
                if (_space.CircleBlocked(q.x, q.y, r)) return false;
            }
        }
        return true;
    }

    static readonly int[] DirI = { 1, -1, 0, 0, 1, 1, -1, -1 };
    static readonly int[] DirJ = { 0, 0, 1, -1, 1, -1, 1, -1 };

    static float Heuristic(int i, int j, int gi, int gj)
    {
        int dx = Math.Abs(i - gi), dy = Math.Abs(j - gj);
        int mn = Math.Min(dx, dy);
        return (dx + dy) + (1.41421356f - 2f) * mn;
    }

    /// <summary>
    /// 视线简化：**只跳向被校验过"可通行"的点**，保证输出路径的每一段要么是相邻格（网格已保证连通），
    /// 要么通过保守的线段-墙相交校验。最多向前看 48 格，避免 O(n^2) 太慢。
    /// </summary>
    List<Vector2> Smooth(List<Vector2> pts)
    {
        if (pts.Count <= 2) return pts;
        var outPts = new List<Vector2> { pts[0] };
        int i = 0;
        while (i < pts.Count - 1)
        {
            int limit = Math.Min(pts.Count - 1, i + 48);
            int best = i + 1;
            for (int j = limit; j > i + 1; j--)
            {
                if (_space.SegmentClear(pts[i], pts[j], Radius)) { best = j; break; }
            }
            outPts.Add(pts[best]);
            i = best;
        }
        return outPts;
    }

    void Push(int item, float f)
    {
        if (_heapCount == _heapItem.Length)
        {
            Array.Resize(ref _heapItem, _heapItem.Length * 2);
            Array.Resize(ref _heapF, _heapF.Length * 2);
        }
        int i = _heapCount++;
        _heapItem[i] = item;
        _heapF[i] = f;
        while (i > 0)
        {
            int p = (i - 1) / 2;
            if (_heapF[p] <= _heapF[i]) break;
            Swap(p, i);
            i = p;
        }
    }

    int Pop()
    {
        int top = _heapItem[0];
        _heapCount--;
        if (_heapCount > 0)
        {
            _heapItem[0] = _heapItem[_heapCount];
            _heapF[0] = _heapF[_heapCount];
            int i = 0;
            while (true)
            {
                int l = i * 2 + 1, r = l + 1, m = i;
                if (l < _heapCount && _heapF[l] < _heapF[m]) m = l;
                if (r < _heapCount && _heapF[r] < _heapF[m]) m = r;
                if (m == i) break;
                Swap(i, m);
                i = m;
            }
        }
        return top;
    }

    void Swap(int a, int b)
    {
        int ti = _heapItem[a]; _heapItem[a] = _heapItem[b]; _heapItem[b] = ti;
        float tf = _heapF[a]; _heapF[a] = _heapF[b]; _heapF[b] = tf;
    }
}
