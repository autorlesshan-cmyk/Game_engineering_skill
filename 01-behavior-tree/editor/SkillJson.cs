#if UNITY_EDITOR
// 编辑器专用：只在 Unity 编辑器程序集（Assets/Editor/ 下）编译，不进入玩家运行时。
// 零第三方依赖：不引用 Newtonsoft / System.Text.Json，自带最小 JSON 读写。
using System;
using System.Collections.Generic;
using System.Globalization;
using System.Text;

namespace DSH.SkillEditor
{
    /// <summary>JSON 节点类型。</summary>
    public enum SkillJsonKind
    {
        Object,
        Array,
        String,
        Number,
        Bool,
        Null
    }

    /// <summary>
    /// 有序 JSON 对象成员。技能 JSON 的等价性要求"字段顺序稳定"，
    /// 所以这里用 List 而不是 Dictionary（Dictionary 的枚举顺序不承诺是插入顺序）。
    /// </summary>
    public sealed class SkillJsonMember
    {
        public string Key;
        public SkillJsonValue Value;

        public SkillJsonMember() { }

        public SkillJsonMember(string key, SkillJsonValue value)
        {
            Key = key;
            Value = value;
        }

        public SkillJsonMember Clone()
        {
            return new SkillJsonMember(Key, Value != null ? Value.Clone() : null);
        }
    }

    /// <summary>JSON 值（对象/数组/字符串/数字/布尔/null）。</summary>
    public sealed class SkillJsonValue
    {
        public SkillJsonKind Kind;
        public string StringValue;
        /// <summary>数字值（所有数字都保存为 double；整数型参数另用 Integer 标记格式）。</summary>
        public double NumberValue;
        /// <summary>
        /// 原文件里的数字字面量。加载后原样保留，未编辑的字段写回时保持
        /// "3.0" / "0" 这类原始写法，保证 载入→保存 逐 token 等价。
        /// 由编辑器新写入的数字为 null，按规范格式输出。
        /// </summary>
        public string NumberRaw;
        /// <summary>该数字是否按整数格式输出（damage / maxTargets 等）。</summary>
        public bool Integer;
        public bool BoolValue;
        public List<SkillJsonMember> Members;
        public List<SkillJsonValue> Items;

        public static SkillJsonValue NewObject()
        {
            return new SkillJsonValue { Kind = SkillJsonKind.Object, Members = new List<SkillJsonMember>() };
        }

        public static SkillJsonValue NewArray()
        {
            return new SkillJsonValue { Kind = SkillJsonKind.Array, Items = new List<SkillJsonValue>() };
        }

        public static SkillJsonValue FromString(string v)
        {
            return new SkillJsonValue { Kind = SkillJsonKind.String, StringValue = v };
        }

        /// <summary>新建数字：写回时按规范格式输出（浮点保证带小数点，整数不带）。</summary>
        public static SkillJsonValue FromNumber(double v, bool integer = false)
        {
            return new SkillJsonValue { Kind = SkillJsonKind.Number, NumberValue = v, Integer = integer };
        }

        public static SkillJsonValue FromBool(bool v)
        {
            return new SkillJsonValue { Kind = SkillJsonKind.Bool, BoolValue = v };
        }

        public static SkillJsonValue Null()
        {
            return new SkillJsonValue { Kind = SkillJsonKind.Null };
        }

        public SkillJsonValue Clone()
        {
            var copy = new SkillJsonValue
            {
                Kind = Kind,
                StringValue = StringValue,
                NumberValue = NumberValue,
                NumberRaw = NumberRaw,
                Integer = Integer,
                BoolValue = BoolValue,
            };
            if (Members != null)
            {
                copy.Members = new List<SkillJsonMember>(Members.Count);
                foreach (var m in Members) copy.Members.Add(m.Clone());
            }
            if (Items != null)
            {
                copy.Items = new List<SkillJsonValue>(Items.Count);
                foreach (var item in Items) copy.Items.Add(item.Clone());
            }
            return copy;
        }

        public SkillJsonValue Get(string key)
        {
            if (Members == null) return null;
            foreach (var m in Members)
                if (m.Key == key) return m.Value;
            return null;
        }

        public bool Has(string key)
        {
            if (Members == null) return false;
            foreach (var m in Members)
                if (m.Key == key) return true;
            return false;
        }

        /// <summary>有则原位替换（保持字段顺序），无则追加。</summary>
        public void Set(string key, SkillJsonValue value)
        {
            if (Members == null) Members = new List<SkillJsonMember>();
            foreach (var m in Members)
            {
                if (m.Key == key) { m.Value = value; return; }
            }
            Members.Add(new SkillJsonMember(key, value));
        }

        public bool Remove(string key)
        {
            if (Members == null) return false;
            for (var i = 0; i < Members.Count; i++)
            {
                if (Members[i].Key == key)
                {
                    Members.RemoveAt(i);
                    return true;
                }
            }
            return false;
        }

        public void Add(SkillJsonValue item)
        {
            if (Items == null) Items = new List<SkillJsonValue>();
            Items.Add(item);
        }

        public static string KindName(SkillJsonKind kind)
        {
            switch (kind)
            {
                case SkillJsonKind.Object: return "对象";
                case SkillJsonKind.Array: return "数组";
                case SkillJsonKind.String: return "字符串";
                case SkillJsonKind.Number: return "数字";
                case SkillJsonKind.Bool: return "布尔";
                default: return "null";
            }
        }
    }

    /// <summary>最小 JSON 解析器（有序对象 + 保留数字字面量），零依赖。</summary>
    public static class SkillJsonParser
    {
        public static SkillJsonValue Parse(string text)
        {
            if (text == null) throw new FormatException("JSON 文本为空");
            var i = 0;
            if (text.Length > 0 && text[0] == '\ufeff') i = 1;
            var value = ParseValue(text, ref i);
            SkipWhitespace(text, ref i);
            if (i < text.Length)
                throw new FormatException("JSON 尾部有多余字符（位置 " + i + "）");
            return value;
        }

        static void SkipWhitespace(string s, ref int i)
        {
            while (i < s.Length && (s[i] == ' ' || s[i] == '\t' || s[i] == '\n' || s[i] == '\r')) i++;
        }

        static SkillJsonValue ParseValue(string s, ref int i)
        {
            SkipWhitespace(s, ref i);
            if (i >= s.Length) throw new FormatException("JSON 意外结束");
            switch (s[i])
            {
                case '{': return ParseObject(s, ref i);
                case '[': return ParseArray(s, ref i);
                case '"': return SkillJsonValue.FromString(ParseString(s, ref i));
                case 't': Expect(s, ref i, "true"); return SkillJsonValue.FromBool(true);
                case 'f': Expect(s, ref i, "false"); return SkillJsonValue.FromBool(false);
                case 'n': Expect(s, ref i, "null"); return SkillJsonValue.Null();
                default: return ParseNumber(s, ref i);
            }
        }

        static void Expect(string s, ref int i, string word)
        {
            if (string.CompareOrdinal(s, i, word, 0, word.Length) != 0)
                throw new FormatException("期望 " + word + "（位置 " + i + "）");
            i += word.Length;
        }

        static SkillJsonValue ParseObject(string s, ref int i)
        {
            var result = SkillJsonValue.NewObject();
            i++; // {
            SkipWhitespace(s, ref i);
            if (i < s.Length && s[i] == '}') { i++; return result; }
            while (true)
            {
                SkipWhitespace(s, ref i);
                if (i >= s.Length || s[i] != '"')
                    throw new FormatException("对象键必须是字符串（位置 " + i + "）");
                var key = ParseString(s, ref i);
                SkipWhitespace(s, ref i);
                if (i >= s.Length || s[i] != ':') throw new FormatException("对象缺冒号（位置 " + i + "）");
                i++;
                var value = ParseValue(s, ref i);
                result.Members.Add(new SkillJsonMember(key, value));
                SkipWhitespace(s, ref i);
                if (i < s.Length && s[i] == ',') { i++; continue; }
                if (i < s.Length && s[i] == '}') { i++; return result; }
                throw new FormatException("对象未闭合（位置 " + i + "）");
            }
        }

        static SkillJsonValue ParseArray(string s, ref int i)
        {
            var result = SkillJsonValue.NewArray();
            i++; // [
            SkipWhitespace(s, ref i);
            if (i < s.Length && s[i] == ']') { i++; return result; }
            while (true)
            {
                result.Items.Add(ParseValue(s, ref i));
                SkipWhitespace(s, ref i);
                if (i < s.Length && s[i] == ',') { i++; continue; }
                if (i < s.Length && s[i] == ']') { i++; return result; }
                throw new FormatException("数组未闭合（位置 " + i + "）");
            }
        }

        static string ParseString(string s, ref int i)
        {
            if (i >= s.Length || s[i] != '"') throw new FormatException("期望字符串（位置 " + i + "）");
            i++;
            var sb = new StringBuilder();
            while (i < s.Length)
            {
                var c = s[i++];
                if (c == '"') return sb.ToString();
                if (c != '\\') { sb.Append(c); continue; }
                if (i >= s.Length) break;
                var e = s[i++];
                switch (e)
                {
                    case '"': sb.Append('"'); break;
                    case '\\': sb.Append('\\'); break;
                    case '/': sb.Append('/'); break;
                    case 'b': sb.Append('\b'); break;
                    case 'f': sb.Append('\f'); break;
                    case 'n': sb.Append('\n'); break;
                    case 'r': sb.Append('\r'); break;
                    case 't': sb.Append('\t'); break;
                    case 'u':
                        if (i + 4 > s.Length) throw new FormatException("\\u 转义不完整（位置 " + i + "）");
                        sb.Append((char)int.Parse(s.Substring(i, 4), NumberStyles.HexNumber, CultureInfo.InvariantCulture));
                        i += 4;
                        break;
                    default: throw new FormatException("未知转义 \\" + e + "（位置 " + i + "）");
                }
            }
            throw new FormatException("字符串未闭合");
        }

        static SkillJsonValue ParseNumber(string s, ref int i)
        {
            var start = i;
            while (i < s.Length && "-+.0123456789eE".IndexOf(s[i]) >= 0) i++;
            var raw = s.Substring(start, i - start);
            if (raw.Length == 0) throw new FormatException("非法 JSON 值（位置 " + start + "）");
            double value;
            if (!double.TryParse(raw, NumberStyles.Float, CultureInfo.InvariantCulture, out value))
                throw new FormatException("非法数字：" + raw);
            return new SkillJsonValue
            {
                Kind = SkillJsonKind.Number,
                NumberValue = value,
                NumberRaw = raw,
            };
        }
    }

    /// <summary>JSON 写入器：紧凑内联格式（事件/args 单行）+ 数字规范格式。</summary>
    public static class SkillJsonWriter
    {
        /// <summary>把值写成紧凑单行 JSON（对象形如 <c>{ "k": 1 }</c>）。</summary>
        public static string Inline(SkillJsonValue value)
        {
            var sb = new StringBuilder();
            WriteInline(sb, value);
            return sb.ToString();
        }

        static void WriteInline(StringBuilder sb, SkillJsonValue value)
        {
            if (value == null) { sb.Append("null"); return; }
            switch (value.Kind)
            {
                case SkillJsonKind.Object:
                    if (value.Members == null || value.Members.Count == 0) { sb.Append("{}"); return; }
                    sb.Append("{ ");
                    for (var i = 0; i < value.Members.Count; i++)
                    {
                        if (i > 0) sb.Append(", ");
                        WriteString(sb, value.Members[i].Key);
                        sb.Append(": ");
                        WriteInline(sb, value.Members[i].Value);
                    }
                    sb.Append(" }");
                    return;
                case SkillJsonKind.Array:
                    if (value.Items == null || value.Items.Count == 0) { sb.Append("[]"); return; }
                    sb.Append('[');
                    for (var i = 0; i < value.Items.Count; i++)
                    {
                        if (i > 0) sb.Append(", ");
                        WriteInline(sb, value.Items[i]);
                    }
                    sb.Append(']');
                    return;
                case SkillJsonKind.String:
                    WriteString(sb, value.StringValue ?? "");
                    return;
                case SkillJsonKind.Number:
                    sb.Append(FormatNumber(value));
                    return;
                case SkillJsonKind.Bool:
                    sb.Append(value.BoolValue ? "true" : "false");
                    return;
                default:
                    sb.Append("null");
                    return;
            }
        }

        static void WriteString(StringBuilder sb, string s)
        {
            sb.Append('"');
            foreach (var c in s)
            {
                switch (c)
                {
                    case '"': sb.Append("\\\""); break;
                    case '\\': sb.Append("\\\\"); break;
                    case '\b': sb.Append("\\b"); break;
                    case '\f': sb.Append("\\f"); break;
                    case '\n': sb.Append("\\n"); break;
                    case '\r': sb.Append("\\r"); break;
                    case '\t': sb.Append("\\t"); break;
                    default:
                        if (c < 0x20) sb.Append("\\u").Append(((int)c).ToString("x4", CultureInfo.InvariantCulture));
                        else sb.Append(c);
                        break;
                }
            }
            sb.Append('"');
        }

        /// <summary>
        /// 数字输出：加载后未改动的字段用原文；新写入的按规范格式——
        /// 浮点 0 → "0.0"、2 → "2.0"；整数 25 → "25"。这样编辑器产物与手写风格一致。
        /// </summary>
        public static string FormatNumber(SkillJsonValue value)
        {
            if (!string.IsNullOrEmpty(value.NumberRaw)) return value.NumberRaw;
            if (value.Integer)
                return ((long)Math.Round(value.NumberValue, MidpointRounding.AwayFromZero))
                    .ToString(CultureInfo.InvariantCulture);

            var d = value.NumberValue;
            if (double.IsNaN(d) || double.IsInfinity(d))
                throw new FormatException("NaN / Infinity 不能写入 JSON");
            var s = d.ToString("R", CultureInfo.InvariantCulture);
            if (s.IndexOf('.') < 0 && s.IndexOf('e') < 0 && s.IndexOf('E') < 0) s += ".0";
            return s;
        }

        /// <summary>去掉字符串外的所有空白（空格/制表/换行），用于"除格式空白外逐 token 等价"比较。</summary>
        public static string StripFormatting(string json)
        {
            if (string.IsNullOrEmpty(json)) return "";
            var sb = new StringBuilder(json.Length);
            var inString = false;
            var escaped = false;
            foreach (var c in json)
            {
                if (inString)
                {
                    sb.Append(c);
                    if (escaped) escaped = false;
                    else if (c == '\\') escaped = true;
                    else if (c == '"') inString = false;
                }
                else if (c == ' ' || c == '\t' || c == '\n' || c == '\r')
                {
                    continue;
                }
                else
                {
                    sb.Append(c);
                    if (c == '"') inString = true;
                }
            }
            return sb.ToString();
        }
    }
}
#endif
