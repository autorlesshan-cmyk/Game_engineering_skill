using System;
using DSH.BT;

/// <summary>条件打断、抢占、黑板的自测。</summary>
public static class ReactiveSelfTest
{
    static int _fail;

    class Agent : IBtAgent
    {
        public bool Alive = true;
        public bool IsAlive => Alive;
        public bool IsStunned => false;
        public bool IsLocked { get; set; }
        public object CurrentTarget { get; set; }
        public object Candidate;
        public object SelectTarget() => Candidate;
        public bool IsTargetValid(object t) => t != null;
        public bool MoveTowards(object t, float d) => false;
        public bool TryCastSkill(string id, object t) => true;
        public bool IsSkillRunning => false;
        public void InterruptSkill() { }
        public int ApplyHit(float r, float f, float dmg, int max) => 0;
        public void EnterStun(float s) { }
        public void Die() { }
        public bool ReturnToSpawn(float d) => false;
        public bool PatrolStep(float d) => true;
        public void Log(string m) { }
    }

    static void Check(string name, bool ok, string detail = "")
    {
        if (!ok) _fail++;
        Console.WriteLine($"[{(ok ? "PASS" : "FAIL")}] {name} {detail}");
    }

    static BtRunner R(string json, Agent a) => new BtRunner(json, a);

    public static int Main()
    {
        // ---------- Guard：条件失效时中断并复位 ----------
        var a = new Agent { CurrentTarget = "e" };
        var guard = R(@"{""type"":""Guard"",""children"":[{""type"":""HasTarget""},{""type"":""Wait"",""args"":{""seconds"":1.0}}]}", a);
        Check("Guard 条件满足时 Running", guard.Tick(0.5f) == BtStatus.Running);

        a.CurrentTarget = null;                       // 条件失效
        Check("Guard 条件失效立即失败", guard.Tick(0.1f) == BtStatus.Failure);

        a.CurrentTarget = "e";                        // 条件恢复
        Check("Guard 复位后重新计时", guard.Tick(0.5f) == BtStatus.Running,
            "若未被复位，0.5+0.5 会直接成功");

        // ---------- ReactiveSelector：高优先分支抢占 ----------
        var b = new Agent { CurrentTarget = "e" };
        var reactive = R(@"{""type"":""ReactiveSelector"",""children"":[{""type"":""Guard"",""children"":[{""type"":""HasTarget""},{""type"":""Wait"",""args"":{""seconds"":0.3}}]},{""type"":""Wait"",""args"":{""seconds"":5.0}}]}", b);
        // 第一帧：两支都可用，高优先的 Guard 先跑
        Check("ReactiveSelector 选高优先", reactive.Tick(0.1f) == BtStatus.Running);

        // ---------- 黑板 ----------
        var c = new Agent();
        var bb = R(@"{""type"":""Sequence"",""children"":[{""type"":""SetBlackboard"",""args"":{""key"":""phase"",""value"":2}},{""type"":""CheckBlackboard"",""args"":{""key"":""phase"",""expected"":2}}]}", c);
        Check("黑板写后读一致", bb.Tick(0.1f) == BtStatus.Success);

        var bb2 = R(@"{""type"":""Sequence"",""children"":[{""type"":""SetBlackboard"",""args"":{""key"":""phase"",""value"":2}},{""type"":""AddBlackboard"",""args"":{""key"":""phase"",""delta"":1}},{""type"":""CheckBlackboard"",""args"":{""key"":""phase"",""expected"":3}}]}", c);
        Check("黑板自增", bb2.Tick(0.1f) == BtStatus.Success);

        var bb3 = R(@"{""type"":""Sequence"",""children"":[{""type"":""SetBlackboard"",""args"":{""key"":""a"",""value"":5}},{""type"":""SetBlackboard"",""args"":{""key"":""b"",""value"":""$a""}},{""type"":""CheckBlackboard"",""args"":{""key"":""b"",""expected"":5}}]}", c);
        Check("黑板 $引用解析", bb3.Tick(0.1f) == BtStatus.Success);

        // ---------- 非法 ----------
        var threw = false;
        try { R(@"{""type"":""Guard"",""children"":[{""type"":""Log""}]}", c); } catch (FormatException) { threw = true; }
        Check("Guard 子节点数校验", threw);

        Console.WriteLine(_fail == 0 ? "ALL PASS" : _fail + " FAILED");
        return _fail == 0 ? 0 : 1;
    }
}
