#pragma once
#include "CoreMinimal.h"
#include "BehaviorTree/BTTaskNode.h"
#include "BTTask_SelectTarget.generated.h"

/** 找最近的候选目标并写入黑板（对应我们 JSON 里的 SelectTarget）。 */
UCLASS()
class UETASKS_API UBTTask_SelectTarget : public UBTTaskNode
{
    GENERATED_BODY()
public:
    UBTTask_SelectTarget();
    virtual EBTNodeResult::Type ExecuteTask(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory) override;

    UPROPERTY(EditAnywhere, Category = "Target") float Radius = 1500.f;
    UPROPERTY(EditAnywhere, Category = "Target") FName TargetKey = TEXT("TargetActor");
    UPROPERTY(EditAnywhere, Category = "Target") TSubclassOf<AActor> TargetClass;
};
