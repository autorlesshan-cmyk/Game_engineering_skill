using BehaviorDesigner.Runtime;
using BehaviorDesigner.Runtime.Tasks;
using UnityEngine;
using Tooltip = UnityEngine.TooltipAttribute;

namespace DSH.AI.BD
{
    [TaskCategory("DSH/目标")]
    [TaskDescription("检查目标是否仍然有效（存活、可选中、未被销毁）。用于攻击前的守卫。")]
    public class IsTargetValid : Conditional
    {
        [Tooltip("要检查的目标槽。")]
        public SharedGameObject target;

        public override TaskStatus OnUpdate()
        {
            var go = target.Value;
            if (go == null) return TaskStatus.Failure;

            var targetable = go.GetComponent<ITargetable>();
            if (targetable == null) return TaskStatus.Success; // 没实现接口时按"未失效"处理

            return targetable.IsAlive && targetable.IsSelectable
                ? TaskStatus.Success
                : TaskStatus.Failure;
        }

        public override void OnReset()
        {
            target = null;
        }
    }
}
