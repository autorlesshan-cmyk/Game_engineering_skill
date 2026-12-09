using System;
using System.Collections.Generic;
using DSH.BT;

/// <summary>
/// 多技能 + 冷却自测：冷却计时、冷却期内拒绝、CastBestSkill 回退、
/// 打断后冷却、重复施放不叠加。
/// </summary>
public static class MultiSkillSelfTest
{
    static int _fail;

    // 三个技能共用同一套阶段结构，靠时长/冷却区分。
    const string SkillA = @"{
      ""id"":""skill_a"",""cooldown"":1.0,
      ""phases"":[
        {""name"":""前摇"",""duration"":0.2},
        {""name"":""判定"",""duration"":0.1},
        {""name"":""收招"",""duration"":0.1}
      ]}";   // 总时长 0.4s，冷却 1.0s

    const string SkillB = @"{
      ""id"":""skill_b"",
      ""phases"":[
        {""name"":""前摇"",""duration"":0.3},
        {""name"":""判定"",""duration"":0.2},
        {""name"":""收招"",""duration"":0.1}
      ]}";   // 总时长 0.6s，无冷却

    const string SkillC = @"{
      ""id"":""skill_c"",""cooldown"":5.0,
      ""phases"":[
        {""name"":""前摇"",""duration"":0.2},
        {""name"":""判定"",""duration"":0.1},
        {""name"":""收招"",""duration"":0.1}
      ]}";   // 总时长 0.4s，冷却 5.0s

    class Host : ISkillHost
    {
        public readonly List<string> Log = new List<string>();
        public void OnSkillStart(SkillDefinition s) => Log.Add("start:" + s.Id);
        public void OnPhaseEnter(SkillDefinition s, SkillPhase p, int i) => Log.Add("enter:" + p.Name);
        public void OnSkillEvent(SkillDefinition s, SkillPhase p, SkillEvent e) => Log.Add("event:" + e.Type);
        public void OnPhaseExit(SkillDefinition s, SkillPhase p, int i) { }
        public void OnSkillEnd(SkillDefinition s, bool interrupted) => Log.Add("end:" + (interrupted ? "interrupted" : "done"));
    }

    /// <summary>代理：技能状态全部委托给 SkillBook，并实现 ISkillStateSource 供节点区分原因。</summary>
    class SkillAgent : IBtAgent, ISkillStateSource
    {
        public readonly SkillBook Book;
        public readonly List<string> Logs = new List<string>();
        public readonly List<string> Casts = new List<string>();

        public SkillAgent(SkillBook book) { Book = book; }

        public bool IsAlive => true;
        public bool IsStunned => false;
        public bool IsLocked { get; set; }
        public object CurrentTarget { get; set; }
        public object SelectTarget() => CurrentTarget;
        public bool IsTargetValid(object target) => target != null;
        public bool MoveTowards(object target, float stopDistance) => false;

        public bool TryCastSkill(string skillId, object target)
        {
            if (!Book.TryCast(skillId)) { Logs.Add("reject:" + skillId); return false; }
            Casts.Add(skillId);
            Logs.Add("cast:" + skillId);
            return true;
        }

        public bool IsSkillRunning => Book.IsRunning;
        public void InterruptSkill() { Book.Interrupt(); Logs.Add("interrupt"); }
        public int ApplyHit(float radius, float forwardOffset, float damage, int maxTargets) => 0;
        public void EnterStun(float seconds) { }
        public void Die() { }
        public bool ReturnToSpawn(float arriveDistance) => false;
        public bool PatrolStep(float arriveDistance) => true;
        public void Log(string message) => Logs.Add(message);

        // ISkillStateSource
        public bool HasSkill(string skillId) => Book.HasSkill(skillId);
        public bool IsSkillCoolingDown(string skillId) => Book.IsCoolingDown(skillId);
        public float GetSkillCooldownRemaining(string skillId) => Book.GetSkillCooldownRemaining(skillId);
    }

    static void Check(string name, bool ok, string detail = "")
    {
        if (!ok) _fail++;
        Console.WriteLine($"[{(ok ? "PASS" : "FAIL")}] {name} {detail}");
    }

    static SkillBook NewBook(out Host host)
    {
        host = new Host();
        var book = new SkillBook(host);
        book.AddJson(SkillA);
        book.AddJson(SkillB);
        book.AddJson(SkillC);
        return book;
    }

    static string BestSkillJson(params string[] ids)
    {
        var parts = new List<string>();
        foreach (var id in ids) parts.Add("\"" + id + "\"");
        return @"{""type"":""CastBestSkill"",""args"":{""skills"":[" + string.Join(",", parts) + "]}}";
    }

    public static int Main()
    {
        // ---------- 1) cooldown 字段解析 ----------
        var a = SkillParser.Parse(SkillA);
        Check("解析 cooldown 字段", Math.Abs(a.Cooldown - 1.0f) < 1e-3, $"cooldown={a.Cooldown}");
        Check("省略 cooldown 视为无冷却", SkillParser.Parse(SkillB).Cooldown == 0f);

        var threw = false;
        try { SkillParser.Parse(@"{""id"":""x"",""cooldown"":-1,""phases"":[{""name"":""p"",""duration"":0.1}]}"); }
        catch (FormatException) { threw = true; }
        Check("负 cooldown 报错", threw);

        // ---------- 2) 冷却期内不可施放、冷却结束后可施放 ----------
        var book = NewBook(out var host);

        Check("首次可施放", book.TryCast("skill_a") && book.IsRunning);

        book.Tick(0.4f);                       // A 在 0.4s 正常收招
        Check("收招后进入冷却", !book.IsRunning && book.IsCoolingDown("skill_a"),
            $"remaining={book.GetSkillCooldownRemaining("skill_a"):0.00}");
        Check("冷却期内拒绝施放", !book.TryCast("skill_a") && !book.IsRunning);
        Check("冷却剩余时间正确", Math.Abs(book.GetSkillCooldownRemaining("skill_a") - 1.0f) < 1e-3,
            $"remaining={book.GetSkillCooldownRemaining("skill_a"):0.000}");
        Check("施放记录结束时刻", Math.Abs(book.LastCastEnd("skill_a") - 0.4f) < 1e-3,
            $"end={book.LastCastEnd("skill_a"):0.000}");

        book.Tick(0.99f);                      // t=1.39，仍差 0.01s
        Check("冷却最后 0.01s 仍拒绝", book.IsCoolingDown("skill_a") && !book.TryCast("skill_a"),
            $"remaining={book.GetSkillCooldownRemaining("skill_a"):0.000}");

        book.Tick(0.01f);                      // t=1.40，恰好结束
        Check("冷却结束可再次施放", !book.IsCoolingDown("skill_a") && book.TryCast("skill_a"),
            $"now={book.Now:0.00}");

        // ---------- 3) CastBestSkill：A 可用时选 A，跑完返回 Success ----------
        var book2 = NewBook(out var host2);
        var agent2 = new SkillAgent(book2);
        var runner2 = new BtRunner(BestSkillJson("skill_a", "skill_b"), agent2);

        book2.Tick(0.1f);
        var st1 = runner2.Tick(0.1f);
        Check("CastBestSkill 首选 A", st1 == BtStatus.Running && agent2.Casts.Count == 1 && agent2.Casts[0] == "skill_a",
            $"status={st1} casts={string.Join(",", agent2.Casts)}");

        book2.Tick(0.4f);                      // A 结束（t=0.5，A 冷却到 1.4）
        var st2 = runner2.Tick(0.1f);
        Check("技能结束后节点返回 Success", st2 == BtStatus.Success && !agent2.IsSkillRunning, $"status={st2}");

        // ---------- 4) A 冷却中 → 跳过并回退到 B ----------
        book2.Tick(0.1f);                      // t=0.6，A 还差 0.8s
        var st3 = runner2.Tick(0.1f);
        Check("CastBestSkill 跳过冷却中的 A 选 B",
            st3 == BtStatus.Running && agent2.Casts.Count == 2 && agent2.Casts[1] == "skill_b",
            $"status={st3} casts={string.Join(",", agent2.Casts)}");
        Check("回退日志说明 A 在冷却",
            agent2.Logs.Exists(x => x.Contains("skill_a") && x.Contains("冷却中")),
            string.Join(" | ", agent2.Logs));
        Check("A 冷却不受 B 施放影响", book2.IsCoolingDown("skill_a") && Math.Abs(book2.GetSkillCooldownRemaining("skill_a") - 0.9f) < 1e-3,
            $"remaining={book2.GetSkillCooldownRemaining("skill_a"):0.000}");

        // ---------- 5) 全部冷却 → Failure ----------
        var book3 = NewBook(out var host3);
        book3.TryCast("skill_a"); book3.Tick(0.4f);       // A 冷却到 1.4
        book3.TryCast("skill_c"); book3.Tick(0.4f);       // C 冷却到 5.8；t=0.8
        var agent3 = new SkillAgent(book3);
        var runner3 = new BtRunner(BestSkillJson("skill_a", "skill_c"), agent3);

        book3.Tick(0.1f);                                  // t=0.9，两个都在冷却
        var stAllCooling = runner3.Tick(0.1f);
        Check("全部冷却时返回 Failure", stAllCooling == BtStatus.Failure && agent3.Casts.Count == 0,
            $"status={stAllCooling}");
        Check("Failure 日志列出两个冷却原因",
            agent3.Logs.FindAll(x => x.Contains("冷却中")).Count == 2,
            string.Join(" | ", agent3.Logs));

        // ---------- 6) 打断后冷却照常计时（从打断时刻起算） ----------
        var book4 = NewBook(out var host4);
        book4.TryCast("skill_a");
        book4.Tick(0.2f);                                  // 前摇中途
        book4.Interrupt();
        Check("打断也进入冷却", !book4.IsRunning && book4.IsCoolingDown("skill_a"),
            $"remaining={book4.GetSkillCooldownRemaining("skill_a"):0.000}");
        Check("打断时刻作为冷却起点", Math.Abs(book4.LastCastEnd("skill_a") - 0.2f) < 1e-3,
            $"end={book4.LastCastEnd("skill_a"):0.000}");
        Check("打断后冷却期仍拒绝", !book4.TryCast("skill_a"));

        book4.Tick(0.5f);                                  // t=0.7
        Check("打断后 0.7s 仍在冷却", book4.IsCoolingDown("skill_a"));
        book4.Tick(0.5f);                                  // t=1.2 = 0.2 + 1.0
        Check("打断后冷却按打断时刻到期", !book4.IsCoolingDown("skill_a") && book4.TryCast("skill_a"),
            $"now={book4.Now:0.00}");

        // ---------- 7) 重复施放不重复扣冷却 ----------
        var book5 = NewBook(out var host5);
        book5.TryCast("skill_a");
        book5.Tick(0.4f);                                  // 收招，剩余 1.0
        var before = book5.GetSkillCooldownRemaining("skill_a");
        for (var i = 0; i < 3; i++) book5.TryCast("skill_a");
        var after = book5.GetSkillCooldownRemaining("skill_a");
        Check("冷却中重复尝试不延长冷却",
            Math.Abs(before - after) < 1e-3 && Math.Abs(after - 1.0f) < 1e-3,
            $"before={before:0.000} after={after:0.000}");

        book5.Tick(1.0f);
        Check("冷却结束后只成功施放一次", book5.TryCast("skill_a"));
        Check("第二次施放不叠加冷却（仍为 1.0s）", book5.TryCast("skill_a") == false
            && Math.Abs(book5.GetSkillCooldownRemaining("skill_a")) < 1e-3,
            "正在施放时不应记冷却");

        book5.Tick(0.4f);                                  // 第二次收招
        Check("第二次施放后冷却仍是一份", Math.Abs(book5.GetSkillCooldownRemaining("skill_a") - 1.0f) < 1e-3,
            $"remaining={book5.GetSkillCooldownRemaining("skill_a"):0.000}");

        // ---------- 8) 无冷却技能可以立刻连发 ----------
        Check("无冷却技能完成后立即可再放", book5.TryCast("skill_b") && book5.TryCast("skill_b") == false);
        book5.Tick(0.6f);
        Check("无冷却技能再次可放", book5.TryCast("skill_b"));

        // ---------- 9) 未知技能与全部不可用 ----------
        var book6 = NewBook(out var host6);
        var agent6 = new SkillAgent(book6);
        var runner6 = new BtRunner(BestSkillJson("ghost", "skill_b"), agent6);
        book6.Tick(0.1f);
        var stGhost = runner6.Tick(0.1f);
        Check("未配置技能被跳过", stGhost == BtStatus.Running && agent6.Casts.Count == 1 && agent6.Casts[0] == "skill_b",
            $"status={stGhost}");
        Check("跳过未配置技能的日志",
            agent6.Logs.Exists(x => x.Contains("ghost") && x.Contains("未配置")),
            string.Join(" | ", agent6.Logs));

        var runner7 = new BtRunner(BestSkillJson("ghost"), new SkillAgent(book6));
        Check("全部不可用返回 Failure", runner7.Tick(0.1f) == BtStatus.Failure);

        // ---------- 10) 单技能节点也能感知冷却 ----------
        var book8 = NewBook(out var host8);
        var agent8 = new SkillAgent(book8);
        var runner8 = new BtRunner(@"{""type"":""CastSkill"",""args"":{""skill"":""skill_a""}}", agent8);
        book8.Tick(0.1f);
        runner8.Tick(0.1f);                                // 施放 A
        book8.Tick(0.4f);                                  // A 收招，进冷却
        runner8.Tick(0.1f);                                // 上报 Success
        book8.Tick(0.1f);
        var stCast = runner8.Tick(0.1f);
        Check("CastSkill 冷却期内返回 Failure", stCast == BtStatus.Failure && book8.IsCoolingDown("skill_a"),
            $"status={stCast}");

        // ---------- 11) 参数校验 ----------
        threw = false;
        try { new BtRunner(@"{""type"":""CastBestSkill"",""args"":{""skills"":[]}}", new SkillAgent(book8)); }
        catch (FormatException) { threw = true; }
        Check("空 skills 数组报错", threw);

        threw = false;
        try { new BtRunner(@"{""type"":""CastBestSkill"",""args"":{}}", new SkillAgent(book8)); }
        catch (FormatException) { threw = true; }
        Check("缺少 skills 报错", threw);

        Console.WriteLine(_fail == 0 ? "ALL PASS" : _fail + " FAILED");
        return _fail == 0 ? 0 : 1;
    }
}
