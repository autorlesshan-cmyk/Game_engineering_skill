using System;
using System.Collections.Generic;

namespace DSH.BT
{
    /// <summary>行为树节点的三种返回值。Running 表示"还没做完，下一帧继续"。</summary>
    public enum BtStatus
    {
        Success,
        Failure,
        Running
    }

    /// <summary>宿主代理：运行时不认识 GameObject，只认识这个接口。引擎适配层实现它。</summary>
    public interface IBtAgent
    {
        bool IsAlive { get; }
        bool IsStunned { get; }

        /// <summary>当前目标槽。选敌节点写它，移动/技能节点读它。</summary>
        object CurrentTarget { get; set; }

        /// <summary>目标是否仍然有效（存活、可选中、未被销毁）。</summary>
        bool IsTargetValid(object target);

        /// <summary>按当前威胁/优先级选出目标；没有则返回 null。适配层实现具体规则。</summary>
        object SelectTarget();

        /// <summary>按目标移动；到达返回 true，仍在路上返回 false。</summary>
        bool MoveTowards(object target, float stopDistance);

        /// <summary>
        /// 请求释放技能；无法释放返回 false（技能不存在、已在施放、或仍在冷却）。
        /// 想区分失败原因时，代理额外实现 ISkillStateSource。
        /// </summary>
        bool TryCastSkill(string skillId, object target);

        /// <summary>技能是否仍在执行。</summary>
        bool IsSkillRunning { get; }

        /// <summary>中断当前技能（目标消失、被控等）。</summary>
        void InterruptSkill();

        /// <summary>在身前做一次命中判定并结算伤害；返回命中数量。</summary>
        int ApplyHit(float radius, float forwardOffset, float damage, int maxTargets);

        /// <summary>进入硬直。</summary>
        void EnterStun(float seconds);

        /// <summary>锁定状态：锁定期间选敌不应换目标。</summary>
        bool IsLocked { get; set; }

        /// <summary>死亡处理：停树、禁碰撞等由适配层决定。</summary>
        void Die();

        /// <summary>巡逻一步：朝当前路径点移动，到达后推进到下一个；返回是否到达了一个点。</summary>
        bool PatrolStep(float arriveDistance);

        /// <summary>回到出生点；到达返回 true。</summary>
        bool ReturnToSpawn(float arriveDistance);

        /// <summary>调试输出。</summary>
        void Log(string message);
    }

    /// <summary>节点接口。</summary>
    public interface IBtNode
    {
        string Name { get; }
        BtStatus Tick(BtContext ctx);
        void Reset();
    }

    /// <summary>一次 Tick 的上下文：黑板 + 宿主 + 时间。</summary>
    public sealed class BtContext
    {
        public readonly IBtAgent Agent;
        public readonly Dictionary<string, object> Blackboard = new Dictionary<string, object>();
        public float DeltaTime;

        public BtContext(IBtAgent agent)
        {
            Agent = agent;
        }

        public T Get<T>(string key, T fallback = default(T))
        {
            return Blackboard.TryGetValue(key, out var v) && v is T t ? t : fallback;
        }

        public void Set(string key, object value) => Blackboard[key] = value;
    }
}
