using System.IO;
using System.Text;
using UnityEngine;
using UnityEngine.AI;
using UnityEditor;
using UnityEditor.Animations;
using UnityEditor.Build.Reporting;
using UnityEditor.SceneManagement;
using DSH.BT.Unity;

/// <summary>
/// 验证场景构建器（真实 9CG_Archer 资产）：
/// - BuildSwarm：8 只怪围成一圈 + 中间目标，树 ReactiveSelector[Guard(SelectTarget,
///   Sequence[MoveToTarget, CastBestSkill]), Patrol]，无头跑 30s；
/// - BuildAnimEnd：单怪 + skill_a(animEnd=0.4)，验证收招切回 Idle 时的动画归一化进度。
///
/// 这两个场景是验证脚手架，不属于运行时；路径按本机 /tmp 工程写死。
/// </summary>
public static class BuildSwarm
{
    const string ArcherFbx = "Assets/Archer/9CG_Archer.fbx";
    const string ControllerPath = "Assets/Archer/Monster.controller";
    const string PrefabPath = "Assets/Prefabs/9CG_Archer.prefab";
    const string SwarmScene = "Assets/Scenes/Swarm.unity";
    const string SwarmTree = "Assets/Resources/Trees/swarm.json";
    const string SkillA = "Assets/Resources/Skills/skill_a.json";
    const string PlayerPath = "/tmp/archer-swarm.app";

    const string SwarmTreeJson = @"{
  ""name"": ""swarm_ring"",
  ""root"": {
    ""type"": ""ReactiveSelector"",
    ""children"": [
      {
        ""type"": ""Guard"",
        ""children"": [
          { ""type"": ""SelectTarget"" },
          {
            ""type"": ""Sequence"",
            ""children"": [
              { ""type"": ""MoveToTarget"", ""args"": { ""stopDistance"": 1.8 } },
              { ""type"": ""CastBestSkill"", ""args"": { ""skills"": [ ""skill_a"" ] } }
            ]
          }
        ]
      },
      { ""type"": ""Patrol"", ""args"": { ""arriveDistance"": 1.0 } }
    ]
  }
}";

    [MenuItem("DSH/Build Swarm E2E")]
    public static void Build()
    {
        try
        {
            AssetDatabase.Refresh();
            var controller = EnsureController();
            var prefab = CreateArcherPrefab(controller);
            var tree = EnsureTextAsset(SwarmTree, SwarmTreeJson);

            var scene = EditorSceneManager.NewScene(NewSceneSetup.EmptyScene, NewSceneMode.Single);
            MakeEnvironment(new Vector3(0f, 0f, 0f));

            var agents = new BtUnityAgent[8];
            for (var i = 0; i < 8; i++)
            {
                var angle = i * Mathf.PI * 2f / 8f;
                var pos = new Vector3(Mathf.Cos(angle) * 7f, 0f, Mathf.Sin(angle) * 7f);
                var go = (GameObject)PrefabUtility.InstantiatePrefab(prefab);
                go.name = $"Monster_{i + 1}";
                go.transform.position = pos;
                go.transform.rotation = Quaternion.LookRotation(-pos, Vector3.up);

                var agent = go.GetComponent<BtUnityAgent>();
                // 8 只怪各自每帧都会打冷却日志，长跑会淹没证据；用计数器和探针汇总。
                agent.logDecisions = false;
                agent.drawThreatGizmos = false;
                agent.moveSpeed = 3.5f;
                agent.skillJsonList = new[] { LoadAsset<TextAsset>(SkillA) };

                var runner = go.GetComponent<BtRunnerBehaviour>();
                runner.treeJson = tree;
                agents[i] = agent;
            }

            var dummy = MakeTarget(new Vector3(0f, 0f, 0f), 100000f);
            var probeGo = new GameObject("SwarmProbe");
            var probe = probeGo.AddComponent<SwarmProbe>();
            probe.seconds = 30f;
            probe.agents = agents;
            probe.target = dummy.transform;
            probe.seedThreat = true;
            probe.seedThreatAmount = 1000f;

            EditorSceneManager.SaveScene(scene, SwarmScene);
            Debug.Log($"[BUILD] swarm scene saved {SwarmScene} agents={agents.Length}");
            BuildAndExit(SwarmScene, PlayerPath);
        }
        catch (System.Exception e)
        {
            Debug.LogError("[BUILD] swarm failed: " + e);
            EditorApplication.Exit(1);
        }
    }

    internal static AnimatorController EnsureController()
    {
        var existing = AssetDatabase.LoadAssetAtPath<AnimatorController>(ControllerPath);
        if (existing != null) return existing;

        var idle = AssetDatabase.LoadAssetAtPath<AnimationClip>("Assets/Anims/Idle.anim");
        var attack = AssetDatabase.LoadAssetAtPath<AnimationClip>("Assets/Anims/Combo_Attack_02_All.anim");
        if (idle == null || attack == null) throw new System.Exception("缺少 Assets/Anims 下的 Idle / Combo_Attack_02_All 剪辑");

        EnsureFolder("Assets/Archer");
        var controller = AnimatorController.CreateAnimatorControllerAtPath(ControllerPath);
        var idleState = controller.AddMotion(idle);
        idleState.name = "idle";
        var attackState = controller.AddMotion(attack);
        attackState.name = "attack";
        controller.layers[0].stateMachine.defaultState = idleState;
        AssetDatabase.SaveAssets();
        Debug.Log($"[BUILD] controller built {ControllerPath}: idle={idle.length:0.000}s attack={attack.length:0.000}s");
        return controller;
    }

    internal static GameObject CreateArcherPrefab(AnimatorController controller)
    {
        EnsureFolder("Assets/Prefabs");
        // 预制的 runner 先指向 swarm 树；单怪场景实例化后再覆盖成自己的树。
        EnsureTextAsset(SwarmTree, SwarmTreeJson);
        var root = new GameObject("9CG_Archer");

        var modelAsset = AssetDatabase.LoadAssetAtPath<GameObject>(ArcherFbx);
        if (modelAsset == null) throw new System.Exception("缺少模型 " + ArcherFbx);
        var model = (GameObject)Object.Instantiate(modelAsset);
        model.name = "9CG_ArcherModel";
        model.transform.SetParent(root.transform, false);

        // Animator 挂在模型上：Avatar 骨骼路径相对模型根，挂父节点会绑定失败。
        var animator = model.GetComponent<Animator>();
        if (animator == null) animator = model.AddComponent<Animator>();
        animator.runtimeAnimatorController = controller;
        animator.applyRootMotion = false;

        root.AddComponent<NavMeshAgent>();
        var agent = root.AddComponent<BtUnityAgent>();
        agent.logDecisions = false;
        agent.drawThreatGizmos = false;
        agent.skillJsonList = new[] { LoadAsset<TextAsset>(SkillA) };

        var runner = root.AddComponent<BtRunnerBehaviour>();
        runner.treeJson = LoadAsset<TextAsset>(SwarmTree);

        var prefab = PrefabUtility.SaveAsPrefabAsset(root, PrefabPath);
        Object.DestroyImmediate(root);
        Debug.Log($"[BUILD] prefab saved {PrefabPath}");
        return prefab;
    }

    internal static GameObject MakeEnvironment(Vector3 center)
    {
        var ground = GameObject.CreatePrimitive(PrimitiveType.Plane);
        ground.name = "Ground";
        ground.transform.position = center;
        ground.transform.localScale = new Vector3(5f, 1f, 5f);

        var lightGo = new GameObject("Light");
        var light = lightGo.AddComponent<Light>();
        light.type = LightType.Directional;
        lightGo.transform.rotation = Quaternion.Euler(50f, -30f, 0f);
        return ground;
    }

    internal static GameObject MakeTarget(Vector3 pos, float hp)
    {
        var dummy = new GameObject("Dummy");
        dummy.transform.position = pos;
        var col = dummy.AddComponent<CapsuleCollider>();
        col.height = 2f;
        col.radius = 0.5f;
        var dh = dummy.AddComponent<BtTestDummy>();
        dh.hp = hp;
        return dummy;
    }

    internal static void BuildAndExit(string scenePath, string playerPath)
    {
        EditorBuildSettings.scenes = new[] { new EditorBuildSettingsScene(scenePath, true) };
        var report = BuildPipeline.BuildPlayer(new BuildPlayerOptions
        {
            scenes = new[] { scenePath },
            locationPathName = playerPath,
            target = BuildTarget.StandaloneOSX,
            options = BuildOptions.None
        });
        Debug.Log($"[BUILD] result={report.summary.result} errors={report.summary.totalErrors} size={report.summary.totalSize}");
        EditorApplication.Exit(report.summary.result == BuildResult.Succeeded ? 0 : 1);
    }

    internal static TextAsset EnsureTextAsset(string assetPath, string content)
    {
        var full = Path.GetFullPath(assetPath);
        var dir = Path.GetDirectoryName(full);
        if (!string.IsNullOrEmpty(dir)) Directory.CreateDirectory(dir);
        File.WriteAllText(full, content, new UTF8Encoding(false));
        AssetDatabase.ImportAsset(assetPath, ImportAssetOptions.ForceUpdate);
        var asset = AssetDatabase.LoadAssetAtPath<TextAsset>(assetPath);
        if (asset == null) throw new System.Exception("写入 TextAsset 失败: " + assetPath);
        return asset;
    }

    internal static T LoadAsset<T>(string path) where T : Object
    {
        var asset = AssetDatabase.LoadAssetAtPath<T>(path);
        if (asset == null) throw new System.Exception("资源加载失败: " + path);
        return asset;
    }

    internal static void EnsureFolder(string path)
    {
        if (string.IsNullOrEmpty(path) || AssetDatabase.IsValidFolder(path)) return;
        var parent = Path.GetDirectoryName(path).Replace('\\', '/');
        var leaf = Path.GetFileName(path);
        EnsureFolder(parent);
        AssetDatabase.CreateFolder(parent, leaf);
    }
}

/// <summary>单怪动画覆盖验证：skill_a 的 animEnd=0.4，日志看切回 Idle 时的归一化进度。</summary>
public static class BuildAnimEnd
{
    const string ScenePath = "Assets/Scenes/AnimEnd.unity";
    const string TreePath = "Assets/Resources/Trees/animend.json";
    const string SkillA = "Assets/Resources/Skills/skill_a.json";
    const string PlayerPath = "/tmp/archer-animend.app";

    const string AnimEndTreeJson = @"{
  ""name"": ""animend_probe"",
  ""root"": { ""type"": ""CastSkill"", ""args"": { ""skill"": ""skill_a"" } }
}";

    [MenuItem("DSH/Build AnimEnd E2E")]
    public static void Build()
    {
        try
        {
            AssetDatabase.Refresh();
            var controller = BuildSwarm.EnsureController();
            var prefab = BuildSwarm.CreateArcherPrefab(controller);
            var tree = BuildSwarm.EnsureTextAsset(TreePath, AnimEndTreeJson);

            var scene = EditorSceneManager.NewScene(NewSceneSetup.EmptyScene, NewSceneMode.Single);
            BuildSwarm.MakeEnvironment(Vector3.zero);

            var archer = (GameObject)PrefabUtility.InstantiatePrefab(prefab);
            archer.name = "Archer";
            archer.transform.position = Vector3.zero;
            archer.transform.rotation = Quaternion.LookRotation(Vector3.forward, Vector3.up);

            var agent = archer.GetComponent<BtUnityAgent>();
            // animEnd defer/switch 是独立的关键日志；关掉逐帧决策日志，证据只留关键行。
            agent.logDecisions = false;
            agent.drawThreatGizmos = false;
            agent.skillJsonList = new[] { BuildSwarm.LoadAsset<TextAsset>(SkillA) };

            var runner = archer.GetComponent<BtRunnerBehaviour>();
            runner.treeJson = tree;

            var dummy = BuildSwarm.MakeTarget(new Vector3(0f, 0f, 3f), 100000f);

            var probe = archer.AddComponent<AnimEndProbe>();
            probe.seconds = 6f;
            probe.animator = archer.GetComponentInChildren<Animator>();
            probe.agent = agent;

            EditorSceneManager.SaveScene(scene, ScenePath);
            Debug.Log($"[BUILD] animEnd scene saved {ScenePath} skill={SkillA}");
            BuildSwarm.BuildAndExit(ScenePath, PlayerPath);
        }
        catch (System.Exception e)
        {
            Debug.LogError("[BUILD] animEnd failed: " + e);
            EditorApplication.Exit(1);
        }
    }
}
