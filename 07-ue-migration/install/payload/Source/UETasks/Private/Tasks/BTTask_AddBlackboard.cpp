#include "Tasks/BTTask_AddBlackboard.h"
#include "BehaviorTree/BehaviorTreeComponent.h"
#include "BehaviorTree/BlackboardComponent.h"

UBTTask_AddBlackboard::UBTTask_AddBlackboard()
{
    NodeName = TEXT("黑板数值自增");
}

EBTNodeResult::Type UBTTask_AddBlackboard::ExecuteTask(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory)
{
    UBlackboardComponent* BB = OwnerComp.GetBlackboardComponent();
    if (!BB)
    {
        UE_LOG(LogTemp, Warning, TEXT("[BT] AddBlackboard failed: no blackboard component (key=%s)"),
            *Key.ToString());
        return EBTNodeResult::Failed;
    }

    if (ValueType == EUTBlackboardValueType::Int)
    {
        const int32 Previous = BB->GetValueAsInt(Key);
        const int32 Current = Previous + IntDelta;
        BB->SetValueAsInt(Key, Current);
        UE_LOG(LogTemp, Log, TEXT("[BT] AddBlackboard key=%s type=Int delta=%d before=%d after=%d"),
            *Key.ToString(), IntDelta, Previous, Current);
        return EBTNodeResult::Succeeded;
    }

    if (ValueType == EUTBlackboardValueType::Float)
    {
        const float Previous = BB->GetValueAsFloat(Key);
        const float Current = Previous + Delta;
        BB->SetValueAsFloat(Key, Current);
        UE_LOG(LogTemp, Log, TEXT("[BT] AddBlackboard key=%s type=Float delta=%.3f before=%.3f after=%.3f"),
            *Key.ToString(), Delta, Previous, Current);
        return EBTNodeResult::Succeeded;
    }

    UE_LOG(LogTemp, Warning, TEXT("[BT] AddBlackboard failed: only Float/Int keys are numeric (key=%s)"),
        *Key.ToString());
    return EBTNodeResult::Failed;
}
