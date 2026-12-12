#pragma once

#include "CoreMinimal.h"
#include "BehaviorTree/BTTaskNode.h"
#include "Tasks/BTParityTypes.h"
#include "BTTask_AddBlackboard.generated.h"

/**
 * 黑板数值自增（对应 Unity 运行时的 AddBlackboard）。
 * ValueType=Float 用 Delta 累加，ValueType=Int 用 IntDelta 累加。
 */
UCLASS()
class UETASKS_API UBTTask_AddBlackboard : public UBTTaskNode
{
    GENERATED_BODY()

public:
    UBTTask_AddBlackboard();

    virtual EBTNodeResult::Type ExecuteTask(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory) override;

    /** 要自增的黑板键名 */
    UPROPERTY(EditAnywhere, Category = "AddBlackboard")
    FName Key = TEXT("ParityInt");

    /** 数值类型：Float / Int */
    UPROPERTY(EditAnywhere, Category = "AddBlackboard")
    EUTBlackboardValueType ValueType = EUTBlackboardValueType::Int;

    /** ValueType=Float 时的增量 */
    UPROPERTY(EditAnywhere, Category = "AddBlackboard")
    float Delta = 1.f;

    /** ValueType=Int 时的增量 */
    UPROPERTY(EditAnywhere, Category = "AddBlackboard")
    int32 IntDelta = 1;
};
