#pragma once

#include "CoreMinimal.h"
#include "BehaviorTree/BTTaskNode.h"
#include "BTTask_LockTarget.generated.h"

/**
 * 锁定当前目标（对应 JSON 里的 LockTarget）。
 * 成功时把锁定标记（bool）写回黑板；目标无效时解锁并 Failed。
 */
UCLASS()
class UETASKS_API UBTTask_LockTarget : public UBTTaskNode
{
    GENERATED_BODY()

public:
    UBTTask_LockTarget();

    virtual EBTNodeResult::Type ExecuteTask(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory) override;

    /** 黑板里目标 Actor 的键名 */
    UPROPERTY(EditAnywhere, Category = "LockTarget")
    FName TargetKey = TEXT("TargetActor");

    /** 黑板里的锁定标记键名（Bool） */
    UPROPERTY(EditAnywhere, Category = "LockTarget")
    FName LockKey = TEXT("bTargetLocked");
};
