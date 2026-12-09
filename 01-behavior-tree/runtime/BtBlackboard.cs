using System;
using System.Globalization;

namespace DSH.BT
{
    // ---------------- 黑板节点 ----------------

    /// <summary>写黑板。value 支持数字、布尔、字符串；字符串里 "$key" 会解析成另一个黑板值。</summary>
    public sealed class SetBlackboard : BtNodeBase
    {
        readonly string _key;
        readonly object _value;

        public SetBlackboard(string key, object value) { _key = key; _value = value; Name = "SetBlackboard"; }

        public override BtStatus Tick(BtContext ctx)
        {
            ctx.Set(_key, BtBlackboard.Resolve(ctx, _value));
            return BtStatus.Success;
        }
    }

    /// <summary>比较黑板值与期望值（数字按容差、其他按相等）。</summary>
    public sealed class CheckBlackboard : BtNodeBase
    {
        readonly string _key;
        readonly object _expected;
        readonly float _tolerance;

        public CheckBlackboard(string key, object expected, float tolerance = 0.001f)
        {
            _key = key;
            _expected = expected;
            _tolerance = tolerance;
            Name = "CheckBlackboard";
        }

        public override BtStatus Tick(BtContext ctx)
        {
            var actual = ctx.Get<object>(_key);
            return BtBlackboard.AreEqual(BtBlackboard.Resolve(ctx, _expected), actual, _tolerance)
                ? BtStatus.Success
                : BtStatus.Failure;
        }
    }

    /// <summary>黑板值自增（用于冷却计数、阶段序号）。</summary>
    public sealed class AddBlackboard : BtNodeBase
    {
        readonly string _key;
        readonly double _delta;

        public AddBlackboard(string key, double delta) { _key = key; _delta = delta; Name = "AddBlackboard"; }

        public override BtStatus Tick(BtContext ctx)
        {
            var current = ctx.Get<object>(_key);
            var value = current is double d ? d : 0d;
            ctx.Set(_key, value + _delta);
            return BtStatus.Success;
        }
    }

    /// <summary>变量引用解析与比较。$key 读黑板；其余原样返回。</summary>
    public static class BtBlackboard
    {
        public static object Resolve(BtContext ctx, object value)
        {
            if (value is string s && s.Length > 1 && s[0] == '$')
                return ctx.Get<object>(s.Substring(1));
            return value;
        }

        public static bool AreEqual(object a, object b, float tolerance)
        {
            if (a is double da && b is double db) return Math.Abs(da - db) <= tolerance;
            if (a == null || b == null) return a == null && b == null;
            return a.Equals(b);
        }

        /// <summary>把 JSON 数字/布尔/字符串转成黑板值。</summary>
        public static object FromJson(object v)
        {
            if (v is string s) return s;
            if (v is bool b) return b;
            if (v is double d) return d;
            if (v == null) return null;
            return Convert.ToString(v, CultureInfo.InvariantCulture);
        }
    }
}
