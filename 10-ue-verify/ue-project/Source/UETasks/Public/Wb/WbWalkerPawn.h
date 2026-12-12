#pragma once

#include "CoreMinimal.h"
#include "GameFramework/Pawn.h"
#include "GameFramework/MovementComponent.h"
#include "Components/CapsuleComponent.h"
#include "WbWalkerPawn.generated.h"

/**
 * 最小移动组件：把 UMovementComponent 的受保护 sweep/slide 暴露出来，
 * 让走访角色能像 Unity CharacterController.Move 一样按固定步长推胶囊
 * （位移+重力 → SafeMoveUpdatedComponent → 命中后 SlideAlongSurface）。
 */
UCLASS()
class UETASKS_API UWbWalkerMovement : public UMovementComponent
{
	GENERATED_BODY()

public:
	bool Step(const FVector& Delta, FHitResult& OutHit)
	{
		if (!UpdatedComponent)
		{
			return false;
		}
		return SafeMoveUpdatedComponent(Delta, UpdatedComponent->GetComponentQuat(), /*bSweep=*/true, OutHit);
	}

	/** 沿法线滑动并自行推进（SlideAlongSurface 内部会 SafeMoveUpdatedComponent，返回已应用比例）。 */
	float Slide(const FVector& Delta, float Time, const FVector& Normal, FHitResult& Hit)
	{
		return SlideAlongSurface(Delta, Time, Normal, Hit, /*bHandleImpact=*/true);
	}
};

/** 走访路点（图纸坐标，毫米；UE 世界 = /10 cm，X→X、Z→Y）。 */
USTRUCT()
struct FWbWaypoint
{
	GENERATED_BODY()

	FString Name;
	float X = 0.f;
	float Z = 0.f;
	int32 Kind = 0; // 0=路径点 1=门洞中心 2=房间代表点 3=返程终点
};

/**
 * UE 版走访角色：对应 Unity 侧 WbWalkthrough.cs 的 CharacterController（r=0.30 / h=1.80）。
 * 固定步长 0.02s 手动推胶囊（与 Unity 完全一致的步进语义，帧率无关，可整场跑完再退出）：
 *   - 每步：重力 -9.8m/s²；落地时 VelZ=-2m/s 保持贴地；位移 = dir*1.2*dt + VelZ*dt；
 *   - 命中后沿法线滑动（SlideAlongSurface），等价于 CharacterController.Move；
 *   - 卡住检测（0.5s 窗口内位移 < 3cm）触发左右横移微调，超过 10 次判该腿失败；
 *   - 路线与 Unity RUN A / RUN B / 实墙自检完全一致；全程无传送；
 *   - 结束写 walkthrough.log + walkthrough.json 并请求退出引擎。
 */
UCLASS()
class UETASKS_API AWbWalkerPawn : public APawn
{
	GENERATED_BODY()

public:
	AWbWalkerPawn();

	virtual void BeginPlay() override;
	virtual void Tick(float DeltaSeconds) override;

	UPROPERTY(VisibleAnywhere)
	UCapsuleComponent* Capsule;

	UPROPERTY(VisibleAnywhere)
	UWbWalkerMovement* MoveComp;

	FString OutDir;

	static const float Speed;       // 120 cm/s
	static const float ArriveTol;   // 12 cm
	static const float RoomTol;     // 100 cm
	static const float ProgressWin; // 0.5 s
	static const float ProgressMin; // 3 cm
	static const float StepDt;      // 0.02 s

private:
	struct FGate
	{
		const TCHAR* Name;
		bool bAxisX; // 墙沿 X：沿墙坐标取 X
		float Width; // mm
	};
	static const FGate Gates[];

	struct FStuckEvent
	{
		int32 No = 0;
		FString Phase;
		FString Wp;
		FVector Pos;
		FString Blocker;
		FString Verdict;
		float T = 0.f;
	};

	struct FRoomHit
	{
		FString Name;
		bool bReached = false;
		float Err = 0.f;
		float T = 0.f;
		int32 Nudges = 0;
	};

	TArray<FWbWaypoint> RouteA;
	TArray<FWbWaypoint> RouteB;
	TArray<FRoomHit> Rooms;
	TArray<FStuckEvent> Events;
	TArray<FVector> Path;      // UE 世界坐标（cm，Z 无意义）
	TArray<float> PathT;
	TArray<int32> PathPhase;

	bool bFinished = false;
	bool bStarted = false;
	int32 DebugSteps = 0;   // 首 20 步调试日志
	int32 Phase = 0;        // 0=tour A, 1=tour B, 2=selftest
	int32 WpIndex = 1;      // 当前目标路点（0 是起点）
	int32 StuckCount = 0;
	int32 NudgeTotal = 0;
	float SimT = 0.f;
	float LegStartT = 0.f;
	float Deadline = 0.f;
	float LastT = 0.f;
	FVector LastPos;
	int32 NudgeInLeg = 0;
	bool bNudging = false;
	float NudgeUntil = 0.f;
	int32 NudgeSide = 1;
	FVector NudgePerp;
	bool bGrounded = false;
	float VelZ = 0.f;
	float PathLen = 0.f;
	FString Log;
	FVector SelftestTarget;
	FVector SelftestStartPos;
	float SelftestStartT = 0.f;

	const FWbWaypoint& Target() const { return Phase == 0 ? RouteA[WpIndex] : RouteB[WpIndex]; }
	TArray<FWbWaypoint>& Route() { return Phase == 0 ? RouteA : RouteB; }

	void BuildRoutes();
	FVector WorldOf(const FWbWaypoint& Wp) const;   // cm
	static FVector Flat(const FVector& V);
	const FGate* FindGate(const FString& Name) const;
	void StepOnce();                                // 固定 0.02s 一步
	void MoveStep(const FVector& Dir);              // 物理推进（重力+滑动）
	void Arrive(bool bOk);
	void Stuck(const FString& Wp, const FVector& Dir);
	FStuckEvent Diagnose(const FWbWaypoint& Wp, const FVector& Dir) const;
	bool CapsuleBlocked(const FVector& Dir, float Dist, FString& OutBlocker) const;
	void Finish();
	void WriteLogs();
};
