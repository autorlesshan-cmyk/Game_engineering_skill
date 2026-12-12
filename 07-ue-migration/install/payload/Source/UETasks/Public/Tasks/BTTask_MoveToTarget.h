#pragma once

#include "CoreMinimal.h"
#include "BehaviorTree/BTTaskNode.h"
#include "BTTask_MoveToTarget.generated.h"

/**
 * 朝黑板里的目标移动（对应我们 JSON 里的 MoveToTarget）。
 * 有导航数据时走 AAIController::MoveToActor；没有 NavMesh 时退化为直线移动。
 * 到达 StopDistance 返回 Succeeded，否则 Running。
 */
UCLASS()
class UETASKS_API UBTTask_MoveToTarget : public UBTTaskNode
{
    GENERATED_BODY()

public:
    UBTTask_MoveToTarget();

    virtual EBTNodeResult::Type ExecuteTask(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory) override;
    virtual void TickTask(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory, float DeltaSeconds) override;
    virtual void OnTaskFinished(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory, EBTNodeResult::Type TaskResult) override;
    virtual uint16 GetInstanceMemorySize() const override;
    virtual void InitializeMemory(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory, EBTMemoryInit::Type InitType) const override;

    /** 黑板里目标 Actor 的键名 */
    UPROPERTY(EditAnywhere, Category = "MoveToTarget")
    FName TargetKey = TEXT("TargetActor");

    /** 离目标多近算到达（厘米） */
    UPROPERTY(EditAnywhere, Category = "MoveToTarget")
    float StopDistance = 120.f;

    /** 没有导航数据时直线移动的速度（厘米/秒） */
    UPROPERTY(EditAnywhere, Category = "MoveToTarget")
    float MoveSpeed = 300.f;
};
