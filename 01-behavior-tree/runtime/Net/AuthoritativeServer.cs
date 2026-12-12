using System;
using System.Collections.Generic;

namespace DSH.BT.Net
{
    /// <summary>
    /// 服务的技能规格：从运行时技能 JSON（与单机 SkillParser 同一份格式）换算成整数 tick。
    /// 转换规则（docs/multiplayer.md 有表）：
    /// - 阶段时长 × 30 四舍五入到 tick，阶段至少 1 tick；
    /// - 命中时刻 = hitbox 事件的 (阶段起点 + at) 换算；没有 hitbox 事件时退回总时长的 60%；
    /// - 冷却 = cooldown 秒 × 30（从施放结束/被打断的时刻起算）；
    /// - 施放射程 = hitbox 半径 + 前向偏移；命中半径 = hitbox 半径。
    /// </summary>
    public sealed class NetSkillSpec
    {
        public string Id;
        public int TotalTicks;
        public int HitOffsetTicks;
        public int CooldownTicks;
        public int CastRangeMm = 2500;
        public int HitRangeMm = 2000;
        public int Damage = 10;
        public int MaxTargets = 1;

        public static int ToTicks(float seconds)
        {
            if (seconds <= 0f) return 0;
            // 不用 Math.Round（银行家舍入），行为可预期：x.5 一律向上
            return (int)Math.Floor(seconds * NetConfig.TickRate + 0.5f);
        }

        public static NetSkillSpec FromJson(string json)
        {
            return FromDefinition(SkillParser.Parse(json));
        }

        public static NetSkillSpec FromDefinition(SkillDefinition def)
        {
            if (def == null) throw new ArgumentNullException(nameof(def));
            if (string.IsNullOrEmpty(def.Id)) throw new FormatException("技能缺少 id");

            var spec = new NetSkillSpec { Id = def.Id, CooldownTicks = ToTicks(def.Cooldown) };
            var total = 0;
            var hitOffset = -1;

            foreach (var phase in def.Phases)
            {
                var phaseTicks = ToTicks(phase.Duration);
                if (phaseTicks < 1) phaseTicks = 1;
                var phaseStart = total;
                foreach (var evt in phase.Events)
                {
                    if (hitOffset >= 0 || evt.Type != "hitbox") continue;
                    hitOffset = phaseStart + ToTicks(evt.At);
                    var radius = evt.Num("radius", 2f);
                    var forward = evt.Num("forwardOffset", 0.5f);
                    var damage = evt.Num("damage", 10f);
                    var maxTargets = evt.Num("maxTargets", 1f);
                    spec.HitRangeMm = (int)Math.Floor(radius * 1000f + 0.5f);
                    spec.CastRangeMm = (int)Math.Floor((radius + forward) * 1000f + 0.5f);
                    spec.Damage = (int)Math.Floor(damage + 0.5f);
                    spec.MaxTargets = (int)Math.Floor(maxTargets + 0.5f);
                }
                total += phaseTicks;
            }

            if (total < 1) throw new FormatException("技能总时长为 0：" + def.Id);
            // 没有 hitbox 事件时用已知语义「判定在阶段 60% 处」的保守默认
            if (hitOffset < 0) hitOffset = (int)((long)total * 6L / 10L);
            if (hitOffset >= total) hitOffset = total - 1;
            spec.TotalTicks = total;
            spec.HitOffsetTicks = hitOffset;
            return spec;
        }
    }

    /// <summary>
    /// 服务端权威仿真：固定 tick 推进，裁决移动/施放/冷却/命中/伤害/死亡/硬直，每 tick 广播全量快照。
    ///
    /// 权威边界（详见 docs/multiplayer.md）：
    /// - 服务端只接受客户端的**意图**（移动方向 / 施放请求 / 受击确认），所有结果由服务端计算；
    /// - 客户端身份取传输层 Source 端点，不信任消息里自称的 ClientId（防伪造由连接身份保证）；
    /// - 服务端不做预测：它按自己的 tick 顺序计算并在广播前落定状态。
    /// </summary>
    public sealed class AuthoritativeServer
    {
        sealed class ServerEntity
        {
            public int Id;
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
            public int CastTargetId = -1;
            public int LastProcessedSeq;
            public sbyte DirX;
            public sbyte DirY;
            public readonly List<SkillCooldownMsg> Cooldowns = new List<SkillCooldownMsg>();

            public int CooldownEnd(string skillId)
            {
                for (var i = 0; i < Cooldowns.Count; i++)
                    if (Cooldowns[i].SkillId == skillId) return Cooldowns[i].EndTick;
                return -1;
            }

            public void SetCooldown(string skillId, int endTick)
            {
                for (var i = 0; i < Cooldowns.Count; i++)
                {
                    if (Cooldowns[i].SkillId != skillId) continue;
                    Cooldowns[i].EndTick = endTick;
                    return;
                }
                Cooldowns.Add(new SkillCooldownMsg(skillId, endTick));
            }

            public EntitySnapshotMsg ToSnapshot()
            {
                var e = new EntitySnapshotMsg
                {
                    EntityId = Id,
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
        }

        sealed class PlayerConfig
        {
            public int ClientId;
            public int EntityId;
            public int SpawnX;
            public int SpawnY;
            public int MaxHp;
        }

        readonly ITransport _transport;
        readonly Dictionary<string, NetSkillSpec> _skills = new Dictionary<string, NetSkillSpec>();
        readonly List<ServerEntity> _entities = new List<ServerEntity>();
        readonly Dictionary<int, ServerEntity> _entitiesById = new Dictionary<int, ServerEntity>();
        readonly Dictionary<int, PlayerConfig> _playerConfigs = new Dictionary<int, PlayerConfig>();
        readonly Dictionary<int, ServerEntity> _playersByClient = new Dictionary<int, ServerEntity>();
        readonly List<int> _joinedClients = new List<int>();
        readonly List<NetMessage> _pendingEvents = new List<NetMessage>();
        readonly Dictionary<long, NetMessage> _castResponseCache = new Dictionary<long, NetMessage>();
        readonly Queue<long> _castResponseOrder = new Queue<long>();
        readonly List<DamageEventMsg> _damageEvents = new List<DamageEventMsg>();
        readonly Dictionary<int, List<DamageEventMsg>> _unconfirmedDamage = new Dictionary<int, List<DamageEventMsg>>();

        public AuthoritativeServer(ITransport transport, IEnumerable<NetSkillSpec> skills)
        {
            _transport = transport ?? throw new ArgumentNullException(nameof(transport));
            if (skills == null) throw new ArgumentNullException(nameof(skills));
            foreach (var spec in skills)
            {
                if (spec == null || string.IsNullOrEmpty(spec.Id)) throw new ArgumentException("技能规格缺少 id");
                _skills[spec.Id] = spec;
            }
        }

        /// <summary>当前服务端 tick（已经完成的 tick 数）。</summary>
        public int Tick { get; private set; }
        public int ServerSeq { get; private set; }
        public int AcceptedCastCount { get; private set; }
        public int RejectedCastCount { get; private set; }
        public int InterruptCount { get; private set; }
        public int ProtocolErrors { get; private set; }
        public int UnknownJoins { get; private set; }
        public int TotalDamageApplied { get; private set; }
        public int ConfirmedDamageCount { get; private set; }
        public int TotalDamageEventCount { get { return _damageEvents.Count; } }
        public int EntityCount { get { return _entities.Count; } }

        public List<int> JoinedClients
        {
            get { return new List<int>(_joinedClients); }
        }

        public bool IsClientJoined(int clientId)
        {
            return _playersByClient.ContainsKey(clientId);
        }

        /// <summary>服务端世界里的静态 NPC（测试目标/怪物）。</summary>
        public void AddNpcEntity(int entityId, int x, int y, int maxHp)
        {
            AddEntity(new ServerEntity { Id = entityId, X = x, Y = y, Hp = maxHp, MaxHp = maxHp });
        }

        /// <summary>登记一个玩家客户端（只登记出生点，真正实体在 JoinRequest 时创建）。</summary>
        public void AddPlayer(int clientId, int entityId, int spawnX, int spawnY, int maxHp = 100)
        {
            if (_playerConfigs.ContainsKey(clientId))
                throw new ArgumentException("客户端已登记：" + clientId);
            if (_entitiesById.ContainsKey(entityId))
                throw new ArgumentException("实体 id 已被占用：" + entityId);
            _playerConfigs[clientId] = new PlayerConfig
            {
                ClientId = clientId,
                EntityId = entityId,
                SpawnX = spawnX,
                SpawnY = spawnY,
                MaxHp = maxHp,
            };
        }

        /// <summary>掉线/被移除：删实体、广播 PlayerLeft；之后 JoinRequest 会按登记出生点重建。</summary>
        public void DisconnectClient(int clientId)
        {
            if (!_playersByClient.TryGetValue(clientId, out var entity)) return;
            _playersByClient.Remove(clientId);
            _joinedClients.Remove(clientId);
            _entities.Remove(entity);
            _entitiesById.Remove(entity.Id);
            _unconfirmedDamage.Remove(clientId);
            _pendingEvents.Add(new PlayerLeftMsg { ClientId = clientId, EntityId = entity.Id, Tick = Tick });
        }

        /// <summary>服务端权威的硬直裁决。施放中被打断则中断施放并从打断时刻开始冷却。</summary>
        public void ApplyStun(int entityId, int durationTicks, int sourceEntityId = -1)
        {
            if (!_entitiesById.TryGetValue(entityId, out var entity) || !entity.Alive) return;
            if (durationTicks < 0) durationTicks = 0;
            var until = Tick + durationTicks;
            if (until > entity.StunUntilTick) entity.StunUntilTick = until;
            else until = entity.StunUntilTick;

            var interrupted = false;
            if (entity.CastSkillId != null)
            {
                interrupted = true;
                var spec = _skills[entity.CastSkillId];
                var cooldownEnd = Tick + spec.CooldownTicks;
                if (spec.CooldownTicks > 0) entity.SetCooldown(spec.Id, cooldownEnd);
                var interruptedMsg = new CastInterruptedMsg
                {
                    Tick = Tick,
                    EntityId = entity.Id,
                    SkillId = entity.CastSkillId,
                    CastStartTick = entity.CastStartTick,
                    InterruptTick = Tick,
                    CooldownEndTick = cooldownEnd,
                };
                entity.CastSkillId = null;
                entity.CastTargetId = -1;
                entity.CastStartTick = 0;
                entity.CastHitTick = 0;
                InterruptCount++;
                _pendingEvents.Add(interruptedMsg);
            }

            _pendingEvents.Add(new StunEventMsg
            {
                Tick = Tick,
                EntityId = entity.Id,
                SourceEntityId = sourceEntityId,
                DurationTicks = durationTicks,
                StunUntilTick = until,
                InterruptedCast = interrupted,
            });
        }

        /// <summary>服务端权威的死亡裁决（打断施放，不进冷却）。</summary>
        public void Kill(int entityId)
        {
            if (!_entitiesById.TryGetValue(entityId, out var entity) || !entity.Alive) return;
            entity.Alive = false;
            entity.Hp = 0;
            entity.CastSkillId = null;
            entity.CastTargetId = -1;
            entity.DirX = 0;
            entity.DirY = 0;
        }

        /// <summary>推进一个固定 tick：收包 → 移动 → 技能/命中 → tick++ → 广播事件、快照、Ack。</summary>
        public void Step()
        {
            ProcessInbound();
            ApplyMovement();
            AdvanceCasts();
            Tick++;
            Broadcast();
        }

        public void Run(int ticks)
        {
            for (var i = 0; i < ticks; i++) Step();
        }

        // ---------------- 收包 ----------------

        void ProcessInbound()
        {
            var packet = default(TransportPacket);
            while (_transport.Poll(out packet))
            {
                if (packet.Source < 0) continue;
                NetMessage msg;
                try
                {
                    msg = NetCodec.Decode(packet.Payload);
                }
                catch (NetProtocolException)
                {
                    ProtocolErrors++;
                    continue;
                }

                switch (msg.Type)
                {
                    case NetMsgType.ClientIntent:
                        HandleIntent(packet.Source, (ClientIntentMsg)msg);
                        break;
                    case NetMsgType.CastRequest:
                        HandleCastRequest(packet.Source, (CastRequestMsg)msg);
                        break;
                    case NetMsgType.HitConfirm:
                        HandleHitConfirm(packet.Source, (HitConfirmMsg)msg);
                        break;
                    case NetMsgType.JoinRequest:
                        HandleJoinRequest(packet.Source, (JoinRequestMsg)msg);
                        break;
                    default:
                        ProtocolErrors++;
                        break;
                }
            }
        }

        void HandleIntent(int source, ClientIntentMsg msg)
        {
            if (!_playersByClient.TryGetValue(source, out var entity)) return;
            if (msg.Seq <= entity.LastProcessedSeq) return; // 重传/乱序的旧意图
            entity.LastProcessedSeq = msg.Seq;
            entity.DirX = ClampDir(msg.MoveX);
            entity.DirY = ClampDir(msg.MoveY);
        }

        static sbyte ClampDir(sbyte v)
        {
            if (v > NetConfig.MaxMoveDir) return NetConfig.MaxMoveDir;
            if (v < -NetConfig.MaxMoveDir) return (sbyte)(-NetConfig.MaxMoveDir);
            return v;
        }

        void HandleCastRequest(int source, CastRequestMsg msg)
        {
            if (!_playersByClient.TryGetValue(source, out var entity))
            {
                SendTo(source, new CastRejectedMsg
                {
                    ClientId = source,
                    Seq = msg.Seq,
                    SkillId = msg.SkillId,
                    Tick = Tick,
                    Reason = CastRejectReason.NotJoined,
                });
                RejectedCastCount++;
                return;
            }

            var key = CastKey(source, msg.Seq);
            if (_castResponseCache.TryGetValue(key, out var cached))
            {
                // 客户端没收到响应会重传同一个 seq：重发缓存结果，不重复结算
                SendTo(source, cached);
                return;
            }

            var response = ValidateCast(source, entity, msg);
            CacheCastResponse(key, response);
            SendTo(source, response);
            if (msg.Seq > entity.LastProcessedSeq) entity.LastProcessedSeq = msg.Seq;

            var accepted = response as CastAcceptedMsg;
            if (accepted == null)
            {
                RejectedCastCount++;
                return;
            }

            var spec = _skills[msg.SkillId];
            entity.CastSkillId = spec.Id;
            entity.CastStartTick = Tick;
            entity.CastHitTick = Tick + spec.HitOffsetTicks;
            entity.CastTargetId = msg.TargetId;
            // 刻意不锁位移：v1 简化（施法中可以走），客户端预测与服务端规则保持一致
            AcceptedCastCount++;
        }

        NetMessage ValidateCast(int source, ServerEntity entity, CastRequestMsg msg)
        {
            if (!entity.Alive)
                return Reject(source, msg, CastRejectReason.Dead);
            if (Tick < entity.StunUntilTick)
                return Reject(source, msg, CastRejectReason.Stunned);
            if (entity.CastSkillId != null)
                return Reject(source, msg, CastRejectReason.Busy);
            if (string.IsNullOrEmpty(msg.SkillId) || !_skills.TryGetValue(msg.SkillId, out var spec))
                return Reject(source, msg, CastRejectReason.UnknownSkill);
            if (entity.CooldownEnd(msg.SkillId) > Tick)
                return Reject(source, msg, CastRejectReason.Cooldown);
            if (!_entitiesById.TryGetValue(msg.TargetId, out var target) || !target.Alive || target.Id == entity.Id)
                return Reject(source, msg, CastRejectReason.InvalidTarget);
            if (DistanceSquared(entity, target) > (long)spec.CastRangeMm * spec.CastRangeMm)
                return Reject(source, msg, CastRejectReason.Range);

            return new CastAcceptedMsg
            {
                ClientId = source,
                Seq = msg.Seq,
                SkillId = spec.Id,
                StartTick = Tick,
                HitTick = Tick + spec.HitOffsetTicks,
                TotalTicks = spec.TotalTicks,
                CooldownTicks = spec.CooldownTicks,
            };
        }

        CastRejectedMsg Reject(int source, CastRequestMsg msg, CastRejectReason reason)
        {
            return new CastRejectedMsg
            {
                ClientId = source,
                Seq = msg.Seq,
                SkillId = msg.SkillId,
                Tick = Tick,
                Reason = reason,
            };
        }

        void HandleHitConfirm(int source, HitConfirmMsg msg)
        {
            if (!_playersByClient.TryGetValue(source, out var entity)) return;
            if (!_unconfirmedDamage.TryGetValue(source, out var events)) return;
            for (var i = 0; i < events.Count; i++)
            {
                if (events[i].EventId != msg.DamageEventId) continue;
                events.RemoveAt(i);
                ConfirmedDamageCount++;
                break;
            }
            if (msg.Seq > entity.LastProcessedSeq) entity.LastProcessedSeq = msg.Seq;
        }

        void HandleJoinRequest(int source, JoinRequestMsg msg)
        {
            if (!_playerConfigs.TryGetValue(source, out var config))
            {
                UnknownJoins++;
                return;
            }
            if (msg.ProtocolVersion != NetConfig.ProtocolVersion)
            {
                ProtocolErrors++;
                return;
            }

            if (!_playersByClient.TryGetValue(source, out var entity))
            {
                // 首次加入或掉线重连：按登记出生点重建实体（v1 一律满血重置，不做存档恢复）
                entity = new ServerEntity
                {
                    Id = config.EntityId,
                    IsPlayer = true,
                    ClientId = source,
                    X = config.SpawnX,
                    Y = config.SpawnY,
                    Hp = config.MaxHp,
                    MaxHp = config.MaxHp,
                };
                AddEntity(entity);
                _playersByClient[source] = entity;
                _joinedClients.Add(source);
                _joinedClients.Sort();
                _unconfirmedDamage[source] = new List<DamageEventMsg>();
                _pendingEvents.Add(new PlayerJoinedMsg
                {
                    ClientId = source,
                    EntityId = entity.Id,
                    Tick = Tick,
                });
            }

            SendTo(source, new JoinAcceptedMsg
            {
                ClientId = source,
                EntityId = entity.Id,
                Snapshot = CaptureSnapshot(),
            });
        }

        void CacheCastResponse(long key, NetMessage response)
        {
            _castResponseCache[key] = response;
            _castResponseOrder.Enqueue(key);
            while (_castResponseOrder.Count > NetConfig.MaxCachedCastResponses)
            {
                var oldest = _castResponseOrder.Dequeue();
                _castResponseCache.Remove(oldest);
            }
        }

        static long CastKey(int clientId, int seq)
        {
            return ((long)clientId << 32) | (uint)seq;
        }

        // ---------------- 仿真 ----------------

        void ApplyMovement()
        {
            for (var i = 0; i < _entities.Count; i++)
            {
                var e = _entities[i];
                if (!e.Alive || (e.DirX == 0 && e.DirY == 0)) continue;
                if (Tick < e.StunUntilTick) continue; // 硬直期间不接受位移
                e.X += e.DirX * NetConfig.MoveStepMm;
                e.Y += e.DirY * NetConfig.MoveStepMm;
            }
        }

        void AdvanceCasts()
        {
            for (var i = 0; i < _entities.Count; i++)
            {
                var e = _entities[i];
                if (e.CastSkillId == null || !e.Alive) continue;
                var spec = _skills[e.CastSkillId];
                if (Tick == e.CastHitTick) ResolveHit(e, spec);
                if (Tick >= e.CastStartTick + spec.TotalTicks) EndCast(e, spec);
            }
        }

        void ResolveHit(ServerEntity source, NetSkillSpec spec)
        {
            if (!_entitiesById.TryGetValue(source.CastTargetId, out var target)) return;
            if (!target.Alive || target.Id == source.Id) return;
            if (DistanceSquared(source, target) > (long)spec.HitRangeMm * spec.HitRangeMm) return;
            if (spec.Damage <= 0) return;

            var damage = spec.Damage;
            if (damage > target.Hp) damage = target.Hp;
            target.Hp -= damage;
            if (target.Hp <= 0)
            {
                target.Hp = 0;
                target.Alive = false;
            }

            var evt = new DamageEventMsg
            {
                EventId = _damageEvents.Count + 1,
                Tick = Tick,
                SourceEntityId = source.Id,
                TargetEntityId = target.Id,
                Amount = damage,
                HpAfter = target.Hp,
                SkillId = spec.Id,
            };
            _damageEvents.Add(evt);
            TotalDamageApplied += damage;
            _pendingEvents.Add(evt);
            for (var i = 0; i < _joinedClients.Count; i++)
            {
                var clientId = _joinedClients[i];
                if (_unconfirmedDamage.TryGetValue(clientId, out var pending)) pending.Add(evt);
            }
        }

        void EndCast(ServerEntity entity, NetSkillSpec spec)
        {
            if (spec.CooldownTicks > 0) entity.SetCooldown(spec.Id, Tick + spec.CooldownTicks);
            entity.CastSkillId = null;
            entity.CastTargetId = -1;
            entity.CastStartTick = 0;
            entity.CastHitTick = 0;
        }

        static long DistanceSquared(ServerEntity a, ServerEntity b)
        {
            long dx = a.X - b.X;
            long dy = a.Y - b.Y;
            return dx * dx + dy * dy;
        }

        // ---------------- 广播 ----------------

        void Broadcast()
        {
            ServerSeq++;
            var snapshot = CaptureSnapshot();
            var snapshotBytes = NetCodec.Encode(snapshot);

            // 1) 事件（伤害/硬直/打断/加入/离开），按产生顺序广播
            for (var i = 0; i < _pendingEvents.Count; i++)
            {
                var bytes = NetCodec.Encode(_pendingEvents[i]);
                for (var c = 0; c < _joinedClients.Count; c++)
                    _transport.Send(_joinedClients[c], bytes);
            }

            // 2) 未确认伤害重传（丢包场景用；HitConfirm 后停止）
            for (var c = 0; c < _joinedClients.Count; c++)
            {
                var clientId = _joinedClients[c];
                if (!_unconfirmedDamage.TryGetValue(clientId, out var pending)) continue;
                for (var i = 0; i < pending.Count; i++)
                    SendTo(clientId, pending[i]);
            }

            // 3) 全量快照 + 4) Ack
            for (var c = 0; c < _joinedClients.Count; c++)
            {
                var clientId = _joinedClients[c];
                _transport.Send(clientId, snapshotBytes);
                if (_playersByClient.TryGetValue(clientId, out var entity))
                {
                    SendTo(clientId, new AckMsg
                    {
                        ClientId = clientId,
                        Seq = entity.LastProcessedSeq,
                        ServerTick = Tick,
                    });
                }
            }

            _pendingEvents.Clear();
        }

        void SendTo(int destination, NetMessage msg)
        {
            _transport.Send(destination, NetCodec.Encode(msg));
        }

        // ---------------- 查询 ----------------

        /// <summary>当前权威状态的全量快照（实体按 id 排序，确定性）。</summary>
        public StateSnapshotMsg CaptureSnapshot()
        {
            var snapshot = new StateSnapshotMsg { Tick = Tick, ServerSeq = ServerSeq };
            for (var i = 0; i < _entities.Count; i++)
                snapshot.Entities.Add(_entities[i].ToSnapshot());
            return snapshot;
        }

        public ulong StateHash()
        {
            return NetSnapshot.Hash(CaptureSnapshot());
        }

        public EntitySnapshotMsg GetEntity(int entityId)
        {
            return _entitiesById.TryGetValue(entityId, out var entity) ? entity.ToSnapshot() : null;
        }

        public bool IsCoolingDown(int entityId, string skillId)
        {
            if (!_entitiesById.TryGetValue(entityId, out var entity)) return false;
            return entity.CooldownEnd(skillId) > Tick;
        }

        public int CooldownEnd(int entityId, string skillId)
        {
            if (!_entitiesById.TryGetValue(entityId, out var entity)) return -1;
            return entity.CooldownEnd(skillId);
        }

        public List<DamageEventMsg> DamageEvents()
        {
            return new List<DamageEventMsg>(_damageEvents);
        }

        /// <summary>还剩多少条伤害事件没被客户端 HitConfirm（测试收敛性用）。</summary>
        public int UnconfirmedDamageCount()
        {
            var total = 0;
            foreach (var key in _unconfirmedDamage.Keys)
                total += _unconfirmedDamage[key].Count;
            return total;
        }

        void AddEntity(ServerEntity entity)
        {
            _entities.Add(entity);
            _entitiesById[entity.Id] = entity;
            // 保持按 id 升序：快照/命中结算顺序都不依赖插入顺序
            _entities.Sort((a, b) => a.Id.CompareTo(b.Id));
        }
    }
}
