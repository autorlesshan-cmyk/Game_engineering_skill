#if UNITY_EDITOR
using System;
using System.Collections.Generic;
using System.IO;
using UnityEditor;
using UnityEngine;

namespace DSH.SkillEditor
{
    /// <summary>
    /// 技能 JSON 目录探测。默认顺序：
    ///   显式传入 → 环境变量 DSH_SKILLS_DIR → &lt;工程根&gt;/skills → Assets/Skills → Assets/Resources/Skills。
    /// 工程根 = Application.dataPath 的父目录（Unity 工程根，不是包目录）。
    /// </summary>
    public static class SkillEditorPaths
    {
        public const string SkillsDirEnv = "DSH_SKILLS_DIR";

        public static string ProjectRoot
        {
            get
            {
                var data = Application.dataPath;
                var parent = Directory.GetParent(data);
                return parent != null ? parent.FullName : data;
            }
        }

        public static string ResolveSkillsDir(string overrideDir = null)
        {
            if (!string.IsNullOrEmpty(overrideDir) && Directory.Exists(overrideDir))
                return Path.GetFullPath(overrideDir);

            var env = Environment.GetEnvironmentVariable(SkillsDirEnv);
            if (!string.IsNullOrEmpty(env) && Directory.Exists(env))
                return Path.GetFullPath(env);

            var root = ProjectRoot;
            var candidates = new[]
            {
                Path.Combine(root, "skills"),
                Path.Combine(root, "Assets", "Skills"),
                Path.Combine(root, "Assets", "skills"),
                Path.Combine(root, "Assets", "Resources", "Skills"),
            };
            foreach (var candidate in candidates)
                if (Directory.Exists(candidate)) return Path.GetFullPath(candidate);

            // 还不存在时给默认位置，保存/新建时才创建。
            return Path.GetFullPath(Path.Combine(root, "skills"));
        }

        public static List<string> ListSkillFiles(string skillsDir)
        {
            var result = new List<string>();
            if (string.IsNullOrEmpty(skillsDir) || !Directory.Exists(skillsDir)) return result;
            foreach (var file in Directory.GetFiles(skillsDir, "*.json"))
                result.Add(file);
            result.Sort((a, b) => string.CompareOrdinal(Path.GetFileName(a), Path.GetFileName(b)));
            return result;
        }

        public static string FilePathForId(string skillsDir, string id)
        {
            return Path.Combine(skillsDir, id + ".json");
        }

        /// <summary>尽量显示成工程内相对路径；不在工程内则返回绝对路径。</summary>
        public static string DisplayPath(string path)
        {
            if (string.IsNullOrEmpty(path)) return "";
            var root = ProjectRoot.Replace('\\', '/');
            var normalized = path.Replace('\\', '/');
            if (normalized.StartsWith(root + "/", StringComparison.Ordinal))
                return normalized.Substring(root.Length + 1);
            return normalized;
        }
    }
}
#endif
