#if UNITY_EDITOR
// Unity batchmode 编译探针：证明编辑器扩展在 Unity 2022.3 下编译通过、0 error，
// 且编辑器程序集能引用零依赖运行时。
// 用法：
//   Unity -batchmode -nographics -projectPath <工程> \
//         -executeMethod DSH.SkillEditor.SkillEditorCompileProbe.Run -logFile <日志>
using System;
using System.IO;
using System.Text;
using DSH.BT;
using UnityEditor;
using UnityEditor.Compilation;
using UnityEngine;

namespace DSH.SkillEditor
{
    public static class SkillEditorCompileProbe
    {
        public static void Run()
        {
            var lines = new StringBuilder();
            var failed = false;

            void Line(string text)
            {
                lines.AppendLine(text);
                Debug.Log("[SKILL-EDITOR] " + text);
            }

            try
            {
                Line("Unity " + Application.unityVersion + " batchmode 编译探针");
                Line("工程根：" + SkillEditorPaths.ProjectRoot);
                Line("脚本编译状态：isCompiling=" + EditorApplication.isCompiling +
                     " scriptCompilationFailed=" + EditorUtility.scriptCompilationFailed);

                if (EditorApplication.isCompiling || EditorUtility.scriptCompilationFailed)
                {
                    failed = true;
                    Line("[FAIL] 脚本编译失败或仍在编译");
                }

                var editorAssembly = typeof(SkillEditorWindow).Assembly.GetName().Name;
                Line("编辑器程序集：" + editorAssembly);
                if (editorAssembly != "Assembly-CSharp-Editor")
                {
                    failed = true;
                    Line("[FAIL] 技能编辑器未编译进 Assembly-CSharp-Editor");
                }

                // 编译管线里的编辑器程序集必须存在（能反查到源文件数）。
                var editorAssemblies = CompilationPipeline.GetAssemblies(AssembliesType.Editor);
                var found = false;
                foreach (var assembly in editorAssemblies)
                {
                    if (assembly.name != editorAssembly) continue;
                    found = true;
                    Line("编译管线编辑器程序集：" + assembly.name + "，源文件 " + assembly.sourceFiles.Length + " 个");
                    break;
                }
                if (!found)
                {
                    failed = true;
                    Line("[FAIL] CompilationPipeline 中找不到 " + editorAssembly);
                }

                Line("运行时类型可见：" + typeof(SkillBook).FullName + " / " + typeof(SkillParser).FullName);
                Line("编辑器窗口类型：" + typeof(SkillEditorWindow).FullName + "（菜单 Tools/DSH/技能编辑器）");
                Line("编辑器源文件：" + Path.Combine(Application.dataPath, "Editor"));

                if (!failed)
                    Line("[PASS] COMPILE OK：编辑器扩展 + 零依赖运行时在 Unity " + Application.unityVersion + " 下 0 error");
                else
                    Line("[FAIL] COMPILE FAILED");

                WriteProbeLog(lines.ToString());
            }
            catch (Exception ex)
            {
                failed = true;
                Debug.LogError("[SKILL-EDITOR] 编译探针异常：" + ex);
            }

            EditorApplication.Exit(failed ? 1 : 0);
        }

        static void WriteProbeLog(string text)
        {
            try
            {
                var outDir = Path.Combine(SkillEditorPaths.ProjectRoot, "editor_output");
                Directory.CreateDirectory(outDir);
                File.WriteAllText(Path.Combine(outDir, "compile_probe.log"), text, new UTF8Encoding(false));
            }
            catch (Exception ex)
            {
                Debug.LogError("[SKILL-EDITOR] 写编译探针报告失败：" + ex.Message);
            }
        }
    }
}
#endif
