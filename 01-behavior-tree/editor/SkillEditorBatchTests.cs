#if UNITY_EDITOR
// 技能编辑器 batchmode 验收：等价性 / 幂等 / 校验门禁 / 运行时加载 / 运行时一致性。
// 用法：
//   Unity -batchmode -nographics -projectPath <工程> \
//         -executeMethod DSH.SkillEditor.SkillEditorBatchTests.Run -logFile <日志>
// 结果同时写到 <工程>/editor_output/equivalence_test.log，并打印 [PASS]/[FAIL] 与 ALL PASS。
using System;
using System.Collections.Generic;
using System.IO;
using System.Text;
using DSH.BT;
using UnityEditor;
using UnityEngine;

namespace DSH.SkillEditor
{
    public static class SkillEditorBatchTests
    {
        const string GeneratedSkillId = "editor_sword_dance";
        const string DefaultGeneratedFileName = "editor_sword_dance.json";

        static readonly List<string> Report = new List<string>();
        static int _passed;
        static int _failed;

        // ------------------------------------------------------------------
        // 入口
        // ------------------------------------------------------------------

        public static void Run()
        {
            var exitCode = 1;
            try
            {
                exitCode = RunAll();
            }
            catch (Exception ex)
            {
                Log("[FAIL] 未捕获异常：" + ex);
                _failed++;
                exitCode = 1;
            }

            Report.Add("");
            Report.Add(_failed == 0 ? "ALL PASS (" + _passed + "/" + (_passed + _failed) + ")" : _failed + " FAILED (" + _passed + "/" + (_passed + _failed) + ")");
            Debug.Log("[SKILL-EDITOR] " + Report[Report.Count - 1]);
            FlushReport();
            EditorApplication.Exit(exitCode);
        }

        static int RunAll()
        {
            var projectRoot = SkillEditorPaths.ProjectRoot;
            var skillsDir = GetArg("-dshSkillsDir") ?? Path.Combine(projectRoot, "skills");
            var outDir = GetArg("-dshOutDir") ?? Path.Combine(projectRoot, "editor_output");
            Directory.CreateDirectory(outDir);

            Log("Unity " + Application.unityVersion + "（batchmode 技能编辑器验收）");
            Log("工程根： " + projectRoot);
            Log("技能目录：" + skillsDir);
            Log("输出目录：" + outDir);
            Log("编辑器程序集：" + typeof(SkillEditorWindow).Assembly.GetName().Name);
            Log("运行时程序集：" + typeof(SkillBook).Assembly.GetName().Name);
            Log("");

            // ---- T1 编辑器扩展已随 Unity 编译成功 ----
            Check("T1.1 编辑器窗口类型已编译（SkillEditorWindow）", typeof(SkillEditorWindow) != null,
                typeof(SkillEditorWindow).FullName);
            Check("T1.2 编辑器程序集能看到零依赖运行时（SkillBook/SkillDefinition）",
                typeof(SkillBook) != null && typeof(SkillDefinition) != null,
                typeof(SkillBook).Assembly.GetName().Name + " → " + typeof(SkillEditorWindow).Assembly.GetName().Name);

            // ---- T2 编辑器生成 ↔ 手写 JSON 等价 ----
            var generated = BuildGeneratedModel();
            var generatedJson = SkillEditorJson.ToJson(generated);
            var generatedPath = Path.Combine(outDir, DefaultGeneratedFileName);
            File.WriteAllText(generatedPath, generatedJson, new UTF8Encoding(false));
            Log("编辑器生成的 JSON 已写出：" + generatedPath);
            Log("生成文本 SHA256：" + SkillEditorJson.Sha256Hex(generatedJson));

            var handwrittenPath = Path.Combine(skillsDir, DefaultGeneratedFileName);
            SkillEditorModel handwritten = null;
            try
            {
                handwritten = SkillEditorJson.LoadFile(handwrittenPath);
            }
            catch (Exception ex)
            {
                Check("T2.0 手写基准文件存在且可载入", false, handwrittenPath + "：" + ex.Message);
            }

            Check("T2.1 编辑器生成物非空且以换行收尾", generatedJson.Length > 100 && generatedJson.EndsWith("\n", StringComparison.Ordinal),
                generatedJson.Length + " chars");
            if (handwritten != null)
            {
                var handwrittenJson = File.ReadAllText(handwrittenPath, Encoding.UTF8);
                string reason;
                var tokenEqual = SkillEditorJson.TokenEquivalent(handwrittenJson, generatedJson, out reason);
                Check("T2.2 编辑器产物 ↔ 手写 JSON 除格式空白外逐 token 等价", tokenEqual, reason ?? ("sha256=" + SkillEditorJson.Sha256Hex(generatedJson)));
                Check("T2.3 两者规范化后的 SHA256 一致",
                    SkillEditorJson.Sha256Hex(SkillEditorJson.NormalizeWhitespace(handwrittenJson)) ==
                    SkillEditorJson.Sha256Hex(SkillEditorJson.NormalizeWhitespace(generatedJson)),
                    "sha256=" + SkillEditorJson.Sha256Hex(SkillEditorJson.NormalizeWhitespace(generatedJson)));

                var handwrittenModel = SkillEditorJson.Load(handwrittenJson);
                var diffs = SkillEditorJson.DiffModels(generated, handwrittenModel);
                Check("T2.4 逐字段比对（ID/属性/阶段/事件/args）无差异", diffs.Count == 0,
                    diffs.Count == 0 ? "0 diff" : string.Join("; ", diffs.ToArray()));

                // 运行时分别解析两份文本，语义必须一致
                var runtimeGenerated = SkillParser.Parse(generatedJson);
                var runtimeHandwritten = SkillParser.Parse(handwrittenJson);
                var runtimeDiffs = DiffRuntime(runtimeGenerated, runtimeHandwritten);
                Check("T2.5 运行时 SkillParser 解析两份 JSON 语义一致", runtimeDiffs.Count == 0,
                    runtimeDiffs.Count == 0 ? "0 diff" : string.Join("; ", runtimeDiffs.ToArray()));
            }

            // ---- T3 手写 JSON 载入 → 不改动 → 保存（幂等）----
            var files = SkillEditorPaths.ListSkillFiles(skillsDir);
            Check("T3.0 技能目录里找到 JSON 文件", files.Count > 0, files.Count + " 个");
            foreach (var file in files)
            {
                var name = Path.GetFileName(file);
                try
                {
                    var original = File.ReadAllText(file, Encoding.UTF8);
                    var loaded = SkillEditorJson.Load(original);
                    var resaved = SkillEditorJson.ToJson(loaded);
                    string reason;
                    var tokenEqual = SkillEditorJson.TokenEquivalent(original, resaved, out reason);
                    Check("T3 幂等：" + name + " 载入→保存逐 token 等价", tokenEqual, reason ?? "");
                    var reloaded = SkillEditorJson.Load(resaved);
                    var diffs = SkillEditorJson.DiffModels(loaded, reloaded);
                    Check("T3 幂等：" + name + " 保存后回读字段无变化", diffs.Count == 0,
                        diffs.Count == 0 ? "0 diff" : string.Join("; ", diffs.ToArray()));
                }
                catch (Exception ex)
                {
                    Check("T3 幂等：" + name, false, ex.Message);
                }
            }

            // ---- T4 校验门禁（校验失败不允许保存）----
            Check("T4.1 合法技能校验通过", generated.Errors().Count == 0, "0 error");

            var emptyId = generated.Clone();
            emptyId.Id = "";
            Check("T4.2 空技能 ID 被拦截", HasError(emptyId, "id"));

            var badAnimEnd = generated.Clone();
            badAnimEnd.AnimEnd = 1.5;
            Check("T4.3 animEnd 越界被拦截", HasError(badAnimEnd, "animEnd"));

            var zeroDuration = generated.Clone();
            zeroDuration.Phases[0].Duration = 0;
            Check("T4.4 阶段时长为 0 被拦截", HasError(zeroDuration, "phases[0].duration"));

            var negativeCooldown = generated.Clone();
            negativeCooldown.Cooldown = -1;
            Check("T4.5 负冷却被拦截", HasError(negativeCooldown, "cooldown"));

            var eventOverflow = generated.Clone();
            eventOverflow.Phases[0].Events[0].At = 5.0;
            Check("T4.6 事件时刻超出阶段被拦截", HasError(eventOverflow, "phases[0].events[0].at"));

            var noPhases = generated.Clone();
            noPhases.Phases.Clear();
            Check("T4.7 零阶段被拦截", HasError(noPhases, "phases"));

            var emptyName = generated.Clone();
            emptyName.Name = "";
            Check("T4.8 空技能名被拦截", HasError(emptyName, "name"));

            Check("T4.9 阶段时间窗单调递增且总时长一致", CheckPhaseWindows(generated), FormatWindows(generated));

            List<SkillEditorIssue> errors;
            Check("T4.10 合法模型 CanSave=true", SkillEditorJson.CanSave(generated, out errors) && errors.Count == 0);
            Check("T4.11 非法模型 CanSave=false", !SkillEditorJson.CanSave(badAnimEnd, out errors) && errors.Count > 0,
                errors.Count + " error");

            var gateProbePath = Path.Combine(outDir, "should_not_exist.json");
            if (File.Exists(gateProbePath)) File.Delete(gateProbePath);
            var saveBlocked = false;
            try { SkillEditorJson.SaveFile(gateProbePath, badAnimEnd); }
            catch (InvalidOperationException) { saveBlocked = true; }
            Check("T4.12 非法模型 SaveFile 拒绝写盘且不产生文件", saveBlocked && !File.Exists(gateProbePath));

            // ---- T5 保存 / 读取路径（编辑器真实写盘）----
            var savedPath = Path.Combine(outDir, "roundtrip_" + GeneratedSkillId + ".json");
            SkillEditorJson.SaveFile(savedPath, generated);
            var savedText = File.ReadAllText(savedPath, Encoding.UTF8);
            string saveReason;
            Check("T5.1 SaveFile 写出的文件与序列化结果逐 token 等价",
                SkillEditorJson.TokenEquivalent(generatedJson, savedText, out saveReason), saveReason ?? "");
            Check("T5.2 Saved 文件可被编辑器回读且字段一致",
                SkillEditorJson.DiffModels(generated, SkillEditorJson.LoadFile(savedPath)).Count == 0);
            var runtimeCheckAtSave = SkillEditorJson.CheckRuntime(generated);
            Check("T5.3 保存内容通过运行时一致性检查", runtimeCheckAtSave.Ok, runtimeCheckAtSave.Message);

            // ---- T6 运行时加载编辑器产物（SkillBook 真实加载 + 施放）----
            var host = new RecordingHost();
            var book = new SkillBook(host);
            try
            {
                book.AddJson(generatedJson);
                Check("T6.1 SkillBook.AddJson 加载编辑器产物成功", book.Count == 1 && book.HasSkill(GeneratedSkillId),
                    "skills=" + book.Count);
                Check("T6.2 加载后 CanCast=true", book.CanCast(GeneratedSkillId));
                var cast = book.TryCast(GeneratedSkillId);
                Check("T6.3 TryCast 成功", cast);
                for (var i = 0; i < 40; i++) book.Tick(0.05f);
                Check("T6.4 技能按阶段跑完（正常结束）", host.Ended && !host.Interrupted,
                    "events=" + string.Join(",", host.Events.ToArray()));
                Check("T6.5 命中事件 hitbox 在运行时触发", host.Events.Contains("hitbox"));
                Check("T6.6 施放动画事件在运行时触发", CountOf(host.Events, "playAnim") == 2, "playAnim×" + CountOf(host.Events, "playAnim"));
                var remaining = book.GetSkillCooldownRemaining(GeneratedSkillId);
                Check("T6.7 冷却从施放结束起算（2.5s，t=2.0s 时剩 1.4s）", Math.Abs(remaining - 1.4f) < 0.01f,
                    "remaining=" + remaining.ToString("0.###") + "s");
                SkillDefinition runtimeDef;
                string runtimeError;
                Check("T6.8 TryLoadRuntime 只读校验通过",
                    SkillEditorJson.TryLoadRuntime(generatedJson, out runtimeDef, out runtimeError),
                    runtimeError ?? ("id=" + (runtimeDef != null ? runtimeDef.Id : "null")));
            }
            catch (Exception ex)
            {
                Check("T6 运行时加载编辑器产物", false, ex.Message);
            }

            // ---- T7 运行时一致性检查 & 全部现有技能 ----
            var runtimeOk = true;
            var runtimeDetail = new List<string>();
            foreach (var file in files)
            {
                try
                {
                    var check = SkillEditorJson.CheckRuntime(SkillEditorJson.LoadFile(file));
                    if (!check.Ok)
                    {
                        runtimeOk = false;
                        runtimeDetail.Add(Path.GetFileName(file) + "：" + check.Message);
                    }
                }
                catch (Exception ex)
                {
                    runtimeOk = false;
                    runtimeDetail.Add(Path.GetFileName(file) + "：" + ex.Message);
                }
            }
            Check("T7.1 所有现有技能通过运行时一致性检查", runtimeOk,
                runtimeOk ? files.Count + " 个技能" : string.Join(" | ", runtimeDetail.ToArray()));

            var mismatchDetected = false;
            try
            {
                // 故意用运行时读不了的值：NaN 序列化会失败，CheckRuntime 必须报 not ok。
                var broken = generated.Clone();
                broken.AnimEnd = double.NaN;
                var check = SkillEditorJson.CheckRuntime(broken);
                mismatchDetected = !check.Ok;
            }
            catch (Exception)
            {
                mismatchDetected = true;
            }
            Check("T7.2 异常内容被运行时一致性检查识别（不静默通过）", mismatchDetected);

            // ---- T8 模型操作（新建 / 复制 / 阶段窗口）----
            var fresh = SkillEditorModel.CreateNew("new_skill");
            Check("T8.1 CreateNew 生成默认技能且校验通过", fresh.Errors().Count == 0,
                "phases=" + fresh.Phases.Count + " total=" + fresh.TotalDuration.ToString("0.###") + "s");
            var clone = fresh.Clone();
            clone.Name = "改过的名字";
            clone.Phases[0].Duration = 9.0;
            Check("T8.2 Clone 是深拷贝（改副本不影响原模型）",
                fresh.Name == "新技能" && Math.Abs(fresh.Phases[0].Duration - 0.3) < 1e-9);
            Check("T8.3 阶段窗口计算（1.05+0.15+0.5=1.7s）", CheckWindowsForSkillA(),
                "skill_a total=" + SkillEditorJson.LoadFile(Path.Combine(skillsDir, "skill_a.json")).TotalDuration.ToString("0.###") + "s");

            // ---- 汇总 ----
            Log("");
            Log("生成物：" + generatedPath);
            Log("手写基准：" + handwrittenPath);
            Log("通过 " + _passed + " 条；失败 " + _failed + " 条");
            return _failed == 0 ? 0 : 1;
        }

        // ------------------------------------------------------------------
        // 模型构造：完全走 UI 的同一套 setter（新建字段 → 添加事件 → 填参数）
        // ------------------------------------------------------------------

        static SkillEditorModel BuildGeneratedModel()
        {
            var model = SkillEditorModel.CreateNew(GeneratedSkillId);
            model.Name = "编辑器生成·旋刃乱舞";
            model.HasCooldown = true;
            model.Cooldown = 2.5;
            model.HasAnimClip = true;
            model.AnimClip = "Combo_Attack_02_All";
            model.HasAnimEnd = true;
            model.AnimEnd = 0.4;
            model.HasCancelableFrom = true;
            model.CancelableFrom = 0.65;

            model.Phases.Clear();
            var windup = new SkillEditorPhase { Name = "前摇", Duration = 0.4 };
            windup.Events.Add(SkillEditorEvent.Create("playAnim"));
            windup.Events[0].At = 0.0;
            windup.Events[0].SetStringArg("clip", "attack");
            var vfx = SkillEditorEvent.Create("vfx");
            vfx.At = 0.15;
            vfx.SetStringArg("id", "windup_glow");
            windup.Events.Add(vfx);

            var hit = new SkillEditorPhase { Name = "判定", Duration = 0.2 };
            var hitbox = SkillEditorEvent.Create("hitbox");
            hitbox.At = 0.0;
            hitbox.SetNumberArg("radius", 2.0);
            hitbox.SetNumberArg("forwardOffset", 0.5);
            hitbox.SetNumberArg("damage", 25, true);
            hitbox.SetNumberArg("maxTargets", 3, true);
            hit.Events.Add(hitbox);

            var recover = new SkillEditorPhase { Name = "收招", Duration = 0.3 };
            var idle = SkillEditorEvent.Create("playAnim");
            idle.At = 0.0;
            idle.SetStringArg("clip", "idle");
            recover.Events.Add(idle);

            model.Phases.Add(windup);
            model.Phases.Add(hit);
            model.Phases.Add(recover);
            return model;
        }

        // ------------------------------------------------------------------
        // 辅助
        // ------------------------------------------------------------------

        class RecordingHost : ISkillHost
        {
            public readonly List<string> Events = new List<string>();
            public bool Ended;
            public bool Interrupted;

            public void OnSkillStart(SkillDefinition skill) { }
            public void OnPhaseEnter(SkillDefinition skill, SkillPhase phase, int index) { }
            public void OnSkillEvent(SkillDefinition skill, SkillPhase phase, SkillEvent evt) { Events.Add(evt.Type); }
            public void OnPhaseExit(SkillDefinition skill, SkillPhase phase, int index) { }
            public void OnSkillEnd(SkillDefinition skill, bool interrupted) { Ended = true; Interrupted = interrupted; }
        }

        static bool HasError(SkillEditorModel model, string path)
        {
            foreach (var issue in model.Validate())
                if (issue.IsError && issue.Path == path) return true;
            return false;
        }

        static int CountOf(List<string> values, string value)
        {
            var n = 0;
            foreach (var v in values) if (v == value) n++;
            return n;
        }

        static bool CheckPhaseWindows(SkillEditorModel model)
        {
            var previousEnd = 0.0;
            for (var i = 0; i < model.Phases.Count; i++)
            {
                double start, end;
                model.PhaseWindow(i, out start, out end);
                if (start < previousEnd - 1e-9) return false;
                if (end <= start) return false;
                previousEnd = end;
            }
            return Math.Abs(previousEnd - model.TotalDuration) < 1e-6;
        }

        static string FormatWindows(SkillEditorModel model)
        {
            var parts = new List<string>();
            for (var i = 0; i < model.Phases.Count; i++)
            {
                double start, end;
                model.PhaseWindow(i, out start, out end);
                parts.Add(model.Phases[i].Name + "[" + start.ToString("0.###") + "→" + end.ToString("0.###") + "]");
            }
            return string.Join(", ", parts.ToArray());
        }

        static bool CheckWindowsForSkillA()
        {
            var skillA = SkillEditorModel.CreateNew("skill_a_probe");
            skillA.Phases.Clear();
            skillA.Phases.Add(new SkillEditorPhase { Name = "前摇", Duration = 1.05 });
            skillA.Phases.Add(new SkillEditorPhase { Name = "判定", Duration = 0.15 });
            skillA.Phases.Add(new SkillEditorPhase { Name = "收招", Duration = 0.5 });
            return Math.Abs(skillA.TotalDuration - 1.7) < 1e-9 && CheckPhaseWindows(skillA);
        }

        static List<string> DiffRuntime(SkillDefinition a, SkillDefinition b)
        {
            var diffs = new List<string>();
            CompareStr(diffs, "id", a.Id, b.Id);
            CompareStr(diffs, "name", a.Name, b.Name);
            CompareNum(diffs, "cooldown", a.Cooldown, b.Cooldown);
            CompareStr(diffs, "animClip", a.AnimClip, b.AnimClip);
            CompareNum(diffs, "animEnd", a.AnimEnd, b.AnimEnd);
            CompareNum(diffs, "cancelableFrom", a.CancelableFrom, b.CancelableFrom);
            if (a.Phases.Count != b.Phases.Count)
            {
                diffs.Add("phases.Count " + a.Phases.Count + " vs " + b.Phases.Count);
                return diffs;
            }
            for (var i = 0; i < a.Phases.Count; i++)
            {
                CompareStr(diffs, "phases[" + i + "].name", a.Phases[i].Name, b.Phases[i].Name);
                CompareNum(diffs, "phases[" + i + "].duration", a.Phases[i].Duration, b.Phases[i].Duration);
                if (a.Phases[i].Events.Count != b.Phases[i].Events.Count)
                {
                    diffs.Add("phases[" + i + "].events.Count 不同");
                    continue;
                }
                for (var j = 0; j < a.Phases[i].Events.Count; j++)
                {
                    var ea = a.Phases[i].Events[j];
                    var eb = b.Phases[i].Events[j];
                    CompareStr(diffs, "events[" + i + "][" + j + "].type", ea.Type, eb.Type);
                    CompareNum(diffs, "events[" + i + "][" + j + "].at", ea.At, eb.At);
                    var keys = new HashSet<string>(ea.Args.Keys);
                    foreach (var key in eb.Args.Keys) keys.Add(key);
                    foreach (var key in keys)
                    {
                        object va, vb;
                        ea.Args.TryGetValue(key, out va);
                        eb.Args.TryGetValue(key, out vb);
                        CompareObject(diffs, "args[" + key + "]", va, vb);
                    }
                }
            }
            return diffs;
        }

        static void CompareStr(List<string> diffs, string path, string a, string b)
        {
            if (!string.Equals(a ?? "", b ?? "", StringComparison.Ordinal))
                diffs.Add(path + " " + (a ?? "null") + " vs " + (b ?? "null"));
        }

        static void CompareNum(List<string> diffs, string path, float a, float b)
        {
            if (Math.Abs(a - b) > 1e-5f) diffs.Add(path + " " + a + " vs " + b);
        }

        static void CompareObject(List<string> diffs, string path, object a, object b)
        {
            if (a == null && b == null) return;
            if (a == null || b == null) { diffs.Add(path + " 缺失"); return; }
            if (a is double || b is double)
            {
                var da = Convert.ToDouble(a);
                var db = Convert.ToDouble(b);
                if (Math.Abs(da - db) > 1e-6) diffs.Add(path + " " + da + " vs " + db);
                return;
            }
            if (!a.Equals(b)) diffs.Add(path + " " + a + " vs " + b);
        }

        static string GetArg(string name)
        {
            var args = Environment.GetCommandLineArgs();
            for (var i = 0; i < args.Length - 1; i++)
                if (args[i] == name) return args[i + 1];
            return null;
        }

        static void Log(string line)
        {
            Report.Add(line);
            Debug.Log("[SKILL-EDITOR] " + line);
        }

        static void Check(string name, bool ok, string detail = null)
        {
            var line = (ok ? "[PASS] " : "[FAIL] ") + name;
            if (!string.IsNullOrEmpty(detail)) line += "  —— " + detail.Replace("\n", " | ").Replace("\r", " ");
            if (ok) _passed++;
            else _failed++;
            Report.Add(line);
            if (ok) Debug.Log("[SKILL-EDITOR] " + line);
            else Debug.LogError("[SKILL-EDITOR] " + line);
        }

        static void FlushReport()
        {
            try
            {
                var outDir = GetArg("-dshOutDir") ?? Path.Combine(SkillEditorPaths.ProjectRoot, "editor_output");
                Directory.CreateDirectory(outDir);
                var path = Path.Combine(outDir, "equivalence_test.log");
                File.WriteAllText(path, string.Join("\n", Report.ToArray()) + "\n", new UTF8Encoding(false));
                Debug.Log("[SKILL-EDITOR] 验收报告已写出：" + path);
            }
            catch (Exception ex)
            {
                Debug.LogError("[SKILL-EDITOR] 写报告失败：" + ex.Message);
            }
        }
    }
}
#endif
