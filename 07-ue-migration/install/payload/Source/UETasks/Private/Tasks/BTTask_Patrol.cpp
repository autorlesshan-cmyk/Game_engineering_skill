#include "Tasks/BTTask_Patrol.h"
#include "Tasks/BTNodeUtils.h"
#include "AIController.h"
#include "GameFramework/Pawn.h"
#include "Navigation/PathFollowingComponent.h"

namespace
{
    /** 直线移动时的进度日志间隔（秒） */
    constexpr float PatrolLogInterval = 0.2f;

    /** 节点实例内存：出生点只在树第一次初始化时缓存一次，其余是本次巡逻的进度。 */
    struct FBTPatrolMemory
    {
        FVector SpawnLocation = FVector::ZeroVector;
        bool bSpawnCached = false;
        bool bUsingPath = false;
        bool bWaiting = false;
        /** 当前目标路径点下标（0 起） */
        int32 CurrentPoint = 0;
        float WaitRemaining = 0.f;
        float LastLogTime = -1000.f;
    };

    /** 第 Index 个路径点：出生点为圆心、Radius 为半径，按角度均分。 */
    FVector PointLocation(const FVector& Spawn, int32 InPointCount, float Radius, int32 Index)
    {
        const int32 Num = FMath::Max(1, InPointCount);
        const float Angle = 2.f * PI * static_cast<float>(Index % Num) / static_cast<float>(Num);
        return Spawn + FVector(FMath::Cos(Angle), FMath::Sin(Angle), 0.f) * Radius;
    }

    FString FormatPoint(AAIController* Controller)
    {
        return UETasksBT::FormatLocation(Controller->GetPawn() ? Controller->GetPawn()->GetActorLocation() : FVector::ZeroVector);
    }
}

UBTTask_Patrol::UBTTask_Patrol()
{
    NodeName = TEXT("巡逻");
    INIT_TASK_NODE_NOTIFY_FLAGS();
}

uint16 UBTTask_Patrol::GetInstanceMemorySize() const
{
    return sizeof(FBTPatrolMemory);
}

void UBTTask_Patrol::InitializeMemory(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory, EBTMemoryInit::Type InitType) const
{
    FBTPatrolMemory* Memory = InitializeNodeMemory<FBTPatrolMemory>(NodeMemory, InitType);
    if (InitType != EBTMemoryInit::Initialize)
    {
        return;
    }

    // 树实例初始化（BeginPlay 后的首次树 tick）时缓存 Pawn 位置，此时 Pawn 还在出生点
    Memory->bSpawnCached = false;
    Memory->SpawnLocation = FVector::ZeroVector;
    Memory->bUsingPath = false;
    Memory->bWaiting = false;
    Memory->CurrentPoint = 0;
    Memory->WaitRemaining = 0.f;
    Memory->LastLogTime = -1000.f;
    if (AAIController* Controller = OwnerComp.GetAIOwner())
    {
        if (APawn* Pawn = Controller->GetPawn())
        {
            Memory->SpawnLocation = Pawn->GetActorLocation();
            Memory->bSpawnCached = true;
            UE_LOG(LogTemp, Log, TEXT("[BT] Patrol cache spawn=%s points=%d radius=%.0f"),
                *UETasksBT::FormatLocation(Memory->SpawnLocation),
                FMath::Max(1, PointCount), Radius);
        }
    }
}

EBTNodeResult::Type UBTTask_Patrol::ExecuteTask(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory)
{
    AAIController* Controller = OwnerComp.GetAIOwner();
    APawn* Pawn = Controller ? Controller->GetPawn() : nullptr;
    if (!Pawn)
    {
        UE_LOG(LogTemp, Warning, TEXT("[BT] Patrol failed: no AI pawn"));
        return EBTNodeResult::Failed;
    }

    FBTPatrolMemory* Memory = CastInstanceNodeMemory<FBTPatrolMemory>(NodeMemory);
    if (!Memory->bSpawnCached)
    {
        // 兜底：实例内存初始化时没有 Pawn（例如先激活任务后 Possess），用当前坐标并告警
        Memory->SpawnLocation = Pawn->GetActorLocation();
        Memory->bSpawnCached = true;
        UE_LOG(LogTemp, Warning, TEXT("[BT] Patrol spawn not cached at init, fallback to current pos=%s"),
            *UETasksBT::FormatLocation(Memory->SpawnLocation));
    }

    // 每次进入（被中断后重新进入）都从第 1 个点开始，避免延续上次进度
    const int32 NumPoints = FMath::Max(1, PointCount);
    Memory->bUsingPath = false;
    Memory->bWaiting = false;
    Memory->CurrentPoint = 0;
    Memory->WaitRemaining = 0.f;
    Memory->LastLogTime = -1000.f;

    const FVector First = PointLocation(Memory->SpawnLocation, NumPoints, Radius, 0);
    UE_LOG(LogTemp, Log, TEXT("[BT] Patrol begin spawn=%s points=%d radius=%.0f arrive=%.0f wait=%.2f speed=%.0f"),
        *UETasksBT::FormatLocation(Memory->SpawnLocation), NumPoints, Radius, ArriveDistance, WaitSeconds, MoveSpeed);

    const float Distance = FVector::Dist(Pawn->GetActorLocation(), First);
    const bool bHasNav = UETasksBT::HasNavigationData(Pawn->GetWorld());
    if (bHasNav)
    {
        const EPathFollowingRequestResult::Type Result = Controller->MoveToLocation(First, ArriveDistance, false);
        if (Result != EPathFollowingRequestResult::Failed)
        {
            Memory->bUsingPath = true;
            UE_LOG(LogTemp, Log, TEXT("[BT] Patrol nav=1 point=1/%d target=%s result=%d"),
                NumPoints, *UETasksBT::FormatLocation(First), static_cast<int32>(Result));
            if (Result == EPathFollowingRequestResult::AlreadyAtGoal)
            {
                Memory->bWaiting = true;
                Memory->WaitRemaining = WaitSeconds;
                UE_LOG(LogTemp, Log, TEXT("[BT] Patrol point=1/%d pos=%s arrived=1"), NumPoints, *FormatPoint(Controller));
            }
            return EBTNodeResult::InProgress;
        }
    }

    UE_LOG(LogTemp, Log, TEXT("[BT] Patrol nav=%d fallback=direct point=1/%d target=%s dist=%.0f"),
        bHasNav ? 1 : 0, NumPoints, *UETasksBT::FormatLocation(First), Distance);
    if (Distance <= ArriveDistance)
    {
        Memory->bWaiting = true;
        Memory->WaitRemaining = WaitSeconds;
        UE_LOG(LogTemp, Log, TEXT("[BT] Patrol point=1/%d pos=%s arrived=1"), NumPoints, *FormatPoint(Controller));
    }
    return EBTNodeResult::InProgress;
}

void UBTTask_Patrol::TickTask(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory, float DeltaSeconds)
{
    AAIController* Controller = OwnerComp.GetAIOwner();
    APawn* Pawn = Controller ? Controller->GetPawn() : nullptr;
    FBTPatrolMemory* Memory = CastInstanceNodeMemory<FBTPatrolMemory>(NodeMemory);
    if (!Pawn || !Memory)
    {
        FinishLatentTask(OwnerComp, EBTNodeResult::Failed);
        return;
    }

    const int32 NumPoints = FMath::Max(1, PointCount);
    UWorld* World = Pawn->GetWorld();
    const float Now = World ? World->GetTimeSeconds() : 0.f;

    // 到点后的停留
    if (Memory->bWaiting)
    {
        Memory->WaitRemaining -= DeltaSeconds;
        if (Memory->WaitRemaining <= 0.f)
        {
            Memory->bWaiting = false;
            Memory->CurrentPoint = (Memory->CurrentPoint + 1) % NumPoints;
            const FVector Target = PointLocation(Memory->SpawnLocation, NumPoints, Radius, Memory->CurrentPoint);
            const bool bHasNav = UETasksBT::HasNavigationData(World);
            Memory->bUsingPath = false;
            Memory->LastLogTime = -1000.f;
            if (bHasNav)
            {
                const EPathFollowingRequestResult::Type Result = Controller->MoveToLocation(Target, ArriveDistance, false);
                if (Result != EPathFollowingRequestResult::Failed)
                {
                    Memory->bUsingPath = true;
                    UE_LOG(LogTemp, Log, TEXT("[BT] Patrol nav=1 point=%d/%d target=%s result=%d"),
                        Memory->CurrentPoint + 1, NumPoints, *UETasksBT::FormatLocation(Target), static_cast<int32>(Result));
                }
                else
                {
                    UE_LOG(LogTemp, Log, TEXT("[BT] Patrol nav=1 point=%d/%d move failed, fallback=direct"),
                        Memory->CurrentPoint + 1, NumPoints);
                }
            }
            else
            {
                UE_LOG(LogTemp, Log, TEXT("[BT] Patrol direct next point=%d/%d target=%s dist=%.0f"),
                    Memory->CurrentPoint + 1, NumPoints, *UETasksBT::FormatLocation(Target),
                    FVector::Dist(Pawn->GetActorLocation(), Target));
            }
        }
        return;
    }

    const FVector Target = PointLocation(Memory->SpawnLocation, NumPoints, Radius, Memory->CurrentPoint);
    const float Distance = FVector::Dist(Pawn->GetActorLocation(), Target);

    if (Memory->bUsingPath)
    {
        const bool bMoveDone = Controller->GetMoveStatus() == EPathFollowingStatus::Idle;
        if (Distance <= ArriveDistance + 1.f || bMoveDone)
        {
            Controller->StopMovement();
            Memory->bWaiting = true;
            Memory->WaitRemaining = WaitSeconds;
            UE_LOG(LogTemp, Log, TEXT("[BT] Patrol point=%d/%d pos=%s arrived=%d"),
                Memory->CurrentPoint + 1, NumPoints, *FormatPoint(Controller), Distance <= ArriveDistance + 1.f ? 1 : 0);
        }
        return;
    }

    // 直线退化路径
    if (Distance <= ArriveDistance)
    {
        Memory->bWaiting = true;
        Memory->WaitRemaining = WaitSeconds;
        UE_LOG(LogTemp, Log, TEXT("[BT] Patrol point=%d/%d pos=%s arrived=1"),
            Memory->CurrentPoint + 1, NumPoints, *FormatPoint(Controller));
        return;
    }

    const FVector Direction = (Target - Pawn->GetActorLocation()).GetSafeNormal();
    const float Step = FMath::Clamp(MoveSpeed * DeltaSeconds, 0.f, Distance - ArriveDistance);
    FHitResult Hit;
    Pawn->AddActorWorldOffset(Direction * Step, true, &Hit);
    Pawn->SetActorRotation(FRotator(0.f, Direction.Rotation().Yaw, 0.f));

    if (Hit.bBlockingHit)
    {
        UE_LOG(LogTemp, Warning, TEXT("[BT] Patrol direct blocked by %s at %s pos=%s"),
            *GetNameSafe(Hit.GetActor()), *UETasksBT::FormatLocation(Hit.ImpactPoint), *FormatPoint(Controller));
    }

    if (Now - Memory->LastLogTime >= PatrolLogInterval)
    {
        Memory->LastLogTime = Now;
        UE_LOG(LogTemp, Log, TEXT("[BT] Patrol direct pos=%s point=%d/%d dist=%.0f step=%.1f"),
            *FormatPoint(Controller), Memory->CurrentPoint + 1, NumPoints, Distance, Step);
    }
}

void UBTTask_Patrol::OnTaskFinished(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory, EBTNodeResult::Type TaskResult)
{
    if (AAIController* Controller = OwnerComp.GetAIOwner())
    {
        Controller->StopMovement();
    }
    Super::OnTaskFinished(OwnerComp, NodeMemory, TaskResult);
}
