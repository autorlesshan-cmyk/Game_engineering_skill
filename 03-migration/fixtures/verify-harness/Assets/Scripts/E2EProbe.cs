using UnityEngine;

/// <summary>无头播放器探针：跑够真实时间后主动退出，避免构建验证挂死。</summary>
public class E2EProbe : MonoBehaviour
{
    public float runSeconds = 8f;
    public float timeScale = 5f;
    float _start;

    void Start()
    {
        _start = Time.realtimeSinceStartup;
        Time.timeScale = timeScale;
        Debug.Log("[E2E] probe start runSeconds=" + runSeconds);
    }

    void Update()
    {
        if (Time.realtimeSinceStartup - _start >= runSeconds)
        {
            Debug.Log("[E2E] probe done, quitting");
            Application.Quit(0);
        }
    }
}
