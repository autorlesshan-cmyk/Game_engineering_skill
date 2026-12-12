using System.IO;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;

/// <summary>
/// 编辑器批处理：把 WbMultiData.cs 的盒体铺成场景（两层楼板/墙/窗/楼梯），
/// 然后打一个 headless 播放器。实测与走访在播放器里由 WbMulti.cs 完成。
///
///   Unity -batchmode -nographics -quit -projectPath &lt;proj&gt; \
///         -executeMethod BuildWbMulti.Run -logFile build.log
/// </summary>
public static class BuildWbMulti
{
    public static void Run()
    {
        Directory.CreateDirectory("Assets/Scenes");
        var scene = EditorSceneManager.NewScene(NewSceneSetup.EmptyScene, NewSceneMode.Single);
        var root = new GameObject("Whitebox").transform;

        var B = WbMultiData.Boxes;
        var N = WbMultiData.BoxNames;
        int count = 0;
        for (int i = 0; i < N.Length; i++)
        {
            int k = i * 6;
            float x0 = B[k], x1 = B[k + 1], z0 = B[k + 2], z1 = B[k + 3], y0 = B[k + 4], y1 = B[k + 5];
            float sx = x1 - x0, sy = y1 - y0, sz = z1 - z0;
            if (sx < 0.002f || sy < 0.002f || sz < 0.002f) continue;
            var g = GameObject.CreatePrimitive(PrimitiveType.Cube);
            g.name = N[i];
            g.transform.SetParent(root, false);
            g.transform.position = new Vector3((x0 + x1) / 2f, (y0 + y1) / 2f, (z0 + z1) / 2f);
            g.transform.localScale = new Vector3(sx, sy, sz);
            // 楼梯踏步只做可见几何：碰撞由斜坡代理承担（下楼梯胶囊会卡在踏步边缘）
            if (N[i].StartsWith("STAIR-") && !N[i].StartsWith("STAIR-RAIL"))
                UnityEngine.Object.DestroyImmediate(g.GetComponent<BoxCollider>());
            count++;
        }
        // ---- 楼梯碰撞代理（斜坡板） ----
        {
            var R = WbMultiData.StairRamp;
            float x0 = R[0], x1 = R[1], z0 = R[2], z1 = R[3], y0 = R[4], y1 = R[5], th = R[6];
            float dy = y1 - y0, dz = z1 - z0;
            float len = Mathf.Sqrt(dy * dy + dz * dz);
            float ang = Mathf.Atan2(dy, dz);
            Vector3 mid = new Vector3((x0 + x1) / 2f, (y0 + y1) / 2f, (z0 + z1) / 2f);
            Vector3 n = new Vector3(0, Mathf.Cos(ang), -Mathf.Sin(ang));
            var ramp = GameObject.CreatePrimitive(PrimitiveType.Cube);
            ramp.name = "STAIR-RAMP(碰撞代理)";
            ramp.transform.SetParent(root, false);
            ramp.transform.position = mid - n * (th / 2f);
            ramp.transform.rotation = Quaternion.Euler(-ang * Mathf.Rad2Deg, 0, 0);
            ramp.transform.localScale = new Vector3(x1 - x0, th, len);
            Debug.Log($"[BUILD] stair ramp ang={ang * Mathf.Rad2Deg:0.0}deg len={len:0.000}m");
        }
        var wb = new GameObject("WbMulti");
        wb.AddComponent<WbMulti>();

        EditorSceneManager.SaveScene(scene, "Assets/Scenes/WbMulti.unity");
        Debug.Log($"[BUILD] boxes={count}  scene=Assets/Scenes/WbMulti.unity");
        Debug.Log($"[BUILD] player_start=({WbMultiData.PlayerStart[0]:0.00},{WbMultiData.PlayerStart[1]:0.00},{WbMultiData.PlayerStart[2]:0.00})");

        PlayerSettings.productName = "wbmulti";
        PlayerSettings.companyName = "wb";
        PlayerSettings.SetManagedStrippingLevel(BuildTargetGroup.Standalone, ManagedStrippingLevel.Disabled);
        var r = BuildPipeline.BuildPlayer(new BuildPlayerOptions
        {
            scenes = new[] { "Assets/Scenes/WbMulti.unity" },
            locationPathName = "/tmp/wbmulti/WbMultiPlayer.app",
            target = BuildTarget.StandaloneOSX,
            options = BuildOptions.None
        });
        Debug.Log("BUILD RESULT: " + r.summary.result + " errors=" + r.summary.totalErrors);
        EditorApplication.Exit(r.summary.result == UnityEditor.Build.Reporting.BuildResult.Succeeded ? 0 : 1);
    }
}
