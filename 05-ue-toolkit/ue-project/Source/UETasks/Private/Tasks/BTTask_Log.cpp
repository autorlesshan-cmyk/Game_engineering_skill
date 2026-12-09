#include "Tasks/BTTask_Log.h"

UBTTask_Log::UBTTask_Log()
{
    NodeName = TEXT("打日志");
}

EBTNodeResult::Type UBTTask_Log::ExecuteTask(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory)
{
    if (bLogWarning)
    {
        UE_LOG(LogTemp, Warning, TEXT("[BT] %s"), *Text);
    }
    else
    {
        UE_LOG(LogTemp, Log, TEXT("[BT] %s"), *Text);
    }
    return EBTNodeResult::Succeeded;
}
