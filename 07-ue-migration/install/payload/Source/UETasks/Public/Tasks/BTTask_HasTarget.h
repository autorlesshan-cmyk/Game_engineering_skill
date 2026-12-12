#pragma once

#include "CoreMinimal.h"
#include "BehaviorTree/BTTaskNode.h"
#include "BTTask_HasTarget.generated.h"

/**
 * 读黑板目标：非空（且有效）→ Succeeded，否则 Failed。
 * 对应 Unity 运行时的 HasTarget；比 IsTargetValid 更轻，不做“类不匹配”判定以外的检查。
 */
UCLASS()
class UETASKS_API UBTTask_HasTarget : public UBTTaskNode
{
    GENERATED_BODY()

public:
    UBTTask_HasTarget();

    virtual EBTNodeResult::Type ExecuteTask(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory) override;

    /** 黑板里目标 Actor 的键名 */
    UPROPERTY(EditAnywhere, Category = "HasTarget")
    FName TargetKey = TEXT("TargetActor");

    /** 可选：目标必须是这个类（含子类）；留空则任意 Actor 都算有目标 */
    UPROPERTY(EditAnywhere, Category = "HasTarget")
    TSubclassOf<AActor> TargetClass;
};
