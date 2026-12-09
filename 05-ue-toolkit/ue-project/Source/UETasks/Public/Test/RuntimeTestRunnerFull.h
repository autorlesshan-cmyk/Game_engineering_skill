#pragma once

#include "CoreMinimal.h"
#include "GameFramework/Actor.h"
#include "RuntimeTestRunnerFull.generated.h"

/**
 * 运行期验证：加载可配置的行为树（默认 /Game/AI/BT_MonsterFull），跑 RunSeconds 秒。
 *
 * v1.3.0 用它验证：选敌 → 锁定 → 移动（位置变化）→ 施放技能（阶段日志 + 命中）→ 冷却中拒绝 → 回出生点。
 * v1.4.0 增加 TreePath / DestroyTargetAt 两个参数，换了棵树就能验证
 * “有目标时打怪 → 目标清空后自动进入巡逻”，同一个 runner 不复制一份。
 */
UCLASS()
class UETASKS_API ARuntimeTestRunnerFull : public AActor
{
    GENERATED_BODY()

public:
    ARuntimeTestRunnerFull();

    virtual void BeginPlay() override;

    /** 打包运行用：spawn 之后配置树路径与运行时长（GameMode 调用；不依赖关卡里预放置的 runner） */
    void ConfigureForRun(const FString& InTreePath, float InRunSeconds);

private:
    void LogState();
    void FinishTest();
    void ClearTarget();

    TWeakObjectPtr<class ATargetDummy> Dummy;
    TWeakObjectPtr<class AAIController> AI;
    TWeakObjectPtr<class ATestAgentPawn> Agent;

    FVector AgentSpawnLocation = FVector::ZeroVector;
    FVector DummySpawnLocation = FVector::ZeroVector;

    /** 要运行的行为树资产路径 */
    UPROPERTY(EditAnywhere, Category = "Test")
    FString TreePath = TEXT("/Game/AI/BT_MonsterFull.BT_MonsterFull");

    /** 跑多久后汇总并退出（秒） */
    UPROPERTY(EditAnywhere, Category = "Test")
    float RunSeconds = 8.f;

    /** 多少秒后销毁目标 Dummy 模拟“目标清空”；<= 0 表示不销毁 */
    UPROPERTY(EditAnywhere, Category = "Test")
    float DestroyTargetAt = -1.f;

    FTimerHandle StateTimerHandle;
    FTimerHandle EndTimerHandle;
    FTimerHandle ClearTargetTimerHandle;
};
