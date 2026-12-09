#include "Tasks/BTTask_IsTargetValid.h"
#include "Tasks/BTNodeUtils.h"

UBTTask_IsTargetValid::UBTTask_IsTargetValid()
{
    NodeName = TEXT("目标有效");
}

EBTNodeResult::Type UBTTask_IsTargetValid::ExecuteTask(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory)
{
    AActor* Target = UETasksBT::ReadActorKey(OwnerComp, TargetKey);
    if (!Target)
    {
        UE_LOG(LogTemp, Log, TEXT("[BT] IsTargetValid key=%s target=None result=failed(empty)"), *TargetKey.ToString());
        return EBTNodeResult::Failed;
    }
    if (!IsValid(Target))
    {
        UE_LOG(LogTemp, Log, TEXT("[BT] IsTargetValid key=%s target=%s result=failed(destroyed)"),
            *TargetKey.ToString(), *Target->GetName());
        return EBTNodeResult::Failed;
    }
    if (TargetClass && !Target->IsA(TargetClass))
    {
        UE_LOG(LogTemp, Log, TEXT("[BT] IsTargetValid target=%s class=%s result=failed(class_mismatch want=%s)"),
            *Target->GetName(), *Target->GetClass()->GetName(), *TargetClass->GetName());
        return EBTNodeResult::Failed;
    }

    UE_LOG(LogTemp, Log, TEXT("[BT] IsTargetValid target=%s class=%s result=ok"),
        *Target->GetName(), *Target->GetClass()->GetName());
    return EBTNodeResult::Succeeded;
}
