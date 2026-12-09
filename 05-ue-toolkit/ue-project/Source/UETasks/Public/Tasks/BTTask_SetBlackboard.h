#pragma once

#include "CoreMinimal.h"
#include "BehaviorTree/BTTaskNode.h"
#include "Tasks/BTParityTypes.h"
#include "BTTask_SetBlackboard.generated.h"

/**
 * 写黑板（对应 Unity 运行时的 SetBlackboard）。
 *
 * ValueType 决定写哪种类型：
 *  - Float  → FloatValue
 *  - Int    → IntValue
 *  - Bool   → BoolValue
 *  - Object → 从 ObjectSourceKey 指向的黑板键复制对象（通常就是 TargetActor）
 */
UCLASS()
class UETASKS_API UBTTask_SetBlackboard : public UBTTaskNode
{
    GENERATED_BODY()

public:
    UBTTask_SetBlackboard();

    virtual EBTNodeResult::Type ExecuteTask(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory) override;

    /** 目标黑板键名 */
    UPROPERTY(EditAnywhere, Category = "SetBlackboard")
    FName Key = TEXT("TargetActor");

    /** 写入的值类型 */
    UPROPERTY(EditAnywhere, Category = "SetBlackboard")
    EUTBlackboardValueType ValueType = EUTBlackboardValueType::Float;

    /** ValueType=Float 时写入的值 */
    UPROPERTY(EditAnywhere, Category = "SetBlackboard")
    float FloatValue = 1.f;

    /** ValueType=Int 时写入的值 */
    UPROPERTY(EditAnywhere, Category = "SetBlackboard")
    int32 IntValue = 1;

    /** ValueType=Bool 时写入的值 */
    UPROPERTY(EditAnywhere, Category = "SetBlackboard")
    bool BoolValue = true;

    /** ValueType=Object 时：从这个黑板键复制对象（留空表示写 None） */
    UPROPERTY(EditAnywhere, Category = "SetBlackboard")
    FName ObjectSourceKey = TEXT("TargetActor");
};
