#pragma once

#include "CoreMinimal.h"
#include "BTParityTypes.generated.h"

/**
 * 黑板上一次“写/读/比较”所针对的值类型。
 * 对应 Unity 运行时里 SetBlackboard / CheckBlackboard / AddBlackboard 的 value 类型
 * （Unity 只分 double / bool / object，UE 的黑板键是强类型的，所以这里显式声明类型）。
 */
UENUM()
enum class EUTBlackboardValueType : uint8
{
    Float UMETA(DisplayName = "Float"),
    Int UMETA(DisplayName = "Int"),
    Bool UMETA(DisplayName = "Bool"),
    Object UMETA(DisplayName = "Object"),
};

/** 比较方式（CheckBlackboard 与 Guard 装饰器共用）。 */
UENUM()
enum class EUTBlackboardCompareOp : uint8
{
    Equal UMETA(DisplayName = "Equal"),
    NotEqual UMETA(DisplayName = "NotEqual"),
    Greater UMETA(DisplayName = "Greater"),
    Less UMETA(DisplayName = "Less"),
    GreaterOrEqual UMETA(DisplayName = "GreaterOrEqual"),
    LessOrEqual UMETA(DisplayName = "LessOrEqual"),
};

/** Guard 装饰器的条件来源。 */
UENUM()
enum class EUTGuardConditionType : uint8
{
    /** 比较一个黑板键（Key + ValueType + CompareOp） */
    BlackboardKey UMETA(DisplayName = "BlackboardKey"),
    /** 黑板里的目标 Actor 存在且有效（可再限定类） */
    TargetValid UMETA(DisplayName = "TargetValid"),
};
