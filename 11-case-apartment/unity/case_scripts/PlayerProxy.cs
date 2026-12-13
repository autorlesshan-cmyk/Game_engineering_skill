using System.Collections.Generic;
using UnityEngine;

/// <summary>
/// 玩家替身：按 config/case.json 的预设路线在房间之间移动。
/// 移动走 NavGrid（会穿过门洞、不穿墙），不是传送；到达每个路点都会记录时间。
/// 怪物以它为唯一目标。
/// </summary>
[DefaultExecutionOrder(-100)]
public sealed class PlayerProxy : ApartmentMover
{
    public string DisplayName = "目标替身";
    public float Speed = 1.95f;
    public float Hp = 100000f;
    public bool IsAlive = true;

    Vector2[] _route;           // 世界坐标路点
    string[] _routeLabels;      // 路点房间名（可空）
    int _index;
    public bool RouteDone { get; private set; }
    public float DistanceTravelled { get { return PathMeters; } }
    public int WaypointsReached { get; private set; }
    public List<float> WaypointTimes = new List<float>();
    public List<string> WaypointRooms = new List<string>();

    public void Init(ApartmentSpatial space)
    {
        InitMover(space, new Vector2(ApartmentSpatial.Wx(CaseConfig.PlayerStart[0]), ApartmentSpatial.Wz(CaseConfig.PlayerStart[1])),
            (CaseConfig.NavRadiusMm + CaseConfig.WallMarginMm) / 1000f);
        Speed = CaseConfig.PlayerSpeed;
        var raw = CaseConfig.PlayerRoute;
        _route = new Vector2[raw.Length];
        _routeLabels = new string[raw.Length];
        for (int i = 0; i < raw.Length; i++)
        {
            _route[i] = new Vector2(ApartmentSpatial.Wx(raw[i][0]), ApartmentSpatial.Wz(raw[i][1]));
            _routeLabels[i] = raw.Length > 0 ? (space.RoomAt(_route[i].x, _route[i].y) ?? "过道/开放区") : null;
        }
        if (_route.Length > 0) Pos = _route[0];
        _index = 1;
    }

    float _lastLogT = -999f;
    Vector2 _lastLogPos;
    Vector2 _lastTarget;

    void Update()
    {
        if (RouteDone || _route == null) return;
        float dt = Time.deltaTime;
        if (dt <= 0f) return;

        // 诊断：连续 1s 位移 < 5mm 就打一行，交代卡在哪、目标是谁、路径状态
        if (CaseClock.Time - _lastLogT > 1.0f)
        {
            if (_lastLogT > 0f && Vector2.Distance(Pos, _lastLogPos) < 0.005f)
            {
                Debug.LogWarning(string.Format(
                    "[CASE] PLAYER stall t={0:0.00} pos=({1:0.0},{2:0.0}) wp={3} target=({4:0.0},{5:0.0}) path={6}/{7} goal=({8:0.0},{9:0.0})",
                    CaseClock.Time, Pos.x, Pos.y, _index, _lastTarget.x, _lastTarget.y,
                    PathIdx, PathCount, PathGoal.x, PathGoal.y));
            }
            _lastLogT = CaseClock.Time;
            _lastLogPos = Pos;
        }

        if (_index < _route.Length)
        {
            _lastTarget = _route[_index];
            bool arrived = FollowTo(_route[_index], 0.32f, Speed, dt);
            if (arrived)
            {
                WaypointsReached++;
                WaypointTimes.Add(CaseClock.Time);
                WaypointRooms.Add(_routeLabels[_index]);
                _index++;
            }
        }
        else
        {
            RouteDone = true;
        }
    }
}
