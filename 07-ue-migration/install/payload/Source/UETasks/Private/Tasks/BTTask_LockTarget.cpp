#include "Tasks/BTTask_LockTarget.h"
#include "Tasks/BTNodeUtils.h"

UBTTask_LockTarget::UBTTask_LockTarget()
{
    NodeName = TEXT("锁定目标");
}

EBTNodeResult::Type UBTTask_LockTarget::ExecuteTask(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory)
{
    UBlackboardComponent* Blackboard = OwnerComp.GetBlackboardComponent();
    if (!Blackboard)
    {
        UE_LOG(LogTemp, Warning, TEXT("[BT] LockTarget failed: no blackboard"));
        return EBTNodeResult::Failed;
    }

    AActor* Target = UETasksBT::ReadActorKey(OwnerComp, TargetKey);
    if (!IsValid(Target))
    {
        // 目标无效：解锁并失败
        Blackboard->SetValueAsBool(LockKey, false);
        UE_LOG(LogTemp, Log, TEXT("[BT] LockTarget target=None locked=0 key=%s result=failed(unlock)"),
            *LockKey.ToString());
        return EBTNodeResult::Failed;
    }

    Blackboard->SetValueAsBool(LockKey, true);
    UE_LOG(LogTemp, Log, TEXT("[BT] LockTarget target=%s locked=1 key=%s result=ok"),
        *Target->GetName(), *LockKey.ToString());
    return EBTNodeResult::Succeeded;
}
