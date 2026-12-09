using BehaviorDesigner.Runtime;
using BehaviorDesigner.Runtime.Tasks;
using UnityEngine;
using Tooltip = UnityEngine.TooltipAttribute;

namespace DSH.AI.BD
{
    [TaskCategory("DSH/战斗")]
    [TaskDescription("在指定帧做一次球形命中判定并对命中目标结算伤害。返回命中数是否大于 0。")]
    public class HitBox : Action
    {
        [Tooltip("判定半径。")]
        public SharedFloat radius = 1.5f;

        [Tooltip("判定中心相对宿主的偏移（前向）。")]
        public SharedFloat forwardOffset = 1.0f;

        [Tooltip("伤害值。")]
        public SharedFloat damage = 10f;

        [Tooltip("命中的图层。")]
        public LayerMask hitMask = ~0;

        [Tooltip("最大命中目标数，0 表示不限制。")]
        public SharedInt maxTargets = 4;

        [Tooltip("输出：本次是否命中。")]
        public SharedBool didHit;

        private static readonly Collider[] Buffer = new Collider[32];

        public override TaskStatus OnUpdate()
        {
            var owner = GetDefaultGameObject(null);
            if (owner == null) return TaskStatus.Failure;

            var center = owner.transform.position + owner.transform.forward * forwardOffset.Value;
            var count = Physics.OverlapSphereNonAlloc(center, radius.Value, Buffer, hitMask);

            var hits = 0;
            for (var i = 0; i < count; i++)
            {
                var col = Buffer[i];
                if (col == null) continue;
                if (col.transform.IsChildOf(owner.transform)) continue;

                var hittable = col.GetComponentInParent<IHittable>();
                if (hittable == null) continue;

                if (hittable.ApplyDamage(damage.Value, owner)) hits++;
                if (maxTargets.Value > 0 && hits >= maxTargets.Value) break;
            }

            didHit.Value = hits > 0;
            return didHit.Value ? TaskStatus.Success : TaskStatus.Failure;
        }

        public override void OnReset()
        {
            radius = 1.5f;
            forwardOffset = 1f;
            damage = 10f;
            maxTargets = 4;
            didHit = false;
        }
    }
}
