#pragma once

#include "CoreMinimal.h"
#include "BehaviorTree/BTService.h"
#include "BTService_ReactiveSelectorDriver.generated.h"

/**
 * UBTComposite_ReactiveSelector 的内置驱动服务：每帧（不做 tick 间隔）调用父组合节点的
 * TryPreempt，检查更高优先级分支的装饰器条件，必要时抢占正在运行的子分支。
 * 只应该作为 UBTComposite_ReactiveSelector 的 Services 子对象存在，不用于其他节点。
 */
UCLASS()
class UETASKS_API UBTService_ReactiveSelectorDriver : public UBTService
{
    GENERATED_BODY()

public:
    UBTService_ReactiveSelectorDriver(const FObjectInitializer& ObjectInitializer);

protected:
    virtual void TickNode(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory, float DeltaSeconds) override;

    /** 是否每帧驱动父组合节点的重评/抢占（调试时可关掉） */
    UPROPERTY(EditAnywhere, Category = "ReactiveSelector")
    bool bEnabled = true;
};
