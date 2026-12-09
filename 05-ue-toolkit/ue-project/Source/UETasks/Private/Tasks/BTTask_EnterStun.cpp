#include "Tasks/BTTask_EnterStun.h"
#include "AIController.h"
#include "GameFramework/Pawn.h"
#include "GameFramework/PawnMovementComponent.h"

UBTTask_EnterStun::UBTTask_EnterStun() { NodeName = TEXT("EnterStun"); }

EBTNodeResult::Type UBTTask_EnterStun::ExecuteTask(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory)
{
    AAIController* Controller = OwnerComp.GetAIOwner();
    APawn* Self = Controller ? Controller->GetPawn() : nullptr;
    if (!Self) return EBTNodeResult::Failed;
    if (UPawnMovementComponent* Move = Self->GetMovementComponent()) Move->StopMovementImmediately();
    UE_LOG(LogTemp, Log, TEXT("[BT] EnterStun %.2fs"), Seconds);
    return EBTNodeResult::Succeeded;
}
