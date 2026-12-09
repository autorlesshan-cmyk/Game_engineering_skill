#pragma once

#include "CoreMinimal.h"
#include "BehaviorTree/BTTaskNode.h"
#include "BTTask_CastSkill.generated.h"

/**
 * 简化版施放技能（对应 JSON 里的 CastSkill）。
 * 进入时记录施放开始；到 Duration * 0.6 做一次球形判定（复用 HitBox 的去重 + 目标类过滤）；
 * 到 Duration 返回 Succeeded。同一任务实例记住上次结束时间，冷却中直接 Failed。
 */
UCLASS()
class UETASKS_API UBTTask_CastSkill : public UBTTaskNode
{
    GENERATED_BODY()

public:
    UBTTask_CastSkill();

    virtual EBTNodeResult::Type ExecuteTask(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory) override;
    virtual void TickTask(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory, float DeltaSeconds) override;
    virtual void OnTaskFinished(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory, EBTNodeResult::Type TaskResult) override;
    virtual uint16 GetInstanceMemorySize() const override;
    virtual void InitializeMemory(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory, EBTMemoryInit::Type InitType) const override;

    /** 技能 id，只用于日志和冷却记账 */
    UPROPERTY(EditAnywhere, Category = "CastSkill")
    FName SkillId = TEXT("melee_01");

    /** 技能总时长（秒） */
    UPROPERTY(EditAnywhere, Category = "CastSkill")
    float Duration = 1.2f;

    /** 冷却（秒），从本次施放结束起算 */
    UPROPERTY(EditAnywhere, Category = "CastSkill")
    float Cooldown = 3.f;

    /** 命中判定的球半径（厘米） */
    UPROPERTY(EditAnywhere, Category = "CastSkill")
    float HitRadius = 200.f;

    /** 单目标伤害 */
    UPROPERTY(EditAnywhere, Category = "CastSkill")
    float Damage = 25.f;

    /** 只命中该类的 Actor；留空则命中所有非自身 Actor */
    UPROPERTY(EditAnywhere, Category = "CastSkill")
    TSubclassOf<AActor> TargetClass;

private:
    void PerformHit(UBehaviorTreeComponent& OwnerComp, class AAIController* Controller, class APawn* Pawn);
};
