#pragma once

#include "CoreMinimal.h"
#include "Subsystems/GameInstanceSubsystem.h"
#include "UTSkillCooldownSubsystem.generated.h"

/**
 * 技能冷却记账（GameInstance 子系统）：同一 AI（按 Owner Actor 区分）的多个技能共享。
 *
 * CastBestSkill 通过它在技能之间做冷却记账：施放结束（或被打断）时登记冷却结束时间，
 * 下一次施放时按技能顺序跳过仍在冷却的技能。放进 GameInstance 而不是节点实例内存，
 * 是为了让同一只 AI 的多棵子树 / 多个技能节点看到同一份冷却状态。
 */
UCLASS()
class UETASKS_API UUTSkillCooldownSubsystem : public UGameInstanceSubsystem
{
    GENERATED_BODY()

public:
    virtual void Initialize(FSubsystemCollectionBase& Collection) override;
    virtual void Deinitialize() override;

    /** 该 Owner 的某个技能是否在冷却中；OutRemaining 返回剩余秒数 */
    bool IsSkillCoolingDown(const AActor* Owner, const FString& SkillId, float& OutRemaining) const;

    /** 登记一次冷却（从当前世界时间起算 CooldownSeconds 秒） */
    void StartSkillCooldown(const AActor* Owner, const FString& SkillId, float CooldownSeconds);

    /** 清掉某个 Owner 的所有冷却（测试用） */
    void ResetCooldowns(const AActor* Owner);

    /** 该 Owner 当前所有冷却中的技能（测试/日志用） */
    FString DescribeCooldowns(const AActor* Owner) const;

private:
    double GetNowSeconds() const;

    /** Owner → (SkillId → 冷却结束的世界时间) */
    TMap<TWeakObjectPtr<AActor>, TMap<FString, double>> CooldownEndTimes;
};
