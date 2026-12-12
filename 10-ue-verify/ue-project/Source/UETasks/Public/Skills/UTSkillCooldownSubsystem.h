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
 *
 * 除冷却外，这里还记录按 Owner 隔离的**观测统计**（v1.7.0，L4 生命周期验证用）：
 *   - 施放次数（总数 / 按技能）、命中次数：验证“多 AI 的 CastBestSkill 冷却与计数按 AI 隔离”；
 *   - 被打断的技能与打断次数：EnterStun 打断施放时由 CastSkill/CastBestSkill 写入，
 *     EnterStun 读取后打 `interrupt_cast=1 skill=...` 日志；
 *   - 冷却拒绝次数：验证“打断后冷却照常开始”（下一次施放被拒绝）。
 * 所有统计都以 Owner（Pawn）为 key，换一个 Pawn 就是一份新状态——这条同时用于
 * 对象销毁重建（复用）验证：重建后的 Pawn 统计从 0 开始，旧 Pawn 的冷却不串。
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

    // ------------------------------------------------------------------
    // L4 观测统计（v1.7.0）：全部按 Owner 隔离
    // ------------------------------------------------------------------

    /** 登记一次“成功开始”的施放（冷却检查通过、进入 InProgress 之后） */
    void RecordCast(const AActor* Owner, const FString& SkillId);

    /** 登记一次实际命中（每个被 ApplyDamage 的目标各记一次） */
    void RecordHit(const AActor* Owner, const AActor* Target);

    /** 登记一次施放被打断（技能任务以 Aborted/Failed 结束）；EnterStun 用后者生成 interrupt_cast 日志 */
    void RecordInterruptedCast(const AActor* Owner, const FString& SkillId);

    /** 登记一次“因为冷却中而拒绝施放” */
    void RecordCooldownReject(const AActor* Owner, const FString& SkillId);

    /** 该 Owner 的施放总次数 */
    int32 GetCastCount(const AActor* Owner) const;

    /** 该 Owner 对某个技能的施放次数（多 AI 冷却隔离证据用） */
    int32 GetSkillCastCount(const AActor* Owner, const FString& SkillId) const;

    /** 该 Owner 的命中次数 */
    int32 GetHitCount(const AActor* Owner) const;

    /** 该 Owner 的打断次数 */
    int32 GetInterruptCount(const AActor* Owner) const;

    /** 该 Owner 的冷却拒绝次数 */
    int32 GetCooldownRejectCount(const AActor* Owner) const;

    /**
     * 取走（读取并清空）该 Owner 最近一次被打断的技能 id。
     * EnterStun 用它在打断后打一次 `interrupt_cast=1 skill=...`；没有则返回 false。
     */
    bool TakeLastInterruptedCast(const AActor* Owner, FString& OutSkillId);

    /** “casts=3[s kill_a=2,skill_b=1] hits=2 interrupts=1 rejects=0” 形式的紧凑统计 */
    FString DescribeSkillStats(const AActor* Owner) const;

private:
    double GetNowSeconds() const;

    /** Owner → (SkillId → 冷却结束的世界时间) */
    TMap<TWeakObjectPtr<AActor>, TMap<FString, double>> CooldownEndTimes;

    /** 按 Owner 隔离的观测统计（不参与行为决策，只用于日志/验收） */
    struct FUTSkillOwnerStats
    {
        int32 CastCount = 0;
        int32 HitCount = 0;
        int32 InterruptCount = 0;
        int32 CooldownRejectCount = 0;
        TMap<FString, int32> SkillCastCounts;
        FString LastInterruptedSkill;
    };
    TMap<TWeakObjectPtr<AActor>, FUTSkillOwnerStats> OwnerStats;

    const FUTSkillOwnerStats* FindStats(const AActor* Owner) const;
    FUTSkillOwnerStats& FindOrAddStats(const AActor* Owner);
};
