using UnityEngine;

namespace DSH.BT.Unity
{
    /// <summary>可被 AI 选中的目标。项目自己的角色组件实现它。</summary>
    public interface ITargetable
    {
        bool IsAlive { get; }
        bool IsSelectable { get; }
        Transform AimPoint { get; }
    }

    /// <summary>可受击对象。</summary>
    public interface IHittable
    {
        bool ApplyDamage(float amount, GameObject source);
    }

    /// <summary>可被硬直控制。</summary>
    public interface IStunnable
    {
        void EnterStun(float seconds);
        bool IsStunned { get; }
    }

    /// <summary>技能释放入口，由项目的技能系统实现。</summary>
    public interface ISkillCaster
    {
        bool CanCast(string skillId);
        bool Cast(string skillId, Transform target);
    }
}
