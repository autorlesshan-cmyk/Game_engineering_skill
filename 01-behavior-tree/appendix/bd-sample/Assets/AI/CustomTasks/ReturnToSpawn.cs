using BehaviorDesigner.Runtime;
using BehaviorDesigner.Runtime.Tasks;
using UnityEngine;
using UnityEngine.AI;
using Tooltip = UnityEngine.TooltipAttribute;

namespace DSH.AI.BD
{
    [TaskCategory("DSH/移动")]
    [TaskDescription("脱离战斗：寻路回出生点，到达后返回 Success；寻路失败返回 Failure 并写入原因。")]
    public class ReturnToSpawn : Action
    {
        [Tooltip("出生点；为空时使用宿主初始位置。")]
        public SharedVector3 spawnPoint;

        [Tooltip("到达判定距离。")]
        public SharedFloat arriveDistance = 1.0f;

        [Tooltip("超时秒数，0 表示不超时。")]
        public SharedFloat timeout = 0f;

        [Tooltip("输出：失败原因（用于排查）。")]
        public SharedString lastError;

        private NavMeshAgent _agent;
        private Vector3 _spawn;
        private float _deadline;
        private bool _initialized;

        public override void OnStart()
        {
            var owner = GetDefaultGameObject(null);
            if (owner == null) return;

            _agent = owner.GetComponent<NavMeshAgent>();
            _spawn = spawnPoint.Value == Vector3.zero ? owner.transform.position : spawnPoint.Value;
            _deadline = timeout.Value > 0f ? Time.time + timeout.Value : 0f;
            _initialized = true;

            if (_agent != null) _agent.SetDestination(_spawn);
        }

        public override TaskStatus OnUpdate()
        {
            if (!_initialized) return TaskStatus.Failure;

            if (_agent == null)
            {
                lastError.Value = "缺少 NavMeshAgent";
                return TaskStatus.Failure;
            }

            if (_deadline > 0f && Time.time > _deadline)
            {
                lastError.Value = "返回超时";
                return TaskStatus.Failure;
            }

            if (_agent.pathStatus == NavMeshPathStatus.PathInvalid)
            {
                lastError.Value = "寻路失败";
                return TaskStatus.Failure;
            }

            if (!_agent.pathPending && _agent.remainingDistance <= arriveDistance.Value)
                return TaskStatus.Success;

            return TaskStatus.Running;
        }

        public override void OnReset()
        {
            spawnPoint = Vector3.zero;
            arriveDistance = 1f;
            timeout = 0f;
            lastError = "";
            _initialized = false;
        }
    }
}
