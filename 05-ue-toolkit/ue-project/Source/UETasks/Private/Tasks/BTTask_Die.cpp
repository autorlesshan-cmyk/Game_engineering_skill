#include "Tasks/BTTask_Die.h"
#include "AIController.h"
#include "BehaviorTree/BehaviorTreeComponent.h"
#include "EngineUtils.h"
#include "GameFramework/Pawn.h"

UBTTask_Die::UBTTask_Die() { NodeName = TEXT("Die"); }

EBTNodeResult::Type UBTTask_Die::ExecuteTask(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory)
{
    AAIController* Controller = OwnerComp.GetAIOwner();
    APawn* Self = Controller ? Controller->GetPawn() : nullptr;

    // remaining_ai：场景里“别的、活着的 AI”（有 possession 的 AAIController）数量。
    // 只用于 L4 死亡用例的验收日志（自身销毁后其他 AI 仍应在跑）。
    int32 RemainingAI = 0;
    if (const UWorld* World = Self ? Self->GetWorld() : OwnerComp.GetWorld())
    {
        for (TActorIterator<AAIController> It(World); It; ++It)
        {
            const AAIController* Other = *It;
            if (!Other || Other == Controller)
            {
                continue;
            }
            const APawn* OtherPawn = Other->GetPawn();
            if (OtherPawn && IsValid(OtherPawn))
            {
                ++RemainingAI;
            }
        }
    }

    UE_LOG(LogTemp, Log, TEXT("[BT] Die self=%s remaining_ai=%d"),
        Self ? *Self->GetName() : TEXT("None"), RemainingAI);

    // 先停树再销毁自身：StopTree 之后不会再有本树的 TickTask/日志，避免销毁到一半还在跑节点。
    OwnerComp.StopTree();
    if (Self)
    {
        Self->Destroy();
        UE_LOG(LogTemp, Log, TEXT("[BT] Die destroyed self_valid=%d remaining_ai=%d"),
            IsValid(Self) ? 1 : 0, RemainingAI);
    }

    return EBTNodeResult::Succeeded;
}
