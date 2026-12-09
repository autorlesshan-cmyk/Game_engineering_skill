using BehaviorDesigner.Runtime;
using BehaviorDesigner.Runtime.Tasks;
using UnityEngine;
using Tooltip = UnityEngine.TooltipAttribute;

namespace DSH.AI.BD
{
    [TaskCategory("DSH/目标")]
    [TaskDescription("按仇恨表选出当前目标。优先写入 Current Target 变量；没有变量时写入宿主上的 TargetSlot 组件。")]
    public class SelectTargetByThreat : Action
    {
        [Tooltip("可选：当前目标槽变量。留空则写入宿主上的 TargetSlot。")]
        public SharedGameObject currentTarget;

        [Tooltip("低于该仇恨值不切换目标（0 表示大于 0 就选）。")]
        public SharedFloat minThreat = 0f;

        [Tooltip("勾选时，当前目标仍有效则保持不变（用于锁定后防止横跳）。")]
        public SharedBool keepCurrentIfValid = false;

        private ThreatTable _table;
        private TargetSlot _slot;

        /// <summary>宿主解析：BD 不同版本给 Task 填 GameObject 的方式不一样，这里逐级兜底。</summary>
        private GameObject ResolveOwner()
        {
            var go = GetDefaultGameObject(null);
            if (go != null) return go;
            if (Owner != null && Owner.gameObject != null) return Owner.gameObject;
            if (gameObject != null) return gameObject;
            if (transform != null) return transform.gameObject;
            return null;
        }

        public override void OnStart()
        {
            var owner = ResolveOwner();
            if (owner == null)
            {
                Debug.LogWarning("[DSH] SelectTargetByThreat 解析不到宿主物体");
                return;
            }

            _table = owner.GetComponent<ThreatTable>();
            if (_table == null) _table = owner.GetComponentInParent<ThreatTable>();
            _slot = owner.GetComponent<TargetSlot>();
            if (_slot == null) _slot = owner.GetComponentInParent<TargetSlot>();

            if (_table == null)
                Debug.LogWarning($"[DSH] 宿主 {owner.name} 及其父级都没有 ThreatTable");
        }

        GameObject ReadTarget() => currentTarget != null ? currentTarget.Value : (_slot != null ? _slot.Get() : null);

        void WriteTarget(GameObject go)
        {
            if (currentTarget != null) currentTarget.Value = go;
            if (_slot != null) _slot.Set(go);
        }

        public override TaskStatus OnUpdate()
        {
            if (_table == null)
            {
                Debug.LogWarning("[DSH] SelectTargetByThreat 需要宿主上有 ThreatTable");
                return TaskStatus.Failure;
            }

            var current = ReadTarget();
            if (keepCurrentIfValid.Value && IsStillValid(current))
                return TaskStatus.Success;

            var best = _table.GetHighest();
            if (best == null)
            {
                WriteTarget(null);
                return TaskStatus.Failure;
            }

            if (_table.Get(best) < minThreat.Value)
                return TaskStatus.Failure;

            WriteTarget(best);
            Debug.Log($"[DSH] SelectTargetByThreat -> {best.name} (threat={_table.Get(best):0.#})");
            return TaskStatus.Success;
        }

        private static bool IsStillValid(GameObject go)
        {
            if (go == null) return false;
            var targetable = go.GetComponent<ITargetable>();
            return targetable == null || (targetable.IsAlive && targetable.IsSelectable);
        }

        public override void OnReset()
        {
            currentTarget = null;
            minThreat = 0f;
            keepCurrentIfValid = false;
        }
    }
}
