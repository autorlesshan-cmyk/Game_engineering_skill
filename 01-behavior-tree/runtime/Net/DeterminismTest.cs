using System;
using System.Collections.Generic;
using System.Text;

namespace DSH.BT.Net
{
    /// <summary>
    /// 自测用的三套技能。JSON 与运行时技能格式完全一致（走 SkillParser 解析），
    /// 避免「测试用的技能规格」和「真实技能数据」出现两套语义。
    ///
    /// 换算结果（30Hz）：
    /// - net_strike：总 27 tick，命中 12 tick，冷却 60 tick，伤害 25，射程 2500mm
    /// - net_heavy：总 51 tick，命中 30 tick，冷却 90 tick，伤害 40，射程 2500mm
    /// - net_quick：总 15 tick，命中 6 tick，冷却 0，伤害 10，射程 2500mm
    /// </summary>
    public static class NetSkillLibrary
    {
        public const string StrikeJson = @"{
          ""id"":""net_strike"",""cooldown"":2.0,
          ""phases"":[
            {""name"":""前摇"",""duration"":0.4},
            {""name"":""判定"",""duration"":0.2,""events"":[
              {""type"":""hitbox"",""at"":0.0,""args"":{""radius"":2.0,""forwardOffset"":0.5,""damage"":25,""maxTargets"":1}}]},
            {""name"":""收招"",""duration"":0.3}
          ]}";

        public const string HeavyJson = @"{
          ""id"":""net_heavy"",""cooldown"":3.0,
          ""phases"":[
            {""name"":""前摇"",""duration"":1.0},
            {""name"":""判定"",""duration"":0.2,""events"":[
              {""type"":""hitbox"",""at"":0.0,""args"":{""radius"":2.0,""forwardOffset"":0.5,""damage"":40,""maxTargets"":1}}]},
            {""name"":""收招"",""duration"":0.5}
          ]}";

        public const string QuickJson = @"{
          ""id"":""net_quick"",
          ""phases"":[
            {""name"":""前摇"",""duration"":0.2},
            {""name"":""判定"",""duration"":0.1,""events"":[
              {""type"":""hitbox"",""at"":0.0,""args"":{""radius"":2.0,""forwardOffset"":0.5,""damage"":10,""maxTargets"":1}}]},
            {""name"":""收招"",""duration"":0.2}
          ]}";

        public static List<NetSkillSpec> CreateSpecs()
        {
            return new List<NetSkillSpec>
            {
                NetSkillSpec.FromJson(StrikeJson),
                NetSkillSpec.FromJson(HeavyJson),
                NetSkillSpec.FromJson(QuickJson),
            };
        }
    }

    /// <summary>
    /// 确定性仿真台：内存总线 + 权威服务端 + N 个客户端预测器，按固定顺序推进
    /// （先所有客户端 Step，再服务端 Step——模拟「客户端本 tick 发意图，服务端下一拍处理」）。
    /// 自测与确定性探针共用同一套装配，避免测试和探针各写一份。
    /// </summary>
    public sealed class DeterministicBench
    {
        public const int DummyEntityId = 1;
        public const int FirstPlayerEntityId = 100;

        static readonly int[] SpawnX = { 0, 1500, 0, -1500, 900, -900, 1200, -1200 };
        static readonly int[] SpawnY = { 1500, 0, -1500, 0, 900, -900, -1200, 1200 };

        public readonly InMemoryTransportBus Bus;
        public readonly AuthoritativeServer Server;
        public readonly List<ClientPredictor> Clients = new List<ClientPredictor>();
        readonly List<NetSkillSpec> _specs;
        readonly List<int> _clientIds = new List<int>();

        public DeterministicBench(int clientCount, int dummyHp = 100, bool faults = false, long faultSeed = 1L)
        {
            if (clientCount < 1 || clientCount > SpawnX.Length)
                throw new ArgumentException("客户端数必须在 1.." + SpawnX.Length);
            _specs = NetSkillLibrary.CreateSpecs();
            Bus = new InMemoryTransportBus(new TransportFaults(faultSeed));
            if (faults)
            {
                Bus.Faults.Enabled = true;
                Bus.Faults.DropPercent = 20;
                Bus.Faults.ReorderPercent = 20;
            }

            Server = new AuthoritativeServer(Bus.CreateEndpoint(NetConfig.ServerEndpoint), _specs);
            Server.AddNpcEntity(DummyEntityId, 0, 0, dummyHp);
            for (var i = 0; i < clientCount; i++)
            {
                var entityId = FirstPlayerEntityId + i;
                Server.AddPlayer(i, entityId, SpawnX[i], SpawnY[i]);
                var endpoint = Bus.CreateEndpoint(i);
                _clientIds.Add(i);
                Clients.Add(new ClientPredictor(i, entityId, endpoint, _specs));
            }
        }

        public List<NetSkillSpec> Skills { get { return _specs; } }
        public int ClientCount { get { return Clients.Count; } }

        public ClientPredictor Client(int index) { return Clients[index]; }
        public int ClientEntityId(int index) { return FirstPlayerEntityId + index; }

        /// <summary>推进一 tick：所有客户端先跑（收上一拍快照、发本拍意图），服务端后跑。</summary>
        public void StepAll()
        {
            for (var i = 0; i < Clients.Count; i++) Clients[i].Step();
            Server.Step();
        }

        public void Step(int ticks)
        {
            for (var i = 0; i < ticks; i++) StepAll();
        }

        /// <summary>等所有客户端加入（最多 maxSteps tick），返回是否全部加入。</summary>
        public bool JoinAll(int maxSteps = 60)
        {
            for (var i = 0; i < maxSteps; i++)
            {
                var allJoined = true;
                for (var c = 0; c < Clients.Count; c++)
                    if (!Clients[c].Joined) allJoined = false;
                if (allJoined) return true;
                StepAll();
            }
            return false;
        }

        /// <summary>关掉故障注入，再跑若干 tick 让重传/快照全部落定（测试收敛用）。</summary>
        public void Settle(int ticks)
        {
            Bus.Faults.Enabled = false;
            for (var i = 0; i < ticks; i++) StepAll();
            FlushFinalSnapshot();
        }

        /// <summary>服务端再走一拍，然后每个客户端收一拍——保证客户端持有服务端当前状态的最终快照。</summary>
        public void FlushFinalSnapshot()
        {
            Server.Step();
            for (var i = 0; i < Clients.Count; i++) Clients[i].Step();
        }

        /// <summary>掉线：传输端点断开 + 服务端移除实体（真实适配层在 socket 关闭时做同样的事）。</summary>
        public void DisconnectClient(int index)
        {
            var clientId = _clientIds[index];
            Bus.Disconnect(clientId);
            Server.DisconnectClient(clientId);
        }

        /// <summary>重连：新端点 + 新预测器（旧的连接对象不恢复），加入请求由新预测器自动发。</summary>
        public ClientPredictor ReconnectClient(int index)
        {
            var clientId = _clientIds[index];
            var entityId = FirstPlayerEntityId + index;
            var endpoint = Bus.Reconnect(clientId);
            var predictor = new ClientPredictor(clientId, entityId, endpoint, _specs);
            Clients[index] = predictor;
            return predictor;
        }

        /// <summary>所有客户端是否与服务端完全一致（快照 tick 与哈希都一致）。</summary>
        public bool AllConverged()
        {
            for (var i = 0; i < Clients.Count; i++)
            {
                var client = Clients[i];
                if (client.LastSnapshot == null) return false;
                if (client.LastSnapshotTick != Server.Tick) return false;
                if (client.LastSnapshotHash != Server.StateHash()) return false;
            }
            return true;
        }

        public string DescribeConvergence()
        {
            var sb = new StringBuilder();
            sb.Append("server=").Append(NetSnapshot.Hex(Server.StateHash())).Append("/t").Append(Server.Tick);
            for (var i = 0; i < Clients.Count; i++)
                sb.Append(" c").Append(Clients[i].ClientId).Append("=")
                  .Append(Clients[i].LastSnapshotHashHex).Append("/t").Append(Clients[i].LastSnapshotTick);
            return sb.ToString();
        }
    }

    /// <summary>确定性仿真的结果（哈希 + 事件计数 + 故障注入计数）。</summary>
    public sealed class DeterminismResult
    {
        public int Ticks;
        public int Clients;
        public long Seed;
        public bool Chaos;
        public string ServerHash;
        public List<string> ClientHashes = new List<string>();
        /// <summary>每 30 tick 采一次的服务端状态哈希，用来比较「整条轨迹」而不仅是终态。</summary>
        public List<string> HashTrace = new List<string>();
        public int DamageEvents;
        public int TotalDamage;
        public int AcceptedCasts;
        public int RejectedCasts;
        public int Interrupts;
        public int JoinedClients;
        public int UnconfirmedDamage;
        public int ProtocolErrors;
        public int FaultsDropped;
        public int FaultsReordered;
        public bool AllClientsConverged;

        public bool TraceEquals(DeterminismResult other)
        {
            if (other == null || HashTrace.Count != other.HashTrace.Count) return false;
            for (var i = 0; i < HashTrace.Count; i++)
                if (HashTrace[i] != other.HashTrace[i]) return false;
            return true;
        }
    }

    /// <summary>
    /// 确定性探针。同一份输入脚本 + 同一个种子跑两遍，整条哈希轨迹必须一致；
    /// 4 客户端 30 秒（900 tick）仿真必须一次跑通并让所有客户端收敛到服务端状态。
    /// </summary>
    public static class DeterminismProbe
    {
        static readonly string[] CastOrder = { "net_quick", "net_quick", "net_strike", "net_quick", "net_heavy" };

        /// <summary>
        /// 跑一份脚本化输入（固定 LCG 生成 + 固定节奏），返回终态哈希与整条轨迹。
        /// chaos=true 时打开 20% 丢包 + 20% 乱序，最后关掉故障并 Settle，用来验证收敛。
        /// </summary>
        public static DeterminismResult Run(int clientCount, int ticks, int seed, bool chaos = false, long chaosSeed = 1L)
        {
            var bench = new DeterministicBench(clientCount, 1000000, chaos, chaosSeed);
            if (!bench.JoinAll(120))
                throw new InvalidOperationException("客户端加入失败（clientCount=" + clientCount + "）");

            var trace = new List<string>();
            trace.Add(NetSnapshot.Hex(bench.Server.StateHash()));

            for (var tick = 0; tick < ticks; tick++)
            {
                for (var c = 0; c < bench.ClientCount; c++)
                {
                    var client = bench.Client(c);
                    // 移动节奏：每 10 tick 换一个方向（围绕出生点小幅绕圈），位置有界、常驻射程内
                    var phase = (tick / 10 + c + seed) % 4;
                    if (phase == 0) client.SetMoveInput(1, 0);
                    else if (phase == 1) client.SetMoveInput(0, 1);
                    else if (phase == 2) client.SetMoveInput(-1, 0);
                    else client.SetMoveInput(0, -1);

                    // 施放节奏：每 20 tick 每个客户端尝试一次，技能按固定顺序轮换；
                    // 冷却/射程/非法目标三种拒绝路径都会按种子确定性出现
                    if ((tick + c * 7 + seed) % 20 == 0)
                    {
                        var skillIndex = (tick / 20 + c + seed) % CastOrder.Length;
                        var skill = CastOrder[skillIndex];
                        var target = (tick + c + seed) % 10 == 0 ? -9999 : DeterministicBench.DummyEntityId;
                        if (!client.HasActiveCast && client.LocalCooldownRemainingTicks(skill) == 0)
                            client.RequestCast(skill, target);
                        else if (!client.HasActiveCast)
                            client.RequestCast(skill, target, true); // 故意乐观施放，制造服务端拒绝路径
                    }
                }

                bench.StepAll();
                if ((tick + 1) % 30 == 0) trace.Add(NetSnapshot.Hex(bench.Server.StateHash()));
            }

            bench.Settle(45);

            var result = new DeterminismResult
            {
                Ticks = ticks,
                Clients = clientCount,
                Seed = seed,
                Chaos = chaos,
                ServerHash = NetSnapshot.Hex(bench.Server.StateHash()),
                HashTrace = trace,
                DamageEvents = bench.Server.TotalDamageEventCount,
                TotalDamage = bench.Server.TotalDamageApplied,
                AcceptedCasts = bench.Server.AcceptedCastCount,
                RejectedCasts = bench.Server.RejectedCastCount,
                Interrupts = bench.Server.InterruptCount,
                JoinedClients = bench.Server.JoinedClients.Count,
                UnconfirmedDamage = bench.Server.UnconfirmedDamageCount(),
                ProtocolErrors = bench.Server.ProtocolErrors,
                FaultsDropped = bench.Bus.TotalDropped,
                FaultsReordered = bench.Bus.TotalReordered,
                AllClientsConverged = bench.AllConverged(),
            };
            for (var i = 0; i < bench.ClientCount; i++) result.ClientHashes.Add(bench.Client(i).LastSnapshotHashHex);
            return result;
        }

        /// <summary>
        /// 证据用报告：同输入跑两遍比哈希轨迹、4 客户端 30 秒、乱序丢包收敛。
        /// 测试里只取其中关键项断言；这个字符串直接写进 evidence/multiplayer_determinism.log。
        /// </summary>
        public static string Report()
        {
            var sb = new StringBuilder();
            sb.AppendLine("== 确定性探针 ==");
            var runA = Run(2, 300, 7);
            var runB = Run(2, 300, 7);
            sb.AppendLine("run A (2 clients, 300 ticks, seed=7):");
            AppendResult(sb, runA);
            sb.AppendLine("run B (2 clients, 300 ticks, seed=7):");
            AppendResult(sb, runB);
            sb.AppendLine("A/B 轨迹一致: " + (runA.TraceEquals(runB) && runA.ServerHash == runB.ServerHash));

            var runC = Run(2, 300, 8);
            sb.AppendLine("run C (同装配换输入种子 seed=8): " + runC.ServerHash + "（应与 A/B 不同：" + (runC.ServerHash != runA.ServerHash) + "）");

            var big = Run(4, 900, 42);
            sb.AppendLine("4 客户端 30 秒（900 tick, seed=42）:");
            AppendResult(sb, big);

            var chaos = Run(2, 300, 11, true, 99L);
            sb.AppendLine("乱序/丢包（2 clients, 300 ticks, 20% drop + 20% reorder, chaosSeed=99）:");
            AppendResult(sb, chaos);
            return sb.ToString();
        }

        static void AppendResult(StringBuilder sb, DeterminismResult r)
        {
            sb.AppendLine("  tick=" + r.Ticks + " clients=" + r.Clients + " seed=" + r.Seed
                          + " chaos=" + r.Chaos + " dropped=" + r.FaultsDropped + " reordered=" + r.FaultsReordered);
            sb.AppendLine("  serverHash=" + r.ServerHash);
            sb.AppendLine("  clientHashes=" + string.Join(",", r.ClientHashes.ToArray()));
            sb.AppendLine("  trace=" + string.Join(",", r.HashTrace.ToArray()));
            sb.AppendLine("  damageEvents=" + r.DamageEvents + " totalDamage=" + r.TotalDamage
                          + " acceptedCasts=" + r.AcceptedCasts + " rejectedCasts=" + r.RejectedCasts
                          + " interrupts=" + r.Interrupts);
            sb.AppendLine("  joined=" + r.JoinedClients + " unconfirmedDamage=" + r.UnconfirmedDamage
                          + " protocolErrors=" + r.ProtocolErrors
                          + " allClientsConverged=" + r.AllClientsConverged);
        }
    }
}
