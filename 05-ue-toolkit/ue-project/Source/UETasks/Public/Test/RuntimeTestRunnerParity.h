#pragma once

#include "CoreMinimal.h"
#include "GameFramework/Actor.h"
#include "RuntimeTestRunnerParity.generated.h"

/**
 * v1.5.0 运行期验证 runner：用一条时间线驱动黑板状态，验证 23/23 里新增的
 * ReactiveSelector（抢占）/ Guard（条件失效回退）/ CastBestSkill（冷却回退）/
 * 黑板三件套（写/读/自增）/ Log / HasTarget / Invert。
 *
 * 时间线（默认值）：
 *   t=0    启动行为树（默认 /Game/AI/BT_MonsterParityRuntime）
 *   t=1.0  bPanic=true  → ReactiveSelector 应从低优先级分支抢占到高优先级 Guard 分支
 *   t=2.0  销毁 Dummy   → HasTarget / SetBlackboard(Object) 读到空目标
 *   t=2.5  bPanic=false → Guard 条件失效，中断高优先级分支，回退到低优先级分支
 *   t=12   汇总 RESULT 并退出
 */
UCLASS()
class UETASKS_API ARuntimeTestRunnerParity : public AActor
{
    GENERATED_BODY()

public:
    ARuntimeTestRunnerParity();

    virtual void BeginPlay() override;

private:
    void LogState();
    void FinishTest();
    void SetPanic(bool bValue);
    void DestroyDummy();

    TWeakObjectPtr<class ATargetDummy> Dummy;
    TWeakObjectPtr<class AAIController> AI;
    TWeakObjectPtr<class ATestAgentPawn> Agent;

    FVector AgentSpawnLocation = FVector::ZeroVector;
    FVector DummySpawnLocation = FVector::ZeroVector;

    /** 要运行的行为树资产路径 */
    UPROPERTY(EditAnywhere, Category = "Test")
    FString TreePath = TEXT("/Game/AI/BT_MonsterParityRuntime.BT_MonsterParityRuntime");

    /** 跑多久后汇总并退出（秒） */
    UPROPERTY(EditAnywhere, Category = "Test")
    float RunSeconds = 12.f;

    /** 多少秒后把 bPanic 置 true（触发 ReactiveSelector 抢占） */
    UPROPERTY(EditAnywhere, Category = "Test")
    float PanicOnAt = 1.f;

    /** 多少秒后把 bPanic 置 false（触发 Guard 条件失效回退） */
    UPROPERTY(EditAnywhere, Category = "Test")
    float PanicOffAt = 2.5f;

    /** 多少秒后销毁目标 Dummy；<=0 不销毁 */
    UPROPERTY(EditAnywhere, Category = "Test")
    float DestroyTargetAt = 2.f;

    FTimerHandle StateTimerHandle;
    FTimerHandle EndTimerHandle;
    FTimerHandle PanicOnTimerHandle;
    FTimerHandle PanicOffTimerHandle;
    FTimerHandle DestroyTargetTimerHandle;
};
