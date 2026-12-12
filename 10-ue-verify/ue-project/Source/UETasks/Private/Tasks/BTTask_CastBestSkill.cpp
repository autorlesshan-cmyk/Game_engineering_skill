#include "Tasks/BTTask_CastBestSkill.h"
#include "Tasks/BTNodeUtils.h"
#include "Skills/UTSkillCooldownSubsystem.h"
#include "AIController.h"
#include "BehaviorTree/BehaviorTreeComponent.h"
#include "Engine/GameInstance.h"
#include "Engine/OverlapResult.h"
#include "Engine/World.h"
#include "GameFramework/Pawn.h"
#include "Kismet/GameplayStatics.h"
#include "Engine/GameInstance.h"

namespace
{
    /** 命中判定发生在技能时长的这个比例 */
    constexpr float BestSkillHitPhaseRatio = 0.6f;

    /** 节点实例内存：只存 POD，不放 FString */
    struct FBTCastBestSkillMemory
    {
        float StartTime = -1.f;
        bool bCasting = false;
        bool bHitDone = false;
        int32 ActiveIndex = INDEX_NONE;
    };
}

UBTTask_CastBestSkill::UBTTask_CastBestSkill()
{
    NodeName = TEXT("择优施放技能");
    // TickTask 只有在 bNotifyTick=true 时才会被行为树组件调用（同 BTTask_CastSkill）
    INIT_TASK_NODE_NOTIFY_FLAGS();
}

uint16 UBTTask_CastBestSkill::GetInstanceMemorySize() const
{
    return sizeof(FBTCastBestSkillMemory);
}

void UBTTask_CastBestSkill::InitializeMemory(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory,
                                             EBTMemoryInit::Type InitType) const
{
    FBTCastBestSkillMemory* Memory = InitializeNodeMemory<FBTCastBestSkillMemory>(NodeMemory, InitType);
    if (Memory && InitType == EBTMemoryInit::Initialize)
    {
        Memory->StartTime = -1.f;
        Memory->bCasting = false;
        Memory->bHitDone = false;
        Memory->ActiveIndex = INDEX_NONE;
    }
}

float UBTTask_CastBestSkill::GetCooldownForIndex(int32 Index) const
{
    if (SkillCooldowns.IsValidIndex(Index) && SkillCooldowns[Index] > 0.f)
    {
        return SkillCooldowns[Index];
    }
    return DefaultCooldown;
}

EBTNodeResult::Type UBTTask_CastBestSkill::ExecuteTask(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory)
{
    AAIController* Controller = OwnerComp.GetAIOwner();
    APawn* Pawn = Controller ? Controller->GetPawn() : nullptr;
    if (!Pawn || !Pawn->GetWorld())
    {
        UE_LOG(LogTemp, Warning, TEXT("[BT] CastBestSkill failed: no AI pawn"));
        return EBTNodeResult::Failed;
    }

    if (SkillIds.Num() == 0)
    {
        UE_LOG(LogTemp, Warning, TEXT("[BT] CastBestSkill failed: SkillIds is empty"));
        return EBTNodeResult::Failed;
    }

    FBTCastBestSkillMemory* Memory = CastInstanceNodeMemory<FBTCastBestSkillMemory>(NodeMemory);
    if (!Memory)
    {
        return EBTNodeResult::Failed;
    }

    UGameInstance* GameInstance = Pawn->GetGameInstance();
    UUTSkillCooldownSubsystem* Cooldowns = GameInstance ? GameInstance->GetSubsystem<UUTSkillCooldownSubsystem>() : nullptr;

    int32 ChosenIndex = INDEX_NONE;
    int32 Skipped = 0;
    for (int32 Index = 0; Index < SkillIds.Num(); ++Index)
    {
        const FString& SkillId = SkillIds[Index];
        float Remaining = 0.f;
        if (Cooldowns && Cooldowns->IsSkillCoolingDown(Pawn, SkillId, Remaining))
        {
            UE_LOG(LogTemp, Log, TEXT("[BT] CastBestSkill skip ai=%s id=%s cooling remaining=%.2fs"),
                *Pawn->GetName(), *SkillId, Remaining);
            ++Skipped;
            continue;
        }
        ChosenIndex = Index;
        break;
    }

    if (ChosenIndex == INDEX_NONE)
    {
        UE_LOG(LogTemp, Log, TEXT("[BT] CastBestSkill all_cooling ai=%s skills=%d skipped=%d result=failed"),
            *Pawn->GetName(), SkillIds.Num(), Skipped);
        return EBTNodeResult::Failed;
    }

    const float Cooldown = GetCooldownForIndex(ChosenIndex);
    Memory->StartTime = Pawn->GetWorld()->GetTimeSeconds();
    Memory->bCasting = true;
    Memory->bHitDone = false;
    Memory->ActiveIndex = ChosenIndex;

    UE_LOG(LogTemp, Log,
        TEXT("[BT] CastBestSkill select ai=%s index=%d id=%s skipped_cooling=%d duration=%.2fs cooldown=%.2fs"),
        *Pawn->GetName(), ChosenIndex, *SkillIds[ChosenIndex], Skipped, Duration, Cooldown);
    UE_LOG(LogTemp, Log, TEXT("[BT] CastBestSkill start ai=%s id=%s hitRadius=%.0f dmg=%.0f"),
        *Pawn->GetName(), *SkillIds[ChosenIndex], HitRadius, Damage);

    if (Cooldowns)
    {
        Cooldowns->RecordCast(Pawn, SkillIds[ChosenIndex]);
    }

    return EBTNodeResult::InProgress;
}

void UBTTask_CastBestSkill::TickTask(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory, float DeltaSeconds)
{
    AAIController* Controller = OwnerComp.GetAIOwner();
    APawn* Pawn = Controller ? Controller->GetPawn() : nullptr;
    FBTCastBestSkillMemory* Memory = CastInstanceNodeMemory<FBTCastBestSkillMemory>(NodeMemory);
    if (!Pawn || !Pawn->GetWorld() || !Memory || !SkillIds.IsValidIndex(Memory->ActiveIndex))
    {
        FinishLatentTask(OwnerComp, EBTNodeResult::Failed);
        return;
    }

    const FString& SkillId = SkillIds[Memory->ActiveIndex];
    const float Now = Pawn->GetWorld()->GetTimeSeconds();
    const float Elapsed = Now - Memory->StartTime;

    if (!Memory->bHitDone && Elapsed >= Duration * BestSkillHitPhaseRatio)
    {
        Memory->bHitDone = true;
        UE_LOG(LogTemp, Log, TEXT("[BT] CastBestSkill phase ai=%s id=%s name=hit elapsed=%.2fs"),
            *Pawn->GetName(), *SkillId, Elapsed);
        PerformHit(OwnerComp, Controller, Pawn);
    }

    if (Elapsed >= Duration)
    {
        Memory->bCasting = false;
        const float Cooldown = GetCooldownForIndex(Memory->ActiveIndex);
        if (UGameInstance* GameInstance = Pawn->GetGameInstance())
        {
            if (UUTSkillCooldownSubsystem* Cooldowns = GameInstance->GetSubsystem<UUTSkillCooldownSubsystem>())
            {
                Cooldowns->StartSkillCooldown(Pawn, SkillId, Cooldown);
            }
        }
        UE_LOG(LogTemp, Log, TEXT("[BT] CastBestSkill end ai=%s id=%s elapsed=%.2fs cooldown=%.2fs"),
            *Pawn->GetName(), *SkillId, Elapsed, Cooldown);
        FinishLatentTask(OwnerComp, EBTNodeResult::Succeeded);
    }
}

void UBTTask_CastBestSkill::OnTaskFinished(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory,
                                           EBTNodeResult::Type TaskResult)
{
    FBTCastBestSkillMemory* Memory = CastInstanceNodeMemory<FBTCastBestSkillMemory>(NodeMemory);
    if (Memory && Memory->bCasting)
    {
        // 被打断也算一次施放结束，冷却从打断时刻起算（和 Unity SkillBook 一致）
        Memory->bCasting = false;
        if (SkillIds.IsValidIndex(Memory->ActiveIndex))
        {
            const FString& SkillId = SkillIds[Memory->ActiveIndex];
            const float Cooldown = GetCooldownForIndex(Memory->ActiveIndex);
            if (UGameInstance* GameInstance = OwnerComp.GetWorld() ? OwnerComp.GetWorld()->GetGameInstance() : nullptr)
            {
                if (UUTSkillCooldownSubsystem* Cooldowns = GameInstance->GetSubsystem<UUTSkillCooldownSubsystem>())
                {
                    Cooldowns->StartSkillCooldown(OwnerComp.GetAIOwner() ? OwnerComp.GetAIOwner()->GetPawn() : nullptr,
                        SkillId, Cooldown);
                }
            }
            APawn* Pawn = OwnerComp.GetAIOwner() ? OwnerComp.GetAIOwner()->GetPawn() : nullptr;
            UE_LOG(LogTemp, Log,
                TEXT("[BT] CastBestSkill interrupted ai=%s id=%s result=%d cooldown=%.2fs starts now"),
                Pawn ? *Pawn->GetName() : TEXT("None"), *SkillId, static_cast<int32>(TaskResult), Cooldown);
            if (Pawn)
            {
                if (UGameInstance* GameInstance = Pawn->GetGameInstance())
                {
                    if (UUTSkillCooldownSubsystem* Cooldowns = GameInstance->GetSubsystem<UUTSkillCooldownSubsystem>())
                    {
                        Cooldowns->RecordInterruptedCast(Pawn, SkillId);
                    }
                }
            }
        }
    }
    Super::OnTaskFinished(OwnerComp, NodeMemory, TaskResult);
}

void UBTTask_CastBestSkill::PerformHit(UBehaviorTreeComponent& OwnerComp, AAIController* Controller, APawn* Pawn)
{
    UWorld* World = Pawn ? Pawn->GetWorld() : nullptr;
    if (!World)
    {
        return;
    }

    TArray<FOverlapResult> Overlaps;
    FCollisionQueryParams Params(SCENE_QUERY_STAT(BTCastBestSkill), false, Pawn);
    const bool bHit = World->OverlapMultiByChannel(
        Overlaps, Pawn->GetActorLocation(), FQuat::Identity, ECC_Pawn,
        FCollisionShape::MakeSphere(HitRadius), Params);

    TSet<AActor*> UniqueTargets;
    int32 Applied = 0;
    if (bHit)
    {
        for (const FOverlapResult& Overlap : Overlaps)
        {
            AActor* Other = Overlap.GetActor();
            if (!Other || Other == Pawn)
            {
                continue;
            }
            if (TargetClass && !Other->IsA(TargetClass))
            {
                continue;
            }
            if (UniqueTargets.Contains(Other))
            {
                continue;
            }
            UniqueTargets.Add(Other);
            UE_LOG(LogTemp, Log, TEXT("[BT] CastBestSkill hit ai=%s target=%s class=%s dmg=%.0f"),
                Pawn ? *Pawn->GetName() : TEXT("None"), *Other->GetName(), *Other->GetClass()->GetName(), Damage);
            UGameplayStatics::ApplyDamage(Other, Damage, Controller, Pawn, nullptr);
            if (Pawn)
            {
                if (UGameInstance* GameInstance = Pawn->GetGameInstance())
                {
                    if (UUTSkillCooldownSubsystem* Cooldowns = GameInstance->GetSubsystem<UUTSkillCooldownSubsystem>())
                    {
                        Cooldowns->RecordHit(Pawn, Other);
                    }
                }
            }
            ++Applied;
        }
    }

    UE_LOG(LogTemp, Log, TEXT("[BT] CastBestSkill hits ai=%s hits=%d dmg=%.0f radius=%.0f"),
        Pawn ? *Pawn->GetName() : TEXT("None"), Applied, Damage, HitRadius);
}
