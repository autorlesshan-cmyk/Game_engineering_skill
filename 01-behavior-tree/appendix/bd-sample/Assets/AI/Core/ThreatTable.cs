using System.Collections.Generic;
using UnityEngine;

namespace DSH.AI
{
    /// <summary>
    /// 仇恨表：谁打了它、有多恨、多久衰减。
    /// 这是"数据"，不是 Task——行为树节点只负责读写它。
    /// </summary>
    public class ThreatTable : MonoBehaviour
    {
        [Tooltip("每点仇恨每秒衰减量。0 表示不衰减。")]
        public float decayPerSecond = 2f;

        [Tooltip("超过该距离的目标不再累加仇恨（但仍保留记录直到衰减完）。")]
        public float maxRange = 40f;

        readonly Dictionary<GameObject, float> _threat = new Dictionary<GameObject, float>();

        public void Add(GameObject source, float amount)
        {
            if (source == null || amount <= 0f) return;
            if (Vector3.Distance(transform.position, source.transform.position) > maxRange) return;

            _threat.TryGetValue(source, out var current);
            _threat[source] = current + amount;
        }

        public float Get(GameObject source)
        {
            return source != null && _threat.TryGetValue(source, out var v) ? v : 0f;
        }

        public void Clear(GameObject source)
        {
            if (source != null) _threat.Remove(source);
        }

        /// <summary>返回当前仇恨最高、且仍然有效的目标；没有则返回 null。</summary>
        public GameObject GetHighest()
        {
            GameObject best = null;
            float bestValue = 0f;

            foreach (var pair in _threat)
            {
                var go = pair.Key;
                if (go == null) continue;

                var targetable = go.GetComponent<ITargetable>();
                if (targetable != null && (!targetable.IsAlive || !targetable.IsSelectable)) continue;

                if (pair.Value > bestValue)
                {
                    bestValue = pair.Value;
                    best = go;
                }
            }

            return best;
        }

        /// <summary>清理已销毁或已失效的记录，避免表无限增长。</summary>
        public void Prune()
        {
            var dead = new List<GameObject>();
            foreach (var pair in _threat)
            {
                if (pair.Key == null) { dead.Add(pair.Key); continue; }
                var targetable = pair.Key.GetComponent<ITargetable>();
                if (targetable != null && !targetable.IsAlive) dead.Add(pair.Key);
            }
            foreach (var go in dead) _threat.Remove(go);
        }

        void Update()
        {
            if (decayPerSecond <= 0f) return;

            var keys = new List<GameObject>(_threat.Keys);
            foreach (var key in keys)
            {
                if (key == null) { _threat.Remove(key); continue; }
                var next = _threat[key] - decayPerSecond * Time.deltaTime;
                if (next <= 0f) _threat.Remove(key);
                else _threat[key] = next;
            }
        }

        /// <summary>调试用：在编辑器里画出仇恨对象。</summary>
        public void DrawGizmos()
        {
            foreach (var pair in _threat)
            {
                if (pair.Key == null) continue;
                Gizmos.color = Color.Lerp(Color.yellow, Color.red, Mathf.Clamp01(pair.Value / 100f));
                Gizmos.DrawLine(transform.position + Vector3.up, pair.Key.transform.position + Vector3.up);
            }
        }
    }
}
