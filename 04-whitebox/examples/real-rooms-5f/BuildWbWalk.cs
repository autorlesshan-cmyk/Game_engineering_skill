using System.IO;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;

/// <summary>
/// 生成 Play 走访场景：整层白盒（75 个碰撞体）+ 一个 CharacterController 角色。
/// 场景里角色参数按题设：radius 0.3 / height 1.8 / 脚底 y=0.1。
/// 然后直接 Build 成播放器，headless 跑 WbWalkthrough。
/// </summary>
public static class BuildWbWalk
{
    static float Wx(float x) => x / 1000f - 7.43f;
    static float Wz(float z) => z / 1000f - 11.6435f;

    static void Box(Transform parent, string n, Vector3 c, Vector3 s)
    {
        var g = GameObject.CreatePrimitive(PrimitiveType.Cube);
        g.name = n;
        g.transform.SetParent(parent, false);
        g.transform.position = c;
        g.transform.localScale = s;
    }

    static void Floor(Transform parent, string n, float x0, float x1, float z0, float z1)
    {
        Box(parent, n, new Vector3(Wx((x0 + x1) / 2f), -0.1f, Wz((z0 + z1) / 2f)),
            new Vector3((x1 - x0) / 1000f, 0.2f, (z1 - z0) / 1000f));
    }

    public static void Run()
    {
        Directory.CreateDirectory("Assets/Scenes");
        var scene = EditorSceneManager.NewScene(NewSceneSetup.EmptyScene, NewSceneMode.Single);
        var root = new GameObject("Whitebox").transform;

        Floor(root, "Floor_L", 0, 10423, -995, 9927);
        Floor(root, "Floor_R", 10187, 14865, 0, 12995);
        Floor(root, "Floor_U", 1626, 7853, 9631, 22292);
        Floor(root, "Floor_M", 7853, 10430, -995, 12746);
        Floor(root, "Floor_Landing", 7850, 10500, 12746, 13450);

        var B = WbRoomsData.Boxes;
        var N = WbRoomsData.BoxNames;
        int walls = 0;
        for (int i = 0; i < N.Length; i++)
        {
            int k = i * 6;
            float x0 = B[k], x1 = B[k + 1], z0 = B[k + 2], z1 = B[k + 3], y0 = B[k + 4], y1 = B[k + 5];
            if ((x1 - x0) * (y1 - y0) * (z1 - z0) < 1e-6f) continue;
            Box(root, N[i], new Vector3(Wx((x0 + x1) / 2f), (y0 + y1) / 2000f, Wz((z0 + z1) / 2f)),
                new Vector3((x1 - x0) / 1000f, (y1 - y0) / 1000f, (z1 - z0) / 1000f));
            walls++;
        }

        var R4 = WbRoomsData.Rooms;
        var RN = WbRoomsData.RoomNames;
        for (int i = 0; i < RN.Length; i++)
        {
            int k = i * 4;
            var g = new GameObject("ROOM_" + RN[i]);
            g.transform.SetParent(root, false);
            g.transform.position = new Vector3(Wx((R4[k] + R4[k + 1]) / 2f), 0.02f, Wz((R4[k + 2] + R4[k + 3]) / 2f));
        }

        // 角色：入户门外公共走道，脚底 y=0.1
        var player = new GameObject("Player_CC");
        player.transform.position = new Vector3(Wx(8977), 0.1f, Wz(13400));
        var cc = player.AddComponent<CharacterController>();
        cc.radius = 0.3f;
        cc.height = 1.8f;
        cc.center = new Vector3(0, 0.9f, 0);
        cc.skinWidth = 0.08f;
        cc.stepOffset = 0.25f;
        cc.slopeLimit = 45f;

        var walker = new GameObject("Walkthrough");
        walker.AddComponent<WbWalkthrough>();

        EditorSceneManager.SaveScene(scene, "Assets/Scenes/WbWalkthrough.unity");
        Debug.Log($"WALK SCENE: walls={walls} scene=Assets/Scenes/WbWalkthrough.unity");
        Debug.Log($"WALK CC: radius={cc.radius} height={cc.height} pos={player.transform.position}");

        PlayerSettings.productName = "wbwalk";
        PlayerSettings.companyName = "wb";
        PlayerSettings.SetManagedStrippingLevel(BuildTargetGroup.Standalone, ManagedStrippingLevel.Disabled);

        var r = BuildPipeline.BuildPlayer(new BuildPlayerOptions
        {
            scenes = new[] { "Assets/Scenes/WbWalkthrough.unity" },
            locationPathName = "/tmp/wbwalk-player.app",
            target = BuildTarget.StandaloneOSX,
            options = BuildOptions.None
        });
        Debug.Log("WALK BUILD: " + r.summary.result + " errors=" + r.summary.totalErrors);
        EditorApplication.Exit(r.summary.result == UnityEditor.Build.Reporting.BuildResult.Succeeded ? 0 : 1);
    }
}
