#include "Tasks/BTTask_CheckBlackboard.h"
#include "Tasks/BTNodeUtils.h"
#include "BehaviorTree/BehaviorTreeComponent.h"
#include "BehaviorTree/BlackboardComponent.h"

UBTTask_CheckBlackboard::UBTTask_CheckBlackboard()
{
    NodeName = TEXT("比较黑板值");
}

EBTNodeResult::Type UBTTask_CheckBlackboard::ExecuteTask(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory)
{
    UBlackboardComponent* BB = OwnerComp.GetBlackboardComponent();
    if (!BB)
    {
        UE_LOG(LogTemp, Warning, TEXT("[BT] CheckBlackboard failed: no blackboard component (key=%s)"),
            *Key.ToString());
        return EBTNodeResult::Failed;
    }

    bool bMatch = false;
    switch (ValueType)
    {
    case EUTBlackboardValueType::Float:
    {
        const float Actual = BB->GetValueAsFloat(Key);
        bMatch = UETasksBT::CompareFloat(Actual, ExpectedFloat, CompareOp, Tolerance);
        UE_LOG(LogTemp, Log, TEXT("[BT] CheckBlackboard key=%s type=Float actual=%.3f expected=%.3f op=%s result=%s"),
            *Key.ToString(), Actual, ExpectedFloat, UETasksBT::CompareOpName(CompareOp),
            bMatch ? TEXT("pass") : TEXT("fail"));
        break;
    }

    case EUTBlackboardValueType::Int:
    {
        const int32 Actual = BB->GetValueAsInt(Key);
        bMatch = UETasksBT::CompareInt(Actual, ExpectedInt, CompareOp);
        UE_LOG(LogTemp, Log, TEXT("[BT] CheckBlackboard key=%s type=Int actual=%d expected=%d op=%s result=%s"),
            *Key.ToString(), Actual, ExpectedInt, UETasksBT::CompareOpName(CompareOp),
            bMatch ? TEXT("pass") : TEXT("fail"));
        break;
    }

    case EUTBlackboardValueType::Bool:
    {
        const bool bActual = BB->GetValueAsBool(Key);
        bMatch = UETasksBT::CompareBool(bActual, ExpectedBool, CompareOp);
        UE_LOG(LogTemp, Log, TEXT("[BT] CheckBlackboard key=%s type=Bool actual=%s expected=%s op=%s result=%s"),
            *Key.ToString(), bActual ? TEXT("true") : TEXT("false"),
            ExpectedBool ? TEXT("true") : TEXT("false"), UETasksBT::CompareOpName(CompareOp),
            bMatch ? TEXT("pass") : TEXT("fail"));
        break;
    }

    case EUTBlackboardValueType::Object:
    {
        UObject* Actual = BB->GetValueAsObject(Key);
        const FString ActualDesc = Actual ? (IsValid(Actual) ? Actual->GetName() : TEXT("invalid-stale")) : TEXT("None");
        if (!ExpectedObjectKey.IsNone())
        {
            UObject* Expected = BB->GetValueAsObject(ExpectedObjectKey);
            const FString ExpectedDesc = Expected ? (IsValid(Expected) ? Expected->GetName() : TEXT("invalid-stale")) : TEXT("None");
            bMatch = (Actual == Expected);
            bMatch = (CompareOp == EUTBlackboardCompareOp::NotEqual) ? !bMatch : bMatch;
            UE_LOG(LogTemp, Log, TEXT("[BT] CheckBlackboard key=%s type=Object actual=%s expectedKey=%s expected=%s result=%s"),
                *Key.ToString(), *ActualDesc, *ExpectedObjectKey.ToString(), *ExpectedDesc,
                bMatch ? TEXT("pass") : TEXT("fail"));
        }
        else
        {
            bMatch = Actual != nullptr && IsValid(Actual);
            bMatch = (CompareOp == EUTBlackboardCompareOp::NotEqual) ? !bMatch : bMatch;
            UE_LOG(LogTemp, Log, TEXT("[BT] CheckBlackboard key=%s type=Object actual=%s expected=non-empty result=%s"),
                *Key.ToString(), *ActualDesc, bMatch ? TEXT("pass") : TEXT("fail"));
        }
        break;
    }

    default:
        UE_LOG(LogTemp, Warning, TEXT("[BT] CheckBlackboard failed: unknown value type (key=%s)"),
            *Key.ToString());
        return EBTNodeResult::Failed;
    }

    return bMatch ? EBTNodeResult::Succeeded : EBTNodeResult::Failed;
}
