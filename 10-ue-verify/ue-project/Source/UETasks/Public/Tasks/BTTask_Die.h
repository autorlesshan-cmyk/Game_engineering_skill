#pragma once
#include "CoreMinimal.h"
#include "BehaviorTree/BTTaskNode.h"
#include "BTTask_Die.generated.h"

/** 死亡：停树并销毁自身。 */
UCLASS()
class UETASKS_API UBTTask_Die : public UBTTaskNode
{
    GENERATED_BODY()
public:
    UBTTask_Die();
    virtual EBTNodeResult::Type ExecuteTask(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory) override;
};
