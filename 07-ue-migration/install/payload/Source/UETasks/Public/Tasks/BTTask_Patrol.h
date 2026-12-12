#pragma once

#include "CoreMinimal.h"
#include "BehaviorTree/BTTaskNode.h"
#include "BTTask_Patrol.generated.h"

/**
 * 巡逻（对应 JSON 里的 Patrol）。
 *
 * 树实例初始化时缓存 Pawn 的出生点；以出生点为圆心、Radius 为半径，
 * 按角度均分生成 PointCount 个路径点（0°/90°/180°/270° ...）。
 * 依次前往每个点，到点后等待 WaitSeconds 秒再走下一个，走到最后一个点后回到第一个点循环。
 * 有导航数据时走路径，没有 NavMesh 时退化为直线移动。
 *
 * 节点永不返回 Succeeded（持续 Running），离开巡逻只能靠父节点中断。
 */
UCLASS()
class UETASKS_API UBTTask_Patrol : public UBTTaskNode
{
    GENERATED_BODY()

public:
    UBTTask_Patrol();

    virtual EBTNodeResult::Type ExecuteTask(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory) override;
    virtual void TickTask(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory, float DeltaSeconds) override;
    virtual void OnTaskFinished(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory, EBTNodeResult::Type TaskResult) override;
    virtual uint16 GetInstanceMemorySize() const override;
    virtual void InitializeMemory(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory, EBTMemoryInit::Type InitType) const override;

    /** 路径点数量（绕出生点一圈均分） */
    UPROPERTY(EditAnywhere, Category = "Patrol")
    int32 PointCount = 4;

    /** 巡逻半径（厘米）：路径点在出生点周围该半径的圆上 */
    UPROPERTY(EditAnywhere, Category = "Patrol")
    float Radius = 500.f;

    /** 离路径点多近算到达（厘米） */
    UPROPERTY(EditAnywhere, Category = "Patrol")
    float ArriveDistance = 60.f;

    /** 到点后停留时间（秒） */
    UPROPERTY(EditAnywhere, Category = "Patrol")
    float WaitSeconds = 1.f;

    /** 没有导航数据时直线移动的速度（厘米/秒） */
    UPROPERTY(EditAnywhere, Category = "Patrol")
    float MoveSpeed = 300.f;
};
