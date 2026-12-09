using UnityEngine;

namespace DSH.AI
{
    /// <summary>
    /// 目标槽：让行为树节点不必绑定 SharedVariable 也能写入当前目标。
    /// 挂在怪物身上即可；节点会优先用 SharedVariable，没有就退回这里。
    /// </summary>
    public class TargetSlot : MonoBehaviour
    {
        public GameObject currentTarget;

        public GameObject Get() => currentTarget;

        public void Set(GameObject value)
        {
            if (currentTarget != value)
                currentTarget = value;
        }

        public void Clear() => currentTarget = null;
    }
}
