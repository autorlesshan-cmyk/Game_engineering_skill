using BehaviorDesigner.Runtime;
using BehaviorDesigner.Runtime.Tasks;
using UnityEngine;
using Tooltip = UnityEngine.TooltipAttribute;

namespace DSH.AI.BD
{
    [TaskCategory("DSH/战斗")]
    [TaskDescription("请求技能系统释放指定技能；施法期间保持 Running，结束返回 Success，无法释放返回 Failure。")]
    public class CastSkill : Action
    {
        [Tooltip("技能标识，由项目的技能系统解释。")]
        public SharedString skillId;

        [Tooltip("施法目标，通常与当前目标槽是同一个引用。")]
        public SharedGameObject target;

        private ISkillCaster _caster;

        public override void OnStart()
        {
            var owner = GetDefaultGameObject(null);
            _caster = owner != null ? owner.GetComponent<ISkillCaster>() : null;
        }

        public override TaskStatus OnUpdate()
        {
            if (_caster == null) return TaskStatus.Failure;

            if (_caster.IsCasting) return TaskStatus.Running;

            if (!_caster.CanCast(skillId.Value)) return TaskStatus.Failure;

            var t = target.Value != null ? target.Value.transform : null;
            return _caster.Cast(skillId.Value, t) ? TaskStatus.Success : TaskStatus.Failure;
        }

        public override void OnReset()
        {
            skillId = "";
            target = null;
        }
    }
}
