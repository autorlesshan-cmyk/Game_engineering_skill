#include "Tasks/BTTask_HasTarget.h"
#include "Tasks/BTNodeUtils.h"

UBTTask_HasTarget::UBTTask_HasTarget()
{
    NodeName = TEXT("是否有目标");
}

EBTNodeResult::Type UBTTask_HasTarget::ExecuteTask(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory)
{
    AActor* Target = UETasksBT::ReadActorKey(OwnerComp, TargetKey);

    if (!Target)
    {
        UE_LOG(LogTemp, Log, TEXT("[BT] HasTarget key=%s target=None result=failed"), *TargetKey.ToString());
        return EBTNodeResult::Failed;
    }

    if (!IsValid(Target))
    {
        UE_LOG(LogTemp, Log, TEXT("[BT] HasTarget key=%s target=%s result=failed(destroyed)"),
            *TargetKey.ToString(), *GetNameSafe(Target));
        return EBTNodeResult::Failed;
    }

    if (TargetClass && !Target->IsA(TargetClass))
    {
        UE_LOG(LogTemp, Log, TEXT("[BT] HasTarget key=%s target=%s class=%s result=failed(class_mismatch want=%s)"),
            *TargetKey.ToString(), *Target->GetName(), *Target->GetClass()->GetName(),
            *TargetClass->GetName());
        return EBTNodeResult::Failed;
    }

    UE_LOG(LogTemp, Log, TEXT("[BT] HasTarget key=%s target=%s class=%s result=ok"),
        *TargetKey.ToString(), *Target->GetName(), *Target->GetClass()->GetName());
    return EBTNodeResult::Succeeded;
}
