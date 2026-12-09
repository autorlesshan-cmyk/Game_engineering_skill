#pragma once

#include "CoreMinimal.h"
#include "GameFramework/Actor.h"
#include "RuntimeTestRunnerFull.generated.h"

/**
 * 运行期验证：加载 /Game/AI/BT_MonsterFull，跑 8 秒。
 * 日志要能证明：选敌 → 锁定 → 移动（位置变化）→ 施放技能（阶段日志 + 命中）→ 冷却中拒绝 → 回出生点。
 */
UCLASS()
class UETASKS_API ARuntimeTestRunnerFull : public AActor
{
    GENERATED_BODY()

public:
    ARuntimeTestRunnerFull();

    virtual void BeginPlay() override;

private:
    void LogState();
    void FinishTest();

    TWeakObjectPtr<class ATargetDummy> Dummy;
    TWeakObjectPtr<class AAIController> AI;
    TWeakObjectPtr<class ATestAgentPawn> Agent;

    FVector AgentSpawnLocation = FVector::ZeroVector;
    FVector DummySpawnLocation = FVector::ZeroVector;

    /** 跑多久后汇总并退出（秒） */
    UPROPERTY(EditAnywhere, Category = "Test")
    float RunSeconds = 8.f;

    FTimerHandle StateTimerHandle;
    FTimerHandle EndTimerHandle;
};
