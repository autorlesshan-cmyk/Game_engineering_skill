using System;
using DSH.BT.Net;

/// <summary>
/// 生成 evidence/multiplayer_*.log 的证据探针。
/// 不参与 scripts/run_tests.py 的编译（否则会和测试的 Main 冲突），
/// 手动编译方式见 docs/multiplayer.md「如何复现证据」：
///
///   MONO="$(python3 scripts/unity_env.py --mono)"
///   "$MONO/mcs" -out:/tmp/net_probe.exe runtime/*.cs runtime/Net/*.cs scripts/NetProbe.cs
///   "$MONO/mono" /tmp/net_probe.exe determinism > evidence/multiplayer_determinism.log
///   "$MONO/mono" /tmp/net_probe.exe chaos       > evidence/multiplayer_chaos.log
///
/// 输出全部是进程内确定性仿真的数字（无 Unity、无网络栈、无 wall clock）。
/// </summary>
public static class NetProbe
{
    public static int Main(string[] args)
    {
        var mode = args.Length > 0 ? args[0] : "determinism";
        Console.WriteLine("== 多人同步证据探针（进程内确定性仿真） ==");
        Console.WriteLine("mode=" + mode
                          + " tickRate=" + NetConfig.TickRate
                          + " protocolVersion=" + NetConfig.ProtocolVersion
                          + " moveStepMm=" + NetConfig.MoveStepMm);
        Console.WriteLine();

        if (mode == "chaos") RunChaos();
        else if (mode == "determinism") Console.Write(DeterminismProbe.Report());
        else
        {
            Console.Error.WriteLine("未知模式：" + mode + "（可选 determinism | chaos）");
            return 2;
        }

        Console.WriteLine();
        Console.WriteLine("PROBE OK mode=" + mode);
        return 0;
    }

    static void RunChaos()
    {
        var r = DeterminismProbe.Run(2, 300, 11, true, 99L);
        Console.WriteLine("故障注入：20% 丢包 + 20% 乱序（种子 99），先跑 300 tick 再关闭故障 Settle");
        Console.WriteLine("丢包=" + r.FaultsDropped + " 乱序=" + r.FaultsReordered);
        Console.WriteLine("服务端 tick=" + r.Ticks + " 终态哈希=" + r.ServerHash);
        Console.WriteLine("客户端快照哈希=" + string.Join(",", r.ClientHashes.ToArray()));
        Console.WriteLine("全部客户端收敛=" + r.AllClientsConverged);
        Console.WriteLine("伤害事件=" + r.DamageEvents + " 服务端伤害总量=" + r.TotalDamage
                          + " 未确认伤害=" + r.UnconfirmedDamage);
        Console.WriteLine("施放：接受=" + r.AcceptedCasts + " 拒绝=" + r.RejectedCasts
                          + " 打断=" + r.Interrupts + " 协议错误=" + r.ProtocolErrors
                          + " 加入客户端=" + r.JoinedClients);
    }
}
