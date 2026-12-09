#include "Services/BTService_ReactiveSelectorDriver.h"
#include "Composites/BTComposite_ReactiveSelector.h"

UBTService_ReactiveSelectorDriver::UBTService_ReactiveSelectorDriver(const FObjectInitializer& ObjectInitializer)
    : Super(ObjectInitializer)
{
    NodeName = TEXT("响应式选择驱动");
    INIT_SERVICE_NODE_NOTIFY_FLAGS();

    // 每帧 tick：不做间隔调度（否则抢占会晚到 Interval 秒）
    bTickIntervals = false;
    Interval = 0.f;
    RandomDeviation = 0.f;
}

void UBTService_ReactiveSelectorDriver::TickNode(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory,
                                                 float DeltaSeconds)
{
    if (!bEnabled)
    {
        return;
    }
    if (UBTComposite_ReactiveSelector* Parent = Cast<UBTComposite_ReactiveSelector>(GetParentNode()))
    {
        Parent->TryPreempt(OwnerComp);
    }
}
