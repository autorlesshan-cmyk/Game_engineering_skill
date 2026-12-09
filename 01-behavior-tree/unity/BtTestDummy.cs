using UnityEngine;

namespace DSH.BT.Unity
{
    /// <summary>验证用替身：可被选中、可受击。真实项目请换成自己的角色组件。</summary>
    public class BtTestDummy : MonoBehaviour, ITargetable, IHittable
    {
        public float hp = 100f;
        public bool IsAlive => hp > 0f;
        public bool IsSelectable => true;
        public Transform AimPoint => transform;

        public bool ApplyDamage(float amount, GameObject source)
        {
            if (!IsAlive) return false;
            hp -= amount;
            Debug.Log($"[BT] dummy took {amount}, hp={hp}");
            return true;
        }
    }
}
