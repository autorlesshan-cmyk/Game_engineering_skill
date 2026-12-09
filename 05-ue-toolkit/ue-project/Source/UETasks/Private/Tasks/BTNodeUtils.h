#pragma once

#include "CoreMinimal.h"
#include "Engine/World.h"
#include "NavigationSystem.h"
#include "NavigationSystemTypes.h"
#include "AI/NavigationSystemBase.h"
#include "BehaviorTree/BehaviorTreeComponent.h"
#include "BehaviorTree/BlackboardComponent.h"
#include "Tasks/BTParityTypes.h"

/** 行为树任务共用的小工具：读黑板目标、探测导航、格式化日志、黑板值比较。 */
namespace UETasksBT
{
    /** 从黑板读目标 Actor；键不存在或类型不是 Object 时返回 nullptr。 */
    inline AActor* ReadActorKey(UBehaviorTreeComponent& OwnerComp, FName Key)
    {
        UBlackboardComponent* BB = OwnerComp.GetBlackboardComponent();
        return BB ? Cast<AActor>(BB->GetValueAsObject(Key)) : nullptr;
    }

    /** 世界里是否有可用导航数据（NavMesh）。没烘焙 NavMesh 时返回 false，任务走直线退化路径。 */
    inline bool HasNavigationData(UWorld* World)
    {
        if (!World)
        {
            return false;
        }
        UNavigationSystemV1* NavSys = FNavigationSystem::GetCurrent<UNavigationSystemV1>(World);
        if (!NavSys)
        {
            return false;
        }
        return NavSys->GetDefaultNavDataInstance(FNavigationSystem::DontCreate) != nullptr;
    }

    /** 日志里用的紧凑位置格式。 */
    inline FString FormatLocation(const FVector& V)
    {
        return FString::Printf(TEXT("(%.0f,%.0f,%.0f)"), V.X, V.Y, V.Z);
    }

    /** 黑板值类型 → 日志字符串。 */
    inline const TCHAR* ValueTypeName(EUTBlackboardValueType Type)
    {
        switch (Type)
        {
        case EUTBlackboardValueType::Float: return TEXT("Float");
        case EUTBlackboardValueType::Int: return TEXT("Int");
        case EUTBlackboardValueType::Bool: return TEXT("Bool");
        case EUTBlackboardValueType::Object: return TEXT("Object");
        default: return TEXT("Unknown");
        }
    }

    /** 比较方式 → 日志字符串。 */
    inline const TCHAR* CompareOpName(EUTBlackboardCompareOp Op)
    {
        switch (Op)
        {
        case EUTBlackboardCompareOp::Equal: return TEXT("Equal");
        case EUTBlackboardCompareOp::NotEqual: return TEXT("NotEqual");
        case EUTBlackboardCompareOp::Greater: return TEXT("Greater");
        case EUTBlackboardCompareOp::Less: return TEXT("Less");
        case EUTBlackboardCompareOp::GreaterOrEqual: return TEXT("GreaterOrEqual");
        case EUTBlackboardCompareOp::LessOrEqual: return TEXT("LessOrEqual");
        default: return TEXT("Unknown");
        }
    }

    /** 浮点比较（Actual 在左）。 */
    inline bool CompareFloat(float Actual, float Expected, EUTBlackboardCompareOp Op, float Tolerance)
    {
        switch (Op)
        {
        case EUTBlackboardCompareOp::Equal: return FMath::IsNearlyEqual(Actual, Expected, Tolerance);
        case EUTBlackboardCompareOp::NotEqual: return !FMath::IsNearlyEqual(Actual, Expected, Tolerance);
        case EUTBlackboardCompareOp::Greater: return Actual > Expected;
        case EUTBlackboardCompareOp::Less: return Actual < Expected;
        case EUTBlackboardCompareOp::GreaterOrEqual: return Actual >= Expected;
        case EUTBlackboardCompareOp::LessOrEqual: return Actual <= Expected;
        default: return false;
        }
    }

    /** 整数比较（Actual 在左）。 */
    inline bool CompareInt(int32 Actual, int32 Expected, EUTBlackboardCompareOp Op)
    {
        switch (Op)
        {
        case EUTBlackboardCompareOp::Equal: return Actual == Expected;
        case EUTBlackboardCompareOp::NotEqual: return Actual != Expected;
        case EUTBlackboardCompareOp::Greater: return Actual > Expected;
        case EUTBlackboardCompareOp::Less: return Actual < Expected;
        case EUTBlackboardCompareOp::GreaterOrEqual: return Actual >= Expected;
        case EUTBlackboardCompareOp::LessOrEqual: return Actual <= Expected;
        default: return false;
        }
    }

    /** 布尔比较（只支持 Equal / NotEqual，其它按 Equal 处理）。 */
    inline bool CompareBool(bool Actual, bool Expected, EUTBlackboardCompareOp Op)
    {
        if (Op == EUTBlackboardCompareOp::NotEqual)
        {
            return Actual != Expected;
        }
        return Actual == Expected;
    }

    /** 日志里格式化黑板实际值。 */
    inline FString FormatBlackboardValue(UBlackboardComponent& BB, FName Key, EUTBlackboardValueType Type)
    {
        switch (Type)
        {
        case EUTBlackboardValueType::Float: return FString::Printf(TEXT("%.3f"), BB.GetValueAsFloat(Key));
        case EUTBlackboardValueType::Int: return FString::Printf(TEXT("%d"), BB.GetValueAsInt(Key));
        case EUTBlackboardValueType::Bool: return BB.GetValueAsBool(Key) ? TEXT("true") : TEXT("false");
        case EUTBlackboardValueType::Object:
        {
            UObject* Obj = BB.GetValueAsObject(Key);
            return Obj ? Obj->GetName() : TEXT("None");
        }
        default: return TEXT("?");
        }
    }
}
