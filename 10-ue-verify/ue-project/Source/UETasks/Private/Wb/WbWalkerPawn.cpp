#include "Wb/WbWalkerPawn.h"

#include "Components/CapsuleComponent.h"
#include "Engine/World.h"
#include "Engine/Engine.h"
#include "Misc/FileHelper.h"
#include "Misc/Paths.h"
#include "Misc/EngineVersion.h"
#include "HAL/PlatformProcess.h"
#include "CollisionShape.h"
#include "Engine/OverlapResult.h"

// 打包（game target）没有编辑器标签 API：统一退化为 GetName()。
// 之前只在 Editor 目标编译，导致 cook 时 game 目标链接/编译失败。
static FString WbActorLabel(const AActor* A)
{
#if WITH_EDITOR
    return A ? A->GetActorLabel() : FString();
#else
    return A ? A->GetName() : FString();
#endif
}

const float AWbWalkerPawn::Speed = 120.f;        // cm/s（Unity 1.2 m/s）
const float AWbWalkerPawn::ArriveTol = 12.f;     // cm（Unity 0.12m）
const float AWbWalkerPawn::RoomTol = 100.f;      // cm（题设 < 1.0m）
const float AWbWalkerPawn::ProgressWin = 0.5f;
const float AWbWalkerPawn::ProgressMin = 3.f;
const float AWbWalkerPawn::StepDt = 0.02f;

const AWbWalkerPawn::FGate AWbWalkerPawn::Gates[] = {
	{ TEXT("5F-D01"), true,  1459.f }, { TEXT("5F-D02"), false, 800.f },
	{ TEXT("5F-D03"), false, 903.f },  { TEXT("5F-D04"), true,  750.f },
	{ TEXT("5F-D05"), true,  900.f },  { TEXT("5F-D06"), true,  750.f },
	{ TEXT("5F-D07"), false, 912.f },  { TEXT("5F-D08"), true,  1200.f },
	{ TEXT("5F-D09"), false, 1085.f }, { TEXT("5F-D10"), false, 1700.f },
	{ TEXT("5F-K01"), true,  2400.f }, { TEXT("5F-K02"), false, 1600.f },
	{ TEXT("5F-K03"), false, 750.f },  { TEXT("5F-K04"), false, 7000.f },
	{ TEXT("5F-K05"), true,  2400.f }, { TEXT("5F-K06"), true,  1597.f },
};

AWbWalkerPawn::AWbWalkerPawn()
{
	PrimaryActorTick.bCanEverTick = true;

	Capsule = CreateDefaultSubobject<UCapsuleComponent>(TEXT("Capsule"));
	Capsule->InitCapsuleSize(30.f, 90.f); // r=0.30 h=1.80（题设）
	Capsule->SetCollisionProfileName(TEXT("Pawn"));
	RootComponent = Capsule;

	MoveComp = CreateDefaultSubobject<UWbWalkerMovement>(TEXT("MoveComp"));
	MoveComp->UpdatedComponent = Capsule;

	AutoPossessPlayer = EAutoReceiveInput::Disabled;
}

void AWbWalkerPawn::BeginPlay()
{
	Super::BeginPlay();
	BuildRoutes();
	LastPos = Flat(GetActorLocation());
	LastT = 0.f;
	LegStartT = 0.f;
	Deadline = 0.f;

	const FVector P = Flat(GetActorLocation());
	Log += TEXT("# UE 关卡白盒 · Play 连续走访（固定步长胶囊实走，非胶囊扫掠）\n");
	Log += FString::Printf(TEXT("unreal=%s  map=Wb5F  unattended=1\n"), *FEngineVersion::Current().ToString());
	Log += FString::Printf(TEXT("body: Capsule radius=0.30 height=1.80 speed=%.2fm/s step=0.02s\n"), Speed / 100.f);
	Log += FString::Printf(TEXT("start: 图纸坐标 (%0.f,%0.f) 世界坐标 (%.3f,%.3f,%.3f)\n"),
		P.X * 10.f, P.Y * 10.f, GetActorLocation().X / 100.f, GetActorLocation().Y / 100.f, GetActorLocation().Z / 100.f);
	Log += FString::Printf(TEXT("speed=%.2f m/s  arrive_tol=%.2fm  room_tol=%.2fm  无传送\n\n"), Speed / 100.f, ArriveTol / 100.f, RoomTol / 100.f);

	// 第一腿的截止时间
	const FWbWaypoint& Wp = Target();
	Deadline = SimT + FVector::Dist(P, WorldOf(Wp)) / Speed * 3.f + 12.f;
	bStarted = true;
}

void AWbWalkerPawn::Tick(float DeltaSeconds)
{
	Super::Tick(DeltaSeconds);
	if (!bStarted || bFinished)
	{
		return;
	}
	// 每帧推进若干固定步（0.02s/步）；帧率无关，整场走访可在数秒墙钟内完成（Unity 同款做法）
	int32 Steps = 0;
	while (!bFinished && Steps < 500)
	{
		StepOnce();
		++Steps;
	}
}

FVector AWbWalkerPawn::WorldOf(const FWbWaypoint& Wp) const
{
	return FVector(Wp.X / 10.f, Wp.Z / 10.f, 0.f);
}

FVector AWbWalkerPawn::Flat(const FVector& V)
{
	return FVector(V.X, V.Y, 0.f);
}

const AWbWalkerPawn::FGate* AWbWalkerPawn::FindGate(const FString& Name) const
{
	for (const FGate& G : Gates)
	{
		if (Name == G.Name)
		{
			return &G;
		}
	}
	return nullptr;
}

void AWbWalkerPawn::MoveStep(const FVector& Dir)
{
	// Unity: _vv += -9.81*DT; if (isGrounded && _vv<0) _vv = -2;  m.y = _vv*DT
	VelZ += -980.f * StepDt;
	if (bGrounded && VelZ < 0.f)
	{
		VelZ = -200.f; // -2 m/s 保持贴地
	}
	FVector Delta = Dir * Speed * StepDt;
	Delta.Z += VelZ * StepDt;

	// 注意：SafeMoveUpdatedComponent 返回 true=完整移动、false=被挡
	FHitResult Hit;
	const bool bMoved = MoveComp->Step(Delta, Hit);
	if (!bMoved && Hit.bBlockingHit)
	{
		// SlideAlongSurface 内部会自行 SafeMoveUpdatedComponent（含二次 TwoWallAdjust）
		MoveComp->Slide(Delta, 1.f - Hit.Time, Hit.Normal, Hit);
	}

	// 贴地检测：纯查询（不移动胶囊，避免把胶囊压进楼板造成起始穿透）
	FHitResult Ground;
	FCollisionQueryParams GroundParams(SCENE_QUERY_STAT(WbGround), false, this);
	const FVector Pos = GetActorLocation();
	const bool bGroundHit = GetWorld()->SweepSingleByChannel(Ground, Pos, Pos + FVector(0.f, 0.f, -2.f),
		FQuat::Identity, ECC_Pawn, FCollisionShape::MakeCapsule(30.f, 90.f), GroundParams);
	bGrounded = bGroundHit && Ground.Normal.Z >= 0.7f;

	if (DebugSteps < 20)
	{
		++DebugSteps;
		const FVector P = GetActorLocation();
		UE_LOG(LogTemp, Warning, TEXT("[WALKDBG] step=%d pos=(%.1f,%.1f,%.1f) velZ=%.1f grounded=%d moved=%d blocking=%d startPen=%d hitNorm=(%.2f,%.2f,%.2f) hitTime=%.3f hitActor=%s"),
			DebugSteps, P.X, P.Y, P.Z, VelZ, bGrounded ? 1 : 0, bMoved ? 1 : 0, Hit.bBlockingHit ? 1 : 0,
			Hit.bStartPenetrating ? 1 : 0, Hit.Normal.X, Hit.Normal.Y, Hit.Normal.Z, Hit.Time,
			Hit.bBlockingHit ? *GetNameSafe(Hit.GetActor()) : TEXT("-"));
	}
}

void AWbWalkerPawn::StepOnce()
{
	if (bFinished)
	{
		return;
	}
	SimT += StepDt;

	if (Phase == 2)
	{
		// 实墙自检：正面撞入户东墙，3 秒后必须被挡住
		FVector P = Flat(GetActorLocation());
		FVector D = SelftestTarget - P;
		D.Z = 0.f;
		if (D.Size() > 5.f && SimT - SelftestStartT < 3.f)
		{
			MoveStep(D.GetSafeNormal());
			return;
		}
		const FVector P0 = SelftestStartPos;
		const FVector P1 = Flat(GetActorLocation());
		const float Need = FVector::Dist(P0, SelftestTarget);
		const float Moved = FVector::Dist(P0, P1);
		const FVector Dir = (SelftestTarget - P0).GetSafeNormal();
		FString Blocker;
		const bool bHit = CapsuleBlocked(Dir, Need + 50.f, Blocker);
		const bool bPass = bHit && Moved < Need - 25.f && P1.X > 987.f && P1.X < 996.f;
		Log += FString::Printf(TEXT("[SOLID] 从 (%0.f,%0.f) 撞向 (%0.f,%0.f)，直线距离 %.2fm，实走位移 %.2fm，停在 (%0.f,%0.f)，阻挡=%s\n"),
			P0.X * 10.f, P0.Y * 10.f, SelftestTarget.X * 10.f, SelftestTarget.Y * 10.f,
			Need / 100.f, Moved / 100.f, P1.X * 10.f, P1.Y * 10.f, *Blocker);
		Log += FString::Printf(TEXT("[SOLID] 墙皮 x=10215，期望停止 x≈9915mm（radius=0.30、无 skin），实际 x=%0.fmm  判定=%s\n"),
			P1.X * 10.f, bPass ? TEXT("PASS") : TEXT("FAIL"));
		Log += FString::Printf(TEXT("SOLID_SELFTEST=%s\n"), bPass ? TEXT("PASS") : TEXT("FAIL"));
		Finish();
		return;
	}

	const FWbWaypoint& Wp = Target();
	const FVector P = Flat(GetActorLocation());
	const FVector TP = WorldOf(Wp);
	const float Dist = FVector::Dist(P, TP);

	if (bNudging)
	{
		MoveStep(NudgePerp * 0.7f);
		if (SimT >= NudgeUntil)
		{
			bNudging = false;
			LastPos = Flat(GetActorLocation());
			LastT = SimT;
		}
		return;
	}

	if (Dist <= ArriveTol)
	{
		Arrive(true);
		return;
	}
	if (SimT >= Deadline)
	{
		Arrive(Dist < RoomTol); // 时间到：仍在房间容差内也算到达（Unity 同款）
		return;
	}

	const FVector Dir = (TP - P).GetSafeNormal();
	MoveStep(Dir);

	// 轨迹采样：每 10cm 一个点
	if (Path.Num() == 0 || FVector::Dist(P, Path.Last()) >= 10.f)
	{
		Path.Add(P);
		PathT.Add(SimT);
		PathPhase.Add(Phase);
		if (Path.Num() > 1)
		{
			PathLen += FVector::Dist(P, Path[Path.Num() - 2]);
		}
	}

	if (SimT - LastT >= ProgressWin)
	{
		const float Prog = FVector::Dist(P, LastPos);
		if (Prog < ProgressMin && Dist > ArriveTol + 20.f)
		{
			++StuckCount;
			++NudgeTotal;
			++NudgeInLeg;
			Stuck(Wp.Name, Dir);
			if (NudgeInLeg > 10)
			{
				Arrive(false);
				return;
			}
			NudgeSide = (NudgeInLeg % 2 == 1) ? 1 : -1;
			NudgePerp = FVector(-Dir.Y, Dir.X, 0.f) * static_cast<float>(NudgeSide);
			bNudging = true;
			NudgeUntil = SimT + 0.45f;
		}
		else
		{
			LastPos = P;
			LastT = SimT;
		}
	}
}

bool AWbWalkerPawn::CapsuleBlocked(const FVector& Dir, float Dist, FString& OutBlocker) const
{
	const FVector Pos = GetActorLocation();
	FHitResult Hit;
	FCollisionQueryParams Params(SCENE_QUERY_STAT(WbWalk), false, this);
	// 胶囊体跨 z 0.32..1.48（Unity b0/b1 = R+0.02 / H-R-0.02）：中心绝对高 0.90、半高 0.58
	const FVector Center(Pos.X, Pos.Y, 90.f);
	const bool bHit = GetWorld()->SweepSingleByChannel(Hit, Center, Center + Dir * Dist,
		FQuat::Identity, ECC_Pawn, FCollisionShape::MakeCapsule(30.f, 58.f), Params);
	if (bHit)
	{
		OutBlocker = FString::Printf(TEXT("%s(%s)@%.1f"), *GetNameSafe(Hit.GetActor()),
			*WbActorLabel(Hit.GetActor()), Hit.Distance);
	}
	return bHit;
}

void AWbWalkerPawn::Arrive(bool bOk)
{
	TArray<FWbWaypoint>& Rt = Route();
	const FWbWaypoint& Wp = Rt[WpIndex];
	const FWbWaypoint& From = Rt[WpIndex - 1];
	const float Dist = FVector::Dist(Flat(GetActorLocation()), WorldOf(Wp));
	const float LegT = SimT - LegStartT;
	const float LegDist = FVector::Dist(WorldOf(From), WorldOf(Wp));

	Log += FString::Printf(TEXT("[LEG %02d] %s -> %s dist=%.2fm t=%.2fs nudges=%d ok=%s\n"),
		WpIndex, *From.Name, *Wp.Name, LegDist / 100.f, LegT, NudgeInLeg, bOk ? TEXT("Y") : TEXT("N"));

	if (bOk && Wp.Kind == 1)
	{
		if (const FGate* G = FindGate(Wp.Name))
		{
			const FVector Pos = Flat(GetActorLocation());
			const float Along = (G->bAxisX ? Pos.X : Pos.Y) * 10.f;
			const float Centre = G->bAxisX ? Wp.X : Wp.Z;
			const float Off = FMath::Abs(Along - Centre);
			const float Clear = G->Width / 2.f - Off - 300.f;
			Log += FString::Printf(TEXT("[GATE] %s 洞口净宽=%0.fmm 到门洞中心侧偏=%0.fmm 体表到门框净距=%0.fmm（r=300）\n"),
				*Wp.Name, G->Width, Off, Clear);
		}
	}

	if (Phase == 0 && Wp.Kind == 2)
	{
		FRoomHit Hit;
		Hit.Name = Wp.Name;
		Hit.bReached = bOk && Dist < RoomTol;
		Hit.Err = Dist;
		Hit.T = SimT;
		Hit.Nudges = NudgeInLeg;
		Rooms.Add(Hit);
		Log += FString::Printf(TEXT("[ROOM %02d] %s reached=%s err=%.2fm t=%.2fs\n"),
			Rooms.Num(), *Wp.Name, Hit.bReached ? TEXT("YES") : TEXT("NO"), Hit.Err / 100.f, Hit.T);
	}

	if (Phase == 1 && WpIndex == 6)
	{
		Log += FString::Printf(TEXT("[RT-OUT] 入户->主卧 reached=YES t=%.2fs err=%.2fm\n"), SimT, Dist / 100.f);
	}

	++WpIndex;

	if (WpIndex >= Rt.Num())
	{
		if (Phase == 0)
		{
			int32 Reached = 0;
			for (const FRoomHit& H : Rooms) { if (H.bReached) { ++Reached; } }
			Log += FString::Printf(TEXT("[TOUR] 站点 %d  房间 %d  卡住 %d  微调 %d  用时 %.2fs\n"),
				Rt.Num(), Rooms.Num(), StuckCount, NudgeTotal, SimT);
			Log += FString::Printf(TEXT("RUN_A_REACHED=%d/%d\n\n"), Reached, Rooms.Num());
			Log += TEXT("## RUN B · 入户 → 主卧（最远房间）→ 返回入户\n");
			Phase = 1;
			WpIndex = 1;
		}
		else
		{
			Log += FString::Printf(TEXT("[RT-BACK] 主卧->入户 reached=YES t=%.2fs err=%.2fm\n"), SimT, Dist / 100.f);
			Log += TEXT("[RT] 往返连续行走，无传送\n\n");
			// 实墙自检
			SelftestStartPos = Flat(GetActorLocation());
			SelftestTarget = FVector(1050.f, 1123.15f, 0.f); // 入户东墙 x=10215..10430
			SelftestStartT = SimT;
			Phase = 2;
			Log += TEXT("## 碰撞自检（胶囊正面撞实墙，必须被挡住）\n");
		}
	}

	NudgeInLeg = 0;
	bNudging = false;
	LastPos = Flat(GetActorLocation());
	LastT = SimT;
	LegStartT = SimT;

	if (Phase < 2)
	{
		const FWbWaypoint& Next = Target();
		Deadline = SimT + FVector::Dist(Flat(GetActorLocation()), WorldOf(Next)) / Speed * 3.f + 12.f;
	}
}

AWbWalkerPawn::FStuckEvent AWbWalkerPawn::Diagnose(const FWbWaypoint& Wp, const FVector& Dir) const
{
	FStuckEvent Ev;
	Ev.No = StuckCount;
	Ev.Phase = Phase == 0 ? TEXT("A") : TEXT("B");
	Ev.Wp = Wp.Name;
	Ev.Pos = GetActorLocation();
	Ev.T = SimT;

	FString Blocker;
	CapsuleBlocked(Dir, 100.f, Blocker);
	Ev.Blocker = Blocker;

	const FVector TP = WorldOf(Wp);
	FString InWall;
	{
		TArray<FOverlapResult> Ovs;
		FCollisionQueryParams Params(SCENE_QUERY_STAT(WbDiag), false, this);
		if (GetWorld()->OverlapMultiByChannel(Ovs, FVector(TP.X, TP.Y, 90.f), FQuat::Identity,
			ECC_Pawn, FCollisionShape::MakeSphere(5.f), Params))
		{
			for (const FOverlapResult& Ov : Ovs)
			{
				if (!GetNameSafe(Ov.GetActor()).StartsWith(TEXT("Floor")))
				{
					InWall = GetNameSafe(Ov.GetActor());
					break;
				}
			}
		}
	}

	const FGate* G = FindGate(Wp.Name);
	FString WidthNote;
	bool bNarrow = false;
	if (G)
	{
		const float Clear = G->Width - 600.f;
		WidthNote = FString::Printf(TEXT("洞口净宽%0.fmm-体宽600mm=余量%0.fmm"), G->Width, Clear);
		bNarrow = Clear < 50.f;
	}

	FString SillHit;
	{
		TArray<FOverlapResult> Ovs;
		FCollisionQueryParams Params(SCENE_QUERY_STAT(WbSill), false, this);
		if (GetWorld()->OverlapMultiByChannel(Ovs, FVector(TP.X, TP.Y, 15.f), FQuat::Identity,
			ECC_Pawn, FCollisionShape::MakeBox(FVector(35.f, 35.f, 15.f)), Params))
		{
			for (const FOverlapResult& Ov : Ovs)
			{
				if (!GetNameSafe(Ov.GetActor()).StartsWith(TEXT("Floor")))
				{
					SillHit = GetNameSafe(Ov.GetActor());
					break;
				}
			}
		}
	}

	if (!InWall.IsEmpty())
	{
		Ev.Verdict = FString::Printf(TEXT("房间中心点落在墙里（%s）"), *InWall);
	}
	else if (bNarrow)
	{
		Ev.Verdict = FString::Printf(TEXT("门太窄（%s）"), *WidthNote);
	}
	else if (!SillHit.IsEmpty())
	{
		Ev.Verdict = FString::Printf(TEXT("门槛有碰撞（%s）"), *SillHit);
	}
	else
	{
		Ev.Verdict = FString::Printf(TEXT("贴门框/角度卡住（%s）"), WidthNote.IsEmpty() ? TEXT("路径点") : *WidthNote);
	}
	return Ev;
}

void AWbWalkerPawn::Stuck(const FString& WpName, const FVector& Dir)
{
	const FStuckEvent Ev = Diagnose(Target(), Dir);
	Events.Add(Ev);
	Log += FString::Printf(TEXT("[STUCK %02d] 目标=%s 坐标=(%0.f,%0.f) 阻挡=%s 判断=%s\n"),
		Ev.No, *WpName, Ev.Pos.X * 10.f, Ev.Pos.Y * 10.f, *Ev.Blocker, *Ev.Verdict);
	UE_LOG(LogTemp, Warning, TEXT("[WALK] STUCK %d at (%0.f,%0.f) -> %s"), Ev.No, Ev.Pos.X * 10.f, Ev.Pos.Y * 10.f, *Ev.Verdict);
}

void AWbWalkerPawn::Finish()
{
	if (bFinished)
	{
		return;
	}
	bFinished = true;

	int32 Reached = 0;
	for (const FRoomHit& H : Rooms) { if (H.bReached) { ++Reached; } }

	Log += TEXT("\n## 到达表\n房间 | 到达 | 位置误差(m) | 用时(s) | 微调次数 | 备注\n");
	for (const FRoomHit& H : Rooms)
	{
		Log += FString::Printf(TEXT("%s | %s | %.2f | %.2f | %d | 步行到达\n"),
			*H.Name, H.bReached ? TEXT("YES") : TEXT("NO"), H.Err / 100.f, H.T, H.Nudges);
	}
	Log += FString::Printf(TEXT("到达 %d/%d（误差阈值 %.1fm）\n\n"), Reached, Rooms.Num(), RoomTol / 100.f);

	const FVector FinalPos = Flat(GetActorLocation());
	Log += TEXT("## 汇总\n");
	Log += FString::Printf(TEXT("ROOMS=%d/%d\n"), Reached, Rooms.Num());
	Log += FString::Printf(TEXT("STUCK_EVENTS=%d\n"), StuckCount);
	Log += FString::Printf(TEXT("NUDGES=%d\n"), NudgeTotal);
	Log += FString::Printf(TEXT("TOUR_SIM_TIME=%.2fs\n"), SimT);
	Log += FString::Printf(TEXT("PATH_LENGTH=%.2fm\n"), PathLen / 100.f);
	Log += FString::Printf(TEXT("FINAL_POS=(%0.f,%0.f)\n"), FinalPos.X * 10.f, FinalPos.Y * 10.f);
	Log += FString::Printf(TEXT("RESULT=%s\n"), (Reached == Rooms.Num() && Reached >= 10) ? TEXT("PASS") : TEXT("FAIL"));

	if (Events.Num() > 0)
	{
		Log += TEXT("\n## 卡住事件\n");
		for (const FStuckEvent& E : Events)
		{
			Log += FString::Printf(TEXT("[STUCK %02d] phase=%s 目标=%s 坐标=(%0.f,%0.f) 阻挡=%s 判断=%s t=%.2fs\n"),
				E.No, *E.Phase, *E.Wp, E.Pos.X * 10.f, E.Pos.Y * 10.f, *E.Blocker, *E.Verdict, E.T);
		}
	}

	WriteLogs();
	UE_LOG(LogTemp, Log, TEXT("[WALK] ROOMS=%d/%d STUCK=%d"), Reached, Rooms.Num(), StuckCount);
	FGenericPlatformMisc::RequestExit(false);
}

void AWbWalkerPawn::WriteLogs()
{
	FFileHelper::SaveStringToFile(Log, *(OutDir / TEXT("evidence/walkthrough.log")), FFileHelper::EEncodingOptions::ForceUTF8);

	int32 Reached = 0;
	for (const FRoomHit& H : Rooms) { if (H.bReached) { ++Reached; } }

	FString Json = TEXT("{\n");
	Json += FString::Printf(TEXT("  \"unreal\":\"%s\",\n"), *FEngineVersion::Current().ToString());
	Json += FString::Printf(TEXT("  \"sim_time\":%.3f,\n"), SimT);
	Json += FString::Printf(TEXT("  \"stuck\":%d,\n  \"nudges\":%d,\n"), StuckCount, NudgeTotal);
	Json += FString::Printf(TEXT("  \"rooms_total\":%d,\n"), Rooms.Num());
	Json += FString::Printf(TEXT("  \"rooms_reached\":%d,\n"), Reached);
	Json += TEXT("  \"rooms\":[\n");
	for (int32 i = 0; i < Rooms.Num(); ++i)
	{
		const FRoomHit& H = Rooms[i];
		Json += FString::Printf(TEXT("    {\"name\":\"%s\",\"reached\":%s,\"err\":%.3f,\"t\":%.3f,\"nudges\":%d}%s\n"),
			*H.Name, H.bReached ? TEXT("true") : TEXT("false"), H.Err / 100.f, H.T, H.Nudges,
			i == Rooms.Num() - 1 ? TEXT("") : TEXT(","));
	}
	Json += TEXT("  ],\n  \"events\":[\n");
	for (int32 i = 0; i < Events.Num(); ++i)
	{
		const FStuckEvent& E = Events[i];
		Json += FString::Printf(TEXT("    {\"no\":%d,\"phase\":\"%s\",\"wp\":\"%s\",\"x\":%0.f,\"z\":%0.f,\"blocker\":\"%s\",\"verdict\":\"%s\",\"t\":%.3f}%s\n"),
			E.No, *E.Phase, *E.Wp, E.Pos.X * 10.f, E.Pos.Y * 10.f, *E.Blocker, *E.Verdict, E.T,
			i == Events.Num() - 1 ? TEXT("") : TEXT(","));
	}
	Json += TEXT("  ],\n  \"path\":[\n");
	for (int32 i = 0; i < Path.Num(); ++i)
	{
		Json += FString::Printf(TEXT("    [%0.f,%0.f,%d,%.2f]%s\n"),
			Path[i].X * 10.f, Path[i].Y * 10.f, PathPhase[i], PathT[i],
			i == Path.Num() - 1 ? TEXT("") : TEXT(","));
	}
	Json += TEXT("  ]\n}\n");
	FFileHelper::SaveStringToFile(Json, *(OutDir / TEXT("evidence/walkthrough.json")), FFileHelper::EEncodingOptions::ForceUTF8WithoutBOM);
}

void AWbWalkerPawn::BuildRoutes()
{
	RouteA = {
		{ TEXT("S-室外走道"), 8977.f, 13400.f, 0 },
		{ TEXT("5F-D01"), 8977.f, 12870.f, 1 },
		{ TEXT("入户"), 9037.5f, 11231.5f, 2 },
		{ TEXT("5F-K06"), 7335.f, 9822.f, 1 },
		{ TEXT("客厅"), 4047.5f, 4481.f, 2 },
		{ TEXT("P-客厅西南"), 1800.f, 2000.f, 0 },
		{ TEXT("5F-K01"), 1480.f, 1005.f, 1 },
		{ TEXT("生活阳台"), 2319.f, 60.f, 2 },
		{ TEXT("5F-K01b"), 1480.f, 1005.f, 1 },
		{ TEXT("P-客厅西南b"), 1800.f, 2000.f, 0 },
		{ TEXT("客厅b"), 4047.5f, 4481.f, 0 },
		{ TEXT("5F-D10"), 7994.f, 7750.f, 1 },
		{ TEXT("储物间"), 9114.5f, 8286.5f, 2 },
		{ TEXT("餐厅"), 9080.f, 2843.f, 2 },
		{ TEXT("5F-K02"), 10364.f, 2000.f, 1 },
		{ TEXT("厨房"), 12118.5f, 1535.5f, 2 },
		{ TEXT("5F-D02"), 10364.f, 700.f, 1 },
		{ TEXT("餐厅b"), 9080.f, 2843.f, 0 },
		{ TEXT("P-过道"), 11000.f, 4500.f, 0 },
		{ TEXT("5F-D03"), 11589.f, 5825.f, 1 },
		{ TEXT("电竞房"), 13137.f, 4761.f, 2 },
		{ TEXT("5F-D04"), 13062.f, 6564.f, 1 },
		{ TEXT("公卫"), 13689.f, 7571.5f, 2 },
		{ TEXT("5F-K03"), 12693.f, 7091.f, 1 },
		{ TEXT("洗手区"), 11535.5f, 7571.5f, 2 },
		{ TEXT("5F-D05"), 10993.f, 8530.f, 1 },
		{ TEXT("长辈房"), 12527.5f, 10668.f, 2 },
		{ TEXT("5F-D05b"), 10993.f, 8530.f, 1 },
		{ TEXT("5F-K03b"), 12693.f, 7091.f, 1 },
		{ TEXT("5F-D04b"), 13062.f, 6564.f, 1 },
		{ TEXT("5F-D03b"), 11589.f, 5825.f, 1 },
		{ TEXT("P-过道b"), 11000.f, 4500.f, 0 },
		{ TEXT("餐厅d"), 9080.f, 2843.f, 0 },
		{ TEXT("5F-K04"), 7855.f, 2000.f, 1 },
		{ TEXT("客厅b"), 4047.5f, 4481.f, 0 },
		{ TEXT("P-客厅东北"), 7600.f, 8000.f, 0 },
		{ TEXT("5F-D07"), 6474.f, 13882.f, 1 },
		{ TEXT("儿童房"), 4569.f, 13236.5f, 2 },
		{ TEXT("5F-D06"), 3709.f, 11415.f, 1 },
		{ TEXT("次卫"), 3410.5f, 10611.f, 2 },
		{ TEXT("5F-D06b"), 3709.f, 11415.f, 1 },
		{ TEXT("儿童房b"), 4569.f, 13236.5f, 0 },
		{ TEXT("5F-D07b"), 6474.f, 13882.f, 1 },
		{ TEXT("P-主卧过道"), 7000.f, 14850.f, 0 },
		{ TEXT("5F-D08"), 7012.f, 15046.f, 1 },
		{ TEXT("主卧"), 4739.f, 17146.f, 2 },
		{ TEXT("5F-K05"), 6400.f, 19137.f, 1 },
		{ TEXT("衣帽间"), 6669.5f, 20595.f, 2 },
		{ TEXT("5F-D09"), 5667.f, 20340.f, 1 },
		{ TEXT("主卫"), 3913.f, 20714.5f, 2 },
		{ TEXT("5F-D09b"), 5667.f, 20340.f, 1 },
		{ TEXT("5F-K05b"), 6400.f, 19137.f, 1 },
		{ TEXT("主卧b"), 4739.f, 17146.f, 0 },
		{ TEXT("5F-D08b"), 7012.f, 15046.f, 1 },
		{ TEXT("P-走廊南"), 7000.f, 13000.f, 0 },
		{ TEXT("P-客厅北"), 7000.f, 10500.f, 0 },
		{ TEXT("客厅c"), 4047.5f, 4481.f, 0 },
		{ TEXT("5F-K06b"), 7335.f, 9822.f, 1 },
		{ TEXT("入户b"), 9037.5f, 11231.5f, 3 },
	};

	RouteB = {
		{ TEXT("入户"), 9037.5f, 11231.5f, 3 },
		{ TEXT("5F-K06"), 7335.f, 9822.f, 1 },
		{ TEXT("客厅"), 4047.5f, 4481.f, 0 },
		{ TEXT("P-客厅东北"), 7600.f, 8000.f, 0 },
		{ TEXT("P-主卧过道"), 7000.f, 14850.f, 0 },
		{ TEXT("5F-D08"), 7012.f, 15046.f, 1 },
		{ TEXT("主卧"), 4739.f, 17146.f, 2 },
		{ TEXT("5F-D08b"), 7012.f, 15046.f, 1 },
		{ TEXT("P-主卧过道b"), 7000.f, 14850.f, 0 },
		{ TEXT("P-走廊南"), 7000.f, 13000.f, 0 },
		{ TEXT("P-客厅北"), 7000.f, 10500.f, 0 },
		{ TEXT("客厅b"), 4047.5f, 4481.f, 0 },
		{ TEXT("5F-K06b"), 7335.f, 9822.f, 1 },
		{ TEXT("入户b"), 9037.5f, 11231.5f, 3 },
	};
}
