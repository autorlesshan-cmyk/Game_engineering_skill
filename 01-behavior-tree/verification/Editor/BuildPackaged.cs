using System.IO;
using UnityEngine;
using UnityEngine.AI;
using UnityEditor;
using UnityEditor.Animations;
using UnityEditor.Build.Reporting;
using UnityEditor.SceneManagement;
using DSH.BT.Unity;

/// <summary>
/// 打包后 Resources 加载验证：树与技能只按 Resources 路径加载，场景和预制体里
/// 不写内联 JSON、也不拖 TextAsset 引用。8 只怪 + 1 目标，无头跑 30s。
///
/// 依赖 Assets/Resources 下已存在：
///   Trees/swarm_ring.json
///   Skills/skill_a.json
///   Skills/skill_b.json
/// 生成 Assets/Scenes/PackagedResources.unity，播放器输出到 /tmp/archer-packaged-build/。
/// </summary>
public static class BuildPackaged
{
    const string TreeResource = "Trees/swarm_ring";
    const string SkillA = "Skills/skill_a";
    const string SkillB = "Skills/skill_b";
    const string TreeAsset = "Assets/Resources/Trees/swarm_ring.json";
    const string SkillAAsset = "Assets/Resources/Skills/skill_a.json";
    const string SkillBAsset = "Assets/Resources/Skills/skill_b.json";
    const string PrefabPath = "Assets/Prefabs/9CG_Archer_Resources.prefab";
    const string ScenePath = "Assets/Scenes/PackagedResources.unity";
    const string PlayerPath = "/tmp/archer-packaged-build/archer-packaged.app";

    [MenuItem("DSH/Build Packaged Resources E2E")]
    public static void Build()
    {
        try
        {
            AssetDatabase.Refresh();
            RequireTextAsset(TreeAsset);
            RequireTextAsset(SkillAAsset);
            RequireTextAsset(SkillBAsset);

            var controller = BuildSwarm.EnsureController();
            var prefab = CreateResourceOnlyPrefab(controller);

            var scene = EditorSceneManager.NewScene(NewSceneSetup.EmptyScene, NewSceneMode.Single);
            BuildSwarm.MakeEnvironment(Vector3.zero);

            var agents = new BtUnityAgent[8];
            for (var i = 0; i < 8; i++)
            {
                var angle = i * Mathf.PI * 2f / 8f;
                var pos = new Vector3(Mathf.Cos(angle) * 7f, 0f, Mathf.Sin(angle) * 7f);
                var go = (GameObject)PrefabUtility.InstantiatePrefab(prefab);
                go.name = $"Monster_{i + 1}";
                go.transform.position = pos;
                go.transform.rotation = Quaternion.LookRotation(-pos, Vector3.up);
                agents[i] = go.GetComponent<BtUnityAgent>();
                if (agents[i] == null) throw new System.Exception("预制体缺少 BtUnityAgent");
            }

            var dummy = BuildSwarm.MakeTarget(Vector3.zero, 100000f);

            var probe = new GameObject("PackagedProbe").AddComponent<SwarmProbe>();
            probe.seconds = 30f;
            probe.agents = agents;
            probe.target = dummy.transform;
            probe.seedThreat = true;
            probe.seedThreatAmount = 1000f;

            EditorSceneManager.SaveScene(scene, ScenePath);
            Debug.Log($"[BUILD] packaged scene saved {ScenePath} agents={agents.Length} " +
                      $"treeResource={TreeResource} skillResources={SkillA},{SkillB}");

            EditorBuildSettings.scenes = new[] { new EditorBuildSettingsScene(ScenePath, true) };
            var dir = Path.GetDirectoryName(PlayerPath);
            if (!string.IsNullOrEmpty(dir)) Directory.CreateDirectory(dir);
            var report = BuildPipeline.BuildPlayer(new BuildPlayerOptions
            {
                scenes = new[] { ScenePath },
                locationPathName = PlayerPath,
                target = BuildTarget.StandaloneOSX,
                options = BuildOptions.None
            });
            Debug.Log($"[BUILD] result={report.summary.result} errors={report.summary.totalErrors} size={report.summary.totalSize}");
            EditorApplication.Exit(report.summary.result == BuildResult.Succeeded ? 0 : 1);
        }
        catch (System.Exception e)
        {
            Debug.LogError("[BUILD] packaged failed: " + e);
            EditorApplication.Exit(1);
        }
    }

    static void RequireTextAsset(string assetPath)
    {
        var asset = AssetDatabase.LoadAssetAtPath<TextAsset>(assetPath);
        if (asset == null) throw new System.Exception("Resources 资源缺失: " + assetPath);
        Debug.Log($"[BUILD] resource present {assetPath} chars={asset.text.Length}");
    }

    /// <summary>
    /// 干净的 archer 预制体：只给 Resources 路径，不给 treeJson / skillJson / 内联文本，
    /// 这样场景序列化出来的一定是路径加载而不是资源引用或内联字符串。
    /// </summary>
    static GameObject CreateResourceOnlyPrefab(AnimatorController controller)
    {
        BuildSwarm.EnsureFolder("Assets/Prefabs");
        var root = new GameObject("9CG_Archer_Resources");

        var modelAsset = BuildSwarm.LoadAsset<GameObject>("Assets/Archer/9CG_Archer.fbx");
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
        agent.logDecisions = false;          // 关键日志不受开关影响；关掉逐帧决策日志避免淹没证据
        agent.drawThreatGizmos = false;
        agent.skillResourcePaths = new[] { SkillA, SkillB };
        agent.skillJson = null;
        agent.skillJsonList = new TextAsset[0];

        var runner = root.AddComponent<BtRunnerBehaviour>();
        runner.treeResourcePath = TreeResource;
        runner.treeJson = null;
        runner.treeJsonText = "";

        var prefab = PrefabUtility.SaveAsPrefabAsset(root, PrefabPath);
        Object.DestroyImmediate(root);
        Debug.Log($"[BUILD] resource-only prefab saved {PrefabPath}");
        return prefab;
    }
}
