using BehaviorDesigner.Runtime;
using BehaviorDesigner.Runtime.Tasks;
using UnityEngine;
using Tooltip = UnityEngine.TooltipAttribute;

namespace DSH.AI.BD
{
    [TaskCategory("DSH/调试")]
    [TaskDescription("把当前目标与仇恨表画出来，方便排查“为什么选了这个人”。仅编辑器可见。")]
    public class ThreatDebugDraw : Action
    {
        [Tooltip("当前目标槽。")]
        public SharedGameObject target;

        [Tooltip("显示时长（秒），0 表示本帧。")]
        public SharedFloat duration = 0f;

        public override TaskStatus OnUpdate()
        {
            var owner = GetDefaultGameObject(null);
            if (owner == null) return TaskStatus.Failure;

            var table = owner.GetComponent<ThreatTable>();
            var color = Color.cyan;

            if (target.Value != null)
                Debug.DrawLine(owner.transform.position + Vector3.up, target.Value.transform.position + Vector3.up, color, duration.Value);

            if (table != null)
            {
                // ThreatTable 自身在 OnDrawGizmos 里画全部仇恨线；这里只标注当前目标的仇恨值。
                var value = target.Value != null ? table.Get(target.Value) : 0f;
                if (value > 0f)
                    Debug.DrawRay(owner.transform.position + Vector3.up, Vector3.up * Mathf.Clamp(value / 20f, 0.2f, 3f), Color.red, duration.Value);
            }

            return TaskStatus.Success;
        }

        public override void OnReset()
        {
            target = null;
            duration = 0f;
        }
    }
}
