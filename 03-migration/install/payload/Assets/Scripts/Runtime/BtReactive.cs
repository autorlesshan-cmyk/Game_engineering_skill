using System.Collections.Generic;

namespace DSH.BT
{
    /// <summary>
    /// Guard：条件不满足时立即中断子节点并复位。
    /// 用于"追到一半目标没了就立刻回退"——不需要等子节点自己返回失败。
    /// </summary>
    public sealed class Guard : BtNodeBase
    {
        readonly IBtNode _condition;
        readonly IBtNode _child;
        bool _running;

        public Guard(IBtNode condition, IBtNode child)
        {
            _condition = condition;
            _child = child;
            Name = "Guard";
        }

        public override BtStatus Tick(BtContext ctx)
        {
            if (_condition.Tick(ctx) != BtStatus.Success)
            {
                if (_running)
                {
                    _child.Reset();   // 关键：中断时复位，避免残留 Running
                    _running = false;
                }
                return BtStatus.Failure;
            }

            var status = _child.Tick(ctx);
            _running = status == BtStatus.Running;
            if (!_running) _child.Reset();
            return status;
        }

        public override void Reset()
        {
            _running = false;
            _condition.Reset();
            _child.Reset();
        }
    }

    /// <summary>
    /// ReactiveSelector：每帧从第一个子节点重新评估。
    /// 高优先级分支一旦可用就抢占正在 Running 的低优先级分支，并复位它。
    /// 对比普通 Selector：普通 Selector 会"粘"在 Running 的子节点上直到它结束。
    /// </summary>
    public sealed class ReactiveSelector : BtNodeBase
    {
        readonly List<IBtNode> _children;
        IBtNode _active;

        public ReactiveSelector(List<IBtNode> children) { _children = children; Name = "ReactiveSelector"; }

        public override BtStatus Tick(BtContext ctx)
        {
            for (var i = 0; i < _children.Count; i++)
            {
                var child = _children[i];
                var status = child.Tick(ctx);

                if (status == BtStatus.Running)
                {
                    if (_active != null && !ReferenceEquals(_active, child))
                    {
                        _active.Reset();   // 抢占：旧分支复位
                    }
                    _active = child;
                    return BtStatus.Running;
                }

                if (status == BtStatus.Success)
                {
                    if (_active != null && !ReferenceEquals(_active, child)) _active.Reset();
                    _active = null;
                    return BtStatus.Success;
                }
            }

            if (_active != null) { _active.Reset(); _active = null; }
            return BtStatus.Failure;
        }

        public override void Reset()
        {
            _active = null;
            foreach (var c in _children) c.Reset();
        }
    }
}
