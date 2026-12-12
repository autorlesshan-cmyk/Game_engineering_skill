#if UNITY_EDITOR
using System;
using System.Collections.Generic;
using System.Globalization;

namespace DSH.SkillEditor
{
    /// <summary>技能事件的一个参数（有序 key-value）。</summary>
    public sealed class SkillEditorArg
    {
        public string Key;
        public SkillJsonValue Value;

        public SkillEditorArg() { }

        public SkillEditorArg(string key, SkillJsonValue value)
        {
            Key = key;
            Value = value;
        }

        public SkillEditorArg Clone()
        {
            return new SkillEditorArg(Key, Value != null ? Value.Clone() : null);
        }
    }

    /// <summary>编辑器里的一个技能事件。</summary>
    public sealed class SkillEditorEvent
    {
        string _at;
        double _atValue;

        public string Type = "";

        /// <summary>事件时刻（秒）。用属性写回时清掉原始字面量，保存时按规范格式输出。</summary>
        public double At
        {
            get { return _atValue; }
            set
            {
                // 只有真正改值才丢弃原始字面量；UI 每帧回写同值不应破坏"载入→保存"等价。
                if (!_atValue.Equals(value)) _at = null;
                _atValue = value;
            }
        }

        /// <summary>加载时保留的 at 原始字面量（如 "0.0"），未编辑时逐 token 写回。</summary>
        public string AtRaw
        {
            get { return _at; }
            set { _at = value; }
        }

        /// <summary>原文件是否有 at 字段（缺省时运行时会按 0 处理）。</summary>
        public bool HasAt = true;

        public bool HasArgs = true;
        public List<SkillEditorArg> Args = new List<SkillEditorArg>();

        /// <summary>不在运行时 schema 内、但原文件里存在的成员（原样保留，避免载入→保存丢字段）。</summary>
        public List<SkillJsonMember> ExtraMembers = new List<SkillJsonMember>();

        public SkillEditorArg FindArg(string key)
        {
            foreach (var a in Args)
                if (a.Key == key) return a;
            return null;
        }

        public string GetStringArg(string key, string fallback = "")
        {
            var a = FindArg(key);
            if (a == null || a.Value == null || a.Value.Kind != SkillJsonKind.String) return fallback;
            return a.Value.StringValue ?? fallback;
        }

        public double GetNumberArg(string key, double fallback = 0)
        {
            var a = FindArg(key);
            if (a == null || a.Value == null || a.Value.Kind != SkillJsonKind.Number) return fallback;
            return a.Value.NumberValue;
        }

        public bool HasNumberArg(string key)
        {
            var a = FindArg(key);
            return a != null && a.Value != null && a.Value.Kind == SkillJsonKind.Number;
        }

        public void SetStringArg(string key, string value)
        {
            var a = FindArg(key);
            if (a == null)
            {
                Args.Add(new SkillEditorArg(key, SkillJsonValue.FromString(value ?? "")));
                return;
            }
            a.Value = SkillJsonValue.FromString(value ?? "");
        }

        public void SetNumberArg(string key, double value, bool integer = false)
        {
            var a = FindArg(key);
            if (a == null)
            {
                Args.Add(new SkillEditorArg(key, SkillJsonValue.FromNumber(value, integer)));
                return;
            }
            a.Value = SkillJsonValue.FromNumber(value, integer);
        }

        public void RemoveArg(string key)
        {
            for (var i = 0; i < Args.Count; i++)
            {
                if (Args[i].Key == key) { Args.RemoveAt(i); return; }
            }
        }

        public SkillEditorEvent Clone()
        {
            var copy = new SkillEditorEvent
            {
                Type = Type,
                At = At,
                AtRaw = AtRaw,
                HasAt = HasAt,
                HasArgs = HasArgs,
            };
            foreach (var a in Args) copy.Args.Add(a.Clone());
            foreach (var m in ExtraMembers) copy.ExtraMembers.Add(m.Clone());
            return copy;
        }

        /// <summary>各事件类型在编辑器里暴露的规范参数顺序（与手写 JSON 的字段顺序一致）。</summary>
        public static readonly string[] KnownTypes = { "playAnim", "hitbox", "vfx", "move" };

        public static string[] KnownArgKeys(string type)
        {
            switch (type)
            {
                case "playAnim": return new[] { "clip" };
                case "hitbox": return new[] { "radius", "forwardOffset", "damage", "maxTargets" };
                case "vfx": return new[] { "id" };
                case "move": return new[] { "distance", "duration" };
                default: return new string[0];
            }
        }

        /// <summary>新建事件：按规范顺序填默认参数，用户可在窗口里改。</summary>
        public static SkillEditorEvent Create(string type)
        {
            var evt = new SkillEditorEvent { Type = type, At = 0, HasAt = true, HasArgs = true };
            switch (type)
            {
                case "playAnim":
                    evt.SetStringArg("clip", "attack");
                    break;
                case "hitbox":
                    evt.SetNumberArg("radius", 2.0);
                    evt.SetNumberArg("forwardOffset", 1.0);
                    evt.SetNumberArg("damage", 10, true);
                    evt.SetNumberArg("maxTargets", 3, true);
                    break;
                case "vfx":
                    evt.SetStringArg("id", "hit_effect");
                    break;
                case "move":
                    evt.SetNumberArg("distance", 1.0);
                    evt.SetNumberArg("duration", 0.2);
                    break;
            }
            return evt;
        }
    }

    /// <summary>编辑器里的一个技能阶段。</summary>
    public sealed class SkillEditorPhase
    {
        string _durationRaw;
        double _durationValue;

        public string Name = "";

        /// <summary>阶段时长（秒）。写回时清掉原始字面量，保存时按规范格式输出。</summary>
        public double Duration
        {
            get { return _durationValue; }
            set
            {
                if (!_durationValue.Equals(value)) _durationRaw = null;
                _durationValue = value;
            }
        }

        public string DurationRaw
        {
            get { return _durationRaw; }
            set { _durationRaw = value; }
        }

        public List<SkillEditorEvent> Events = new List<SkillEditorEvent>();
        public List<SkillJsonMember> ExtraMembers = new List<SkillJsonMember>();

        public SkillEditorPhase Clone()
        {
            var copy = new SkillEditorPhase { Name = Name, Duration = Duration, DurationRaw = DurationRaw };
            foreach (var e in Events) copy.Events.Add(e.Clone());
            foreach (var m in ExtraMembers) copy.ExtraMembers.Add(m.Clone());
            return copy;
        }
    }

    /// <summary>一条校验结果；IsError=false 表示警告（不阻止保存）。</summary>
    public sealed class SkillEditorIssue
    {
        public string Path;
        public string Message;
        public bool IsError;

        public SkillEditorIssue(string path, string message, bool isError = true)
        {
            Path = path;
            Message = message;
            IsError = isError;
        }

        public override string ToString()
        {
            return (IsError ? "[错误] " : "[警告] ") + Message;
        }
    }

    /// <summary>
    /// 技能编辑器的内存模型。这里是"编辑器产物"的单一真源：
    /// 窗口 UI 改它，SkillEditorJson 读写它，校验也只看它。
    /// </summary>
    public sealed class SkillEditorModel
    {
        public string Id = "";
        public string Name = "";

        // ---- 标量字段：值 + 原始字面量（保证 载入→保存 逐 token 等价，含 "0" vs "0.0"）----
        double _cooldownValue;
        string _cooldownRaw;

        /// <summary>可选字段是否出现在 JSON 里（载入时记录，保存时按原样保留）。</summary>
        public bool HasCooldown = true;

        public double Cooldown
        {
            get { return _cooldownValue; }
            set
            {
                if (!_cooldownValue.Equals(value)) _cooldownRaw = null;
                _cooldownValue = value;
            }
        }

        public string CooldownRaw
        {
            get { return _cooldownRaw; }
            set { _cooldownRaw = value; }
        }

        public bool HasAnimClip;
        public string AnimClip = "";

        double _animEndValue = 1.0;
        string _animEndRaw;
        public bool HasAnimEnd = true;

        public double AnimEnd
        {
            get { return _animEndValue; }
            set
            {
                if (!_animEndValue.Equals(value)) _animEndRaw = null;
                _animEndValue = value;
            }
        }

        public string AnimEndRaw
        {
            get { return _animEndRaw; }
            set { _animEndRaw = value; }
        }

        double _cancelableFromValue = -1.0;
        string _cancelableFromRaw;
        public bool HasCancelableFrom;

        public double CancelableFrom
        {
            get { return _cancelableFromValue; }
            set
            {
                if (!_cancelableFromValue.Equals(value)) _cancelableFromRaw = null;
                _cancelableFromValue = value;
            }
        }

        public string CancelableFromRaw
        {
            get { return _cancelableFromRaw; }
            set { _cancelableFromRaw = value; }
        }

        public List<SkillEditorPhase> Phases = new List<SkillEditorPhase>();

        /// <summary>不在运行时 schema 内、但原文件里存在的顶层成员（原样保留）。</summary>
        public List<SkillJsonMember> ExtraTopLevel = new List<SkillJsonMember>();

        /// <summary>文件路径（只用于窗口显示，不序列化）。</summary>
        public string SourcePath;

        /// <summary>窗口里的未保存标记。</summary>
        public bool Dirty;

        public const double TimeEpsilon = 1e-4;

        public static SkillEditorModel CreateNew(string id)
        {
            var model = new SkillEditorModel
            {
                Id = id ?? "",
                Name = "新技能",
                HasCooldown = true,
                Cooldown = 0,
                HasAnimEnd = true,
                AnimEnd = 1.0,
                HasCancelableFrom = false,
                CancelableFrom = -1.0,
            };
            model.Phases.Add(new SkillEditorPhase { Name = "前摇", Duration = 0.3 });
            return model;
        }

        public SkillEditorModel Clone()
        {
            var copy = new SkillEditorModel
            {
                Id = Id,
                Name = Name,
                HasCooldown = HasCooldown,
                Cooldown = Cooldown,
                CooldownRaw = CooldownRaw,
                HasAnimClip = HasAnimClip,
                AnimClip = AnimClip,
                HasAnimEnd = HasAnimEnd,
                AnimEnd = AnimEnd,
                AnimEndRaw = AnimEndRaw,
                HasCancelableFrom = HasCancelableFrom,
                CancelableFrom = CancelableFrom,
                CancelableFromRaw = CancelableFromRaw,
                SourcePath = SourcePath,
                Dirty = Dirty,
            };
            foreach (var p in Phases) copy.Phases.Add(p.Clone());
            foreach (var m in ExtraTopLevel) copy.ExtraTopLevel.Add(m.Clone());
            return copy;
        }

        public double TotalDuration
        {
            get
            {
                var total = 0.0;
                foreach (var p in Phases) total += p.Duration;
                return total;
            }
        }

        /// <summary>阶段时间窗：start 为前置阶段时长累加，end = start + duration（连续，天然不重叠）。</summary>
        public void PhaseWindow(int index, out double start, out double end)
        {
            start = 0;
            for (var i = 0; i < index && i < Phases.Count; i++) start += Phases[i].Duration;
            end = index >= 0 && index < Phases.Count ? start + Phases[index].Duration : start;
        }

        /// <summary>
        /// 保存前校验。错误会阻止保存并在窗口高亮对应字段；警告只提示。
        /// 硬约束与运行时 SkillParser 一致：animEnd 0~1、cooldown≥0、阶段 duration&gt;0、事件 at 不越界。
        /// </summary>
        public List<SkillEditorIssue> Validate()
        {
            var issues = new List<SkillEditorIssue>();

            if (string.IsNullOrWhiteSpace(Id))
                issues.Add(new SkillEditorIssue("id", "技能 ID 不能为空"));
            else if (!IsSafeFileStem(Id))
                issues.Add(new SkillEditorIssue("id", "技能 ID 只能包含字母/数字/下划线/中划线/点（会用作文件名）"));

            if (string.IsNullOrWhiteSpace(Name))
                issues.Add(new SkillEditorIssue("name", "技能名称不能为空"));

            if (HasCooldown)
            {
                if (double.IsNaN(Cooldown) || double.IsInfinity(Cooldown))
                    issues.Add(new SkillEditorIssue("cooldown", "冷却必须是有限数字"));
                else if (Cooldown < 0)
                    issues.Add(new SkillEditorIssue("cooldown", "冷却不能为负（运行时解析会报错）"));
            }

            if (HasAnimClip && string.IsNullOrWhiteSpace(AnimClip))
                issues.Add(new SkillEditorIssue("animClip", "已启用 animClip 时剪辑名不能为空"));

            if (HasAnimEnd)
            {
                if (double.IsNaN(AnimEnd) || double.IsInfinity(AnimEnd))
                    issues.Add(new SkillEditorIssue("animEnd", "animEnd 必须是 0~1 的数字"));
                else if (AnimEnd < 0 || AnimEnd > 1)
                    issues.Add(new SkillEditorIssue("animEnd", "animEnd 必须在 0~1 内（运行时解析会报错）"));
            }

            if (HasCancelableFrom && (double.IsNaN(CancelableFrom) || double.IsInfinity(CancelableFrom)))
                issues.Add(new SkillEditorIssue("cancelableFrom", "可取消起点必须是有限数字（-1 表示不可取消）"));

            if (Phases.Count == 0)
            {
                issues.Add(new SkillEditorIssue("phases", "技能至少需要一个阶段"));
            }
            else
            {
                var previousEnd = 0.0;
                for (var i = 0; i < Phases.Count; i++)
                {
                    var phase = Phases[i];
                    var path = "phases[" + i + "]";
                    if (string.IsNullOrWhiteSpace(phase.Name))
                        issues.Add(new SkillEditorIssue(path + ".name", "阶段 " + (i + 1) + " 的名称不能为空"));

                    var durationInvalid = double.IsNaN(phase.Duration) || double.IsInfinity(phase.Duration);
                    if (durationInvalid)
                        issues.Add(new SkillEditorIssue(path + ".duration", "阶段 " + (i + 1) + " 的时长必须是有限数字"));
                    else if (phase.Duration <= 0)
                        issues.Add(new SkillEditorIssue(path + ".duration", "阶段 " + (i + 1) + " 的时长必须大于 0"));

                    // 时间单调 / 不重叠：阶段按 duration 顺序排列，窗口必须严格递增；
                    // 这里显式复核窗口边界，未来若改成显式 start/end 存储也不会漏校验。
                    var start = previousEnd;
                    var safeDuration = durationInvalid ? 0 : phase.Duration;
                    var end = start + safeDuration;
                    if (start < -TimeEpsilon)
                        issues.Add(new SkillEditorIssue(path, "阶段开始时间不能为负"));
                    if (i > 0 && start < previousEnd - TimeEpsilon)
                        issues.Add(new SkillEditorIssue(path, "阶段与上一阶段重叠"));

                    for (var j = 0; j < phase.Events.Count; j++)
                    {
                        var evt = phase.Events[j];
                        var evtPath = path + ".events[" + j + "]";
                        if (string.IsNullOrWhiteSpace(evt.Type))
                            issues.Add(new SkillEditorIssue(evtPath + ".type", "事件类型不能为空"));

                        if (double.IsNaN(evt.At) || double.IsInfinity(evt.At))
                            issues.Add(new SkillEditorIssue(evtPath + ".at", "事件时刻必须是有限数字"));
                        else if (evt.At < 0)
                            issues.Add(new SkillEditorIssue(evtPath + ".at", "事件时刻不能为负"));
                        else if (!durationInvalid && evt.At > phase.Duration + TimeEpsilon)
                            issues.Add(new SkillEditorIssue(evtPath + ".at",
                                "事件 at=" + Format(evt.At) + " 超出阶段时长 " + Format(phase.Duration)));

                        // 内容型检查只给警告：运行时并不拒绝，但配错多半是笔误。
                        if (evt.Type == "hitbox")
                        {
                            var radius = evt.GetNumberArg("radius", 2.0);
                            var damage = evt.GetNumberArg("damage", 0);
                            var forward = evt.GetNumberArg("forwardOffset", 0);
                            if (radius <= 0) issues.Add(new SkillEditorIssue(evtPath + ".args[radius]", "命中半径应大于 0", false));
                            if (damage < 0) issues.Add(new SkillEditorIssue(evtPath + ".args[damage]", "伤害为负数", false));
                            if (forward < 0) issues.Add(new SkillEditorIssue(evtPath + ".args[forwardOffset]", "forwardOffset 为负数", false));
                        }

                        for (var k = 0; k < evt.Args.Count; k++)
                        {
                            var arg = evt.Args[k];
                            if (string.IsNullOrEmpty(arg.Key))
                                issues.Add(new SkillEditorIssue(evtPath + ".args[" + k + "]", "参数名不能为空"));
                            else if (arg.Value == null)
                                issues.Add(new SkillEditorIssue(evtPath + ".args[" + arg.Key + "]", "参数值缺失"));
                        }

                        var seen = new HashSet<string>();
                        foreach (var arg in evt.Args)
                        {
                            if (!string.IsNullOrEmpty(arg.Key) && !seen.Add(arg.Key))
                                issues.Add(new SkillEditorIssue(evtPath + ".args[" + arg.Key + "]", "参数名重复：" + arg.Key, false));
                        }
                    }

                    previousEnd = end;
                }

                if (HasCancelableFrom && CancelableFrom >= 0 && CancelableFrom > previousEnd + TimeEpsilon)
                    issues.Add(new SkillEditorIssue("cancelableFrom",
                        "可取消起点 " + Format(CancelableFrom) + "s 超过技能总时长 " + Format(previousEnd) + "s", false));
            }

            return issues;
        }

        public List<SkillEditorIssue> Errors()
        {
            return Validate().FindAll(x => x.IsError);
        }

        public bool HasErrors()
        {
            foreach (var issue in Validate())
                if (issue.IsError) return true;
            return false;
        }

        static bool IsSafeFileStem(string id)
        {
            foreach (var c in id)
            {
                if (char.IsLetterOrDigit(c) || c == '_' || c == '-' || c == '.') continue;
                return false;
            }
            return true;
        }

        public static string Format(double value)
        {
            return value.ToString("0.####", CultureInfo.InvariantCulture);
        }

        /// <summary>编辑器输入框用 float 编辑 double 时，消除 float 噪声（1.0499999 → 1.05）。</summary>
        public static double RoundForEdit(double value)
        {
            if (double.IsNaN(value) || double.IsInfinity(value)) return value;
            return Math.Round(value, 5);
        }
    }
}
#endif
