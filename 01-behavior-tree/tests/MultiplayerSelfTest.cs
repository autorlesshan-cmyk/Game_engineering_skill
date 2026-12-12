using System;
using System.Collections.Generic;
using System.Text;
using DSH.BT.Net;

/// <summary>
/// 多人同步自测（引擎无关）：协议编解码、服务端权威裁决、客户端预测/回滚、
/// 乱序丢包收敛、打断同步、确定性仿真、掉线重连。
///
/// 不依赖 Unity / 不依赖网络栈：服务端与客户端都跑在进程内，传输层是内存总线；
/// 丢包/乱序由 TransportFaults 注入（种子固定，可复现）。
/// 覆盖场景与 docs/multiplayer.md「验收场景」一一对应。
/// </summary>
public static class MultiplayerSelfTest
{
    static int _fail;
    static int _pass;

    const int Dummy = DeterministicBench.DummyEntityId;

    static void Check(string name, bool ok, string detail = "")
    {
        if (ok) _pass++; else _fail++;
        Console.WriteLine($"[{(ok ? "PASS" : "FAIL")}] {name} {detail}");
    }

    static T DecodeAs<T>(NetMessage sent) where T : NetMessage
    {
        var back = NetCodec.Decode(NetCodec.Encode(sent));
        return back as T;
    }

    static NetMessage EncodeDecode(NetMessage sent)
    {
        return NetCodec.Decode(NetCodec.Encode(sent));
    }

    static bool ThrowsProtocol(Action action)
    {
        try { action(); return false; }
        catch (NetProtocolException) { return true; }
    }

    static string HashList(List<string> hashes)
    {
        return string.Join(",", hashes.ToArray());
    }

    public static int Main()
    {
        Console.WriteLine("== 多人同步自测（服务端权威 + 预测回滚 + 确定性） ==");
        SectionSerialization();
        SectionSkillSpec();
        Scenario1_SimultaneousHits();
        Scenario2_CooldownRejectRollback();
        Scenario3_LossReorderConvergence();
        Scenario4_InterruptSync();
        Scenario5_Determinism();
        Scenario6_DisconnectReconnect();

        Console.WriteLine();
        Console.WriteLine(_fail == 0 ? "ALL PASS" : _fail + " FAILED");
        return _fail == 0 ? 0 : 1;
    }

    // ---------------- 0) 协议编解码 ----------------

    static void SectionSerialization()
    {
        Console.WriteLine();
        Console.WriteLine("-- 协议编解码 --");

        var intent = DecodeAs<ClientIntentMsg>(new ClientIntentMsg
        {
            ClientId = 3, Seq = 42, Tick = 99, MoveX = -1, MoveY = 1,
        });
        Check("ClientIntent 往返",
            intent != null && intent.ClientId == 3 && intent.Seq == 42 && intent.Tick == 99
            && intent.MoveX == -1 && intent.MoveY == 1);

        var cast = DecodeAs<CastRequestMsg>(new CastRequestMsg
        {
            ClientId = 1, Seq = 7, Tick = 8, SkillId = "net_strike", TargetId = Dummy,
        });
        Check("CastRequest 往返",
            cast != null && cast.ClientId == 1 && cast.Seq == 7 && cast.Tick == 8
            && cast.SkillId == "net_strike" && cast.TargetId == Dummy);

        var accepted = DecodeAs<CastAcceptedMsg>(new CastAcceptedMsg
        {
            ClientId = 0, Seq = 5, SkillId = "net_heavy", StartTick = 10,
            HitTick = 40, TotalTicks = 51, CooldownTicks = 90,
        });
        Check("CastAccepted 往返",
            accepted != null && accepted.Seq == 5 && accepted.SkillId == "net_heavy"
            && accepted.StartTick == 10 && accepted.HitTick == 40
            && accepted.TotalTicks == 51 && accepted.CooldownTicks == 90);

        var rejected = DecodeAs<CastRejectedMsg>(new CastRejectedMsg
        {
            ClientId = 2, Seq = 6, SkillId = "net_strike", Tick = 20, Reason = CastRejectReason.Cooldown,
        });
        Check("CastRejected 往返（含原因）",
            rejected != null && rejected.Reason == CastRejectReason.Cooldown && rejected.Tick == 20);

        var damage = DecodeAs<DamageEventMsg>(new DamageEventMsg
        {
            EventId = 9, Tick = 30, SourceEntityId = 100, TargetEntityId = Dummy,
            Amount = 25, HpAfter = 75, SkillId = "net_strike",
        });
        Check("DamageEvent 往返",
            damage != null && damage.EventId == 9 && damage.Amount == 25
            && damage.HpAfter == 75 && damage.TargetEntityId == Dummy);

        var ack = DecodeAs<AckMsg>(new AckMsg { ClientId = 0, Seq = 12, ServerTick = 34 });
        Check("Ack 往返", ack != null && ack.Seq == 12 && ack.ServerTick == 34);

        var snapshot = new StateSnapshotMsg { Tick = 100, ServerSeq = 7 };
        var entity = new EntitySnapshotMsg
        {
            EntityId = 100, IsPlayer = true, ClientId = 0, X = 0, Y = 1500,
            Hp = 75, MaxHp = 100, Alive = true, StunUntilTick = 0,
            CastSkillId = "net_strike", CastStartTick = 50, CastHitTick = 62,
            LastProcessedSeq = 33,
        };
        entity.Cooldowns.Add(new SkillCooldownMsg("net_strike", 130));
        snapshot.Entities.Add(entity);
        var snapshotBack = DecodeAs<StateSnapshotMsg>(snapshot);
        Check("StateSnapshot 往返（含冷却/施放/seq）",
            snapshotBack != null && snapshotBack.Tick == 100 && snapshotBack.Entities.Count == 1
            && snapshotBack.Entities[0].Hp == 75 && snapshotBack.Entities[0].CastHitTick == 62
            && snapshotBack.Entities[0].CooldownEnd("net_strike") == 130
            && snapshotBack.Entities[0].LastProcessedSeq == 33);

        var joinAccepted = new JoinAcceptedMsg { ClientId = 1, EntityId = 101, Snapshot = snapshot };
        var joinBack = DecodeAs<JoinAcceptedMsg>(joinAccepted);
        Check("JoinRequest / JoinAccepted 往返（嵌套快照）",
            joinBack != null && joinBack.EntityId == 101
            && NetSnapshot.Equivalent(joinBack.Snapshot, snapshot));

        var playerLeft = DecodeAs<PlayerLeftMsg>(new PlayerLeftMsg { ClientId = 1, EntityId = 101, Tick = 66 });
        var playerJoined = DecodeAs<PlayerJoinedMsg>(new PlayerJoinedMsg { ClientId = 1, EntityId = 101, Tick = 67 });
        Check("PlayerJoined / PlayerLeft 往返",
            playerLeft != null && playerJoined != null
            && playerLeft.EntityId == 101 && playerJoined.Tick == 67);

        var stun = DecodeAs<StunEventMsg>(new StunEventMsg
        {
            Tick = 10, EntityId = 100, SourceEntityId = Dummy,
            DurationTicks = 15, StunUntilTick = 25, InterruptedCast = true,
        });
        var interrupted = DecodeAs<CastInterruptedMsg>(new CastInterruptedMsg
        {
            Tick = 10, EntityId = 100, SkillId = "net_heavy",
            CastStartTick = 8, InterruptTick = 10, CooldownEndTick = 100,
        });
        Check("StunEvent / CastInterrupted 往返",
            stun != null && interrupted != null && stun.InterruptedCast
            && interrupted.InterruptTick == 10 && interrupted.CooldownEndTick == 100);

        var confirm = DecodeAs<HitConfirmMsg>(new HitConfirmMsg { ClientId = 0, Seq = 9, DamageEventId = 4 });
        Check("HitConfirm 往返", confirm != null && confirm.DamageEventId == 4);

        var encoded = NetCodec.Encode(ack);
        var badMagic = new byte[encoded.Length];
        Array.Copy(encoded, badMagic, encoded.Length);
        badMagic[0] = (byte)'X';
        Check("magic 不符抛协议异常", ThrowsProtocol(() => NetCodec.Decode(badMagic)));

        var badType = new byte[encoded.Length];
        Array.Copy(encoded, badType, encoded.Length);
        badType[2] = 99;
        Check("未知消息类型抛协议异常", ThrowsProtocol(() => NetCodec.Decode(badType)));

        var truncated = new byte[encoded.Length - 1];
        Array.Copy(encoded, truncated, truncated.Length);
        Check("截断数据抛协议异常", ThrowsProtocol(() => NetCodec.Decode(truncated)));

        var trailing = new byte[encoded.Length + 1];
        Array.Copy(encoded, trailing, encoded.Length);
        Check("尾随字节抛协议异常", ThrowsProtocol(() => NetCodec.Decode(trailing)));

        var reversed = new StateSnapshotMsg { Tick = 100, ServerSeq = 1 };
        var e2 = entity.Copy();
        var e1 = entity.Copy();
        e1.EntityId = 99;
        reversed.Entities.Add(e2);
        reversed.Entities.Add(e1);
        var reversed2 = new StateSnapshotMsg { Tick = 100, ServerSeq = 1 };
        var e3 = entity.Copy();
        var e4 = entity.Copy();
        e4.EntityId = 99;
        reversed2.Entities.Add(e4);
        reversed2.Entities.Add(e3);
        Check("实体书写顺序不同但内容相同 → 规范化哈希一致",
            NetSnapshot.Hash(reversed) == NetSnapshot.Hash(reversed2));
        Check("同一快照两次哈希一致且为 16 位十六进制",
            NetSnapshot.Hash(snapshot) == NetSnapshot.Hash(snapshot)
            && NetSnapshot.Hex(NetSnapshot.Hash(snapshot)).Length == 16);
    }

    // ---------------- 0b) 技能规格换算 ----------------

    static void SectionSkillSpec()
    {
        Console.WriteLine();
        Console.WriteLine("-- 技能规格换算（运行时 JSON → 整数 tick） --");
        var specs = NetSkillLibrary.CreateSpecs();
        var strike = specs[0];
        var heavy = specs[1];
        var quick = specs[2];

        Check("net_strike：27 tick / 命中 12 / 冷却 60 / 伤害 25 / 射程 2500",
            strike.TotalTicks == 27 && strike.HitOffsetTicks == 12 && strike.CooldownTicks == 60
            && strike.Damage == 25 && strike.CastRangeMm == 2500 && strike.HitRangeMm == 2000,
            $"total={strike.TotalTicks} hit={strike.HitOffsetTicks} cd={strike.CooldownTicks}");

        Check("net_heavy：51 tick / 命中 30 / 冷却 90 / 伤害 40",
            heavy.TotalTicks == 51 && heavy.HitOffsetTicks == 30 && heavy.CooldownTicks == 90
            && heavy.Damage == 40,
            $"total={heavy.TotalTicks} hit={heavy.HitOffsetTicks}");

        Check("net_quick：15 tick / 命中 6 / 无冷却 / 伤害 10",
            quick.TotalTicks == 15 && quick.HitOffsetTicks == 6 && quick.CooldownTicks == 0
            && quick.Damage == 10);

        var fallback = NetSkillSpec.FromJson(@"{
          ""id"":""no_hitbox"",
          ""phases"":[{""name"":""a"",""duration"":1.0},{""name"":""b"",""duration"":1.0}]}");
        Check("无 hitbox 事件时按「判定在阶段 60%」回落（60 tick 总长的 36）",
            fallback.TotalTicks == 60 && fallback.HitOffsetTicks == 36,
            $"total={fallback.TotalTicks} hit={fallback.HitOffsetTicks}");
    }

    // ---------------- 1) 两客户端同时打同一目标 ----------------

    static void Scenario1_SimultaneousHits()
    {
        Console.WriteLine();
        Console.WriteLine("-- 场景 1：两客户端同时打同一目标（服务端裁决伤害总量） --");
        var bench = new DeterministicBench(2, 100);
        var c0 = bench.Client(0);
        var c1 = bench.Client(1);
        Check("[1] 两客户端加入", bench.JoinAll(), "joined=" + c0.Joined + "," + c1.Joined);
        bench.Step(2);

        Check("[1] 客户端 0 施放请求被本地预测受理", c0.RequestCast("net_strike", Dummy));
        Check("[1] 客户端 1 同时在同 tick 施放", c1.RequestCast("net_strike", Dummy));

        var predictionObserved = false;
        var maxHp = bench.Server.GetEntity(Dummy).Hp;
        for (var i = 0; i < 40; i++)
        {
            bench.StepAll();
            var authoritativeHp = c0.AuthoritativeEntity(Dummy) == null ? maxHp : c0.AuthoritativeEntity(Dummy).Hp;
            if (c0.DisplayHp(Dummy) < authoritativeHp) predictionObserved = true;
        }
        Check("[1] 客户端先本地表现（预测伤害早于权威快照确认）", predictionObserved,
            "display=" + c0.DisplayHp(Dummy));

        var damageEvents = bench.Server.DamageEvents();
        Check("[1] 服务端只结算两次命中（两家各一次，无重复）",
            damageEvents.Count == 2 && bench.Server.AcceptedCastCount == 2,
            "events=" + damageEvents.Count);
        Check("[1] 伤害总量 = 25×2、目标 100→50",
            bench.Server.TotalDamageApplied == 50 && bench.Server.GetEntity(Dummy).Hp == 50,
            "total=" + bench.Server.TotalDamageApplied + " hp=" + bench.Server.GetEntity(Dummy).Hp);

        // 等两名玩家冷却结束，再各打一次：100 血被四个 25 打死，验证死亡裁决与不双倍结算
        var waited = 0;
        while (waited < 240 &&
               (c0.HasActiveCast || c1.HasActiveCast
                || bench.Server.IsCoolingDown(bench.ClientEntityId(0), "net_strike")
                || bench.Server.IsCoolingDown(bench.ClientEntityId(1), "net_strike")))
        {
            bench.StepAll();
            waited++;
        }
        bench.Step(2);
        Check("[1] 冷却结束后两人可再次施放",
            c0.RequestCast("net_strike", Dummy) && c1.RequestCast("net_strike", Dummy));
        bench.Settle(30);

        damageEvents = bench.Server.DamageEvents();
        var eachSourceTwice = true;
        var sourceCounts = new Dictionary<int, int>();
        for (var i = 0; i < damageEvents.Count; i++)
        {
            var src = damageEvents[i].SourceEntityId;
            if (!sourceCounts.ContainsKey(src)) sourceCounts[src] = 0;
            sourceCounts[src]++;
            if (damageEvents[i].Amount != 25) eachSourceTwice = false;
        }
        foreach (var key in sourceCounts.Keys)
            if (sourceCounts[key] != 2) eachSourceTwice = false;

        Check("[1] 四段伤害各 25、每个施放者恰好两次（无双倍结算）",
            damageEvents.Count == 4 && eachSourceTwice && bench.Server.TotalDamageApplied == 100,
            "events=" + damageEvents.Count + " total=" + bench.Server.TotalDamageApplied);
        Check("[1] 目标死亡由服务端裁决：hp=0、alive=false",
            bench.Server.GetEntity(Dummy).Hp == 0 && !bench.Server.GetEntity(Dummy).Alive);
        Check("[1] 双方客户端显示血量一致且等于权威值",
            c0.DisplayHp(Dummy) == 0 && c1.DisplayHp(Dummy) == 0
            && c0.AuthoritativeEntity(Dummy).Hp == 0 && c1.AuthoritativeEntity(Dummy).Hp == 0);
        bench.Settle(10);
        Check("[1] 打完后客户端与服务端最终状态一致", bench.AllConverged(),
            bench.DescribeConvergence());
        Check("[1] 施放记录：接受 4 / 拒绝 0", bench.Server.AcceptedCastCount == 4 && bench.Server.RejectedCastCount == 0);
    }

    // ---------------- 2) 冷却越权 → 服务端拒绝 → 客户端回滚 ----------------

    static void Scenario2_CooldownRejectRollback()
    {
        Console.WriteLine();
        Console.WriteLine("-- 场景 2：冷却中施放 → CastRejected(cooldown) → 客户端回滚 --");
        var bench = new DeterministicBench(2, 100);
        var c0 = bench.Client(0);
        var c1 = bench.Client(1);
        bench.JoinAll();
        bench.Step(2);

        Check("[2] 第一次施放被本地预测受理", c0.RequestCast("net_strike", Dummy));
        bench.Step(40); // 第一次施放已结束（27 tick），冷却到 90 tick

        var rollbacksBefore = c0.RollbackCount;
        var localBefore = c0.LocalGateRejectCount;
        var fired = c0.RequestCast("net_strike", Dummy, true); // 客户端状态陈旧，乐观越权
        Check("[2] 冷却期内的越权请求确实发了出去（绕过本地门禁）", fired);
        bench.Step(3);

        Check("[2] 服务端拒绝原因 = Cooldown",
            c0.LastReject != null && c0.LastReject.Reason == CastRejectReason.Cooldown,
            c0.LastReject == null ? "no reject" : c0.LastReject.Reason.ToString());
        Check("[2] 客户端回滚了预测施放（未确认事件被撤销）",
            c0.CastRollbackCount >= 1 && c0.RollbackCount > rollbacksBefore,
            "castRollbacks=" + c0.CastRollbackCount);
        Check("[2] 回滚后没有挂起的施放预测", !c0.HasActiveCast);
        Check("[2] 服务端只接受首次、只拒绝一次",
            bench.Server.AcceptedCastCount == 1 && bench.Server.RejectedCastCount == 1,
            "accepted=" + bench.Server.AcceptedCastCount + " rejected=" + bench.Server.RejectedCastCount);

        bench.Settle(10);
        Check("[2] 被拒绝的施放没有造成任何伤害",
            bench.Server.TotalDamageApplied == 25 && bench.Server.GetEntity(Dummy).Hp == 75
            && bench.Server.TotalDamageEventCount == 1);
        Check("[2] 回滚后客户端显示血量回到权威值（75）",
            c0.DisplayHp(Dummy) == 75 && c1.DisplayHp(Dummy) == 75);

        var serverRejected = bench.Server.RejectedCastCount;
        var localQueueOk = c0.RequestCast("net_strike", Dummy); // 不绕过门禁
        bench.Step(2);
        Check("[2] 冷却中普通请求被本地门禁拦下，不再打扰服务端",
            !localQueueOk && c0.LocalGateRejectCount > localBefore
            && bench.Server.RejectedCastCount == serverRejected);

        bench.Settle(70); // 冷却结束后重试应成功
        var retry = c0.RequestCast("net_strike", Dummy);
        bench.Step(30);
        Check("[2] 冷却结束后重试被服务端接受",
            retry && bench.Server.AcceptedCastCount == 2 && bench.Server.RejectedCastCount == 1,
            "accepted=" + bench.Server.AcceptedCastCount);
        bench.Settle(10);
        Check("[2] 重试施放正常造成伤害",
            bench.Server.TotalDamageApplied == 50 && bench.Server.GetEntity(Dummy).Hp == 50);
    }

    // ---------------- 3) 乱序 / 丢包 → 收敛一致 ----------------

    static void Scenario3_LossReorderConvergence()
    {
        Console.WriteLine();
        Console.WriteLine("-- 场景 3：20% 丢包 + 20% 乱序 → 最终状态收敛一致 --");
        var bench = new DeterministicBench(2, 100000, true, 20261213L);
        var c0 = bench.Client(0);
        var c1 = bench.Client(1);
        Check("[3] 故障注入下仍能加入", bench.JoinAll(120), "joined=" + c0.Joined + "," + c1.Joined);

        for (var tick = 0; tick < 120; tick++)
        {
            var dir = (tick / 15) % 4;
            var mx = dir == 0 ? 1 : (dir == 2 ? -1 : 0);
            var my = dir == 1 ? 1 : (dir == 3 ? -1 : 0);
            for (var c = 0; c < bench.ClientCount; c++)
            {
                var client = bench.Client(c);
                client.SetMoveInput(mx, my);
                if ((tick + c * 5) % 15 != 0 || client.HasActiveCast) continue;
                if (client.LocalCooldownRemainingTicks("net_strike") > 0)
                    client.RequestCast("net_strike", Dummy, true); // 乱序/丢包下制造拒绝路径
                else
                    client.RequestCast((tick / 15) % 3 == 0 ? "net_quick" : "net_strike", Dummy);
            }
            bench.StepAll();
        }

        var dropped = bench.Bus.TotalDropped;
        var reordered = bench.Bus.TotalReordered;
        Check("[3] 故障注入确实发生了丢包与乱序", dropped > 0 && reordered > 0,
            "dropped=" + dropped + " reordered=" + reordered);

        bench.Settle(90);
        Check("[3] 丢包/乱序后所有客户端收敛到同一状态", bench.AllConverged(),
            bench.DescribeConvergence());
        Check("[3] 各客户端收到的伤害总量 = 服务端裁决总量（事件不丢账）",
            c0.ConfirmedDamageTotal == bench.Server.TotalDamageApplied
            && c1.ConfirmedDamageTotal == bench.Server.TotalDamageApplied,
            "c0=" + c0.ConfirmedDamageTotal + " c1=" + c1.ConfirmedDamageTotal
            + " server=" + bench.Server.TotalDamageApplied);
        Check("[3] 未确认伤害清零（重传 + HitConfirm 收敛）",
            bench.Server.UnconfirmedDamageCount() == 0,
            "unconfirmed=" + bench.Server.UnconfirmedDamageCount());
        Check("[3] 协议解码零错误（无脏数据）",
            bench.Server.ProtocolErrors == 0 && c0.ProtocolErrors == 0 && c1.ProtocolErrors == 0);
        Check("[3] 双方最终快照哈希一致",
            c0.LastSnapshotHashHex == c1.LastSnapshotHashHex
            && c0.LastSnapshotHashHex == NetSnapshot.Hex(bench.Server.StateHash()),
            c0.LastSnapshotHashHex);
        Check("[3] 双方最终位置/血量逐项一致",
            EntityEquals(c0.AuthoritativeEntity(Dummy), c1.AuthoritativeEntity(Dummy))
            && EntityEquals(c0.AuthoritativeEntity(bench.ClientEntityId(0)),
                            c1.AuthoritativeEntity(bench.ClientEntityId(0)))
            && EntityEquals(c0.AuthoritativeEntity(bench.ClientEntityId(1)),
                            c1.AuthoritativeEntity(bench.ClientEntityId(1))));
    }

    static bool EntityEquals(EntitySnapshotMsg a, EntitySnapshotMsg b)
    {
        if (a == null || b == null) return a == b;
        if (a.EntityId != b.EntityId || a.X != b.X || a.Y != b.Y || a.Hp != b.Hp || a.Alive != b.Alive) return false;
        if (a.CastSkillId != b.CastSkillId) return false;
        if (a.Cooldowns.Count != b.Cooldowns.Count) return false;
        for (var i = 0; i < a.Cooldowns.Count; i++)
            if (a.Cooldowns[i].SkillId != b.Cooldowns[i].SkillId
                || a.Cooldowns[i].EndTick != b.Cooldowns[i].EndTick) return false;
        return true;
    }

    // ---------------- 4) 打断同步 ----------------

    static void Scenario4_InterruptSync()
    {
        Console.WriteLine();
        Console.WriteLine("-- 场景 4：A 施放中被打断 → 所有客户端看到中断且冷却开始 --");
        var bench = new DeterministicBench(2, 100000);
        var c0 = bench.Client(0);
        var c1 = bench.Client(1);
        bench.JoinAll();
        bench.Step(2);

        Check("[4] A 开始吟唱 net_heavy（总 51 tick、命中在 30 tick）",
            c0.RequestCast("net_heavy", Dummy));
        bench.Step(2);
        var started = bench.Server.GetEntity(bench.ClientEntityId(0));
        Check("[4] 服务端已接受并进入施放状态",
            started.CastSkillId == "net_heavy",
            started.CastSkillId == null ? "null" : started.CastSkillId);

        // 服务端裁决：A 被硬直 15 tick（0.5s），此时还没到命中帧
        bench.Server.ApplyStun(bench.ClientEntityId(0), 15, Dummy);
        bench.Step(4);

        var interrupted = bench.Server.GetEntity(bench.ClientEntityId(0));
        Check("[4] 服务端清除施放状态", interrupted.CastSkillId == null);
        var interruptedEvent = c0.Interrupts.Count > 0 ? c0.Interrupts[0] : null;
        Check("[4] 客户端 A 收到 CastInterrupted", interruptedEvent != null,
            "interrupts=" + c0.Interrupts.Count);
        Check("[4] 客户端 B 也看到同一次打断（事件广播）",
            c1.Interrupts.Count == 1 && interruptedEvent != null
            && c1.Interrupts[0].EntityId == interruptedEvent.EntityId);
        Check("[4] 打断事件冷却结束 tick 两端一致，且服务端权威冷却从打断时刻起算",
            interruptedEvent != null
            && c1.Interrupts[0].CooldownEndTick == interruptedEvent.CooldownEndTick
            && bench.Server.CooldownEnd(bench.ClientEntityId(0), "net_heavy")
               == interruptedEvent.InterruptTick + 90,
            interruptedEvent == null ? "no event"
            : "interruptTick=" + interruptedEvent.InterruptTick + " cdEnd=" + interruptedEvent.CooldownEndTick);
        Check("[4] 被打断的施放没有造成伤害",
            bench.Server.TotalDamageEventCount == 0 && bench.Server.TotalDamageApplied == 0);
        Check("[4] 客户端 A 回滚了本地预测施放",
            c0.CastRollbackCount >= 1 && !c0.HasActiveCast,
            "castRollbacks=" + c0.CastRollbackCount);

        bench.Settle(20);
        Check("[4] 所有客户端看到 A 处于冷却（同一冷却结束 tick）",
            c0.AuthoritativeEntity(bench.ClientEntityId(0)).CooldownEnd("net_heavy") > c0.LastSnapshotTick
            && c0.AuthoritativeEntity(bench.ClientEntityId(0)).CooldownEnd("net_heavy")
               == c1.AuthoritativeEntity(bench.ClientEntityId(0)).CooldownEnd("net_heavy"));
        Check("[4] 打断后状态一致", bench.AllConverged(), bench.DescribeConvergence());

        // 硬直结束后、冷却结束前再施放：服务端拒绝 Cooldown
        bench.Step(20);
        var cooldownTry = c0.RequestCast("net_heavy", Dummy, true);
        bench.Step(4);
        Check("[4] 冷却中重试被服务端拒绝 Cooldown（打断也照常进冷却）",
            cooldownTry && c0.LastReject != null && c0.LastReject.Reason == CastRejectReason.Cooldown,
            c0.LastReject == null ? "no reject" : c0.LastReject.Reason.ToString());
        Check("[4] 拒绝后服务端仍保持冷却、无施放",
            bench.Server.GetEntity(bench.ClientEntityId(0)).CastSkillId == null
            && bench.Server.IsCoolingDown(bench.ClientEntityId(0), "net_heavy"));
        bench.Settle(10);
        Check("[4] 打断场景全程零伤害", bench.Server.TotalDamageApplied == 0);
    }

    // ---------------- 5) 确定性 ----------------

    static void Scenario5_Determinism()
    {
        Console.WriteLine();
        Console.WriteLine("-- 场景 5：确定性（同输入 → 同状态哈希；4 客户端 30 秒） --");
        var runA = DeterminismProbe.Run(2, 300, 7);
        var runB = DeterminismProbe.Run(2, 300, 7);

        Check("[5] 同输入序列跑两次：终态状态哈希相同",
            runA.ServerHash == runB.ServerHash, runA.ServerHash);
        Check("[5] 同输入序列跑两次：整条哈希轨迹一致",
            runA.TraceEquals(runB), "trace_len=" + runA.HashTrace.Count);
        Check("[5] 同输入序列跑两次：伤害/施放事件计数一致",
            runA.DamageEvents == runB.DamageEvents
            && runA.TotalDamage == runB.TotalDamage
            && runA.AcceptedCasts == runB.AcceptedCasts
            && runA.RejectedCasts == runB.RejectedCasts,
            "damageEvents=" + runA.DamageEvents + " accepted=" + runA.AcceptedCasts);
        Check("[5] 两次运行客户端都收敛到服务端",
            runA.AllClientsConverged && runB.AllClientsConverged);
        Check("[5] 两次运行的客户端快照哈希序列一致",
            HashList(runA.ClientHashes) == HashList(runB.ClientHashes),
            HashList(runA.ClientHashes));

        var runC = DeterminismProbe.Run(2, 300, 8);
        Check("[5] 换输入种子会得到不同终态哈希（说明不是假通过）",
            runC.ServerHash != runA.ServerHash,
            "seed8=" + runC.ServerHash);

        var big = DeterminismProbe.Run(4, 900, 42);
        Check("[5] 4 客户端 × 30 秒（900 tick）一次跑通",
            big.Ticks == 900 && big.JoinedClients == 4,
            "ticks=" + big.Ticks + " joined=" + big.JoinedClients);
        Check("[5] 4 客户端 30 秒后全部收敛到同一状态",
            big.AllClientsConverged,
            "clients=" + HashList(big.ClientHashes) + " server=" + big.ServerHash);
        Check("[5] 4 客户端确实发生了交战（事件/伤害非零）",
            big.AcceptedCasts > 0 && big.DamageEvents > 0 && big.TotalDamage > 0,
            "accepted=" + big.AcceptedCasts + " damageEvents=" + big.DamageEvents
            + " totalDamage=" + big.TotalDamage);
        Check("[5] 4 客户端仿真协议零错误", big.ProtocolErrors == 0);
    }

    // ---------------- 6) 掉线重连 ----------------

    static void Scenario6_DisconnectReconnect()
    {
        Console.WriteLine();
        Console.WriteLine("-- 场景 6：掉线移除 → 重连全量快照恢复一致 --");
        var bench = new DeterministicBench(2, 100000);
        var c0 = bench.Client(0);
        var c1 = bench.Client(1);
        bench.JoinAll();
        bench.Step(2);

        c1.RequestCast("net_strike", Dummy);
        bench.Step(40);
        bench.Settle(15);
        var damageBefore = bench.Server.TotalDamageApplied;
        Check("[6] 掉线前双方一致且已产生权威伤害",
            bench.AllConverged() && damageBefore == 25,
            "damage=" + damageBefore);

        bench.DisconnectClient(1);
        bench.Step(3);
        Check("[6] 服务端移除掉线客户端实体",
            bench.Server.JoinedClients.Count == 1
            && bench.Server.GetEntity(bench.ClientEntityId(1)) == null,
            "joined=" + bench.Server.JoinedClients.Count);
        Check("[6] 在线客户端收到 PlayerLeft",
            c0.PlayerLeaves.Count == 1 && c0.PlayerLeaves[0].ClientId == 1);
        bench.Settle(15);
        Check("[6] 在线客户端快照同步移除实体（实体数 2 → 1 名玩家 + NPC）",
            c0.LastSnapshot.Find(bench.ClientEntityId(1)) == null
            && c0.LastSnapshot.Find(bench.ClientEntityId(0)) != null);

        var reconnected = bench.ReconnectClient(1);
        var joinOk = bench.JoinAll(90);
        Check("[6] 重连客户端重新加入", joinOk && reconnected.Joined);
        bench.Settle(30);
        Check("[6] 重连后全量快照恢复：客户端哈希 = 服务端哈希",
            reconnected.LastSnapshotHash == bench.Server.StateHash()
            && reconnected.LastSnapshotTick == bench.Server.Tick,
            reconnected.LastSnapshotHashHex);
        Check("[6] 重连后三端视图一致", bench.AllConverged(), bench.DescribeConvergence());
        var reborn = bench.Server.GetEntity(bench.ClientEntityId(1));
        Check("[6] 重连实体满血、回到出生点",
            reborn != null && reborn.Hp == 100 && reborn.X == 1500 && reborn.Y == 0,
            reborn == null ? "null" : "hp=" + reborn.Hp + " pos=(" + reborn.X + "," + reborn.Y + ")");
        Check("[6] 在线客户端收到 PlayerJoined（重连广播）",
            c0.PlayerJoins.Count >= 1 && c0.PlayerJoins[c0.PlayerJoins.Count - 1].ClientId == 1);

        var castAfterReconnect = reconnected.RequestCast("net_quick", Dummy);
        bench.Settle(20);
        Check("[6] 重连后可继续正常施放并造成权威伤害",
            castAfterReconnect && bench.Server.TotalDamageApplied == damageBefore + 10,
            "damage=" + bench.Server.TotalDamageApplied);
        Check("[6] 重连战斗后仍全部收敛", bench.AllConverged());
    }
}
