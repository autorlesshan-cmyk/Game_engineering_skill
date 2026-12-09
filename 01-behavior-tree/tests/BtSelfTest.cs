using System;
using System.Collections.Generic;
using DSH.BT;

/// <summary>零依赖自测：mcs 编译、mono 运行。不依赖 Unity，也不依赖任何插件。</summary>
public static class BtSelfTest
{
    static int _fail;

    class FakeAgent : IBtAgent
    {
        public bool IsAlive { get; set; } = true;
        public bool IsStunned { get; set; }
        public bool IsLocked { get; set; }
        public object CurrentTarget { get; set; }
        public object Candidate;
        public bool TargetValid = true;
        public bool Arrived = true;
        public bool CanCast = true;
        public bool SkillRunning;
        public int SkillStarts;
        int _skillTicksLeft;
        public int Hits = 1;
        public bool AtSpawn = true;
        public bool MoveCalled;
        public readonly List<string> Logs = new List<string>();

        public object SelectTarget() => Candidate;
        public bool IsTargetValid(object t) => t != null && TargetValid;
        public bool MoveTowards(object t, float d) { MoveCalled = true; return Arrived; }
        public bool TryCastSkill(string id, object t)
        {
            if (!CanCast) return false;
            SkillStarts++;
            SkillRunning = true;
            _skillTicksLeft = 2;
            Logs.Add("cast:" + id);
            return true;
        }
        public bool IsSkillRunning
        {
            get
            {
                if (_skillTicksLeft > 0) { _skillTicksLeft--; return true; }
                SkillRunning = false;
                return false;
            }
        }
        public void InterruptSkill() { SkillRunning = false; Logs.Add("interrupt"); }
        public int ApplyHit(float r, float f, float dmg, int max) { Logs.Add("hit"); return Hits; }
        public void EnterStun(float s) { IsStunned = true; Logs.Add("stun"); }
        public void Die() { IsAlive = false; Logs.Add("die"); }
        public bool ReturnToSpawn(float d) => AtSpawn;
        public bool PatrolStep(float d) { PatrolSteps++; return PatrolReached; }
        public int PatrolSteps;
        public bool PatrolReached = true;
        public void Log(string m) => Logs.Add(m);
    }

    static void Check(string name, bool ok, string detail = "")
    {
        if (!ok) _fail++;
        Console.WriteLine($"[{(ok ? "PASS" : "FAIL")}] {name} {detail}");
    }

    static BtRunner Runner(string json, FakeAgent a) => new BtRunner(json, a);

    static BtStatus Once(string json, FakeAgent a, float dt = 0.1f) => Runner(json, a).Tick(dt);

    public static int Main()
    {
        // ---------- 组合 ----------
        Check("Sequence 全成功", Once(@"{""type"":""Sequence"",""children"":[{""type"":""HasTarget""}]}", new FakeAgent { CurrentTarget = "e" }) == BtStatus.Success);
        Check("Sequence 遇失败即失败", Once(@"{""type"":""Sequence"",""children"":[{""type"":""HasTarget""}]}", new FakeAgent()) == BtStatus.Failure);
        Check("Selector 回退到第二支", Once(@"{""type"":""Selector"",""children"":[{""type"":""HasTarget""},{""type"":""Wait"",""args"":{""seconds"":0.01}}]}", new FakeAgent(), 0.02f) == BtStatus.Success);
        Check("Parallel 全成功", Once(@"{""type"":""Parallel"",""children"":[{""type"":""Log""},{""type"":""Log""}]}", new FakeAgent()) == BtStatus.Success);
        Check("Parallel 有失败即失败", Once(@"{""type"":""Parallel"",""children"":[{""type"":""Log""},{""type"":""HasTarget""}]}", new FakeAgent()) == BtStatus.Failure);

        // ---------- 装饰 ----------
        Check("Inverter 取反", Once(@"{""type"":""Inverter"",""children"":[{""type"":""HasTarget""}]}", new FakeAgent()) == BtStatus.Success);
        var rep = new FakeAgent();
        var repRunner = Runner(@"{""type"":""Repeater"",""args"":{""times"":3},""children"":[{""type"":""Log"",""args"":{""text"":""x""}}]}", rep);
        for (var i = 0; i < 3; i++) repRunner.Tick(0.1f);
        Check("Repeater 跑 3 次", rep.Logs.Count == 3, $"logs={rep.Logs.Count}");

        // ---------- 基础----------
        var waitRunner = Runner(@"{""type"":""Wait"",""args"":{""seconds"":0.3}}", new FakeAgent());
        Check("Wait 未到 Running", waitRunner.Tick(0.1f) == BtStatus.Running);
        Check("Wait 到点 Success", waitRunner.Tick(0.3f) == BtStatus.Success);

        // ---------- 目标 ----------
        var sel = new FakeAgent { Candidate = "enemy" };
        Check("SelectTarget 写槽", Once(@"{""type"":""SelectTarget""}", sel) == BtStatus.Success && Equals(sel.CurrentTarget, "enemy"));
        var selNone = new FakeAgent { Candidate = null };
        Check("SelectTarget 无候选失败", Once(@"{""type"":""SelectTarget""}", selNone) == BtStatus.Failure && selNone.CurrentTarget == null);

        Check("IsTargetValid 无效失败", Once(@"{""type"":""IsTargetValid""}", new FakeAgent { CurrentTarget = "e", TargetValid = false }) == BtStatus.Failure);

        var lockOk = new FakeAgent { CurrentTarget = "e" };
        Check("LockTarget 成功并加锁", Once(@"{""type"":""LockTarget""}", lockOk) == BtStatus.Success && lockOk.IsLocked);
        var lockBad = new FakeAgent { CurrentTarget = null };
        Check("LockTarget 无目标失败并解锁", Once(@"{""type"":""LockTarget""}", lockBad) == BtStatus.Failure && !lockBad.IsLocked);

        // ---------- 战斗 ----------
        var moveRunning = new FakeAgent { CurrentTarget = "e", Arrived = false };
        Check("MoveToTarget 路上 Running", Once(@"{""type"":""MoveToTarget""}", moveRunning) == BtStatus.Running);
        Check("MoveToTarget 到达 Success", Once(@"{""type"":""MoveToTarget""}", new FakeAgent { CurrentTarget = "e", Arrived = true }) == BtStatus.Success);
        Check("MoveToTarget 无目标失败", Once(@"{""type"":""MoveToTarget""}", new FakeAgent()) == BtStatus.Failure);

        var castAgent = new FakeAgent();
        var castRunner = Runner(@"{""type"":""CastSkill"",""args"":{""skill"":""s1""}}", castAgent);
        var t1 = castRunner.Tick(0.1f);
        var t2 = castRunner.Tick(0.1f);
        var t3 = castRunner.Tick(0.1f);
        Check("CastSkill 启动后 Running", t1 == BtStatus.Running && castAgent.SkillStarts == 1, $"t1={t1}");
        Check("CastSkill 收招后 Success", t2 == BtStatus.Running && t3 == BtStatus.Success, $"t2={t2} t3={t3}");
        Check("CastSkill 不可用失败", Once(@"{""type"":""CastSkill"",""args"":{""skill"":""s1""}}", new FakeAgent { CanCast = false }) == BtStatus.Failure);

        Check("HitBox 命中 Success", Once(@"{""type"":""HitBox""}", new FakeAgent { Hits = 2 }) == BtStatus.Success);
        Check("HitBox 未命中 Failure", Once(@"{""type"":""HitBox""}", new FakeAgent { Hits = 0 }) == BtStatus.Failure);

        var stun = new FakeAgent();
        Check("EnterStun 调用宿主", Once(@"{""type"":""EnterStun""}", stun) == BtStatus.Success && stun.IsStunned);

        var die = new FakeAgent();
        Check("Die 调用宿主", Once(@"{""type"":""Die""}", die) == BtStatus.Success && !die.IsAlive);

        var spawn = new FakeAgent { AtSpawn = false };
        Check("ReturnToSpawn 未到 Running", Once(@"{""type"":""ReturnToSpawn""}", spawn) == BtStatus.Running);

        // ---------- 中断 / 重入 / 复用 ----------
        var interruptAgent = new FakeAgent();
        var interruptRunner = Runner(@"{""type"":""Sequence"",""children"":[{""type"":""Wait"",""args"":{""seconds"":5}},{""type"":""HasTarget""}]}", interruptAgent);
        interruptRunner.Tick(0.1f);           // 卡在 Wait
        var afterFail = new BtRunner(@"{""type"":""HasTarget""}", interruptAgent).Tick(0.1f);
        Check("中断后失败可传播", afterFail == BtStatus.Failure);

        // 重入：同一棵树成功后再次 Tick 应能重新开始
        var reuseRunner = Runner(@"{""type"":""Sequence"",""children"":[{""type"":""Log"",""args"":{""text"":""a""}}]}", new FakeAgent());
        var first = reuseRunner.Tick(0.1f);
        var second = reuseRunner.Tick(0.1f);
        Check("同一棵树可重复执行", first == BtStatus.Success && second == BtStatus.Success);

        // ---------- 非法输入 ----------
        var threw = false;
        try { Once(@"{""type"":""NoSuchNode""}", new FakeAgent()); } catch (FormatException) { threw = true; }
        Check("未知节点抛错", threw);

        threw = false;
        try { Once(@"{""type"":""Inverter"",""children"":[]}", new FakeAgent()); } catch (FormatException) { threw = true; }
        Check("装饰器子节点数校验", threw);

        // ---------- demo 端到端 ----------
        var demo = new FakeAgent { Candidate = "enemy", CurrentTarget = "enemy", Arrived = true };
        var demoRunner = new BtRunner(System.IO.File.ReadAllText("trees/demo.json"), demo);
        var s = BtStatus.Running;
        for (var i = 0; i < 12 && s == BtStatus.Running; i++) s = demoRunner.Tick(0.1f);
        Check("demo 整树跑通", s == BtStatus.Success && demo.Logs.Contains("hit"), $"status={s} logs={string.Join(",", demo.Logs)}");

        Console.WriteLine(_fail == 0 ? "ALL PASS" : _fail + " FAILED");
        return _fail == 0 ? 0 : 1;
    }
}
