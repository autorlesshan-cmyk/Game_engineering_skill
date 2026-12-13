using System.Collections.Generic;
using UnityEngine;

/// <summary>
/// 案例的移动层：沿 NavGrid 路径走，最后一步用解析碰撞钳制。
/// 玩家替身与怪物共用这一套移动，保证"穿过门洞、不穿墙"的口径只有一个。
///
/// 防卡死策略（都是局部修正，不传送）：
///   1) 路径来自 FindPath，已保证每段用"移动半径 - 5mm"做逐点解析校验；
///   2) 每帧按 4cm 子步做圆-墙钳制，被挡时先尝试单轴滑动；
///   3) 仍被挡则绕目标方向旋转 ±15°…±90° 找可走方向（贴着门框时能侧滑进位）；
///   4) 任一帧被挡就丢弃路径，下一帧从当前位置重寻路。
/// </summary>
public abstract class ApartmentMover : MonoBehaviour
{
    public ApartmentSpatial Space;
    public float NavRadius = 0.32f;          // 移动用胶囊半径 + 余量（米）
    public Vector2 Pos;                      // 世界 XZ（米）
    public Vector2 Facing = Vector2.up;
    public float PathMeters;

    List<Vector2> _path;
    int _pathIdx;
    Vector2 _pathGoal;
    float _lastPathTime = -999f;
    Vector2 _lastMovePos;
    float _lastNavFailLog = -999f;
    int _blockedStreak;

    public int RepathCount { get; private set; }
    public int PathCount { get { return _path == null ? 0 : _path.Count; } }
    public int PathIdx { get { return _pathIdx; } }
    public Vector2 PathGoal { get { return _pathGoal; } }
    public int BlockedStreak { get { return _blockedStreak; } }
    public bool HasPath { get { return _path != null && _pathIdx < _path.Count; } }

    protected void InitMover(ApartmentSpatial space, Vector2 startWorld, float navRadius)
    {
        Space = space;
        Pos = startWorld;
        _lastMovePos = Pos;
        NavRadius = navRadius;
    }

    /// <summary>朝目标点走，返回是否已到 stopDistance 内。内部按需重寻路。</summary>
    protected bool FollowTo(Vector2 target, float stopDistance, float speed, float dt)
    {
        if (Vector2.Distance(Pos, target) <= stopDistance) return true;

        bool need = _path == null || _pathIdx >= _path.Count;
        if (!need)
        {
            float since = CaseClock.Time - _lastPathTime;
            float goalShift = Vector2.Distance(target, _pathGoal);
            if (since > 0.7f) need = true;                       // 目标在动，定期刷新
            else if (goalShift > 0.8f && since > 0.25f) need = true;
        }
        if (need)
        {
            _path = Space.Nav.FindPath(Pos, target);
            RepathCount++;
            _pathIdx = 0;
            _pathGoal = target;
            _lastPathTime = CaseClock.Time;
            if (_path == null || _path.Count == 0)
            {
                // 寻路失败：不用"直线兜底"硬挤墙；原地重试并留日志
                _path = new List<Vector2> { Pos };
                if (CaseClock.Time - _lastNavFailLog > 1.0f)
                {
                    _lastNavFailLog = CaseClock.Time;
                    Debug.LogWarning(string.Format("[CASE] NAV empty path {0} -> {1}", Pos, target));
                }
            }
        }

        float budget = Mathf.Max(0f, speed * dt);
        int guard = 0;
        while (budget > 1e-4f && _path != null && _pathIdx < _path.Count && guard++ < 16)
        {
            Vector2 wp = _path[_pathIdx];
            float d = Vector2.Distance(Pos, wp);
            if (d < 0.10f) { _pathIdx++; continue; }

            float step = Mathf.Min(budget, d);
            Vector2 dir = (wp - Pos) / d;
            Vector2 got = ApartmentSpatial.MoveClamped(Space, Pos, Pos + dir * step, NavRadius);
            float real = Vector2.Distance(Pos, got);

            if (real < step * 0.5f)
            {
                // 直行被墙角擦住：按 ±15°/±30°/±45°/±60°/±75°/±90° 试转，取能走的方向
                for (int a = 1; a <= 6 && real < step * 0.5f; a++)
                {
                    for (int sgn = -1; sgn <= 1; sgn += 2)
                    {
                        float ang = Mathf.Deg2Rad * 15f * a * sgn;
                        float ca = Mathf.Cos(ang), sa = Mathf.Sin(ang);
                        Vector2 rot = new Vector2(dir.x * ca - dir.y * sa, dir.x * sa + dir.y * ca);
                        Vector2 cand = ApartmentSpatial.MoveClamped(Space, Pos, Pos + rot * step, NavRadius);
                        float r2 = Vector2.Distance(Pos, cand);
                        if (r2 > real) { got = cand; real = r2; }
                    }
                }
            }

            budget -= Mathf.Max(0f, real);
            PathMeters += Mathf.Max(0f, real);
            Pos = got;

            if (real < step * 0.5f)
            {
                // 仍然被挡：本帧停，下一帧从当前位置重寻路（不传送、不挤墙）
                _blockedStreak++;
                _path = null;
                _lastPathTime = -999f;
                break;
            }
            _blockedStreak = 0;
            if (Vector2.Distance(Pos, wp) < 0.10f) _pathIdx++;
        }

        Vector2 moved = Pos - _lastMovePos;
        if (moved.sqrMagnitude > 1e-8f) Facing = moved.normalized;
        _lastMovePos = Pos;

        return Vector2.Distance(Pos, target) <= stopDistance;
    }

    public Vector2 PosMm()
    {
        return new Vector2(ApartmentSpatial.MmX(Pos.x), ApartmentSpatial.MmZ(Pos.y));
    }
}
