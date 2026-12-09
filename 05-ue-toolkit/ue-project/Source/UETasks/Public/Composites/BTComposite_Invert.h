#pragma once

#include "CoreMinimal.h"
#include "BehaviorTree/BTCompositeNode.h"
#include "BTComposite_Invert.generated.h"

/**
 * 反转单子节点的返回值（等价实现 Unity 运行时的 Inverter）。
 *
 * UE 5.8 没有 UBTDecorator_Inverter / BTComposite_Inverter（v1.4.0 已实测：引擎
 * AIModule 里不存在该装饰器类，装饰器只做条件闸门、不反转子节点返回值）。
 * 这里用组合节点实现：单子节点，Succeeded ↔ Failed 互换，Running/Aborted 原样透传。
 *
 * 实现细节：反转发生在 NotifyNodeDeactivation（搜索离开本节点、结果向上冒泡之前），
 * 因此任务子节点和整棵子树子节点都能覆盖；Aborted（父节点抢占）不反转。
 */
UCLASS()
class UETASKS_API UBTComposite_Invert : public UBTCompositeNode
{
    GENERATED_BODY()

public:
    UBTComposite_Invert(const FObjectInitializer& ObjectInitializer);

    virtual int32 GetNextChildHandler(struct FBehaviorTreeSearchData& SearchData, int32 PrevChild,
                                      EBTNodeResult::Type LastResult) const override;

protected:
    virtual void NotifyNodeDeactivation(struct FBehaviorTreeSearchData& SearchData,
                                        EBTNodeResult::Type& NodeResult) const override;

#if WITH_EDITOR
    virtual FName GetNodeIconName() const override;
#endif
};
