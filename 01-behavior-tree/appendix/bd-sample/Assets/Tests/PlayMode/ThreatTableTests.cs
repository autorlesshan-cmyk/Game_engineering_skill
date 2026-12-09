using System.Collections;
using NUnit.Framework;
using UnityEngine;
using UnityEngine.TestTools;
using DSH.AI;

namespace DSH.AI.Tests
{
    /// <summary>
    /// 只测数据层（ThreatTable），不依赖 Behavior Designer。
    /// 行为树层的测试需要在真实工程里搭建场景，见 docs/verification-checklist.md 的 V2–V7。
    /// </summary>
    public class ThreatTableTests
    {
        private GameObject _monster;
        private ThreatTable _table;

        [SetUp]
        public void SetUp()
        {
            _monster = new GameObject("monster");
            _table = _monster.AddComponent<ThreatTable>();
            _table.decayPerSecond = 0f;
            _table.maxRange = 100f;
        }

        [TearDown]
        public void TearDown()
        {
            Object.DestroyImmediate(_monster);
        }

        private GameObject MakeTarget(string name, bool alive = true, bool selectable = true)
        {
            var go = new GameObject(name);
            go.transform.position = _monster.transform.position + Vector3.forward * 3f;
            go.AddComponent<FakeTarget>().alive = alive;
            go.AddComponent<FakeTarget>().selectable = selectable;
            return go;
        }

        [Test]
        public void AddAccumulatesAndCapsByRange()
        {
            var a = MakeTarget("a");
            _table.Add(a, 10f);
            _table.Add(a, 5f);
            Assert.AreEqual(15f, _table.Get(a), 0.01f);

            var far = new GameObject("far");
            far.transform.position = _monster.transform.position + Vector3.forward * 500f;
            _table.Add(far, 100f);
            Assert.AreEqual(0f, _table.Get(far), 0.01f);
        }

        [Test]
        public void HighestIgnoresDeadOrUnselectable()
        {
            var a = MakeTarget("a");
            var b = MakeTarget("b");
            _table.Add(a, 10f);
            _table.Add(b, 50f);

            Assert.AreEqual(b, _table.GetHighest());

            b.GetComponent<FakeTarget>().alive = false;
            Assert.AreEqual(a, _table.GetHighest());
        }

        [UnityTest]
        public IEnumerator DecayRemovesEntryOverTime()
        {
            _table.decayPerSecond = 100f;
            var a = MakeTarget("a");
            _table.Add(a, 10f);

            yield return new WaitForSeconds(0.2f);

            Assert.AreEqual(0f, _table.Get(a), 0.01f);
        }
    }

    /// <summary>测试替身：实现 ITargetable 的最小目标。</summary>
    public class FakeTarget : MonoBehaviour, ITargetable
    {
        public bool alive = true;
        public bool selectable = true;

        public bool IsAlive => alive;
        public bool IsSelectable => selectable;
        public Transform AimPoint => transform;
    }
}
