using UnityEngine;

namespace DSH.Art
{
    /// <summary>可见性门：声明 → 入场隐藏 → 就绪后只显现一次。</summary>
    public static class VisibilityGate
    {
        /// <summary>在创建/入场时调用，把渲染器关掉，并记录原始状态。</summary>
        public static bool CaptureAndHide(Renderer r)
        {
            if (r == null) return false;
            var original = r.enabled;
            r.enabled = false;
            return original;
        }

        /// <summary>资源就绪后调用；只应生效一次。返回是否真的发生了一次显现。</summary>
        public static bool Apply(VisibilityState state, Renderer r, bool originalEnabled)
        {
            if (state.Applied || r == null) return false;
            state.Applied = true;
            r.enabled = originalEnabled;   // 恢复原始状态，而不是一律打开
            return true;
        }
    }

    /// <summary>用类而不是结构体：结构体按值传递，Applied 不会写回调用方。</summary>
    public sealed class VisibilityState
    {
        public bool Applied;
    }

    /// <summary>挂点：跟随父骨骼，并保持局部偏移。</summary>
    public sealed class AttachmentPoint : MonoBehaviour
    {
        public Transform Parent;
        public Vector3 LocalOffset;
        public Quaternion LocalRotation = Quaternion.identity;
        public float Scale = 1f;

        void LateUpdate() => Sync();

        public void Sync()
        {
            if (Parent == null) return;
            transform.position = Parent.TransformPoint(LocalOffset);
            transform.rotation = Parent.rotation * LocalRotation;
            transform.localScale = Vector3.one * Scale;
        }
    }

    /// <summary>池化对象复位：渲染状态、材质颜色、动画状态。</summary>
    public static class PoolReset
    {
        public static void Reset(Renderer r, MaterialPropertyBlock block, Color originalColor, Animator animator)
        {
            if (r != null)
            {
                r.enabled = false;          // 回池先隐藏
                r.SetPropertyBlock(block);  // 复位材质属性块
            }
            if (block != null) block.SetColor("_Color", originalColor);
            if (animator != null)
            {
                animator.Rebind();
                animator.Update(0f);
            }
        }
    }
}
