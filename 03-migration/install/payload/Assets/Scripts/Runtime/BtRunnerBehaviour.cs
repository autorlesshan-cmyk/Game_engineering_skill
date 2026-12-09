using UnityEngine;

namespace DSH.BT.Unity
{
    /// <summary>每帧驱动一棵树。树 JSON 可来自 TextAsset，也可直接内联字符串。</summary>
    [RequireComponent(typeof(BtUnityAgent))]
    public class BtRunnerBehaviour : MonoBehaviour
    {
        [Tooltip("树 JSON 文件（放在 Resources 或直接拖入）。留空则用内联文本。")]
        public TextAsset treeJson;

        [Tooltip("内联树 JSON，priority 低于 TextAsset。")]
        [TextArea(3, 10)]
        public string treeJsonText;

        public bool tickEveryFrame = true;

        BtRunner _runner;
        BtUnityAgent _agent;

        public BtStatus LastStatus { get; private set; } = BtStatus.Failure;
        public bool Ready => _runner != null;

        void Start()
        {
            _agent = GetComponent<BtUnityAgent>();
            var json = treeJson != null ? treeJson.text : treeJsonText;
            if (string.IsNullOrEmpty(json))
            {
                Debug.LogError("[BT] 没有树 JSON");
                return;
            }
            try
            {
                _runner = new BtRunner(json, _agent);
                Debug.Log("[BT] tree loaded");
            }
            catch (System.Exception e)
            {
                Debug.LogError("[BT] tree load failed: " + e.Message);
            }
        }

        void Update()
        {
            if (!tickEveryFrame || _runner == null) return;
            LastStatus = _runner.Tick(Time.deltaTime);
        }

        public BtStatus ManualTick(float dt) => _runner != null ? _runner.Tick(dt) : BtStatus.Failure;
    }
}
