using System;
using System.Collections.Generic;
using DSH.BT;

/// <summary>三项待办的自测：巡逻节点、技能位移事件、位移打断。</summary>
public static class TodoSelfTest
{
    static int _fail;

    class Agent : IBtAgent
    {
        public object CurrentTarget { get; set; }
        public bool IsAlive => true;
        public bool IsStunned => false;
        public bool IsLocked { get; set; }
        public object SelectTarget() => null;
        public bool IsTargetValid(object t) => true;
        public bool MoveTowards(object t, float d) => false;
        public bool TryCastSkill(string id, object t) => true;
        public bool IsSkillRunning => false;
        public void InterruptSkill() { }
        public int ApplyHit(float r, float f, float dmg, int max) => 0;
        public void EnterStun(float s) { }
        public void Die() { }
        public bool ReturnToSpawn(float d) => false;
        public int PatrolSteps;
        public bool PatrolReached = true;
        public bool PatrolStep(float d) { PatrolSteps++; return PatrolReached; }
        public void Log(string m) { }
    }

    class MotionHost : ISkillHost, ISkillMotionHost
    {
        public readonly List<string> Log = new List<string>();
        public bool MotionActive;
        public float LastDistance, LastDuration;

        public void BeginSkillMotion(float distance, float duration)
        {
            LastDistance = distance;
            LastDuration = duration;
            MotionActive = true;
            Log.Add($"move:{distance}/{duration}");
        }
        public bool IsSkillMotionActive => MotionActive;

        public void OnSkillStart(SkillDefinition s) => Log.Add("start");
        public void OnPhaseEnter(SkillDefinition s, SkillPhase p, int i) => Log.Add("enter:" + p.Name);
        public void OnSkillEvent(SkillDefinition s, SkillPhase p, SkillEvent e) => Log.Add("event:" + e.Type);
        public void OnPhaseExit(SkillDefinition s, SkillPhase p, int i) { }
        public void OnSkillEnd(SkillDefinition s, bool interrupted) { Log.Add("end"); MotionActive = false; }
    }

    static void Check(string name, bool ok, string detail = "")
    {
        if (!ok) _fail++;
        Console.WriteLine($"[{(ok ? "PASS" : "FAIL")}] {name} {detail}");
    }

    public static int Main()
    {
        // ---------- Patrol ----------
        var a = new Agent();
        var patrol = new BtRunner(@"{""type"":""Patrol"",""args"":{""arriveDistance"":1.5}}", a);
        Check("Patrol 持续 Running", patrol.Tick(0.1f) == BtStatus.Running);
        Check("Patrol 调用宿主推进", a.PatrolSteps == 1, $"steps={a.PatrolSteps}");

        a.PatrolReached = false;
        Check("Patrol 未到达仍 Running", patrol.Tick(0.1f) == BtStatus.Running);

        // ---------- 技能 move 事件 ----------
        const string skillJson = @"{
          ""id"":""dash_attack"",""cancelableFrom"":0.5,
          ""phases"":[
            {""name"":""前摇"",""duration"":0.2,""events"":[{""type"":""playAnim"",""at"":0.0,""args"":{""clip"":""dash""}}]},
            {""name"":""冲刺"",""duration"":0.3,""events"":[{""type"":""move"",""at"":0.0,""args"":{""distance"":4,""duration"":0.3}}]},
            {""name"":""判定"",""duration"":0.2,""events"":[{""type"":""hitbox"",""at"":0.0,""args"":{""radius"":2,""damage"":30}}]}
          ]
        }";
        var host = new MotionHost();
        var rt = new SkillRuntime(host);
        var def = SkillParser.Parse(skillJson);

        rt.Start(def);
        Check("前摇不触发位移", !host.MotionActive);

        rt.Tick(0.2f);   // 进入冲刺阶段
        Check("进入冲刺触发位移", host.MotionActive && Math.Abs(host.LastDistance - 4f) < 1e-3 && Math.Abs(host.LastDuration - 0.3f) < 1e-3,
            $"active={host.MotionActive} d={host.LastDistance} t={host.LastDuration}");

        rt.Tick(0.3f);
        Check("位移后进入判定", host.Log.Contains("enter:判定"));

        // ---------- 打断即停止 ----------
        var h2 = new MotionHost();
        var rt2 = new SkillRuntime(h2);
        rt2.Start(SkillParser.Parse(skillJson));
        rt2.Tick(0.2f);
        Check("打断前位移中", h2.MotionActive);
        rt2.Interrupt();
        Check("打断后位移停止", !h2.MotionActive && h2.Log.Contains("end"));

        // ---------- 回归：无 move 的技能不受影响 ----------
        var h3 = new MotionHost();
        var rt3 = new SkillRuntime(h3);
        rt3.Start(SkillParser.Parse(@"{""id"":""s"",""phases"":[{""name"":""p"",""duration"":0.1,""events"":[]}]}"));
        rt3.Tick(0.2f);
        Check("无位移事件不触发", !h3.MotionActive && !h3.Log.Contains("move:0/0"));

        Console.WriteLine(_fail == 0 ? "ALL PASS" : _fail + " FAILED");
        return _fail == 0 ? 0 : 1;
    }
}
