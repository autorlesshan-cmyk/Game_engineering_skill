#include "Test/RuntimeTestRunnerL4.h"
#include "Test/TestAgentPawn.h"
#include "Test/TargetDummy.h"
#include "Skills/UTSkillCooldownSubsystem.h"
#include "AIController.h"
#include "BehaviorTree/BehaviorTree.h"
#include "BehaviorTree/BehaviorTreeComponent.h"
#include "BehaviorTree/BlackboardComponent.h"
#include "Engine/GameInstance.h"
#include "Engine/World.h"
#include "EngineUtils.h"
#include "TimerManager.h"
#include "Misc/App.h"

namespace
{
    /** 默认树资产路径（可用 UPROPERTY TreePath/SecondaryTreePath 覆盖） */
    const TCHAR* DefaultDieTree = TEXT("/Game/AI/BT_MonsterDie.BT_MonsterDie");
    const TCHAR* DefaultMultiTree = TEXT("/Game/AI/BT_MonsterMulti.BT_MonsterMulti");
    const TCHAR* DefaultStunTree = TEXT("/Game/AI/BT_MonsterStun.BT_MonsterStun");

    /** 状态采样间隔（秒，世界时间）：Multi 用例的两两距离也按这个频率采样 */
    constexpr float StateInterval = 0.25f;

    /** 可重建成同一位置的延迟（等旧 Actor 真正销毁） */
    constexpr float RespawnDelay = 0.3f;

    /** 两 AI 距离小于该值算“位置重叠”，如实记录 */
    constexpr float OverlapDistance = 50.f;

    FVector DieDummyLocation() { return FVector(400.f, 400.f, 0.f); }
    FVector DieSelfLocation() { return FVector(0.f, 400.f, 0.f); }
    FVector DieOtherLocation() { return FVector(0.f, 1200.f, 0.f); }
    FVector StunLocation() { return FVector(0.f, 400.f, 0.f); }
    FVector ReuseDummyLocation() { return FVector(400.f, 400.f, 0.f); }
    FVector ReuseAgentLocation() { return FVector(0.f, 400.f, 0.f); }
    FVector MultiDummyLocation() { return FVector(2000.f, 2000.f, 0.f); }
}

ARuntimeTestRunnerL4::ARuntimeTestRunnerL4()
{
    PrimaryActorTick.bCanEverTick = false;
}

void ARuntimeTestRunnerL4::ConfigureL4Run(const FString& InMode, const FString& InTreePath,
                                          const FString& InSecondaryTreePath, float InRunSeconds)
{
    Mode = InMode;
    TreePath = InTreePath;
    SecondaryTreePath = InSecondaryTreePath;
    RunSeconds = InRunSeconds;
}

void ARuntimeTestRunnerL4::BeginPlay()
{
    Super::BeginPlay();

    UWorld* World = GetWorld();
    if (!World)
    {
        return;
    }

    ModeUpper = Mode.ToUpper();
    if (ModeUpper == TEXT("DIE"))
    {
        if (TreePath.IsEmpty()) TreePath = DefaultDieTree;
        if (SecondaryTreePath.IsEmpty()) SecondaryTreePath = DefaultMultiTree;
    }
    else if (ModeUpper == TEXT("STUN"))
    {
        if (TreePath.IsEmpty()) TreePath = DefaultStunTree;
    }
    else if (ModeUpper == TEXT("MULTI") || ModeUpper == TEXT("REUSE"))
    {
        if (TreePath.IsEmpty()) TreePath = DefaultMultiTree;
    }
    else
    {
        UE_LOG(LogTemp, Error, TEXT("[TEST] l4 runner unknown mode=%s (Die/Stun/Multi/Reuse)"), *Mode);
        FGenericPlatformMisc::RequestExit(false);
        return;
    }

    UE_LOG(LogTemp, Log,
        TEXT("[TEST] l4 runner begin mode=%s tree=%s secondary=%s runSeconds=%.1f stunAt=%.2f destroyAt=%.2f"),
        *ModeUpper, *TreePath, *SecondaryTreePath, RunSeconds, StunAt, DestroyAt);

    if (ModeUpper == TEXT("DIE"))
    {
        StartDieMode();
    }
    else if (ModeUpper == TEXT("STUN"))
    {
        StartStunMode();
    }
    else if (ModeUpper == TEXT("MULTI"))
    {
        StartMultiMode();
    }
    else if (ModeUpper == TEXT("REUSE"))
    {
        StartReuseMode();
    }

    if (!bStarted)
    {
        UE_LOG(LogTemp, Error, TEXT("[TEST] l4 runner start failed mode=%s"), *ModeUpper);
        FGenericPlatformMisc::RequestExit(false);
        return;
    }

    World->GetTimerManager().SetTimer(StateTimerHandle,
        FTimerDelegate::CreateUObject(this, &ARuntimeTestRunnerL4::LogState), StateInterval, true);
    World->GetTimerManager().SetTimer(EndTimerHandle,
        FTimerDelegate::CreateUObject(this, &ARuntimeTestRunnerL4::FinishTest), RunSeconds, false);
}

// ----------------------------------------------------------------------------
// 用例搭建
// ----------------------------------------------------------------------------

void ARuntimeTestRunnerL4::StartDieMode()
{
    UWorld* World = GetWorld();
    UBehaviorTree* DieTree = LoadObject<UBehaviorTree>(nullptr, *TreePath);
    UBehaviorTree* OtherTree = LoadObject<UBehaviorTree>(nullptr, *SecondaryTreePath);
    if (!World || !DieTree || !OtherTree)
    {
        UE_LOG(LogTemp, Error, TEXT("[TEST] die tree missing die=%d other=%d (die=%s other=%s)"),
            DieTree ? 1 : 0, OtherTree ? 1 : 0, *TreePath, *SecondaryTreePath);
        return;
    }

    DummySpawnLocation = DieDummyLocation();
    FActorSpawnParameters Params;
    Params.SpawnCollisionHandlingOverride = ESpawnActorCollisionHandlingMethod::AlwaysSpawn;
    Dummy = World->SpawnActor<ATargetDummy>(ATargetDummy::StaticClass(), DummySpawnLocation,
        FRotator::ZeroRotator, Params);
    if (!Dummy.IsValid())
    {
        UE_LOG(LogTemp, Error, TEXT("[TEST] die spawn dummy failed"));
        return;
    }
    UE_LOG(LogTemp, Log, TEXT("[TEST] die begin ais=2 runSeconds=%.1f dummy=%s pos=%s"),
        RunSeconds, *Dummy->GetName(), *FormatLocation(DummySpawnLocation));

    // AI0：树里有 Die（Sequence[Log, Wait, Die]）
    if (!SpawnAgent(DieSelfLocation(), DieTree, TEXT("die-self"))) return;
    // AI1：普通战斗树，验证“其他 AI 的树继续跑、不受影响”
    if (!SpawnAgent(DieOtherLocation(), OtherTree, TEXT("die-other"))) return;

    bStarted = true;
}

void ARuntimeTestRunnerL4::StartStunMode()
{
    UWorld* World = GetWorld();
    UBehaviorTree* Tree = LoadObject<UBehaviorTree>(nullptr, *TreePath);
    if (!World || !Tree)
    {
        UE_LOG(LogTemp, Error, TEXT("[TEST] stun tree missing: %s"), *TreePath);
        return;
    }

    DummySpawnLocation = DieDummyLocation();
    FActorSpawnParameters Params;
    Params.SpawnCollisionHandlingOverride = ESpawnActorCollisionHandlingMethod::AlwaysSpawn;
    Dummy = World->SpawnActor<ATargetDummy>(ATargetDummy::StaticClass(), DummySpawnLocation,
        FRotator::ZeroRotator, Params);
    if (!Dummy.IsValid())
    {
        UE_LOG(LogTemp, Error, TEXT("[TEST] stun spawn dummy failed"));
        return;
    }
    UE_LOG(LogTemp, Log, TEXT("[TEST] stun begin ais=1 runSeconds=%.1f stunAt=%.2f dummy=%s pos=%s"),
        RunSeconds, StunAt, *Dummy->GetName(), *FormatLocation(DummySpawnLocation));

    if (!SpawnAgent(StunLocation(), Tree, TEXT("stun-ai"))) return;

    if (StunAt > 0.f)
    {
        World->GetTimerManager().SetTimer(ActionTimerHandle,
            FTimerDelegate::CreateUObject(this, &ARuntimeTestRunnerL4::TriggerStun), StunAt, false);
    }

    bStarted = true;
}

void ARuntimeTestRunnerL4::StartMultiMode()
{
    UWorld* World = GetWorld();
    UBehaviorTree* Tree = LoadObject<UBehaviorTree>(nullptr, *TreePath);
    if (!World || !Tree)
    {
        UE_LOG(LogTemp, Error, TEXT("[TEST] multi tree missing: %s"), *TreePath);
        return;
    }

    DummySpawnLocation = MultiDummyLocation();
    FActorSpawnParameters Params;
    Params.SpawnCollisionHandlingOverride = ESpawnActorCollisionHandlingMethod::AlwaysSpawn;
    Dummy = World->SpawnActor<ATargetDummy>(ATargetDummy::StaticClass(), DummySpawnLocation,
        FRotator::ZeroRotator, Params);
    if (!Dummy.IsValid())
    {
        UE_LOG(LogTemp, Error, TEXT("[TEST] multi spawn dummy failed"));
        return;
    }

    UE_LOG(LogTemp, Log, TEXT("[TEST] multi begin ais=4 runSeconds=%.1f stagger=%.2f dummy=%s pos=%s"),
        RunSeconds, StaggerSeconds, *Dummy->GetName(), *FormatLocation(DummySpawnLocation));

    // 四个 AI 围在 Dummy 四周 600 处：各自独立选敌/移动/施放，互不共享冷却
    const FVector Offsets[] = {
        FVector(600.f, 0.f, 0.f), FVector(-600.f, 0.f, 0.f),
        FVector(0.f, 600.f, 0.f), FVector(0.f, -600.f, 0.f)
    };
    for (int32 Index = 0; Index < 4; ++Index)
    {
        const FString Tag = FString::Printf(TEXT("multi-ai%d"), Index);
        // 错开启动：AI0 立刻跑，AI1/2/3 分别晚 StaggerSeconds 的整数倍。
        // 目的：让“A 的技能还在冷却时，B 能独立开始同一技能”成为日志里可观察的事实，
        // 否则 4 个 AI 完全对称，无法从日志区分“按 AI 隔离”和“全局共享冷却”。
        const float StartDelay = StaggerSeconds * static_cast<float>(Index);
        if (!SpawnAgent(DummySpawnLocation + Offsets[Index], Tree, Tag, StartDelay))
        {
            return;
        }
    }

    bStarted = true;
}

void ARuntimeTestRunnerL4::StartReuseMode()
{
    UWorld* World = GetWorld();
    UBehaviorTree* Tree = LoadObject<UBehaviorTree>(nullptr, *TreePath);
    if (!World || !Tree)
    {
        UE_LOG(LogTemp, Error, TEXT("[TEST] reuse tree missing: %s"), *TreePath);
        return;
    }

    DummySpawnLocation = ReuseDummyLocation();
    FActorSpawnParameters Params;
    Params.SpawnCollisionHandlingOverride = ESpawnActorCollisionHandlingMethod::AlwaysSpawn;
    Dummy = World->SpawnActor<ATargetDummy>(ATargetDummy::StaticClass(), DummySpawnLocation,
        FRotator::ZeroRotator, Params);
    if (!Dummy.IsValid())
    {
        UE_LOG(LogTemp, Error, TEXT("[TEST] reuse spawn dummy failed"));
        return;
    }

    ReuseLocation = ReuseAgentLocation();
    UE_LOG(LogTemp, Log, TEXT("[TEST] reuse begin ais=1 runSeconds=%.1f destroyAt=%.2f spawn=%s"),
        RunSeconds, DestroyAt, *FormatLocation(ReuseLocation));

    if (!SpawnAgent(ReuseLocation, Tree, TEXT("reuse-ai"))) return;

    if (DestroyAt > 0.f)
    {
        World->GetTimerManager().SetTimer(ActionTimerHandle,
            FTimerDelegate::CreateUObject(this, &ARuntimeTestRunnerL4::DestroyForReuse), DestroyAt, false);
    }

    bStarted = true;
}

AAIController* ARuntimeTestRunnerL4::SpawnAgent(const FVector& Location, UBehaviorTree* Tree,
                                                const FString& Tag, float StartDelay)
{
    UWorld* World = GetWorld();
    if (!World || !Tree)
    {
        UE_LOG(LogTemp, Error, TEXT("[TEST] l4 spawn agent failed tag=%s world=%d tree=%d"),
            *Tag, World ? 1 : 0, Tree ? 1 : 0);
        return nullptr;
    }

    FActorSpawnParameters Params;
    Params.SpawnCollisionHandlingOverride = ESpawnActorCollisionHandlingMethod::AlwaysSpawn;
    AAIController* Controller = World->SpawnActor<AAIController>(AAIController::StaticClass(),
        FVector::ZeroVector, FRotator::ZeroRotator, Params);
    ATestAgentPawn* Pawn = World->SpawnActor<ATestAgentPawn>(ATestAgentPawn::StaticClass(),
        Location, FRotator::ZeroRotator, Params);
    if (!Controller || !Pawn)
    {
        UE_LOG(LogTemp, Error, TEXT("[TEST] l4 spawn agent failed tag=%s controller=%d pawn=%d"),
            *Tag, Controller ? 1 : 0, Pawn ? 1 : 0);
        if (Controller) Controller->Destroy();
        if (Pawn) Pawn->Destroy();
        return nullptr;
    }

    Controller->Possess(Pawn);

    FAgentEntry Entry;
    Entry.Controller = Controller;
    Entry.Pawn = Pawn;
    Entry.Tree = Tree;
    Entry.SpawnLocation = Location;
    Entry.Tag = Tag;
    Entry.bTreeStarted = false;
    Agents.Add(Entry);

    UE_LOG(LogTemp, Log, TEXT("[TEST] l4 spawn tag=%s agent=%s pos=%s tree=%s start_delay=%.2f"),
        *Tag, *Pawn->GetName(), *FormatLocation(Location), *Tree->GetName(), StartDelay);

    if (StartDelay <= 0.f)
    {
        StartAgentTree(Agents.Num() - 1);
    }
    else
    {
        FTimerHandle Handle;
        World->GetTimerManager().SetTimer(Handle,
            FTimerDelegate::CreateWeakLambda(this, [this, Index = Agents.Num() - 1]()
            {
                StartAgentTree(Index);
            }), StartDelay, false);
    }

    return Controller;
}

void ARuntimeTestRunnerL4::StartAgentTree(int32 Index)
{
    if (!Agents.IsValidIndex(Index))
    {
        return;
    }
    FAgentEntry& Entry = Agents[Index];
    AAIController* Controller = Entry.Controller.Get();
    ATestAgentPawn* Pawn = Entry.Pawn.Get();
    UBehaviorTree* Tree = Entry.Tree.Get();
    if (!Controller || !Pawn || !Tree)
    {
        UE_LOG(LogTemp, Error, TEXT("[TEST] l4 tree-start failed tag=%s (controller/pawn/tree invalid)"),
            *Entry.Tag);
        return;
    }

    const bool bRan = Controller->RunBehaviorTree(Tree);
    Entry.bTreeStarted = bRan;
    UE_LOG(LogTemp, Log, TEXT("[TEST] l4 tree-start tag=%s agent=%s tree=%s t=%.2f run=%d"),
        *Entry.Tag, *Pawn->GetName(), *Tree->GetName(),
        GetWorld() ? GetWorld()->GetTimeSeconds() : -1.f, bRan ? 1 : 0);
    if (!bRan)
    {
        UE_LOG(LogTemp, Error, TEXT("[TEST] l4 tree-start failed tag=%s: RunBehaviorTree=0"), *Entry.Tag);
    }
}

// ----------------------------------------------------------------------------
// 用例动作
// ----------------------------------------------------------------------------

void ARuntimeTestRunnerL4::TriggerStun()
{
    if (Agents.Num() == 0)
    {
        return;
    }

    AAIController* AI = Agents[0].Controller.Get();
    ATestAgentPawn* Pawn = Agents[0].Pawn.Get();
    if (!AI || !Pawn)
    {
        UE_LOG(LogTemp, Error, TEXT("[TEST] stun trigger skipped: agent invalid"));
        return;
    }

    UBlackboardComponent* Blackboard = AI->GetBlackboardComponent();
    if (!Blackboard)
    {
        UE_LOG(LogTemp, Error, TEXT("[TEST] stun trigger skipped: no blackboard (tree needs bStunned key)"));
        return;
    }

    UUTSkillCooldownSubsystem* Cooldowns = GetCooldowns();
    StunRejectsBefore = Cooldowns ? Cooldowns->GetCooldownRejectCount(Pawn) : 0;

    Blackboard->SetValueAsBool(TEXT("bStunned"), true);
    if (!Blackboard->GetValueAsBool(TEXT("bStunned")))
    {
        UE_LOG(LogTemp, Error, TEXT("[TEST] stun trigger failed: blackboard key bStunned not set"));
        return;
    }
    bStunTriggered = true;
    StunTriggeredTime = GetWorld() ? GetWorld()->GetTimeSeconds() : -1.f;

    UE_LOG(LogTemp, Log,
        TEXT("[TEST] stun trigger t=%.2f key=bStunned value=1 casts_before=%d rejects_before=%d"),
        StunTriggeredTime, Cooldowns ? Cooldowns->GetCastCount(Pawn) : -1, StunRejectsBefore);
}

void ARuntimeTestRunnerL4::DestroyForReuse()
{
    if (Agents.Num() == 0)
    {
        return;
    }

    AAIController* Controller = Agents[0].Controller.Get();
    ATestAgentPawn* Pawn = Agents[0].Pawn.Get();
    if (!Controller || !Pawn)
    {
        UE_LOG(LogTemp, Error, TEXT("[TEST] reuse destroy skipped: agent invalid"));
        return;
    }

    UUTSkillCooldownSubsystem* Cooldowns = GetCooldowns();
    OldPawnName = Pawn->GetName();
    ReuseLocation = Pawn->GetActorLocation();
    OldCastCount = Cooldowns ? Cooldowns->GetCastCount(Pawn) : -1;
    OldRejectCount = Cooldowns ? Cooldowns->GetCooldownRejectCount(Pawn) : -1;
    OldCooldownText = Cooldowns ? Cooldowns->DescribeCooldowns(Pawn) : TEXT("n/a");

    const float Now = GetWorld() ? GetWorld()->GetTimeSeconds() : -1.f;
    UE_LOG(LogTemp, Log,
        TEXT("[TEST] reuse destroy t=%.2f agent=%s pos=%s casts=%d hits=%d rejects=%d cooldown=%s stats=%s"),
        Now, *OldPawnName, *FormatLocation(ReuseLocation), OldCastCount,
        Cooldowns ? Cooldowns->GetHitCount(Pawn) : -1, OldRejectCount, *OldCooldownText,
        Cooldowns ? *Cooldowns->DescribeSkillStats(Pawn) : TEXT("n/a"));

    // 先停控制器（显式 StopTree，行为树组件随之清理），再销毁 Pawn —— 等价于 Unity 里 Destroy 掉对象并回收
    Controller->StopMovement();
    if (UBehaviorTreeComponent* Brain = Cast<UBehaviorTreeComponent>(Controller->BrainComponent))
    {
        Brain->StopTree();
    }
    Controller->UnPossess();
    Controller->Destroy();
    Pawn->Destroy();
    bReuseDestroyed = true;

    UE_LOG(LogTemp, Log, TEXT("[TEST] reuse destroyed t=%.2f agent_valid=%d controller_valid=%d"),
        Now, IsValid(Pawn) ? 1 : 0, IsValid(Controller) ? 1 : 0);

    if (UWorld* World = GetWorld())
    {
        World->GetTimerManager().SetTimer(RespawnTimerHandle,
            FTimerDelegate::CreateUObject(this, &ARuntimeTestRunnerL4::RespawnForReuse), RespawnDelay, false);
    }
}

void ARuntimeTestRunnerL4::RespawnForReuse()
{
    if (!bReuseDestroyed)
    {
        return;
    }

    UBehaviorTree* Tree = LoadObject<UBehaviorTree>(nullptr, *TreePath);
    if (!Tree)
    {
        UE_LOG(LogTemp, Error, TEXT("[TEST] reuse respawn failed: tree missing %s"), *TreePath);
        return;
    }

    // 同一位置重新 spawn：新的 AIController + 新的 Pawn + 新的树实例
    if (!SpawnAgent(ReuseLocation, Tree, TEXT("reuse-ai-respawn")))
    {
        return;
    }

    bReuseRespawned = true;
    const int32 Index = Agents.Num() - 1;
    ATestAgentPawn* NewPawn = Agents[Index].Pawn.Get();
    UUTSkillCooldownSubsystem* Cooldowns = GetCooldowns();

    float Remaining = 0.f;
    const bool bStaleCooling = Cooldowns && Cooldowns->IsSkillCoolingDown(NewPawn, TEXT("skill_a"), Remaining);
    bStaleCooldownAtRespawn = bStaleCooling;

    UE_LOG(LogTemp, Log,
        TEXT("[TEST] reuse respawn t=%.2f agent=%s pos=%s expected_pos=%s casts=%d cooldown=%s stale_cooling=%d"),
        GetWorld() ? GetWorld()->GetTimeSeconds() : -1.f,
        NewPawn ? *NewPawn->GetName() : TEXT("None"), *PositionOf(Agents[Index]),
        *FormatLocation(ReuseLocation), Cooldowns ? Cooldowns->GetCastCount(NewPawn) : -1,
        Cooldowns ? *Cooldowns->DescribeCooldowns(NewPawn) : TEXT("n/a"), bStaleCooling ? 1 : 0);
}

// ----------------------------------------------------------------------------
// 状态采样
// ----------------------------------------------------------------------------

void ARuntimeTestRunnerL4::LogState()
{
    UWorld* World = GetWorld();
    if (!World)
    {
        return;
    }
    const float Now = World->GetTimeSeconds();
    UUTSkillCooldownSubsystem* Cooldowns = GetCooldowns();

    if (ModeUpper == TEXT("DIE"))
    {
        if (Agents.Num() < 2) return;
        const bool bSelfValid = Agents[0].Pawn.IsValid();
        const bool bOtherValid = Agents[1].Pawn.IsValid();
        ATestAgentPawn* OtherPawn = Agents[1].Pawn.Get();

        if (!bSelfValid && !bDieSelfDestroyed)
        {
            bDieSelfDestroyed = true;
            DieDetectedTime = Now;
            OtherLocationAtDie = OtherPawn ? OtherPawn->GetActorLocation() : FVector::ZeroVector;
            OtherCastsAtDie = (Cooldowns && OtherPawn) ? Cooldowns->GetCastCount(OtherPawn) : 0;
            OtherHitsAtDie = (Cooldowns && OtherPawn) ? Cooldowns->GetHitCount(OtherPawn) : 0;
            UE_LOG(LogTemp, Log,
                TEXT("[TEST] die self_destroyed t=%.2f self=%s remaining_ai=%d other_valid=%d other_pos=%s"),
                Now, *Agents[0].Tag, CountLiveOtherAIs(), bOtherValid ? 1 : 0, *PositionOf(Agents[1]));
        }

        UE_LOG(LogTemp, Log,
            TEXT("[TEST] die state t=%.2f self_valid=%d self_pos=%s other_valid=%d other_pos=%s "
                 "other_target=%s other_casts=%d other_hits=%d remaining_ai=%d"),
            Now, bSelfValid ? 1 : 0, *PositionOf(Agents[0]), bOtherValid ? 1 : 0, *PositionOf(Agents[1]),
            *TargetNameOf(Agents[1]),
            (Cooldowns && OtherPawn) ? Cooldowns->GetCastCount(OtherPawn) : -1,
            (Cooldowns && OtherPawn) ? Cooldowns->GetHitCount(OtherPawn) : -1,
            CountLiveOtherAIs());
        return;
    }

    if (ModeUpper == TEXT("STUN"))
    {
        if (Agents.Num() < 1) return;
        ATestAgentPawn* Pawn = Agents[0].Pawn.Get();
        AAIController* AI = Agents[0].Controller.Get();
        bool bStunned = false;
        if (AI)
        {
            if (UBlackboardComponent* Blackboard = AI->GetBlackboardComponent())
            {
                bStunned = Blackboard->GetValueAsBool(TEXT("bStunned"));
            }
        }
        UE_LOG(LogTemp, Log,
            TEXT("[TEST] stun state t=%.2f pos=%s target=%s bStunned=%d interrupts=%d casts=%d hits=%d rejects=%d"),
            Now, *PositionOf(Agents[0]), *TargetNameOf(Agents[0]), bStunned ? 1 : 0,
            (Cooldowns && Pawn) ? Cooldowns->GetInterruptCount(Pawn) : -1,
            (Cooldowns && Pawn) ? Cooldowns->GetCastCount(Pawn) : -1,
            (Cooldowns && Pawn) ? Cooldowns->GetHitCount(Pawn) : -1,
            (Cooldowns && Pawn) ? Cooldowns->GetCooldownRejectCount(Pawn) : -1);
        return;
    }

    if (ModeUpper == TEXT("MULTI"))
    {
        if (Agents.Num() < 4) return;
        ++StateSamples;

        TArray<FVector> Positions;
        TArray<FString> Targets;
        bool bAllValid = true;
        for (int32 Index = 0; Index < 4; ++Index)
        {
            if (Agents[Index].Pawn.IsValid())
            {
                Positions.Add(Agents[Index].Pawn->GetActorLocation());
            }
            else
            {
                Positions.Add(FVector::ZeroVector);
                bAllValid = false;
            }
            Targets.Add(TargetNameOf(Agents[Index]));
        }

        if (bAllValid)
        {
            for (int32 A = 0; A < 4; ++A)
            {
                for (int32 B = A + 1; B < 4; ++B)
                {
                    const float Distance = FVector::Dist(Positions[A], Positions[B]);
                    if (MinPairDistance < 0.f || Distance < MinPairDistance)
                    {
                        MinPairDistance = Distance;
                        MinPairTag = FString::Printf(TEXT("ai%d-ai%d"), A, B);
                    }
                    if (Distance < OverlapDistance)
                    {
                        ++OverlapPairSamples;
                        UE_LOG(LogTemp, Warning,
                            TEXT("[TEST] multi overlap pair=ai%d-ai%d dist=%.1f t=%.2f ai%d=%s ai%d=%s"),
                            A, B, Distance, Now, A, *FormatLocation(Positions[A]),
                            B, *FormatLocation(Positions[B]));
                    }
                }
            }
        }

        TArray<FString> PositionsText;
        for (int32 Index = 0; Index < Positions.Num(); ++Index)
        {
            PositionsText.Add(FString::Printf(TEXT("ai%d=%s"), Index, *FormatLocation(Positions[Index])));
        }

        UE_LOG(LogTemp, Log,
            TEXT("[TEST] multi state t=%.2f all_valid=%d minDist=%.1f pair=%s ai0=%s ai1=%s ai2=%s ai3=%s "
                 "t0=%s t1=%s t2=%s t3=%s casts=%d %d %d %d"),
            Now, bAllValid ? 1 : 0, MinPairDistance, *MinPairTag,
            *PositionsText[0], *PositionsText[1], *PositionsText[2], *PositionsText[3],
            *Targets[0], *Targets[1], *Targets[2], *Targets[3],
            (Cooldowns && Agents[0].Pawn.IsValid()) ? Cooldowns->GetCastCount(Agents[0].Pawn.Get()) : -1,
            (Cooldowns && Agents[1].Pawn.IsValid()) ? Cooldowns->GetCastCount(Agents[1].Pawn.Get()) : -1,
            (Cooldowns && Agents[2].Pawn.IsValid()) ? Cooldowns->GetCastCount(Agents[2].Pawn.Get()) : -1,
            (Cooldowns && Agents[3].Pawn.IsValid()) ? Cooldowns->GetCastCount(Agents[3].Pawn.Get()) : -1);
        return;
    }

    if (ModeUpper == TEXT("REUSE"))
    {
        const int32 Index = bReuseRespawned ? Agents.Num() - 1 : 0;
        if (!Agents.IsValidIndex(Index))
        {
            return;
        }
        ATestAgentPawn* Pawn = Agents[Index].Pawn.Get();
        UE_LOG(LogTemp, Log,
            TEXT("[TEST] reuse state t=%.2f phase=%s agent_valid=%d agent=%s pos=%s target=%s casts=%d hits=%d cooldown=%s"),
            Now, bReuseDestroyed ? (bReuseRespawned ? TEXT("after-respawn") : TEXT("destroyed")) : TEXT("before"),
            Pawn ? 1 : 0, Pawn ? *Pawn->GetName() : TEXT("None"), *PositionOf(Agents[Index]),
            *TargetNameOf(Agents[Index]),
            (Cooldowns && Pawn) ? Cooldowns->GetCastCount(Pawn) : -1,
            (Cooldowns && Pawn) ? Cooldowns->GetHitCount(Pawn) : -1,
            (Cooldowns && Pawn) ? *Cooldowns->DescribeCooldowns(Pawn) : TEXT("n/a"));
    }
}

// ----------------------------------------------------------------------------
// 汇总
// ----------------------------------------------------------------------------

void ARuntimeTestRunnerL4::FinishTest()
{
    if (ModeUpper == TEXT("DIE"))
    {
        FinishDieMode();
    }
    else if (ModeUpper == TEXT("STUN"))
    {
        FinishStunMode();
    }
    else if (ModeUpper == TEXT("MULTI"))
    {
        FinishMultiMode();
    }
    else if (ModeUpper == TEXT("REUSE"))
    {
        FinishReuseMode();
    }
    FGenericPlatformMisc::RequestExit(false);
}

void ARuntimeTestRunnerL4::FinishDieMode()
{
    UWorld* World = GetWorld();
    const float Now = World ? World->GetTimeSeconds() : -1.f;
    UUTSkillCooldownSubsystem* Cooldowns = GetCooldowns();

    const bool bSelfDestroyed = !Agents.IsValidIndex(0) || !Agents[0].Pawn.IsValid();
    bool bSelfTreeRunning = false;
    if (Agents.IsValidIndex(0))
    {
        if (AAIController* SelfController = Agents[0].Controller.Get())
        {
            if (UBehaviorTreeComponent* Brain = Cast<UBehaviorTreeComponent>(SelfController->BrainComponent))
            {
                bSelfTreeRunning = Brain->IsRunning();
            }
        }
    }

    bool bOtherAlive = false;
    bool bOtherMovedAfterDie = false;
    int32 OtherCastsAfterDie = 0;
    int32 OtherHitsAfterDie = 0;
    FVector OtherLocation = FVector::ZeroVector;
    if (Agents.IsValidIndex(1))
    {
        ATestAgentPawn* OtherPawn = Agents[1].Pawn.Get();
        bOtherAlive = OtherPawn != nullptr;
        if (OtherPawn)
        {
            OtherLocation = OtherPawn->GetActorLocation();
            bOtherMovedAfterDie = bDieSelfDestroyed && FVector::Dist(OtherLocation, OtherLocationAtDie) > 1.f;
            if (Cooldowns)
            {
                OtherCastsAfterDie = Cooldowns->GetCastCount(OtherPawn) - OtherCastsAtDie;
                OtherHitsAfterDie = Cooldowns->GetHitCount(OtherPawn) - OtherHitsAtDie;
            }
        }
    }

    UE_LOG(LogTemp, Log,
        TEXT("[TEST] die RESULT t=%.2f self_destroyed=%d self_tree_running=%d other_ai_alive=%d "
             "other_moved_after_die=%d other_casts_after_die=%d other_hits_after_die=%d other_pos=%s "
             "remaining_ai=%d die_detected_t=%.2f"),
        Now, bSelfDestroyed ? 1 : 0, bSelfTreeRunning ? 1 : 0, bOtherAlive ? 1 : 0,
        bOtherMovedAfterDie ? 1 : 0, OtherCastsAfterDie, OtherHitsAfterDie,
        *FormatLocation(OtherLocation), CountLiveOtherAIs(),
        (-1.f == DieDetectedTime) ? -1.f : DieDetectedTime);
}

void ARuntimeTestRunnerL4::FinishStunMode()
{
    UWorld* World = GetWorld();
    const float Now = World ? World->GetTimeSeconds() : -1.f;
    UUTSkillCooldownSubsystem* Cooldowns = GetCooldowns();
    ATestAgentPawn* Pawn = Agents.IsValidIndex(0) ? Agents[0].Pawn.Get() : nullptr;

    const int32 Interrupts = (Cooldowns && Pawn) ? Cooldowns->GetInterruptCount(Pawn) : -1;
    const int32 Casts = (Cooldowns && Pawn) ? Cooldowns->GetCastCount(Pawn) : -1;
    const int32 Hits = (Cooldowns && Pawn) ? Cooldowns->GetHitCount(Pawn) : -1;
    const int32 Rejects = (Cooldowns && Pawn) ? Cooldowns->GetCooldownRejectCount(Pawn) : -1;
    const int32 PostInterruptRejects = (Rejects >= 0 && StunRejectsBefore >= 0) ? Rejects - StunRejectsBefore : -1;

    UE_LOG(LogTemp, Log,
        TEXT("[TEST] stun RESULT t=%.2f triggered=%d interrupts=%d casts=%d hits=%d rejects=%d "
             "post_interrupt_rejects=%d stun_at=%.2f stun_triggered_t=%.2f pos=%s"),
        Now, bStunTriggered ? 1 : 0, Interrupts, Casts, Hits, Rejects, PostInterruptRejects,
        StunAt, StunTriggeredTime, *PositionOf(Agents.IsValidIndex(0) ? Agents[0] : FAgentEntry()));
}

void ARuntimeTestRunnerL4::FinishMultiMode()
{
    UWorld* World = GetWorld();
    const float Now = World ? World->GetTimeSeconds() : -1.f;
    UUTSkillCooldownSubsystem* Cooldowns = GetCooldowns();

    int32 TotalCasts = 0;
    int32 TotalHits = 0;
    int32 AliveCount = 0;
    int32 TargetsOk = 0;
    for (int32 Index = 0; Index < Agents.Num(); ++Index)
    {
        ATestAgentPawn* Pawn = Agents[Index].Pawn.Get();
        const bool bAlive = Pawn != nullptr;
        AliveCount += bAlive ? 1 : 0;
        const int32 Casts = (Cooldowns && Pawn) ? Cooldowns->GetCastCount(Pawn) : 0;
        const int32 SkillA = (Cooldowns && Pawn) ? Cooldowns->GetSkillCastCount(Pawn, TEXT("skill_a")) : 0;
        const int32 SkillB = (Cooldowns && Pawn) ? Cooldowns->GetSkillCastCount(Pawn, TEXT("skill_b")) : 0;
        const int32 Hits = (Cooldowns && Pawn) ? Cooldowns->GetHitCount(Pawn) : 0;
        const int32 Rejects = (Cooldowns && Pawn) ? Cooldowns->GetCooldownRejectCount(Pawn) : 0;
        const FString Target = TargetNameOf(Agents[Index]);
        TotalCasts += Casts;
        TotalHits += Hits;
        if (Target.Contains(TEXT("TargetDummy")))
        {
            ++TargetsOk;
        }
        UE_LOG(LogTemp, Log,
            TEXT("[TEST] multi ai%d tag=%s name=%s alive=%d pos=%s target=%s casts=%d skill_a=%d skill_b=%d "
                 "hits=%d rejects=%d cooldown=%s"),
            Index, *Agents[Index].Tag, Pawn ? *Pawn->GetName() : TEXT("None"), bAlive ? 1 : 0,
            *PositionOf(Agents[Index]), *Target, Casts, SkillA, SkillB, Hits, Rejects,
            (Cooldowns && Pawn) ? *Cooldowns->DescribeCooldowns(Pawn) : TEXT("n/a"));
    }

    const int32 DummyHits = Dummy.IsValid() ? Dummy->HitsTaken : -1;
    const bool bHitsConsistent = (DummyHits >= 0) && (DummyHits == TotalHits);

    UE_LOG(LogTemp, Log,
        TEXT("[TEST] multi ai=%d casts=%d hits=%d minDist=%.1f overlap_pairs=%d samples=%d "
             "alive=%d targets_ok=%d dummy_hits=%d hits_consistent=%d"),
        Agents.Num(), TotalCasts, TotalHits, MinPairDistance, OverlapPairSamples, StateSamples,
        AliveCount, TargetsOk, DummyHits, bHitsConsistent ? 1 : 0);
}

void ARuntimeTestRunnerL4::FinishReuseMode()
{
    UWorld* World = GetWorld();
    const float Now = World ? World->GetTimeSeconds() : -1.f;
    UUTSkillCooldownSubsystem* Cooldowns = GetCooldowns();

    const int32 Index = bReuseRespawned ? Agents.Num() - 1 : 0;
    ATestAgentPawn* Pawn = Agents.IsValidIndex(Index) ? Agents[Index].Pawn.Get() : nullptr;
    const int32 FreshCasts = (Cooldowns && Pawn) ? Cooldowns->GetCastCount(Pawn) : -1;
    const int32 FreshHits = (Cooldowns && Pawn) ? Cooldowns->GetHitCount(Pawn) : -1;
    const int32 FreshRejects = (Cooldowns && Pawn) ? Cooldowns->GetCooldownRejectCount(Pawn) : -1;

    UE_LOG(LogTemp, Log,
        TEXT("[TEST] reuse RESULT t=%.2f old_destroyed=%d respawned=%d old_casts=%d old_rejects=%d "
             "fresh_casts=%d fresh_hits=%d fresh_rejects=%d stale_cooldown=%d fresh_pos=%s "
             "tree_restarted=%d"),
        Now, bReuseDestroyed ? 1 : 0, bReuseRespawned ? 1 : 0, OldCastCount, OldRejectCount,
        FreshCasts, FreshHits, FreshRejects, bStaleCooldownAtRespawn ? 1 : 0,
        *PositionOf(Agents.IsValidIndex(Index) ? Agents[Index] : FAgentEntry()),
        (bReuseRespawned && FreshCasts > 0) ? 1 : 0);
}

// ----------------------------------------------------------------------------
// 小工具
// ----------------------------------------------------------------------------

UUTSkillCooldownSubsystem* ARuntimeTestRunnerL4::GetCooldowns() const
{
    UGameInstance* GameInstance = GetGameInstance();
    return GameInstance ? GameInstance->GetSubsystem<UUTSkillCooldownSubsystem>() : nullptr;
}

FString ARuntimeTestRunnerL4::FormatLocation(const FVector& V) const
{
    return FString::Printf(TEXT("(%.0f,%.0f,%.0f)"), V.X, V.Y, V.Z);
}

FString ARuntimeTestRunnerL4::TargetNameOf(const FAgentEntry& Agent) const
{
    const AAIController* Controller = Agent.Controller.Get();
    if (!Controller)
    {
        return TEXT("no-ai");
    }
    const UBlackboardComponent* Blackboard = Controller->GetBlackboardComponent();
    if (!Blackboard)
    {
        return TEXT("no-bb");
    }
    const AActor* Target = Cast<AActor>(Blackboard->GetValueAsObject(TEXT("TargetActor")));
    return Target ? Target->GetName() : TEXT("None");
}

FString ARuntimeTestRunnerL4::PositionOf(const FAgentEntry& Agent) const
{
    const ATestAgentPawn* Pawn = Agent.Pawn.Get();
    return Pawn ? FormatLocation(Pawn->GetActorLocation()) : FString(TEXT("None"));
}

int32 ARuntimeTestRunnerL4::CountLiveOtherAIs() const
{
    int32 Count = 0;
    const UWorld* World = GetWorld();
    if (!World)
    {
        return 0;
    }
    for (TActorIterator<AAIController> It(World); It; ++It)
    {
        const AAIController* Controller = *It;
        if (Controller && Controller->GetPawn() && IsValid(Controller->GetPawn()))
        {
            ++Count;
        }
    }
    return Count;
}
