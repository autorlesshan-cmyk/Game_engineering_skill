#include "Tasks/BTTask_MoveToTarget.h"
#include "Tasks/BTNodeUtils.h"
#include "AIController.h"
#include "GameFramework/Pawn.h"
#include "Navigation/PathFollowingComponent.h"

namespace
{
    /** 直线移动时的进度日志间隔（秒） */
    constexpr float MoveLogInterval = 0.2f;

    /** 节点实例内存：区分“走导航”还是“直线退化”，并限制日志频率。 */
    struct FBTMoveToTargetMemory
    {
        bool bUsingPath = false;
        float LastLogTime = -1000.f;
    };
}

UBTTask_MoveToTarget::UBTTask_MoveToTarget()
{
    NodeName = TEXT("移动到目标");
    INIT_TASK_NODE_NOTIFY_FLAGS();
}

uint16 UBTTask_MoveToTarget::GetInstanceMemorySize() const
{
    return sizeof(FBTMoveToTargetMemory);
}

void UBTTask_MoveToTarget::InitializeMemory(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory, EBTMemoryInit::Type InitType) const
{
    InitializeNodeMemory<FBTMoveToTargetMemory>(NodeMemory, InitType);
}

EBTNodeResult::Type UBTTask_MoveToTarget::ExecuteTask(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory)
{
    AAIController* Controller = OwnerComp.GetAIOwner();
    APawn* Pawn = Controller ? Controller->GetPawn() : nullptr;
    if (!Pawn)
    {
        UE_LOG(LogTemp, Warning, TEXT("[BT] MoveToTarget failed: no AI pawn"));
        return EBTNodeResult::Failed;
    }

    AActor* Target = UETasksBT::ReadActorKey(OwnerComp, TargetKey);
    if (!IsValid(Target))
    {
        UE_LOG(LogTemp, Log, TEXT("[BT] MoveToTarget failed: target key %s empty"), *TargetKey.ToString());
        return EBTNodeResult::Failed;
    }

    FBTMoveToTargetMemory* Memory = CastInstanceNodeMemory<FBTMoveToTargetMemory>(NodeMemory);
    Memory->bUsingPath = false;
    Memory->LastLogTime = -1000.f;

    const FVector PawnLocation = Pawn->GetActorLocation();
    const float Distance = FVector::Dist(PawnLocation, Target->GetActorLocation());
    UE_LOG(LogTemp, Log, TEXT("[BT] MoveToTarget begin target=%s dist=%.0f stop=%.0f speed=%.0f"),
        *Target->GetName(), Distance, StopDistance, MoveSpeed);

    if (Distance <= StopDistance)
    {
        UE_LOG(LogTemp, Log, TEXT("[BT] MoveToTarget already-in-range target=%s dist=%.0f"), *Target->GetName(), Distance);
        return EBTNodeResult::Succeeded;
    }

    const bool bHasNav = UETasksBT::HasNavigationData(Pawn->GetWorld());
    if (bHasNav)
    {
        const EPathFollowingRequestResult::Type Result = Controller->MoveToActor(Target, StopDistance, false);
        if (Result != EPathFollowingRequestResult::Failed)
        {
            Memory->bUsingPath = true;
            UE_LOG(LogTemp, Log, TEXT("[BT] MoveToTarget nav=1 result=%d target=%s"), static_cast<int32>(Result), *Target->GetName());
            return (Result == EPathFollowingRequestResult::AlreadyAtGoal) ? EBTNodeResult::Succeeded : EBTNodeResult::InProgress;
        }
    }

    // 退化路径：没有 NavigationSystem 数据（本工程未烘焙 NavMesh）时走直线
    UE_LOG(LogTemp, Log, TEXT("[BT] MoveToTarget nav=%d fallback=direct target=%s dist=%.0f"),
        bHasNav ? 1 : 0, *Target->GetName(), Distance);
    return EBTNodeResult::InProgress;
}

void UBTTask_MoveToTarget::TickTask(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory, float DeltaSeconds)
{
    AAIController* Controller = OwnerComp.GetAIOwner();
    APawn* Pawn = Controller ? Controller->GetPawn() : nullptr;
    FBTMoveToTargetMemory* Memory = CastInstanceNodeMemory<FBTMoveToTargetMemory>(NodeMemory);
    if (!Pawn)
    {
        FinishLatentTask(OwnerComp, EBTNodeResult::Failed);
        return;
    }

    AActor* Target = UETasksBT::ReadActorKey(OwnerComp, TargetKey);
    if (!IsValid(Target))
    {
        UE_LOG(LogTemp, Log, TEXT("[BT] MoveToTarget lost target, abort"));
        FinishLatentTask(OwnerComp, EBTNodeResult::Failed);
        return;
    }

    const FVector PawnLocation = Pawn->GetActorLocation();
    const FVector TargetLocation = Target->GetActorLocation();
    const float Distance = FVector::Dist(PawnLocation, TargetLocation);
    UWorld* World = Pawn->GetWorld();
    const float Now = World ? World->GetTimeSeconds() : 0.f;

    if (Memory->bUsingPath)
    {
        const bool bMoveDone = Controller->GetMoveStatus() == EPathFollowingStatus::Idle;
        if (Distance <= StopDistance || bMoveDone)
        {
            Controller->StopMovement();
            const bool bArrived = Distance <= StopDistance + 1.f;
            UE_LOG(LogTemp, Log, TEXT("[BT] MoveToTarget nav=1 %s dist=%.0f pos=%s"),
                bArrived ? TEXT("arrived") : TEXT("move-finished"), Distance, *UETasksBT::FormatLocation(PawnLocation));
            FinishLatentTask(OwnerComp, bArrived ? EBTNodeResult::Succeeded : EBTNodeResult::Failed);
        }
        return;
    }

    if (Distance <= StopDistance)
    {
        UE_LOG(LogTemp, Log, TEXT("[BT] MoveToTarget direct arrived dist=%.0f pos=%s"), Distance, *UETasksBT::FormatLocation(PawnLocation));
        FinishLatentTask(OwnerComp, EBTNodeResult::Succeeded);
        return;
    }

    // 直线退化：按秒推进，不冲过 StopDistance
    const FVector Direction = (TargetLocation - PawnLocation).GetSafeNormal();
    const float Step = FMath::Clamp(MoveSpeed * DeltaSeconds, 0.f, Distance - StopDistance);
    FHitResult Hit;
    Pawn->AddActorWorldOffset(Direction * Step, true, &Hit);
    Pawn->SetActorRotation(FRotator(0.f, Direction.Rotation().Yaw, 0.f));

    if (Hit.bBlockingHit)
    {
        UE_LOG(LogTemp, Warning, TEXT("[BT] MoveToTarget direct blocked by %s at %s pos=%s"),
            *GetNameSafe(Hit.GetActor()), *UETasksBT::FormatLocation(Hit.ImpactPoint),
            *UETasksBT::FormatLocation(Pawn->GetActorLocation()));
    }

    if (Now - Memory->LastLogTime >= MoveLogInterval)
    {
        Memory->LastLogTime = Now;
        UE_LOG(LogTemp, Log, TEXT("[BT] MoveToTarget direct pos=%s dist=%.0f step=%.1f"),
            *UETasksBT::FormatLocation(Pawn->GetActorLocation()), Distance, Step);
    }
}

void UBTTask_MoveToTarget::OnTaskFinished(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory, EBTNodeResult::Type TaskResult)
{
    if (TaskResult != EBTNodeResult::Succeeded && OwnerComp.GetAIOwner())
    {
        OwnerComp.GetAIOwner()->StopMovement();
    }
    Super::OnTaskFinished(OwnerComp, NodeMemory, TaskResult);
}
