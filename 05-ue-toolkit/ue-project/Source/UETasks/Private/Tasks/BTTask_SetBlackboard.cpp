#include "Tasks/BTTask_SetBlackboard.h"
#include "Tasks/BTNodeUtils.h"
#include "BehaviorTree/BehaviorTreeComponent.h"
#include "BehaviorTree/BlackboardComponent.h"

UBTTask_SetBlackboard::UBTTask_SetBlackboard()
{
    NodeName = TEXT("写黑板");
}

EBTNodeResult::Type UBTTask_SetBlackboard::ExecuteTask(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory)
{
    UBlackboardComponent* BB = OwnerComp.GetBlackboardComponent();
    if (!BB)
    {
        UE_LOG(LogTemp, Warning, TEXT("[BT] SetBlackboard failed: no blackboard component (key=%s)"),
            *Key.ToString());
        return EBTNodeResult::Failed;
    }

    switch (ValueType)
    {
    case EUTBlackboardValueType::Float:
        BB->SetValueAsFloat(Key, FloatValue);
        UE_LOG(LogTemp, Log, TEXT("[BT] SetBlackboard key=%s type=Float value=%.3f"),
            *Key.ToString(), FloatValue);
        break;

    case EUTBlackboardValueType::Int:
        BB->SetValueAsInt(Key, IntValue);
        UE_LOG(LogTemp, Log, TEXT("[BT] SetBlackboard key=%s type=Int value=%d"),
            *Key.ToString(), IntValue);
        break;

    case EUTBlackboardValueType::Bool:
        BB->SetValueAsBool(Key, BoolValue);
        UE_LOG(LogTemp, Log, TEXT("[BT] SetBlackboard key=%s type=Bool value=%s"),
            *Key.ToString(), BoolValue ? TEXT("true") : TEXT("false"));
        break;

    case EUTBlackboardValueType::Object:
    {
        UObject* Source = ObjectSourceKey.IsNone() ? nullptr : BB->GetValueAsObject(ObjectSourceKey);
        BB->SetValueAsObject(Key, Source);
        const FString SourceDesc = Source ? (IsValid(Source) ? Source->GetName() : TEXT("invalid-stale")) : TEXT("None");
        UE_LOG(LogTemp, Log, TEXT("[BT] SetBlackboard key=%s type=Object from=%s value=%s"),
            *Key.ToString(), *ObjectSourceKey.ToString(), *SourceDesc);
        break;
    }

    default:
        UE_LOG(LogTemp, Warning, TEXT("[BT] SetBlackboard failed: unknown value type (key=%s)"),
            *Key.ToString());
        return EBTNodeResult::Failed;
    }

    return EBTNodeResult::Succeeded;
}
