using System;
using System.Collections.Generic;

namespace DSH.BT
{
    /// <summary>技能阶段：前摇 / 判定 / 收招 等。</summary>
    public sealed class SkillPhase
    {
        public string Name;
        public float Duration;
        public List<SkillEvent> Events = new List<SkillEvent>();
    }

    /// <summary>阶段内某个时刻要做的事。</summary>
    public sealed class SkillEvent
    {
        /// <summary>相对本阶段起点的偏移秒数。</summary>
        public float At;
        public string Type;
        public Dictionary<string, object> Args = new Dictionary<string, object>();
        public bool Fired;

        public float Num(string key, float fallback = 0f)
        {
            if (Args != null && Args.TryGetValue(key, out var v) && v is double d) return (float)d;
            return fallback;
        }

        public string Str(string key, string fallback = null)
        {
            if (Args != null && Args.TryGetValue(key, out var v) && v is string s) return s;
            return fallback;
        }
    }

    public sealed class SkillDefinition
    {
        public string Id;
        public string Name;
        public List<SkillPhase> Phases = new List<SkillPhase>();

        /// <summary>可取消起点（相对技能开始的秒数）；小于 0 表示不可取消。</summary>
        public float CancelableFrom = -1f;

        /// <summary>
        /// 冷却秒数，从"本次施放结束"（正常收招或被中断）开始计时。0 表示无冷却。
        /// 冷却由 SkillBook 记账；SkillRuntime 本身只关心阶段推进。
        /// </summary>
        public float Cooldown;

        public float TotalDuration
        {
            get
            {
                var t = 0f;
                foreach (var p in Phases) t += p.Duration;
                return t;
            }
        }
    }

    /// <summary>技能位移宿主（可选）。宿主实现了它，move 事件才会真正推动角色。</summary>
    public interface ISkillMotionHost
    {
        /// <summary>在指定时长内位移指定距离（正=向前，负=向后）。</summary>
        void BeginSkillMotion(float distance, float duration);
        bool IsSkillMotionActive { get; }
    }

    /// <summary>技能事件回调。运行时只负责"什么时候发生"，做什么由宿主决定。</summary>
    public interface ISkillHost
    {
        void OnSkillStart(SkillDefinition skill);
        void OnPhaseEnter(SkillDefinition skill, SkillPhase phase, int index);
        void OnSkillEvent(SkillDefinition skill, SkillPhase phase, SkillEvent evt);
        void OnPhaseExit(SkillDefinition skill, SkillPhase phase, int index);
        void OnSkillEnd(SkillDefinition skill, bool interrupted);
    }

    /// <summary>
    /// 可选的技能状态查询接口。宿主（代理）额外实现它，节点就能区分
    /// "冷却中"与"根本没配/被占用"，而不是只看到一个 false。
    /// 单独成接口是为了不给 IBtAgent 加必选成员——旧宿主不改也能编译。
    /// </summary>
    public interface ISkillStateSource
    {
        bool HasSkill(string skillId);
        bool IsSkillCoolingDown(string skillId);
        float GetSkillCooldownRemaining(string skillId);
    }
}
