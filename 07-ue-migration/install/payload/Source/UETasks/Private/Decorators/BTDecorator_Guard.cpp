#include "Decorators/BTDecorator_Guard.h"
#include "Tasks/BTNodeUtils.h"
#include "BehaviorTree/BehaviorTreeComponent.h"
#include "BehaviorTree/BlackboardComponent.h"
#include "GameFramework/Actor.h"

UBTDecorator_Guard::UBTDecorator_Guard(const FObjectInitializer& ObjectInitializer)
    : Super(ObjectInitializer)
{
    NodeName = TEXT("守卫（条件失效则中断）");
    INIT_DECORATOR_NODE_NOTIFY_FLAGS();

    // 只做“自身分支失效即中断”：不主动抢占低优先级分支，
    // 抢占交给 UBTComposite_ReactiveSelector（或原生 Selector + Both 装饰器）。
    bAllowAbortNone = false;
    bAllowAbortLowerPri = false;
    bAllowAbortChildNodes = true;
    FlowAbortMode = EBTFlowAbortMode::Self;
}

uint16 UBTDecorator_Guard::GetInstanceMemorySize() const
{
    return sizeof(FBTGuardMemory);
}

void UBTDecorator_Guard::InitializeMemory(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory,
                                          EBTMemoryInit::Type InitType) const
{
    FBTGuardMemory* Memory = InitializeNodeMemory<FBTGuardMemory>(NodeMemory, InitType);
    if (Memory && InitType == EBTMemoryInit::Initialize)
    {
        Memory->bLastResult = 1;
        Memory->bInitialized = 0;
    }
}

void UBTDecorator_Guard::CleanupMemory(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory,
                                       EBTMemoryClear::Type CleanupType) const
{
    CleanupNodeMemory<FBTGuardMemory>(NodeMemory, CleanupType);
}

bool UBTDecorator_Guard::CalculateRawConditionValue(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory) const
{
    switch (ConditionType)
    {
    case EUTGuardConditionType::TargetValid:
    {
        AActor* Target = UETasksBT::ReadActorKey(OwnerComp, TargetKey);
        if (!Target || !IsValid(Target))
        {
            return false;
        }
        if (TargetClass && !Target->IsA(TargetClass))
        {
            return false;
        }
        return true;
    }

    case EUTGuardConditionType::BlackboardKey:
    default:
    {
        UBlackboardComponent* BB = OwnerComp.GetBlackboardComponent();
        if (!BB)
        {
            return false;
        }

        switch (ValueType)
        {
        case EUTBlackboardValueType::Float:
            return UETasksBT::CompareFloat(BB->GetValueAsFloat(Key), ExpectedFloat, CompareOp, Tolerance);
        case EUTBlackboardValueType::Int:
            return UETasksBT::CompareInt(BB->GetValueAsInt(Key), ExpectedInt, CompareOp);
        case EUTBlackboardValueType::Bool:
            return UETasksBT::CompareBool(BB->GetValueAsBool(Key), ExpectedBool, CompareOp);
        case EUTBlackboardValueType::Object:
        {
            UObject* Object = BB->GetValueAsObject(Key);
            const bool bNonEmpty = Object != nullptr && IsValid(Object);
            return (CompareOp == EUTBlackboardCompareOp::NotEqual) ? !bNonEmpty : bNonEmpty;
        }
        default:
            return false;
        }
    }
    }
}

void UBTDecorator_Guard::TickNode(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory, float DeltaSeconds)
{
    Super::TickNode(OwnerComp, NodeMemory, DeltaSeconds);

    FBTGuardMemory* Memory = CastInstanceNodeMemory<FBTGuardMemory>(NodeMemory);
    if (!Memory)
    {
        return;
    }

    const bool bPass = CalculateRawConditionValue(OwnerComp, NodeMemory);
    if (!Memory->bInitialized)
    {
        Memory->bInitialized = 1;
        Memory->bLastResult = bPass ? 1 : 0;
        return;
    }

    if (bPass == (Memory->bLastResult != 0))
    {
        return;
    }
    Memory->bLastResult = bPass ? 1 : 0;

    if (!bPass)
    {
        const FString KeyDesc = (ConditionType == EUTGuardConditionType::TargetValid)
            ? FString::Printf(TEXT("TargetValid:%s"), *TargetKey.ToString())
            : FString::Printf(TEXT("%s(%s)"), *Key.ToString(), UETasksBT::ValueTypeName(ValueType));
        UE_LOG(LogTemp, Log,
            TEXT("[BT] Guard condition lost key=%s -> abort branch (branch result=failed, reset)"),
            *KeyDesc);
        ConditionalFlowAbort(OwnerComp, EBTDecoratorAbortRequest::ConditionResultChanged);
    }
    else
    {
        const FString KeyDesc = (ConditionType == EUTGuardConditionType::TargetValid)
            ? FString::Printf(TEXT("TargetValid:%s"), *TargetKey.ToString())
            : FString::Printf(TEXT("%s(%s)"), *Key.ToString(), UETasksBT::ValueTypeName(ValueType));
        UE_LOG(LogTemp, Log,
            TEXT("[BT] Guard condition recovered key=%s -> wait for ReactiveSelector preempt"), *KeyDesc);
    }
}
