using BehaviorDesigner.Runtime;
using BehaviorDesigner.Runtime.Tasks;
using UnityEngine;
using Tooltip = UnityEngine.TooltipAttribute;

namespace DSH.AI.BD
{
    [TaskCategory("DSH/战斗")]
    [TaskDescription("处理死亡：通知受击接口、停止行为树、禁用碰撞。只应执行一次。")]
    public class OnDeath : Action
    {
        [Tooltip("死亡后是否禁用宿主碰撞体。")]
        public SharedBool disableColliders = true;

        private bool _done;

        public override TaskStatus OnUpdate()
        {
            if (_done) return TaskStatus.Success;

            var owner = GetDefaultGameObject(null);
            if (owner == null) return TaskStatus.Failure;

            var hittable = owner.GetComponent<IHittable>();
            hittable?.OnDeath();

            if (disableColliders.Value)
            {
                foreach (var col in owner.GetComponentsInChildren<Collider>())
                    col.enabled = false;
            }

            var tree = owner.GetComponent<BehaviorTree>();
            if (tree != null) tree.DisableBehavior();

            _done = true;
            return TaskStatus.Success;
        }

        public override void OnReset()
        {
            disableColliders = true;
            _done = false;
        }
    }
}
