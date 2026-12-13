#include "Tasks/BTTask_CastSkill.h"
#include "AIController.h"
#include "GameFramework/Pawn.h"
#include "Kismet/GameplayStatics.h"
#include "Engine/GameInstance.h"
#include "Skills/UTSkillCooldownSubsystem.h"
#include "Engine/OverlapResult.h"
#include "Engine/World.h"
#include "Components/SkeletalMeshComponent.h"
#include "Animation/AnimSequence.h"
#include "Animation/AnimSingleNodeInstance.h"
#include "Engine/SkeletalMesh.h"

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

        // ---- animEnd 动画时钟（v1.6.0 模拟 / v1.9.0 真实动画）----
        /** 本次施放解析后的剪辑长度（秒）：real 用真实剪辑长度，否则 AnimLength>0 用它，再否则反推 */
        float AnimLength = 0.f;
        /** 本次施放 clamp 到 0~1 的 animEnd */
        float AnimEnd = 1.f;
        /** 本次施放最近一次记录的动画归一化进度 */
        float AnimNorm = 0.f;
        /** 是否走真实动画时钟（配置了 AnimSequence 且加载/播放成功） */
        bool bRealClock = false;
        /** 真实动画剪辑长度（秒），bRealClock 时有效 */
        float RealAnimLength = 0.f;
        /** 真实播放用的组件/资产（弱引用，避免拖住资产生命周期） */
        TWeakObjectPtr<class USkeletalMeshComponent> SkelComp;
        TWeakObjectPtr<class UAnimSequence> LoadedAnim;
        TWeakObjectPtr<class UAnimSequence> LoadedIdle;
        /** 真实动画开始播放的世界时间 */
        float PlayStartTime = -1.f;
        /** 最近一次用于 animNorm 的已播放时长（秒） */
        float LastPlayedTime = 0.f;
        /** 该时长是否来自真实动画实例（UAnimSingleNodeInstance::GetCurrentTime） */
        bool bPlayedFromAnimInstance = false;
        /** 是否真的在 SkeletalMeshComponent 上调用了 PlayAnimation */
        bool bAnimPlayed = false;
        /** 本次施放是否真的播放了 idle 动画 */
        bool bIdlePlayed = false;
        /** "真实动画没在走"的告警只打一次 */
        bool bAnimStallWarned = false;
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

    // ---- 动画时钟选择：优先真实动画（AnimSequence 软引用），否则回退模拟时钟 ----
    Memory->bRealClock = false;
    Memory->RealAnimLength = 0.f;
    Memory->SkelComp = nullptr;
    Memory->LoadedAnim = nullptr;
    Memory->LoadedIdle = nullptr;
    Memory->PlayStartTime = -1.f;
    Memory->LastPlayedTime = 0.f;
    Memory->bPlayedFromAnimInstance = false;
    Memory->bAnimPlayed = false;
    Memory->bIdlePlayed = false;
    Memory->bAnimStallWarned = false;

    Memory->AnimEnd = FMath::Clamp(AnimEnd, 0.f, 1.f);

    if (!AnimSequence.IsNull())
    {
        UAnimSequence* Seq = AnimSequence.LoadSynchronous();
        USkeletalMeshComponent* Skel = Pawn->FindComponentByClass<USkeletalMeshComponent>();
        const bool bSkelUsable = Skel && Skel->GetSkeletalMeshAsset();
        if (Seq && Seq->GetPlayLength() > 0.f && bSkelUsable)
        {
            Memory->LoadedAnim = Seq;
            Memory->RealAnimLength = Seq->GetPlayLength();
            Memory->bRealClock = true;
            Memory->SkelComp = Skel;
            if (!IdleSequence.IsNull())
            {
                Memory->LoadedIdle = IdleSequence.LoadSynchronous();
            }
            // 在 AI 的骨骼网格组件上真实播放动画（单节点模式）
            Skel->SetAnimationMode(EAnimationMode::AnimationSingleNode);
            Skel->PlayAnimation(Seq, false);
            Memory->bAnimPlayed = true;
            Memory->PlayStartTime = Now;
        }
        else
        {
            UE_LOG(LogTemp, Warning,
                TEXT("[BT] animEnd real unavailable id=%s seq=%s loaded=%d len=%.3f skel=%d mesh=%d -> fallback simulated"),
                *SkillId.ToString(), *AnimSequence.ToString(), Seq ? 1 : 0,
                Seq ? Seq->GetPlayLength() : -1.f, Skel ? 1 : 0, bSkelUsable ? 1 : 0);
        }
    }

    if (Memory->bRealClock)
    {
        // real：AnimLength 用剪辑真实长度（不再用配置里的 AnimLength / 反推值）
        Memory->AnimLength = Memory->RealAnimLength;
    }
    else if (AnimLength > 0.f)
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

    const TCHAR* ClockText = Memory->bRealClock ? TEXT("real") : TEXT("simulated");
    UE_LOG(LogTemp, Log,
        TEXT("[BT] skill start id=%s cast=%d duration=%.2fs cooldown=%.2fs hitRadius=%.0f dmg=%.0f ")
        TEXT("animClip=%s animLen=%.3fs animEnd=%.3f retract=%.2fs clock=%s play=%d"),
        *SkillId.ToString(), Memory->CastIndex, Duration, Cooldown, HitRadius, Damage,
        *ClipNameOrNone(AnimClipName), Memory->AnimLength, Memory->AnimEnd, RetractDuration,
        ClockText, Memory->bAnimPlayed ? 1 : 0);

    if (Memory->bRealClock)
    {
        // 与 Unity 侧对齐的汇总行：真实剪辑 + 真实长度 + 起始进度
        UE_LOG(LogTemp, Log,
            TEXT("[BT] animEnd real seq=%s animLen=%.3fs animNorm=0.000 animEnd=%.3f clock=real ")
            TEXT("configLen=%.3fs (real 长度覆盖配置值)"),
            *Memory->LoadedAnim->GetName(), Memory->RealAnimLength, Memory->AnimEnd, AnimLength);
    }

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

    // 动画时钟：real = 真实播放进度 / 真实剪辑长度；simulated = 施放经过时间 / 配置或反推长度
    float AnimNorm = 1.f;
    if (Memory->bRealClock)
    {
        float Played = Elapsed;
        bool bFromAnim = false;
        if (USkeletalMeshComponent* Skel = Memory->SkelComp.Get())
        {
            if (UAnimSingleNodeInstance* Node = Skel->GetSingleNodeInstance())
            {
                const float SeqTime = Node->GetCurrentTime();
                if (SeqTime > 0.f || Elapsed <= 0.05f)
                {
                    Played = SeqTime;
                    bFromAnim = true;
                }
            }
        }
        if (!bFromAnim && !Memory->bAnimStallWarned && Elapsed > 0.5f)
        {
            Memory->bAnimStallWarned = true;
            UE_LOG(LogTemp, Warning,
                TEXT("[BT] animEnd real stall id=%s seq=%s elapsed=%.2fs animTime=0 -> fall back to elapsed as played time"),
                *SkillId.ToString(), *Memory->LoadedAnim->GetName(), Elapsed);
        }
        Memory->LastPlayedTime = Played;
        Memory->bPlayedFromAnimInstance = bFromAnim;
        AnimNorm = Memory->RealAnimLength > 0.f ? Played / Memory->RealAnimLength : 1.f;
    }
    else
    {
        AnimNorm = Memory->AnimLength > 0.f ? Elapsed / Memory->AnimLength : 1.f;
    }
    Memory->AnimNorm = AnimNorm;
    const TCHAR* ClockText = Memory->bRealClock ? TEXT("real") : TEXT("simulated");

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
                TEXT("due=%.3fs bindLen=%.3fs clock=%s seq=%s played=%.3fs"),
                *SkillId.ToString(), Memory->CastIndex, Elapsed, AnimNorm, Memory->AnimEnd, DueSeconds,
                Memory->AnimLength, ClockText,
                Memory->bRealClock && Memory->LoadedAnim.IsValid() ? *Memory->LoadedAnim->GetName() : TEXT("None"),
                Memory->LastPlayedTime);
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
        UE_LOG(LogTemp, Log,
            TEXT("[BT] skill end id=%s cast=%d elapsed=%.2fs animNorm=%.3f lastSwitchNorm=%.3f clock=%s seq=%s"),
            *SkillId.ToString(), Memory->CastIndex, Elapsed, AnimNorm, Memory->LastSwitchNorm, ClockText,
            Memory->bRealClock && Memory->LoadedAnim.IsValid() ? *Memory->LoadedAnim->GetName() : TEXT("None"));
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
    const TCHAR* ClockText = Memory->bRealClock ? TEXT("real") : TEXT("simulated");

    // real 时钟：在 AI 的骨骼网格组件上真实播放 idle（配置了 IdleSequence 才播放）
    if (Memory->bRealClock)
    {
        if (USkeletalMeshComponent* Skel = Memory->SkelComp.Get())
        {
            if (UAnimSequence* IdleSeq = Memory->LoadedIdle.Get())
            {
                Skel->PlayAnimation(IdleSeq, true);
                Memory->bIdlePlayed = true;
            }
        }
    }

    // 与 Unity/验收口径一致的 real 汇总行：真实剪辑 + 真实长度 + 切回时的真实进度
    if (Memory->bRealClock && Memory->LoadedAnim.IsValid())
    {
        UE_LOG(LogTemp, Log, TEXT("[BT] animEnd real seq=%s animLen=%.3fs animNorm=%.3f animEnd=%.3f"),
            *Memory->LoadedAnim->GetName(), Memory->RealAnimLength, Memory->AnimNorm, Memory->AnimEnd);
    }

    UE_LOG(LogTemp, Log,
        TEXT("[BT] animEnd switch skill=%s cast=%d clip=idle from=%s elapsed=%.3fs animNorm=%.3f ")
        TEXT("target=%.3f bindLen=%.3fs reason=%s reached=%d clock=%s seq=%s played=%.3fs animtime=%d playIdle=%d"),
        *SkillId.ToString(), Memory->CastIndex, *ClipNameOrNone(AnimClipName), Elapsed, Memory->AnimNorm,
        Memory->AnimEnd, Memory->AnimLength, Reason, bReachedTarget ? 1 : 0, ClockText,
        Memory->bRealClock && Memory->LoadedAnim.IsValid() ? *Memory->LoadedAnim->GetName() : TEXT("None"),
        Memory->LastPlayedTime, Memory->bPlayedFromAnimInstance ? 1 : 0, Memory->bIdlePlayed ? 1 : 0);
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
