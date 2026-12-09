#pragma once

#include "CoreMinimal.h"
#include "BehaviorTree/BTTaskNode.h"
#include "BTTask_EnterStun.generated.h"

/**
 * 让自身进入硬直：禁用移动并计时恢复（v1.7.0 改为真正的延迟任务）。
 *
 * 语义：
 *   - 进入时立即停止移动；
 *   - 如果本 AI 正在施放技能（技能任务被打断时会写入“最近一次被打断的技能”，
 *     见 UUTSkillCooldownSubsystem::RecordInterruptedCast），进入硬直时取走并打
 *     `interrupt_cast=1 skill=...`，用于 L4 的“EnterStun 打断施放”验证；
 *   - 任务保持 InProgress 直到 Seconds 秒后返回 Succeeded；被更高优先级分支打断时
 *     打 `EnterStun interrupted`。
 */
UCLASS()
class UETASKS_API UBTTask_EnterStun : public UBTTaskNode
{
    GENERATED_BODY()

public:
    UBTTask_EnterStun();

    virtual EBTNodeResult::Type ExecuteTask(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory) override;
    virtual void TickTask(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory, float DeltaSeconds) override;
    virtual void OnTaskFinished(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory,
                                EBTNodeResult::Type TaskResult) override;
    virtual uint16 GetInstanceMemorySize() const override;
    virtual void InitializeMemory(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory,
                                  EBTMemoryInit::Type InitType) const override;

    /** 硬直持续时长（秒） */
    UPROPERTY(EditAnywhere, Category = "Stun")
    float Seconds = 0.6f;
};
