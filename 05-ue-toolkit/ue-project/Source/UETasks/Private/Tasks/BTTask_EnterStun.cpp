#include "Tasks/BTTask_EnterStun.h"
#include "Skills/UTSkillCooldownSubsystem.h"
#include "AIController.h"
#include "Engine/GameInstance.h"
#include "Engine/World.h"
#include "GameFramework/Pawn.h"
#include "GameFramework/PawnMovementComponent.h"

namespace
{
    /** 节点实例内存：硬直结束的世界时间。 */
    struct FBTEnterStunMemory
    {
        float EndTime = -1.f;
    };

    UUTSkillCooldownSubsystem* GetCooldownSubsystem(const APawn* Pawn)
    {
        UGameInstance* GameInstance = Pawn ? Pawn->GetGameInstance() : nullptr;
        return GameInstance ? GameInstance->GetSubsystem<UUTSkillCooldownSubsystem>() : nullptr;
    }
}

UBTTask_EnterStun::UBTTask_EnterStun()
{
    NodeName = TEXT("EnterStun");
    // TickTask 只有在 bNotifyTick=true 时才会被行为树组件调用
    INIT_TASK_NODE_NOTIFY_FLAGS();
}

uint16 UBTTask_EnterStun::GetInstanceMemorySize() const
{
    return sizeof(FBTEnterStunMemory);
}

void UBTTask_EnterStun::InitializeMemory(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory,
                                         EBTMemoryInit::Type InitType) const
{
    FBTEnterStunMemory* Memory = InitializeNodeMemory<FBTEnterStunMemory>(NodeMemory, InitType);
    if (Memory && InitType == EBTMemoryInit::Initialize)
    {
        Memory->EndTime = -1.f;
    }
}

EBTNodeResult::Type UBTTask_EnterStun::ExecuteTask(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory)
{
    AAIController* Controller = OwnerComp.GetAIOwner();
    APawn* Self = Controller ? Controller->GetPawn() : nullptr;
    if (!Self)
    {
        return EBTNodeResult::Failed;
    }

    if (UPawnMovementComponent* Move = Self->GetMovementComponent())
    {
        Move->StopMovementImmediately();
    }

    // 打断记账：技能任务被打断时把技能 id 写进冷却子系统；这里取走并如实记录。
    FString InterruptedSkill(TEXT("None"));
    bool bInterruptCast = false;
    if (UUTSkillCooldownSubsystem* Cooldowns = GetCooldownSubsystem(Self))
    {
        bInterruptCast = Cooldowns->TakeLastInterruptedCast(Self, InterruptedSkill);
    }
    if (!bInterruptCast)
    {
        InterruptedSkill = TEXT("None");
    }

    UE_LOG(LogTemp, Log,
        TEXT("[BT] EnterStun self=%s seconds=%.2f interrupt_cast=%d skill=%s"),
        *Self->GetName(), Seconds, bInterruptCast ? 1 : 0, *InterruptedSkill);

    FBTEnterStunMemory* Memory = CastInstanceNodeMemory<FBTEnterStunMemory>(NodeMemory);
    if (!Memory)
    {
        return EBTNodeResult::Succeeded;
    }

    if (Seconds <= 0.f)
    {
        Memory->EndTime = -1.f;
        return EBTNodeResult::Succeeded;
    }

    const UWorld* World = Self->GetWorld();
    Memory->EndTime = (World ? World->GetTimeSeconds() : 0.f) + Seconds;
    return EBTNodeResult::InProgress;
}

void UBTTask_EnterStun::TickTask(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory, float DeltaSeconds)
{
    AAIController* Controller = OwnerComp.GetAIOwner();
    APawn* Self = Controller ? Controller->GetPawn() : nullptr;
    FBTEnterStunMemory* Memory = CastInstanceNodeMemory<FBTEnterStunMemory>(NodeMemory);
    if (!Self || !Memory)
    {
        FinishLatentTask(OwnerComp, EBTNodeResult::Failed);
        return;
    }

    const UWorld* World = Self->GetWorld();
    const float Now = World ? World->GetTimeSeconds() : 0.f;
    if (Memory->EndTime >= 0.f && Now >= Memory->EndTime)
    {
        UE_LOG(LogTemp, Log, TEXT("[BT] EnterStun end self=%s elapsed=%.2fs"),
            *Self->GetName(), Now - (Memory->EndTime - Seconds));
        Memory->EndTime = -1.f;
        FinishLatentTask(OwnerComp, EBTNodeResult::Succeeded);
    }
}

void UBTTask_EnterStun::OnTaskFinished(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory,
                                       EBTNodeResult::Type TaskResult)
{
    if (TaskResult != EBTNodeResult::Succeeded && TaskResult != EBTNodeResult::InProgress)
    {
        const AAIController* Controller = OwnerComp.GetAIOwner();
        const APawn* Self = Controller ? Controller->GetPawn() : nullptr;
        UE_LOG(LogTemp, Log, TEXT("[BT] EnterStun interrupted self=%s result=%d"),
            Self ? *Self->GetName() : TEXT("None"), static_cast<int32>(TaskResult));
    }
    Super::OnTaskFinished(OwnerComp, NodeMemory, TaskResult);
}
