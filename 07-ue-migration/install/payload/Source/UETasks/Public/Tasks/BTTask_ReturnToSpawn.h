#pragma once

#include "CoreMinimal.h"
#include "BehaviorTree/BTTaskNode.h"
#include "BTTask_ReturnToSpawn.generated.h"

/**
 * 回出生点（对应 JSON 里的 ReturnToSpawn）。
 * 首次 BeginPlay 时（树实例初始化）缓存 Pawn 位置；之后朝出生点移动，到达 ArriveDistance 返回 Succeeded。
 * 有导航数据时走路径，没有 NavMesh 时退化为直线移动。
 */
UCLASS()
class UETASKS_API UBTTask_ReturnToSpawn : public UBTTaskNode
{
    GENERATED_BODY()

public:
    UBTTask_ReturnToSpawn();

    virtual EBTNodeResult::Type ExecuteTask(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory) override;
    virtual void TickTask(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory, float DeltaSeconds) override;
    virtual void OnTaskFinished(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory, EBTNodeResult::Type TaskResult) override;
    virtual uint16 GetInstanceMemorySize() const override;
    virtual void InitializeMemory(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory, EBTMemoryInit::Type InitType) const override;

    /** 离出生点多近算到达（厘米） */
    UPROPERTY(EditAnywhere, Category = "ReturnToSpawn")
    float ArriveDistance = 80.f;

    /** 没有导航数据时直线移动的速度（厘米/秒） */
    UPROPERTY(EditAnywhere, Category = "ReturnToSpawn")
    float MoveSpeed = 300.f;
};
