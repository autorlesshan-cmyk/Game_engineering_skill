#include "Test/RuntimeTestRunnerParity.h"
#include "Test/TestAgentPawn.h"
#include "Test/TargetDummy.h"
#include "AIController.h"
#include "BehaviorTree/BehaviorTree.h"
#include "BehaviorTree/BlackboardComponent.h"
#include "Engine/World.h"
#include "Misc/App.h"
#include "TimerManager.h"

namespace
{
    FString FormatLocation(const FVector& V)
    {
        return FString::Printf(TEXT("(%.0f,%.0f,%.0f)"), V.X, V.Y, V.Z);
    }
}

ARuntimeTestRunnerParity::ARuntimeTestRunnerParity()
{
    PrimaryActorTick.bCanEverTick = false;
}

void ARuntimeTestRunnerParity::BeginPlay()
{
    Super::BeginPlay();

    UWorld* World = GetWorld();
    if (!World)
    {
        return;
    }

    UE_LOG(LogTemp, Log, TEXT("[TEST] parity runner begin tree=%s runSeconds=%.1f panicOn=%.1f panicOff=%.1f destroyAt=%.1f"),
        *TreePath, RunSeconds, PanicOnAt, PanicOffAt, DestroyTargetAt);

    // 和 v1.3 的 full runner 一样放在 y=400 的直线上，避开 -game 模式在原点生成的 DefaultPawn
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

    UBehaviorTree* Tree = LoadObject<UBehaviorTree>(nullptr, *TreePath);
    if (!Tree)
    {
        UE_LOG(LogTemp, Error, TEXT("[TEST] BT asset not found: %s"), *TreePath);
        FGenericPlatformMisc::RequestExit(false);
        return;
    }

    const bool bRan = AI->RunBehaviorTree(Tree);
    UE_LOG(LogTemp, Log, TEXT("[TEST] RunBehaviorTree=%d tree=%s"), bRan ? 1 : 0, *Tree->GetName());
    if (!bRan)
    {
        FGenericPlatformMisc::RequestExit(false);
        return;
    }

    World->GetTimerManager().SetTimer(StateTimerHandle, FTimerDelegate::CreateUObject(this, &ARuntimeTestRunnerParity::LogState), 0.5f, true);
    World->GetTimerManager().SetTimer(EndTimerHandle, FTimerDelegate::CreateUObject(this, &ARuntimeTestRunnerParity::FinishTest), RunSeconds, false);

    if (PanicOnAt > 0.f)
    {
        World->GetTimerManager().SetTimer(PanicOnTimerHandle,
            FTimerDelegate::CreateUObject(this, &ARuntimeTestRunnerParity::SetPanic, true), PanicOnAt, false);
    }
    if (PanicOffAt > 0.f)
    {
        World->GetTimerManager().SetTimer(PanicOffTimerHandle,
            FTimerDelegate::CreateUObject(this, &ARuntimeTestRunnerParity::SetPanic, false), PanicOffAt, false);
    }
    if (DestroyTargetAt > 0.f)
    {
        World->GetTimerManager().SetTimer(DestroyTargetTimerHandle,
            FTimerDelegate::CreateUObject(this, &ARuntimeTestRunnerParity::DestroyDummy), DestroyTargetAt, false);
    }
}

void ARuntimeTestRunnerParity::SetPanic(bool bValue)
{
    UWorld* World = GetWorld();
    const float Now = World ? World->GetTimeSeconds() : -1.f;
    if (!AI.IsValid())
    {
        UE_LOG(LogTemp, Warning, TEXT("[TEST] set bPanic skipped: no AI t=%.2f"), Now);
        return;
    }
    if (UBlackboardComponent* Blackboard = AI->GetBlackboardComponent())
    {
        Blackboard->SetValueAsBool(TEXT("bPanic"), bValue);
        UE_LOG(LogTemp, Log, TEXT("[TEST] set bPanic=%d t=%.2f"), bValue ? 1 : 0, Now);
    }
    else
    {
        UE_LOG(LogTemp, Warning, TEXT("[TEST] set bPanic skipped: no blackboard t=%.2f"), Now);
    }
}

void ARuntimeTestRunnerParity::DestroyDummy()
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

void ARuntimeTestRunnerParity::LogState()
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

    FString TargetName(TEXT("None"));
    bool bPanic = false;
    int32 ParityInt = 0;
    float ParityFloat = 0.f;
    bool bParityBool = false;
    if (AI.IsValid())
    {
        if (UBlackboardComponent* Blackboard = AI->GetBlackboardComponent())
        {
            if (AActor* Target = Cast<AActor>(Blackboard->GetValueAsObject(TEXT("TargetActor"))))
            {
                TargetName = Target->GetName();
            }
            bPanic = Blackboard->GetValueAsBool(TEXT("bPanic"));
            ParityInt = Blackboard->GetValueAsInt(TEXT("ParityInt"));
            ParityFloat = Blackboard->GetValueAsFloat(TEXT("ParityFloat"));
            bParityBool = Blackboard->GetValueAsBool(TEXT("ParityBool"));
        }
    }

    UE_LOG(LogTemp, Log,
        TEXT("[TEST] state t=%.2f agent=%s distToDummy=%.0f target=%s bPanic=%d ParityInt=%d ParityFloat=%.2f ParityBool=%d"),
        World->GetTimeSeconds(), *FormatLocation(AgentLocation), DistToDummy, *TargetName,
        bPanic ? 1 : 0, ParityInt, ParityFloat, bParityBool ? 1 : 0);
}

void ARuntimeTestRunnerParity::FinishTest()
{
    UWorld* World = GetWorld();
    const float Now = World ? World->GetTimeSeconds() : -1.f;

    FVector AgentLocation = FVector::ZeroVector;
    if (Agent.IsValid())
    {
        AgentLocation = Agent->GetActorLocation();
    }
    const int32 Hits = Dummy.IsValid() ? Dummy->HitsTaken : -1;
    const float Health = Dummy.IsValid() ? Dummy->Health : -1.f;

    UE_LOG(LogTemp, Log, TEXT("[TEST] RESULT t=%.2f hits=%d hp=%.0f final=%s"),
        Now, Hits, Health, *FormatLocation(AgentLocation));
    FGenericPlatformMisc::RequestExit(false);
}
