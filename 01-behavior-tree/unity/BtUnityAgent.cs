using System.Collections.Generic;
using UnityEngine;
using UnityEngine.AI;

namespace DSH.BT.Unity
{
    /// <summary>
    /// 把 IBtAgent 落到 Unity：仇恨表、选敌、NavMesh 移动、施法、命中、硬直、死亡、回出生点。
    /// 只依赖 UnityEngine + NavMesh，不依赖任何插件。
    /// </summary>
    [RequireComponent(typeof(NavMeshAgent))]
    public class BtUnityAgent : MonoBehaviour, IBtAgent, ISkillHost, ISkillMotionHost, ISkillStateSource
    {
        [Header("战斗")]
        public float attackRange = 2f;
        public float threatDecayPerSecond = 2f;
        public float maxThreatRange = 40f;

        [Header("技能")]
        [Tooltip("Resources 路径列表（相对 Assets/Resources，不带前缀与 .json 后缀），如 Skills/skill_a。优先级最高。")]
        public string[] skillResourcePaths = new string[0];

        [Tooltip("单个技能 JSON（可选，兼容旧用法）。skillResourcePaths 未配置或全部加载失败时作为回退。")]
        public TextAsset skillJson;

        [Tooltip("多个技能 JSON（可选）。每个文件一个技能；与 skillJson 合并，同 id 以后加载的为准。")]
        public TextAsset[] skillJsonList = new TextAsset[0];

        [Header("巡逻")]
        [Tooltip("巡逻路径点（世界坐标）。留空则 Patrol 节点原地待命。")]
        public Vector3[] patrolPoints = new Vector3[0];
        [Tooltip("勾选为往返，否则循环。")]
        public bool patrolPingPong = true;

        [Header("调试")]
        public bool logDecisions = true;
        [Tooltip("在 Scene 视图画出仇恨与当前目标。")]
        public bool drawThreatGizmos = true;

        SkillBook _book;
        Animator _anim;

        // animEnd 的延迟切回：技能还在用剪辑时，收招的 playAnim 先挂起；
        // 到动画进度 animEnd（或技能结束）才真正 Play 回 idle。
        readonly DeferredAnimSwitch _deferredSwitch = new DeferredAnimSwitch();
        string _skillAnimState;

        GameObject _lastLoggedTarget;
        int _patrolIndex;
        int _patrolDir = 1;

        Vector3 _motionStart;
        Vector3 _motionDir;
        float _motionDistance;
        float _motionDuration;
        float _motionElapsed;
        bool _motionActive;

        readonly Dictionary<GameObject, float> _threat = new Dictionary<GameObject, float>();
        readonly List<GameObject> _scratch = new List<GameObject>();

        NavMeshAgent _nav;
        Vector3 _spawn;
        float _stunUntil;
        bool _dead;

        public object CurrentTarget { get; set; }
        public bool IsLocked { get; set; }

        public bool IsAlive => !_dead;
        public bool IsStunned => Time.time < _stunUntil;

        // ---------- 验证计数（多怪同屏/动画覆盖取证用；不影响行为） ----------
        public int CastCount { get; private set; }
        public int HitCount { get; private set; }
        public int AnimDeferCount { get; private set; }
        public int AnimSwitchCount { get; private set; }
        public float LastAnimSwitchNorm { get; private set; } = -1f;
        public string LastAnimSwitchClip { get; private set; }

        void Awake()
        {
            _nav = GetComponent<NavMeshAgent>();
            _anim = GetComponentInChildren<Animator>();
            _spawn = transform.position;
            _book = new SkillBook(this);
            var fromResources = LoadSkillResources();
            // 回退顺序：Resources 全失败或未配置时，才读场景里拖入的 TextAsset。
            if (fromResources == 0)
            {
                LoadSkill(skillJson);
                if (skillJsonList != null)
                    foreach (var asset in skillJsonList) LoadSkill(asset);
            }
            if (logDecisions) Debug.Log($"[BT] skills loaded {_book.Count}");
        }

        /// <summary>
        /// 按 Resources 路径加载技能。返回成功加载的数量；配置了路径时无论成败都打一行
        /// "skills loaded from Resources: N"，让打包后的缺资源问题在日志里直接可见。
        /// </summary>
        int LoadSkillResources()
        {
            if (skillResourcePaths == null || skillResourcePaths.Length == 0) return 0;

            var loaded = 0;
            foreach (var raw in skillResourcePaths)
            {
                var path = BtResources.NormalizePath(raw);
                if (string.IsNullOrEmpty(path))
                {
                    Debug.LogError("[BT] skill resource path is empty");
                    continue;
                }

                var asset = BtResources.LoadTextAsset(path);
                if (asset == null)
                {
                    Debug.LogError($"[BT] skill resource not found: {path}");
                    continue;
                }

                try
                {
                    var def = SkillParser.Parse(asset.text);
                    _book.Add(def);
                    loaded++;
                    if (logDecisions) Debug.Log($"[BT] skill registered {def.Id} cooldown={def.Cooldown:0.00}s");
                }
                catch (System.Exception e)
                {
                    Debug.LogError($"[BT] skill parse failed ({path}): {e.Message}");
                }
            }

            Debug.Log($"[BT] skills loaded from Resources: {loaded}");
            return loaded;
        }

        /// <summary>
        /// 在当前 AnimatorController 里按剪辑名查真实时长。查不到返回 -1。
        /// 这是"技能绑定的动画长度"的唯一来源——不读配置里的数字，只读资产。
        /// </summary>
        float ResolveAnimClipLength(string clipName)
        {
            if (string.IsNullOrEmpty(clipName) || _anim == null || _anim.runtimeAnimatorController == null) return -1f;
            foreach (var clip in _anim.runtimeAnimatorController.animationClips)
                if (clip != null && clip.name == clipName) return clip.length;
            return -1f;
        }

        void LoadSkill(TextAsset asset)
        {
            if (asset == null) return;
            try
            {
                var def = SkillParser.Parse(asset.text);
                _book.Add(def);
                if (logDecisions) Debug.Log($"[BT] skill registered {def.Id} cooldown={def.Cooldown:0.00}s");
            }
            catch (System.Exception e) { Debug.LogError($"[BT] skill parse failed ({asset.name}): {e.Message}"); }
        }

        void Update()
        {
            if (_motionActive) TickMotion(Time.deltaTime);
            if (_book != null) _book.Tick(Time.deltaTime);
            TickDeferredAnimSwitch();
            if (threatDecayPerSecond <= 0f || _threat.Count == 0) return;
            _scratch.Clear();
            _scratch.AddRange(_threat.Keys);
            foreach (var go in _scratch)
            {
                if (go == null) { _threat.Remove(go); continue; }
                var next = _threat[go] - threatDecayPerSecond * Time.deltaTime;
                if (next <= 0f) _threat.Remove(go);
                else _threat[go] = next;
            }
        }

        // ---------- 仇恨 ----------

        public void AddThreat(GameObject source, float amount)
        {
            if (source == null || amount <= 0f) return;
            if (Vector3.Distance(transform.position, source.transform.position) > maxThreatRange) return;
            _threat.TryGetValue(source, out var cur);
            _threat[source] = cur + amount;
        }

        /// <summary>清空仇恨（调试或脱战使用）。</summary>
        public void ClearThreat()
        {
            _threat.Clear();
            CurrentTarget = null;
        }

        public float GetThreat(GameObject source) =>
            source != null && _threat.TryGetValue(source, out var v) ? v : 0f;

        // ---------- IBtAgent ----------

        // ---------- 巡逻 ----------

        public bool PatrolStep(float arriveDistance)
        {
            if (patrolPoints == null || patrolPoints.Length == 0) return true;

            var target = patrolPoints[Mathf.Clamp(_patrolIndex, 0, patrolPoints.Length - 1)];
            var distance = Vector3.Distance(transform.position, target);
            if (distance <= Mathf.Max(0.1f, arriveDistance))
            {
                AdvancePatrolIndex();
                if (logDecisions) Debug.Log($"[BT] patrol reached {_patrolIndex}");
                return true;
            }

            transform.position = Vector3.MoveTowards(transform.position, target, moveSpeed * Time.deltaTime);
            return false;
        }

        void AdvancePatrolIndex()
        {
            if (patrolPoints.Length <= 1) return;
            _patrolIndex += _patrolDir;
            if (_patrolIndex >= patrolPoints.Length) { _patrolIndex = patrolPoints.Length - 2; _patrolDir = -1; }
            else if (_patrolIndex < 0) { _patrolIndex = 1; _patrolDir = 1; }
            if (!patrolPingPong && _patrolIndex < 0) _patrolIndex = 0;
        }

        // ---------- 技能位移 ----------

        public void BeginSkillMotion(float distance, float duration)
        {
            if (duration <= 0f || Mathf.Approximately(distance, 0f)) return;
            _motionStart = transform.position;
            _motionDir = transform.forward;
            _motionDistance = distance;
            _motionDuration = duration;
            _motionElapsed = 0f;
            _motionActive = true;
            if (logDecisions) Debug.Log($"[BT] dash {distance}m / {duration}s");
        }

        public bool IsSkillMotionActive => _motionActive;

        void TickMotion(float dt)
        {
            _motionElapsed += dt;
            var t = Mathf.Clamp01(_motionElapsed / _motionDuration);
            transform.position = _motionStart + _motionDir * (_motionDistance * t);
            if (t >= 1f) _motionActive = false;
        }

        public object SelectTarget()
        {
            if (IsLocked && CurrentTarget != null && IsTargetValid(CurrentTarget)) return CurrentTarget;

            GameObject best = null;
            var bestValue = 0f;
            foreach (var pair in _threat)
            {
                var go = pair.Key;
                if (go == null || !IsTargetValid(go)) continue;
                if (pair.Value > bestValue) { best = go; bestValue = pair.Value; }
            }

            if (best != _lastLoggedTarget)
            {
                _lastLoggedTarget = best;
                if (logDecisions)
                    Debug.Log(best != null ? $"[BT] select {best.name} threat={bestValue:0.#}" : "[BT] target lost");
            }
            return best;
        }

        public bool IsTargetValid(object target)
        {
            var go = target as GameObject;
            if (go == null) return false;
            var t = go.GetComponent<ITargetable>();
            return t == null || (t.IsAlive && t.IsSelectable);
        }

        public float moveSpeed = 3.5f;

        public bool MoveTowards(object target, float stopDistance)
        {
            var go = target as GameObject;
            if (go == null) return false;

            var stop = Mathf.Max(0.1f, stopDistance);
            var distance = Vector3.Distance(transform.position, go.transform.position);

            if (_nav != null && _nav.isOnNavMesh)
            {
                _nav.stoppingDistance = stop;
                _nav.SetDestination(go.transform.position);
                if (_nav.pathPending) return false;
                return _nav.remainingDistance <= stop + 0.1f;
            }

            // 没有烘焙 NavMesh 时退化为直线移动：让示例工程不依赖烘焙也能跑。
            if (distance <= stop) return true;
            transform.position = Vector3.MoveTowards(transform.position, go.transform.position, moveSpeed * Time.deltaTime);
            return false;
        }

        public bool TryCastSkill(string skillId, object target)
        {
            if (_book == null) return false;
            if (!_book.HasSkill(skillId))
            {
                if (logDecisions) Debug.Log($"[BT] skill not registered: {skillId}");
                return false;
            }
            if (_book.IsCoolingDown(skillId))
            {
                if (logDecisions) Debug.Log($"[BT] skill {skillId} cooling {_book.GetSkillCooldownRemaining(skillId):0.00}s");
                return false;
            }
            var started = _book.TryCast(skillId, target);
            if (started) CastCount++;
            return started;
        }

        public bool IsSkillRunning => _book != null && _book.IsRunning;

        public void InterruptSkill()
        {
            _book?.Interrupt();
            _motionActive = false;   // 打断即停止位移
        }

        // ---------- ISkillStateSource：让 CastBestSkill 区分"冷却中"和"不可用" ----------

        public bool HasSkill(string skillId) => _book != null && _book.HasSkill(skillId);
        public bool IsSkillCoolingDown(string skillId) => _book != null && _book.IsCoolingDown(skillId);
        public float GetSkillCooldownRemaining(string skillId) =>
            _book != null ? _book.GetSkillCooldownRemaining(skillId) : 0f;

        // ---------- ISkillHost ----------

        public void OnSkillStart(SkillDefinition skill)
        {
            _skillAnimState = null;
            _deferredSwitch.Clear();
            if (!logDecisions) return;
            var bindLen = ResolveAnimClipLength(skill.AnimClip);
            var bind = string.IsNullOrEmpty(skill.AnimClip) ? "none" : skill.AnimClip;
            Debug.Log($"[BT] skill start {skill.Id} animClip={bind} bindLen={bindLen:0.000}s total={skill.TotalDuration:0.000}s animEnd={skill.AnimEnd:0.000} animWindow={skill.AnimWindowSeconds(bindLen):0.000}s");
        }
        public void OnPhaseEnter(SkillDefinition skill, SkillPhase phase, int index)
        {
            if (logDecisions) Debug.Log($"[BT] phase enter {phase.Name} ({phase.Duration}s)");
        }
        public void OnPhaseExit(SkillDefinition skill, SkillPhase phase, int index) { }
        public void OnSkillEnd(SkillDefinition skill, bool interrupted)
        {
            // 技能结束时若还有挂起的切回，必须此刻执行（技能不能比动画窗口活得更久）。
            if (_deferredSwitch.Pending)
                FlushDeferredAnimSwitch(skill, interrupted ? "interrupted" : "skill-end");
            if (logDecisions)
                Debug.Log($"[BT] skill end {(interrupted ? "interrupted" : "done")} at {skill.TotalDuration:0.00}s cooldown={skill.Cooldown:0.00}s");
            _skillAnimState = null;
        }

        public void OnSkillEvent(SkillDefinition skill, SkillPhase phase, SkillEvent evt)
        {
            switch (evt.Type)
            {
                case "playAnim":
                    var clip = evt.Str("clip", "idle");
                    var anim = _anim != null ? _anim : GetComponentInChildren<Animator>();
                    var runningSkill = _book != null && _book.IsRunning ? _book.Current : null;

                    // animEnd<1：技能还在用绑定剪辑时，换回别的状态（通常是收招的 idle）先挂起，
                    // 等动画进度走到 animEnd 再切。只动切回时机，不动命中判定。
                    if (runningSkill != null && _skillAnimState != null && clip != _skillAnimState &&
                        !string.IsNullOrEmpty(runningSkill.AnimClip) && runningSkill.AnimEnd < 1f)
                    {
                        var bindLen = ResolveAnimClipLength(runningSkill.AnimClip);
                        var elapsed = _book.CurrentElapsed;
                        if (_deferredSwitch.Request(clip, elapsed, bindLen, runningSkill.AnimEnd))
                        {
                            AnimDeferCount++;
                            // 关键验证事件：不受 logDecisions 开关影响，长跑/多怪时也要留下证据。
                            Debug.Log($"[BT] animEnd defer skill={runningSkill.Id} clip={clip} elapsed={elapsed:0.000}s animNorm={_deferredSwitch.Progress(elapsed):0.000} animEnd={runningSkill.AnimEnd:0.000} due={_deferredSwitch.DueSkillTime:0.000}s bindLen={bindLen:0.000}s");
                            break;
                        }
                    }

                    if (logDecisions) Debug.Log($"[BT] anim {clip}");
                    // 显式从 0 起播：Play(同状态) 不会重启已在播放的状态，
                    // 多技能连续施放时 Idle 会带着上一段的相位继续跑，命中帧就错位了。
                    // startNorm 固定 0：animEnd 只限制"用到哪"，不改变起点。
                    var startNorm = 0f;
                    if (anim != null) anim.Play(clip, 0, startNorm);
                    if (runningSkill != null) _skillAnimState = clip;
                    break;
                case "vfx":
                    if (logDecisions) Debug.Log($"[BT] vfx {evt.Str("id", "fx")}");
                    break;
                case "hitbox":
                    ApplyHit(evt.Num("radius", 1.5f), evt.Num("forwardOffset", 1f),
                             evt.Num("damage", 10f), (int)evt.Num("maxTargets", 4));
                    break;
                default:
                    if (logDecisions) Debug.Log($"[BT] event {evt.Type}");
                    break;
            }
        }

        /// <summary>每帧检查挂起的 animEnd 切回：到点或技能结束就执行。</summary>
        void TickDeferredAnimSwitch()
        {
            if (!_deferredSwitch.Pending) return;
            var skill = _book != null ? _book.Current : null;
            if (skill == null) { _deferredSwitch.Clear(); return; }
            var elapsed = _book.CurrentElapsed;
            if (!_book.IsRunning || _deferredSwitch.IsDue(elapsed))
                FlushDeferredAnimSwitch(skill, _book.IsRunning ? "animEnd" : "skill-end");
        }

        /// <summary>真正切回：先记录当前绑定剪辑的归一化进度，再 Play；日志顺序不可反。</summary>
        void FlushDeferredAnimSwitch(SkillDefinition skill, string reason)
        {
            if (!_deferredSwitch.Pending) return;

            var clip = _deferredSwitch.Clip;
            var targetNorm = _deferredSwitch.TargetNorm;
            var bindLen = _deferredSwitch.ClipLength;
            var elapsed = _book != null ? _book.CurrentElapsed : 0f;
            var anim = _anim != null ? _anim : GetComponentInChildren<Animator>();

            var actualNorm = -1f;
            var playing = "none";
            if (anim != null)
            {
                var st = anim.GetCurrentAnimatorStateInfo(0);
                actualNorm = st.normalizedTime;
                actualNorm -= Mathf.Floor(actualNorm);   // 循环剪辑的 normalizedTime 可能 >1
                var infos = anim.GetCurrentAnimatorClipInfo(0);
                if (infos != null && infos.Length > 0 && infos[0].clip != null) playing = infos[0].clip.name;
            }

            LastAnimSwitchNorm = actualNorm;
            LastAnimSwitchClip = playing;
            AnimSwitchCount++;
            _deferredSwitch.Clear();
            _skillAnimState = clip;

            // 关键验证事件：切回前先记录真实归一化进度，不受 logDecisions 开关影响。
            Debug.Log($"[BT] animEnd switch skill={(skill != null ? skill.Id : "none")} clip={clip} from={playing} elapsed={elapsed:0.000}s animNorm={actualNorm:0.000} target={targetNorm:0.000} bindLen={bindLen:0.000}s reason={reason}");
            if (actualNorm >= 0f && actualNorm < targetNorm - 0.05f)
                Debug.LogWarning($"[BT] animEnd under-run skill={(skill != null ? skill.Id : "none")} animNorm={actualNorm:0.000} target={targetNorm:0.000}（技能时长不足以走到 animEnd）");

            if (anim != null) anim.Play(clip, 0, 0f);
        }

        public int ApplyHit(float radius, float forwardOffset, float damage, int maxTargets)
        {
            var center = transform.position + transform.forward * forwardOffset;
            var hits = 0;
            foreach (var col in Physics.OverlapSphere(center, radius))
            {
                if (col.transform.IsChildOf(transform)) continue;
                var h = col.GetComponentInParent<IHittable>();
                if (h == null) continue;
                if (h.ApplyDamage(damage, gameObject)) hits++;
                if (maxTargets > 0 && hits >= maxTargets) break;
            }
            HitCount += hits;
            if (logDecisions)
            {
                var anim = _anim != null ? _anim : GetComponentInChildren<Animator>();
                var norm = -1f;
                var stateLen = -1f;
                var clipName = "none";
                var clipLen = -1f;
                if (anim != null && anim.runtimeAnimatorController != null)
                {
                    var st = anim.GetCurrentAnimatorStateInfo(0);
                    norm = st.normalizedTime % 1f;
                    stateLen = st.length;
                    var infos = anim.GetCurrentAnimatorClipInfo(0);
                    if (infos != null && infos.Length > 0 && infos[0].clip != null)
                    {
                        clipName = infos[0].clip.name;
                        clipLen = infos[0].clip.length;
                    }
                }

                // 命中这一刻的"身份"必须来自当前施放的技能，而不是全局某个默认动画。
                var skill = _book != null && _book.IsRunning ? _book.Current : null;
                var skillId = skill != null ? skill.Id : "none";
                var elapsed = _book != null ? _book.CurrentElapsed : -1f;
                var hasBind = skill != null && !string.IsNullOrEmpty(skill.AnimClip);
                var bindLen = hasBind ? ResolveAnimClipLength(skill.AnimClip) : -1f;
                var bindName = hasBind ? skill.AnimClip : "none";
                var expectNorm = bindLen > 0f && elapsed >= 0f ? elapsed / bindLen : -1f;
                var normErr = expectNorm >= 0f && norm >= 0f ? norm - expectNorm : 0f;
                // 声明了绑定却查不到剪辑，也必须判失败——否则漏配会静默通过。
                var bindResolved = !hasBind || bindLen > 0f;
                var lenMatch = !hasBind || (bindResolved && Mathf.Abs(stateLen - bindLen) <= 1e-3f);
                var clipMatch = !hasBind || (bindResolved && clipName == bindName);

                Debug.Log($"[BT] hit {hits} skill={skillId} clip={clipName} stateLen={stateLen:0.000} clipLen={clipLen:0.000} bindLen={bindLen:0.000} animNorm={norm:0.000} skillElapsed={elapsed:0.000} expectNorm={expectNorm:0.000} normErr={normErr:0.000} lenMatch={lenMatch} clipMatch={clipMatch}");
                if (!lenMatch || !clipMatch)
                    Debug.LogError($"[BT] ANIM MISMATCH skill={skillId} playing={clipName}({stateLen:0.000}s) bound={bindName}({bindLen:0.000}s)");
            }
            return hits;
        }

        public void EnterStun(float seconds)
        {
            _stunUntil = Time.time + seconds;
            if (_nav != null) _nav.isStopped = true;
            Invoke(nameof(EndStun), Mathf.Max(0.01f, seconds));
        }

        void EndStun()
        {
            if (_nav != null) _nav.isStopped = false;
        }

        public void Die()
        {
            _dead = true;
            if (_nav != null) _nav.isStopped = true;
            foreach (var c in GetComponentsInChildren<Collider>()) c.enabled = false;
            if (logDecisions) Debug.Log("[BT] die");
        }

        public bool ReturnToSpawn(float arriveDistance)
        {
            if (_nav == null) return false;
            _nav.stoppingDistance = Mathf.Max(0.1f, arriveDistance);
            _nav.SetDestination(_spawn);
            if (_nav.pathPending) return false;
            return _nav.remainingDistance <= _nav.stoppingDistance + 0.1f;
        }

        void OnDrawGizmos()
        {
            if (!drawThreatGizmos) return;

            foreach (var pair in _threat)
            {
                if (pair.Key == null) continue;
                var t = Mathf.Clamp01(pair.Value / 100f);
                Gizmos.color = Color.Lerp(Color.yellow, Color.red, t);
                Gizmos.DrawLine(transform.position + Vector3.up, pair.Key.transform.position + Vector3.up);
#if UNITY_EDITOR
                UnityEditor.Handles.Label(pair.Key.transform.position + Vector3.up * 1.2f, pair.Value.ToString("0"));
#endif
            }

            var current = CurrentTarget as GameObject;
            if (current != null)
            {
                Gizmos.color = Color.cyan;
                Gizmos.DrawWireSphere(current.transform.position, 0.6f);
            }
        }

        public void Log(string message)
        {
            if (logDecisions) Debug.Log("[BT] " + message);
        }
    }
}
