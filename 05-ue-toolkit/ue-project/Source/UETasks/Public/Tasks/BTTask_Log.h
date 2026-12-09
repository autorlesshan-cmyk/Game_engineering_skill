#pragma once

#include "CoreMinimal.h"
#include "BehaviorTree/BTTaskNode.h"
#include "BTTask_Log.generated.h"

/**
 * 打一条 `[BT] <Text>` 日志（对应 Unity 运行时的 Log 节点）。
 * 永远 Succeeded。
 */
UCLASS()
class UETASKS_API UBTTask_Log : public UBTTaskNode
{
    GENERATED_BODY()

public:
    UBTTask_Log();

    virtual EBTNodeResult::Type ExecuteTask(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory) override;

    /** 日志正文（输出为 `[BT] <Text>`） */
    UPROPERTY(EditAnywhere, Category = "Log")
    FString Text = TEXT("tick");

    /** true 用 Warning 级别输出，方便在日志里筛 */
    UPROPERTY(EditAnywhere, Category = "Log")
    bool bLogWarning = false;
};
