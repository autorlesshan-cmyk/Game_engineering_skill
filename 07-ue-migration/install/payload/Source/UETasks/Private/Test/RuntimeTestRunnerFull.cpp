#include "Test/RuntimeTestRunnerFull.h"
#include "Test/TestAgentPawn.h"
#include "Test/TargetDummy.h"
#include "AIController.h"
#include "BehaviorTree/BehaviorTree.h"
#include "BehaviorTree/BlackboardComponent.h"
#include "Components/SceneComponent.h"
#include "Engine/World.h"
#include "TimerManager.h"
#include "Misc/App.h"

namespace
{
    FString FormatLocation(const FVector& V)
    {
        return FString::Printf(TEXT("(%.0f,%.0f,%.0f)"), V.X, V.Y, V.Z);
    }
}

ARuntimeTestRunnerFull::ARuntimeTestRunnerFull()
{
    PrimaryActorTick.bCanEverTick = false;
}

void ARuntimeTestRunnerFull::ConfigureForRun(const FString& InTreePath, float InRunSeconds)
{
    TreePath = InTreePath;
    RunSeconds = InRunSeconds;
}

void ARuntimeTestRunnerFull::BeginPlay()
{
    Super::BeginPlay();

    UWorld* World = GetWorld();
    if (!World)
    {
        return;
    }

    UE_LOG(LogTemp, Log, TEXT("[TEST] runner begin tree=%s runSeconds=%.1f destroyTargetAt=%.1f"),
        *TreePath, RunSeconds, DestroyTargetAt);

    // 出生点放在 y=400 的直线上：避开 -game 模式下 GameMode 在原点附近生成的 DefaultPawn
    // （它带胶囊碰撞，会把测试 Agent 的 sweep 移动挡住，导致“位置不变”）
    AgentSpawnLocation = FVector(0.f, 400.f, 0.f);
    DummySpawnLocation = FVector(400.f, 400.f, 0.f);

    FActorSpawnParameters Params;
    Params.SpawnCollisionHandlingOverride = ESpawnActorCollisionHandlingMethod::AlwaysSpawn;

    Dummy = World->SpawnActor<ATargetDummy>(ATargetDummy::StaticClass(), DummySpawnLocation, FRotator::ZeroRotator, Params);
    AI = World->SpawnActor<AAIController>(AAIController::StaticClass(), FVector::ZeroVector, FRotator::ZeroRotator, Params);
    Agent = World->SpawnActor<ATestAgentPawn>(ATestAgentPawn::StaticClass(), AgentSpawnLocation, FRotator::ZeroRotator, Params);

    if (!Dummy.IsValid() || !AI.IsValid() || !Agent.IsValid())
    {
        UE_LOG(LogTemp, Error, TEXT("[TEST] spawn failed dummy=%d ai=%d agent=%d"),
            Dummy.IsValid() ? 1 : 0, AI.IsValid() ? 1 : 0, Agent.IsValid() ? 1 : 0);
        FGenericPlatformMisc::RequestExit(false);
        return;
    }

    AI->Possess(Agent.Get());
    UE_LOG(LogTemp, Log, TEXT("[TEST] spawn agent=%s pos=%s dummy=%s pos=%s"),
        *Agent->GetName(), *FormatLocation(AgentSpawnLocation),
        *Dummy->GetName(), *FormatLocation(DummySpawnLocation));

    if (USceneComponent* Root = Agent->GetRootComponent())
    {
        UE_LOG(LogTemp, Log, TEXT("[TEST] agent root=%s class=%s loc=%s"),
            *Root->GetName(), *Root->GetClass()->GetName(), *FormatLocation(Root->GetComponentLocation()));
    }
    else
    {
        UE_LOG(LogTemp, Error, TEXT("[TEST] agent has NO root component"));
    }

    UBehaviorTree* Tree = LoadObject<UBehaviorTree>(nullptr, *TreePath);
    if (!Tree)
    {
        UE_LOG(LogTemp, Error, TEXT("[TEST] BT asset not found: %s"), *TreePath);
        FGenericPlatformMisc::RequestExit(false);
        return;
    }

    const bool bRan = AI->RunBehaviorTree(Tree);
    UE_LOG(LogTemp, Log, TEXT("[TEST] RunBehaviorTree=%d tree=%s runSeconds=%.1f"),
        bRan ? 1 : 0, *Tree->GetName(), RunSeconds);
    if (!bRan)
    {
        FGenericPlatformMisc::RequestExit(false);
        return;
    }

    World->GetTimerManager().SetTimer(StateTimerHandle, FTimerDelegate::CreateUObject(this, &ARuntimeTestRunnerFull::LogState), 0.5f, true);
    World->GetTimerManager().SetTimer(EndTimerHandle, FTimerDelegate::CreateUObject(this, &ARuntimeTestRunnerFull::FinishTest), RunSeconds, false);
    if (DestroyTargetAt > 0.f)
    {
        // 模拟“目标清空”：到时销毁 Dummy，让 SelectTarget 失败，树改走 Patrol 分支
        World->GetTimerManager().SetTimer(ClearTargetTimerHandle,
            FTimerDelegate::CreateUObject(this, &ARuntimeTestRunnerFull::ClearTarget), DestroyTargetAt, false);
    }
}

void ARuntimeTestRunnerFull::ClearTarget()
{
    UWorld* World = GetWorld();
    const float Now = World ? World->GetTimeSeconds() : -1.f;
    if (!Dummy.IsValid())
    {
        UE_LOG(LogTemp, Log, TEXT("[TEST] target clear skipped: dummy already gone t=%.2f"), Now);
        return;
    }

    UE_LOG(LogTemp, Log, TEXT("[TEST] target cleared t=%.2f dummy=%s pos=%s (simulate target lost)"),
        Now, *Dummy->GetName(), *FormatLocation(Dummy->GetActorLocation()));
    Dummy->Destroy();
    Dummy = nullptr;
}

void ARuntimeTestRunnerFull::LogState()
{
    UWorld* World = GetWorld();
    if (!World || !Agent.IsValid())
    {
        return;
    }

    const FVector AgentLocation = Agent->GetActorLocation();
    const float DistToDummy = Dummy.IsValid()
        ? FVector::Dist(AgentLocation, Dummy->GetActorLocation())
        : -1.f;
    const float DistToSpawn = FVector::Dist(AgentLocation, AgentSpawnLocation);

    FString TargetName(TEXT("None"));
    bool bLocked = false;
    if (AI.IsValid())
    {
        if (UBlackboardComponent* Blackboard = AI->GetBlackboardComponent())
        {
            if (AActor* Target = Cast<AActor>(Blackboard->GetValueAsObject(TEXT("TargetActor"))))
            {
                TargetName = Target->GetName();
            }
            bLocked = Blackboard->GetValueAsBool(TEXT("bTargetLocked"));
        }
    }

    UE_LOG(LogTemp, Log, TEXT("[TEST] state t=%.2f agent=%s distToSpawn=%.0f distToDummy=%.0f target=%s locked=%d hits=%d"),
        World->GetTimeSeconds(), *FormatLocation(AgentLocation),
        DistToSpawn, DistToDummy, *TargetName, bLocked ? 1 : 0,
        Dummy.IsValid() ? Dummy->HitsTaken : -1);
}

void ARuntimeTestRunnerFull::FinishTest()
{
    UWorld* World = GetWorld();
    const float Now = World ? World->GetTimeSeconds() : -1.f;

    FVector AgentLocation = FVector::ZeroVector;
    if (Agent.IsValid())
    {
        AgentLocation = Agent->GetActorLocation();
    }
    const float DistToSpawn = FVector::Dist(AgentLocation, AgentSpawnLocation);
    const int32 Hits = Dummy.IsValid() ? Dummy->HitsTaken : -1;
    const float Health = Dummy.IsValid() ? Dummy->Health : -1.f;

    UE_LOG(LogTemp, Log, TEXT("[TEST] RESULT t=%.2f hits=%d hp=%.0f final=%s spawn=%s distToSpawn=%.0f"),
        Now, Hits, Health, *FormatLocation(AgentLocation),
        *FormatLocation(AgentSpawnLocation), DistToSpawn);
    FGenericPlatformMisc::RequestExit(false);
}
