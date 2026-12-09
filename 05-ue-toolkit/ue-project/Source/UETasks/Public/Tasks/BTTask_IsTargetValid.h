#pragma once

#include "CoreMinimal.h"
#include "BehaviorTree/BTTaskNode.h"
#include "BTTask_IsTargetValid.generated.h"

/**
 * 判断黑板里的目标是否可用（对应 JSON 里的 IsTargetValid）。
 * 空 / 已销毁 / 类不匹配 → Failed，否则 Succeeded。
 */
UCLASS()
class UETASKS_API UBTTask_IsTargetValid : public UBTTaskNode
{
    GENERATED_BODY()

public:
    UBTTask_IsTargetValid();

    virtual EBTNodeResult::Type ExecuteTask(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory) override;

    /** 黑板里目标 Actor 的键名 */
    UPROPERTY(EditAnywhere, Category = "IsTargetValid")
    FName TargetKey = TEXT("TargetActor");

    /** 目标必须是这个类（含子类）；留空则任意 Actor 都算有效 */
    UPROPERTY(EditAnywhere, Category = "IsTargetValid")
    TSubclassOf<AActor> TargetClass;
};
