using System;
using UnityEditor;
using UnityEditor.Build.Reporting;
using UnityEngine;

public static class BuildMultiSkill
{
    const string PlayerPath = "/tmp/archer-player.app";

    public static void Build()
    {
        string path = Environment.GetEnvironmentVariable("MIG_PLAYER_PATH") ?? PlayerPath;
#if UNITY_EDITOR_OSX
        BuildTarget target = BuildTarget.StandaloneOSX;
#elif UNITY_EDITOR_WIN
        BuildTarget target = BuildTarget.StandaloneWindows64;
#else
        BuildTarget target = BuildTarget.StandaloneLinux64;
#endif
        var options = new BuildPlayerOptions
        {
            scenes = new[] { "Assets/Scenes/MultiSkill.unity" },
            locationPathName = path,
            target = target,
            options = BuildOptions.None,
        };
        Debug.Log("[BUILD] path=" + path + " target=" + target);
        BuildReport report = BuildPipeline.BuildPlayer(options);
        Debug.Log("[BUILD] result=" + report.summary.result);
        if (report.summary.result != BuildResult.Succeeded)
            EditorApplication.Exit(1);
    }
}
