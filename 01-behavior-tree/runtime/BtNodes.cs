using System;
using System.Collections.Generic;

namespace DSH.BT
{
    public abstract class BtNodeBase : IBtNode
    {
        public string Name { get; protected set; }
        public virtual void Reset() { }
        public abstract BtStatus Tick(BtContext ctx);
        public override string ToString() => Name ?? GetType().Name;
    }

    // ---------------- 组合节点 ----------------

    /// <summary>顺序：依次执行子节点，任一失败即失败；有 Running 则保持。</summary>
    public sealed class Sequence : BtNodeBase
    {
        readonly List<IBtNode> _children;
        int _index;

        public Sequence(List<IBtNode> children) { _children = children; Name = "Sequence"; }

        public override BtStatus Tick(BtContext ctx)
        {
            while (_index < _children.Count)
            {
                var status = _children[_index].Tick(ctx);
                if (status == BtStatus.Running) return BtStatus.Running;
                if (status == BtStatus.Failure) { Reset(); return BtStatus.Failure; }
                _index++;
            }
            Reset();
            return BtStatus.Success;
        }

        public override void Reset()
        {
            _index = 0;
            foreach (var c in _children) c.Reset();
        }
    }

    /// <summary>选择：依次尝试子节点，任一成功即成功；全部失败才失败。</summary>
    public sealed class Selector : BtNodeBase
    {
        readonly List<IBtNode> _children;
        int _index;

        public Selector(List<IBtNode> children) { _children = children; Name = "Selector"; }

        public override BtStatus Tick(BtContext ctx)
        {
            while (_index < _children.Count)
            {
                var status = _children[_index].Tick(ctx);
                if (status == BtStatus.Running) return BtStatus.Running;
                if (status == BtStatus.Success) { Reset(); return BtStatus.Success; }
                _index++;
            }
            Reset();
            return BtStatus.Failure;
        }

        public override void Reset()
        {
            _index = 0;
            foreach (var c in _children) c.Reset();
        }
    }

    /// <summary>并行：每个 Tick 跑所有子节点；全部成功才成功，任一失败即失败。</summary>
    public sealed class Parallel : BtNodeBase
    {
        readonly List<IBtNode> _children;

        public Parallel(List<IBtNode> children) { _children = children; Name = "Parallel"; }

        public override BtStatus Tick(BtContext ctx)
        {
            var anyRunning = false;
            foreach (var c in _children)
            {
                var s = c.Tick(ctx);
                if (s == BtStatus.Failure) { Reset(); return BtStatus.Failure; }
                if (s == BtStatus.Running) anyRunning = true;
            }
            if (anyRunning) return BtStatus.Running;
            Reset();
            return BtStatus.Success;
        }

        public override void Reset() { foreach (var c in _children) c.Reset(); }
    }

    // ---------------- 装饰节点 ----------------

    public sealed class Inverter : BtNodeBase
    {
        readonly IBtNode _child;
        public Inverter(IBtNode child) { _child = child; Name = "Inverter"; }
        public override BtStatus Tick(BtContext ctx)
        {
            var s = _child.Tick(ctx);
            if (s == BtStatus.Running) return s;
            return s == BtStatus.Success ? BtStatus.Failure : BtStatus.Success;
        }
        public override void Reset() => _child.Reset();
    }

    public sealed class Repeater : BtNodeBase
    {
        readonly IBtNode _child;
        readonly int _times;
        int _done;

        public Repeater(IBtNode child, int times) { _child = child; _times = times <= 0 ? int.MaxValue : times; Name = "Repeater"; }

        public override BtStatus Tick(BtContext ctx)
        {
            var s = _child.Tick(ctx);
            if (s == BtStatus.Running) return s;
            _done++;
            _child.Reset();
            if (_done >= _times) { Reset(); return BtStatus.Success; }
            return BtStatus.Running;
        }

        public override void Reset() { _done = 0; _child.Reset(); }
    }

    // ---------------- 叶子：基础 ----------------

    public sealed class Wait : BtNodeBase
    {
        readonly float _seconds;
        float _elapsed;

        public Wait(float seconds) { _seconds = seconds; Name = "Wait"; }

        public override BtStatus Tick(BtContext ctx)
        {
            _elapsed += ctx.DeltaTime;
            if (_elapsed < _seconds) return BtStatus.Running;
            Reset();
            return BtStatus.Success;
        }

        public override void Reset() => _elapsed = 0f;
    }

    public sealed class LogNode : BtNodeBase
    {
        readonly string _text;
        public LogNode(string text) { _text = text; Name = "Log"; }
        public override BtStatus Tick(BtContext ctx) { ctx.Agent.Log(_text); return BtStatus.Success; }
    }

    public sealed class HasTarget : BtNodeBase
    {
        public HasTarget() { Name = "HasTarget"; }
        public override BtStatus Tick(BtContext ctx) =>
            ctx.Agent.CurrentTarget != null ? BtStatus.Success : BtStatus.Failure;
    }

    public sealed class IsTargetValid : BtNodeBase
    {
        public IsTargetValid() { Name = "IsTargetValid"; }
        public override BtStatus Tick(BtContext ctx) =>
            ctx.Agent.IsTargetValid(ctx.Agent.CurrentTarget) ? BtStatus.Success : BtStatus.Failure;
    }

    // ---------------- 叶子：战斗 ----------------

    public sealed class SelectTarget : BtNodeBase
    {
        public SelectTarget() { Name = "SelectTarget"; }

        public override BtStatus Tick(BtContext ctx)
        {
            var best = ctx.Agent.SelectTarget();
            if (best == null) { ctx.Agent.CurrentTarget = null; return BtStatus.Failure; }
            ctx.Agent.CurrentTarget = best;
            return BtStatus.Success;
        }
    }

    public sealed class LockTarget : BtNodeBase
    {
        public LockTarget() { Name = "LockTarget"; }

        public override BtStatus Tick(BtContext ctx)
        {
            var target = ctx.Agent.CurrentTarget;
            if (!ctx.Agent.IsTargetValid(target))
            {
                ctx.Agent.IsLocked = false;
                return BtStatus.Failure;
            }
            ctx.Agent.IsLocked = true;
            return BtStatus.Success;
        }
    }

    public sealed class MoveToTarget : BtNodeBase
    {
        readonly float _stopDistance;
        public MoveToTarget(float stopDistance) { _stopDistance = stopDistance; Name = "MoveToTarget"; }
        public override BtStatus Tick(BtContext ctx)
        {
            var target = ctx.Agent.CurrentTarget;
            if (target == null) return BtStatus.Failure;
            return ctx.Agent.MoveTowards(target, _stopDistance) ? BtStatus.Success : BtStatus.Running;
        }
    }

    public sealed class CastSkill : BtNodeBase
    {
        readonly string _skillId;
        bool _started;

        public CastSkill(string skillId) { _skillId = skillId; Name = "CastSkill"; }

        public override BtStatus Tick(BtContext ctx)
        {
            if (_started)
            {
                if (ctx.Agent.IsSkillRunning) return BtStatus.Running;
                Reset();
                return BtStatus.Success;
            }

            if (!ctx.Agent.TryCastSkill(_skillId, ctx.Agent.CurrentTarget)) return BtStatus.Failure;
            _started = true;
            return ctx.Agent.IsSkillRunning ? BtStatus.Running : BtStatus.Success;
        }

        public override void Reset() => _started = false;
    }

    /// <summary>
    /// 多技能选择：按 `skills` 顺序挑第一个"可用且不在冷却"的技能施放。
    /// 全部在冷却/不可用 → Failure（节点不会自己排队等待，等不等由上层树决定）。
    /// 代理实现 ISkillStateSource 时能区分"冷却中"与"不可用"，并把原因写进日志。
    /// </summary>
    public sealed class CastBestSkill : BtNodeBase
    {
        readonly List<string> _skills;
        bool _started;
        string _active;

        public CastBestSkill(IEnumerable<string> skills)
        {
            _skills = new List<string>(skills ?? new string[0]);
            Name = "CastBestSkill";
        }

        /// <summary>本次实际选中的技能 id；未开始时为 null。调试/接线用。</summary>
        public string ActiveSkill => _active;

        public override BtStatus Tick(BtContext ctx)
        {
            if (_started)
            {
                if (ctx.Agent.IsSkillRunning) return BtStatus.Running;
                Reset();
                return BtStatus.Success;
            }

            var state = ctx.Agent as ISkillStateSource;

            foreach (var id in _skills)
            {
                if (state != null)
                {
                    if (!state.HasSkill(id))
                    {
                        ctx.Agent.Log($"[CastBestSkill] {id} 未配置，跳过");
                        continue;
                    }
                    if (state.IsSkillCoolingDown(id))
                    {
                        ctx.Agent.Log($"[CastBestSkill] {id} 冷却中（剩 {state.GetSkillCooldownRemaining(id):0.00}s），跳过");
                        continue;
                    }
                }

                if (ctx.Agent.TryCastSkill(id, ctx.Agent.CurrentTarget))
                {
                    _started = true;
                    _active = id;
                    ctx.Agent.Log($"[CastBestSkill] 选 {id}");
                    return ctx.Agent.IsSkillRunning ? BtStatus.Running : BtStatus.Success;
                }

                ctx.Agent.Log($"[CastBestSkill] {id} 不可用，回退下一个");
            }

            ctx.Agent.Log("[CastBestSkill] 没有可施放的技能");
            return BtStatus.Failure;
        }

        public override void Reset()
        {
            _started = false;
            _active = null;
        }
    }

    public sealed class HitBox : BtNodeBase
    {
        readonly float _radius, _forward, _damage;
        readonly int _maxTargets;

        public HitBox(float radius, float forward, float damage, int maxTargets)
        {
            _radius = radius; _forward = forward; _damage = damage; _maxTargets = maxTargets;
            Name = "HitBox";
        }

        public override BtStatus Tick(BtContext ctx) =>
            ctx.Agent.ApplyHit(_radius, _forward, _damage, _maxTargets) > 0 ? BtStatus.Success : BtStatus.Failure;
    }

    public sealed class EnterStun : BtNodeBase
    {
        readonly float _seconds;
        public EnterStun(float seconds) { _seconds = seconds; Name = "EnterStun"; }
        public override BtStatus Tick(BtContext ctx)
        {
            ctx.Agent.EnterStun(_seconds);
            return BtStatus.Success;
        }
    }

    public sealed class Die : BtNodeBase
    {
        public Die() { Name = "Die"; }
        public override BtStatus Tick(BtContext ctx) { ctx.Agent.Die(); return BtStatus.Success; }
    }

    public sealed class Patrol : BtNodeBase
    {
        readonly float _arriveDistance;
        public Patrol(float arriveDistance) { _arriveDistance = arriveDistance; Name = "Patrol"; }

        public override BtStatus Tick(BtContext ctx)
        {
            ctx.Agent.PatrolStep(_arriveDistance);
            return BtStatus.Running;   // 巡逻是持续行为
        }
    }

    public sealed class ReturnToSpawn : BtNodeBase
    {
        readonly float _arriveDistance;
        public ReturnToSpawn(float arrive) { _arriveDistance = arrive; Name = "ReturnToSpawn"; }
        public override BtStatus Tick(BtContext ctx) =>
            ctx.Agent.ReturnToSpawn(_arriveDistance) ? BtStatus.Success : BtStatus.Running;
    }
}
