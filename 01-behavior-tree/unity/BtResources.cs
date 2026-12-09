using UnityEngine;

namespace DSH.BT.Unity
{
    /// <summary>
    /// Resources 文本资源加载约定（运行时和打包后共用同一套规则）。
    ///
    /// 约定：路径相对 Assets/Resources，不带 "Resources/" 前缀，不带 ".json"/".txt" 后缀。
    ///   Assets/Resources/Trees/swarm_ring.json  ->  "Trees/swarm_ring"
    ///   Assets/Resources/Skills/skill_a.json    ->  "Skills/skill_a"
    ///
    /// 为容错也接受 "Resources/Trees/swarm_ring.json"、"Assets/Resources/..." 这类写法，
    /// 内部统一归一化后再交给 Resources.Load。Resources.Load 在编辑器和播放器里都只读
    /// 打包进 Resources 的资产，不会去读工程 Assets 目录。
    /// </summary>
    public static class BtResources
    {
        public static string NormalizePath(string path)
        {
            if (string.IsNullOrEmpty(path)) return path;

            var p = path.Trim().Replace('\\', '/');
            while (p.StartsWith("./")) p = p.Substring(2);

            const string assetsResources = "Assets/Resources/";
            const string resources = "Resources/";
            if (p.StartsWith(assetsResources)) p = p.Substring(assetsResources.Length);
            else if (p.StartsWith(resources)) p = p.Substring(resources.Length);

            if (p.EndsWith(".json", System.StringComparison.OrdinalIgnoreCase))
                p = p.Substring(0, p.Length - ".json".Length);
            else if (p.EndsWith(".txt", System.StringComparison.OrdinalIgnoreCase))
                p = p.Substring(0, p.Length - ".txt".Length);

            return p.Trim('/');
        }

        /// <summary>按约定路径读取 TextAsset；找不到返回 null（调用方负责记错误并回退）。</summary>
        public static TextAsset LoadTextAsset(string path)
        {
            var normalized = NormalizePath(path);
            if (string.IsNullOrEmpty(normalized)) return null;
            return Resources.Load<TextAsset>(normalized);
        }
    }
}
