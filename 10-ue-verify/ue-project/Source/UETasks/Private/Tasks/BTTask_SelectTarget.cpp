#include "Tasks/BTTask_SelectTarget.h"
#include "AIController.h"
#include "BehaviorTree/BlackboardComponent.h"
#include "EngineUtils.h"
#include "GameFramework/Pawn.h"

UBTTask_SelectTarget::UBTTask_SelectTarget() { NodeName = TEXT("SelectTarget"); }

EBTNodeResult::Type UBTTask_SelectTarget::ExecuteTask(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory)
{
    AAIController* Controller = OwnerComp.GetAIOwner();
    APawn* Self = Controller ? Controller->GetPawn() : nullptr;
    if (!Self) return EBTNodeResult::Failed;

    AActor* Best = nullptr;
    float BestDist = Radius;
    for (TActorIterator<AActor> It(Self->GetWorld()); It; ++It)
    {
        AActor* Other = *It;
        if (!Other || Other == Self) continue;
        if (Other == Controller) continue;
        if (TargetClass && !Other->IsA(TargetClass)) continue;
        const float Dist = FVector::Dist(Self->GetActorLocation(), Other->GetActorLocation());
        if (Dist < BestDist) { BestDist = Dist; Best = Other; }
    }

    if (UBlackboardComponent* BB = OwnerComp.GetBlackboardComponent())
    {
        BB->SetValueAsObject(TargetKey, Best);
    }
    UE_LOG(LogTemp, Log, TEXT("[BT] SelectTarget=%s dist=%.0f"), Best ? *Best->GetName() : TEXT("None"), BestDist);
    return Best ? EBTNodeResult::Succeeded : EBTNodeResult::Failed;
}
