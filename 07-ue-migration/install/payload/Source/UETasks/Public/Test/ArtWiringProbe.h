#pragma once

#include "CoreMinimal.h"
#include "GameFramework/Actor.h"
#include "Art/ArtWiring.h"
#include "ArtWiringProbe.generated.h"

/**
 * 运行期美术接线探针（-game 下跑，对应 Unity 侧 WiringProbe.cs）。
 *
 * 覆盖验收要求中的两件事：
 *  1. 挂点 = Socket：加载 /Game/AI/SM_TestCube（带 Sock_Prop Socket，相对 0,0,100 / 0,0,45），
 *     把 Prop 立方体 AttachToComponent(SnapToTarget) 挂到该 Socket，旋转父组件两次，
 *     断言子物体世界坐标与 GetSocketTransform 一致（误差 < 1e-3 cm）且确实发生位移。
 *  2. 可见性时序：spawn 时 SetActorHiddenInGame(true)，就绪后 ApplyVisibility 只显现一次；
 *     逐帧统计「就绪前可见帧数」「显现次数」「二次 Apply 是否被拒」「显现后隐藏帧数」。
 *
 * 触发：TestGameMode 收到 -artprobe 命令行参数时 spawn 本探针。
 */
class UStaticMeshComponent;

UCLASS()
class UETASKS_API AArtSocketParent : public AActor
{
	GENERATED_BODY()

public:
	AArtSocketParent();
	virtual void BeginPlay() override;

	UStaticMeshComponent* GetCubeMesh() const { return CubeMesh; }
	bool HasLoadedMesh() const { return bMeshLoaded; }

private:
	UPROPERTY(VisibleAnywhere, Category = "ArtWiring")
	TObjectPtr<USceneComponent> SceneRoot = nullptr;

	UPROPERTY(VisibleAnywhere, Category = "ArtWiring")
	TObjectPtr<UStaticMeshComponent> CubeMesh = nullptr;

	bool bMeshLoaded = false;
};

UCLASS()
class UETASKS_API AArtSocketProp : public AActor
{
	GENERATED_BODY()

public:
	AArtSocketProp();
	virtual void BeginPlay() override;

	/** 把自身根组件挂到 Parent 的指定 Socket（SnapToTarget）。返回是否挂载成功。 */
	bool AttachPropToSocket(USceneComponent* Parent, FName SocketName);

	UStaticMeshComponent* GetCubeMesh() const { return CubeMesh; }
	bool HasLoadedMesh() const { return bMeshLoaded; }

private:
	UPROPERTY(VisibleAnywhere, Category = "ArtWiring")
	TObjectPtr<UStaticMeshComponent> CubeMesh = nullptr;

	bool bMeshLoaded = false;
};

UCLASS()
class UETASKS_API AArtVisibilityProbe : public AActor
{
	GENERATED_BODY()

public:
	AArtVisibilityProbe();
	virtual void BeginPlay() override;
	virtual void Tick(float DeltaSeconds) override;

	/** 资源就绪：调用可见性门，只应显现一次。 */
	void DeclareReady();

	/** 就绪后再试一次 Apply：应被门拒绝（只显现一次）。 */
	void TrySecondApply();

	/** 可见性门状态（对应 Unity VisibilityState）。 */
	FArtVisibilityState GateState;

	/** 统计：就绪前可见帧数（必须 = 0）。 */
	int32 VisibleFramesBeforeReady = 0;
	/** 统计：显现成功后又被隐藏的帧数（必须 = 0）。 */
	int32 HiddenFramesAfterShow = 0;
	/** 统计：显现成功次数（必须 = 1）。 */
	int32 ShowApplyCount = 0;
	/** 统计：二次 Apply 被接受的次数（必须 = 0）。 */
	int32 SecondApplyAccepted = 0;
	/** 总帧数（信息用）。 */
	int32 TotalFrames = 0;

	bool bOriginalVisible = false;
	bool bReady = false;
	bool bFinished = false;

private:
	UPROPERTY(VisibleAnywhere, Category = "ArtWiring")
	TObjectPtr<UStaticMeshComponent> CubeMesh = nullptr;
};

UCLASS()
class UETASKS_API AArtWiringProbe : public AActor
{
	GENERATED_BODY()

public:
	AArtWiringProbe();
	virtual void BeginPlay() override;

	// ---- Socket 跟随时间线 ----
	void StepSocketSnapCheck();   // t=0.10：吸附后初始误差
	void StepRotatePitch90();     // t=0.20：父组件绕俯仰 +90（Socket 位移 ~141cm）
	void StepCheckFollow1();      // t=0.30：验证跟随 + 位移
	void StepRotatePitch180();    // t=0.40：父组件再转（累计俯仰 180）
	void StepCheckFollow2();      // t=0.50：二次验证跟随
	// ---- 可见性时序 ----
	void StepDeclareReady();      // t=0.60：就绪 → ApplyVisibility（只显现一次）
	void StepSecondApply();       // t=0.85：二次 Apply（应被拒）
	// ---- 收尾 ----
	void StepFinish();            // t=1.50：汇总 PASS/FAIL 并退出

private:
	FVector GetExpectedSocketWorld() const;
	float GetFollowErrorCm() const;

	UPROPERTY()
	TObjectPtr<AArtSocketParent> Parent = nullptr;

	UPROPERTY()
	TObjectPtr<AArtSocketProp> Prop = nullptr;

	UPROPERTY()
	TObjectPtr<AArtVisibilityProbe> Visibility = nullptr;

	// Socket 检查结果
	float ErrorSnapCm = -1.0f;
	float ErrorFollow1Cm = -1.0f;
	float ErrorFollow2Cm = -1.0f;
	float Displacement1Cm = -1.0f;
	float Displacement2Cm = -1.0f;
	FVector PropLocationBefore1 = FVector::ZeroVector;
	FVector PropLocationBefore2 = FVector::ZeroVector;

	FTimerHandle TSnap, TRotate1, TCheck1, TRotate2, TCheck2, TReady, TSecondApply, TFinish;
};
