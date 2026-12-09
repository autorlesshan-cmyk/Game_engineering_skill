#pragma once

#include "CoreMinimal.h"
#include "Engine/World.h"
#include "NavigationSystem.h"
#include "NavigationSystemTypes.h"
#include "AI/NavigationSystemBase.h"
#include "BehaviorTree/BehaviorTreeComponent.h"
#include "BehaviorTree/BlackboardComponent.h"

/** 行为树任务共用的小工具：读黑板目标、探测导航、格式化日志。 */
namespace UETasksBT
{
    /** 从黑板读目标 Actor；键不存在或类型不是 Object 时返回 nullptr。 */
    inline AActor* ReadActorKey(UBehaviorTreeComponent& OwnerComp, FName Key)
    {
        UBlackboardComponent* BB = OwnerComp.GetBlackboardComponent();
        return BB ? Cast<AActor>(BB->GetValueAsObject(Key)) : nullptr;
    }

    /** 世界里是否有可用导航数据（NavMesh）。没烘焙 NavMesh 时返回 false，任务走直线退化路径。 */
    inline bool HasNavigationData(UWorld* World)
    {
        if (!World)
        {
            return false;
        }
        UNavigationSystemV1* NavSys = FNavigationSystem::GetCurrent<UNavigationSystemV1>(World);
        if (!NavSys)
        {
            return false;
        }
        return NavSys->GetDefaultNavDataInstance(FNavigationSystem::DontCreate) != nullptr;
    }

    /** 日志里用的紧凑位置格式。 */
    inline FString FormatLocation(const FVector& V)
    {
        return FString::Printf(TEXT("(%.0f,%.0f,%.0f)"), V.X, V.Y, V.Z);
    }
}
