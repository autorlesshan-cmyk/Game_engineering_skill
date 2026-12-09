using UnityEngine;

/// <summary>合成最小工程的示例 MonoBehaviour：只用来证明工程能编译、能打开。</summary>
public class Actor : MonoBehaviour
{
    public float speed = 3.5f;
    public int hp = 100;

    void Update()
    {
        transform.position += Vector3.forward * (speed * Time.deltaTime);
    }
}
