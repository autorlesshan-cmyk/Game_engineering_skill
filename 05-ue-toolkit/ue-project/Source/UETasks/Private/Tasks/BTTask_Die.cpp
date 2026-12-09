#include "Tasks/BTTask_Die.h"
#include "AIController.h"
#include "GameFramework/Pawn.h"

UBTTask_Die::UBTTask_Die() { NodeName = TEXT("Die"); }

EBTNodeResult::Type UBTTask_Die::ExecuteTask(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory)
{
    AAIController* Controller = OwnerComp.GetAIOwner();
    APawn* Self = Controller ? Controller->GetPawn() : nullptr;
    UE_LOG(LogTemp, Log, TEXT("[BT] Die"));
    OwnerComp.StopTree();
    if (Self) Self->Destroy();
    return EBTNodeResult::Succeeded;
}
