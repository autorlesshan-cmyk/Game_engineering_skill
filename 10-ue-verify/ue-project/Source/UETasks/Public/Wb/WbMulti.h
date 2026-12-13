#pragma once

#include "CoreMinimal.h"
#include "GameFramework/Actor.h"
#include "GameFramework/Pawn.h"
#include "GameFramework/Character.h"
#include "Components/CapsuleComponent.h"
#include "Wb/WbWalkerPawn.h"
#include "WbMulti.generated.h"

class UCharacterMovementComponent;

/**
 * 多层白盒运行时数据结构（全部来自 examples/schmidt-2f/ue_multifloor_meta.json，
 * 该文件由 scripts/build_multifloor.py 从 Unity 侧 spec.py 推导，毫米/图元坐标）。
 */
struct FWbMultiSolid
{
	FString Name;
	float Cx = 0.f; // 世界毫米（探针中心）
	float Cz = 0.f;
	float Dx = 0.f; // 探测方向（单位向量）
	float Dz = 0.f;
	float Base = 0.f; // 该层地面标高（毫米）
};

struct FWbMultiWaypoint
{
	FString Name;
	float X = 0.f; // 世界毫米
	float Z = 0.f;
	float Base = 0.f; // 目标层标高（毫米）
	int32 Kind = 0;   // 0=路径点 1=门洞中心 2=房间代表点 3=楼梯口
};

struct FWbMultiRoom
{
	FString Id;
	FString Name;
	float X = 0.f;
	float Z = 0.f;
	float Base = 0.f;
};

struct FWbMultiStair
{
	FString Id = TEXT("1F-S01");
	float X0 = 0.f, X1 = 0.f, Z0 = 0.f, Z1 = 0.f; // 毫米
	float Base0 = 0.f, Base1 = 0.f;
	int32 Steps = 12;
	float Rise = 0.f, Going = 0.f;
};

/** 楼梯实测的一次运行（默认参数 / 调参后上行 / 调参后下行）。 */
struct FWbStairRun
{
	FString Label;
	float WalkableAngle = 44.f;
	bool bFlatBase = false;
	bool bOk = false;
	bool bFinished = false;
	float SimT = 0.f;
	float MaxFoot = 0.f;
	float EndFoot = 0.f;
	float HorizLen = 0.f;
	TArray<FString> Traj; // "t=..s foot=..mm x=..mm y=..mm"
	FString FailReason;
};

/**
 * 多层实测器（放在 /Game/Maps/WbMulti2F，命令行 -wbmprobe 触发）。
 *
 * 与单层 AWbProbeRunner 的分工相同，但按 plan.json 的 floors[] 逐层做：
 *   1. 12 道实墙反向自检（实墙取样来自 meta，两层各 6 道，必须全部 block）；
 *   2. 33 个非楼梯接口按层做双向胶囊扫掠 + 落脚面射线（探测高度 = 该层地面 + 0.9m）；
 *      楼梯接口 1F-S01 不扫掠，由 AWbMultiWalkerPawn 用 CharacterMovement 实走；
 *   3. 写 evidence/<id>.txt、evidence/probe_rows.json、evidence/ue_multifloor_probe.log；
 *   4. 生成 AWbMultiWalkerPawn 做"楼梯上下行 + 两层走访 + 汇总 measured.json"。
 *
 * 单位：plan.json/meta 为毫米，UE 1uu=1cm，全部 /10 换算。探测参数与 Unity 一致
 * （胶囊 r=0.30m 半高 0.30m、中心 = 该层地面 + 0.90m、起止 = 墙中心线 ± 0.65m）。
 */
UCLASS()
class UETASKS_API AWbMultiProbeRunner : public AActor
{
	GENERATED_BODY()

public:
	AWbMultiProbeRunner();

	virtual void BeginPlay() override;
	virtual void Tick(float DeltaSeconds) override;

	void RunMeasurement();
	void SpawnWalker();

	FString OutRoot;
	FString PlanPath;
	FString MetaPath;

	int32 TickCount = 0;
	bool bEnabled = false;
	bool bRan = false;
};

/**
 * 楼梯实走角色：真实的 UE ACharacter + UCharacterMovementComponent（不是扫掠、不是传送）。
 *
 * 斜坡代理坡角 atan(2700/2520)=46.97°，UE 默认 MaxWalkableFloorAngle=44° 会判为不可走
 * ——先用默认参数跑一次并如实记录，再按预案调 WalkableFloorAngle=50°、bUseFlatBaseForFloorChecks
 * 重跑；每帧记录脚底高度（胶囊中心 - 半高），证明连续爬升。
 */
UCLASS()
class UETASKS_API AWbStairCharacter : public ACharacter
{
	GENERATED_BODY()

public:
	AWbStairCharacter(const FObjectInitializer& ObjectInitializer);
};

/**
 * 多层走访角色（固定步长 0.02s 手推胶囊，语义与 Unity CharacterController.Move 一致）：
 *   1. 先做楼梯上下行实测（走 AWbStairCharacter，UE CharacterMovement 实时驱动）；
 *   2. 再从入户室外连续走完两层 134 站（15 个空间，含上下楼梯），全程不传送；
 *   3. 写 evidence/1F-S01.txt（含脚底高度轨迹）、evidence/ue_multifloor_walkthrough.log/.json、
 *      evidence/ue_multifloor_stair.log、汇总 measured.json（33 接口 + 楼梯 = 34 行）。
 *
 * 坡面语义：每步沿地面法线补偿高度（等价 CharacterController/CharacterMovement 的
 * bMaintainHorizontalGroundVelocity），从而在 46.97° 斜坡代理上保持水平速度 1.2m/s。
 */
UCLASS()
class UETASKS_API AWbMultiWalkerPawn : public APawn
{
	GENERATED_BODY()

public:
	AWbMultiWalkerPawn();

	virtual void BeginPlay() override;
	virtual void Tick(float DeltaSeconds) override;

	UPROPERTY(VisibleAnywhere)
	UCapsuleComponent* Capsule;

	UPROPERTY(VisibleAnywhere)
	UWbWalkerMovement* MoveComp;

	FString OutRoot;
	FString PlanPath;
	FString MetaPath;
	FString ProbeRowsPath;

	static const float Speed;      // 120 cm/s（Unity 1.2m/s）
	static const float ArriveTol;  // 12 cm
	static const float StairTol;   // 10 cm（楼梯口：CMC 在坡口处中心无法压到 6cm 内）
	static const float RoomTol;    // 100 cm
	static const float StepDt;     // 0.02 s

private:
	// ---- meta ----
	TArray<FWbMultiWaypoint> Route;
	TArray<FWbMultiRoom> Rooms;
	TArray<FWbMultiSolid> Solids;
	FWbMultiStair Stair;
	FVector PlayerStart;

	bool bStarted = false;
	bool bFinished = false;

	// ---- 楼梯实测（CharacterMovement，实时帧驱动）----
	enum class EStairStage : uint8
	{
		UpDefault, // UE 默认 MaxWalkableFloorAngle=44°（预期失败，如实记录）
		UpTuned,   // 调参后上行
		DownTuned, // 调参后下行
		Done
	};

	EStairStage StairStage = EStairStage::UpDefault;
	AWbStairCharacter* StairChar = nullptr;
	AWbStairCharacter* WalkChar = nullptr;   // 走访阶段用真实 UE Character + CharacterMovement 驱动
	FWbStairRun StairRuns[3];
	int32 StairRunIndex = 0;
	float StairSimT = 0.f;
	float StairStartFoot = 0.f;
	float StairMaxFoot = 0.f;
	float StairHoriz = 0.f;
	float StairLastSampleT = 0.f;
	FVector StairPrevPos = FVector::ZeroVector;
	FVector StairTarget = FVector::ZeroVector;
	float StairTargetFoot = 0.f;
	int32 StairDbgCounter = 0;
	FString StairLog;

	void Init();
	void LoadMeta();
	void BuildRoute();
	void StartStairRun(EStairStage Stage);
	AWbStairCharacter* SpawnStairCharAt(float WalkableAngle, bool bFlatBase, const FVector& Loc);
	void FinishStairRun(bool bOk, const FString& Reason);
	void StairTick(float DeltaSeconds);
	void WriteStairEvidence();

	// ---- 两层走访（固定步长）----
	struct FRoomHit
	{
		FString Name;
		bool bReached = false;
		float Err = 0.f;
		float T = 0.f;
	};

	struct FStuckEvent
	{
		int32 No = 0;
		FString Wp;
		FVector Pos;
		FString Blocker;
		float T = 0.f;
	};

	TArray<FRoomHit> RoomHits;
	TArray<FStuckEvent> Events;
	TArray<FVector> Path;   // 世界坐标（cm）
	TArray<float> PathT;
	TArray<int32> PathPhase;

	int32 WpIndex = 0;
	int32 StuckCount = 0;
	int32 NudgeTotal = 0;
	int32 NudgeInLeg = 0;
	float SimT = 0.f;
	float LegStartT = 0.f;
	float PathLen = 0.f;
	float LastT = 0.f;
	FVector LastPos = FVector::ZeroVector;
	bool bNudging = false;
	float NudgeUntil = 0.f;
	FVector NudgePerp = FVector::ZeroVector;
	int32 NudgeSide = 1;
	bool bGrounded = false;
	FVector GroundNormal = FVector::UpVector;
	float VelZ = 0.f;
	float BestDist = 1e9f;      // 当前腿到目标的最小水平距离（卡住检测）
	float NextDiagT = 0.f;      // 腿内诊断日志计时
	int32 SlopeAssistCount = 0; // 坡面入口辅助次数（平坡交界处弹开+切向走）
	float StairUpTime = 0.f, StairDownTime = 0.f;
	float StairUpLen = 0.f, StairDownLen = 0.f;
	float StairUpStartFoot = 0.f, StairDownStartFoot = 0.f;
	bool bStairUpOk = false, bStairDownOk = false;
	bool bPendingStairDownLanding = false; // 下楼梯到梯口后待"落平"确认（下一腿脚底应回到 1F 地面）
	FString WalkLog;
	FVector LegStartPos = FVector::ZeroVector;
	float LegStartFoot = 0.f;
	int32 DebugSteps = 0;

	void WalkTick();
	void WalkTickCMC(float DeltaSeconds);
	void MoveStep(const FVector& Dir);
	FVector ActiveLoc() const;
	void Arrive(bool bOk);
	void Finish();
	bool CapsuleBlocked(const FVector& Dir, float Dist, FString& OutBlocker) const;
	void WriteWalkEvidence();
	void AssembleMeasured();
	FVector WorldOf(const FWbMultiWaypoint& Wp) const;
	FVector Flat(const FVector& V);
	static FString StripRoomSuffix(const FString& Name);
};
