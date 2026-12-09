using System;
using System.Collections.Generic;

namespace DSH.BT
{
    /// <summary>把树 JSON 构建成可执行节点。未知节点类型直接报错，不静默忽略。</summary>
    public static class BtBuilder
    {
        public static IBtNode Build(string json)
        {
            var root = BtJson.Obj(BtJson.Parse(json));
            if (root == null) throw new FormatException("树的根必须是一个对象");
            var nodeObj = BtJson.Obj(root.ContainsKey("root") ? root["root"] : root);
            if (nodeObj == null) throw new FormatException("缺少 root 节点");
            return BuildNode(nodeObj);
        }

        public static IBtNode BuildNode(Dictionary<string, object> node)
        {
            var type = BtJson.Str(node.ContainsKey("type") ? node["type"] : null);
            if (string.IsNullOrEmpty(type)) throw new FormatException("节点缺少 type");

            var args = node.ContainsKey("args") ? BtJson.Obj(node["args"]) : new Dictionary<string, object>();
            var children = BuildChildren(node);

            switch (type)
            {
                case "Sequence": return new Sequence(children);
                case "Selector": return new Selector(children);
                case "ReactiveSelector": return new ReactiveSelector(children);
                case "Guard": return new Guard(Two("Guard", children)[0], Two("Guard", children)[1]);
                case "SetBlackboard": return new SetBlackboard(RequireStr(args, "key"),
                    BtBlackboard.FromJson(Arg(args, "value")));
                case "CheckBlackboard": return new CheckBlackboard(RequireStr(args, "key"),
                    BtBlackboard.FromJson(Arg(args, "expected")),
                    (float)BtJson.Num(Arg(args, "tolerance"), 0.001));
                case "AddBlackboard": return new AddBlackboard(RequireStr(args, "key"),
                    BtJson.Num(Arg(args, "delta"), 1));
                case "Parallel": return new Parallel(children);
                case "Inverter": return new Inverter(One(type, children));
                case "Repeater": return new Repeater(One(type, children), (int)BtJson.Num(Arg(args, "times"), 1));

                case "Wait": return new Wait((float)BtJson.Num(Arg(args, "seconds"), 1));
                case "Log": return new LogNode(BtJson.Str(Arg(args, "text"), "tick"));
                case "HasTarget": return new HasTarget();
                case "IsTargetValid": return new IsTargetValid();
                case "SelectTarget": return new SelectTarget();
                case "LockTarget": return new LockTarget();
                case "MoveToTarget": return new MoveToTarget((float)BtJson.Num(Arg(args, "stopDistance"), 2));
                case "CastSkill": return new CastSkill(RequireStr(args, "skill"));
                case "CastBestSkill": return new CastBestSkill(RequireSkillList(args));
                case "HitBox": return new HitBox(
                    (float)BtJson.Num(Arg(args, "radius"), 1.5),
                    (float)BtJson.Num(Arg(args, "forwardOffset"), 1),
                    (float)BtJson.Num(Arg(args, "damage"), 10),
                    (int)BtJson.Num(Arg(args, "maxTargets"), 4));
                case "EnterStun": return new EnterStun((float)BtJson.Num(Arg(args, "seconds"), 0.6));
                case "Die": return new Die();
                case "ReturnToSpawn": return new ReturnToSpawn((float)BtJson.Num(Arg(args, "arriveDistance"), 1));
                case "Patrol": return new Patrol((float)BtJson.Num(Arg(args, "arriveDistance"), 1));

                default:
                    throw new FormatException($"未知节点类型：{type}。新增节点时先注册到 BtBuilder。");
            }
        }

        static IBtNode One(string type, List<IBtNode> children)
        {
            if (children.Count != 1)
                throw new FormatException($"{type} 需要且只需要 1 个子节点，实际 {children.Count}");
            return children[0];
        }

        static List<IBtNode> Two(string type, List<IBtNode> children)
        {
            if (children.Count != 2)
                throw new FormatException($"{type} 需要 2 个子节点（条件 + 主体），实际 {children.Count}");
            return children;
        }

        static object Arg(Dictionary<string, object> args, string key) =>
            args != null && args.ContainsKey(key) ? args[key] : null;

        static string RequireStr(Dictionary<string, object> args, string key)
        {
            var v = BtJson.Str(Arg(args, key));
            if (string.IsNullOrEmpty(v)) throw new FormatException($"缺少必填参数：{key}");
            return v;
        }

        static List<string> RequireSkillList(Dictionary<string, object> args)
        {
            var arr = BtJson.Arr(Arg(args, "skills"));
            if (arr == null || arr.Count == 0)
                throw new FormatException("CastBestSkill 需要非空的 skills 数组");
            var list = new List<string>();
            foreach (var v in arr)
            {
                var id = BtJson.Str(v);
                if (string.IsNullOrEmpty(id))
                    throw new FormatException("CastBestSkill 的 skills 只能包含技能 id 字符串");
                list.Add(id);
            }
            return list;
        }

        static List<IBtNode> BuildChildren(Dictionary<string, object> node)
        {
            var list = new List<IBtNode>();
            if (!node.ContainsKey("children")) return list;
            var arr = BtJson.Arr(node["children"]);
            if (arr == null) return list;
            foreach (var c in arr)
            {
                var child = BtJson.Obj(c);
                if (child == null) throw new FormatException("children 里必须都是对象");
                list.Add(BuildNode(child));
            }
            return list;
        }
    }

    /// <summary>运行时外壳：按固定步长驱动整棵树。</summary>
    public sealed class BtRunner
    {
        readonly IBtNode _root;
        readonly BtContext _ctx;

        public BtRunner(string json, IBtAgent agent)
        {
            _root = BtBuilder.Build(json);
            _ctx = new BtContext(agent);
        }

        public BtStatus LastStatus { get; private set; } = BtStatus.Failure;

        public BtStatus Tick(float deltaTime)
        {
            _ctx.DeltaTime = deltaTime;
            LastStatus = _root.Tick(_ctx);
            if (LastStatus != BtStatus.Running) _root.Reset();
            return LastStatus;
        }

        public void Reset() => _root.Reset();
    }
}
