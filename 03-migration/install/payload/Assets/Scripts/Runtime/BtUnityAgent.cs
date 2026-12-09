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
        [Tooltip("单个技能 JSON（可选，兼容旧用法）。留空且 skillJsonList 也为空时 TryCastSkill 恒失败。")]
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

        void Awake()
        {
            _nav = GetComponent<NavMeshAgent>();
            _spawn = transform.position;
            _book = new SkillBook(this);
            LoadSkill(skillJson);
            if (skillJsonList != null)
                foreach (var asset in skillJsonList) LoadSkill(asset);
            if (logDecisions) Debug.Log($"[BT] skills loaded {_book.Count}");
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
            return _book.TryCast(skillId, target);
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

        public void OnSkillStart(SkillDefinition skill) { if (logDecisions) Debug.Log($"[BT] skill start {skill.Id}"); }
        public void OnPhaseEnter(SkillDefinition skill, SkillPhase phase, int index)
        {
            if (logDecisions) Debug.Log($"[BT] phase enter {phase.Name} ({phase.Duration}s)");
        }
        public void OnPhaseExit(SkillDefinition skill, SkillPhase phase, int index) { }
        public void OnSkillEnd(SkillDefinition skill, bool interrupted)
        {
            if (logDecisions)
                Debug.Log($"[BT] skill end {(interrupted ? "interrupted" : "done")} at {skill.TotalDuration:0.00}s cooldown={skill.Cooldown:0.00}s");
        }

        public void OnSkillEvent(SkillDefinition skill, SkillPhase phase, SkillEvent evt)
        {
            switch (evt.Type)
            {
                case "playAnim":
                    var clip = evt.Str("clip", "idle");
                    if (logDecisions) Debug.Log($"[BT] anim {clip}");
                    var anim = GetComponentInChildren<Animator>();
                    if (anim != null) anim.Play(clip);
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
            if (logDecisions)
            {
                var anim = GetComponentInChildren<Animator>();
                var norm = -1f;
                var clipName = "none";
                if (anim != null && anim.runtimeAnimatorController != null)
                {
                    var st = anim.GetCurrentAnimatorStateInfo(0);
                    norm = st.normalizedTime % 1f;
                    clipName = st.shortNameHash.ToString();
                }
                Debug.Log($"[BT] hit {hits} animNorm={norm:0.000} state={clipName}");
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
