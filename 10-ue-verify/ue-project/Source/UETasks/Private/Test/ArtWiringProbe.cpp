#include "Test/ArtWiringProbe.h"

#include "Art/ArtWiring.h"
#include "Components/StaticMeshComponent.h"
#include "Engine/StaticMesh.h"
#include "Engine/World.h"
#include "Misc/App.h"
#include "TimerManager.h"

namespace
{
	const FString TestCubeAssetPath = TEXT("/Game/AI/SM_TestCube.SM_TestCube");
	const FName PropSocketName = TEXT("Sock_Prop");
	/** 挂点跟随误差阈值（cm）。UE 单位是 cm，1e-3 cm 即 0.01 mm。 */
	constexpr float FollowToleranceCm = 1e-3f;

	FString FormatLoc(const FVector& V)
	{
		return FString::Printf(TEXT("(%.6f,%.6f,%.6f)"), V.X, V.Y, V.Z);
	}

	UStaticMesh* LoadTestCube()
	{
		UStaticMesh* Mesh = LoadObject<UStaticMesh>(nullptr, *TestCubeAssetPath);
		if (!Mesh)
		{
			UE_LOG(LogTemp, Error, TEXT("[ARTPROBE] 加载测试网格失败：%s（先跑 ue_validate.py --ensure-test-cube）"),
				*TestCubeAssetPath);
		}
		return Mesh;
	}
}

// ---------------------------------------------------------------- 父：带 Socket 的静态网格

AArtSocketParent::AArtSocketParent()
{
	PrimaryActorTick.bCanEverTick = false;
	SceneRoot = CreateDefaultSubobject<USceneComponent>(TEXT("SceneRoot"));
	SetRootComponent(SceneRoot);
	CubeMesh = CreateDefaultSubobject<UStaticMeshComponent>(TEXT("CubeMesh"));
	CubeMesh->SetupAttachment(SceneRoot);
}

void AArtSocketParent::BeginPlay()
{
	Super::BeginPlay();
	if (UStaticMesh* Mesh = LoadTestCube())
	{
		CubeMesh->SetStaticMesh(Mesh);
		bMeshLoaded = true;
		if (UStaticMeshSocket* Socket = Mesh->FindSocket(PropSocketName))
		{
			UE_LOG(LogTemp, Log,
				TEXT("[ARTPROBE] SOCKET parent mesh=%s sockets=[%s] socket_rel_loc=%s socket_rel_rot=%s"),
				*Mesh->GetName(), *FString::JoinBy(UArtWiringLibrary::ListSockets(CubeMesh), TEXT(","), [](FName N){ return N.ToString(); }),
				*FormatLoc(Socket->RelativeLocation), *Socket->RelativeRotation.ToString());
		}
		else
		{
			UE_LOG(LogTemp, Error, TEXT("[ARTPROBE] SOCKET 网格上没有 Socket %s"), *PropSocketName.ToString());
		}
	}
}

// ---------------------------------------------------------------- 子：挂到 Socket 的道具

AArtSocketProp::AArtSocketProp()
{
	PrimaryActorTick.bCanEverTick = false;
	CubeMesh = CreateDefaultSubobject<UStaticMeshComponent>(TEXT("CubeMesh"));
	SetRootComponent(CubeMesh);
}

void AArtSocketProp::BeginPlay()
{
	Super::BeginPlay();
	if (UStaticMesh* Mesh = LoadTestCube())
	{
		CubeMesh->SetStaticMesh(Mesh);
		bMeshLoaded = true;
	}
}

bool AArtSocketProp::AttachPropToSocket(USceneComponent* Parent, FName SocketName)
{
	const bool bAttached = UArtWiringLibrary::AttachToSocket(CubeMesh, Parent, SocketName);
	UE_LOG(LogTemp, Log, TEXT("[ARTPROBE] SOCKET attach prop=%s -> parent=%s socket=%s attached=%d"),
		*GetName(), Parent ? *Parent->GetName() : TEXT("null"), *SocketName.ToString(), bAttached ? 1 : 0);
	return bAttached;
}

// ---------------------------------------------------------------- 可见性时序探针

AArtVisibilityProbe::AArtVisibilityProbe()
{
	PrimaryActorTick.bCanEverTick = true;
	CubeMesh = CreateDefaultSubobject<UStaticMeshComponent>(TEXT("CubeMesh"));
	SetRootComponent(CubeMesh);
}

void AArtVisibilityProbe::BeginPlay()
{
	Super::BeginPlay();
	if (UStaticMesh* Mesh = LoadTestCube())
	{
		CubeMesh->SetStaticMesh(Mesh);
	}
}

void AArtVisibilityProbe::Tick(float DeltaSeconds)
{
	Super::Tick(DeltaSeconds);
	if (bFinished)
	{
		return;
	}
	TotalFrames++;
	if (!bReady)
	{
		// 就绪前：任何一帧可见都算「首帧闪现」证据
		if (!IsHidden())
		{
			VisibleFramesBeforeReady++;
		}
	}
	else if (IsHidden())
	{
		// 显现之后又被隐藏：不该发生
		HiddenFramesAfterShow++;
	}
}

void AArtVisibilityProbe::DeclareReady()
{
	// 可见性门：spawn 时已 CaptureAndHide；就绪后只应显现一次
	const bool bApplied = UArtWiringLibrary::ApplyVisibility(GateState, this, bOriginalVisible);
	bReady = true;
	if (bApplied)
	{
		ShowApplyCount++;
	}
	UE_LOG(LogTemp, Log,
		TEXT("[ARTPROBE] VISIBILITY ready t=%.2f apply=%d state_applied=%d is_hidden=%d frames_before_ready=%d original_visible=%d"),
		GetWorld() ? GetWorld()->GetTimeSeconds() : -1.f,
		bApplied ? 1 : 0, GateState.bApplied ? 1 : 0, IsHidden() ? 1 : 0,
		VisibleFramesBeforeReady, bOriginalVisible ? 1 : 0);
}

void AArtVisibilityProbe::TrySecondApply()
{
	// 门已打开过一次：这次必须被拒（只显现一次）
	const bool bApplied = UArtWiringLibrary::ApplyVisibility(GateState, this, bOriginalVisible);
	if (bApplied)
	{
		SecondApplyAccepted++;
	}
	UE_LOG(LogTemp, Log,
		TEXT("[ARTPROBE] VISIBILITY second_apply t=%.2f accepted=%d (期望 0：门只放行一次显现)"),
		GetWorld() ? GetWorld()->GetTimeSeconds() : -1.f, bApplied ? 1 : 0);
}

// ---------------------------------------------------------------- 总调度

AArtWiringProbe::AArtWiringProbe()
{
	PrimaryActorTick.bCanEverTick = false;
}

FVector AArtWiringProbe::GetExpectedSocketWorld() const
{
	if (!Parent || !Parent->GetCubeMesh())
	{
		return FVector::ZeroVector;
	}
	return Parent->GetCubeMesh()->GetSocketTransform(PropSocketName, ERelativeTransformSpace::RTS_World).GetLocation();
}

float AArtWiringProbe::GetFollowErrorCm() const
{
	if (!Prop || !Prop->GetCubeMesh())
	{
		return -1.0f;
	}
	return static_cast<float>(FVector::Dist(Prop->GetCubeMesh()->GetComponentLocation(), GetExpectedSocketWorld()));
}

void AArtWiringProbe::BeginPlay()
{
	Super::BeginPlay();

	UWorld* World = GetWorld();
	if (!World)
	{
		UE_LOG(LogTemp, Error, TEXT("[ARTPROBE] no world"));
		FGenericPlatformMisc::RequestExit(false);
		return;
	}

	const FVector SpawnLocation(0.0f, 600.0f, 0.0f);
	FActorSpawnParameters Params;
	Params.SpawnCollisionHandlingOverride = ESpawnActorCollisionHandlingMethod::AlwaysSpawn;

	Parent = World->SpawnActor<AArtSocketParent>(AArtSocketParent::StaticClass(), SpawnLocation, FRotator::ZeroRotator, Params);
	Prop = World->SpawnActor<AArtSocketProp>(AArtSocketProp::StaticClass(), SpawnLocation, FRotator::ZeroRotator, Params);
	Visibility = World->SpawnActor<AArtVisibilityProbe>(AArtVisibilityProbe::StaticClass(), SpawnLocation, FRotator::ZeroRotator, Params);

	if (!Parent || !Prop || !Visibility)
	{
		UE_LOG(LogTemp, Error, TEXT("[ARTPROBE] spawn failed"));
		FGenericPlatformMisc::RequestExit(false);
		return;
	}

	// ---- 可见性时序第 0 步：spawn 即隐藏（对应 Unity VisibilityGate.CaptureAndHide）----
	Visibility->bOriginalVisible = UArtWiringLibrary::CaptureAndHide(Visibility);
	UE_LOG(LogTemp, Log, TEXT("[ARTPROBE] VISIBILITY spawn_hidden t=%.2f hidden=%d original_visible=%d"),
		World->GetTimeSeconds(), Visibility->IsHidden() ? 1 : 0, Visibility->bOriginalVisible ? 1 : 0);

	// ---- 挂点：把 Prop 挂到父组件 Socket ----
	const bool bAttached = Prop->AttachPropToSocket(Parent->GetCubeMesh(), PropSocketName);
	if (!bAttached)
	{
		UE_LOG(LogTemp, Error, TEXT("[ARTPROBE] SOCKET attach failed"));
	}

	World->GetTimerManager().SetTimer(TSnap, this, &AArtWiringProbe::StepSocketSnapCheck, 0.10f, false);
	World->GetTimerManager().SetTimer(TRotate1, this, &AArtWiringProbe::StepRotatePitch90, 0.20f, false);
	World->GetTimerManager().SetTimer(TCheck1, this, &AArtWiringProbe::StepCheckFollow1, 0.30f, false);
	World->GetTimerManager().SetTimer(TRotate2, this, &AArtWiringProbe::StepRotatePitch180, 0.40f, false);
	World->GetTimerManager().SetTimer(TCheck2, this, &AArtWiringProbe::StepCheckFollow2, 0.50f, false);
	World->GetTimerManager().SetTimer(TReady, this, &AArtWiringProbe::StepDeclareReady, 0.60f, false);
	World->GetTimerManager().SetTimer(TSecondApply, this, &AArtWiringProbe::StepSecondApply, 0.85f, false);
	World->GetTimerManager().SetTimer(TFinish, this, &AArtWiringProbe::StepFinish, 1.50f, false);
}

void AArtWiringProbe::StepSocketSnapCheck()
{
	ErrorSnapCm = GetFollowErrorCm();
	const FVector Actual = Prop && Prop->GetCubeMesh() ? Prop->GetCubeMesh()->GetComponentLocation() : FVector::ZeroVector;
	UE_LOG(LogTemp, Log, TEXT("[ARTPROBE] SOCKET snap_check actual=%s expected=%s error_cm=%.6f"),
		*FormatLoc(Actual), *FormatLoc(GetExpectedSocketWorld()), ErrorSnapCm);
}

void AArtWiringProbe::StepRotatePitch90()
{
	// 旋转父组件（绕俯仰 +90）：Socket 从局部 (0,0,100) 转到 (100,0,0)，世界位置应位移 ~141cm
	PropLocationBefore1 = Prop && Prop->GetCubeMesh() ? Prop->GetCubeMesh()->GetComponentLocation() : FVector::ZeroVector;
	if (Parent && Parent->GetCubeMesh())
	{
		Parent->GetCubeMesh()->SetWorldRotation(FRotator(90.0f, 0.0f, 0.0f));
	}
	UE_LOG(LogTemp, Log, TEXT("[ARTPROBE] SOCKET rotate1 pitch=90 parent_rot=%s prop_before=%s"),
		Parent && Parent->GetCubeMesh() ? *Parent->GetCubeMesh()->GetComponentRotation().ToString() : TEXT("null"),
		*FormatLoc(PropLocationBefore1));
}

void AArtWiringProbe::StepCheckFollow1()
{
	ErrorFollow1Cm = GetFollowErrorCm();
	const FVector Actual = Prop && Prop->GetCubeMesh() ? Prop->GetCubeMesh()->GetComponentLocation() : FVector::ZeroVector;
	Displacement1Cm = static_cast<float>(FVector::Dist(Actual, PropLocationBefore1));
	UE_LOG(LogTemp, Log, TEXT("[ARTPROBE] SOCKET follow1 actual=%s expected=%s error_cm=%.6f displacement_cm=%.3f"),
		*FormatLoc(Actual), *FormatLoc(GetExpectedSocketWorld()), ErrorFollow1Cm, Displacement1Cm);
}

void AArtWiringProbe::StepRotatePitch180()
{
	PropLocationBefore2 = Prop && Prop->GetCubeMesh() ? Prop->GetCubeMesh()->GetComponentLocation() : FVector::ZeroVector;
	if (Parent && Parent->GetCubeMesh())
	{
		Parent->GetCubeMesh()->SetWorldRotation(FRotator(180.0f, 0.0f, 0.0f));
	}
	UE_LOG(LogTemp, Log, TEXT("[ARTPROBE] SOCKET rotate2 pitch=180 parent_rot=%s prop_before=%s"),
		Parent && Parent->GetCubeMesh() ? *Parent->GetCubeMesh()->GetComponentRotation().ToString() : TEXT("null"),
		*FormatLoc(PropLocationBefore2));
}

void AArtWiringProbe::StepCheckFollow2()
{
	ErrorFollow2Cm = GetFollowErrorCm();
	const FVector Actual = Prop && Prop->GetCubeMesh() ? Prop->GetCubeMesh()->GetComponentLocation() : FVector::ZeroVector;
	Displacement2Cm = static_cast<float>(FVector::Dist(Actual, PropLocationBefore2));
	UE_LOG(LogTemp, Log, TEXT("[ARTPROBE] SOCKET follow2 actual=%s expected=%s error_cm=%.6f displacement_cm=%.3f"),
		*FormatLoc(Actual), *FormatLoc(GetExpectedSocketWorld()), ErrorFollow2Cm, Displacement2Cm);
}

void AArtWiringProbe::StepDeclareReady()
{
	if (Visibility)
	{
		Visibility->DeclareReady();
	}
}

void AArtWiringProbe::StepSecondApply()
{
	if (Visibility)
	{
		Visibility->TrySecondApply();
	}
}

void AArtWiringProbe::StepFinish()
{
	const bool bSnapOk = ErrorSnapCm >= 0.0f && ErrorSnapCm < FollowToleranceCm;
	const bool bFollow1Ok = ErrorFollow1Cm >= 0.0f && ErrorFollow1Cm < FollowToleranceCm && Displacement1Cm > 100.0f;
	const bool bFollow2Ok = ErrorFollow2Cm >= 0.0f && ErrorFollow2Cm < FollowToleranceCm && Displacement2Cm > 100.0f;
	const bool bSocketPass = bSnapOk && bFollow1Ok && bFollow2Ok;

	const bool bVisibilityPass = Visibility
		&& Visibility->VisibleFramesBeforeReady == 0
		&& Visibility->ShowApplyCount == 1
		&& Visibility->SecondApplyAccepted == 0
		&& Visibility->HiddenFramesAfterShow == 0;

	if (Visibility)
	{
		UE_LOG(LogTemp, Log,
			TEXT("[ARTPROBE] VISIBILITY RESULT frames_total=%d visible_before_ready=%d show_applies=%d second_apply_accepted=%d hidden_after_show=%d PASS=%d"),
			Visibility->TotalFrames, Visibility->VisibleFramesBeforeReady, Visibility->ShowApplyCount,
			Visibility->SecondApplyAccepted, Visibility->HiddenFramesAfterShow, bVisibilityPass ? 1 : 0);
	}

	UE_LOG(LogTemp, Log,
		TEXT("[ARTPROBE] SOCKET RESULT snap_error_cm=%.6f follow1_error_cm=%.6f follow2_error_cm=%.6f disp1_cm=%.3f disp2_cm=%.3f tolerance_cm=%.4f PASS=%d"),
		ErrorSnapCm, ErrorFollow1Cm, ErrorFollow2Cm, Displacement1Cm, Displacement2Cm, FollowToleranceCm, bSocketPass ? 1 : 0);

	UE_LOG(LogTemp, Log, TEXT("[ARTPROBE] DONE socket_pass=%d visibility_pass=%d all_pass=%d"),
		bSocketPass ? 1 : 0, bVisibilityPass ? 1 : 0, (bSocketPass && bVisibilityPass) ? 1 : 0);

	if (Visibility)
	{
		Visibility->bFinished = true;
	}
	FGenericPlatformMisc::RequestExit(false);
}
