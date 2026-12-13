using System.IO;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;

/// <summary>
/// 编辑器批处理：装场景 + 打 headless 播放器。
///
///   Unity -batchmode -nographics -quit -projectPath &lt;proj&gt; \
///         -executeMethod ApartmentBuild.Run -logFile build.log
///
/// 场景里只有一个 ApartmentRun 组件；几何、怪物、玩家都在运行时由
/// WbRoomsData.cs（白盒唯一数据源）与 CaseConfig.cs（案例配置）生成。
/// 这样 batchmode 下不需要手工拖拽，也不需要美术资源。
/// </summary>
public static class ApartmentBuild
{
    public static void Run()
    {
        string work = System.Environment.GetEnvironmentVariable("CASE_WORK_DIR");
        if (string.IsNullOrEmpty(work)) work = "/tmp/case-apartment-work";
        Directory.CreateDirectory(work);
        Directory.CreateDirectory("Assets/Scenes");

        var scene = EditorSceneManager.NewScene(NewSceneSetup.EmptyScene, NewSceneMode.Single);
        var root = new GameObject("CaseApartment");
        root.AddComponent<ApartmentRun>();
        bool saved = EditorSceneManager.SaveScene(scene, "Assets/Scenes/CaseApartment.unity");
        Debug.Log("[BUILD] scene saved=" + saved);

        PlayerSettings.productName = "case-apartment";
        PlayerSettings.companyName = "case";
        PlayerSettings.SetManagedStrippingLevel(BuildTargetGroup.Standalone, ManagedStrippingLevel.Disabled);

        string outPath = Path.Combine(work, "CaseApartment.app");
        var r = BuildPipeline.BuildPlayer(new BuildPlayerOptions
        {
            scenes = new[] { "Assets/Scenes/CaseApartment.unity" },
            locationPathName = outPath,
            target = BuildTarget.StandaloneOSX,
            options = BuildOptions.None
        });
        Debug.Log(string.Format("BUILD RESULT: {0} errors={1} size={2} out={3}",
            r.summary.result, r.summary.totalErrors, r.summary.totalSize, outPath));
        EditorApplication.Exit(r.summary.result == UnityEditor.Build.Reporting.BuildResult.Succeeded
                               && r.summary.totalErrors == 0 ? 0 : 1);
    }
}
