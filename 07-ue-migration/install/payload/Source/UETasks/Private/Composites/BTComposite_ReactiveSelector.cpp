#include "Composites/BTComposite_ReactiveSelector.h"
#include "Services/BTService_ReactiveSelectorDriver.h"
#include "BehaviorTree/BTService.h"
#include "BehaviorTree/BehaviorTreeComponent.h"

UBTComposite_ReactiveSelector::UBTComposite_ReactiveSelector(const FObjectInitializer& ObjectInitializer)
    : Super(ObjectInitializer)
{
    NodeName = TEXT("响应式选择（每帧重评）");
    INIT_COMPOSITE_NODE_NOTIFY_FLAGS();

    // 每帧重评需要一个可 tick 的 aux 节点；驱动服务作为本组合节点的默认子对象存在。
    UBTService_ReactiveSelectorDriver* Driver =
        CreateDefaultSubobject<UBTService_ReactiveSelectorDriver>(TEXT("ReactiveSelectorDriver"));
    if (Driver)
    {
        Services.AddUnique(Driver);
    }
}

void UBTComposite_ReactiveSelector::InitializeFromAsset(UBehaviorTree& Asset)
{
    Super::InitializeFromAsset(Asset);

    // 兜底：构造函数里的默认子对象在某些序列化路径下可能没被保存/加载，
    // 这里保证运行时一定有一个驱动服务（Services 会在 BehaviorTreeManager 里被实例化并 tick）。
    bool bHasDriver = false;
    for (const UBTService* Service : Services)
    {
        if (Cast<UBTService_ReactiveSelectorDriver>(Service))
        {
            bHasDriver = true;
            break;
        }
    }
    if (!bHasDriver)
    {
        UBTService_ReactiveSelectorDriver* Driver =
            NewObject<UBTService_ReactiveSelectorDriver>(this, TEXT("ReactiveSelectorDriver_Runtime"));
        if (Driver)
        {
            Services.Add(Driver);
        }
    }
}

int32 UBTComposite_ReactiveSelector::GetNextChildHandler(FBehaviorTreeSearchData& SearchData,
                                                         int32 PrevChild, EBTNodeResult::Type LastResult) const
{
    // 和原生 Selector 相同的“挑第一个能跑的子节点”行为；
    // “每帧重评 + 抢占”由驱动服务调用 TryPreempt 完成。
    int32 NextChildIdx = BTSpecialChild::ReturnToParent;

    if (PrevChild == BTSpecialChild::NotInitialized)
    {
        NextChildIdx = 0;
    }
    else if (LastResult == EBTNodeResult::Failed && (PrevChild + 1) < GetChildrenNum())
    {
        NextChildIdx = PrevChild + 1;
    }

    return NextChildIdx;
}

uint16 UBTComposite_ReactiveSelector::GetInstanceMemorySize() const
{
    return sizeof(FBTReactiveSelectorMemory);
}

void UBTComposite_ReactiveSelector::InitializeMemory(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory,
                                                     EBTMemoryInit::Type InitType) const
{
    FBTReactiveSelectorMemory* Memory = InitializeNodeMemory<FBTReactiveSelectorMemory>(NodeMemory, InitType);
    if (Memory && InitType == EBTMemoryInit::Initialize)
    {
        Memory->LastPreemptFrame = MAX_uint64;
        Memory->LastPreemptChild = INDEX_NONE;
    }
}

void UBTComposite_ReactiveSelector::CleanupMemory(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory,
                                                  EBTMemoryClear::Type CleanupType) const
{
    CleanupNodeMemory<FBTReactiveSelectorMemory>(NodeMemory, CleanupType);
}

bool UBTComposite_ReactiveSelector::TryPreempt(UBehaviorTreeComponent& OwnerComp)
{
    if (!bEnablePreemption)
    {
        return false;
    }

    if (Children.Num() < 2)
    {
        return false;
    }

    const int32 InstanceIdx = OwnerComp.FindInstanceContainingNode(this);
    if (InstanceIdx == INDEX_NONE)
    {
        return false;
    }

    FBTReactiveSelectorMemory* Memory =
        reinterpret_cast<FBTReactiveSelectorMemory*>(OwnerComp.GetNodeMemory(this, InstanceIdx));
    if (!Memory)
    {
        return false;
    }

    // 同一帧只发起一次，避免请求还没被处理就重复排队
    if (Memory->LastPreemptFrame == static_cast<uint64>(GFrameCounter))
    {
        return false;
    }

    // CurrentChild 是组合节点上一次激活的子分支；只有正在跑低优先级分支时才有抢占的意义。
    const int32 ActiveChild = Memory->CurrentChild;
    if (ActiveChild <= 0 || ActiveChild >= Children.Num())
    {
        return false;
    }

    for (int32 ChildIdx = 0; ChildIdx < ActiveChild; ++ChildIdx)
    {
        // “可用” = 该分支连线上的装饰器条件全部通过；没有装饰器的分支视为始终可用。
        const bool bAvailable = Children[ChildIdx].Decorators.Num() == 0 ||
            DoDecoratorsAllowExecution(OwnerComp, InstanceIdx, ChildIdx);
        if (!bAvailable)
        {
            continue;
        }

        Memory->LastPreemptFrame = static_cast<uint64>(GFrameCounter);
        Memory->LastPreemptChild = ChildIdx;

        if (bLogPreemption)
        {
            UE_LOG(LogTemp, Log,
                TEXT("[BT] ReactiveSelector preempt activeChild=%d preemptChild=%d depth=%d result=abort-old-branch"),
                ActiveChild, ChildIdx, static_cast<int32>(GetTreeDepth()));
        }

        // Aborted + 子节点下标 = “切到更高优先级分支”：中断当前任务、从该分支重新开始搜索。
        OwnerComp.RequestExecution(this, InstanceIdx, this, ChildIdx, EBTNodeResult::Aborted);
        return true;
    }

    return false;
}

#if WITH_EDITOR

bool UBTComposite_ReactiveSelector::CanAbortLowerPriority() const
{
    // 允许分支装饰器用低优先级中断（Both/LowerPriority）配合本节点
    return true;
}

FName UBTComposite_ReactiveSelector::GetNodeIconName() const
{
    return FName("BTEditor.Graph.BTNode.Composite.Selector.Icon");
}

#endif // WITH_EDITOR
