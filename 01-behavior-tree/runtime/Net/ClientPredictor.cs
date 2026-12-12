using System;
using System.Collections.Generic;

namespace DSH.BT.Net
{
    /// <summary>二维整数坐标（毫米）。快照与显示层都用它，避免浮点抖动。</summary>
    public struct NetVec2
    {
        public int X;
        public int Y;

        public NetVec2(int x, int y) { X = x; Y = y; }

        public bool Equals(NetVec2 other) { return X == other.X && Y == other.Y; }

        public override string ToString() { return "(" + X + "," + Y + ")"; }
    }

    /// <summary>
    /// 客户端预测器：本地立即表现 + 未确认事件队列 + 收到校正后回滚重放。
    ///
    /// 边界（详见 docs/multiplayer.md）：
    /// - 只预测**自己**的移动与施放表现；远端实体直接用服务端快照，不插值/不外推；
    /// - 伤害等结果永远以服务端事件/快照为准，本地预测只体现在显示层（DisplayHp/DisplayPosition）；
    /// - 收到快照后：权威状态覆盖 → 丢弃被覆盖的预测 → 用未确认输入从权威状态重放；
    /// - 服务端拒绝/打断 → 撤销对应预测（_castRollbackCount），显示回落到权威值。
    /// </summary>
    public sealed class ClientPredictor
    {
        sealed class IntentRecord
        {
            public int Seq;
            public int Tick;
            public sbyte X;
            public sbyte Y;
        }

        sealed class CastRecord
        {
            public int Seq;
            public string SkillId;
            public int TargetId;
            public int LocalStartTick;
            public int LocalPredictedHitTick;
            public int ServerStartTick = -1;
            public int ServerHitTick = -1;
            public int TotalTicks;
            public bool HasResponse;
            public bool Accepted;
            public bool HitOverlayAdded;
            public bool Resolved;
            public int ResendCount;
        }

        sealed class PredictedHit
        {
            public int TargetId;
            public int Amount;
            public int CastSeq;
            public int ServerHitTick;
        }

        readonly ITransport _transport;
        readonly Dictionary<string, NetSkillSpec> _skills = new Dictionary<string, NetSkillSpec>();
        readonly int _clientId;
        readonly int _localEntityId;

        readonly List<IntentRecord> _intents = new List<IntentRecord>();
        readonly List<CastRecord> _casts = new List<CastRecord>();
        readonly List<PredictedHit> _predictedHits = new List<PredictedHit>();
        readonly List<DamageEventMsg> _damageEvents = new List<DamageEventMsg>();
        readonly HashSet<int> _seenDamageIds = new HashSet<int>();
        readonly List<CastInterruptedMsg> _interrupts = new List<CastInterruptedMsg>();
        readonly List<StunEventMsg> _stuns = new List<StunEventMsg>();
        readonly List<PlayerJoinedMsg> _joins = new List<PlayerJoinedMsg>();
        readonly List<PlayerLeftMsg> _leaves = new List<PlayerLeftMsg>();

        StateSnapshotMsg _snapshot;
        CastRecord _activeCast;

        int _localTick;
        int _seq;
        sbyte _moveX;
        sbyte _moveY;
        int _stunUntilLocalTick;
        int _lastAckedSeq = -1;
        int _lastSnapshotTick = -1;
        int _joinRequestsSent;
        bool _joined;

        int _rollbackCount;
        int _castRollbackCount;
        int _moveCorrectionCount;
        int _predictedHitsApplied;
        int _predictedHitsConfirmed;
        int _acceptedCastCount;
        int _rejectedCastCount;
        int _localGateRejectCount;
        int _castTimeouts;
        int _protocolErrors;
        int _confirmedDamageTotal;
        CastRejectedMsg _lastReject;

        public ClientPredictor(int clientId, int localEntityId, ITransport transport, IEnumerable<NetSkillSpec> skills)
        {
            _clientId = clientId;
            _localEntityId = localEntityId;
            _transport = transport ?? throw new ArgumentNullException(nameof(transport));
            if (skills == null) throw new ArgumentNullException(nameof(skills));
            foreach (var spec in skills)
            {
                if (spec == null || string.IsNullOrEmpty(spec.Id)) throw new ArgumentException("技能规格缺少 id");
                _skills[spec.Id] = spec;
            }
        }

        public int ClientId { get { return _clientId; } }
        public int LocalEntityId { get { return _localEntityId; } }
        public int Tick { get { return _localTick; } }
        public bool Joined { get { return _joined; } }
        public int LastAckedSeq { get { return _lastAckedSeq; } }
        public int LastSnapshotTick { get { return _lastSnapshotTick; } }
        public StateSnapshotMsg LastSnapshot { get { return _snapshot; } }
        public ulong LastSnapshotHash { get { return _snapshot == null ? 0UL : NetSnapshot.Hash(_snapshot); } }
        public string LastSnapshotHashHex { get { return NetSnapshot.Hex(LastSnapshotHash); } }
        public int RollbackCount { get { return _rollbackCount; } }
        public int CastRollbackCount { get { return _castRollbackCount; } }
        public int MoveCorrectionCount { get { return _moveCorrectionCount; } }
        public int PredictedHitsApplied { get { return _predictedHitsApplied; } }
        public int PredictedHitsConfirmed { get { return _predictedHitsConfirmed; } }
        public int AcceptedCastCount { get { return _acceptedCastCount; } }
        public int RejectedCastCount { get { return _rejectedCastCount; } }
        public int LocalGateRejectCount { get { return _localGateRejectCount; } }
        public int CastTimeouts { get { return _castTimeouts; } }
        public int ProtocolErrors { get { return _protocolErrors; } }
        public int ConfirmedDamageTotal { get { return _confirmedDamageTotal; } }
        public int ConfirmedDamageEventCount { get { return _damageEvents.Count; } }
        public int UnackedIntentCount { get { return _intents.Count; } }
        public CastRejectedMsg LastReject { get { return _lastReject; } }

        public string ActiveCastSkill { get { return _activeCast == null ? null : _activeCast.SkillId; } }
        public bool HasActiveCast { get { return _activeCast != null; } }
        public int PredictedDamageTotal
        {
            get
            {
                var total = 0;
                for (var i = 0; i < _predictedHits.Count; i++) total += _predictedHits[i].Amount;
                return total;
            }
        }

        public List<DamageEventMsg> DamageEvents { get { return new List<DamageEventMsg>(_damageEvents); } }
        public List<CastInterruptedMsg> Interrupts { get { return new List<CastInterruptedMsg>(_interrupts); } }
        public List<StunEventMsg> Stuns { get { return new List<StunEventMsg>(_stuns); } }
        public List<PlayerJoinedMsg> PlayerJoins { get { return new List<PlayerJoinedMsg>(_joins); } }
        public List<PlayerLeftMsg> PlayerLeaves { get { return new List<PlayerLeftMsg>(_leaves); } }

        /// <summary>按住的方向（-1/0/1），下一 tick 随 ClientIntent 发出。</summary>
        public void SetMoveInput(int x, int y)
        {
            _moveX = Clamp(x);
            _moveY = Clamp(y);
        }

        static sbyte Clamp(int v)
        {
            if (v > NetConfig.MaxMoveDir) return (sbyte)NetConfig.MaxMoveDir;
            if (v < -NetConfig.MaxMoveDir) return (sbyte)(-NetConfig.MaxMoveDir);
            return (sbyte)v;
        }

        /// <summary>手动发加入/重连请求（构造后默认会在 Step 里自动重试直到 Joined）。</summary>
        public void SendJoinRequest()
        {
            _transport.Send(NetConfig.ServerEndpoint, NetCodec.Encode(new JoinRequestMsg
            {
                ClientId = _clientId,
                ProtocolVersion = NetConfig.ProtocolVersion,
                LastSnapshotTick = _lastSnapshotTick < 0 ? 0 : _lastSnapshotTick,
            }));
        }

        /// <summary>
        /// 发起施放。返回 false 表示被**本地**门禁拦下（未加入/施放中/冷却中），不会发请求。
        /// bypassLocalCooldown=true 用于自测：模拟客户端本地状态陈旧、乐观地发出请求，
        /// 由服务端拒绝后走回滚路径。
        /// </summary>
        public bool RequestCast(string skillId, int targetEntityId, bool bypassLocalCooldown = false)
        {
            if (!_joined) { _localGateRejectCount++; return false; }
            if (_activeCast != null) { _localGateRejectCount++; return false; }
            if (!_skills.TryGetValue(skillId, out var spec)) { _localGateRejectCount++; return false; }
            if (!bypassLocalCooldown && LocalCooldownRemainingTicks(skillId) > 0)
            {
                _localGateRejectCount++;
                return false;
            }

            var cast = new CastRecord
            {
                Seq = ++_seq,
                SkillId = skillId,
                TargetId = targetEntityId,
                LocalStartTick = _localTick,
                LocalPredictedHitTick = _localTick + spec.HitOffsetTicks,
                TotalTicks = spec.TotalTicks,
            };
            _casts.Add(cast);
            _activeCast = cast;
            SendCastRequest(cast);
            return true;
        }

        void SendCastRequest(CastRecord cast)
        {
            _transport.Send(NetConfig.ServerEndpoint, NetCodec.Encode(new CastRequestMsg
            {
                ClientId = _clientId,
                Seq = cast.Seq,
                Tick = _localTick,
                SkillId = cast.SkillId,
                TargetId = cast.TargetId,
            }));
            cast.ResendCount++;
        }

        /// <summary>推进一个固定 tick：收包 → 发意图/重传 → 推进本地预测。</summary>
        public void Step()
        {
            _localTick++;
            DrainPackets();

            if (!_joined && _joinRequestsSent < 240)
            {
                SendJoinRequest();
                _joinRequestsSent++;
            }

            SendIntent();
            ResendUnansweredCasts();
            AdvancePrediction();
        }

        void SendIntent()
        {
            var seq = ++_seq;
            _intents.Add(new IntentRecord { Seq = seq, Tick = _localTick, X = _moveX, Y = _moveY });
            while (_intents.Count > NetConfig.ClientHistoryLimit) _intents.RemoveAt(0);
            _transport.Send(NetConfig.ServerEndpoint, NetCodec.Encode(new ClientIntentMsg
            {
                ClientId = _clientId,
                Seq = seq,
                Tick = _localTick,
                MoveX = _moveX,
                MoveY = _moveY,
            }));
        }

        void ResendUnansweredCasts()
        {
            for (var i = 0; i < _casts.Count; i++)
            {
                var cast = _casts[i];
                if (cast.HasResponse || cast.Resolved) continue;
                if (cast.ResendCount >= NetConfig.MaxCastResends)
                {
                    cast.Resolved = true;
                    _castTimeouts++;
                    if (_activeCast == cast) _activeCast = null;
                    continue;
                }
                SendCastRequest(cast);
            }
        }

        void DrainPackets()
        {
            var packet = default(TransportPacket);
            while (_transport.Poll(out packet))
            {
                NetMessage msg;
                try
                {
                    msg = NetCodec.Decode(packet.Payload);
                }
                catch (NetProtocolException)
                {
                    _protocolErrors++;
                    continue;
                }

                switch (msg.Type)
                {
                    case NetMsgType.StateSnapshot:
                        ApplySnapshot(((StateSnapshotMsg)msg));
                        break;
                    case NetMsgType.JoinAccepted:
                        OnJoinAccepted((JoinAcceptedMsg)msg);
                        break;
                    case NetMsgType.Ack:
                        OnAck((AckMsg)msg);
                        break;
                    case NetMsgType.CastAccepted:
                        OnCastAccepted((CastAcceptedMsg)msg);
                        break;
                    case NetMsgType.CastRejected:
                        OnCastRejected((CastRejectedMsg)msg);
                        break;
                    case NetMsgType.DamageEvent:
                        OnDamageEvent((DamageEventMsg)msg);
                        break;
                    case NetMsgType.StunEvent:
                        OnStunEvent((StunEventMsg)msg);
                        break;
                    case NetMsgType.CastInterrupted:
                        OnCastInterrupted((CastInterruptedMsg)msg);
                        break;
                    case NetMsgType.PlayerJoined:
                        _joins.Add((PlayerJoinedMsg)msg);
                        break;
                    case NetMsgType.PlayerLeft:
                        _leaves.Add((PlayerLeftMsg)msg);
                        break;
                }
            }
        }

        // ---------------- 收包处理 ----------------

        void OnJoinAccepted(JoinAcceptedMsg msg)
        {
            _joined = true;
            ApplySnapshot(msg.Snapshot);
        }

        void OnAck(AckMsg msg)
        {
            if (msg.Seq <= _lastAckedSeq) return;
            _lastAckedSeq = msg.Seq;
            // 只保留可能还要重放的输入（服务端还没处理到的 seq）
            for (var i = _intents.Count - 1; i >= 0; i--)
            {
                if (_intents[i].Seq > _lastAckedSeq) continue;
                _intents.RemoveAt(i);
            }
        }

        void OnCastAccepted(CastAcceptedMsg msg)
        {
            var cast = FindCast(msg.Seq);
            if (cast == null || cast.HasResponse) return; // 重复帧不重复计数
            cast.HasResponse = true;
            cast.Accepted = true;
            cast.ServerStartTick = msg.StartTick;
            cast.ServerHitTick = msg.HitTick;
            cast.TotalTicks = msg.TotalTicks;
            _acceptedCastCount++;
            SyncPredictedHits(cast);
        }

        void OnCastRejected(CastRejectedMsg msg)
        {
            var cast = FindCast(msg.Seq);
            if (cast == null) return;
            if (cast.HasResponse) return;
            cast.HasResponse = true;
            cast.Accepted = false;
            cast.Resolved = true;
            _rejectedCastCount++;
            _lastReject = msg;

            var rolledBack = RemovePredictedHits(cast.Seq);
            if (_activeCast == cast)
            {
                _activeCast = null;
                rolledBack = true;
            }
            if (rolledBack)
            {
                _castRollbackCount++;
                _rollbackCount++;
            }
        }

        void OnDamageEvent(DamageEventMsg msg)
        {
            var firstTime = _seenDamageIds.Add(msg.EventId);
            if (firstTime)
            {
                _damageEvents.Add(msg);
                _confirmedDamageTotal += msg.Amount;
            }
            // 受击确认：让服务端停止重发（v1 不参与任何权威计算）。
            // 即使是重传的重复事件也要再确认一次——上一次 HitConfirm 可能丢在路上了。
            _transport.Send(NetConfig.ServerEndpoint, NetCodec.Encode(new HitConfirmMsg
            {
                ClientId = _clientId,
                Seq = ++_seq,
                DamageEventId = msg.EventId,
            }));
        }

        void OnStunEvent(StunEventMsg msg)
        {
            _stuns.Add(msg);
            if (msg.EntityId != _localEntityId) return;
            var until = _localTick + msg.DurationTicks;
            if (until > _stunUntilLocalTick) _stunUntilLocalTick = until;
        }

        void OnCastInterrupted(CastInterruptedMsg msg)
        {
            _interrupts.Add(msg);
            if (msg.EntityId != _localEntityId) return;
            var cast = FindCastBySkill(msg.SkillId);
            if (cast == null) return;
            var wasActive = _activeCast == cast;
            var rolledBack = RemovePredictedHits(cast.Seq);
            if (wasActive) _activeCast = null;
            if (!cast.Resolved)
            {
                cast.Resolved = true;
                // 被服务端打断 = 本地那次乐观施放的结局被推翻，必须记一次回滚，
                // 即使预测命中还没到时间、显示层还没叠加伤害。
                if (wasActive || rolledBack || cast.HitOverlayAdded || !cast.HasResponse)
                {
                    _castRollbackCount++;
                    _rollbackCount++;
                }
            }
        }

        void ApplySnapshot(StateSnapshotMsg snapshot)
        {
            if (snapshot == null) return;
            if (snapshot.Tick <= _lastSnapshotTick) return; // 乱序到达的旧快照：丢弃

            var previousDisplay = DisplayPosition(_localEntityId);
            var hadPrevious = _snapshot != null;

            _snapshot = snapshot;
            _lastSnapshotTick = snapshot.Tick;

            // 快照已覆盖到的预测命中：以权威为准，撤销叠加
            for (var i = _predictedHits.Count - 1; i >= 0; i--)
            {
                if (_predictedHits[i].ServerHitTick >= snapshot.Tick) continue;
                _predictedHits.RemoveAt(i);
                _predictedHitsConfirmed++;
            }

            UpdateActiveCast();

            // 回滚重放：权威位置 + 服务端尚未处理的本地下一个输入序列
            var replay = DisplayPosition(_localEntityId);
            if (hadPrevious && !previousDisplay.Equals(replay))
            {
                _rollbackCount++;
                _moveCorrectionCount++;
            }
        }

        void SyncPredictedHits(CastRecord cast)
        {
            for (var i = 0; i < _predictedHits.Count; i++)
                if (_predictedHits[i].CastSeq == cast.Seq) _predictedHits[i].ServerHitTick = cast.ServerHitTick;
        }

        void UpdateActiveCast()
        {
            if (_activeCast == null || _snapshot == null) return;
            var local = _snapshot.Find(_localEntityId);
            if (local == null) return;
            if (!_activeCast.Accepted) return;
            var castEnd = _activeCast.ServerStartTick + _activeCast.TotalTicks;
            if (local.CastSkillId == null && _snapshot.Tick > castEnd)
            {
                _activeCast.Resolved = true;
                _activeCast = null;
            }
        }

        bool RemovePredictedHits(int castSeq)
        {
            var removed = false;
            for (var i = _predictedHits.Count - 1; i >= 0; i--)
            {
                if (_predictedHits[i].CastSeq != castSeq) continue;
                _predictedHits.RemoveAt(i);
                removed = true;
            }
            return removed;
        }

        CastRecord FindCast(int seq)
        {
            for (var i = 0; i < _casts.Count; i++)
                if (_casts[i].Seq == seq) return _casts[i];
            return null;
        }

        CastRecord FindCastBySkill(string skillId)
        {
            for (var i = _casts.Count - 1; i >= 0; i--)
            {
                var cast = _casts[i];
                if (cast.SkillId != skillId) continue;
                if (cast.Resolved) continue;
                return cast;
            }
            return null;
        }

        void AdvancePrediction()
        {
            if (_activeCast == null || _activeCast.Resolved || _activeCast.HitOverlayAdded) return;
            if (_localTick < _activeCast.LocalPredictedHitTick) return;

            _activeCast.HitOverlayAdded = true;
            if (!_skills.TryGetValue(_activeCast.SkillId, out var spec)) return;

            var serverHitTick = _activeCast.ServerHitTick;
            if (serverHitTick < 0) serverHitTick = (_snapshot == null ? 0 : _snapshot.Tick + 1) + spec.HitOffsetTicks;
            // 权威快照已经覆盖这次命中：不叠加预测，直接等显示层读权威值
            if (_snapshot != null && serverHitTick < _snapshot.Tick) return;

            _predictedHits.Add(new PredictedHit
            {
                TargetId = _activeCast.TargetId,
                Amount = spec.Damage,
                CastSeq = _activeCast.Seq,
                ServerHitTick = serverHitTick,
            });
            _predictedHitsApplied++;
        }

        // ---------------- 显示层 ----------------

        /// <summary>显示位置 = 最新权威快照 + 服务端未处理输入的重放（只对本地实体）。</summary>
        public NetVec2 DisplayPosition(int entityId)
        {
            if (_snapshot == null) return new NetVec2(0, 0);
            var entity = _snapshot.Find(entityId);
            if (entity == null) return new NetVec2(0, 0);
            if (entityId != _localEntityId || !entity.Alive) return new NetVec2(entity.X, entity.Y);

            var x = entity.X;
            var y = entity.Y;
            for (var i = 0; i < _intents.Count; i++)
            {
                var intent = _intents[i];
                if (intent.Seq <= entity.LastProcessedSeq) continue;
                if (intent.Tick <= _stunUntilLocalTick) continue;
                x += intent.X * NetConfig.MoveStepMm;
                y += intent.Y * NetConfig.MoveStepMm;
            }
            return new NetVec2(x, y);
        }

        public NetVec2 DisplayLocalPosition { get { return DisplayPosition(_localEntityId); } }

        /// <summary>显示血量 = 权威血量 - 尚未被服务端数据覆盖的本地预测伤害。</summary>
        public int DisplayHp(int entityId)
        {
            if (_snapshot == null) return 0;
            var entity = _snapshot.Find(entityId);
            if (entity == null) return 0;
            var hp = entity.Hp;
            for (var i = 0; i < _predictedHits.Count; i++)
            {
                if (_predictedHits[i].TargetId != entityId) continue;
                hp -= _predictedHits[i].Amount;
            }
            if (hp < 0) hp = 0;
            return hp;
        }

        public EntitySnapshotMsg AuthoritativeEntity(int entityId)
        {
            return _snapshot == null ? null : _snapshot.Find(entityId);
        }

        /// <summary>该技能在本地视角还剩多少 tick 冷却（按最新快照的服务端 tick 算）。</summary>
        public int LocalCooldownRemainingTicks(string skillId)
        {
            if (_snapshot == null) return 0;
            var entity = _snapshot.Find(_localEntityId);
            if (entity == null) return 0;
            var end = entity.CooldownEnd(skillId);
            if (end < 0) return 0;
            return Math.Max(0, end - _snapshot.Tick);
        }
    }
}
