using UnityEngine;
using DSH.BT.Unity;

/// <summary>
/// 动画覆盖探针：每秒打印当前 Animator 状态与归一化进度；
/// 检测到 BtUnityAgent 执行 animEnd 切回时，独立打一行探针日志（含切换前进度）。
/// </summary>
public class AnimEndProbe : MonoBehaviour
{
    public float seconds = 6f;
    public Animator animator;
    public BtUnityAgent agent;

    float _t;
    int _nextSecond = 1;
    int _lastSwitchCount;
    bool _done;

    void Update()
    {
        if (_done) return;
        _t += Time.deltaTime;

        if (agent != null && agent.AnimSwitchCount != _lastSwitchCount)
        {
            _lastSwitchCount = agent.AnimSwitchCount;
            Debug.Log($"[ANIMEND] probe switch#{_lastSwitchCount} norm={agent.LastAnimSwitchNorm:0.000} from={agent.LastAnimSwitchClip}");
        }

        if (_t >= _nextSecond)
        {
            var clip = "none";
            var norm = -1f;
            if (animator != null)
            {
                var st = animator.GetCurrentAnimatorStateInfo(0);
                norm = st.normalizedTime;
                norm -= Mathf.Floor(norm);
                var infos = animator.GetCurrentAnimatorClipInfo(0);
                if (infos != null && infos.Length > 0 && infos[0].clip != null) clip = infos[0].clip.name;
            }
            Debug.Log($"[ANIMEND] t={_t:0.00} anim={clip} norm={norm:0.000} " +
                      $"skillRunning={(agent != null && agent.IsSkillRunning)} casts={(agent != null ? agent.CastCount : 0)} " +
                      $"defers={(agent != null ? agent.AnimDeferCount : 0)} switches={(agent != null ? agent.AnimSwitchCount : 0)} " +
                      $"lastSwitchNorm={(agent != null ? agent.LastAnimSwitchNorm : -1f):0.000}");
            _nextSecond++;
        }

        if (_t >= seconds)
        {
            _done = true;
            Debug.Log($"[ANIMEND] SUMMARY seconds={_t:0.00} casts={(agent != null ? agent.CastCount : 0)} " +
                      $"defers={(agent != null ? agent.AnimDeferCount : 0)} switches={(agent != null ? agent.AnimSwitchCount : 0)} " +
                      $"lastSwitchNorm={(agent != null ? agent.LastAnimSwitchNorm : -1f):0.000}");
            Debug.Log("[ANIMEND] quit");
            Application.Quit();
        }
    }
}
