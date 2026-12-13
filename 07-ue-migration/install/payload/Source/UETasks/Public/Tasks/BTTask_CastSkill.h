#pragma once

#include "CoreMinimal.h"
#include "BehaviorTree/BTTaskNode.h"
#include "BTTask_CastSkill.generated.h"

/**
 * 简化版施放技能（对应 JSON 里的 CastSkill）。
 *
 * 时间线：
 *   0                        进入时记录施放开始；
 *   Duration * 0.6           做一次球形判定（复用 HitBox 的去重 + 目标类过滤）；
 *   Duration - RetractDuration  收招：提交“切回 idle”（playAnim idle 事件）；
 *   animEnd * AnimLength     动画进度到点，才真正执行挂起的切回（打印实际进度）；
 *   Duration                 返回 Succeeded；若此时还没切回（剪辑比技能短/animEnd 太大），
 *                            在结束前强制切回，日志 reason=skill-end。
 *
 * 动画时钟有两种：
 *   real      —— 配置了 AnimSequence 软引用：在 AI 的 SkeletalMeshComponent 上真实播放动画，
 *                AnimLength 取剪辑真实长度（GetPlayLength），animNorm = 真实已播放时长 / 真实长度；
 *   simulated —— 未配置动画资产（或加载/播放失败）：沿用「施放经过时间 / AnimLength」模拟，
 *                AnimLength<=0 时按 Duration / AnimEnd 反推（技能正好覆盖到 animEnd 这一段）。
 * 运行期日志用 clock=real|simulated 明确标出当前用的是哪条路径。
 * 语义对齐 Unity 侧 animEnd（见 behavior-skill-v2/docs/animation-alignment.md）：
 * animEnd 只限制终点，不改命中判定。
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

    // ------------------------------------------------------------------
    // animEnd：技能只使用绑定动画剪辑的前 AnimEnd 比例（v1.6.0）
    // ------------------------------------------------------------------

    /** 绑定的动画剪辑名（只用于日志/长度校验；UE 侧用可测动画时钟模拟，不真正播放） */
    UPROPERTY(EditAnywhere, Category = "CastSkill|Anim")
    FName AnimClipName = NAME_None;

    /** 动画剪辑长度（秒）。<=0 时按 Duration / AnimEnd 反推 */
    UPROPERTY(EditAnywhere, Category = "CastSkill|Anim")
    float AnimLength = 0.f;

    /** 只使用动画前 AnimEnd 比例（0~1，默认 1.0=整段）；收招切回 idle 延后到该进度 */
    UPROPERTY(EditAnywhere, Category = "CastSkill|Anim")
    float AnimEnd = 1.f;

    /** 收招时长（秒）：Duration - RetractDuration 起提交“切回 idle”事件。<=0 表示从技能结束才提交 */
    UPROPERTY(EditAnywhere, Category = "CastSkill|Anim")
    float RetractDuration = 0.5f;

    // ------------------------------------------------------------------
    // 真实动画时钟（v1.9.0）：配置 AnimSequence 后在 AI 的 SkeletalMeshComponent
    // 上真实播放，animNorm = 真实已播放时长 / 剪辑真实长度；
    // 未配置（或加载/播放失败）时回退可测模拟时钟，日志用 clock=real|simulated 标明。
    // ------------------------------------------------------------------

    /** 真实动画剪辑（软引用）。配置后 animEnd 走真实播放时钟；留空回退模拟时钟 */
    UPROPERTY(EditAnywhere, Category = "CastSkill|Anim")
    TSoftObjectPtr<class UAnimSequence> AnimSequence;

    /** 切回时真实播放的 idle 动画（软引用，可选；留空则只记录切回事件） */
    UPROPERTY(EditAnywhere, Category = "CastSkill|Anim")
    TSoftObjectPtr<class UAnimSequence> IdleSequence;

private:
    void PerformHit(UBehaviorTreeComponent& OwnerComp, class AAIController* Controller, class APawn* Pawn);

    /** 真正执行挂起的 playAnim idle（切回 idle）；Reason 只用于日志（anim-end / skill-end / retract） */
    void ExecuteIdleSwitch(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory, float Elapsed,
                           bool bReachedTarget, const TCHAR* Reason);
};
