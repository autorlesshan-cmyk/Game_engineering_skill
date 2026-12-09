using System.Collections.Generic;
using BehaviorDesigner.Runtime;
using BehaviorDesigner.Runtime.Tasks;
using DSH.AI;
using DSH.AI.BD;
using UnityEngine;

public static class NodeSmoke
{
    static int _fail;

    public static void Run()
    {
        SelectPicksHighest();
        SelectKeepsValidCurrent();
        SelectClearsInvalid();
        ValidRejectsDead();
        LockReleasesOnInvalid();
        CastSkillReturnsSuccess();
        EnterHitStunZeroDuration();
        HitBoxHitsTarget();
        OnDeathStopsTree();
        Debug.Log($"NODETEST: done, failures={_fail}");
    }

    static GameObject Target(string name, float threat, GameObject monster, bool alive = true, bool selectable = true)
    {
        var go = new GameObject(name);
        go.transform.position = monster.transform.position + Vector3.forward * 3f;
        var t = go.AddComponent<SmokeTarget>();
        t.alive = alive; t.selectable = selectable;
        return go;
    }

    static (GameObject go, ThreatTable table, BehaviorTree bt) MakeMonster()
    {
        var go = new GameObject("monster");
        var table = go.AddComponent<ThreatTable>();
        table.decayPerSecond = 0f;
        table.maxRange = 100f;
        var bt = go.AddComponent<BehaviorTree>();
        return (go, table, bt);
    }

    static void Check(string name, bool ok, string detail = "")
    {
        if (!ok) _fail++;
        Debug.Log($"NODETEST {name}: {(ok ? "PASS" : "FAIL")} {detail}");
    }

    static void SelectPicksHighest()
    {
        var (m, table, bt) = MakeMonster();
        var a = Target("a", 10, m); var b = Target("b", 50, m);
        table.Add(a, 10); table.Add(b, 50);
        var task = new SelectTargetByThreat { currentTarget = new SharedGameObject() };
        task.Owner = bt; task.GameObject = m;
        task.OnStart();
        var st = task.OnUpdate();
        Check("SelectPicksHighest", st == TaskStatus.Success && task.currentTarget.Value == b,
            $"status={st} target={(task.currentTarget.Value ? task.currentTarget.Value.name : "null")}");
    }

    static void SelectKeepsValidCurrent()
    {
        var (m, table, bt) = MakeMonster();
        var a = Target("a", 10, m); var b = Target("b", 50, m);
        table.Add(a, 10); table.Add(b, 50);
        var task = new SelectTargetByThreat
        {
            currentTarget = new SharedGameObject { Value = a },
            keepCurrentIfValid = new SharedBool { Value = true }
        };
        task.Owner = bt; task.GameObject = m;
        task.OnStart();
        var st = task.OnUpdate();
        Check("SelectKeepsValidCurrent", st == TaskStatus.Success && task.currentTarget.Value == a,
            $"target={(task.currentTarget.Value ? task.currentTarget.Value.name : "null")}");
    }

    static void SelectClearsInvalid()
    {
        var (m, table, bt) = MakeMonster();
        var a = Target("a", 10, m, alive: false);
        table.Add(a, 10);
        var task = new SelectTargetByThreat { currentTarget = new SharedGameObject() };
        task.Owner = bt; task.GameObject = m;
        task.OnStart();
        var st = task.OnUpdate();
        Check("SelectClearsInvalid", st == TaskStatus.Failure && task.currentTarget.Value == null, $"status={st}");
    }

    static void ValidRejectsDead()
    {
        var (m, _, bt) = MakeMonster();
        var dead = Target("dead", 0, m, alive: false);
        var task = new IsTargetValid { target = new SharedGameObject { Value = dead } };
        task.Owner = bt; task.GameObject = m;
        Check("ValidRejectsDead", task.OnUpdate() == TaskStatus.Failure);
    }

    static void LockReleasesOnInvalid()
    {
        var (m, _, bt) = MakeMonster();
        var t = Target("t", 0, m, alive: false);
        var locked = new SharedBool { Value = true };
        var task = new LockTarget
        {
            target = new SharedGameObject { Value = t },
            isLocked = locked,
            autoUnlockOnInvalid = new SharedBool { Value = true }
        };
        task.Owner = bt; task.GameObject = m;
        task.OnStart();
        var st = task.OnUpdate();
        Check("LockReleasesOnInvalid", st == TaskStatus.Success && !locked.Value, $"status={st} locked={locked.Value}");
    }
    static void CastSkillReturnsSuccess()
    {
        var (m, _, bt) = MakeMonster();
        m.AddComponent<SmokeCaster>();
        var task = new CastSkill { skillId = new SharedString { Value = "s1" }, target = new SharedGameObject { Value = m } };
        task.Owner = bt; task.GameObject = m;
        task.OnStart();
        Check("CastSkillReturnsSuccess", task.OnUpdate() == TaskStatus.Success);
    }

    static void EnterHitStunZeroDuration()
    {
        var (m, _, bt) = MakeMonster();
        m.AddComponent<SmokeStunnable>();
        var task = new EnterHitStun { duration = new SharedFloat { Value = 0f } };
        task.Owner = bt; task.GameObject = m;
        task.OnStart();
        Check("EnterHitStunZeroDuration", task.OnUpdate() == TaskStatus.Success);
    }

    static void HitBoxHitsTarget()
    {
        var (m, _, bt) = MakeMonster();
        var hit = new GameObject("hittable");
        hit.transform.position = m.transform.position + m.transform.forward * 1f;
        hit.AddComponent<SphereCollider>();
        hit.AddComponent<SmokeHittable>();
        var task = new HitBox
        {
            radius = new SharedFloat { Value = 1.5f },
            forwardOffset = new SharedFloat { Value = 1f },
            damage = new SharedFloat { Value = 1f },
            maxTargets = new SharedInt { Value = 4 },
            didHit = new SharedBool()
        };
        task.Owner = bt; task.GameObject = m;
        var st = task.OnUpdate();
        Check("HitBoxHitsTarget", st == TaskStatus.Success && task.didHit.Value, $"status={st} didHit={task.didHit.Value}");
    }

    static void OnDeathStopsTree()
    {
        var (m, _, bt) = MakeMonster();
        m.AddComponent<SmokeHittable>();
        var task = new OnDeath { disableColliders = new SharedBool { Value = false } };
        task.Owner = bt; task.GameObject = m;
        var st = task.OnUpdate();
        Check("OnDeathStopsTree", st == TaskStatus.Success);
    }

    public class SmokeCaster : MonoBehaviour, ISkillCaster
    {
        public bool CanCast(string id) => true;
        public bool Cast(string id, Transform t) => true;
        public bool IsCasting => false;
    }

    public class SmokeStunnable : MonoBehaviour, IStunnable
    {
        public void EnterStun(float s) { }
        public bool IsStunned => false;
    }

    public class SmokeHittable : MonoBehaviour, IHittable
    {
        public bool ApplyDamage(float amount, GameObject src) => true;
        public void OnDeath() { }
    }

    public class SmokeTarget : MonoBehaviour, ITargetable
    {
        public bool alive = true;
        public bool selectable = true;
        public bool IsAlive => alive;
        public bool IsSelectable => selectable;
        public Transform AimPoint => transform;
    }
}
