using UnityEngine;

namespace DSH.BT.Unity
{
    /// <summary>每帧驱动一棵树。树 JSON 可来自 Resources 路径、TextAsset，也可直接内联字符串。</summary>
    [RequireComponent(typeof(BtUnityAgent))]
    public class BtRunnerBehaviour : MonoBehaviour
    {
        [Tooltip("Resources 路径（相对 Assets/Resources，不带前缀与 .json 后缀），如 Trees/swarm_ring。优先级最高。")]
        public string treeResourcePath;

        [Tooltip("树 JSON 文件（放在 Resources 或直接拖入）。资源路径为空或加载失败时作为回退。")]
        public TextAsset treeJson;

        [Tooltip("内联树 JSON，priority 低于 TextAsset。")]
        [TextArea(3, 10)]
        public string treeJsonText;

        public bool tickEveryFrame = true;

        BtRunner _runner;
        BtUnityAgent _agent;

        public BtStatus LastStatus { get; private set; } = BtStatus.Failure;
        public bool Ready => _runner != null;

        /// <summary>实际生效的树来源：Resources / TextAsset / Inline / None。</summary>
        public string TreeSource { get; private set; } = "None";

        void Start()
        {
            _agent = GetComponent<BtUnityAgent>();
            var json = ResolveTreeJson();
            if (string.IsNullOrEmpty(json))
            {
                Debug.LogError("[BT] 没有树 JSON");
                return;
            }
            try
            {
                _runner = new BtRunner(json, _agent);
            }
            catch (System.Exception e)
            {
                Debug.LogError("[BT] tree load failed: " + e.Message);
            }
        }

        /// <summary>
        /// 加载顺序：treeResourcePath（Resources.Load）→ treeJson（TextAsset）→ treeJsonText（内联）。
        /// 资源路径配置了但找不到时先报错再回退，保证打包后缺资源不会被静默吞掉。
        /// </summary>
        string ResolveTreeJson()
        {
            var resourcePath = BtResources.NormalizePath(treeResourcePath);
            if (!string.IsNullOrEmpty(resourcePath))
            {
                var asset = BtResources.LoadTextAsset(resourcePath);
                if (asset != null && !string.IsNullOrEmpty(asset.text))
                {
                    TreeSource = "Resources";
                    Debug.Log($"[BT] tree loaded from Resources: {resourcePath}");
                    return asset.text;
                }
                Debug.LogError($"[BT] tree resource not found: {resourcePath}");
            }

            if (treeJson != null && !string.IsNullOrEmpty(treeJson.text))
            {
                TreeSource = "TextAsset";
                Debug.Log($"[BT] tree loaded from TextAsset: {treeJson.name}");
                return treeJson.text;
            }

            if (!string.IsNullOrEmpty(treeJsonText))
            {
                TreeSource = "Inline";
                Debug.Log("[BT] tree loaded from inline text");
                return treeJsonText;
            }

            return null;
        }

        void Update()
        {
            if (!tickEveryFrame || _runner == null) return;
            LastStatus = _runner.Tick(Time.deltaTime);
        }

        public BtStatus ManualTick(float dt) => _runner != null ? _runner.Tick(dt) : BtStatus.Failure;
    }
}
