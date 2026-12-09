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

        /// <summary>
        /// 技能绑定的动画剪辑名（可选，对应 AnimatorController 里的剪辑 asset 名）。
        /// 运行时拿它查真实剪辑长度，用来校验"技能时长 ↔ 动画时长"是否对得上；
        /// 为空表示不校验。注意这是剪辑名，不是 Animator 状态名：
        /// Play() 要传状态名（如 attack），校验要传剪辑名（如 Combo_Attack_02_All）。
        /// </summary>
        public string AnimClip;

        /// <summary>
        /// 该技能占用绑定动画的比例，取值 [0,1]，缺省 1.0＝整段。
        /// 小于 1 时，收招事件请求切回 Idle 的时机不能早于动画进度 animEnd：
        /// 例如 4.25s 的剪辑只用前 40%，切回发生在 0.4×4.25=1.70s，而不是收招阶段起点。
        /// 只改"何时切回"，不改变命中判定时刻。
        /// </summary>
        public float AnimEnd = 1f;

        /// <summary>该技能实际占用的动画秒数（animEnd × 剪辑长度）；剪辑长度未知返回 0。</summary>
        public float AnimWindowSeconds(float clipLength)
        {
            if (clipLength <= 0f) return 0f;
            var end = AnimEnd;
            if (end < 0f) end = 0f;
            if (end > 1f) end = 1f;
            return end * clipLength;
        }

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

    /// <summary>
    /// 动画窗口的"切回闸门"：技能声明 animEnd&lt;1 时，收招的 playAnim 不能立刻执行，
    /// 要等动画进度走到 animEnd。这里只做纯时间计算，不碰 Animator，方便自测；
    /// Unity 适配层在真正 Play 之前用当前归一化进度打日志。
    /// </summary>
    public sealed class DeferredAnimSwitch
    {
        public bool Pending { get; private set; }
        /// <summary>到点后要播放的动画（通常是 idle 状态名）。</summary>
        public string Clip { get; private set; }
        /// <summary>相对技能开始的切回时刻（秒）。</summary>
        public float DueSkillTime { get; private set; }
        /// <summary>目标归一化进度（animEnd）。</summary>
        public float TargetNorm { get; private set; }
        public float ClipLength { get; private set; }

        /// <summary>
        /// 请求延迟切回。已经到达/超过 animEnd，或剪辑长度未知时返回 false（调用方应立即切回）。
        /// </summary>
        public bool Request(string clip, float skillElapsed, float clipLength, float animEnd)
        {
            Clear();
            if (string.IsNullOrEmpty(clip) || clipLength <= 0f) return false;

            var target = animEnd;
            if (target < 0f) target = 0f;
            if (target > 1f) target = 1f;
            var due = target * clipLength;
            if (skillElapsed >= due - 1e-4f) return false;

            Pending = true;
            Clip = clip;
            DueSkillTime = due;
            TargetNorm = target;
            ClipLength = clipLength;
            return true;
        }

        public float Progress(float skillElapsed) =>
            ClipLength > 0f ? skillElapsed / ClipLength : 0f;

        public bool IsDue(float skillElapsed) =>
            Pending && skillElapsed >= DueSkillTime - 1e-4f;

        public void Clear()
        {
            Pending = false;
            Clip = null;
            DueSkillTime = 0f;
            TargetNorm = 1f;
            ClipLength = 0f;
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
