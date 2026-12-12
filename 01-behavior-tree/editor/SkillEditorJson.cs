#if UNITY_EDITOR
// 编辑器专用：技能 JSON 读写、等价性比较、运行时一致性检查。
using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Security.Cryptography;
using System.Text;
using DSH.BT;

namespace DSH.SkillEditor
{
    /// <summary>运行时 SkillBook 加载结果 + 与编辑器模型的逐字段一致性差异。</summary>
    public sealed class SkillRuntimeCheck
    {
        public bool Ok;
        /// <summary>是否被运行时成功加载（SkillBook.AddJson 不抛异常且能取到技能）。</summary>
        public bool RuntimeLoadable;
        public string Message = "";
        public List<string> Diffs = new List<string>();
        public SkillDefinition Definition;

        public static SkillRuntimeCheck Failure(string message)
        {
            return new SkillRuntimeCheck { Ok = false, RuntimeLoadable = false, Message = message };
        }
    }

    /// <summary>
    /// 技能 JSON 的编辑器读写层。
    ///
    /// 写回格式（规范格式，字段顺序稳定）：
    ///   id → name → cooldown? → animClip? → animEnd? → cancelableFrom? → phases
    /// 阶段：name → duration → events
    /// 事件：type → at → args（单行内联，与手写文件风格一致）
    ///
    /// 载入时保留数字字面量（"3.0" 不会被写成 "3"、"0" 不会被写成 "0.0"），
    /// 因此"手写 JSON 载入编辑器 → 不改动 → 保存"是逐 token 等价的（只差格式空白）。
    /// </summary>
    public static class SkillEditorJson
    {
        static readonly HashSet<string> TopLevelKeys = new HashSet<string> { "id", "name", "cooldown", "animClip", "animEnd", "cancelableFrom", "phases" };
        static readonly HashSet<string> PhaseKeys = new HashSet<string> { "name", "duration", "events" };
        static readonly HashSet<string> EventKeys = new HashSet<string> { "type", "at", "args" };

        // ------------------------------------------------------------------
        // 读取
        // ------------------------------------------------------------------

        public static SkillEditorModel LoadFile(string path)
        {
            if (!File.Exists(path)) throw new FileNotFoundException("技能文件不存在：" + path, path);
            var model = Load(File.ReadAllText(path, Encoding.UTF8));
            model.SourcePath = path;
            return model;
        }

        public static SkillEditorModel Load(string json)
        {
            var root = SkillJsonParser.Parse(json);
            if (root.Kind != SkillJsonKind.Object)
                throw new FormatException("技能 JSON 根必须是对象");

            var model = new SkillEditorModel();
            SkillJsonValue v;
            if (TryMember(root, "id", out v)) model.Id = AsString(v, "id");
            if (TryMember(root, "name", out v)) model.Name = AsString(v, "name");

            model.HasCooldown = false;
            model.Cooldown = 0;
            if (TryMember(root, "cooldown", out v) && v.Kind == SkillJsonKind.Number)
            {
                model.HasCooldown = true;
                model.Cooldown = v.NumberValue;
                model.CooldownRaw = v.NumberRaw;
            }

            model.HasAnimClip = false;
            if (TryMember(root, "animClip", out v) && v.Kind == SkillJsonKind.String)
            {
                model.HasAnimClip = true;
                model.AnimClip = v.StringValue ?? "";
            }

            model.HasAnimEnd = false;
            model.AnimEnd = 1.0;
            if (TryMember(root, "animEnd", out v) && v.Kind == SkillJsonKind.Number)
            {
                model.HasAnimEnd = true;
                model.AnimEnd = v.NumberValue;
                model.AnimEndRaw = v.NumberRaw;
            }

            model.HasCancelableFrom = false;
            model.CancelableFrom = -1.0;
            if (TryMember(root, "cancelableFrom", out v) && v.Kind == SkillJsonKind.Number)
            {
                model.HasCancelableFrom = true;
                model.CancelableFrom = v.NumberValue;
                model.CancelableFromRaw = v.NumberRaw;
            }

            if (!TryMember(root, "phases", out v))
                throw new FormatException("技能缺少 phases");
            if (v.Kind != SkillJsonKind.Array)
                throw new FormatException("phases 必须是数组");

            foreach (var item in v.Items)
            {
                if (item.Kind != SkillJsonKind.Object)
                    throw new FormatException("phases 的每一项必须是对象");
                var phase = new SkillEditorPhase();
                SkillJsonValue pv;
                if (TryMember(item, "name", out pv) && pv.Kind == SkillJsonKind.String)
                    phase.Name = pv.StringValue ?? "";
                if (TryMember(item, "duration", out pv) && pv.Kind == SkillJsonKind.Number)
                {
                    phase.Duration = pv.NumberValue;
                    phase.DurationRaw = pv.NumberRaw;
                }
                if (TryMember(item, "events", out pv))
                {
                    if (pv.Kind != SkillJsonKind.Array) throw new FormatException("阶段 events 必须是数组");
                    foreach (var e in pv.Items)
                    {
                        if (e.Kind != SkillJsonKind.Object)
                            throw new FormatException("events 的每一项必须是对象");
                        phase.Events.Add(LoadEvent(e));
                    }
                }
                foreach (var m in item.Members)
                    if (!PhaseKeys.Contains(m.Key))
                        phase.ExtraMembers.Add(m.Clone());
                model.Phases.Add(phase);
            }

            foreach (var m in root.Members)
                if (!TopLevelKeys.Contains(m.Key))
                    model.ExtraTopLevel.Add(m.Clone());

            return model;
        }

        static SkillEditorEvent LoadEvent(SkillJsonValue obj)
        {
            var evt = new SkillEditorEvent();
            SkillJsonValue v;
            if (TryMember(obj, "type", out v) && v.Kind == SkillJsonKind.String)
                evt.Type = v.StringValue ?? "";
            if (TryMember(obj, "at", out v) && v.Kind == SkillJsonKind.Number)
            {
                evt.HasAt = true;
                evt.At = v.NumberValue;
                evt.AtRaw = v.NumberRaw;
            }
            else
            {
                evt.HasAt = false;
                evt.At = 0;
            }
            if (TryMember(obj, "args", out v))
            {
                if (v.Kind != SkillJsonKind.Object) throw new FormatException("事件 args 必须是对象");
                evt.HasArgs = true;
                foreach (var m in v.Members)
                    evt.Args.Add(new SkillEditorArg(m.Key, m.Value.Clone()));
            }
            foreach (var m in obj.Members)
                if (!EventKeys.Contains(m.Key))
                    evt.ExtraMembers.Add(m.Clone());
            return evt;
        }

        static bool TryMember(SkillJsonValue obj, string key, out SkillJsonValue value)
        {
            value = null;
            if (obj == null || obj.Members == null) return false;
            foreach (var m in obj.Members)
            {
                if (m.Key != key) continue;
                value = m.Value;
                return true;
            }
            return false;
        }

        static string AsString(SkillJsonValue value, string field)
        {
            if (value == null || value.Kind != SkillJsonKind.String)
                throw new FormatException(field + " 必须是字符串");
            return value.StringValue ?? "";
        }

        // ------------------------------------------------------------------
        // 写回（规范格式）
        // ------------------------------------------------------------------

        public static string ToJson(SkillEditorModel model)
        {
            if (model == null) throw new ArgumentNullException("model");

            var members = new List<string>();
            members.Add("  \"id\": " + StringLiteral(model.Id));
            members.Add("  \"name\": " + StringLiteral(model.Name));
            if (model.HasCooldown)
                members.Add("  \"cooldown\": " + NumberLiteral(model.Cooldown, model.CooldownRaw, false));
            if (model.HasAnimClip)
                members.Add("  \"animClip\": " + StringLiteral(model.AnimClip ?? ""));
            if (model.HasAnimEnd)
                members.Add("  \"animEnd\": " + NumberLiteral(model.AnimEnd, model.AnimEndRaw, false));
            if (model.HasCancelableFrom)
                members.Add("  \"cancelableFrom\": " + NumberLiteral(model.CancelableFrom, model.CancelableFromRaw, false));
            members.Add("  \"phases\": " + PhasesLiteral(model.Phases));
            foreach (var extra in model.ExtraTopLevel)
                members.Add("  " + StringLiteral(extra.Key) + ": " + SkillJsonWriter.Inline(extra.Value));

            var sb = new StringBuilder();
            sb.Append("{\n");
            sb.Append(string.Join(",\n", members.ToArray()));
            sb.Append("\n}\n");
            return sb.ToString();
        }

        static string PhasesLiteral(List<SkillEditorPhase> phases)
        {
            if (phases == null || phases.Count == 0) return "[]";
            var items = new List<string>();
            foreach (var phase in phases)
            {
                var lines = new List<string>();
                lines.Add("      \"name\": " + StringLiteral(phase.Name));
                lines.Add("      \"duration\": " + NumberLiteral(phase.Duration, phase.DurationRaw, false));
                lines.Add("      \"events\": " + EventsLiteral(phase.Events));
                foreach (var extra in phase.ExtraMembers)
                    lines.Add("      " + StringLiteral(extra.Key) + ": " + SkillJsonWriter.Inline(extra.Value));
                items.Add("    {\n" + string.Join(",\n", lines.ToArray()) + "\n    }");
            }
            return "[\n" + string.Join(",\n", items.ToArray()) + "\n  ]";
        }

        static string EventsLiteral(List<SkillEditorEvent> events)
        {
            if (events == null || events.Count == 0) return "[]";
            var lines = new List<string>();
            foreach (var evt in events)
                lines.Add("        " + EventLiteral(evt));
            return "[\n" + string.Join(",\n", lines.ToArray()) + "\n      ]";
        }

        static string EventLiteral(SkillEditorEvent evt)
        {
            var parts = new List<string>();
            parts.Add("\"type\": " + StringLiteral(evt.Type));
            if (evt.HasAt) parts.Add("\"at\": " + NumberLiteral(evt.At, evt.AtRaw, false));
            if (evt.HasArgs)
            {
                var args = new List<string>();
                foreach (var arg in evt.Args)
                    args.Add(StringLiteral(arg.Key) + ": " + SkillJsonWriter.Inline(arg.Value));
                parts.Add("\"args\": " + (args.Count == 0 ? "{}" : "{ " + string.Join(", ", args.ToArray()) + " }"));
            }
            foreach (var extra in evt.ExtraMembers)
                parts.Add(StringLiteral(extra.Key) + ": " + SkillJsonWriter.Inline(extra.Value));
            return "{ " + string.Join(", ", parts.ToArray()) + " }";
        }

        static string StringLiteral(string value)
        {
            return SkillJsonWriter.Inline(SkillJsonValue.FromString(value ?? ""));
        }

        static string NumberLiteral(double value, string raw, bool integer)
        {
            return SkillJsonWriter.FormatNumber(new SkillJsonValue
            {
                Kind = SkillJsonKind.Number,
                NumberValue = value,
                NumberRaw = raw,
                Integer = integer,
            });
        }

        // ------------------------------------------------------------------
        // 保存 / 删除（原子写入）
        // ------------------------------------------------------------------

        /// <summary>保存前门禁：有错误则返回 false 并给出错误列表，调用方不得写文件。</summary>
        public static bool CanSave(SkillEditorModel model, out List<SkillEditorIssue> errors)
        {
            errors = model != null ? model.Errors() : new List<SkillEditorIssue> { new SkillEditorIssue("model", "没有可保存的技能") };
            return errors.Count == 0;
        }

        public static void SaveFile(string path, SkillEditorModel model)
        {
            List<SkillEditorIssue> errors;
            if (!CanSave(model, out errors))
                throw new InvalidOperationException("校验失败，拒绝保存：" + errors[0].Message);

            var text = ToJson(model);
            var dir = Path.GetDirectoryName(path);
            if (!string.IsNullOrEmpty(dir) && !Directory.Exists(dir)) Directory.CreateDirectory(dir);

            var tmp = path + ".tmp";
            File.WriteAllText(tmp, text, new UTF8Encoding(false));
            try
            {
                if (File.Exists(path)) File.Replace(tmp, path, null);
                else File.Move(tmp, path);
            }
            catch (Exception)
            {
                // 某些文件系统不支持 Replace：退化为覆盖拷贝（仍是完整文本，不会半截）。
                File.Copy(tmp, path, true);
                File.Delete(tmp);
            }
            model.Dirty = false;
        }

        public static void DeleteFile(string path)
        {
            if (File.Exists(path)) File.Delete(path);
        }

        // ------------------------------------------------------------------
        // 等价性 / 一致性
        // ------------------------------------------------------------------

        /// <summary>去掉字符串外空白，得到可逐 token 比较的规范文本。</summary>
        public static string NormalizeWhitespace(string json)
        {
            return SkillJsonWriter.StripFormatting(json);
        }

        /// <summary>"除格式空白外逐 token 等价"。</summary>
        public static bool TokenEquivalent(string expectedJson, string actualJson, out string reason)
        {
            var expected = NormalizeWhitespace(expectedJson);
            var actual = NormalizeWhitespace(actualJson);
            if (expected == actual)
            {
                reason = null;
                return true;
            }
            var limit = Math.Min(expected.Length, actual.Length);
            var index = 0;
            while (index < limit && expected[index] == actual[index]) index++;
            var exp = index < expected.Length ? expected.Substring(index, Math.Min(80, expected.Length - index)) : "<结束>";
            var act = index < actual.Length ? actual.Substring(index, Math.Min(80, actual.Length - index)) : "<结束>";
            reason = "第 " + index + " 个 token 起不同；期望「" + exp + "」实际「" + act + "」";
            return false;
        }

        public static string Sha256Hex(string text)
        {
            using (var sha = SHA256.Create())
            {
                var bytes = sha.ComputeHash(new UTF8Encoding(false).GetBytes(text ?? ""));
                var sb = new StringBuilder(bytes.Length * 2);
                foreach (var b in bytes) sb.Append(b.ToString("x2", CultureInfo.InvariantCulture));
                return sb.ToString();
            }
        }

        /// <summary>编辑器模型逐字段比较（测试"载入↔保存"不改语义用）。</summary>
        public static List<string> DiffModels(SkillEditorModel a, SkillEditorModel b)
        {
            var diffs = new List<string>();
            if (a == null || b == null)
            {
                diffs.Add("模型为空");
                return diffs;
            }
            DiffScalar(diffs, "id", a.Id, b.Id);
            DiffScalar(diffs, "name", a.Name, b.Name);
            DiffScalar(diffs, "hasCooldown", a.HasCooldown, b.HasCooldown);
            DiffScalar(diffs, "cooldown", a.Cooldown, b.Cooldown);
            DiffScalar(diffs, "hasAnimClip", a.HasAnimClip, b.HasAnimClip);
            DiffScalar(diffs, "animClip", a.AnimClip, b.AnimClip);
            DiffScalar(diffs, "hasAnimEnd", a.HasAnimEnd, b.HasAnimEnd);
            DiffScalar(diffs, "animEnd", a.AnimEnd, b.AnimEnd);
            DiffScalar(diffs, "hasCancelableFrom", a.HasCancelableFrom, b.HasCancelableFrom);
            DiffScalar(diffs, "cancelableFrom", a.CancelableFrom, b.CancelableFrom);
            if (a.Phases.Count != b.Phases.Count)
            {
                diffs.Add("阶段数不同：" + a.Phases.Count + " vs " + b.Phases.Count);
                return diffs;
            }
            for (var i = 0; i < a.Phases.Count; i++)
            {
                var pa = a.Phases[i];
                var pb = b.Phases[i];
                DiffScalar(diffs, "phases[" + i + "].name", pa.Name, pb.Name);
                DiffScalar(diffs, "phases[" + i + "].duration", pa.Duration, pb.Duration);
                if (pa.Events.Count != pb.Events.Count)
                {
                    diffs.Add("phases[" + i + "] 事件数不同：" + pa.Events.Count + " vs " + pb.Events.Count);
                    continue;
                }
                for (var j = 0; j < pa.Events.Count; j++)
                {
                    var ea = pa.Events[j];
                    var eb = pb.Events[j];
                    var prefix = "phases[" + i + "].events[" + j + "]";
                    DiffScalar(diffs, prefix + ".type", ea.Type, eb.Type);
                    DiffScalar(diffs, prefix + ".at", ea.At, eb.At);
                    if (ea.Args.Count != eb.Args.Count)
                    {
                        diffs.Add(prefix + " 参数数不同：" + ea.Args.Count + " vs " + eb.Args.Count);
                        continue;
                    }
                    for (var k = 0; k < ea.Args.Count; k++)
                        DiffJson(diffs, prefix + ".args[" + k + "]", ea.Args[k], eb.Args[k]);
                }
            }
            return diffs;
        }

        static void DiffScalar<T>(List<string> diffs, string path, T a, T b)
        {
            if (!EqualityComparer<T>.Default.Equals(a, b))
                diffs.Add(path + " 不同：" + a + " vs " + b);
        }

        static void DiffJson(List<string> diffs, string path, SkillEditorArg a, SkillEditorArg b)
        {
            if (a.Key != b.Key) diffs.Add(path + ".key 不同：" + a.Key + " vs " + b.Key);
            var va = a.Value;
            var vb = b.Value;
            if (va == null || vb == null)
            {
                if (va != vb) diffs.Add(path + " 值缺失不同");
                return;
            }
            if (va.Kind != vb.Kind) { diffs.Add(path + " 类型不同：" + va.Kind + " vs " + vb.Kind); return; }
            switch (va.Kind)
            {
                case SkillJsonKind.String:
                    if (va.StringValue != vb.StringValue)
                        diffs.Add(path + " 字符串不同：" + va.StringValue + " vs " + vb.StringValue);
                    break;
                case SkillJsonKind.Number:
                    if (Math.Abs(va.NumberValue - vb.NumberValue) > 1e-9)
                        diffs.Add(path + " 数字不同：" + va.NumberValue + " vs " + vb.NumberValue);
                    break;
                case SkillJsonKind.Bool:
                    if (va.BoolValue != vb.BoolValue)
                        diffs.Add(path + " 布尔不同：" + va.BoolValue + " vs " + vb.BoolValue);
                    break;
            }
        }

        // ------------------------------------------------------------------
        // 运行时（SkillBook）加载 + 一致性提示
        // ------------------------------------------------------------------

        /// <summary>
        /// 用运行时真实的 SkillBook 加载编辑器当前内容，并逐字段和编辑器模型对比。
        /// 这是窗口底部"运行时一致性"提示的数据来源。
        /// </summary>
        public static SkillRuntimeCheck CheckRuntime(SkillEditorModel model)
        {
            if (model == null) return SkillRuntimeCheck.Failure("没有可检查的技能");

            string json;
            try
            {
                json = ToJson(model);
            }
            catch (Exception ex)
            {
                return SkillRuntimeCheck.Failure("编辑器内容无法序列化：" + ex.Message);
            }

            var result = new SkillRuntimeCheck();
            try
            {
                var book = new SkillBook(null);
                book.AddJson(json);
                SkillDefinition def;
                if (!book.TryGet(model.Id, out def))
                    return SkillRuntimeCheck.Failure("SkillBook 里找不到技能：" + model.Id);
                result.RuntimeLoadable = true;
                result.Definition = def;
            }
            catch (Exception ex)
            {
                return SkillRuntimeCheck.Failure("运行时加载失败：" + ex.Message);
            }

            var d = result.Definition;
            Compare(result.Diffs, "id", model.Id, d.Id);
            Compare(result.Diffs, "name", model.Name, d.Name);
            Compare(result.Diffs, "cooldown", model.HasCooldown ? model.Cooldown : 0.0, (double)d.Cooldown);
            Compare(result.Diffs, "animClip", model.HasAnimClip ? model.AnimClip : null, d.AnimClip);
            Compare(result.Diffs, "animEnd", model.HasAnimEnd ? model.AnimEnd : 1.0, (double)d.AnimEnd);
            Compare(result.Diffs, "cancelableFrom", model.HasCancelableFrom ? model.CancelableFrom : -1.0, (double)d.CancelableFrom);
            Compare(result.Diffs, "phases.Count", model.Phases.Count, d.Phases.Count);

            var phaseCount = Math.Min(model.Phases.Count, d.Phases.Count);
            for (var i = 0; i < phaseCount; i++)
            {
                Compare(result.Diffs, "phases[" + i + "].name", model.Phases[i].Name, d.Phases[i].Name);
                Compare(result.Diffs, "phases[" + i + "].duration", model.Phases[i].Duration, (double)d.Phases[i].Duration);
                Compare(result.Diffs, "phases[" + i + "].events.Count", model.Phases[i].Events.Count, d.Phases[i].Events.Count);
                var eventCount = Math.Min(model.Phases[i].Events.Count, d.Phases[i].Events.Count);
                for (var j = 0; j < eventCount; j++)
                {
                    var editorEvent = model.Phases[i].Events[j];
                    var runtimeEvent = d.Phases[i].Events[j];
                    var prefix = "phases[" + i + "].events[" + j + "]";
                    Compare(result.Diffs, prefix + ".type", editorEvent.Type, runtimeEvent.Type);
                    Compare(result.Diffs, prefix + ".at", editorEvent.At, (double)runtimeEvent.At);
                    CompareArgs(result.Diffs, prefix + ".args", editorEvent, runtimeEvent);
                }
            }

            result.Ok = result.RuntimeLoadable && result.Diffs.Count == 0;
            if (result.Ok)
            {
                result.Message = string.Format(CultureInfo.InvariantCulture,
                    "运行时 SkillBook 加载 OK：id={0}，阶段 {1} 个，总时长 {2:0.###}s，cooldown={3:0.###}s，animEnd={4:0.###}",
                    d.Id, d.Phases.Count, d.TotalDuration, d.Cooldown, d.AnimEnd);
            }
            else
            {
                result.Message = "运行时加载成功，但有 " + result.Diffs.Count + " 处字段不一致";
            }
            return result;
        }

        /// <summary>只做运行时加载（列表状态用），不比较字段。</summary>
        public static bool TryLoadRuntime(string json, out SkillDefinition definition, out string error)
        {
            definition = null;
            error = null;
            try
            {
                var book = new SkillBook(null);
                book.AddJson(json);
                if (book.Count != 1)
                {
                    error = "SkillBook 技能数异常：" + book.Count;
                    return false;
                }
                // 从 JSON 里取 id 再 TryGet，避免依赖运行时未公开的枚举。
                var parsed = SkillParser.Parse(json);
                if (!book.TryGet(parsed.Id, out definition))
                {
                    error = "SkillBook 里找不到技能：" + parsed.Id;
                    return false;
                }
                return true;
            }
            catch (Exception ex)
            {
                error = ex.Message;
                return false;
            }
        }

        static void CompareArgs(List<string> diffs, string prefix, SkillEditorEvent editorEvent, SkillEvent runtimeEvent)
        {
            var runtimeArgs = runtimeEvent.Args ?? new Dictionary<string, object>();
            foreach (var arg in editorEvent.Args)
            {
                object runtimeValue;
                if (!runtimeArgs.TryGetValue(arg.Key, out runtimeValue))
                {
                    diffs.Add(prefix + "[" + arg.Key + "] 运行时缺失");
                    continue;
                }
                CompareArgValue(diffs, prefix + "[" + arg.Key + "]", arg.Value, runtimeValue);
            }
            foreach (var key in runtimeArgs.Keys)
            {
                var found = false;
                foreach (var arg in editorEvent.Args)
                    if (arg.Key == key) { found = true; break; }
                if (!found) diffs.Add(prefix + "[" + key + "] 运行时多出参数");
            }
        }

        static void CompareArgValue(List<string> diffs, string path, SkillJsonValue editorValue, object runtimeValue)
        {
            if (editorValue == null)
            {
                diffs.Add(path + " 编辑器值为空");
                return;
            }
            switch (editorValue.Kind)
            {
                case SkillJsonKind.String:
                    if (!(runtimeValue is string) || (string)runtimeValue != editorValue.StringValue)
                        diffs.Add(path + " 字符串不一致：编辑器「" + editorValue.StringValue + "」运行时「" + runtimeValue + "」");
                    break;
                case SkillJsonKind.Number:
                    if (!(runtimeValue is double))
                        diffs.Add(path + " 运行时不是数字：" + (runtimeValue == null ? "null" : runtimeValue.GetType().Name));
                    else if (Math.Abs(editorValue.NumberValue - (double)runtimeValue) > 1e-6)
                        diffs.Add(path + " 数字不一致：" + editorValue.NumberValue + " vs " + runtimeValue);
                    break;
                case SkillJsonKind.Bool:
                    if (!(runtimeValue is bool) || (bool)runtimeValue != editorValue.BoolValue)
                        diffs.Add(path + " 布尔不一致");
                    break;
                default:
                    // 运行时 Args 只保存 string/double/bool；其他类型编辑器提示为忽略。
                    diffs.Add(path + " 运行时不会保留该类型（" + SkillJsonValue.KindName(editorValue.Kind) + "）");
                    break;
            }
        }

        static void Compare(List<string> diffs, string path, string expected, string actual)
        {
            if (!string.Equals(expected ?? "", actual ?? "", StringComparison.Ordinal))
                diffs.Add(path + " 不一致：编辑器「" + (expected ?? "null") + "」运行时「" + (actual ?? "null") + "」");
        }

        static void Compare(List<string> diffs, string path, double expected, double actual)
        {
            if (double.IsNaN(expected) || double.IsNaN(actual) || Math.Abs(expected - actual) > 1e-6)
                diffs.Add(path + " 不一致：编辑器「" + expected + "」运行时「" + actual + "」");
        }

        static void Compare(List<string> diffs, string path, int expected, int actual)
        {
            if (expected != actual)
                diffs.Add(path + " 不一致：编辑器「" + expected + "」运行时「" + actual + "」");
        }
    }
}
#endif
