#pragma once

#include "CoreMinimal.h"
#include "BehaviorTree/BTCompositeNode.h"
#include "BTComposite_ReactiveSelector.generated.h"

struct FBTReactiveSelectorMemory : public FBTCompositeMemory
{
    /** 上一次发起抢占的帧号（同一帧只发起一次，避免请求处理前重复排队） */
    uint64 LastPreemptFrame = MAX_uint64;

    /** 上一次抢占到的子节点下标 */
    int32 LastPreemptChild = INDEX_NONE;
};

/**
 * 响应式选择（等价实现 Unity 运行时的 ReactiveSelector）。
 *
 * 和原生 Selector 的差别：原生 Selector 会“粘”在 Running 的子节点上，直到它自己结束；
 * 这里在选中低优先级分支后，由内置驱动服务（UBTService_ReactiveSelectorDriver）每帧
 * 从第一个子节点重评：一旦更高优先级分支的装饰器条件从“不通过”变成“通过”，就请求
 * 从该分支重新开始执行（RequestExecution + Aborted），正在跑的低优先级分支被中断并复位。
 *
 * “可用”的判定使用 UE 的装饰器条件（DoDecoratorsAllowExecution）：
 *  - 有装饰器的分支：所有装饰器条件通过才算可用；
 *  - 没有装饰器的分支：视为始终可用（对应 Unity 每帧都会 tick 第一个子节点）。
 *
 * 驱动服务在构造函数里作为默认子对象挂到 Services，并会在 InitializeFromAsset 里兜底补建；
 * 不依赖 Python 生成器额外挂服务。
 */
UCLASS()
class UETASKS_API UBTComposite_ReactiveSelector : public UBTCompositeNode
{
    GENERATED_BODY()

public:
    UBTComposite_ReactiveSelector(const FObjectInitializer& ObjectInitializer);

    virtual void InitializeFromAsset(UBehaviorTree& Asset) override;

    virtual int32 GetNextChildHandler(struct FBehaviorTreeSearchData& SearchData, int32 PrevChild,
                                      EBTNodeResult::Type LastResult) const override;

    virtual uint16 GetInstanceMemorySize() const override;
    virtual void InitializeMemory(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory,
                                  EBTMemoryInit::Type InitType) const override;
    virtual void CleanupMemory(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory,
                               EBTMemoryClear::Type CleanupType) const override;

    /** 由驱动服务每帧调用：更高优先级分支可用时抢占当前低优先级分支。返回是否发起了抢占。 */
    bool TryPreempt(UBehaviorTreeComponent& OwnerComp);

    /** 是否启用“每帧重评 + 抢占”；关掉后行为退化为普通 Selector（调试/对照用） */
    UPROPERTY(EditAnywhere, Category = "ReactiveSelector")
    bool bEnablePreemption = true;

    /** 抢占时是否打 [BT] 日志 */
    UPROPERTY(EditAnywhere, Category = "ReactiveSelector")
    bool bLogPreemption = true;

#if WITH_EDITOR
    virtual bool CanAbortLowerPriority() const override;
    virtual FName GetNodeIconName() const override;
#endif
};
