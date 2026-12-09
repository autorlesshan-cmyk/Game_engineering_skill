using System;
using DSH.BT;

/// <summary>
/// animEnd 自测：字段解析/校验、动画窗口换算、收招切回闸门。
/// 纯运行时，不依赖 Unity；Unity 端的真实 Animator 归一化进度由播放器日志取证。
/// </summary>
public static class AnimEndSelfTest
{
    static int _fail;

    static void Check(string name, bool ok, string detail = "")
    {
        if (!ok) _fail++;
        Console.WriteLine($"[{(ok ? "PASS" : "FAIL")}] {name} {detail}");
    }

    static SkillDefinition Parse(string animEndJson)
    {
        return SkillParser.Parse(@"{
          ""id"":""anim_end_probe"",
          ""animClip"":""Combo_Attack_02_All"",
          " + animEndJson + @",
          ""phases"":[
            {""name"":""前摇"",""duration"":1.05},
            {""name"":""判定"",""duration"":0.15},
            {""name"":""收招"",""duration"":0.50}
          ]}");
    }

    public static int Main()
    {
        // ---------- 1) 字段解析与默认值 ----------
        var defaultDef = Parse(@"""cooldown"":0");
        Check("省略 animEnd 默认为 1.0", Math.Abs(defaultDef.AnimEnd - 1.0f) < 1e-6f, $"animEnd={defaultDef.AnimEnd}");

        var def = Parse(@"""animEnd"":0.4");
        Check("解析 animEnd=0.4", Math.Abs(def.AnimEnd - 0.4f) < 1e-6f, $"animEnd={def.AnimEnd}");
        Check("animEnd 不影响技能总时长", Math.Abs(def.TotalDuration - 1.70f) < 1e-4f, $"total={def.TotalDuration}");

        var zero = Parse(@"""animEnd"":0");
        Check("animEnd=0 合法（边界）", Math.Abs(zero.AnimEnd) < 1e-6f);

        var threw = false;
        try { Parse(@"""animEnd"":-0.1"); } catch (FormatException) { threw = true; }
        Check("animEnd<0 报错", threw);

        threw = false;
        try { Parse(@"""animEnd"":1.1"); } catch (FormatException) { threw = true; }
        Check("animEnd>1 报错", threw);

        // ---------- 2) 动画窗口换算 ----------
        const float clipLen = 4.25f;   // 真实 Combo_Attack_02_All 长度
        Check("animEnd=0.4 时窗口=1.70s",
            Math.Abs(def.AnimWindowSeconds(clipLen) - 1.70f) < 1e-4f,
            $"window={def.AnimWindowSeconds(clipLen):0.000}s");
        Check("animEnd=1.0 时窗口=整段 4.25s",
            Math.Abs(defaultDef.AnimWindowSeconds(clipLen) - clipLen) < 1e-4f);
        Check("剪辑长度未知时窗口=0", Math.Abs(def.AnimWindowSeconds(-1f)) < 1e-6f);

        // ---------- 3) 收招切回闸门：1.20s 的收招事件不能立即切回 ----------
        var gate = new DeferredAnimSwitch();
        var requested = gate.Request("idle", 1.20f, clipLen, def.AnimEnd);
        Check("收招事件被延迟（不是硬切）", requested && gate.Pending, $"pending={gate.Pending}");
        Check("切回时刻按 animEnd 计算=1.70s",
            Math.Abs(gate.DueSkillTime - 1.70f) < 1e-4f,
            $"due={gate.DueSkillTime:0.000}s");
        Check("1.20s 时的动画进度≈0.282（原硬切点）",
            Math.Abs(gate.Progress(1.20f) - 0.282f) < 0.002f,
            $"norm={gate.Progress(1.20f):0.000}");

        Check("1.69s 时仍未到点", !gate.IsDue(1.69f));
        Check("1.70s 时到点", gate.IsDue(1.70f));

        var switchNorm = gate.Progress(gate.DueSkillTime);
        Check("切回时动画进度≈0.4（容差 ±0.05）",
            Math.Abs(switchNorm - 0.4f) <= 0.05f,
            $"norm={switchNorm:0.000}");

        var immediate = new DeferredAnimSwitch();
        Check("已到 animEnd 时请求不延迟",
            !immediate.Request("idle", 1.70f, clipLen, def.AnimEnd) && !immediate.Pending);

        var unknownLen = new DeferredAnimSwitch();
        Check("剪辑长度未知时不延迟（交给调用方立即切）",
            !unknownLen.Request("idle", 0.5f, -1f, def.AnimEnd));

        // ---------- 4) 默认 1.0 的语义：窗口覆盖整段剪辑 ----------
        var fullGate = new DeferredAnimSwitch();
        Check("animEnd=1.0 时窗口终点=4.25s",
            fullGate.Request("idle", 1.20f, clipLen, defaultDef.AnimEnd)
            && Math.Abs(fullGate.DueSkillTime - clipLen) < 1e-4f,
            $"due={fullGate.DueSkillTime:0.000}s");

        // ---------- 5) 显式 Clear ----------
        gate.Clear();
        Check("Clear 后无挂起切回", !gate.Pending && gate.Clip == null);

        // ---------- 6) skill_a 的真实数字：窗口=技能总时长 ----------
        var skillA = Parse(@"""animEnd"":0.4");
        Check("skill_a 的 0.4×4.25 恰好等于总时长 1.70s",
            Math.Abs(skillA.AnimWindowSeconds(clipLen) - skillA.TotalDuration) < 1e-4f,
            $"window={skillA.AnimWindowSeconds(clipLen):0.000} total={skillA.TotalDuration:0.000}");

        Console.WriteLine(_fail == 0 ? "ALL PASS" : _fail + " FAILED");
        return _fail == 0 ? 0 : 1;
    }
}
