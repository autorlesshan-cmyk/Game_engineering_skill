#pragma once

#include "CoreMinimal.h"
#include "BehaviorTree/BTTaskNode.h"
#include "BTTask_CastBestSkill.generated.h"

/**
 * 按顺序挑第一个“不在冷却”的技能施放（对应 Unity 运行时的 CastBestSkill）。
 *
 * - SkillIds：技能 id 数组，顺序即优先级；
 * - SkillCooldowns：与 SkillIds 对齐的冷却秒数（缺省用 DefaultCooldown）；
 * - 全部在冷却 → 直接 Failed（不做排队等待，等不等由上层树决定，和 Unity 一致）；
 * - 冷却记账放进 UUTSkillCooldownSubsystem（GameInstance 子系统），同一 AI 多技能共享，
 *   从施放结束起算，被打断也算一次。
 */
UCLASS()
class UETASKS_API UBTTask_CastBestSkill : public UBTTaskNode
{
    GENERATED_BODY()

public:
    UBTTask_CastBestSkill();

    virtual EBTNodeResult::Type ExecuteTask(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory) override;
    virtual void TickTask(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory, float DeltaSeconds) override;
    virtual void OnTaskFinished(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory,
                                EBTNodeResult::Type TaskResult) override;
    virtual uint16 GetInstanceMemorySize() const override;
    virtual void InitializeMemory(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory,
                                  EBTMemoryInit::Type InitType) const override;

    /** 技能 id 列表，按顺序尝试（必填） */
    UPROPERTY(EditAnywhere, Category = "CastBestSkill")
    TArray<FString> SkillIds;

    /** 每个技能的冷却秒数，与 SkillIds 按下标对齐；缺省项用 DefaultCooldown */
    UPROPERTY(EditAnywhere, Category = "CastBestSkill")
    TArray<float> SkillCooldowns;

    /** 没在 SkillCooldowns 里配置的技能使用的冷却 */
    UPROPERTY(EditAnywhere, Category = "CastBestSkill")
    float DefaultCooldown = 2.f;

    /** 单次施放时长（秒），结束时登记冷却 */
    UPROPERTY(EditAnywhere, Category = "CastBestSkill")
    float Duration = 0.4f;

    /** 命中判定的球半径（厘米） */
    UPROPERTY(EditAnywhere, Category = "CastBestSkill")
    float HitRadius = 200.f;

    /** 单目标伤害 */
    UPROPERTY(EditAnywhere, Category = "CastBestSkill")
    float Damage = 10.f;

    /** 只命中该类的 Actor；留空则命中所有非自身 Actor */
    UPROPERTY(EditAnywhere, Category = "CastBestSkill")
    TSubclassOf<AActor> TargetClass;

private:
    float GetCooldownForIndex(int32 Index) const;
    void PerformHit(UBehaviorTreeComponent& OwnerComp, class AAIController* Controller, class APawn* Pawn);
};
