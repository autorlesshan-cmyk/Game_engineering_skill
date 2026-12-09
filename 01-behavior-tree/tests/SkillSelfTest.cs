using System;
using System.Collections.Generic;
using DSH.BT;

/// <summary>技能运行时自测：阶段推进、事件时刻、可取消、打断、重入。</summary>
public static class SkillSelfTest
{
    static int _fail;

    class RecordingHost : ISkillHost
    {
        public readonly List<string> Log = new List<string>();
        public SkillDefinition Started;
        public bool Ended;
        public bool Interrupted;

        public void OnSkillStart(SkillDefinition s) { Started = s; Log.Add("start:" + s.Id); }
        public void OnPhaseEnter(SkillDefinition s, SkillPhase p, int i) => Log.Add($"enter:{p.Name}");
        public void OnSkillEvent(SkillDefinition s, SkillPhase p, SkillEvent e) => Log.Add($"event:{e.Type}");
        public void OnPhaseExit(SkillDefinition s, SkillPhase p, int i) => Log.Add($"exit:{p.Name}");
        public void OnSkillEnd(SkillDefinition s, bool interrupted) { Ended = true; Interrupted = interrupted; Log.Add("end:" + (interrupted ? "interrupted" : "done")); }
    }

    static void Check(string name, bool ok, string detail = "")
    {
        if (!ok) _fail++;
        Console.WriteLine($"[{(ok ? "PASS" : "FAIL")}] {name} {detail}");
    }

    static SkillDefinition Parse(string json) => SkillParser.Parse(json);

    public static int Main()
    {
        // 1) 解析示例技能
        var json = System.IO.File.ReadAllText("skills/melee_01.json");
        var def = Parse(json);
        Check("解析技能", def.Phases.Count == 3 && Math.Abs(def.TotalDuration - 0.9f) < 1e-3,
            $"phases={def.Phases.Count} total={def.TotalDuration}");

        // 2) 阶段推进 + 事件顺序
        var host = new RecordingHost();
        var rt = new SkillRuntime(host);
        rt.Start(def);
        Check("启动即播前摇", host.Log.Contains("enter:前摇") && host.Log.Contains("event:playAnim"));

        rt.Tick(0.4f);   // 前摇结束 → 判定开始
        Check("进入判定阶段", host.Log.Contains("enter:判定"), string.Join(",", host.Log));

        rt.Tick(0.05f);  // 判定 0.05s 内命中
        Check("判定帧触发命中", host.Log.Contains("event:hitbox"));

        rt.Tick(1.0f);   // 一路收招结束
        Check("技能正常结束", host.Ended && !host.Interrupted);

        // 3) 命中时刻必须在前摇之后
        var hitIndex = host.Log.IndexOf("event:hitbox");
        var windupExit = host.Log.IndexOf("exit:前摇");
        Check("命中在判定阶段内", hitIndex > windupExit, $"hit={hitIndex} windupExit={windupExit}");

        // 4) 可取消点
        var h2 = new RecordingHost();
        var rt2 = new SkillRuntime(h2);
        rt2.Start(Parse(json));
        Check("起始不可取消", !rt2.CanCancel());
        rt2.Tick(0.7f);
        Check("0.65s 后可取消", rt2.CanCancel());

        // 5) 打断
        var h3 = new RecordingHost();
        var rt3 = new SkillRuntime(h3);
        rt3.Start(Parse(json));
        rt3.Tick(0.1f);
        rt3.Interrupt();
        Check("打断后不再运行", !rt3.IsRunning && h3.Ended && h3.Interrupted);

        // 6) 重入：同一份定义可再次使用
        var h4 = new RecordingHost();
        var rt4 = new SkillRuntime(h4);
        rt4.Start(Parse(json)); rt4.Tick(2f);
        rt4.Reset();
        rt4.Start(Parse(json)); rt4.Tick(2f);
        Check("可重复施放", h4.Ended && h4.Log.FindAll(x => x == "end:done").Count == 2);

        // 7) 非法输入
        var threw = false;
        try { Parse(@"{""id"":""x"",""phases"":[]}"); } catch (FormatException) { threw = true; }
        Check("空阶段报错", threw);

        threw = false;
        try { Parse(@"{""id"":""x"",""phases"":[{""name"":""p"",""duration"":0.1,""events"":[{""type"":""hitbox"",""at"":0.5}]}]}"); }
        catch (FormatException) { threw = true; }
        Check("事件超出阶段报错", threw);

        Console.WriteLine(_fail == 0 ? "ALL PASS" : _fail + " FAILED");
        return _fail == 0 ? 0 : 1;
    }
}
