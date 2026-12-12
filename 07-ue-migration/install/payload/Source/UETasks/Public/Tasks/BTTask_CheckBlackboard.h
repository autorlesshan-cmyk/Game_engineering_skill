#pragma once

#include "CoreMinimal.h"
#include "BehaviorTree/BTTaskNode.h"
#include "Tasks/BTParityTypes.h"
#include "BTTask_CheckBlackboard.generated.h"

/**
 * 比较黑板值（对应 Unity 运行时的 CheckBlackboard）。
 *
 * 相等（或 CompareOp 指定的关系）→ Succeeded，否则 Failed。
 * ValueType=Object 时：ExpectedObjectKey 非空 → 比较两个黑板对象是否同一个；
 * 留空 → 只要求该键上的对象存在且有效（非空）。
 */
UCLASS()
class UETASKS_API UBTTask_CheckBlackboard : public UBTTaskNode
{
    GENERATED_BODY()

public:
    UBTTask_CheckBlackboard();

    virtual EBTNodeResult::Type ExecuteTask(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory) override;

    /** 要检查的黑板键名 */
    UPROPERTY(EditAnywhere, Category = "CheckBlackboard")
    FName Key = TEXT("ParityInt");

    /** 黑板值的类型 */
    UPROPERTY(EditAnywhere, Category = "CheckBlackboard")
    EUTBlackboardValueType ValueType = EUTBlackboardValueType::Int;

    /** 比较方式（Bool/Object 只支持 Equal / NotEqual） */
    UPROPERTY(EditAnywhere, Category = "CheckBlackboard")
    EUTBlackboardCompareOp CompareOp = EUTBlackboardCompareOp::Equal;

    /** ValueType=Float 时期望值 */
    UPROPERTY(EditAnywhere, Category = "CheckBlackboard")
    float ExpectedFloat = 0.f;

    /** ValueType=Int 时期望值 */
    UPROPERTY(EditAnywhere, Category = "CheckBlackboard")
    int32 ExpectedInt = 0;

    /** ValueType=Bool 时期望值 */
    UPROPERTY(EditAnywhere, Category = "CheckBlackboard")
    bool ExpectedBool = true;

    /** ValueType=Object 时可选：与这个黑板键的对象比较；留空则只检查非空 */
    UPROPERTY(EditAnywhere, Category = "CheckBlackboard")
    FName ExpectedObjectKey;

    /** 浮点比较容差 */
    UPROPERTY(EditAnywhere, Category = "CheckBlackboard")
    float Tolerance = 0.001f;
};
