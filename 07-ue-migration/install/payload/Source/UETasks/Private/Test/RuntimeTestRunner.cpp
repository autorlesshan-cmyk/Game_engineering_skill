#include "Test/RuntimeTestRunner.h"
#include "Test/TargetDummy.h"
#include "AIController.h"
#include "GameFramework/Pawn.h"
#include "BehaviorTree/BehaviorTree.h"
#include "BehaviorTree/BehaviorTreeComponent.h"
#include "Engine/World.h"
#include "TimerManager.h"
#include "Misc/App.h"

ARuntimeTestRunner::ARuntimeTestRunner()
{
    PrimaryActorTick.bCanEverTick = false;
}

void ARuntimeTestRunner::BeginPlay()
{
    Super::BeginPlay();
    UWorld* World = GetWorld();
    if (!World) return;

    UE_LOG(LogTemp, Log, TEXT("[TEST] runner begin"));

    FActorSpawnParameters Params;
    Dummy = World->SpawnActor<ATargetDummy>(ATargetDummy::StaticClass(), FVector(200.f, 0.f, 0.f), FRotator::ZeroRotator, Params);
    AI = World->SpawnActor<AAIController>(AAIController::StaticClass(), FVector::ZeroVector, FRotator::ZeroRotator, Params);
    APawn* Pawn = World->SpawnActor<APawn>(APawn::StaticClass(), FVector(200.f, -150.f, 0.f), FRotator::ZeroRotator, Params);
    if (!AI.IsValid() || !Pawn || !Dummy.IsValid())
    {
        UE_LOG(LogTemp, Error, TEXT("[TEST] spawn failed"));
        return;
    }
    AI->Possess(Pawn);

    UBehaviorTree* Tree = LoadObject<UBehaviorTree>(nullptr, TEXT("/Game/AI/BT_MonsterAttack.BT_MonsterAttack"));
    if (!Tree)
    {
        UE_LOG(LogTemp, Error, TEXT("[TEST] BT asset not found"));
        return;
    }
    const bool bRan = AI->RunBehaviorTree(Tree);
    UE_LOG(LogTemp, Log, TEXT("[TEST] RunBehaviorTree=%d"), bRan ? 1 : 0);

    FTimerHandle Handle;
    World->GetTimerManager().SetTimer(Handle, FTimerDelegate::CreateUObject(this, &ARuntimeTestRunner::Report), 4.0f, false);
}

void ARuntimeTestRunner::Report()
{
    const int32 Hits = Dummy.IsValid() ? Dummy->HitsTaken : -1;
    UE_LOG(LogTemp, Log, TEXT("[TEST] RESULT hits=%d hp=%.1f"), Hits, Dummy.IsValid() ? Dummy->Health : -1.f);
    FGenericPlatformMisc::RequestExit(false);
}
