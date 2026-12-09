using System.IO;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;
public static class BuildWbRooms
{
    public static void Run()
    {
        Directory.CreateDirectory("Assets/Scenes");
        var scene = EditorSceneManager.NewScene(NewSceneSetup.EmptyScene, NewSceneMode.Single);
        new GameObject("WbRooms").AddComponent<WbRooms>();
        EditorSceneManager.SaveScene(scene, "Assets/Scenes/WbRooms.unity");
        PlayerSettings.SetManagedStrippingLevel(BuildTargetGroup.Standalone, ManagedStrippingLevel.Disabled);
        var r = BuildPipeline.BuildPlayer(new BuildPlayerOptions {
            scenes = new[] { "Assets/Scenes/WbRooms.unity" }, locationPathName = "/tmp/wbrooms-player.app",
            target = BuildTarget.StandaloneOSX, options = BuildOptions.None });
        Debug.Log("NODETEST BUILD: " + r.summary.result);
        EditorApplication.Exit(r.summary.result == UnityEditor.Build.Reporting.BuildResult.Succeeded ? 0 : 1);
    }
}
