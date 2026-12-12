#include "Tasks/BTTask_HitBox.h"
#include "AIController.h"
#include "GameFramework/Pawn.h"
#include "Kismet/GameplayStatics.h"
#include "Engine/OverlapResult.h"

UBTTask_HitBox::UBTTask_HitBox()
{
    NodeName = TEXT("HitBox");
}

EBTNodeResult::Type UBTTask_HitBox::ExecuteTask(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory)
{
    AAIController* Controller = OwnerComp.GetAIOwner();
    APawn* Pawn = Controller ? Controller->GetPawn() : nullptr;
    if (!Pawn) return EBTNodeResult::Failed;

    const FVector Center = Pawn->GetActorLocation() + Pawn->GetActorForwardVector() * ForwardOffset;
    TArray<FOverlapResult> Overlaps;
    FCollisionQueryParams Params(SCENE_QUERY_STAT(BTHitBox), false, Pawn);
    const bool bHit = Pawn->GetWorld()->OverlapMultiByChannel(
        Overlaps, Center, FQuat::Identity, ECC_Pawn,
        FCollisionShape::MakeSphere(Radius), Params);

    // 按 Actor 去重：一个目标有多个碰撞组件时，Overlap 会重复返回同一个 Actor
    TSet<AActor*> UniqueTargets;
    int32 Applied = 0;
    if (bHit)
    {
        for (const FOverlapResult& Overlap : Overlaps)
        {
            AActor* Other = Overlap.GetActor();
            if (!Other || Other == Pawn) continue;
            if (TargetClass && !Other->IsA(TargetClass)) continue;   // 只打指定类
            if (UniqueTargets.Contains(Other)) continue;   // 同一 Actor 只打一次
            UniqueTargets.Add(Other);
            UE_LOG(LogTemp, Log, TEXT("[BT] HitBox target=%s class=%s"), *Other->GetName(), *Other->GetClass()->GetName());
            UGameplayStatics::ApplyDamage(Other, Damage, Controller, Pawn, nullptr);
            if (++Applied >= MaxTargets) break;
        }
    }
    UE_LOG(LogTemp, Log, TEXT("[BT] HitBox hits=%d dmg=%.1f"), Applied, Damage);
    return EBTNodeResult::Succeeded;
}
