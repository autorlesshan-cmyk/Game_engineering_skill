#include "Tasks/BTTask_ReturnToSpawn.h"
#include "Tasks/BTNodeUtils.h"
#include "AIController.h"
#include "GameFramework/Pawn.h"
#include "Navigation/PathFollowingComponent.h"

namespace
{
    constexpr float ReturnLogInterval = 0.2f;

    /** 节点实例内存：出生点只在树第一次初始化时缓存一次。 */
    struct FBTReturnToSpawnMemory
    {
        FVector SpawnLocation = FVector::ZeroVector;
        bool bSpawnCached = false;
        bool bUsingPath = false;
        float LastLogTime = -1000.f;
    };
}

UBTTask_ReturnToSpawn::UBTTask_ReturnToSpawn()
{
    NodeName = TEXT("返回出生点");
    INIT_TASK_NODE_NOTIFY_FLAGS();
}

uint16 UBTTask_ReturnToSpawn::GetInstanceMemorySize() const
{
    return sizeof(FBTReturnToSpawnMemory);
}

void UBTTask_ReturnToSpawn::InitializeMemory(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory, EBTMemoryInit::Type InitType) const
{
    FBTReturnToSpawnMemory* Memory = InitializeNodeMemory<FBTReturnToSpawnMemory>(NodeMemory, InitType);
    if (InitType != EBTMemoryInit::Initialize)
    {
        return;
    }

    // 树实例初始化（BeginPlay 后的第一次树 tick）时缓存 Pawn 位置，此时 Pawn 还在出生点
    Memory->bSpawnCached = false;
    Memory->SpawnLocation = FVector::ZeroVector;
    if (AAIController* Controller = OwnerComp.GetAIOwner())
    {
        if (APawn* Pawn = Controller->GetPawn())
        {
            Memory->SpawnLocation = Pawn->GetActorLocation();
            Memory->bSpawnCached = true;
            UE_LOG(LogTemp, Log, TEXT("[BT] ReturnToSpawn cache spawn=%s"),
                *UETasksBT::FormatLocation(Memory->SpawnLocation));
        }
    }
}

EBTNodeResult::Type UBTTask_ReturnToSpawn::ExecuteTask(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory)
{
    AAIController* Controller = OwnerComp.GetAIOwner();
    APawn* Pawn = Controller ? Controller->GetPawn() : nullptr;
    if (!Pawn)
    {
        UE_LOG(LogTemp, Warning, TEXT("[BT] ReturnToSpawn failed: no AI pawn"));
        return EBTNodeResult::Failed;
    }

    FBTReturnToSpawnMemory* Memory = CastInstanceNodeMemory<FBTReturnToSpawnMemory>(NodeMemory);
    if (!Memory->bSpawnCached)
    {
        // 兜底：实例内存初始化时没有 Pawn（例如先激活任务后 Possess），用当前坐标并告警
        Memory->SpawnLocation = Pawn->GetActorLocation();
        Memory->bSpawnCached = true;
        UE_LOG(LogTemp, Warning, TEXT("[BT] ReturnToSpawn spawn not cached at init, fallback to current pos=%s"),
            *UETasksBT::FormatLocation(Memory->SpawnLocation));
    }
    Memory->bUsingPath = false;
    Memory->LastLogTime = -1000.f;

    const FVector PawnLocation = Pawn->GetActorLocation();
    const float Distance = FVector::Dist(PawnLocation, Memory->SpawnLocation);
    UE_LOG(LogTemp, Log, TEXT("[BT] ReturnToSpawn begin spawn=%s pos=%s dist=%.0f speed=%.0f"),
        *UETasksBT::FormatLocation(Memory->SpawnLocation), *UETasksBT::FormatLocation(PawnLocation),
        Distance, MoveSpeed);

    if (Distance <= ArriveDistance)
    {
        UE_LOG(LogTemp, Log, TEXT("[BT] ReturnToSpawn already-at-spawn dist=%.0f"), Distance);
        return EBTNodeResult::Succeeded;
    }

    const bool bHasNav = UETasksBT::HasNavigationData(Pawn->GetWorld());
    if (bHasNav)
    {
        const EPathFollowingRequestResult::Type Result = Controller->MoveToLocation(Memory->SpawnLocation, ArriveDistance, false);
        if (Result != EPathFollowingRequestResult::Failed)
        {
            Memory->bUsingPath = true;
            UE_LOG(LogTemp, Log, TEXT("[BT] ReturnToSpawn nav=1 result=%d"), static_cast<int32>(Result));
            return (Result == EPathFollowingRequestResult::AlreadyAtGoal) ? EBTNodeResult::Succeeded : EBTNodeResult::InProgress;
        }
    }

    UE_LOG(LogTemp, Log, TEXT("[BT] ReturnToSpawn nav=%d fallback=direct dist=%.0f"), bHasNav ? 1 : 0, Distance);
    return EBTNodeResult::InProgress;
}

void UBTTask_ReturnToSpawn::TickTask(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory, float DeltaSeconds)
{
    AAIController* Controller = OwnerComp.GetAIOwner();
    APawn* Pawn = Controller ? Controller->GetPawn() : nullptr;
    FBTReturnToSpawnMemory* Memory = CastInstanceNodeMemory<FBTReturnToSpawnMemory>(NodeMemory);
    if (!Pawn || !Memory)
    {
        FinishLatentTask(OwnerComp, EBTNodeResult::Failed);
        return;
    }

    const FVector PawnLocation = Pawn->GetActorLocation();
    const float Distance = FVector::Dist(PawnLocation, Memory->SpawnLocation);
    UWorld* World = Pawn->GetWorld();
    const float Now = World ? World->GetTimeSeconds() : 0.f;

    if (Memory->bUsingPath)
    {
        const bool bMoveDone = Controller->GetMoveStatus() == EPathFollowingStatus::Idle;
        if (Distance <= ArriveDistance || bMoveDone)
        {
            Controller->StopMovement();
            const bool bArrived = Distance <= ArriveDistance + 1.f;
            UE_LOG(LogTemp, Log, TEXT("[BT] ReturnToSpawn nav=1 %s dist=%.0f pos=%s"),
                bArrived ? TEXT("arrived") : TEXT("move-finished"), Distance, *UETasksBT::FormatLocation(PawnLocation));
            FinishLatentTask(OwnerComp, bArrived ? EBTNodeResult::Succeeded : EBTNodeResult::Failed);
        }
        return;
    }

    if (Distance <= ArriveDistance)
    {
        UE_LOG(LogTemp, Log, TEXT("[BT] ReturnToSpawn direct arrived dist=%.0f pos=%s"),
            Distance, *UETasksBT::FormatLocation(PawnLocation));
        FinishLatentTask(OwnerComp, EBTNodeResult::Succeeded);
        return;
    }

    const FVector Direction = (Memory->SpawnLocation - PawnLocation).GetSafeNormal();
    const float Step = FMath::Clamp(MoveSpeed * DeltaSeconds, 0.f, Distance - ArriveDistance);
    FHitResult Hit;
    Pawn->AddActorWorldOffset(Direction * Step, true, &Hit);
    Pawn->SetActorRotation(FRotator(0.f, Direction.Rotation().Yaw, 0.f));

    if (Hit.bBlockingHit)
    {
        UE_LOG(LogTemp, Warning, TEXT("[BT] ReturnToSpawn direct blocked by %s at %s pos=%s"),
            *GetNameSafe(Hit.GetActor()), *UETasksBT::FormatLocation(Hit.ImpactPoint),
            *UETasksBT::FormatLocation(Pawn->GetActorLocation()));
    }

    if (Now - Memory->LastLogTime >= ReturnLogInterval)
    {
        Memory->LastLogTime = Now;
        UE_LOG(LogTemp, Log, TEXT("[BT] ReturnToSpawn direct pos=%s dist=%.0f step=%.1f"),
            *UETasksBT::FormatLocation(Pawn->GetActorLocation()), Distance, Step);
    }
}

void UBTTask_ReturnToSpawn::OnTaskFinished(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory, EBTNodeResult::Type TaskResult)
{
    if (TaskResult != EBTNodeResult::Succeeded && OwnerComp.GetAIOwner())
    {
        OwnerComp.GetAIOwner()->StopMovement();
    }
    Super::OnTaskFinished(OwnerComp, NodeMemory, TaskResult);
}
