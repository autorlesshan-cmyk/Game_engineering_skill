using System;
using System.Collections.Generic;

namespace DSH.BT.Net
{
    /// <summary>
    /// 同步层的全局常量。固定 tick 是确定性仿真的一部分，刻意不做成可配置项：
    /// 改 tick 率必须重新换算技能时长/冷却（见 docs/multiplayer.md「固定 tick」）。
    /// </summary>
    public static class NetConfig
    {
        /// <summary>固定 tick 率。所有时长（技能/冷却/硬直）都先换算成整数 tick 再参与仿真。</summary>
        public const int TickRate = 30;

        /// <summary>服务端在传输层里的端点 id；客户端 id 用 0..N-1，服务端用 -1。</summary>
        public const int ServerEndpoint = -1;

        /// <summary>协议版本。解码时校验，不匹配直接拒绝（不做版本协商）。</summary>
        public const int ProtocolVersion = 1;

        /// <summary>每个 tick 的位移毫米数（100mm × 30Hz = 3m/s）。位置全程用整数毫米，避免浮点误差。</summary>
        public const int MoveStepMm = 100;

        /// <summary>单轴移动方向取值范围 [-1, 1]（八方向量化，斜向不归一化，见文档）。</summary>
        public const int MaxMoveDir = 1;

        /// <summary>客户端本地未确认输入历史的上限（tick 数），超出丢弃最旧的。</summary>
        public const int ClientHistoryLimit = 240;

        /// <summary>单条施放请求最多重传次数；超过后客户端放弃并记一次超时。</summary>
        public const int MaxCastResends = 240;

        /// <summary>服务端为每客户端保留的施放响应缓存上限（按 seq 去重/重发用）。</summary>
        public const int MaxCachedCastResponses = 512;
    }

    /// <summary>传输层投递的一帧。Source / Destination 用于在总线里路由。</summary>
    public struct TransportPacket
    {
        public int Source;
        public int Destination;
        public byte[] Payload;

        public TransportPacket(int source, int destination, byte[] payload)
        {
            Source = source;
            Destination = destination;
            Payload = payload;
        }
    }

    /// <summary>
    /// 传输层最小接口：一条能发字节、能收字节的通道。
    ///
    /// 契约（基座实现 InMemoryTransportBus 保证）：
    /// - Send 的目标存在且已连接时，字节最终会被投递；
    /// - 同一对 (Source → Destination) 内保持发送顺序（FIFO）。
    ///
    /// 但同步协议**不依赖**这个契约：tests/MultiplayerSelfTest.cs 的乱序/丢包场景会故意破坏它，
    /// 靠 seq/ack/重传/快照幂等自行收敛（见 docs/multiplayer.md）。
    /// Unity 适配只要实现这两个方法即可（可靠有序的 channel 优先，见文档「Unity 适配骨架」）。
    /// </summary>
    public interface ITransport
    {
        /// <summary>发一段字节给 destination 端点。目标不存在/已断开时静默丢弃（不抛异常）。</summary>
        void Send(int destination, byte[] payload);

        /// <summary>取下一帧；没有则返回 false。一次调用最多取一帧（便于每 tick 限量处理）。</summary>
        bool Poll(out TransportPacket packet);
    }

    /// <summary>
    /// 自带的确定性伪随机数（xorshift64*）。不用 System.Random：
    /// 不同 Mono/.NET 版本的实现不保证一致，会污染「相同输入 → 相同状态」。
    /// </summary>
    public sealed class DeterministicRng
    {
        ulong _state;

        public DeterministicRng(long seed)
        {
            unchecked
            {
                _state = (ulong)seed;
                if (_state == 0UL) _state = 0x9E3779B97F4A7C15UL;
            }
        }

        public ulong NextULong()
        {
            unchecked
            {
                var x = _state;
                x ^= x >> 12;
                x ^= x << 25;
                x ^= x >> 27;
                _state = x;
                return x * 2685821657736338717UL;
            }
        }

        /// <summary>[0, maxExclusive) 的整数；maxExclusive≤0 返回 0。</summary>
        public int Next(int maxExclusive)
        {
            if (maxExclusive <= 0) return 0;
            return (int)(NextULong() % (ulong)maxExclusive);
        }
    }

    /// <summary>
    /// 故障注入模型：只在自测里用，故意违反「可靠有序」来验证协议。
    /// 影响总线上的**所有**帧（含快照/响应），保证测试真的在丢关键包。
    /// </summary>
    public sealed class TransportFaults
    {
        public bool Enabled;
        /// <summary>丢包率 0-100。</summary>
        public int DropPercent;
        /// <summary>乱序率 0-100（命中后延迟 ReorderMinPolls..ReorderMaxPolls 次 Poll 再投递）。</summary>
        public int ReorderPercent;
        public int ReorderMinPolls = 2;
        public int ReorderMaxPolls = 5;

        public int Dropped;
        public int Reordered;

        readonly long _seed;
        DeterministicRng _rng;

        public TransportFaults(long seed = 1L)
        {
            _seed = seed;
            _rng = new DeterministicRng(seed);
        }

        public void Reset()
        {
            Dropped = 0;
            Reordered = 0;
            _rng = new DeterministicRng(_seed);
        }

        /// <summary>返回 true 表示这一帧要丢。</summary>
        internal bool ShouldDrop()
        {
            if (!Enabled || DropPercent <= 0) return false;
            if (_rng.Next(100) >= DropPercent) return false;
            Dropped++;
            return true;
        }

        /// <summary>返回 0 表示不重排；否则返回延迟的轮询次数。</summary>
        internal int ReorderDelay()
        {
            if (!Enabled || ReorderPercent <= 0) return 0;
            if (_rng.Next(100) >= ReorderPercent) return 0;
            var span = ReorderMaxPolls - ReorderMinPolls;
            var delay = ReorderMinPolls + (span > 0 ? _rng.Next(span + 1) : 0);
            Reordered++;
            return delay;
        }
    }

    /// <summary>
    /// 进程内传输总线：可靠、有序、零依赖，用于自测与本地回放。
    /// 每个端点 id 一条 FIFO；故障注入打开时按 TransportFaults 丢帧/延迟。
    /// </summary>
    public sealed class InMemoryTransportBus
    {
        sealed class Endpoint
        {
            public int Id;
            public bool Connected = true;
            public readonly Queue<TransportPacket> Inbox = new Queue<TransportPacket>();
        }

        sealed class DelayedFrame
        {
            public int Destination;
            public int DelayPolls;
            public TransportPacket Packet;
            public int DeliverAtPoll = -1;
        }

        readonly Dictionary<int, Endpoint> _endpoints = new Dictionary<int, Endpoint>();
        readonly List<DelayedFrame> _delayed = new List<DelayedFrame>();

        public readonly TransportFaults Faults;

        public int TotalSent;
        public int TotalDelivered;
        public int Undeliverable;

        int _pollRound;

        public InMemoryTransportBus() : this(new TransportFaults()) { }

        public InMemoryTransportBus(TransportFaults faults)
        {
            Faults = faults ?? new TransportFaults();
        }

        public int TotalDropped { get { return Faults.Dropped; } }
        public int TotalReordered { get { return Faults.Reordered; } }

        public ITransport CreateEndpoint(int endpointId)
        {
            var ep = new Endpoint { Id = endpointId, Connected = true };
            _endpoints[endpointId] = ep;
            return new EndpointTransport(this, ep);
        }

        /// <summary>断开端点：之后的发送记 Undeliverable，端点 Poll 拿不到新帧；重连用 Reconnect。</summary>
        public void Disconnect(int endpointId)
        {
            if (!_endpoints.TryGetValue(endpointId, out var ep)) return;
            ep.Connected = false;
            ep.Inbox.Clear();
        }

        /// <summary>重连：返回一个全新的端点对象（旧端点不连通，等价于换了 socket）。</summary>
        public ITransport Reconnect(int endpointId)
        {
            return CreateEndpoint(endpointId);
        }

        public bool IsConnected(int endpointId)
        {
            if (!_endpoints.TryGetValue(endpointId, out var ep)) return false;
            return ep.Connected;
        }

        /// <summary>该端点当前排队的帧数（含延迟中的帧），用于测试和排障。</summary>
        public int PendingCount(int endpointId)
        {
            var count = 0;
            if (_endpoints.TryGetValue(endpointId, out var ep)) count += ep.Inbox.Count;
            for (var i = 0; i < _delayed.Count; i++)
                if (_delayed[i].Destination == endpointId) count++;
            return count;
        }

        internal void SendTo(int source, int destination, byte[] payload)
        {
            TotalSent++;
            var delay = Faults.ReorderDelay();
            if (delay > 0)
            {
                _delayed.Add(new DelayedFrame
                {
                    Destination = destination,
                    DelayPolls = delay,
                    Packet = new TransportPacket(source, destination, payload),
                });
                return;
            }
            Deliver(destination, new TransportPacket(source, destination, payload));
        }

        void Deliver(int destination, TransportPacket packet)
        {
            if (!_endpoints.TryGetValue(destination, out var ep) || !ep.Connected)
            {
                Undeliverable++;
                return;
            }
            ep.Inbox.Enqueue(packet);
        }

        internal bool TryPoll(int endpointId, out TransportPacket packet)
        {
            _pollRound++;

            for (var i = 0; i < _delayed.Count && _delayed.Count > 0; i++)
            {
                var d = _delayed[i];
                if (d.Destination != endpointId) continue;
                if (d.DeliverAtPoll < 0) d.DeliverAtPoll = _pollRound + d.DelayPolls;
                if (d.DeliverAtPoll > _pollRound) continue;
                _delayed.RemoveAt(i);
                if (!_endpoints.TryGetValue(endpointId, out var delayedEp) || !delayedEp.Connected)
                {
                    Undeliverable++;
                    packet = default(TransportPacket);
                    return false;
                }
                delayedEp.Inbox.Enqueue(d.Packet);
                break;
            }

            if (!_endpoints.TryGetValue(endpointId, out var endpoint) || !endpoint.Connected)
            {
                packet = default(TransportPacket);
                return false;
            }
            if (endpoint.Inbox.Count == 0)
            {
                packet = default(TransportPacket);
                return false;
            }
            packet = endpoint.Inbox.Dequeue();
            TotalDelivered++;
            return true;
        }

        sealed class EndpointTransport : ITransport
        {
            readonly InMemoryTransportBus _bus;
            readonly Endpoint _endpoint;

            public EndpointTransport(InMemoryTransportBus bus, Endpoint endpoint)
            {
                _bus = bus;
                _endpoint = endpoint;
            }

            public void Send(int destination, byte[] payload)
            {
                if (payload == null) throw new ArgumentNullException(nameof(payload));
                if (!_endpoint.Connected) return;
                if (_bus.Faults.ShouldDrop()) return;
                _bus.SendTo(_endpoint.Id, destination, payload);
            }

            public bool Poll(out TransportPacket packet)
            {
                return _bus.TryPoll(_endpoint.Id, out packet);
            }
        }
    }
}
