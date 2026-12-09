#include "Composites/BTComposite_Invert.h"
#include "BehaviorTree/BehaviorTreeComponent.h"

UBTComposite_Invert::UBTComposite_Invert(const FObjectInitializer& ObjectInitializer)
    : Super(ObjectInitializer)
{
    NodeName = TEXT("反转（单子节点）");
    INIT_COMPOSITE_NODE_NOTIFY_FLAGS();
}

int32 UBTComposite_Invert::GetNextChildHandler(FBehaviorTreeSearchData& SearchData, int32 PrevChild,
                                               EBTNodeResult::Type LastResult) const
{
    // 只有一个子节点：首次激活进入它；它结束后把结果交给父节点，由 NotifyNodeDeactivation 反转。
    if (PrevChild == BTSpecialChild::NotInitialized)
    {
        return 0;
    }
    return BTSpecialChild::ReturnToParent;
}

void UBTComposite_Invert::NotifyNodeDeactivation(FBehaviorTreeSearchData& SearchData,
                                                 EBTNodeResult::Type& NodeResult) const
{
    // 搜索离开本节点、结果向上冒泡之前调用：Succeeded <-> Failed 互换。
    // Aborted（父节点抢占）表示这是流控制，不反转。
    if (!bInvertResult || NodeResult == EBTNodeResult::Aborted)
    {
        if (bLogResult)
        {
            UE_LOG(LogTemp, Log, TEXT("[BT] Invert child=%s -> %s (not inverted)"),
                NodeResult == EBTNodeResult::Succeeded ? TEXT("Succeeded") :
                NodeResult == EBTNodeResult::Failed ? TEXT("Failed") : TEXT("Aborted"),
                NodeResult == EBTNodeResult::Succeeded ? TEXT("Succeeded") :
                NodeResult == EBTNodeResult::Failed ? TEXT("Failed") : TEXT("Aborted"));
        }
        return;
    }

    if (NodeResult == EBTNodeResult::Succeeded)
    {
        NodeResult = EBTNodeResult::Failed;
        if (bLogResult)
        {
            UE_LOG(LogTemp, Log, TEXT("[BT] Invert child=Succeeded -> Failed"));
        }
    }
    else if (NodeResult == EBTNodeResult::Failed)
    {
        NodeResult = EBTNodeResult::Succeeded;
        if (bLogResult)
        {
            UE_LOG(LogTemp, Log, TEXT("[BT] Invert child=Failed -> Succeeded"));
        }
    }
}

#if WITH_EDITOR

FName UBTComposite_Invert::GetNodeIconName() const
{
    return FName("BTEditor.Graph.BTNode.Decorator.Inverter.Icon");
}

#endif // WITH_EDITOR
