using System.Collections;
using DSH.Art;
using UnityEngine;

/// <summary>接入层自检：可见性门、挂点跟随、池化复位。用合成资源跑，不需要真实资产。</summary>
public class WiringProbe : MonoBehaviour
{
    int _fail;

    [RuntimeInitializeOnLoadMethod(RuntimeInitializeLoadType.AfterSceneLoad)]
    static void Boot() => new GameObject("WiringProbe").AddComponent<WiringProbe>();

    void Check(string name, bool ok, string detail = "")
    {
        if (!ok) _fail++;
        Debug.Log($"[WIRING] {(ok ? "PASS" : "FAIL")} {name} {detail}");
    }

    IEnumerator Start()
    {
        // ---------- 可见性门 ----------
        var go = GameObject.CreatePrimitive(PrimitiveType.Cube);
        go.name = "SyntheticMonster";
        var r = go.GetComponent<Renderer>();
        var original = VisibilityGate.CaptureAndHide(r);
        Check("入场即隐藏", !r.enabled && original);

        var visibleFrames = 0;
        var state = new VisibilityState();
        for (var i = 0; i < 10; i++)
        {
            yield return null;
            if (r.enabled) visibleFrames++;
        }
        Check("就绪前零可见帧", visibleFrames == 0, $"visible={visibleFrames}");

        var first = VisibilityGate.Apply(state, r, original);
        var second = VisibilityGate.Apply(state, r, original);
        Check("就绪后只显现一次", first && !second && r.enabled);
        yield return null;

        // ---------- 挂点 ----------
        var bone = new GameObject("Bone").transform;
        bone.position = new Vector3(1, 0, 0);
        var marker = new GameObject("Marker").AddComponent<AttachmentPoint>();
        marker.Parent = bone;
        marker.LocalOffset = new Vector3(0, 1, 0);
        marker.Sync();
        Check("挂点跟随父骨骼", Vector3.Distance(marker.transform.position, new Vector3(1, 1, 0)) < 1e-3,
            marker.transform.position.ToString());

        bone.position = new Vector3(2, 0, 0);
        yield return new WaitForEndOfFrame();
        Check("父骨骼移动后跟随", Vector3.Distance(marker.transform.position, new Vector3(2, 1, 0)) < 1e-3,
            marker.transform.position.ToString());

        // ---------- 池化复位 ----------
        var mat = new Material(Shader.Find("Standard") ?? Shader.Find("Diffuse"));
        mat.color = Color.white;
        r.material = mat;
        var block = new MaterialPropertyBlock();
        block.SetColor("_Color", Color.red);
        r.SetPropertyBlock(block);

        PoolReset.Reset(r, block, Color.white, null);
        var color = block.GetColor("_Color");
        Check("回池隐藏", !r.enabled);
        Check("材质属性复位", ColorApprox(color, Color.white), color.ToString());

        Debug.Log($"NODETEST WIRING: {( _fail == 0 ? "ALL PASS" : _fail + " FAILED")}");
        Application.Quit(_fail == 0 ? 0 : 1);
    }

    static bool ColorApprox(Color a, Color b) =>
        Mathf.Abs(a.r - b.r) < 1e-3f && Mathf.Abs(a.g - b.g) < 1e-3f && Mathf.Abs(a.b - b.b) < 1e-3f;
}
