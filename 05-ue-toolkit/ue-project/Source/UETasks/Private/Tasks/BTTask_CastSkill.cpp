#include "Tasks/BTTask_CastSkill.h"
#include "AIController.h"
#include "GameFramework/Pawn.h"
#include "Kismet/GameplayStatics.h"
#include "Engine/OverlapResult.h"
#include "Engine/World.h"

namespace
{
    /** 命中判定发生在技能时长的这个比例 */
    constexpr float HitPhaseRatio = 0.6f;

    /** 节点实例内存：施放开始/结束时间、是否已判定、冷却记账。 */
    struct FBTCastSkillMemory
    {
        float StartTime = -1.f;
        float LastEndTime = -100000.f;
        bool bHitDone = false;
        bool bCasting = false;
        bool bHasCast = false;
    };
}

UBTTask_CastSkill::UBTTask_CastSkill()
{
    NodeName = TEXT("释放技能");
    INIT_TASK_NODE_NOTIFY_FLAGS();
}

uint16 UBTTask_CastSkill::GetInstanceMemorySize() const
{
    return sizeof(FBTCastSkillMemory);
}

void UBTTask_CastSkill::InitializeMemory(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory, EBTMemoryInit::Type InitType) const
{
    FBTCastSkillMemory* Memory = InitializeNodeMemory<FBTCastSkillMemory>(NodeMemory, InitType);
    if (InitType == EBTMemoryInit::Initialize)
    {
        Memory->LastEndTime = -100000.f;
        Memory->bHasCast = false;
    }
}

EBTNodeResult::Type UBTTask_CastSkill::ExecuteTask(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory)
{
    AAIController* Controller = OwnerComp.GetAIOwner();
    APawn* Pawn = Controller ? Controller->GetPawn() : nullptr;
    if (!Pawn || !Pawn->GetWorld())
    {
        UE_LOG(LogTemp, Warning, TEXT("[BT] skill failed: no AI pawn"));
        return EBTNodeResult::Failed;
    }

    FBTCastSkillMemory* Memory = CastInstanceNodeMemory<FBTCastSkillMemory>(NodeMemory);
    const float Now = Pawn->GetWorld()->GetTimeSeconds();

    // 冷却记账：同一任务实例记住上次结束时间；冷却中直接 Failed
    if (Memory->bHasCast && Cooldown > 0.f)
    {
        const float SinceEnd = Now - Memory->LastEndTime;
        if (SinceEnd < Cooldown)
        {
            const float Remaining = Cooldown - SinceEnd;
            UE_LOG(LogTemp, Log, TEXT("[BT] skill cooldown id=%s remaining=%.2fs cooldown=%.2fs reject"),
                *SkillId.ToString(), Remaining, Cooldown);
            return EBTNodeResult::Failed;
        }
    }

    Memory->StartTime = Now;
    Memory->bHitDone = false;
    Memory->bCasting = true;
    Memory->bHasCast = true;

    UE_LOG(LogTemp, Log, TEXT("[BT] skill start id=%s duration=%.2fs cooldown=%.2fs hitRadius=%.0f dmg=%.0f"),
        *SkillId.ToString(), Duration, Cooldown, HitRadius, Damage);
    return EBTNodeResult::InProgress;
}

void UBTTask_CastSkill::TickTask(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory, float DeltaSeconds)
{
    AAIController* Controller = OwnerComp.GetAIOwner();
    APawn* Pawn = Controller ? Controller->GetPawn() : nullptr;
    FBTCastSkillMemory* Memory = CastInstanceNodeMemory<FBTCastSkillMemory>(NodeMemory);
    if (!Pawn || !Pawn->GetWorld() || !Memory)
    {
        FinishLatentTask(OwnerComp, EBTNodeResult::Failed);
        return;
    }

    const float Now = Pawn->GetWorld()->GetTimeSeconds();
    const float Elapsed = Now - Memory->StartTime;

    // 判定帧：Duration * 0.6 做一次球形判定
    if (!Memory->bHitDone && Elapsed >= Duration * HitPhaseRatio)
    {
        Memory->bHitDone = true;
        UE_LOG(LogTemp, Log, TEXT("[BT] skill phase id=%s name=hit elapsed=%.2fs (%.0f%%)"),
            *SkillId.ToString(), Elapsed, HitPhaseRatio * 100.f);
        PerformHit(OwnerComp, Controller, Pawn);
    }

    if (Elapsed >= Duration)
    {
        Memory->bCasting = false;
        Memory->LastEndTime = Now;
        UE_LOG(LogTemp, Log, TEXT("[BT] skill end id=%s elapsed=%.2fs"), *SkillId.ToString(), Elapsed);
        FinishLatentTask(OwnerComp, EBTNodeResult::Succeeded);
    }
}

void UBTTask_CastSkill::PerformHit(UBehaviorTreeComponent& OwnerComp, AAIController* Controller, APawn* Pawn)
{
    UWorld* World = Pawn->GetWorld();
    if (!World)
    {
        return;
    }

    TArray<FOverlapResult> Overlaps;
    FCollisionQueryParams Params(SCENE_QUERY_STAT(BTCastSkill), false, Pawn);
    const bool bHit = World->OverlapMultiByChannel(
        Overlaps, Pawn->GetActorLocation(), FQuat::Identity, ECC_Pawn,
        FCollisionShape::MakeSphere(HitRadius), Params);

    // 与 HitBox 相同的两条规则：按 Actor 去重 + 目标类过滤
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
            UE_LOG(LogTemp, Log, TEXT("[BT] skill hit id=%s target=%s class=%s dmg=%.0f"),
                *SkillId.ToString(), *Other->GetName(), *Other->GetClass()->GetName(), Damage);
            UGameplayStatics::ApplyDamage(Other, Damage, Controller, Pawn, nullptr);
            ++Applied;
        }
    }

    UE_LOG(LogTemp, Log, TEXT("[BT] skill hits id=%s hits=%d dmg=%.0f radius=%.0f"),
        *SkillId.ToString(), Applied, Damage, HitRadius);
}

void UBTTask_CastSkill::OnTaskFinished(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory, EBTNodeResult::Type TaskResult)
{
    FBTCastSkillMemory* Memory = CastInstanceNodeMemory<FBTCastSkillMemory>(NodeMemory);
    if (Memory && Memory->bCasting)
    {
        // 被打断也算一次施放结束，冷却从打断时刻起算
        Memory->bCasting = false;
        UWorld* World = OwnerComp.GetWorld();
        if (World)
        {
            Memory->LastEndTime = World->GetTimeSeconds();
            UE_LOG(LogTemp, Log, TEXT("[BT] skill interrupted id=%s result=%d, cooldown starts now"),
                *SkillId.ToString(), static_cast<int32>(TaskResult));
        }
    }
    Super::OnTaskFinished(OwnerComp, NodeMemory, TaskResult);
}
