#include "Tasks/BTTask_CastSkill.h"
#include "AIController.h"
#include "GameFramework/Pawn.h"
#include "Kismet/GameplayStatics.h"
#include "Engine/GameInstance.h"
#include "Skills/UTSkillCooldownSubsystem.h"
#include "Engine/OverlapResult.h"
#include "Engine/World.h"

namespace
{
    /** 命中判定发生在技能时长的这个比例 */
    constexpr float HitPhaseRatio = 0.6f;

    /** 动画进度比较的容差：避免浮点抖动让“到点”晚一帧 */
    constexpr float AnimNormEpsilon = 1e-4f;

    /** 节点实例内存：施放开始/结束时间、判定/收招状态、动画时钟、冷却记账。 */
    struct FBTCastSkillMemory
    {
        float StartTime = -1.f;
        float LastEndTime = -100000.f;

        // ---- animEnd 动画时钟（v1.6.0）----
        /** 本次施放解析后的剪辑长度（秒）：AnimLength>0 用它，否则 Duration / AnimEnd 反推 */
        float AnimLength = 0.f;
        /** 本次施放 clamp 到 0~1 的 animEnd */
        float AnimEnd = 1.f;
        /** 本次施放最近一次记录的动画归一化进度 */
        float AnimNorm = 0.f;
        /** 收招“切回 idle”请求提交时刻 */
        float IdleRequestTime = -1.f;
        /** 真正切回 idle 时的动画进度（-1 = 本次施放还没切回） */
        float LastSwitchNorm = -1.f;
        /** 本树实例第几次施放（只用于日志） */
        int32 CastIndex = 0;

        bool bHitDone = false;
        bool bCasting = false;
        bool bHasCast = false;
        /** 收招的 playAnim idle 事件已提交 */
        bool bRetractRequested = false;
        /** 兜底：playAnim idle 已真正执行 */
        bool bIdleSwitchDone = false;
    };

    FString ClipNameOrNone(const FName& ClipName)
    {
        return ClipName.IsNone() ? FString(TEXT("None")) : ClipName.ToString();
    }

    /** 冷却/观测统计子系统：拿不到（无 GameInstance / 无 World）时返回 nullptr，调用方要判空。 */
    UUTSkillCooldownSubsystem* GetCooldownSubsystem(const APawn* Pawn)
    {
        UGameInstance* GameInstance = Pawn ? Pawn->GetGameInstance() : nullptr;
        return GameInstance ? GameInstance->GetSubsystem<UUTSkillCooldownSubsystem>() : nullptr;
    }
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
        Memory->CastIndex = 0;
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
            if (UUTSkillCooldownSubsystem* Cooldowns = GetCooldownSubsystem(Pawn))
            {
                Cooldowns->RecordCooldownReject(Pawn, SkillId.ToString());
            }
            return EBTNodeResult::Failed;
        }
    }

    Memory->StartTime = Now;
    Memory->bHitDone = false;
    Memory->bCasting = true;
    Memory->bHasCast = true;
    Memory->bRetractRequested = false;
    Memory->bIdleSwitchDone = false;
    Memory->IdleRequestTime = -1.f;
    Memory->LastSwitchNorm = -1.f;
    ++Memory->CastIndex;

    // animEnd 动画时钟：AnimLength<=0 时按 Duration / AnimEnd 反推，保证技能正好覆盖到 animEnd
    Memory->AnimEnd = FMath::Clamp(AnimEnd, 0.f, 1.f);
    if (AnimLength > 0.f)
    {
        Memory->AnimLength = AnimLength;
    }
    else if (Memory->AnimEnd > 0.f)
    {
        Memory->AnimLength = Duration / Memory->AnimEnd;
    }
    else
    {
        Memory->AnimLength = FMath::Max(Duration, 0.01f);
    }
    if (Memory->AnimLength <= 0.f)
    {
        Memory->AnimLength = FMath::Max(Duration, 0.01f);
    }
    Memory->AnimNorm = 0.f;

    UE_LOG(LogTemp, Log,
        TEXT("[BT] skill start id=%s cast=%d duration=%.2fs cooldown=%.2fs hitRadius=%.0f dmg=%.0f ")
        TEXT("animClip=%s animLen=%.3fs animEnd=%.3f retract=%.2fs"),
        *SkillId.ToString(), Memory->CastIndex, Duration, Cooldown, HitRadius, Damage,
        *ClipNameOrNone(AnimClipName), Memory->AnimLength, Memory->AnimEnd, RetractDuration);

    if (UUTSkillCooldownSubsystem* Cooldowns = GetCooldownSubsystem(Pawn))
    {
        Cooldowns->RecordCast(Pawn, SkillId.ToString());
    }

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

    // 可测动画时钟：归一化进度 = 施放经过时间 / 剪辑长度
    const float AnimNorm = Memory->AnimLength > 0.f ? Elapsed / Memory->AnimLength : 1.f;
    Memory->AnimNorm = AnimNorm;

    // 判定帧：Duration * 0.6 做一次球形判定（animEnd 不改变命中判定）
    if (!Memory->bHitDone && Elapsed >= Duration * HitPhaseRatio)
    {
        Memory->bHitDone = true;
        UE_LOG(LogTemp, Log, TEXT("[BT] skill phase id=%s name=hit elapsed=%.2fs (%.0f%%)"),
            *SkillId.ToString(), Elapsed, HitPhaseRatio * 100.f);
        PerformHit(OwnerComp, Controller, Pawn);
    }

    // 收招：提交 playAnim idle 事件。动画进度未到 animEnd 就挂起，避免硬切。
    const float ClampedRetract = FMath::Clamp(RetractDuration, 0.f, Duration);
    const float RetractStart = FMath::Max(0.f, Duration - ClampedRetract);
    if (!Memory->bRetractRequested && Elapsed >= RetractStart)
    {
        Memory->bRetractRequested = true;
        Memory->IdleRequestTime = Now;
        if (AnimNorm + AnimNormEpsilon >= Memory->AnimEnd)
        {
            // 提交时就已经到点（剪辑很短 / animEnd 很小）：立即切回
            ExecuteIdleSwitch(OwnerComp, NodeMemory, Elapsed, true, TEXT("retract"));
        }
        else
        {
            const float DueSeconds = Memory->AnimEnd * Memory->AnimLength;
            UE_LOG(LogTemp, Log,
                TEXT("[BT] animEnd defer skill=%s cast=%d clip=idle elapsed=%.3fs animNorm=%.3f animEnd=%.3f ")
                TEXT("due=%.3fs bindLen=%.3fs"),
                *SkillId.ToString(), Memory->CastIndex, Elapsed, AnimNorm, Memory->AnimEnd, DueSeconds,
                Memory->AnimLength);
        }
    }
    else if (Memory->bRetractRequested && !Memory->bIdleSwitchDone
             && AnimNorm + AnimNormEpsilon >= Memory->AnimEnd)
    {
        // 挂起的切回请求到点：执行，并打印实际切回时的动画进度
        ExecuteIdleSwitch(OwnerComp, NodeMemory, Elapsed, true, TEXT("anim-end"));
    }

    if (Elapsed >= Duration)
    {
        if (!Memory->bIdleSwitchDone)
        {
            // 技能结束时动画还没到 animEnd（剪辑比技能长 / 收招事件被漏）：结束前强制切回并如实记录进度
            ExecuteIdleSwitch(OwnerComp, NodeMemory, Elapsed,
                              AnimNorm + AnimNormEpsilon >= Memory->AnimEnd, TEXT("skill-end"));
        }
        Memory->bCasting = false;
        Memory->LastEndTime = Now;
        UE_LOG(LogTemp, Log, TEXT("[BT] skill end id=%s cast=%d elapsed=%.2fs animNorm=%.3f lastSwitchNorm=%.3f"),
            *SkillId.ToString(), Memory->CastIndex, Elapsed, AnimNorm, Memory->LastSwitchNorm);
        FinishLatentTask(OwnerComp, EBTNodeResult::Succeeded);
    }
}

void UBTTask_CastSkill::ExecuteIdleSwitch(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory, float Elapsed,
                                          bool bReachedTarget, const TCHAR* Reason)
{
    FBTCastSkillMemory* Memory = CastInstanceNodeMemory<FBTCastSkillMemory>(NodeMemory);
    if (!Memory || Memory->bIdleSwitchDone)
    {
        return;
    }
    Memory->bIdleSwitchDone = true;
    Memory->LastSwitchNorm = Memory->AnimNorm;

    // 模拟“执行 playAnim idle”：记录切回时刻的真实动画进度（UE 侧没有 Animator，用动画时钟代替）
    UE_LOG(LogTemp, Log,
        TEXT("[BT] animEnd switch skill=%s cast=%d clip=idle from=%s elapsed=%.3fs animNorm=%.3f ")
        TEXT("target=%.3f bindLen=%.3fs reason=%s reached=%d"),
        *SkillId.ToString(), Memory->CastIndex, *ClipNameOrNone(AnimClipName), Elapsed, Memory->AnimNorm,
        Memory->AnimEnd, Memory->AnimLength, Reason, bReachedTarget ? 1 : 0);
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
            UE_LOG(LogTemp, Log,
                TEXT("[BT] skill interrupted id=%s cast=%d result=%d, cooldown starts now (lastEnd=%.2f)"),
                *SkillId.ToString(), Memory->CastIndex, static_cast<int32>(TaskResult), Memory->LastEndTime);

            // 记录“被打断的技能”：EnterStun 打断施放后取走它，打 interrupt_cast=1 skill=... 日志。
            if (AAIController* Controller = OwnerComp.GetAIOwner())
            {
                APawn* Pawn = Controller->GetPawn();
                if (UUTSkillCooldownSubsystem* Cooldowns = GetCooldownSubsystem(Pawn))
                {
                    Cooldowns->RecordInterruptedCast(Pawn, SkillId.ToString());
                }
            }
        }
    }
    Super::OnTaskFinished(OwnerComp, NodeMemory, TaskResult);
}
