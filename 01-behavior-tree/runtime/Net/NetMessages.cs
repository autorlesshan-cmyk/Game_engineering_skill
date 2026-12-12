using System;
using System.Collections.Generic;
using System.Text;

namespace DSH.BT.Net
{
    /// <summary>
    /// 同步协议的消息类型。id 是线上格式的一部分，**发布后不可改**（改协议要升 ProtocolVersion）。
    /// </summary>
    public enum NetMsgType : byte
    {
        None = 0,
        ClientIntent = 1,      // C→S：移动意图（每 tick 一条）
        CastRequest = 2,       // C→S：施放意图（带目标，失败要重传）
        CastAccepted = 3,      // S→C：服务端接受施放
        CastRejected = 4,      // S→C：服务端拒绝施放，附原因
        DamageEvent = 5,       // S→C：服务端裁决的伤害
        StateSnapshot = 6,     // S→C：全量权威快照（每 tick）
        Ack = 7,               // S→C：确认客户端已处理到的 seq
        JoinRequest = 8,       // C→S：加入 / 重连
        JoinAccepted = 9,      // S→C：加入成功 + 全量快照
        PlayerJoined = 10,     // S→C：有玩家加入
        PlayerLeft = 11,       // S→C：有玩家离开（掉线/被移除）
        StunEvent = 12,        // S→C：服务端硬直裁决
        CastInterrupted = 13,  // S→C：施放被打断（附冷却开始 tick）
        HitConfirm = 14,       // C→S：受击确认（对 DamageEvent 的 ack，仅记账）
    }

    /// <summary>施放被拒的原因。顺序固定，测试按它断言。</summary>
    public enum CastRejectReason : byte
    {
        UnknownSkill = 1,
        Dead = 2,
        NotJoined = 3,
        Stunned = 4,
        Busy = 5,
        Cooldown = 6,
        InvalidTarget = 7,
        Range = 8,
    }

    /// <summary>协议层错误：magic/版本不对、字段越界、数据截断、尾随字节。</summary>
    public sealed class NetProtocolException : Exception
    {
        public NetProtocolException(string message) : base(message) { }
    }

    /// <summary>小端写缓冲。没有用 BinaryWriter：不依赖实现细节，且行为完全可预期。</summary>
    public sealed class NetWriter
    {
        byte[] _buf = new byte[64];
        int _len;

        public int Length { get { return _len; } }
        public byte[] ToArray() { var r = new byte[_len]; Array.Copy(_buf, 0, r, 0, _len); return r; }

        void Ensure(int extra)
        {
            if (_len + extra <= _buf.Length) return;
            var cap = _buf.Length * 2;
            while (cap < _len + extra) cap *= 2;
            var nb = new byte[cap];
            Array.Copy(_buf, 0, nb, 0, _len);
            _buf = nb;
        }

        public void WriteByte(byte v) { Ensure(1); _buf[_len++] = v; }
        public void WriteSByte(sbyte v) { WriteByte(unchecked((byte)v)); }
        public void WriteBool(bool v) { WriteByte(v ? (byte)1 : (byte)0); }

        public void WriteUShort(ushort v)
        {
            Ensure(2);
            _buf[_len++] = (byte)(v & 0xFF);
            _buf[_len++] = (byte)((v >> 8) & 0xFF);
        }

        public void WriteInt(int v)
        {
            Ensure(4);
            _buf[_len++] = (byte)(v & 0xFF);
            _buf[_len++] = (byte)((v >> 8) & 0xFF);
            _buf[_len++] = (byte)((v >> 16) & 0xFF);
            _buf[_len++] = (byte)((v >> 24) & 0xFF);
        }

        public void WriteLong(long v)
        {
            WriteInt(unchecked((int)(v & 0xFFFFFFFFL)));
            WriteInt(unchecked((int)((v >> 32) & 0xFFFFFFFFL)));
        }

        public void WriteString(string s)
        {
            if (s == null) { WriteByte(0); return; }
            WriteByte(1);
            var bytes = Encoding.UTF8.GetBytes(s);
            if (bytes.Length > 65535) throw new ArgumentException("字符串过长：" + bytes.Length);
            WriteUShort((ushort)bytes.Length);
            Ensure(bytes.Length);
            Array.Copy(bytes, 0, _buf, _len, bytes.Length);
            _len += bytes.Length;
        }
    }

    /// <summary>小端读缓冲；所有越界/非法值都抛 NetProtocolException，不静默返回 0。</summary>
    public sealed class NetReader
    {
        readonly byte[] _buf;
        int _pos;

        public NetReader(byte[] buf)
        {
            _buf = buf ?? throw new ArgumentNullException(nameof(buf));
        }

        public int Position { get { return _pos; } }
        public int Remaining { get { return _buf.Length - _pos; } }

        void Need(int n)
        {
            if (_pos + n > _buf.Length)
                throw new NetProtocolException("数据截断：需要 " + n + " 字节，剩余 " + (_buf.Length - _pos));
        }

        public byte ReadByte() { Need(1); return _buf[_pos++]; }
        public sbyte ReadSByte() { return unchecked((sbyte)ReadByte()); }

        public bool ReadBool()
        {
            var b = ReadByte();
            if (b > 1) throw new NetProtocolException("非法 bool：" + b);
            return b == 1;
        }

        public ushort ReadUShort()
        {
            Need(2);
            var v = (ushort)(_buf[_pos] | (_buf[_pos + 1] << 8));
            _pos += 2;
            return v;
        }

        public int ReadInt()
        {
            Need(4);
            var v = _buf[_pos]
                    | (_buf[_pos + 1] << 8)
                    | (_buf[_pos + 2] << 16)
                    | (_buf[_pos + 3] << 24);
            _pos += 4;
            return v;
        }

        public long ReadLong()
        {
            var lo = (long)(uint)ReadInt();
            var hi = (long)(uint)ReadInt();
            return lo | (hi << 32);
        }

        public string ReadString()
        {
            if (!ReadBool()) return null;
            var len = ReadUShort();
            Need(len);
            var s = Encoding.UTF8.GetString(_buf, _pos, len);
            _pos += len;
            return s;
        }

        public void ExpectEnd()
        {
            if (_pos != _buf.Length)
                throw new NetProtocolException("尾随字节：" + (_buf.Length - _pos) + " 字节未消费");
        }
    }

    /// <summary>技能冷却状态（快照的一部分）。</summary>
    public sealed class SkillCooldownMsg
    {
        public string SkillId;
        public int EndTick;

        public SkillCooldownMsg() { }
        public SkillCooldownMsg(string skillId, int endTick) { SkillId = skillId; EndTick = endTick; }

        public SkillCooldownMsg Copy() { return new SkillCooldownMsg(SkillId, EndTick); }
    }

    /// <summary>
    /// 单个实体的权威状态快照。服务端每 tick 全量下发（v1 不做增量/压缩/兴趣管理）。
    /// 所有时间都是整数 tick；位置是整数毫米——确定性优先。
    /// </summary>
    public sealed class EntitySnapshotMsg
    {
        public int EntityId;
        public bool IsPlayer;
        public int ClientId = -1;
        public int X;
        public int Y;
        public int Hp;
        public int MaxHp;
        public bool Alive = true;
        public int StunUntilTick;
        public string CastSkillId;
        public int CastStartTick;
        public int CastHitTick;
        /// <summary>该实体（玩家）已处理的客户端请求 seq 上界；客户端用它做回滚重放的起点。</summary>
        public int LastProcessedSeq;
        public List<SkillCooldownMsg> Cooldowns = new List<SkillCooldownMsg>();

        public EntitySnapshotMsg Copy()
        {
            var e = new EntitySnapshotMsg
            {
                EntityId = EntityId,
                IsPlayer = IsPlayer,
                ClientId = ClientId,
                X = X,
                Y = Y,
                Hp = Hp,
                MaxHp = MaxHp,
                Alive = Alive,
                StunUntilTick = StunUntilTick,
                CastSkillId = CastSkillId,
                CastStartTick = CastStartTick,
                CastHitTick = CastHitTick,
                LastProcessedSeq = LastProcessedSeq,
            };
            for (var i = 0; i < Cooldowns.Count; i++) e.Cooldowns.Add(Cooldowns[i].Copy());
            return e;
        }

        /// <summary>取某技能的冷却结束 tick；没有记录返回 -1（表示“从未施放”，不是“已冷却”）。</summary>
        public int CooldownEnd(string skillId)
        {
            for (var i = 0; i < Cooldowns.Count; i++)
                if (Cooldowns[i].SkillId == skillId) return Cooldowns[i].EndTick;
            return -1;
        }
    }

    /// <summary>全量权威快照。ServerSeq 每次广播递增，客户端按 Tick 丢弃旧快照。</summary>
    public sealed class StateSnapshotMsg : NetMessage
    {
        public int Tick;
        public int ServerSeq;
        public List<EntitySnapshotMsg> Entities = new List<EntitySnapshotMsg>();

        public override NetMsgType Type { get { return NetMsgType.StateSnapshot; } }

        internal override void WriteBody(NetWriter w)
        {
            w.WriteInt(Tick);
            w.WriteInt(ServerSeq);
            w.WriteInt(Entities.Count);
            for (var i = 0; i < Entities.Count; i++)
            {
                var e = Entities[i];
                w.WriteInt(e.EntityId);
                w.WriteBool(e.IsPlayer);
                w.WriteInt(e.ClientId);
                w.WriteInt(e.X);
                w.WriteInt(e.Y);
                w.WriteInt(e.Hp);
                w.WriteInt(e.MaxHp);
                w.WriteBool(e.Alive);
                w.WriteInt(e.StunUntilTick);
                w.WriteString(e.CastSkillId);
                w.WriteInt(e.CastStartTick);
                w.WriteInt(e.CastHitTick);
                w.WriteInt(e.LastProcessedSeq);
                w.WriteInt(e.Cooldowns.Count);
                for (var c = 0; c < e.Cooldowns.Count; c++)
                {
                    w.WriteString(e.Cooldowns[c].SkillId);
                    w.WriteInt(e.Cooldowns[c].EndTick);
                }
            }
        }

        internal override void ReadBody(NetReader r)
        {
            Tick = r.ReadInt();
            ServerSeq = r.ReadInt();
            var count = r.ReadInt();
            if (count < 0 || count > 1024) throw new NetProtocolException("非法实体数：" + count);
            Entities = new List<EntitySnapshotMsg>(count);
            for (var i = 0; i < count; i++)
            {
                var e = new EntitySnapshotMsg
                {
                    EntityId = r.ReadInt(),
                    IsPlayer = r.ReadBool(),
                    ClientId = r.ReadInt(),
                    X = r.ReadInt(),
                    Y = r.ReadInt(),
                    Hp = r.ReadInt(),
                    MaxHp = r.ReadInt(),
                    Alive = r.ReadBool(),
                    StunUntilTick = r.ReadInt(),
                    CastSkillId = r.ReadString(),
                    CastStartTick = r.ReadInt(),
                    CastHitTick = r.ReadInt(),
                    LastProcessedSeq = r.ReadInt(),
                };
                var cdCount = r.ReadInt();
                if (cdCount < 0 || cdCount > 256) throw new NetProtocolException("非法冷却条数：" + cdCount);
                for (var c = 0; c < cdCount; c++)
                    e.Cooldowns.Add(new SkillCooldownMsg(r.ReadString(), r.ReadInt()));
                Entities.Add(e);
            }
        }

        public EntitySnapshotMsg Find(int entityId)
        {
            for (var i = 0; i < Entities.Count; i++)
                if (Entities[i].EntityId == entityId) return Entities[i];
            return null;
        }

        public StateSnapshotMsg Copy()
        {
            var s = new StateSnapshotMsg { Tick = Tick, ServerSeq = ServerSeq };
            for (var i = 0; i < Entities.Count; i++) s.Entities.Add(Entities[i].Copy());
            return s;
        }
    }

    /// <summary>所有消息的基类。</summary>
    public abstract class NetMessage
    {
        public abstract NetMsgType Type { get; }
        internal abstract void WriteBody(NetWriter w);
        internal abstract void ReadBody(NetReader r);
    }

    /// <summary>C→S：移动意图。每 tick 发一条，丢了不重传（下一 tick 会带新方向）。</summary>
    public sealed class ClientIntentMsg : NetMessage
    {
        public int ClientId;
        public int Seq;
        public int Tick;
        public sbyte MoveX;
        public sbyte MoveY;

        public override NetMsgType Type { get { return NetMsgType.ClientIntent; } }

        internal override void WriteBody(NetWriter w)
        {
            w.WriteInt(ClientId); w.WriteInt(Seq); w.WriteInt(Tick);
            w.WriteSByte(MoveX); w.WriteSByte(MoveY);
        }

        internal override void ReadBody(NetReader r)
        {
            ClientId = r.ReadInt(); Seq = r.ReadInt(); Tick = r.ReadInt();
            MoveX = r.ReadSByte(); MoveY = r.ReadSByte();
        }
    }

    /// <summary>C→S：施放意图。没收到 Accepted/Rejected 前客户端每个 tick 重传（seq 去重）。</summary>
    public sealed class CastRequestMsg : NetMessage
    {
        public int ClientId;
        public int Seq;
        public int Tick;
        public string SkillId;
        public int TargetId;

        public override NetMsgType Type { get { return NetMsgType.CastRequest; } }

        internal override void WriteBody(NetWriter w)
        {
            w.WriteInt(ClientId); w.WriteInt(Seq); w.WriteInt(Tick);
            w.WriteString(SkillId); w.WriteInt(TargetId);
        }

        internal override void ReadBody(NetReader r)
        {
            ClientId = r.ReadInt(); Seq = r.ReadInt(); Tick = r.ReadInt();
            SkillId = r.ReadString(); TargetId = r.ReadInt();
        }
    }

    /// <summary>S→C：服务端接受施放。HitTick 是服务端时间轴上的命中判定 tick。</summary>
    public sealed class CastAcceptedMsg : NetMessage
    {
        public int ClientId;
        public int Seq;
        public string SkillId;
        public int StartTick;
        public int HitTick;
        public int TotalTicks;
        public int CooldownTicks;

        public override NetMsgType Type { get { return NetMsgType.CastAccepted; } }

        internal override void WriteBody(NetWriter w)
        {
            w.WriteInt(ClientId); w.WriteInt(Seq); w.WriteString(SkillId);
            w.WriteInt(StartTick); w.WriteInt(HitTick); w.WriteInt(TotalTicks); w.WriteInt(CooldownTicks);
        }

        internal override void ReadBody(NetReader r)
        {
            ClientId = r.ReadInt(); Seq = r.ReadInt(); SkillId = r.ReadString();
            StartTick = r.ReadInt(); HitTick = r.ReadInt(); TotalTicks = r.ReadInt(); CooldownTicks = r.ReadInt();
        }
    }

    /// <summary>S→C：服务端拒绝施放。客户端收到后必须回滚对应的本地预测。</summary>
    public sealed class CastRejectedMsg : NetMessage
    {
        public int ClientId;
        public int Seq;
        public string SkillId;
        public int Tick;
        public CastRejectReason Reason;

        public override NetMsgType Type { get { return NetMsgType.CastRejected; } }

        internal override void WriteBody(NetWriter w)
        {
            w.WriteInt(ClientId); w.WriteInt(Seq); w.WriteString(SkillId);
            w.WriteInt(Tick); w.WriteByte((byte)Reason);
        }

        internal override void ReadBody(NetReader r)
        {
            ClientId = r.ReadInt(); Seq = r.ReadInt(); SkillId = r.ReadString();
            Tick = r.ReadInt();
            var reason = r.ReadByte();
            if (reason == 0 || reason > (byte)CastRejectReason.Range)
                throw new NetProtocolException("非法拒绝原因：" + reason);
            Reason = (CastRejectReason)reason;
        }
    }

    /// <summary>S→C：服务端裁决的一次伤害。EventId 单调递增，用于 HitConfirm 去重。</summary>
    public sealed class DamageEventMsg : NetMessage
    {
        public int EventId;
        public int Tick;
        public int SourceEntityId;
        public int TargetEntityId;
        public int Amount;
        public int HpAfter;
        public string SkillId;

        public override NetMsgType Type { get { return NetMsgType.DamageEvent; } }

        internal override void WriteBody(NetWriter w)
        {
            w.WriteInt(EventId); w.WriteInt(Tick); w.WriteInt(SourceEntityId); w.WriteInt(TargetEntityId);
            w.WriteInt(Amount); w.WriteInt(HpAfter); w.WriteString(SkillId);
        }

        internal override void ReadBody(NetReader r)
        {
            EventId = r.ReadInt(); Tick = r.ReadInt(); SourceEntityId = r.ReadInt(); TargetEntityId = r.ReadInt();
            Amount = r.ReadInt(); HpAfter = r.ReadInt(); SkillId = r.ReadString();
        }
    }

    /// <summary>S→C：确认客户端请求已处理到的 seq。客户端据此裁剪未确认输入历史。</summary>
    public sealed class AckMsg : NetMessage
    {
        public int ClientId;
        public int Seq;
        public int ServerTick;

        public override NetMsgType Type { get { return NetMsgType.Ack; } }

        internal override void WriteBody(NetWriter w)
        {
            w.WriteInt(ClientId); w.WriteInt(Seq); w.WriteInt(ServerTick);
        }

        internal override void ReadBody(NetReader r)
        {
            ClientId = r.ReadInt(); Seq = r.ReadInt(); ServerTick = r.ReadInt();
        }
    }

    /// <summary>C→S：加入 / 重连。LastSnapshotTick 只用于服务端日志（v1 一律发全量快照）。</summary>
    public sealed class JoinRequestMsg : NetMessage
    {
        public int ClientId;
        public int ProtocolVersion;
        public int LastSnapshotTick;

        public override NetMsgType Type { get { return NetMsgType.JoinRequest; } }

        internal override void WriteBody(NetWriter w)
        {
            w.WriteInt(ClientId); w.WriteInt(ProtocolVersion); w.WriteInt(LastSnapshotTick);
        }

        internal override void ReadBody(NetReader r)
        {
            ClientId = r.ReadInt(); ProtocolVersion = r.ReadInt(); LastSnapshotTick = r.ReadInt();
        }
    }

    /// <summary>S→C：加入成功，附全量快照（重连后状态从这里恢复）。</summary>
    public sealed class JoinAcceptedMsg : NetMessage
    {
        public int ClientId;
        public int EntityId;
        public StateSnapshotMsg Snapshot = new StateSnapshotMsg();
        public override NetMsgType Type { get { return NetMsgType.JoinAccepted; } }

        internal override void WriteBody(NetWriter w)
        {
            w.WriteInt(ClientId);
            w.WriteInt(EntityId);
            Snapshot.WriteBody(w);
        }

        internal override void ReadBody(NetReader r)
        {
            ClientId = r.ReadInt();
            EntityId = r.ReadInt();
            Snapshot = new StateSnapshotMsg();
            Snapshot.ReadBody(r);
        }
    }

    /// <summary>S→C：玩家加入（含重连）。</summary>
    public sealed class PlayerJoinedMsg : NetMessage
    {
        public int ClientId;
        public int EntityId;
        public int Tick;

        public override NetMsgType Type { get { return NetMsgType.PlayerJoined; } }

        internal override void WriteBody(NetWriter w)
        {
            w.WriteInt(ClientId); w.WriteInt(EntityId); w.WriteInt(Tick);
        }

        internal override void ReadBody(NetReader r)
        {
            ClientId = r.ReadInt(); EntityId = r.ReadInt(); Tick = r.ReadInt();
        }
    }

    /// <summary>S→C：玩家离开（掉线 / 服务端移除）。</summary>
    public sealed class PlayerLeftMsg : NetMessage
    {
        public int ClientId;
        public int EntityId;
        public int Tick;

        public override NetMsgType Type { get { return NetMsgType.PlayerLeft; } }

        internal override void WriteBody(NetWriter w)
        {
            w.WriteInt(ClientId); w.WriteInt(EntityId); w.WriteInt(Tick);
        }

        internal override void ReadBody(NetReader r)
        {
            ClientId = r.ReadInt(); EntityId = r.ReadInt(); Tick = r.ReadInt();
        }
    }

    /// <summary>S→C：服务端裁决的硬直。</summary>
    public sealed class StunEventMsg : NetMessage
    {
        public int Tick;
        public int EntityId;
        public int SourceEntityId;
        public int DurationTicks;
        public int StunUntilTick;
        public bool InterruptedCast;

        public override NetMsgType Type { get { return NetMsgType.StunEvent; } }

        internal override void WriteBody(NetWriter w)
        {
            w.WriteInt(Tick); w.WriteInt(EntityId); w.WriteInt(SourceEntityId);
            w.WriteInt(DurationTicks); w.WriteInt(StunUntilTick); w.WriteBool(InterruptedCast);
        }

        internal override void ReadBody(NetReader r)
        {
            Tick = r.ReadInt(); EntityId = r.ReadInt(); SourceEntityId = r.ReadInt();
            DurationTicks = r.ReadInt(); StunUntilTick = r.ReadInt(); InterruptedCast = r.ReadBool();
        }
    }

    /// <summary>S→C：施放被打断（硬直/死亡等）。冷却从 InterruptTick 起算，CooldownEndTick 是权威结果。</summary>
    public sealed class CastInterruptedMsg : NetMessage
    {
        public int Tick;
        public int EntityId;
        public string SkillId;
        public int CastStartTick;
        public int InterruptTick;
        public int CooldownEndTick;

        public override NetMsgType Type { get { return NetMsgType.CastInterrupted; } }

        internal override void WriteBody(NetWriter w)
        {
            w.WriteInt(Tick); w.WriteInt(EntityId); w.WriteString(SkillId);
            w.WriteInt(CastStartTick); w.WriteInt(InterruptTick); w.WriteInt(CooldownEndTick);
        }

        internal override void ReadBody(NetReader r)
        {
            Tick = r.ReadInt(); EntityId = r.ReadInt(); SkillId = r.ReadString();
            CastStartTick = r.ReadInt(); InterruptTick = r.ReadInt(); CooldownEndTick = r.ReadInt();
        }
    }

    /// <summary>C→S：受击确认。仅用于让服务端停止重发 DamageEvent；不改变任何权威状态。</summary>
    public sealed class HitConfirmMsg : NetMessage
    {
        public int ClientId;
        public int Seq;
        public int DamageEventId;

        public override NetMsgType Type { get { return NetMsgType.HitConfirm; } }

        internal override void WriteBody(NetWriter w)
        {
            w.WriteInt(ClientId); w.WriteInt(Seq); w.WriteInt(DamageEventId);
        }

        internal override void ReadBody(NetReader r)
        {
            ClientId = r.ReadInt(); Seq = r.ReadInt(); DamageEventId = r.ReadInt();
        }
    }

    /// <summary>线上格式：magic('D') + protocolVersion + msgType + body。任何不合规都抛 NetProtocolException。</summary>
    public static class NetCodec
    {
        public const byte Magic = (byte)'D';

        public static byte[] Encode(NetMessage msg)
        {
            if (msg == null) throw new ArgumentNullException(nameof(msg));
            var w = new NetWriter();
            w.WriteByte(Magic);
            w.WriteByte((byte)NetConfig.ProtocolVersion);
            w.WriteByte((byte)msg.Type);
            msg.WriteBody(w);
            return w.ToArray();
        }

        public static NetMessage Decode(byte[] payload)
        {
            if (payload == null) throw new NetProtocolException("空帧");
            if (payload.Length < 3) throw new NetProtocolException("帧太短：" + payload.Length);
            var r = new NetReader(payload);
            var magic = r.ReadByte();
            if (magic != Magic) throw new NetProtocolException("magic 不符：" + magic);
            var version = r.ReadByte();
            if (version != (byte)NetConfig.ProtocolVersion)
                throw new NetProtocolException("协议版本不符：" + version + " != " + NetConfig.ProtocolVersion);
            var type = r.ReadByte();
            NetMessage msg = CreateMessage(type);
            msg.ReadBody(r);
            r.ExpectEnd();
            return msg;
        }

        static NetMessage CreateMessage(byte type)
        {
            switch ((NetMsgType)type)
            {
                case NetMsgType.ClientIntent: return new ClientIntentMsg();
                case NetMsgType.CastRequest: return new CastRequestMsg();
                case NetMsgType.CastAccepted: return new CastAcceptedMsg();
                case NetMsgType.CastRejected: return new CastRejectedMsg();
                case NetMsgType.DamageEvent: return new DamageEventMsg();
                case NetMsgType.StateSnapshot: return new StateSnapshotMsg();
                case NetMsgType.Ack: return new AckMsg();
                case NetMsgType.JoinRequest: return new JoinRequestMsg();
                case NetMsgType.JoinAccepted: return new JoinAcceptedMsg();
                case NetMsgType.PlayerJoined: return new PlayerJoinedMsg();
                case NetMsgType.PlayerLeft: return new PlayerLeftMsg();
                case NetMsgType.StunEvent: return new StunEventMsg();
                case NetMsgType.CastInterrupted: return new CastInterruptedMsg();
                case NetMsgType.HitConfirm: return new HitConfirmMsg();
                default: throw new NetProtocolException("未知消息类型：" + type);
            }
        }
    }

    /// <summary>
    /// 快照规范化 + 状态哈希。
    /// 规范化：实体按 EntityId 升序、冷却按 SkillId 序数升序——不依赖 Dictionary 的迭代顺序，
    /// 保证「相同状态 → 相同字节 → 相同哈希」。
    /// </summary>
    public static class NetSnapshot
    {
        public static StateSnapshotMsg Canonical(StateSnapshotMsg snapshot)
        {
            var copy = snapshot.Copy();
            copy.Entities.Sort((a, b) => a.EntityId.CompareTo(b.EntityId));
            for (var i = 0; i < copy.Entities.Count; i++)
                copy.Entities[i].Cooldowns.Sort((a, b) => string.CompareOrdinal(a.SkillId, b.SkillId));
            return copy;
        }

        public static byte[] CanonicalBytes(StateSnapshotMsg snapshot)
        {
            return NetCodec.Encode(Canonical(snapshot));
        }

        /// <summary>FNV-1a 64 位状态哈希（对规范化后的快照字节）。</summary>
        public static ulong Hash(StateSnapshotMsg snapshot)
        {
            return Fnv1a64(CanonicalBytes(snapshot));
        }

        public static ulong Fnv1a64(byte[] data)
        {
            unchecked
            {
                var hash = 0xCBF29CE484222325UL;
                for (var i = 0; i < data.Length; i++)
                {
                    hash ^= data[i];
                    hash *= 0x100000001B3UL;
                }
                return hash;
            }
        }

        /// <summary>哈希的固定 16 位十六进制表示（不依赖文化/格式提供器）。</summary>
        public static string Hex(ulong hash)
        {
            const string digits = "0123456789abcdef";
            var chars = new char[16];
            for (var i = 0; i < 16; i++) chars[15 - i] = digits[(int)((hash >> (i * 4)) & 0xF)];
            return new string(chars);
        }

        /// <summary>两个快照语义等价（忽略实体/冷却的书写顺序）。</summary>
        public static bool Equivalent(StateSnapshotMsg a, StateSnapshotMsg b)
        {
            if (a == null || b == null) return a == b;
            var ba = CanonicalBytes(a);
            var bb = CanonicalBytes(b);
            if (ba.Length != bb.Length) return false;
            for (var i = 0; i < ba.Length; i++)
                if (ba[i] != bb[i]) return false;
            return true;
        }
    }
}
