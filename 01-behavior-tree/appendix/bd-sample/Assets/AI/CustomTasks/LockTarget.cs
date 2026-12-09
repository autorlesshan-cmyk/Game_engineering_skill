using BehaviorDesigner.Runtime;
using BehaviorDesigner.Runtime.Tasks;
using UnityEngine;
using Tooltip = UnityEngine.TooltipAttribute;

namespace DSH.AI.BD
{
    [TaskCategory("DSH/目标")]
    [TaskDescription("锁定当前目标：锁定期间选敌节点应保持该目标不切换；目标失效或超时自动解除。")]
    public class LockTarget : Action
    {
        [Tooltip("目标槽。本节点不改变目标，只标记它被锁定。")]
        public SharedGameObject target;

        [Tooltip("锁定标记，供选敌节点读取。")]
        public SharedBool isLocked;

        [Tooltip("锁定时长（秒），0 表示一直锁到目标失效。")]
        public SharedFloat duration = 0f;

        [Tooltip("读取到目标失效时自动解锁。")]
        public SharedBool autoUnlockOnInvalid = true;

        private float _unlockAt;

        public override void OnStart()
        {
            isLocked.Value = target.Value != null;
            _unlockAt = duration.Value > 0f ? Time.time + duration.Value : 0f;
        }

        public override TaskStatus OnUpdate()
        {
            if (!isLocked.Value) return TaskStatus.Success;

            if (autoUnlockOnInvalid.Value && !IsValid(target.Value))
            {
                isLocked.Value = false;
                return TaskStatus.Success;
            }

            if (_unlockAt > 0f && Time.time >= _unlockAt)
            {
                isLocked.Value = false;
                return TaskStatus.Success;
            }

            return TaskStatus.Running;
        }

        private static bool IsValid(GameObject go)
        {
            if (go == null) return false;
            var targetable = go.GetComponent<ITargetable>();
            return targetable == null || (targetable.IsAlive && targetable.IsSelectable);
        }

        public override void OnReset()
        {
            target = null;
            isLocked = false;
            duration = 0f;
            autoUnlockOnInvalid = true;
        }
    }
}
