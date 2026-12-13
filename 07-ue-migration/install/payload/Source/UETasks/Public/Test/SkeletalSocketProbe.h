#pragma once

#include "CoreMinimal.h"
#include "GameFramework/Actor.h"
#include "SkeletalSocketProbe.generated.h"

/**
 * 骨骼 Socket 跟随验证探针（v1.9.0）。
 *
 * 验证目标：**骨骼网格上的 Socket 随骨骼动画逐帧跟随**。
 *   1. 加载真实骨骼网格 /Game/Archer/SK_Archer（94 骨骼，Archer Animation Pack 导入）；
 *   2. 该网格上有 Socket WeaponSocket（挂在 hand_r 骨骼上，导入后由编辑器工具创建）；
 *   3. 在骨骼网格组件的 Socket 上挂一个静态网格道具；
 *   4. 播放真实动画 /Game/Archer/AS_Combo_02（Combo_Attack_02_All，24fps / 256 帧 / 10.667s）；
 *   5. 在动画期间多个时间点采样道具世界坐标与 GetSocketTransform 的期望坐标。
 * 断言：道具坐标随动画位移 > 1cm；误差 < 1e-3 cm。
 *
 * 触发方式：`-game -nullrhi ... -realsocketprobe`（AUTTestGameMode 会 spawn 本探针）。
 */
UCLASS()
class UETASKS_API ASkeletalPropActor : public AActor
{
    GENERATED_BODY()

public:
    ASkeletalPropActor();

    UPROPERTY(VisibleAnywhere, Category = "SkeletalSocketProbe")
    class UStaticMeshComponent* MeshComp;
};

UCLASS()
class UETASKS_API ASkeletalSocketProbe : public AActor
{
    GENERATED_BODY()

public:
    ASkeletalSocketProbe();

    virtual void BeginPlay() override;

    /** 骨骼网格资产路径 */
    UPROPERTY(EditAnywhere, Category = "SkeletalSocketProbe")
    FString SkeletalMeshPath = TEXT("/Game/Archer/SK_Archer.SK_Archer");

    /** 动画资产路径（真实播放） */
    UPROPERTY(EditAnywhere, Category = "SkeletalSocketProbe")
    FString AnimSequencePath = TEXT("/Game/Archer/AS_Combo_02.AS_Combo_02");

    /** 道具静态网格路径（复用测试立方体） */
    UPROPERTY(EditAnywhere, Category = "SkeletalSocketProbe")
    FString PropMeshPath = TEXT("/Game/AI/SM_TestCube.SM_TestCube");

    /** 要验证的骨骼 Socket 名 */
    UPROPERTY(EditAnywhere, Category = "SkeletalSocketProbe")
    FName SocketName = TEXT("WeaponSocket");

    /** Socket 所在骨骼名（只用于日志/校验） */
    UPROPERTY(EditAnywhere, Category = "SkeletalSocketProbe")
    FName BoneName = TEXT("hand_r");

    /** 采样间隔（秒） */
    UPROPERTY(EditAnywhere, Category = "SkeletalSocketProbe")
    float SampleInterval = 0.5f;

    /** 采样次数 */
    UPROPERTY(EditAnywhere, Category = "SkeletalSocketProbe")
    int32 SampleCount = 10;

    /** 首次采样延迟（秒）：等第一帧动画 pose 出来 */
    UPROPERTY(EditAnywhere, Category = "SkeletalSocketProbe")
    float FirstSampleDelay = 0.2f;

    /** 结束并断言的时间（秒） */
    UPROPERTY(EditAnywhere, Category = "SkeletalSocketProbe")
    float FinishDelay = 6.0f;

private:
    void DoSample();
    void Finish();

    FVector GetExpectedSocketWorld() const;
    FVector GetPropWorld() const;

    UPROPERTY(Transient)
    class USkeletalMeshComponent* SkelMesh = nullptr;

    UPROPERTY(Transient)
    ASkeletalPropActor* Prop = nullptr;

    TArray<FVector> PropLocations;
    TArray<FVector> SocketLocations;
    TArray<float> ErrorsCm;

    float StartTime = -1.f;
    float MaxErrorCm = -1.f;
    float MaxDisplacementCm = -1.f;
    float FirstPropDistToSocketCm = -1.f;
    bool bAttached = false;
    bool bAnimPlayed = false;
    bool bFinished = false;

    FTimerHandle SampleTimerHandle;
    FTimerHandle FinishTimerHandle;
};
