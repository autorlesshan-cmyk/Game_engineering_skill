using System.Collections.Generic;
using UnityEngine;
using DSH.BT.Unity;

/// <summary>
/// 多怪同屏长时验证探针：
/// - 每秒记录 Time.deltaTime / frameCount / 该秒平均与最差帧时间；
/// - 汇总 8 只怪的施放与命中次数；
/// - 检查空引用/异常、NaN 位置、怪堆叠（两两距离 &lt; 0.5m）。
/// 只观测，不改行为。场景由 BuildSwarm 生成。
/// </summary>
[DefaultExecutionOrder(-1000)]
public class SwarmProbe : MonoBehaviour
{
    public float seconds = 30f;
    public BtUnityAgent[] agents = new BtUnityAgent[0];
    public Transform target;

    [Header("仇恨播种（模拟目标进入战斗）")]
    public bool seedThreat = true;
    public float seedThreatAmount = 1000f;

    float _t;
    int _nextSecond = 1;
    bool _done;

    int _secFrames;
    float _secSumDt;
    float _secWorstDt;
    int _totalFrames;
    float _totalSumDt;
    float _totalWorstDt;

    int _nanFrames;
    int _stackFrames;
    int _minPairFrames;
    float _minPair = float.MaxValue;

    int _exceptions;
    int _errors;
    int _navmeshWarnings;
    readonly List<string> _errorSamples = new List<string>();
    readonly object _logLock = new object();

    void Awake()
    {
        Application.logMessageReceived += OnLog;
    }

    void OnDestroy()
    {
        Application.logMessageReceived -= OnLog;
    }

    void Start()
    {
        if (seedThreat && target != null)
        {
            for (var i = 0; i < agents.Length; i++)
            {
                if (agents[i] == null) continue;
                // 目标在中间且进入战斗：给每只怪一个初始仇恨，SelectTarget 才有东西可读。
                agents[i].AddThreat(target.gameObject, seedThreatAmount);
            }
        }
        Debug.Log($"[SWARM] start agents={CountAgents()} target={(target != null ? target.name : "none")} seconds={seconds:0.0} seedThreat={seedThreat}");
    }

    void Update()
    {
        if (_done) return;

        var dt = Time.deltaTime;
        _t += dt;
        _secFrames++;
        _secSumDt += dt;
        if (dt > _secWorstDt) _secWorstDt = dt;
        _totalFrames++;
        _totalSumDt += dt;
        if (dt > _totalWorstDt) _totalWorstDt = dt;

        CheckAnomalies();

        while (_t >= _nextSecond && _nextSecond <= Mathf.CeilToInt(seconds))
        {
            LogSecond(_nextSecond);
            _nextSecond++;
            _secFrames = 0;
            _secSumDt = 0f;
            _secWorstDt = 0f;
        }

        if (_t >= seconds)
        {
            _done = true;
            LogSummary();
            Debug.Log("[SWARM] quit");
            Application.Quit();
        }
    }

    void CheckAnomalies()
    {
        var n = agents != null ? agents.Length : 0;

        // NaN / Infinity 位置
        for (var i = 0; i < n; i++)
        {
            var a = agents[i];
            if (a == null) continue;
            var p = a.transform.position;
            if (float.IsNaN(p.x) || float.IsNaN(p.y) || float.IsNaN(p.z) ||
                float.IsInfinity(p.x) || float.IsInfinity(p.y) || float.IsInfinity(p.z))
            {
                _nanFrames++;
                break;
            }
        }

        // 堆叠：两两距离 < 0.5m 视为叠在一起（目标站位半径 1.8m，相邻怪理论间距 1.38m）
        var minPair = float.MaxValue;
        var stackPairs = 0;
        for (var i = 0; i < n; i++)
        {
            if (agents[i] == null) continue;
            for (var j = i + 1; j < n; j++)
            {
                if (agents[j] == null) continue;
                var d = Vector3.Distance(agents[i].transform.position, agents[j].transform.position);
                if (d < minPair) minPair = d;
                if (d < 0.5f) stackPairs++;
            }
        }
        if (minPair < _minPair) _minPair = minPair;
        if (stackPairs > 0) _stackFrames++;
        if (minPair < 0.5f) _minPairFrames++;
    }

    void LogSecond(int sec)
    {
        var avgMs = _secFrames > 0 ? _secSumDt / _secFrames * 1000f : 0f;
        var fps = _secSumDt > 0f ? _secFrames / _secSumDt : 0f;
        var casts = 0;
        var hits = 0;
        var minPair = float.MaxValue;
        var stackPairs = 0;
        var n = agents != null ? agents.Length : 0;
        for (var i = 0; i < n; i++)
        {
            if (agents[i] == null) continue;
            casts += agents[i].CastCount;
            hits += agents[i].HitCount;
            for (var j = i + 1; j < n; j++)
            {
                if (agents[j] == null) continue;
                var d = Vector3.Distance(agents[i].transform.position, agents[j].transform.position);
                if (d < minPair) minPair = d;
                if (d < 0.5f) stackPairs++;
            }
        }

        Debug.Log($"[SWARM] sec={sec} t={_t:0.00} dt={Time.deltaTime:0.00000} frameCount={Time.frameCount} " +
                  $"framesInSec={_secFrames} avgMs={avgMs:0.00} worstMs={_secWorstDt * 1000f:0.00} fps={fps:0.0} " +
                  $"casts={casts} hits={hits} minPair={(minPair < float.MaxValue ? minPair.ToString("0.000") : "n/a")} " +
                  $"stackPairs={stackPairs} nanFrames={_nanFrames} errors={_errors} exceptions={_exceptions}");
    }

    void LogSummary()
    {
        var casts = 0;
        var hits = 0;
        var n = agents != null ? agents.Length : 0;
        for (var i = 0; i < n; i++)
        {
            if (agents[i] == null) continue;
            casts += agents[i].CastCount;
            hits += agents[i].HitCount;
        }

        var avgMs = _totalFrames > 0 ? _totalSumDt / _totalFrames * 1000f : 0f;
        var fps = _totalSumDt > 0f ? _totalFrames / _totalSumDt : 0f;
        Debug.Log($"[SWARM] SUMMARY seconds={_t:0.00} frames={_totalFrames} avgMs={avgMs:0.00} " +
                  $"worstMs={_totalWorstDt * 1000f:0.00} fps={fps:0.0} casts={casts} hits={hits} " +
                  $"agents={CountAgents()} exceptions={_exceptions} errors={_errors} " +
                  $"nanFrames={_nanFrames} stackFrames={_stackFrames} minPairFrames={_minPairFrames} minPair={(_minPair < float.MaxValue ? _minPair.ToString("0.000") : "n/a")} " +
                  $"navmeshWarnings={_navmeshWarnings}");

        for (var i = 0; i < n; i++)
        {
            var a = agents[i];
            if (a == null) continue;
            var p = a.transform.position;
            Debug.Log($"[SWARM] agent={a.name} casts={a.CastCount} hits={a.HitCount} " +
                      $"animDefers={a.AnimDeferCount} animSwitches={a.AnimSwitchCount} lastSwitchNorm={a.LastAnimSwitchNorm:0.000} " +
                      $"pos=({p.x:0.000},{p.y:0.000},{p.z:0.000}) nan={(float.IsNaN(p.x) || float.IsNaN(p.y) || float.IsNaN(p.z))}");
        }

        lock (_logLock)
        {
            for (var i = 0; i < _errorSamples.Count; i++)
                Debug.Log($"[SWARM] errorSample[{i}]={_errorSamples[i]}");
        }
    }

    int CountAgents()
    {
        var c = 0;
        if (agents == null) return 0;
        for (var i = 0; i < agents.Length; i++) if (agents[i] != null) c++;
        return c;
    }

    void OnLog(string condition, string stackTrace, LogType type)
    {
        var msg = condition ?? "";
        if (msg.Contains("NavMesh"))
        {
            lock (_logLock) _navmeshWarnings++;
            return;
        }
        if (type == LogType.Exception)
        {
            lock (_logLock)
            {
                _exceptions++;
                if (_errorSamples.Count < 5) _errorSamples.Add("EXC " + msg);
            }
            return;
        }
        if (type == LogType.Error || type == LogType.Assert)
        {
            // 无渲染设备时的 Shader/驱动噪声不算代码异常，单独排除。
            if (msg.Contains("Shader") || msg.Contains("GfxDevice") || msg.Contains("NullGfxDevice")) return;
            lock (_logLock)
            {
                _errors++;
                if (_errorSamples.Count < 5) _errorSamples.Add("ERR " + msg);
            }
        }
    }
}
