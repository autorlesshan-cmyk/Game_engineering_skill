using BehaviorDesigner.Runtime;
using BehaviorDesigner.Runtime.Tasks;
using UnityEngine;
using Tooltip = UnityEngine.TooltipAttribute;

namespace DSH.AI.BD
{
    [TaskCategory("DSH/战斗")]
    [TaskDescription("让宿主进入硬直状态；硬直期间本节点返回 Running，结束后 Success。")]
    public class EnterHitStun : Action
    {
        [Tooltip("硬直时长（秒）。")]
        public SharedFloat duration = 0.6f;

        private IStunnable _stunnable;
        private float _endTime;

        public override void OnStart()
        {
            var owner = GetDefaultGameObject(null);
            _stunnable = owner != null ? owner.GetComponent<IStunnable>() : null;
            if (_stunnable != null)
            {
                _stunnable.EnterStun(duration.Value);
                _endTime = Time.time + duration.Value;
            }
        }

        public override TaskStatus OnUpdate()
        {
            if (_stunnable == null) return TaskStatus.Failure;
            return Time.time >= _endTime && !_stunnable.IsStunned
                ? TaskStatus.Success
                : TaskStatus.Running;
        }

        public override void OnReset()
        {
            duration = 0.6f;
        }
    }
}
