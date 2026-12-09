# UE C++ 自定义任务

Xcode 装好并接受许可后，UE C++ 才能编译。本目录是验证过的工程骨架。

## 已验证

| 步骤 | 命令 | 结果 |
|---|---|---|
| 编译 | `Build.sh UETasksEditor Mac Development -project=... -NoUBA` | ✅ `Result: Succeeded` |
| 类被编辑器识别 | Python `hasattr(unreal, "BTTask_HitBox")` | ✅ 默认值可读 |
| 进入生成的树 | JSON 里的 `HitBox` 节点 | ✅ 回读为 `BTTask_HitBox` |

## 两个关键坑

| 坑 | 现象 | 解法 |
|---|---|---|
| `/tmp` 路径 | `unable to read PCH file ... .gch` | 工程放真实路径（如 `~/Documents`），别放 `/tmp` |
| UBA 加速器 | PCH 写入失败 | 加 `-NoUBA` |

## 编译命令

```bash
# UE 安装根由 scripts/ue_env.py 探测（Windows / macOS 通用）
# Windows 可先 set UE_PROJECT=D:\...\我的项目.uproject，自动从注册表反查引擎
UE="$(python3 scripts/ue_env.py --root)"   # Windows PowerShell: $UE = python scripts\ue_env.py --root

# macOS / Linux
"$UE/Engine/Build/BatchFiles/Mac/Build.sh" \
  UETasksEditor Mac Development -project="$HOME/Documents/ue-cpp/UETasks.uproject" -NoUBA

# Windows（在 cmd/PowerShell 里把平台参数改成 Win64）
# "%UE%\Engine\Build\BatchFiles\Build.bat" UETasksEditor Win64 Development -project="%USERPROFILE%\Documents\ue-cpp\UETasks.uproject" -NoUBA
```

## 自定义任务样板

```cpp
UCLASS()
class UETASKS_API UBTTask_HitBox : public UBTTaskNode
{
    GENERATED_BODY()
public:
    virtual EBTNodeResult::Type ExecuteTask(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory) override;
    UPROPERTY(EditAnywhere, Category="HitBox") float Radius = 150.f;
    UPROPERTY(EditAnywhere, Category="HitBox") float Damage = 20.f;
};
```

在 JSON 生成器里注册：

```python
CUSTOM_TASKS = {
    "HitBox": {"class": "/Script/UETasks.BTTask_HitBox",
               "props": {"radius": "radius", "forwardOffset": "forward_offset", "damage": "damage"}},
}
```

## 运行期验证（已通过）

`ARuntimeTestRunner` 在 BeginPlay 里：spawn Dummy + AIController + Pawn → Possess → RunBehaviorTree。

```
[TEST] RunBehaviorTree=1
[BT] HitBox hits=3 dmg=25.0
[TEST] dummy hit dmg=25.0 hp=-150.0 hits=10
[TEST] RESULT hits=13 hp=-225.0
```

## 两个模式坑

| 坑 | 现象 | 解法 |
|---|---|---|
| `?game=/Script/...` 覆盖 | GameMode 不生效 | 改成"把 Actor 放进关卡"更稳 |
| 日志位置 | stdout 里看不到 | 去 `~/Library/Logs/<Project>/<Project>.log` |


## 实战 bug：一刀打三下 + 误伤友军

运行期日志暴露了两个真问题：

| 问题 | 现象 | 原因 | 修法 |
|---|---|---|---|
| 一刀打多下 | `hits=3` 但只掉一份血 | 同一 Actor 有多个碰撞组件，Overlap 重复返回 | `TSet<AActor*>` 按 Actor 去重 |
| 误伤友军 | `target=DefaultPawn_0` | 球形判定命中任意 Pawn | 加 `TSubclassOf<AActor> TargetClass` 过滤 |

修复后：

```
[BT] HitBox target=TargetDummy_0 class=TargetDummy
[BT] HitBox hits=1 dmg=25.0
[TEST] RESULT hits=13 hp=-225.0      # 13×25=325，100-325=-225，账对得上
```

证据：`evidence/ue_runtime_dedup.log`。

> 这就是"能建对"和"能跑对"的差别——结构校验永远发现不了这两个问题。
