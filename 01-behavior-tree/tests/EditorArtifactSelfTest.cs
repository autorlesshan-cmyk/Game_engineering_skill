using System;
using System.Collections.Generic;
using DSH.BT;

/// <summary>
/// 编辑器产物自测：skills/editor_sword_dance.json 由 Unity 技能编辑器生成，
/// 这里只验证"运行时能加载它、字段对、能施放、冷却正确"。
/// 编辑器 ↔ 手写 JSON 的等价性由 Unity batchmode 测试另行取证
/// （editor/SkillEditorBatchTests.cs，证据 evidence/equivalence_test.log）。
/// </summary>
public static class EditorArtifactSelfTest
{
    const string Path = "skills/editor_sword_dance.json";
    static int _fail;

    static void Check(string name, bool ok, string detail = "")
    {
        if (!ok) _fail++;
        Console.WriteLine($"[{(ok ? "PASS" : "FAIL")}] {name} {detail}");
    }

    class RecordingHost : ISkillHost
    {
        public readonly List<string> Events = new List<string>();
        public bool Ended;
        public bool Interrupted;

        public void OnSkillStart(SkillDefinition s) { }
        public void OnPhaseEnter(SkillDefinition s, SkillPhase p, int i) { }
        public void OnSkillEvent(SkillDefinition s, SkillPhase p, SkillEvent e) => Events.Add(e.Type);
        public void OnPhaseExit(SkillDefinition s, SkillPhase p, int i) { }
        public void OnSkillEnd(SkillDefinition s, bool interrupted) { Ended = true; Interrupted = interrupted; }
    }

    static int CountOf(List<string> values, string value)
    {
        var n = 0;
        foreach (var v in values) if (v == value) n++;
        return n;
    }

    public static int Main()
    {
        // 1) 文件存在且非空
        var exists = System.IO.File.Exists(Path);
        Check("编辑器产物文件存在", exists, Path);
        if (!exists)
        {
            Console.WriteLine(_fail + " FAILED");
            return 1;
        }
        var json = System.IO.File.ReadAllText(Path);
        Check("编辑器产物非空", json.Length > 100, json.Length + " chars");

        // 2) 运行时解析
        SkillDefinition def = null;
        try { def = SkillParser.Parse(json); }
        catch (Exception ex) { Check("运行时解析编辑器产物", false, ex.Message); }
        if (def == null)
        {
            Console.WriteLine(_fail + " FAILED");
            return 1;
        }
        Check("运行时解析编辑器产物", true, "phases=" + def.Phases.Count);

        // 3) 顶层字段
        Check("技能 ID / 名称正确",
            def.Id == "editor_sword_dance" && def.Name == "编辑器生成·旋刃乱舞",
            "id=" + def.Id + " name=" + def.Name);
        Check("冷却 / animClip / animEnd / cancelableFrom 正确",
            Math.Abs(def.Cooldown - 2.5f) < 1e-5f &&
            def.AnimClip == "Combo_Attack_02_All" &&
            Math.Abs(def.AnimEnd - 0.4f) < 1e-6f &&
            Math.Abs(def.CancelableFrom - 0.65f) < 1e-5f,
            $"cooldown={def.Cooldown} clip={def.AnimClip} animEnd={def.AnimEnd} cancel={def.CancelableFrom}");

        // 4) 阶段结构
        Check("阶段数 / 名称 / 总时长正确",
            def.Phases.Count == 3 &&
            def.Phases[0].Name == "前摇" &&
            def.Phases[1].Name == "判定" &&
            def.Phases[2].Name == "收招" &&
            Math.Abs(def.TotalDuration - 0.9f) < 1e-5f,
            $"phases={def.Phases.Count} total={def.TotalDuration}");

        // 5) 事件结构
        var types = new List<string>();
        var ats = new List<float>();
        foreach (var p in def.Phases)
            foreach (var e in p.Events) { types.Add(e.Type); ats.Add(e.At); }
        Check("事件类型顺序正确",
            types.Count == 4 &&
            types[0] == "playAnim" && types[1] == "vfx" && types[2] == "hitbox" && types[3] == "playAnim",
            string.Join(",", types.ToArray()));
        Check("事件时刻正确",
            ats.Count == 4 &&
            Math.Abs(ats[0]) < 1e-6f && Math.Abs(ats[1] - 0.15f) < 1e-5f &&
            Math.Abs(ats[2]) < 1e-6f && Math.Abs(ats[3]) < 1e-6f,
            string.Join(",", ats.ConvertAll(x => x.ToString("0.###")).ToArray()));

        // 6) 命中参数（编辑器里的伤害 / 命中半径字段）
        var hitbox = def.Phases[1].Events[0];
        var radius = hitbox.Num("radius");
        var forward = hitbox.Num("forwardOffset");
        var damage = hitbox.Num("damage");
        var maxTargets = hitbox.Num("maxTargets");
        Check("hitbox 半径 / 前向偏移 / 伤害 / 最大目标数正确",
            hitbox.Type == "hitbox" &&
            Math.Abs(radius - 2.0f) < 1e-6f &&
            Math.Abs(forward - 0.5f) < 1e-6f &&
            Math.Abs(damage - 25f) < 1e-6f &&
            Math.Abs(maxTargets - 3f) < 1e-6f,
            $"radius={radius} forward={forward} damage={damage} max={maxTargets}");

        // 7) SkillBook 真实加载
        var host = new RecordingHost();
        var book = new SkillBook(host);
        book.AddJson(json);
        Check("SkillBook 加载编辑器产物", book.Count == 1 && book.HasSkill("editor_sword_dance"), "count=" + book.Count);
        Check("加载后可施放（无冷却且技能存在）", book.CanCast("editor_sword_dance"));

        // 8) 施放整条链路
        var casted = book.TryCast("editor_sword_dance");
        for (var i = 0; i < 40; i++) book.Tick(0.05f);
        Check("施放并正常结束", casted && host.Ended && !host.Interrupted,
            "events=" + string.Join(",", host.Events.ToArray()));
        var hitCount = CountOf(host.Events, "hitbox");
        var animCount = CountOf(host.Events, "playAnim");
        Check("判定帧触发 hitbox、动画事件各两次", hitCount == 1 && animCount == 2,
            "hitbox×" + hitCount + " playAnim×" + animCount);

        // 9) 冷却记账：2.5s 从施放结束（0.9s）起算，t=2.0s 时剩 1.4s
        var remaining = book.GetSkillCooldownRemaining("editor_sword_dance");
        Check("冷却从施放结束起算（2.5s，t=2.0s 时剩 1.4s）",
            Math.Abs(remaining - 1.4f) < 0.01f, "remaining=" + remaining.ToString("0.###") + "s");

        Console.WriteLine(_fail == 0 ? "ALL PASS" : _fail + " FAILED");
        return _fail == 0 ? 0 : 1;
    }
}
