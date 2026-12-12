#pragma once

#include "CoreMinimal.h"
#include "BehaviorTree/BTDecorator.h"
#include "Tasks/BTParityTypes.h"
#include "BTDecorator_Guard.generated.h"

struct FBTGuardMemory
{
    /** 上一帧的条件结果 */
    uint8 bLastResult : 1;
    /** 是否已经记录过初始结果 */
    uint8 bInitialized : 1;
};

/**
 * Guard：条件不满足时让所在分支直接失败并复位（等价实现 Unity 运行时的 Guard）。
 *
 * UE 没有“条件 + 主体两个子节点”的装饰器；UE 的等价物是挂在“父组合节点 → 该分支”连线上的
 * 装饰器（FBTCompositeChild::Decorators）：
 *  - 激活闸门：CalculateRawConditionValue 为 false 时该分支根本不会进入；
 *  - 运行期守卫：FlowAbortMode=Self，装饰器随分支激活而注册为可 tick 的 aux 节点，
 *    每帧检查条件；一旦从“通过”变成“不通过”，调用 ConditionalFlowAbort 请求
 *    停用本分支（分支被打断/复位，父组合节点重新选择分支），效果等价于 Guard 的
 *    “条件失效 → 子节点 Reset → 返回 Failure”。
 *
 * 条件来源 ConditionType：
 *  - BlackboardKey：比较一个黑板键（Key/ValueType/CompareOp/期望值）；
 *  - TargetValid：黑板里的目标 Actor 存在且有效（可再限定 TargetClass）。
 *
 * 注意：恢复“通过”时不会主动抢占；要抢占低优先级分支，请把该分支放到
 * UBTComposite_ReactiveSelector 下，由它每帧重评并抢占。
 */
UCLASS()
class UETASKS_API UBTDecorator_Guard : public UBTDecorator
{
    GENERATED_BODY()

public:
    UBTDecorator_Guard(const FObjectInitializer& ObjectInitializer);

    virtual uint16 GetInstanceMemorySize() const override;
    virtual void InitializeMemory(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory,
                                  EBTMemoryInit::Type InitType) const override;
    virtual void CleanupMemory(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory,
                               EBTMemoryClear::Type CleanupType) const override;

protected:
    virtual bool CalculateRawConditionValue(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory) const override;
    virtual void TickNode(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory, float DeltaSeconds) override;

    /** 条件来源 */
    UPROPERTY(EditAnywhere, Category = "Guard")
    EUTGuardConditionType ConditionType = EUTGuardConditionType::BlackboardKey;

    /** ConditionType=BlackboardKey 时要检查的黑板键名 */
    UPROPERTY(EditAnywhere, Category = "Guard")
    FName Key = TEXT("bPanic");

    /** ConditionType=BlackboardKey 时的值类型 */
    UPROPERTY(EditAnywhere, Category = "Guard")
    EUTBlackboardValueType ValueType = EUTBlackboardValueType::Bool;

    /** ConditionType=BlackboardKey 时的比较方式 */
    UPROPERTY(EditAnywhere, Category = "Guard")
    EUTBlackboardCompareOp CompareOp = EUTBlackboardCompareOp::Equal;

    UPROPERTY(EditAnywhere, Category = "Guard")
    float ExpectedFloat = 0.f;

    UPROPERTY(EditAnywhere, Category = "Guard")
    int32 ExpectedInt = 0;

    UPROPERTY(EditAnywhere, Category = "Guard")
    bool ExpectedBool = true;

    /** 浮点比较容差 */
    UPROPERTY(EditAnywhere, Category = "Guard")
    float Tolerance = 0.001f;

    /** ConditionType=TargetValid 时读目标的黑板键名 */
    UPROPERTY(EditAnywhere, Category = "Guard")
    FName TargetKey = TEXT("TargetActor");

    /** ConditionType=TargetValid 时可选的类过滤 */
    UPROPERTY(EditAnywhere, Category = "Guard")
    TSubclassOf<AActor> TargetClass;
};
