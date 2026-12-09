#pragma once
#include "CoreMinimal.h"
#include "BehaviorTree/BTTaskNode.h"
#include "BTTask_EnterStun.generated.h"

/** 让自身进入硬直：禁用移动并计时恢复。 */
UCLASS()
class UETASKS_API UBTTask_EnterStun : public UBTTaskNode
{
    GENERATED_BODY()
public:
    UBTTask_EnterStun();
    virtual EBTNodeResult::Type ExecuteTask(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory) override;
    UPROPERTY(EditAnywhere, Category = "Stun") float Seconds = 0.6f;
};
