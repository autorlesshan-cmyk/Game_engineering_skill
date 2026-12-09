using System;
using System.Collections.Generic;

namespace DSH.BT
{
    /// <summary>
    /// 技能执行器：按时间推进阶段、在指定时刻触发事件、支持打断与取消。
    /// 与引擎无关——宿主通过 ISkillHost 收到回调，自己决定播什么。
    /// </summary>
    public sealed class SkillRuntime
    {
        readonly ISkillHost _host;
        SkillDefinition _skill;
        int _phaseIndex;
        float _phaseElapsed;
        float _totalElapsed;
        bool _running;

        public SkillRuntime(ISkillHost host) { _host = host; }

        public SkillDefinition Current => _skill;
        public bool IsRunning => _running;
        public int PhaseIndex => _phaseIndex;
        public float Elapsed => _totalElapsed;
        public string CurrentPhaseName => _skill != null && _phaseIndex < _skill.Phases.Count ? _skill.Phases[_phaseIndex].Name : null;

        /// <summary>当前阶段剩余时间。</summary>
        public float PhaseRemaining => _skill != null && _phaseIndex < _skill.Phases.Count
            ? Math.Max(0f, _skill.Phases[_phaseIndex].Duration - _phaseElapsed)
            : 0f;

        public bool CanCancel() => _running && _skill != null && _skill.CancelableFrom >= 0f && _totalElapsed >= _skill.CancelableFrom;

        public void Start(SkillDefinition skill)
        {
            if (skill == null || skill.Phases.Count == 0) throw new ArgumentException("技能至少需要一个阶段");
            _skill = skill;
            _phaseIndex = 0;
            _phaseElapsed = 0f;
            _totalElapsed = 0f;
            _running = true;
            _host?.OnSkillStart(skill);
            _host?.OnPhaseEnter(skill, skill.Phases[0], 0);
            FireEvents(0f);
        }

        /// <summary>放弃技能（例如目标消失）。触发 OnSkillEnd(interrupted: true)。</summary>
        public void Interrupt()
        {
            if (!_running) return;
            var phase = _skill.Phases[_phaseIndex];
            _host?.OnPhaseExit(_skill, phase, _phaseIndex);
            _running = false;
            _host?.OnSkillEnd(_skill, true);
        }

        /// <summary>推进时间。返回技能是否仍在运行。</summary>
        public bool Tick(float deltaTime)
        {
            if (!_running || _skill == null) return false;

            var remaining = deltaTime;
            while (remaining > 0f && _running)
            {
                var phase = _skill.Phases[_phaseIndex];
                var phaseRemaining = phase.Duration - _phaseElapsed;
                var step = Math.Min(remaining, Math.Max(0f, phaseRemaining));

                _phaseElapsed += step;
                _totalElapsed += step;
                remaining -= step;

                FireEvents(_phaseElapsed);

                if (_phaseElapsed >= phase.Duration - 1e-4f)
                {
                    _host?.OnPhaseExit(_skill, phase, _phaseIndex);
                    _phaseIndex++;
                    _phaseElapsed = 0f;
                    if (_phaseIndex >= _skill.Phases.Count)
                    {
                        _running = false;
                        _host?.OnSkillEnd(_skill, false);
                        return false;
                    }
                    _host?.OnPhaseEnter(_skill, _skill.Phases[_phaseIndex], _phaseIndex);
                    FireEvents(0f);
                }
            }

            return _running;
        }

        void FireEvents(float upTo)
        {
            var phase = _skill.Phases[_phaseIndex];
            foreach (var e in phase.Events)
            {
                if (e.Fired) continue;
                if (e.At > upTo + 1e-4f) continue;
                e.Fired = true;
                if (e.Type == "move" && _host is ISkillMotionHost motion)
                {
                    motion.BeginSkillMotion(e.Num("distance", 0f), e.Num("duration", 0.2f));
                }
                _host?.OnSkillEvent(_skill, phase, e);
            }
        }

        /// <summary>复位（可重复使用同一份技能定义）。</summary>
        public void Reset()
        {
            _running = false;
            _phaseIndex = 0;
            _phaseElapsed = 0f;
            _totalElapsed = 0f;
            if (_skill == null) return;
            foreach (var p in _skill.Phases)
                foreach (var e in p.Events) e.Fired = false;
        }
    }

    /// <summary>
    /// 技能簿：一本簿子里放多个技能，各自记自己的冷却。
    ///
    /// 时间由宿主推进（`Tick(deltaTime)`），所以运行时依旧零依赖、可脱离引擎测试。
    /// 冷却语义（刻意选择，自测里钉住）：
    /// - 起算点是"本次施放结束"：正常收招时按技能总时长精确落点，被打断时按打断时刻；
    /// - 打断**也**进冷却——否则"打断→立刻重放"可以绕过冷却，等于没有冷却；
    /// - 重复调用 TryCast 不会重置/叠加冷却；只有真正开始一次施放才会。
    /// </summary>
    public sealed class SkillBook
    {
        readonly Dictionary<string, SkillDefinition> _defs = new Dictionary<string, SkillDefinition>();
        readonly Dictionary<string, float> _cooldownUntil = new Dictionary<string, float>();
        readonly Dictionary<string, float> _lastCastEnd = new Dictionary<string, float>();
        readonly SkillRuntime _runtime;
        float _now;

        public SkillBook(ISkillHost host) { _runtime = new SkillRuntime(host); }

        /// <summary>簿子自己的时钟（秒）。冷却按它计时，与引擎的 Time.time 无关。</summary>
        public float Now => _now;

        public int Count => _defs.Count;
        public bool IsRunning => _runtime.IsRunning;
        public SkillDefinition Current => _runtime.Current;
        public string CurrentSkillId => _runtime.Current != null ? _runtime.Current.Id : null;

        /// <summary>当前施放已经过的秒数；仅在 IsRunning 为 true 时有意义（用于对齐日志）。</summary>
        public float CurrentElapsed => _runtime.Elapsed;
        public string CurrentPhaseName => _runtime.CurrentPhaseName;

        public void Add(SkillDefinition def)
        {
            if (def == null) throw new ArgumentNullException(nameof(def));
            if (string.IsNullOrEmpty(def.Id)) throw new ArgumentException("技能缺少 id");
            _defs[def.Id] = def;
        }

        public void AddJson(string json) => Add(SkillParser.Parse(json));

        public bool HasSkill(string skillId) =>
            !string.IsNullOrEmpty(skillId) && _defs.ContainsKey(skillId);

        public bool TryGet(string skillId, out SkillDefinition def) => _defs.TryGetValue(skillId, out def);

        /// <summary>上次施放结束时刻；从未施放过返回 -1。</summary>
        public float LastCastEnd(string skillId) =>
            skillId != null && _lastCastEnd.TryGetValue(skillId, out var t) ? t : -1f;

        public bool IsCoolingDown(string skillId)
        {
            if (!_defs.TryGetValue(skillId, out var def)) return false;
            if (def.Cooldown <= 0f) return false;
            return _now < CooldownEnd(skillId) - 1e-4f;
        }

        public float GetSkillCooldownRemaining(string skillId)
        {
            if (!_defs.TryGetValue(skillId, out var def) || def.Cooldown <= 0f) return 0f;
            return Math.Max(0f, CooldownEnd(skillId) - _now);
        }

        public float CooldownEnd(string skillId) =>
            skillId != null && _cooldownUntil.TryGetValue(skillId, out var end) ? end : 0f;

        /// <summary>此刻能否施放：技能存在、没有正在施放、不在冷却。</summary>
        public bool CanCast(string skillId) =>
            HasSkill(skillId) && !_runtime.IsRunning && !IsCoolingDown(skillId);

        /// <summary>尝试施放。冷却中/不存在/正在施放都返回 false，且不改变任何冷却账目。</summary>
        public bool TryCast(string skillId, object target = null)
        {
            if (!CanCast(skillId)) return false;
            _runtime.Reset();
            _runtime.Start(_defs[skillId]);
            return true;
        }

        /// <summary>打断当前技能；冷却从打断时刻起算（见类型注释）。</summary>
        public void Interrupt()
        {
            if (!_runtime.IsRunning) return;
            var def = _runtime.Current;
            _runtime.Interrupt();
            MarkCastEnd(def, _now);
        }

        /// <summary>
        /// 推进时钟；有技能在跑就同时推进技能。
        /// 正常结束时把冷却起算点精确落在技能真正的结束时刻（而不是本帧末尾），
        /// 这样大步长 Tick 也不会凭空多出冷却。
        /// </summary>
        public void Tick(float deltaTime)
        {
            if (deltaTime < 0f) deltaTime = 0f;

            if (!_runtime.IsRunning || _runtime.Current == null)
            {
                _now += deltaTime;
                return;
            }

            var def = _runtime.Current;
            var remaining = Math.Max(0f, def.TotalDuration - _runtime.Elapsed);
            var consumed = Math.Min(deltaTime, remaining);
            var overshoot = deltaTime - consumed;

            _now += deltaTime;
            _runtime.Tick(deltaTime);
            if (!_runtime.IsRunning) MarkCastEnd(def, _now - overshoot);
        }

        void MarkCastEnd(SkillDefinition def, float endTime)
        {
            if (def == null) return;
            _lastCastEnd[def.Id] = endTime;
            _cooldownUntil[def.Id] = endTime + Math.Max(0f, def.Cooldown);
        }

        /// <summary>清空时钟与冷却记录（技能定义保留）。</summary>
        public void Reset()
        {
            _runtime.Reset();
            _cooldownUntil.Clear();
            _lastCastEnd.Clear();
            _now = 0f;
        }
    }

    /// <summary>技能 JSON 解析。格式见 skill/README.md。</summary>
    public static class SkillParser
    {
        public static SkillDefinition Parse(string json)
        {
            var root = BtJson.Obj(BtJson.Parse(json));
            if (root == null) throw new FormatException("技能根必须是对象");

            var def = new SkillDefinition
            {
                Id = BtJson.Str(root.ContainsKey("id") ? root["id"] : null, "skill"),
                Name = BtJson.Str(root.ContainsKey("name") ? root["name"] : null, "skill"),
                AnimClip = BtJson.Str(root.ContainsKey("animClip") ? root["animClip"] : null, null),
                AnimEnd = (float)BtJson.Num(root.ContainsKey("animEnd") ? root["animEnd"] : null, 1),
                CancelableFrom = (float)BtJson.Num(root.ContainsKey("cancelableFrom") ? root["cancelableFrom"] : null, -1),
                Cooldown = (float)BtJson.Num(root.ContainsKey("cooldown") ? root["cooldown"] : null, 0)
            };
            if (def.Cooldown < 0f) throw new FormatException($"技能 {def.Id} 的 cooldown 不能为负：{def.Cooldown}");
            if (float.IsNaN(def.AnimEnd) || float.IsInfinity(def.AnimEnd))
                throw new FormatException($"技能 {def.Id} 的 animEnd 必须是 [0,1] 内的数字：{def.AnimEnd}");
            if (def.AnimEnd < 0f || def.AnimEnd > 1f)
                throw new FormatException($"技能 {def.Id} 的 animEnd 必须在 [0,1] 内：{def.AnimEnd}");

            var phases = BtJson.Arr(root.ContainsKey("phases") ? root["phases"] : null);
            if (phases == null || phases.Count == 0) throw new FormatException("技能缺少 phases");

            foreach (var p in phases)
            {
                var po = BtJson.Obj(p);
                var phase = new SkillPhase
                {
                    Name = BtJson.Str(po.ContainsKey("name") ? po["name"] : null, "phase"),
                    Duration = (float)BtJson.Num(po.ContainsKey("duration") ? po["duration"] : null, 0)
                };
                if (phase.Duration <= 0f) throw new FormatException($"阶段 {phase.Name} 时长必须大于 0");

                var evts = BtJson.Arr(po.ContainsKey("events") ? po["events"] : null);
                if (evts != null)
                {
                    foreach (var e in evts)
                    {
                        var eo = BtJson.Obj(e);
                        var evt = new SkillEvent
                        {
                            Type = BtJson.Str(eo.ContainsKey("type") ? eo["type"] : null),
                            At = (float)BtJson.Num(eo.ContainsKey("at") ? eo["at"] : null, 0)
                        };
                        if (string.IsNullOrEmpty(evt.Type)) throw new FormatException($"阶段 {phase.Name} 有事件缺少 type");
                        if (evt.At > phase.Duration + 1e-4f) throw new FormatException($"事件 {evt.Type} 的 at={evt.At} 超出阶段时长 {phase.Duration}");
                        if (eo.ContainsKey("args")) evt.Args = BtJson.Obj(eo["args"]);
                        phase.Events.Add(evt);
                    }
                }
                def.Phases.Add(phase);
            }
            return def;
        }
    }
}
