#pragma once

#include "CoreMinimal.h"
#include "GameFramework/Actor.h"
#include "RuntimeTestRunnerL4.generated.h"

/**
 * L4 生命周期运行期验证 runner（v1.7.0；v1.8.0 多 AI 参数化，默认 8）。
 *
 * 一个 runner 类按 Mode 跑四种用例，避免为每个用例复制一份 Actor：
 *   - Die    ：2 个 AI，AI0 的树里放 `Die`（Sequence[Log, Wait, Die]），AI1 跑战斗树；
 *              验证自身 Pawn 销毁、另一 AI 的树继续跑、日志 `[BT] Die self=... remaining_ai=N`；
 *   - Stun   ：1 个 AI + 1 个 Dummy，AI 用 `ReactiveSelector[ Guard(bStunned) → EnterStun, 战斗分支 ]`；
 *              在施放中途把黑板 `bStunned` 置 true，让 ReactiveSelector 抢占并中断 CastSkill，
 *              验证技能任务 Aborted、EnterStun 记录 interrupt_cast=1、冷却从打断时刻起算；
 *   - Multi  ：AiCount 个 AI（默认 8，可配 16）+ 1 个 Dummy 跑 RunSeconds 秒（v1.8.0 口径 30s），
 *              验证各自独立选敌/移动/施放、CastBestSkill 冷却按 AI 隔离、
 *              两两距离 < 50 的重叠采样数、最小两两间距、NaN 位置 / 异常计数，
 *              并统计 30 秒内的帧时间（avg/p95/max、hitch 数）与 GC 次数/耗时；
 *              日志 `[TEST] multi ai=N casts=... hits=... minDist=...`；
 *   - Reuse  ：1 个 AI 跑战斗树，中途 destroy（控制器 + Pawn），随后**同位置重新 spawn**，
 *              验证行为树从初始状态重新跑、ReturnToSpawn 出生点缓存重建、CastBestSkill 冷却不串。
 *
 * 运行时由 TestMap 里的实例驱动（`place_tree_runner.py` 放进去并写属性；Multi 的 AI 数量
 * 用 `DSH_AI_COUNT` / `AiCount` 配置，也支持命令行 `-ai=8` 覆盖），
 * 最后打 `[TEST] <mode> RESULT ...` 后 RequestExit。
 */
UCLASS()
class UETASKS_API ARuntimeTestRunnerL4 : public AActor
{
    GENERATED_BODY()

public:
    ARuntimeTestRunnerL4();

    virtual void BeginPlay() override;
    virtual void EndPlay(const EEndPlayReason::Type EndPlayReason) override;
    virtual void Tick(float DeltaSeconds) override;

    /** 打包/脚本入口：spawn 之后配置用例（不依赖地图里预放置的 runner） */
    void ConfigureL4Run(const FString& InMode, const FString& InTreePath,
                        const FString& InSecondaryTreePath, float InRunSeconds);

    /** 用例：Die / Stun / Multi / Reuse */
    UPROPERTY(EditAnywhere, Category = "Test|L4")
    FString Mode = TEXT("Multi");

    /** 主行为树资产路径（Die 用例给 AI0 的死亡树；其它用例给被测 AI 的树） */
    UPROPERTY(EditAnywhere, Category = "Test|L4")
    FString TreePath;

    /** 第二棵树（仅 Die 用例：另一只 AI 用的战斗树） */
    UPROPERTY(EditAnywhere, Category = "Test|L4")
    FString SecondaryTreePath;

    /** 跑多久后汇总并退出（秒，世界时间） */
    UPROPERTY(EditAnywhere, Category = "Test|L4")
    float RunSeconds = 10.f;

    /** Stun 用例：多少秒时把黑板 bStunned 置 true（应在技能施放中途） */
    UPROPERTY(EditAnywhere, Category = "Test|L4")
    float StunAt = 1.5f;

    /** Reuse 用例：多少秒时 destroy 并准备同位置重建 */
    UPROPERTY(EditAnywhere, Category = "Test|L4")
    float DestroyAt = 2.5f;

    /** Multi 用例：AI 数量（v1.8.0 默认 8；命令行 `-ai=N` 可覆盖，支持 2..32，方便以后扩 16） */
    UPROPERTY(EditAnywhere, Category = "Test|L4")
    int32 AiCount = 8;

    /** Multi 用例：AI 围绕 Dummy 的出生半径（世界单位 cm，默认 600） */
    UPROPERTY(EditAnywhere, Category = "Test|L4")
    float SwarmRadius = 600.f;

    /** Multi 用例：AI 依次延迟这么多秒启动行为树（错开施放时刻，用于证明冷却按 AI 隔离） */
    UPROPERTY(EditAnywhere, Category = "Test|L4")
    float StaggerSeconds = 0.8f;

private:
    struct FAgentEntry
    {
        TWeakObjectPtr<class AAIController> Controller;
        TWeakObjectPtr<class ATestAgentPawn> Pawn;
        TWeakObjectPtr<class UBehaviorTree> Tree;
        FVector SpawnLocation = FVector::ZeroVector;
        FString Tag;
        bool bTreeStarted = false;
    };

    // ---- 用例搭建 ----
    void StartDieMode();
    void StartStunMode();
    void StartMultiMode();
    void StartReuseMode();

    /** 生成 AIController + Pawn，Possess 并（延迟 StartDelay 秒后）RunBehaviorTree；失败返回 nullptr */
    class AAIController* SpawnAgent(const FVector& Location, class UBehaviorTree* Tree,
                                    const FString& Tag, float StartDelay = 0.f);

    /** 定时器回调：给第 Index 个 agent 启动行为树 */
    void StartAgentTree(int32 Index);

    // ---- 定时/日志 ----
    void LogState();
    void FinishTest();
    void FinishDieMode();
    void FinishStunMode();
    void FinishMultiMode();
    void FinishReuseMode();

    // ---- 用例动作 ----
    void TriggerStun();
    void DestroyForReuse();
    void RespawnForReuse();

    // ---- 帧时间 / GC 观测（v1.8.0 Multi 性能统计）----
    void OnPreGarbageCollect();
    void OnPostGarbageCollect();

    // ---- 小工具 ----
    class UUTSkillCooldownSubsystem* GetCooldowns() const;
    FString FormatLocation(const FVector& V) const;
    FString TargetNameOf(const FAgentEntry& Agent) const;
    FString PositionOf(const FAgentEntry& Agent) const;
    int32 CountLiveOtherAIs() const;

    TWeakObjectPtr<class ATargetDummy> Dummy;

    FVector DummySpawnLocation = FVector::ZeroVector;
    TArray<FAgentEntry> Agents;
    FString ModeUpper;

    // Die
    bool bDieSelfDestroyed = false;
    float DieDetectedTime = -1.f;
    FVector OtherLocationAtDie = FVector::ZeroVector;
    int32 OtherCastsAtDie = 0;
    int32 OtherHitsAtDie = 0;

    // Stun
    bool bStunTriggered = false;
    float StunTriggeredTime = -1.f;
    int32 StunRejectsBefore = 0;

    // Multi
    float MinPairDistance = -1.f;
    FString MinPairTag;
    int32 OverlapPairSamples = 0;
    int32 StateSamples = 0;
    int32 InvalidStateSamples = 0;
    int32 NanPositionSamples = 0;
    int32 AnomalyCount = 0;
    int32 CooldownIsolationSamples = 0;
    bool bLoggedCooldownIsolation = false;

    // 帧时间 / GC（Multi 汇总时打印）
    TArray<float> FrameDeltas;
    int32 GcCount = 0;
    double GcTotalMs = 0.0;
    double GcStartWallSeconds = 0.0;
    FDelegateHandle PreGcHandle;
    FDelegateHandle PostGcHandle;
    bool bFinished = false;

    // Reuse
    bool bReuseDestroyed = false;
    bool bReuseRespawned = false;
    FString OldPawnName;
    int32 OldCastCount = 0;
    int32 OldRejectCount = 0;
    FString OldCooldownText;
    FVector ReuseLocation = FVector::ZeroVector;
    bool bStaleCooldownAtRespawn = false;
    bool bStarted = false;

    FTimerHandle StateTimerHandle;
    FTimerHandle EndTimerHandle;
    FTimerHandle ActionTimerHandle;
    FTimerHandle RespawnTimerHandle;
};
