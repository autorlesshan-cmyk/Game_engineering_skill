using UnityEngine;

namespace DSH.AI
{
    /// <summary>
    /// 目标可被选中的条件。项目用自己的实现挂到候选目标上。
    /// 这些接口刻意保持很小：只描述"AI 需要知道什么"，不规定项目怎么实现。
    /// </summary>
    public interface ITargetable
    {
        bool IsAlive { get; }
        bool IsSelectable { get; }
        Transform AimPoint { get; }
    }

    /// <summary>受击与死亡。返回是否真的造成了伤害。</summary>
    public interface IHittable
    {
        bool ApplyDamage(float amount, GameObject source);
        void OnDeath();
    }

    /// <summary>硬直/控制状态。</summary>
    public interface IStunnable
    {
        void EnterStun(float seconds);
        bool IsStunned { get; }
    }

    /// <summary>技能释放入口。由项目的技能系统实现；本仓库不提供技能编辑器。</summary>
    public interface ISkillCaster
    {
        bool CanCast(string skillId);
        bool Cast(string skillId, Transform target);
        bool IsCasting { get; }
    }
}
