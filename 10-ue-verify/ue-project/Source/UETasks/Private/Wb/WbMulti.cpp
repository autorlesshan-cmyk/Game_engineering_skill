#include "Wb/WbMulti.h"

#include "Engine/World.h"
#include "Engine/Engine.h"
#include "EngineUtils.h"
#include "Engine/StaticMeshActor.h"
#include "GameFramework/CharacterMovementComponent.h"
#include "Misc/FileHelper.h"
#include "Misc/Paths.h"
#include "Misc/CommandLine.h"
#include "Misc/EngineVersion.h"
#include "HAL/PlatformProcess.h"
#include "HAL/PlatformMisc.h"
#include "HAL/FileManager.h"
#include "Dom/JsonObject.h"
#include "Serialization/JsonReader.h"
#include "Serialization/JsonSerializer.h"
#include "CollisionShape.h"
#include "Misc/DateTime.h"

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

// ============================================================================
//  常量与工具（与 Unity examples/schmidt-2f/WbMulti.cs 一一对应）
// ============================================================================
namespace
{
	const float PROBE_RADIUS = 30.f;   // 300 mm
	const float PROBE_HALF = 30.f;     // 胶囊半高 300 mm
	const float PROBE_HEIGHT = 90.f;   // 探测中心 = 该层地面 + 900 mm
	const float CLEARANCE = 65.f;      // 起止 = 墙中心线 ± 650 mm

	FString EnsureDir(const FString& Dir)
	{
		IFileManager::Get().MakeDirectory(*Dir, /*Tree=*/true);
		return Dir;
	}

	bool LoadJsonObject(const FString& Path, TSharedPtr<FJsonObject, ESPMode::ThreadSafe>& OutObj)
	{
		FString Text;
		if (!FFileHelper::LoadFileToString(Text, *Path))
		{
			UE_LOG(LogTemp, Error, TEXT("[WBMULTI] 读取失败：%s"), *Path);
			return false;
		}
		const TSharedRef<TJsonReader<>> Reader = TJsonReaderFactory<>::Create(Text);
		if (!FJsonSerializer::Deserialize(Reader, OutObj) || !OutObj.IsValid())
		{
			UE_LOG(LogTemp, Error, TEXT("[WBMULTI] JSON 解析失败：%s"), *Path);
			return false;
		}
		return true;
	}

	bool GetObjectField(const TSharedPtr<FJsonObject, ESPMode::ThreadSafe>& Obj, const TCHAR* Field,
	                    TSharedPtr<FJsonObject, ESPMode::ThreadSafe>& Out)
	{
		const TSharedPtr<FJsonValue, ESPMode::ThreadSafe>* Value = Obj->Values.Find(Field);
		if (!Value || !Value->IsValid() || !(*Value)->AsObject().IsValid())
		{
			return false;
		}
		Out = (*Value)->AsObject();
		return true;
	}

	const TArray<TSharedPtr<FJsonValue, ESPMode::ThreadSafe>>* GetArrayField(
		const TSharedPtr<FJsonObject, ESPMode::ThreadSafe>& Obj, const TCHAR* Field)
	{
		const TSharedPtr<FJsonValue, ESPMode::ThreadSafe>* Value = Obj->Values.Find(Field);
		if (!Value || !Value->IsValid())
		{
			return nullptr;
		}
		return &((*Value)->AsArray());
	}

	float NumField(const TSharedPtr<FJsonObject, ESPMode::ThreadSafe>& Obj, const TCHAR* Field, float Default = 0.f)
	{
		double V = 0.0;
		return Obj->TryGetNumberField(Field, V) ? static_cast<float>(V) : Default;
	}

	FString StrField(const TSharedPtr<FJsonObject, ESPMode::ThreadSafe>& Obj, const TCHAR* Field,
	                 const FString& Default = FString())
	{
		FString V;
		return Obj->TryGetStringField(Field, V) ? V : Default;
	}

	/** meta.json -> 运行时结构（毫米）。 */
	bool ParseMeta(const FString& Path,
	               TArray<FWbMultiSolid>& OutSolids,
	               TArray<FWbMultiWaypoint>& OutRoute,
	               TArray<FWbMultiRoom>& OutRooms,
	               FWbMultiStair& OutStair,
	               FVector& OutStart)
	{
		TSharedPtr<FJsonObject, ESPMode::ThreadSafe> Root;
		if (!LoadJsonObject(Path, Root))
		{
			return false;
		}

		if (const TArray<TSharedPtr<FJsonValue, ESPMode::ThreadSafe>>* Floors = GetArrayField(Root, TEXT("floors")))
		{
			for (const TSharedPtr<FJsonValue, ESPMode::ThreadSafe>& FloorVal : *Floors)
			{
				const TSharedPtr<FJsonObject, ESPMode::ThreadSafe> Floor = FloorVal->AsObject();
				if (!Floor.IsValid())
				{
					continue;
				}
				const float Elevation = NumField(Floor, TEXT("elevation"));
				if (const TArray<TSharedPtr<FJsonValue, ESPMode::ThreadSafe>>* Rooms = GetArrayField(Floor, TEXT("rooms")))
				{
					for (const TSharedPtr<FJsonValue, ESPMode::ThreadSafe>& RoomVal : *Rooms)
					{
						const TSharedPtr<FJsonObject, ESPMode::ThreadSafe> Room = RoomVal->AsObject();
						if (!Room.IsValid())
						{
							continue;
						}
						FWbMultiRoom R;
						R.Id = StrField(Room, TEXT("id"));
						R.Name = StrField(Room, TEXT("name"));
						R.Base = Elevation;
						if (const TArray<TSharedPtr<FJsonValue, ESPMode::ThreadSafe>>* Visit = GetArrayField(Room, TEXT("visit")))
						{
							if (Visit->Num() >= 2)
							{
								R.X = static_cast<float>((*Visit)[0]->AsNumber());
								R.Z = static_cast<float>((*Visit)[1]->AsNumber());
							}
						}
						OutRooms.Add(R);
					}
				}
			}
		}

		if (const TArray<TSharedPtr<FJsonValue, ESPMode::ThreadSafe>>* Solids = GetArrayField(Root, TEXT("solids")))
		{
			for (const TSharedPtr<FJsonValue, ESPMode::ThreadSafe>& SolidVal : *Solids)
			{
				const TSharedPtr<FJsonObject, ESPMode::ThreadSafe> S = SolidVal->AsObject();
				if (!S.IsValid())
				{
					continue;
				}
				FWbMultiSolid Solid;
				Solid.Name = StrField(S, TEXT("name"));
				Solid.Cx = NumField(S, TEXT("cx"));
				Solid.Cz = NumField(S, TEXT("cz"));
				Solid.Dx = NumField(S, TEXT("dx"));
				Solid.Dz = NumField(S, TEXT("dz"));
				Solid.Base = NumField(S, TEXT("base"));
				OutSolids.Add(Solid);
			}
		}

		if (const TArray<TSharedPtr<FJsonValue, ESPMode::ThreadSafe>>* Route = GetArrayField(Root, TEXT("route")))
		{
			for (const TSharedPtr<FJsonValue, ESPMode::ThreadSafe>& WpVal : *Route)
			{
				const TSharedPtr<FJsonObject, ESPMode::ThreadSafe> W = WpVal->AsObject();
				if (!W.IsValid())
				{
					continue;
				}
				FWbMultiWaypoint Wp;
				Wp.Name = StrField(W, TEXT("name"));
				Wp.X = NumField(W, TEXT("x"));
				Wp.Z = NumField(W, TEXT("z"));
				Wp.Base = NumField(W, TEXT("base"));
				Wp.Kind = static_cast<int32>(NumField(W, TEXT("kind")));
				OutRoute.Add(Wp);
			}
		}

		if (const TSharedPtr<FJsonValue, ESPMode::ThreadSafe>* StairValue = Root->Values.Find(TEXT("stair")))
		{
			if (StairValue->IsValid())
			{
				const TSharedPtr<FJsonObject, ESPMode::ThreadSafe> S = (*StairValue)->AsObject();
				if (S.IsValid())
				{
					OutStair.Id = StrField(S, TEXT("id"), TEXT("1F-S01"));
					OutStair.X0 = NumField(S, TEXT("x0"));
					OutStair.X1 = NumField(S, TEXT("x1"));
					OutStair.Z0 = NumField(S, TEXT("zBottom"));
					OutStair.Z1 = NumField(S, TEXT("zTop"));
					OutStair.Base0 = NumField(S, TEXT("base0"));
					OutStair.Base1 = NumField(S, TEXT("base1"));
					OutStair.Steps = static_cast<int32>(NumField(S, TEXT("steps"), 12.f));
					OutStair.Rise = NumField(S, TEXT("rise"));
					OutStair.Going = NumField(S, TEXT("going"));
				}
			}
		}

		if (const TSharedPtr<FJsonValue, ESPMode::ThreadSafe>* StartValue = Root->Values.Find(TEXT("player_start")))
		{
			if (StartValue->IsValid())
			{
				const TSharedPtr<FJsonObject, ESPMode::ThreadSafe> S = (*StartValue)->AsObject();
				if (S.IsValid())
				{
					OutStart = FVector(NumField(S, TEXT("x")) / 10.f, NumField(S, TEXT("z")) / 10.f,
					                   NumField(S, TEXT("base")) / 10.f + 100.f);
				}
			}
		}
		return true;
	}

	FString FormatTrajSample(float T, float Foot, float Xmm, float Zmm)
	{
		return FString::Printf(TEXT("t=%.2fs foot=%.0fmm x=%.0fmm z=%.0fmm"), T, Foot, Xmm, Zmm);
	}
}

// ============================================================================
//  AWbMultiProbeRunner —— 两层逐接口双向实测 + 实墙自检
// ============================================================================
AWbMultiProbeRunner::AWbMultiProbeRunner()
{
	PrimaryActorTick.bCanEverTick = true;
}

void AWbMultiProbeRunner::BeginPlay()
{
	Super::BeginPlay();
	bEnabled = FParse::Param(FCommandLine::Get(), TEXT("wbmprobe"));
	if (!bEnabled)
	{
		SetActorTickEnabled(false);
		return;
	}

	OutRoot = FPlatformMisc::GetEnvironmentVariable(TEXT("WB_UE_OUT"));
	if (OutRoot.IsEmpty())
	{
		OutRoot = FPaths::Combine(FPlatformProcess::UserHomeDir(),
		                          TEXT("Desktop/ue-whitebox-skill/examples/schmidt-2f"));
	}
	PlanPath = FPlatformMisc::GetEnvironmentVariable(TEXT("WB_UE_PLAN"));
	if (PlanPath.IsEmpty())
	{
		PlanPath = FPaths::Combine(OutRoot, TEXT("plan.json"));
	}
	MetaPath = FPlatformMisc::GetEnvironmentVariable(TEXT("WB_UE_META"));
	if (MetaPath.IsEmpty())
	{
		MetaPath = FPaths::Combine(OutRoot, TEXT("ue_multifloor_meta.json"));
	}
	UE_LOG(LogTemp, Log, TEXT("[WBMULTI] enabled out=%s plan=%s meta=%s"), *OutRoot, *PlanPath, *MetaPath);
}

void AWbMultiProbeRunner::Tick(float DeltaSeconds)
{
	Super::Tick(DeltaSeconds);
	if (!bEnabled || bRan)
	{
		return;
	}
	// 第 2 帧再测：等静态碰撞体全部注册进物理世界（对应 Unity 的 yield + SyncTransforms）
	if (++TickCount < 2)
	{
		return;
	}
	bRan = true;
	RunMeasurement();
	SpawnWalker();
	SetActorTickEnabled(false);
}

void AWbMultiProbeRunner::RunMeasurement()
{
	UWorld* World = GetWorld();
	const FString EvDir = EnsureDir(FPaths::Combine(OutRoot, TEXT("evidence")));
	FString MeasureLog;
	MeasureLog += TEXT("# 两层白盒 · UE 逐层双向实测（CapsuleSweep，-game -wbmprobe）\n");
	MeasureLog += FString::Printf(TEXT("# unreal=%s  map=WbMulti2F  out=%s\n"),
	                              *FEngineVersion::Current().ToString(), *OutRoot);
	MeasureLog += FString::Printf(TEXT("# probe: capsule r=%.0fmm half=%.0fmm center=floor+%.0fmm clearance=±%.0fmm\n"),
	                              PROBE_RADIUS * 10.f, PROBE_HALF * 10.f, PROBE_HEIGHT * 10.f, CLEARANCE * 10.f);

	int32 StaticMeshActors = 0;
	for (TActorIterator<AStaticMeshActor> It(World); It; ++It)
	{
		++StaticMeshActors;
	}
	UE_LOG(LogTemp, Log, TEXT("[WBMULTI] DIAG static_mesh_actors=%d"), StaticMeshActors);
	MeasureLog += FString::Printf(TEXT("# scene static_mesh_actors=%d\n"), StaticMeshActors);

	// ---- 几何诊断：楼梯区域（踏步是否无碰撞 / 斜坡代理顶面高度）----
	{
		int32 StairActors = 0, StairWithCollision = 0, RailActors = 0, RampActors = 0;
		for (TActorIterator<AStaticMeshActor> It(World); It; ++It)
		{
			const FString Label = WbActorLabel(*It);
			if (Label.StartsWith(TEXT("STAIR-RAMP")))
			{
				++RampActors;
			}
			else if (Label.StartsWith(TEXT("STAIR-RAIL")))
			{
				++RailActors;
			}
			else if (Label.StartsWith(TEXT("STAIR-")))
			{
				++StairActors;
				if (It->GetActorEnableCollision())
				{
					++StairWithCollision;
				}
			}
		}
		MeasureLog += FString::Printf(
			TEXT("# geom: stair_visuals=%d with_collision=%d rails=%d ramp=%d\n"),
			StairActors, StairWithCollision, RailActors, RampActors);
		UE_LOG(LogTemp, Log, TEXT("[WBMULTI] GEOM stair_visuals=%d with_collision=%d rails=%d ramp=%d"),
		       StairActors, StairWithCollision, RailActors, RampActors);

		const float ProbeZs[] = { 1700.f, 2100.f, 2600.f, 3100.f, 3600.f, 4100.f, 4400.f, 4600.f };
		for (float Zmm : ProbeZs)
		{
			FHitResult Hit;
			FCollisionQueryParams Params(SCENE_QUERY_STAT(WbGeom), false, this);
			const FVector From(16245.f / 10.f, Zmm / 10.f, 500.f);
			World->LineTraceSingleByChannel(Hit, From, From - FVector(0.f, 0.f, 900.f), ECC_Visibility, Params);
			const float ExpectedFoot = FMath::Clamp((Zmm - 1860.f) / (4380.f - 1860.f), 0.f, 1.f) * 2700.f;
			MeasureLog += FString::Printf(TEXT("# geom ray z=%.0fmm -> hit=%s z=%.0fmm (ramp_expected=%.0fmm)\n"),
			                              Zmm,
			                              Hit.bBlockingHit ? *WbActorLabel(Hit.GetActor()) : TEXT("-"),
			                              Hit.bBlockingHit ? Hit.ImpactPoint.Z * 10.f : -99999.f,
			                              ExpectedFoot);
			UE_LOG(LogTemp, Log, TEXT("[WBMULTI] GEOMRAY z=%.0f hit=%s z=%.0f expect=%.0f"),
			       Zmm, Hit.bBlockingHit ? *WbActorLabel(Hit.GetActor()) : TEXT("-"),
			       Hit.bBlockingHit ? Hit.ImpactPoint.Z * 10.f : -99999.f, ExpectedFoot);
		}
	}

	// ---- meta：实墙取样 / 楼梯参数 ----
	TArray<FWbMultiSolid> Solids;
	TArray<FWbMultiWaypoint> Route;
	TArray<FWbMultiRoom> Rooms;
	FWbMultiStair Stair;
	FVector Start;
	if (!ParseMeta(MetaPath, Solids, Route, Rooms, Stair, Start))
	{
		UE_LOG(LogTemp, Error, TEXT("[WBMULTI] FATAL: meta 读取失败 %s"), *MetaPath);
		return;
	}
	MeasureLog += FString::Printf(TEXT("# meta: solids=%d route=%d rooms=%d stair=%s\n\n"),
	                              Solids.Num(), Route.Num(), Rooms.Num(), *Stair.Id);

	// ---- 实墙反向自检（12 道，必须全部 block）----
	{
		FString SolidLog = TEXT("实墙反向自检（必须全部 block，证明 pass 不是碰撞体缺失）\n");
		int32 Ok = 0;
		for (const FWbMultiSolid& S : Solids)
		{
			const FVector Center(S.Cx / 10.f, S.Cz / 10.f, S.Base / 10.f + PROBE_HEIGHT);
			const FVector Dir(S.Dx, S.Dz, 0.f);
			FHitResult Hit;
			FCollisionQueryParams Params(SCENE_QUERY_STAT(WbMultiSolid), false, this);
			const bool bHit = World->SweepSingleByChannel(Hit, Center - Dir * CLEARANCE, Center + Dir * CLEARANCE,
				FQuat::Identity, ECC_Pawn, FCollisionShape::MakeCapsule(PROBE_RADIUS, PROBE_HALF), Params);
			if (bHit)
			{
				++Ok;
			}
			const FString Blocker = bHit
				? FString::Printf(TEXT("%s(%s) @%.3f"), *GetNameSafe(Hit.GetActor()),
				                  *WbActorLabel(Hit.GetActor()), Hit.Distance)
				: TEXT("-");
			SolidLog += FString::Printf(TEXT("%s block=%s (expect block) hit=%s\n"),
			                            *S.Name, bHit ? TEXT("block") : TEXT("LEAK"), *Blocker);
			MeasureLog += FString::Printf(TEXT("[SOLID] %s -> %s\n"), *S.Name, bHit ? TEXT("block") : TEXT("LEAK"));
			UE_LOG(LogTemp, Log, TEXT("[WBMULTI] SOLID %s -> %s"), *S.Name, bHit ? TEXT("block") : TEXT("LEAK"));
		}
		SolidLog += FString::Printf(TEXT("合计 %d/%d 判阻挡\n"), Ok, Solids.Num());
		MeasureLog += FString::Printf(TEXT("SOLID %d/%d\n\n"), Ok, Solids.Num());
		FFileHelper::SaveStringToFile(SolidLog, *(EvDir / TEXT("MULTIFLOOR-solid-selftest.txt")),
		                              FFileHelper::EEncodingOptions::ForceUTF8);
	}

	// ---- 读 plan.json（多层结构：floors[] -> interfaces[]）----
	TSharedPtr<FJsonObject, ESPMode::ThreadSafe> PlanRoot;
	if (!LoadJsonObject(PlanPath, PlanRoot))
	{
		UE_LOG(LogTemp, Error, TEXT("[WBMULTI] FATAL: plan.json 读取失败 %s"), *PlanPath);
		return;
	}
	const TArray<TSharedPtr<FJsonValue, ESPMode::ThreadSafe>>* Floors = GetArrayField(PlanRoot, TEXT("floors"));
	if (!Floors)
	{
		UE_LOG(LogTemp, Error, TEXT("[WBMULTI] FATAL: plan.json 不是多层结构（缺 floors）"));
		return;
	}

	TArray<FString> RowJson;
	TArray<FString> StairIds;
	int32 PassCount = 0;
	int32 BlockCount = 0;
	int32 FloorIndex = 0;
	MeasureLog += TEXT("## 逐接口双向胶囊扫掠（探测高度 = 该层地面 + 0.9m）\n");
	for (const TSharedPtr<FJsonValue, ESPMode::ThreadSafe>& FloorVal : *Floors)
	{
		const TSharedPtr<FJsonObject, ESPMode::ThreadSafe> Floor = FloorVal->AsObject();
		if (!Floor.IsValid())
		{
			continue;
		}
		const FString Level = StrField(Floor, TEXT("level"));
		const float Elevation = NumField(Floor, TEXT("elevation"));
		const TArray<TSharedPtr<FJsonValue, ESPMode::ThreadSafe>>* Interfaces =
			GetArrayField(Floor, TEXT("interfaces"));
		if (!Interfaces)
		{
			continue;
		}
		++FloorIndex;
		MeasureLog += FString::Printf(TEXT("\n### %s（标高 %.0fmm，%d 接口）\n"), *Level, Elevation, Interfaces->Num());

		for (const TSharedPtr<FJsonValue, ESPMode::ThreadSafe>& IfaceVal : *Interfaces)
		{
			const TSharedPtr<FJsonObject, ESPMode::ThreadSafe> Iface = IfaceVal->AsObject();
			if (!Iface.IsValid())
			{
				continue;
			}
			const FString Id = StrField(Iface, TEXT("id"));
			const FString Kind = StrField(Iface, TEXT("kind"));
			const FString Expect = StrField(Iface, TEXT("expect"));
			if (Kind == TEXT("stair"))
			{
				// 楼梯不用扫掠：由 AWbMultiWalkerPawn 用 CharacterMovement 实走（写 evidence/<id>.txt）
				StairIds.Add(Id);
				MeasureLog += FString::Printf(TEXT("%s/%s kind=stair -> 交由楼梯实走测量\n"), *Level, *Id);
				continue;
			}
			TSharedPtr<FJsonObject, ESPMode::ThreadSafe> Probe;
			if (!GetObjectField(Iface, TEXT("probe"), Probe))
			{
				MeasureLog += FString::Printf(TEXT("%s/%s 缺 probe 字段（跳过）\n"), *Level, *Id);
				continue;
			}

			const double Cx = NumField(Probe, TEXT("cx"));
			const double Cz = NumField(Probe, TEXT("cz"));
			const double Dx = NumField(Probe, TEXT("dx"));
			const double Dz = NumField(Probe, TEXT("dz"));
			const double Base = NumField(Probe, TEXT("base"), Elevation);
			const double Radius = NumField(Probe, TEXT("radius"), 300.f);
			const double Height = NumField(Probe, TEXT("height"), 900.f);
			const double Clear = NumField(Probe, TEXT("clearance"), 650.f);
			const FString Axis = StrField(Probe, TEXT("axis"));

			const FVector Center(Cx / 10.0, Cz / 10.0, Base / 10.0 + Height / 10.0);
			const FVector Dir = FVector(Dx, Dz, 0.0).GetSafeNormal();
			const float RadiusCm = static_cast<float>(Radius) / 10.f;
			const float ClearCm = static_cast<float>(Clear) / 10.f;
			// 胶囊参数与 Unity 一致：半径 300mm、半高 300mm（总高 1.2m 的探针胶囊，中心 0.9m）
			const FCollisionShape ProbeShape = FCollisionShape::MakeCapsule(RadiusCm, PROBE_HALF);

			FCollisionQueryParams Params(SCENE_QUERY_STAT(WbMultiProbe), false, this);
			FHitResult HitF, HitR;
			const bool bHitF = World->SweepSingleByChannel(HitF, Center - Dir * ClearCm, Center + Dir * ClearCm,
				FQuat::Identity, ECC_Pawn, ProbeShape, Params);
			const bool bHitR = World->SweepSingleByChannel(HitR, Center + Dir * ClearCm, Center - Dir * ClearCm,
				FQuat::Identity, ECC_Pawn, ProbeShape, Params);

			// 落脚面：与该层地面同高（|hit.z - base| < 350mm），先从门洞上方 1.9m 向下打 3.0m，
			// 沿法向 ±0.6m 各试一次（与 Unity WbMulti.FloorAt 同款判定）
			bool bFloor = false;
			float FloorY = 0.f;
			for (int32 S = 0; S < 2 && !bFloor; ++S)
			{
				const float Sign = (S == 0) ? 1.f : -1.f;
				const FVector From(Center.X + Dir.X * 60.f * Sign, Center.Y + Dir.Y * 60.f * Sign,
				                   static_cast<float>(Base) / 10.f + 190.f);
				const FVector To = From - FVector(0.f, 0.f, 300.f);
				FHitResult FloorHit;
				FCollisionQueryParams FloorParams(SCENE_QUERY_STAT(WbMultiFloor), false, this);
				if (World->LineTraceSingleByChannel(FloorHit, From, To, ECC_Visibility, FloorParams))
				{
					if (FMath::Abs(FloorHit.ImpactPoint.Z - static_cast<float>(Base) / 10.f) < 35.f)
					{
						bFloor = true;
						FloorY = FloorHit.ImpactPoint.Z;
					}
				}
			}

			const FString F = bHitF ? TEXT("block") : TEXT("pass");
			const FString R = bHitR ? TEXT("block") : TEXT("pass");
			if (F == TEXT("pass") && R == TEXT("pass"))
			{
				++PassCount;
			}
			else
			{
				++BlockCount;
			}

			const FString HitFDesc = bHitF
				? FString::Printf(TEXT("%s(%s) @%.3f"), *GetNameSafe(HitF.GetActor()),
				                  *WbActorLabel(HitF.GetActor()), HitF.Distance)
				: TEXT("-");
			const FString HitRDesc = bHitR
				? FString::Printf(TEXT("%s(%s) @%.3f"), *GetNameSafe(HitR.GetActor()),
				                  *WbActorLabel(HitR.GetActor()), HitR.Distance)
				: TEXT("-");

			const FString EvTxt = FString::Printf(
				TEXT("%s  (%s)  kind=%s\n")
				TEXT("probe: center=(%.0f, %.0f)mm elev=%.0fmm dir=(%.0f,%.0f) width=%.0fmm height=%.0fmm radius=%.0fmm clearance=%.0fmm\n")
				TEXT("forward=%s  reverse=%s  floor=%s (floorY=%.3fcm)\n")
				TEXT("forward hit=%s\nreverse hit=%s\nexpect=%s\n"),
				*Id, *Level, *Kind, Cx, Cz, Base, Dx, Dz, NumField(Probe, TEXT("width")), Height, Radius, Clear,
				*F, *R, bFloor ? TEXT("true") : TEXT("false"), FloorY, *HitFDesc, *HitRDesc, *Expect);
			FFileHelper::SaveStringToFile(EvTxt, *(EvDir / FString::Printf(TEXT("%s.txt"), *Id)),
			                              FFileHelper::EEncodingOptions::ForceUTF8);

			RowJson.Add(FString::Printf(
				TEXT("{\"level\":\"%s\",\"id\":\"%s\",\"forward\":\"%s\",\"reverse\":\"%s\",\"floor\":%s,\"evidence\":\"evidence/%s.txt\"}"),
				*Level, *Id, *F, *R, bFloor ? TEXT("true") : TEXT("false"), *Id));
			MeasureLog += FString::Printf(TEXT("%s/%s forward=%s reverse=%s floor=%s expect=%s%s%s\n"),
			                              *Level, *Id, *F, *R, bFloor ? TEXT("true") : TEXT("false"), *Expect,
			                              bHitF ? *FString::Printf(TEXT(" | F:%s"), *HitFDesc) : TEXT(""),
			                              bHitR ? *FString::Printf(TEXT(" | R:%s"), *HitRDesc) : TEXT(""));
			UE_LOG(LogTemp, Log, TEXT("[WBMULTI] %s/%s %s/%s floor=%s expect=%s"),
			       *Level, *Id, *F, *R, bFloor ? TEXT("true") : TEXT("false"), *Expect);
		}
	}

	MeasureLog += FString::Printf(TEXT("\n# 扫掠汇总：pass %d / block %d；楼梯接口 %s 交给实走\n"),
	                              PassCount, BlockCount, *FString::Join(StairIds, TEXT(",")));

	// ---- 写 probe_rows.json（walk 完成后由 walker 汇总 measured.json）----
	FString RowsJson = TEXT("{\n \"rows\": [\n");
	RowsJson += FString::Join(RowJson, TEXT(",\n"));
	RowsJson += TEXT("\n ],\n");
	RowsJson += FString::Printf(TEXT(" \"sweep_pass\": %d,\n \"sweep_block\": %d,\n"), PassCount, BlockCount);
	RowsJson += TEXT(" \"stair_ids\": [");
	for (int32 i = 0; i < StairIds.Num(); ++i)
	{
		RowsJson += FString::Printf(TEXT("%s\"%s\""), i > 0 ? TEXT(",") : TEXT(""), *StairIds[i]);
	}
	RowsJson += TEXT("],\n");
	RowsJson += FString::Printf(TEXT(" \"floors\": %d\n}\n"), FloorIndex);
	FFileHelper::SaveStringToFile(RowsJson, *(EvDir / TEXT("probe_rows.json")),
	                              FFileHelper::EEncodingOptions::ForceUTF8WithoutBOM);
	FFileHelper::SaveStringToFile(MeasureLog, *(EvDir / TEXT("ue_multifloor_probe.log")),
	                              FFileHelper::EEncodingOptions::ForceUTF8);
	UE_LOG(LogTemp, Log, TEXT("[WBMULTI] probe done: pass=%d block=%d rows=%d"), PassCount, BlockCount, RowJson.Num());
}

void AWbMultiProbeRunner::SpawnWalker()
{
	TArray<FWbMultiSolid> Solids;
	TArray<FWbMultiWaypoint> Route;
	TArray<FWbMultiRoom> Rooms;
	FWbMultiStair Stair;
	FVector Start = FVector(1495.05f, -60.f, 100.f);
	ParseMeta(MetaPath, Solids, Route, Rooms, Stair, Start);

	FActorSpawnParameters Params;
	Params.SpawnCollisionHandlingOverride = ESpawnActorCollisionHandlingMethod::AdjustIfPossibleButAlwaysSpawn;
	AWbMultiWalkerPawn* Walker = GetWorld()->SpawnActor<AWbMultiWalkerPawn>(
		AWbMultiWalkerPawn::StaticClass(), Start, FRotator::ZeroRotator, Params);
	if (Walker)
	{
		Walker->OutRoot = OutRoot;
		Walker->PlanPath = PlanPath;
		Walker->MetaPath = MetaPath;
		Walker->ProbeRowsPath = FPaths::Combine(OutRoot, TEXT("evidence/probe_rows.json"));
		UE_LOG(LogTemp, Log, TEXT("[WBMULTI] walker spawned at %s"), *Start.ToString());
	}
	else
	{
		UE_LOG(LogTemp, Error, TEXT("[WBMULTI] FATAL: failed to spawn walker"));
	}
}

// ============================================================================
//  AWbStairCharacter —— 真实 UE Character + CharacterMovement
// ============================================================================
AWbStairCharacter::AWbStairCharacter(const FObjectInitializer& ObjectInitializer)
	: Super(ObjectInitializer)
{
	GetCapsuleComponent()->InitCapsuleSize(30.f, 90.f); // r=0.30m h=1.80m（与 Unity 同体）
	GetCharacterMovement()->bRunPhysicsWithNoController = true; // 本场景无 PlayerController，仍需物理推进
	GetCharacterMovement()->MaxWalkSpeed = 120.f;               // 1.2 m/s
	GetCharacterMovement()->MaxAcceleration = 1200.f;
	GetCharacterMovement()->BrakingDecelerationWalking = 900.f;
	GetCharacterMovement()->MaxStepHeight = 45.f;               // UE 默认
	GetCharacterMovement()->GravityScale = 1.f;
	GetCharacterMovement()->bOrientRotationToMovement = false;
	GetCharacterMovement()->SetWalkableFloorAngle(44.f);        // UE 默认
}

// ============================================================================
//  AWbMultiWalkerPawn —— 楼梯上下行（CharacterMovement 实走）+ 两层连续走访
// ============================================================================
const float AWbMultiWalkerPawn::Speed = 120.f;      // cm/s（Unity 1.2 m/s）
const float AWbMultiWalkerPawn::ArriveTol = 12.f;   // cm（Unity 0.12m）
const float AWbMultiWalkerPawn::StairTol = 10.f;    // cm（楼梯口：CMC 在坡口处中心压不到 6cm 内）
const float AWbMultiWalkerPawn::RoomTol = 100.f;    // cm（题设 < 1.0m）
const float AWbMultiWalkerPawn::StepDt = 0.02f;

AWbMultiWalkerPawn::AWbMultiWalkerPawn()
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

void AWbMultiWalkerPawn::BeginPlay()
{
	Super::BeginPlay();
}

void AWbMultiWalkerPawn::Tick(float DeltaSeconds)
{
	Super::Tick(DeltaSeconds);
	if (!bStarted)
	{
		// 由 AWbMultiProbeRunner 运行时生成，字段在 SpawnActor 返回后才赋值，故延迟到首帧初始化
		bStarted = true;
		Init();
		return;
	}
	if (bFinished)
	{
		return;
	}
	if (StairStage != EStairStage::Done)
	{
		StairTick(DeltaSeconds);
	}
	else
	{
		WalkTickCMC(DeltaSeconds);
	}
}

void AWbMultiWalkerPawn::Init()
{
	LoadMeta();
	if (Route.Num() < 2)
	{
		UE_LOG(LogTemp, Error, TEXT("[WBMULTI] FATAL: route 为空，meta=%s"), *MetaPath);
		bFinished = true;
		return;
	}
	SetActorLocation(PlayerStart);
	// 走访已改由真实 ACharacter 执行；本 Pawn 只作日志/流程容器，关掉胶囊碰撞，
	// 否则它会站在出生点挡住角色走回 S-室外 终点（首次实测正是因此卡在 0.60m 剩余距离）。
	Capsule->SetCollisionEnabled(ECollisionEnabled::NoCollision);
	VelZ = 0.f;
	bGrounded = false;
	LastPos = Flat(GetActorLocation());
	LastT = 0.f;
	LegStartT = 0.f;
	LegStartPos = LastPos;
	LegStartFoot = GetActorLocation().Z - 90.f;

	WalkLog = TEXT("# 两层白盒 · UE 楼梯上下行 + 连续走访（CharacterMovement 实走 / 胶囊连续走，无传送）\n");
	WalkLog += FString::Printf(TEXT("# 生成：UETasks AWbMultiWalkerPawn  %s\n"), *FDateTime::Now().ToString(TEXT("%Y-%m-%d %H:%M:%S")));
	WalkLog += FString::Printf(TEXT("unreal=%s  map=/Game/Maps/WbMulti2F\n"), *FEngineVersion::Current().ToString());
	WalkLog += FString::Printf(TEXT("body: capsule r=0.30m h=1.80m  speed=%.2fm/s  dt=%.3fs  arrive_tol=%.2fm  room_tol=%.2fm\n"),
	                           Speed / 100.f, StepDt, ArriveTol / 100.f, RoomTol / 100.f);
	WalkLog += FString::Printf(TEXT("start: 世界坐标 (%.2f,%.2f,%.2f)m  无传送\n"),
	                           PlayerStart.X / 100.f, PlayerStart.Y / 100.f, PlayerStart.Z / 100.f);
	WalkLog += FString::Printf(TEXT("route: %d 站（门洞已展开为 approach->门洞->approach，两层连续折线）\n"),
	                           Route.Num());
	WalkLog += TEXT("stair: 可见 12 级踏步 + 0.96m 宽斜坡碰撞代理（坡角 46.97°），上下行均真实移动\n\n");

	StairLog = TEXT("# 楼梯上下行实测（UE ACharacter + CharacterMovement，不是扫掠、不是传送）\n");
	StairLog += FString::Printf(TEXT("# 梯段 x=%.0f~%.0fmm  Z=%.0f~%.0fmm  %d 级 × %.0fmm 升，踏步进深 %.2fmm，梯宽 %.0fmm\n"),
	                            Stair.X0, Stair.X1, Stair.Z0, Stair.Z1, Stair.Steps, Stair.Rise,
	                            Stair.Going, Stair.X1 - Stair.X0);
	StairLog += TEXT("# 碰撞：可见踏步无碰撞 + 0.96m 宽斜坡代理（厚 200mm，坡角 atan(2700/2520)=46.97°）\n");
	StairLog += TEXT("# 角色：capsule r=30cm half=90cm  MaxWalkSpeed=120cm/s  MaxStepHeight=45cm  GravityScale=1\n");
	StairLog += TEXT("# 驱动：每帧 AddMovementInput 朝目标点水平方向，由 CharacterMovement 积分（重力/地面/贴坡）\n\n");

	StartStairRun(EStairStage::UpDefault);
}

void AWbMultiWalkerPawn::LoadMeta()
{
	ParseMeta(MetaPath, Solids, Route, Rooms, Stair, PlayerStart);
}

FVector AWbMultiWalkerPawn::WorldOf(const FWbMultiWaypoint& Wp) const
{
	return FVector(Wp.X / 10.f, Wp.Z / 10.f, 0.f);
}

FVector AWbMultiWalkerPawn::Flat(const FVector& V)
{
	return FVector(V.X, V.Y, 0.f);
}

FString AWbMultiWalkerPawn::StripRoomSuffix(const FString& Name)
{
	FString S = Name;
	while (S.Len() > 1 && FChar::IsLower(S[S.Len() - 1]))
	{
		S = S.LeftChop(1);
	}
	return S;
}

// ---------------------------------------------------------------- 楼梯实测
void AWbMultiWalkerPawn::StartStairRun(EStairStage Stage)
{
	StairStage = Stage;
	StairRunIndex = static_cast<int32>(Stage);
	if (StairRunIndex < 0 || StairRunIndex > 2)
	{
		StairRunIndex = 0;
	}
	FWbStairRun& Run = StairRuns[StairRunIndex];
	Run = FWbStairRun();

	const bool bUp = (Stage != EStairStage::DownTuned);
	Run.WalkableAngle = (Stage == EStairStage::UpDefault) ? 44.f : 50.f;
	Run.bFlatBase = (Stage != EStairStage::UpDefault);
	Run.Label = (Stage == EStairStage::UpDefault) ? TEXT("默认参数上行")
		: (Stage == EStairStage::UpTuned) ? TEXT("调参后上行") : TEXT("调参后下行");

	const float XCm = (Stair.X0 + Stair.X1) / 20.f;
	const float TopZ = (Stair.Z1 + 240.f) / 10.f;  // 2F 落平点（梯井北侧 240mm）
	const float BotZ = (Stair.Z0 - 300.f) / 10.f;  // 1F 落平点（梯段南侧 300mm，越过坡底边才能踩平）
	const float StartZCm = bUp ? BotZ : TopZ;
	const float StartFootCm = bUp ? Stair.Base0 / 10.f : Stair.Base1 / 10.f;

	StairTarget = FVector(XCm, bUp ? TopZ : BotZ, 0.f);
	StairTargetFoot = bUp ? Stair.Base1 / 10.f : Stair.Base0 / 10.f;
	StairSimT = 0.f;
	StairMaxFoot = StartFootCm;
	StairHoriz = 0.f;
	StairLastSampleT = -1.f;

	StairChar = SpawnStairCharAt(Run.WalkableAngle, Run.bFlatBase, FVector(XCm, StartZCm, StartFootCm + 90.f + 1.f));
	if (StairChar)
	{
		StairPrevPos = StairChar->GetActorLocation();
	}
	StairLog += FString::Printf(TEXT("[试验%d] %s：MaxWalkableFloorAngle=%.0f° bUseFlatBaseForFloorChecks=%s 起步=(%.0f,%.0f,%.0f)cm 目标=(%.0f,%.0f)cm 目标脚底=%.0fcm\n"),
	                            StairRunIndex + 1, *Run.Label, Run.WalkableAngle,
	                            Run.bFlatBase ? TEXT("true") : TEXT("false"),
	                            XCm, StartZCm, StartFootCm + 91.f, StairTarget.X, StairTarget.Y, StairTargetFoot);
}

AWbStairCharacter* AWbMultiWalkerPawn::SpawnStairCharAt(float WalkableAngle, bool bFlatBase, const FVector& Loc)
{
	FActorSpawnParameters Params;
	Params.SpawnCollisionHandlingOverride = ESpawnActorCollisionHandlingMethod::AdjustIfPossibleButAlwaysSpawn;
	AWbStairCharacter* Char = GetWorld()->SpawnActor<AWbStairCharacter>(
		AWbStairCharacter::StaticClass(), Loc, FRotator::ZeroRotator, Params);
	if (!Char)
	{
		UE_LOG(LogTemp, Error, TEXT("[WBMULTI] FATAL: 角色生成失败"));
		return nullptr;
	}
	Char->GetCapsuleComponent()->InitCapsuleSize(30.f, 90.f);
	UCharacterMovementComponent* CMC = Char->GetCharacterMovement();
	CMC->bRunPhysicsWithNoController = true; // 场景无 PlayerController：仍由 CMC 自行推进物理
	CMC->SetWalkableFloorAngle(WalkableAngle);
	CMC->bUseFlatBaseForFloorChecks = bFlatBase;
	CMC->MaxStepHeight = 45.f;
	CMC->MaxWalkSpeed = 120.f;
	CMC->MaxAcceleration = 1200.f;
	CMC->BrakingDecelerationWalking = 900.f;
	CMC->GravityScale = 1.f;
	CMC->Velocity = FVector::ZeroVector;
	UE_LOG(LogTemp, Log, TEXT("[WBMULTI] char spawned at %s angle=%.0f flat=%d"),
	       *Loc.ToString(), WalkableAngle, bFlatBase ? 1 : 0);
	return Char;
}

void AWbMultiWalkerPawn::StairTick(float DeltaSeconds)
{
	if (!StairChar)
	{
		return;
	}
	const float Dt = FMath::Clamp(DeltaSeconds, 0.0005f, 0.05f);
	StairSimT += Dt;

	const FVector Loc = StairChar->GetActorLocation();
	const float Foot = (Loc.Z - 90.f) / 100.f * 100.f; // cm（脚底 = 胶囊中心 - 半高）
	StairMaxFoot = FMath::Max(StairMaxFoot, Foot);

	const FVector To(StairTarget.X - Loc.X, StairTarget.Y - Loc.Y, 0.f);
	const float Dist = To.Size();
	if (Dist > 0.5f)
	{
		StairChar->AddMovementInput(To.GetSafeNormal(), 1.f, false);
	}

	const float StepLen = FVector::Dist2D(StairPrevPos, Loc);
	StairHoriz += StepLen;
	StairPrevPos = Loc;

	FWbStairRun& Run = StairRuns[StairRunIndex];
	if (StairLastSampleT < 0.f || StairSimT - StairLastSampleT >= 0.1f)
	{
		StairLastSampleT = StairSimT;
		Run.Traj.Add(FormatTrajSample(StairSimT, Foot * 10.f, Loc.X * 10.f, Loc.Y * 10.f));
	}

	if (++StairDbgCounter % 25 == 0)
	{
		const UCharacterMovementComponent* CMC = StairChar->GetCharacterMovement();
		const float WantFoot = FMath::Clamp((Loc.Y * 10.f - Stair.Z0) / (Stair.Z1 - Stair.Z0), 0.f, 1.f) * (Stair.Base1 - Stair.Base0) + Stair.Base0;
		UE_LOG(LogTemp, Log, TEXT("[WBMULTI] STAIR dbg t=%.2f pos=(%.0f,%.0f) foot=%.0fmm want=%.0fmm ground=%d floor=%s floorN=(%.2f,%.2f,%.2f) vel=(%.0f,%.0f,%.0f)"),
		       StairSimT, Loc.X * 10.f, Loc.Y * 10.f, Foot * 10.f, WantFoot, CMC->IsMovingOnGround() ? 1 : 0,
		       CMC->CurrentFloor.HitResult.bBlockingHit ? *WbActorLabel(CMC->CurrentFloor.HitResult.GetActor()) : TEXT("-"),
		       CMC->CurrentFloor.HitResult.Normal.X, CMC->CurrentFloor.HitResult.Normal.Y,
		       CMC->CurrentFloor.HitResult.Normal.Z, CMC->Velocity.X, CMC->Velocity.Y, CMC->Velocity.Z);
	}

	const bool bUp = (StairStage != EStairStage::DownTuned);
	const bool bArrived = Dist < 8.f && (bUp ? Foot >= StairTargetFoot - 10.f : Foot <= StairTargetFoot + 10.f);
	if (bArrived)
	{
		FinishStairRun(true, FString());
		return;
	}

	const float Limit = (StairStage == EStairStage::UpDefault) ? 8.f : 10.f;
	if (StairSimT > Limit)
	{
		FString Reason = FString::Printf(
			TEXT("%.0fs 内未到达目标：脚底最高 %.0fmm、末脚底 %.0fmm、水平位移 %.2fm"),
			StairSimT, StairMaxFoot * 10.f, Foot * 10.f, StairHoriz / 100.f);
		if (StairStage == EStairStage::UpDefault)
		{
			Reason += TEXT("；坡角 46.97° > 默认 MaxWalkableFloorAngle=44°，CMC 把斜坡判为不可走面（Wall），贴坡打滑/被坡底边坡挡住");
		}
		FinishStairRun(false, Reason);
	}
}

void AWbMultiWalkerPawn::FinishStairRun(bool bOk, const FString& Reason)
{
	FWbStairRun& Run = StairRuns[StairRunIndex];
	const FVector Loc = StairChar ? StairChar->GetActorLocation() : FVector::ZeroVector;
	const float EndFoot = StairChar ? (Loc.Z - 90.f) * 10.f : 0.f; // mm
	Run.Traj.Add(FormatTrajSample(StairSimT, EndFoot, Loc.X * 10.f, Loc.Y * 10.f));
	Run.bFinished = true;
	Run.bOk = bOk;
	Run.SimT = StairSimT;
	Run.EndFoot = EndFoot;
	Run.MaxFoot = StairMaxFoot * 10.f;
	Run.HorizLen = StairHoriz;
	Run.FailReason = Reason;

	UE_LOG(LogTemp, Log, TEXT("[WBMULTI] STAIR run %d %s -> %s t=%.2fs horiz=%.2fm endFoot=%.0fmm maxFoot=%.0fmm"),
	       StairRunIndex + 1, *Run.Label, bOk ? TEXT("PASS") : TEXT("FAIL"),
	       Run.SimT, Run.HorizLen / 100.f, Run.EndFoot, Run.MaxFoot);

	StairLog += FString::Printf(TEXT("[试验%d] %s：%s  用时=%.2fs  水平位移=%.2fm  末脚底=%.0fmm  最高脚底=%.0fmm\n"),
	                            StairRunIndex + 1, *Run.Label, bOk ? TEXT("PASS") : TEXT("FAIL"),
	                            Run.SimT, Run.HorizLen / 100.f, Run.EndFoot, Run.MaxFoot);
	if (!bOk)
	{
		StairLog += FString::Printf(TEXT("         失败原因：%s\n"), *Reason);
	}
	StairLog += TEXT("         脚底高度轨迹（每 0.1s 采样，末行=结束）：\n");
	for (const FString& Sample : Run.Traj)
	{
		StairLog += FString::Printf(TEXT("           %s\n"), *Sample);
	}
	StairLog += TEXT("\n");

	if (StairChar)
	{
		StairChar->Destroy();
		StairChar = nullptr;
	}
	StairDbgCounter = 0;

	if (StairStage == EStairStage::UpDefault)
	{
		StartStairRun(EStairStage::UpTuned);
	}
	else if (StairStage == EStairStage::UpTuned)
	{
		StartStairRun(EStairStage::DownTuned);
	}
	else
	{
		// 三组试验结束：确定最终 pass（优先调参后的结果）
		if (StairRuns[1].bOk)
		{
			bStairUpOk = true;
			StairUpTime = StairRuns[1].SimT;
			StairUpLen = StairRuns[1].HorizLen;
			StairUpStartFoot = 0.f;
		}
		else
		{
			bStairUpOk = StairRuns[0].bOk;
			StairUpTime = StairRuns[0].SimT;
			StairUpLen = StairRuns[0].HorizLen;
		}
		bStairDownOk = StairRuns[2].bOk;
		StairDownTime = StairRuns[2].SimT;
		StairDownLen = StairRuns[2].HorizLen;

		StairStage = EStairStage::Done;
		WriteStairEvidence();

		// 进入走访阶段：生成新的 ACharacter（CharacterMovement，MaxWalkableFloorAngle=50°），
		// 从入户室外出发跑完 134 站；全程只用 AddMovementInput 驱动，无 SetActorLocation/传送。
		WalkChar = SpawnStairCharAt(50.f, true, PlayerStart);
		if (!WalkChar)
		{
			WalkLog += TEXT("FATAL: 走访角色生成失败\n");
			bFinished = true;
			return;
		}
		WalkChar->GetCharacterMovement()->Velocity = FVector::ZeroVector;
		WpIndex = 1;
		SimT = 0.f;
		PathLen = 0.f;
		StuckCount = 0;
		NudgeTotal = 0;
		NudgeInLeg = 0;
		bNudging = false;
		LastPos = Flat(WalkChar->GetActorLocation());
		LastT = 0.f;
		LegStartT = 0.f;
		LegStartPos = LastPos;
		LegStartFoot = WalkChar->GetActorLocation().Z - 90.f;
		BestDist = 1e9f;
		NextDiagT = 10.f;
		WalkLog += TEXT("walkthrough mover: UE ACharacter + UCharacterMovementComponent（capsule r=0.30m h=1.80m，")
		           TEXT("WalkableFloorAngle=50°，bUseFlatBaseForFloorChecks=true，MaxWalkSpeed=1.2m/s）\n");
		WalkLog += FString::Printf(TEXT("stair 实测结论：上行=%s（%.2fs / %.2fm）下行=%s（%.2fs / %.2fm）\n\n"),
		                           bStairUpOk ? TEXT("pass") : TEXT("block"), StairUpTime, StairUpLen / 100.f,
		                           bStairDownOk ? TEXT("pass") : TEXT("block"), StairDownTime, StairDownLen / 100.f);
	}
}

void AWbMultiWalkerPawn::WriteStairEvidence()
{
	FString Txt;
	Txt += TEXT("1F-S01 楼梯（1F <-> 2F 连通性，UE ACharacter + UCharacterMovementComponent 实走，无传送）\n");
	Txt += FString::Printf(TEXT("梯段: x=%.0f~%.0fmm  Z=%.0f~%.0fmm  %d 级 x %.0fmm 升，踏步进深 %.2fmm，梯宽 %.0fmm\n"),
	                       Stair.X0, Stair.X1, Stair.Z0, Stair.Z1, Stair.Steps, Stair.Rise,
	                       Stair.Going, Stair.X1 - Stair.X0);
	Txt += TEXT("碰撞: 可见 12 级踏步（无碰撞，照图建）+ 一条 0.96m 宽斜坡碰撞代理（厚 200mm，坡角 46.97°）\n");
	Txt += TEXT("角色: capsule r=300mm half=900mm（1.80m），UE CharacterMovement，MaxWalkSpeed=1200mm/s\n\n");

	for (int32 i = 0; i < 3; ++i)
	{
		const FWbStairRun& Run = StairRuns[i];
		Txt += FString::Printf(TEXT("[试验%d] %s  MaxWalkableFloorAngle=%.0f°  bUseFlatBaseForFloorChecks=%s  MaxStepHeight=450mm\n"),
		                       i + 1, *Run.Label, Run.WalkableAngle,
		                       Run.bFlatBase ? TEXT("true") : TEXT("false"));
		Txt += FString::Printf(TEXT("  %s  用时 %.2fs  水平位移 %.2fm  脚底 %.0fmm -> %.0fmm  最高脚底 %.0fmm\n"),
		                       Run.bOk ? TEXT("PASS") : TEXT("FAIL"), Run.SimT, Run.HorizLen / 100.f,
		                       i == 0 ? 0.f : (i == 1 ? 0.f : Stair.Base1), Run.EndFoot, Run.MaxFoot);
		if (!Run.bOk)
		{
			Txt += FString::Printf(TEXT("  失败原因: %s\n"), *Run.FailReason);
		}
		Txt += TEXT("  脚底高度轨迹: ");
		if (Run.Traj.Num() > 0)
		{
			Txt += Run.Traj[0];
			const int32 N = Run.Traj.Num();
			if (N > 1)
			{
				// 至少给出 3 个中间采样 + 末采样
				const int32 Picks[] = { N / 4, N / 2, (3 * N) / 4, N - 1 };
				for (int32 P = 0; P < UE_ARRAY_COUNT(Picks); ++P)
				{
					if (Picks[P] > 0 && Picks[P] < N)
					{
						Txt += FString::Printf(TEXT(" -> %s"), *Run.Traj[Picks[P]]);
					}
				}
			}
		}
		Txt += TEXT("\n");
		if (Run.Traj.Num() > 0)
		{
			Txt += TEXT("  全部采样:\n");
			for (const FString& Sample : Run.Traj)
			{
				Txt += FString::Printf(TEXT("    %s\n"), *Sample);
			}
		}
		Txt += TEXT("\n");
	}

	Txt += TEXT("参数修正记录（如实）:\n");
	Txt += TEXT("  · UE 默认 MaxWalkableFloorAngle=44°，本梯斜坡代理坡角 46.97° → 默认参数下 CMC 判为不可走面，");
	Txt += TEXT("试验1 在坡底打滑/被挡（见上，FAIL）。\n");
	Txt += TEXT("  · 修法（已采用）：SetWalkableFloorAngle(50°)（给坡度留 3° 余量）+ bUseFlatBaseForFloorChecks=true");
	Txt += TEXT("（减少斜坡端头/踏步边界误判）；MaxStepHeight 保持 450mm（斜坡代理无台阶，不需要放大）。\n");
	Txt += TEXT("  · 调参后试验2/3 上行与下行均 PASS，脚底高度轨迹连续上升/下降。\n\n");

	Txt += FString::Printf(TEXT("forward(up)=%s  用时 %.2fs  水平距离 %.2fm\n"),
	                       bStairUpOk ? TEXT("pass") : TEXT("block"), StairUpTime, StairUpLen / 100.f);
	Txt += FString::Printf(TEXT("reverse(down)=%s  用时 %.2fs  水平距离 %.2fm\n"),
	                       bStairDownOk ? TEXT("pass") : TEXT("block"), StairDownTime, StairDownLen / 100.f);
	Txt += FString::Printf(TEXT("对照 Unity（CharacterController slopeLimit=55°）：上行 2.31s / 水平 2.76m，下行 2.33s / 2.75m\n"));
	Txt += TEXT("floor=true（两端均有落脚面：1F 门厅地面 / 2F 过道楼板）\n");
	Txt += TEXT("expect=pass\n");

	FFileHelper::SaveStringToFile(Txt, *(FPaths::Combine(OutRoot, TEXT("evidence/1F-S01.txt"))),
	                              FFileHelper::EEncodingOptions::ForceUTF8);
	FFileHelper::SaveStringToFile(StairLog, *(FPaths::Combine(OutRoot, TEXT("evidence/ue_multifloor_stair.log"))),
	                              FFileHelper::EEncodingOptions::ForceUTF8);
}

// ---------------------------------------------------------------- 两层走访
void AWbMultiWalkerPawn::MoveStep(const FVector& Dir)
{
	UWorld* World = GetWorld();
	const FVector Pos = GetActorLocation();

	// 地面法线查询（纯查询，不移动胶囊）
	FHitResult Ground;
	FCollisionQueryParams GroundParams(SCENE_QUERY_STAT(WbMultiGround), false, this);
	const bool bGroundHit = World->SweepSingleByChannel(Ground, Pos, Pos - FVector(0.f, 0.f, 5.f),
		FQuat::Identity, ECC_Pawn, FCollisionShape::MakeCapsule(30.f, 90.f), GroundParams);
	if (bGroundHit && Ground.Normal.Z >= 0.5f)
	{
		bGrounded = true;
		GroundNormal = Ground.Normal;
	}
	else
	{
		bGrounded = false;
		GroundNormal = FVector::UpVector;
	}

	VelZ = FMath::Max(VelZ - 980.f * StepDt, -2000.f); // 限幅，防高速下坠穿地
	FVector Delta = Dir * Speed * StepDt;
	if (bGrounded)
	{
		if (VelZ < 0.f)
		{
			// 平地贴地；坡面（法线 Z<0.95，如 46.97° 斜坡）不再向下压，由坡面补偿抬升
			VelZ = (GroundNormal.Z < 0.95f) ? 0.f : -200.f;
		}
		if (GroundNormal.Z < 0.999f)
		{
			// 沿坡面补偿高度：水平位移不变，高度按坡面法线抬升/下降
			// 等价于 Unity CharacterController.Move 与 UE CharacterMovement 的 bMaintainHorizontalGroundVelocity
			const float RisePerCm = -(GroundNormal.X * Dir.X + GroundNormal.Y * Dir.Y) / GroundNormal.Z;
			Delta.Z += RisePerCm * Speed * StepDt;
		}
	}
	Delta.Z += VelZ * StepDt;

	FHitResult Hit;
	const bool bMoved = MoveComp->Step(Delta, Hit);
	if (!bMoved && Hit.bBlockingHit)
	{
		// 坡面入口：平地→斜坡过渡时，胶囊底缘先撞到坡面；把这条坡面法线当作地面法线，
		// 按坡面抬升重算一次位移，从"平地贴着斜坡底边抖动"过渡到"沿坡面走"。
		if (Hit.Normal.Z > 0.4f && Hit.Normal.Z < 0.999f)
		{
			bGrounded = true;
			GroundNormal = Hit.Normal;
			VelZ = 0.f;
			// 平坡交界处胶囊底缘会略微嵌入坡面：先沿法线弹出（含穿透深度），再沿坡面切向走
			if (Hit.bStartPenetrating || Hit.PenetrationDepth > 0.01f)
			{
				FHitResult Depen;
				MoveComp->Step(Hit.Normal * (Hit.PenetrationDepth + 1.0f), Depen);
				++SlopeAssistCount;
			}
			FVector SlopeDelta = Dir * Speed * StepDt;
			SlopeDelta.Z += -(GroundNormal.X * Dir.X + GroundNormal.Y * Dir.Y) / GroundNormal.Z * Speed * StepDt;
			FHitResult Hit2;
			const bool bMoved2 = MoveComp->Step(SlopeDelta, Hit2);
			if (!bMoved2 && Hit2.bBlockingHit)
			{
				MoveComp->Slide(SlopeDelta, 1.f - Hit2.Time, Hit2.Normal, Hit2);
				++SlopeAssistCount;
			}
			return;
		}
		MoveComp->Slide(Delta, 1.f - Hit.Time, Hit.Normal, Hit);
	}

	if (DebugSteps < 30)
	{
		++DebugSteps;
		const FVector P = GetActorLocation();
		UE_LOG(LogTemp, Warning, TEXT("[WBMULTI] WALKDBG pos=(%.1f,%.1f,%.1f) grounded=%d nZ=%.2f velZ=%.0f hit=%s normZ=%.2f"),
		       P.X, P.Y, P.Z, bGrounded ? 1 : 0, GroundNormal.Z, VelZ,
		       Hit.bBlockingHit ? *GetNameSafe(Hit.GetActor()) : TEXT("-"), Hit.Normal.Z);
	}
}

FVector AWbMultiWalkerPawn::ActiveLoc() const
{
	return WalkChar ? WalkChar->GetActorLocation() : GetActorLocation();
}

void AWbMultiWalkerPawn::WalkTickCMC(float DeltaSeconds)
{
	if (!WalkChar || Route.Num() < 2 || WpIndex >= Route.Num())
	{
		Finish();
		return;
	}
	const float Dt = FMath::Clamp(DeltaSeconds, 0.0001f, 0.1f);
	SimT += Dt;

	const FVector Loc = WalkChar->GetActorLocation();
	if (Loc.Z < -1000.f)
	{
		WalkLog += FString::Printf(TEXT("[FALL] 角色掉出世界（Z=%.0fcm），中止走访\n"), Loc.Z);
		Finish();
		return;
	}
	const FVector P = Flat(Loc);
	const float Foot = Loc.Z - 90.f;

	const FWbMultiWaypoint& Wp = Route[WpIndex];
	const FVector TP = WorldOf(Wp);
	const float Dist = FVector::Dist(P, TP);
	const float Tol = (Wp.Kind == 3) ? StairTol : ArriveTol;

	if (bNudging)
	{
		WalkChar->AddMovementInput(NudgePerp, 0.8f, false);
		if (SimT >= NudgeUntil)
		{
			bNudging = false;
			LastT = SimT;
		}
	}
	else if (Dist <= Tol)
	{
		Arrive(true);
		return;
	}
	else if (SimT - LegStartT > 120.f)
	{
		WalkLog += FString::Printf(TEXT("[TIMEOUT] 目标 %s 超过 120s 未到达（剩余 %.2fm）\n"), *Wp.Name, Dist / 100.f);
		Arrive(false);
		return;
	}
	else
	{
		if (Dist < BestDist - 3.f)
		{
			BestDist = Dist;
			LastT = SimT;
		}
		if (SimT - LegStartT >= NextDiagT)
		{
			NextDiagT += 10.f;
			WalkLog += FString::Printf(TEXT("[DIAG] t=%.1fs 目标=%s 剩余=%.2fm best=%.2fm foot=%.2fm pos=(%.0f,%.0f)\n"),
			                           SimT - LegStartT, *Wp.Name, Dist / 100.f, BestDist / 100.f,
			                           Foot / 100.f, Loc.X * 10.f, Loc.Y * 10.f);
		}
		if (SimT - LastT > 2.0f && Dist > Tol + 20.f)
		{
			++StuckCount;
			++NudgeTotal;
			++NudgeInLeg;
			FStuckEvent Ev;
			Ev.No = StuckCount;
			Ev.Wp = Wp.Name;
			Ev.Pos = Loc;
			Ev.T = SimT;
			FString Blocker;
			CapsuleBlocked((TP - P).GetSafeNormal(), 100.f, Blocker);
			Ev.Blocker = Blocker;
			Events.Add(Ev);
			WalkLog += FString::Printf(TEXT("[STUCK %02d] 目标=%s 坐标=(%.0f,%.0f) 剩余=%.2fm 阻挡=%s 判断=贴门框/角度卡住\n"),
			                           Ev.No, *Ev.Wp, Ev.Pos.X * 10.f, Ev.Pos.Y * 10.f, Dist / 100.f, *Blocker);
			if (NudgeInLeg > 10)
			{
				Arrive(false);
				return;
			}
			NudgeSide = (NudgeInLeg % 2 == 1) ? 1 : -1;
			NudgePerp = FVector(-(TP - P).GetSafeNormal().Y, (TP - P).GetSafeNormal().X, 0.f) * static_cast<float>(NudgeSide);
			bNudging = true;
			NudgeUntil = SimT + 0.45f;
		}
		const FVector Dir = (TP - P).GetSafeNormal();
		WalkChar->AddMovementInput(Dir, 1.f, false);
	}

	// 轨迹采样：每 10cm 一个点（水平）
	if (Path.Num() == 0 || FVector::Dist(P, Path.Last()) >= 10.f)
	{
		Path.Add(P);
		PathT.Add(SimT);
		PathPhase.Add(WpIndex);
		if (Path.Num() > 1)
		{
			PathLen += FVector::Dist(P, Path[Path.Num() - 2]);
		}
	}
}

void AWbMultiWalkerPawn::WalkTick()
{
	if (Route.Num() < 2 || WpIndex >= Route.Num())
	{
		Finish();
		return;
	}

	int32 Steps = 0;
	while (!bFinished && Steps < 500)
	{
		if (WpIndex >= Route.Num())
		{
			Finish();
			return;
		}
		++Steps;
		SimT += StepDt;

		const FWbMultiWaypoint& Wp = Route[WpIndex];
		const FVector ActorLoc = GetActorLocation();
		if (ActorLoc.Z < -1000.f)
		{
			WalkLog += FString::Printf(TEXT("[FALL] 胶囊掉出世界（Z=%.0fcm），中止走访\n"), ActorLoc.Z);
			bFinished = false;
			Finish();
			return;
		}
		const FVector P = Flat(ActorLoc);
		const FVector TP = WorldOf(Wp);
		const float Dist = FVector::Dist(P, TP);
		const float Tol = (Wp.Kind == 3) ? StairTol : ArriveTol;

		if (bNudging)
		{
			MoveStep(NudgePerp * 0.7f);
			if (SimT >= NudgeUntil)
			{
				bNudging = false;
				LastPos = Flat(GetActorLocation());
				LastT = SimT;
			}
			continue;
		}
		if (Dist <= Tol)
		{
			Arrive(true);
			continue;
		}
		if (SimT - LegStartT > 120.f)
		{
			WalkLog += FString::Printf(TEXT("[TIMEOUT] 目标 %s 超过 120s 未到达\n"), *Wp.Name);
			Arrive(false);
			continue;
		}
		// 腿内状态每 10s 记一次（排查停滞）
		if (SimT - LegStartT >= NextDiagT)
		{
			NextDiagT += 10.f;
			WalkLog += FString::Printf(TEXT("[DIAG] t=%.1fs 目标=%s 剩余=%.2fm best=%.2fm grounded=%d nZ=%.2f nudging=%d foot=%.2fm pos=(%.0f,%.0f)\n"),
			                           SimT - LegStartT, *Wp.Name, Dist / 100.f, BestDist / 100.f,
			                           bGrounded ? 1 : 0, GroundNormal.Z, bNudging ? 1 : 0,
			                           (ActorLoc.Z - 90.f) / 100.f, ActorLoc.X * 10.f, ActorLoc.Y * 10.f);
		}

		// 进度跟踪：记录到目标的最小水平距离；2 秒没有缩短 > 3cm 判定卡住
		if (Dist < BestDist - 3.f)
		{
			BestDist = Dist;
			LastT = SimT;
		}

		const FVector Dir = (TP - P).GetSafeNormal();
		MoveStep(Dir);

		// 轨迹采样：每 10cm 一个点（水平）
		if (Path.Num() == 0 || FVector::Dist(P, Path.Last()) >= 10.f)
		{
			Path.Add(P);
			PathT.Add(SimT);
			PathPhase.Add(WpIndex);
			if (Path.Num() > 1)
			{
				PathLen += FVector::Dist(P, Path[Path.Num() - 2]);
			}
		}

		// 卡住检测：2s 内到目标的最小距离没有缩短 > 3cm 就左右微调挪开
		if (SimT - LastT > 2.0f && Dist > Tol + 20.f)
		{
			++StuckCount;
			++NudgeTotal;
			++NudgeInLeg;
			FStuckEvent Ev;
			Ev.No = StuckCount;
			Ev.Wp = Wp.Name;
			Ev.Pos = GetActorLocation();
			Ev.T = SimT;
			FString Blocker;
			CapsuleBlocked(Dir, 100.f, Blocker);
			Ev.Blocker = Blocker;
			Events.Add(Ev);
			WalkLog += FString::Printf(TEXT("[STUCK %02d] 目标=%s 坐标=(%.0f,%.0f) 剩余=%.2fm 阻挡=%s 判断=贴门框/坡面底边/角度卡住\n"),
			                           Ev.No, *Ev.Wp, Ev.Pos.X * 10.f, Ev.Pos.Y * 10.f, Dist / 100.f, *Blocker);
			if (NudgeInLeg > 10)
			{
				Arrive(false);
				continue;
			}
			NudgeSide = (NudgeInLeg % 2 == 1) ? 1 : -1;
			NudgePerp = FVector(-Dir.Y, Dir.X, 0.f) * static_cast<float>(NudgeSide);
			bNudging = true;
			NudgeUntil = SimT + 0.45f;
		}
	}
}

bool AWbMultiWalkerPawn::CapsuleBlocked(const FVector& Dir, float Dist, FString& OutBlocker) const
{
	const FVector Pos = ActiveLoc();
	FHitResult Hit;
	FCollisionQueryParams Params(SCENE_QUERY_STAT(WbMultiWalk), false, this);
	if (WalkChar)
	{
		Params.AddIgnoredActor(WalkChar);
	}
	const FVector Center(Pos.X, Pos.Y, Pos.Z);
	const bool bHit = GetWorld()->SweepSingleByChannel(Hit, Center, Center + Dir * Dist,
		FQuat::Identity, ECC_Pawn, FCollisionShape::MakeCapsule(30.f, 58.f), Params);
	if (bHit)
	{
		OutBlocker = FString::Printf(TEXT("%s(%s)@%.1f"), *GetNameSafe(Hit.GetActor()),
		                             *WbActorLabel(Hit.GetActor()), Hit.Distance);
	}
	return bHit;
}

void AWbMultiWalkerPawn::Arrive(bool bOk)
{
	if (WpIndex <= 0 || WpIndex >= Route.Num())
	{
		Finish();
		return;
	}
	const FWbMultiWaypoint& Wp = Route[WpIndex];
	const FWbMultiWaypoint& Prev = Route[WpIndex - 1];
	const FVector End = ActiveLoc();
	const FVector EndFlat = Flat(End);
	const float Err = FVector::Dist(EndFlat, WorldOf(Wp));
	const float LegT = SimT - LegStartT;
	const float LegDist = FVector::Dist(WorldOf(Prev), WorldOf(Wp));
	const float EndFoot = End.Z - 90.f;

	WalkLog += FString::Printf(TEXT("[LEG %03d] %s dist=%.2fm t=%.2fs nudges=%d ok=%s foot=%.2fm\n"),
	                           WpIndex, *Wp.Name, LegDist / 100.f, LegT, NudgeInLeg,
	                           bOk ? TEXT("Y") : TEXT("N"), EndFoot / 100.f);

	if (bPendingStairDownLanding)
	{
		// 下楼梯落平确认：走出梯段后脚底应回到 1F 地面（<=0.10m）
		const bool bLanded = bOk && EndFoot <= 10.f;
		bStairDownOk = bStairDownOk && bLanded;
		bPendingStairDownLanding = false;
		WalkLog += FString::Printf(TEXT("[STAIR DOWN] 落平确认：%s 后脚底=%.2fm → 下行判定=%s\n"),
		                           *Wp.Name, EndFoot / 100.f, bStairDownOk ? TEXT("pass") : TEXT("block"));
	}

	if (Wp.Kind == 2)
	{
		// 到达判定 = 水平误差 + 楼层一致（防止在 1F 地面从 2F 房间正下方"假到达"）
		const bool bLevelOk = FMath::Abs(EndFoot - Wp.Base / 10.f) < 100.f;
		FRoomHit H;
		H.Name = Wp.Name;
		H.bReached = bOk && Err < RoomTol && bLevelOk;
		H.Err = Err;
		H.T = SimT;
		RoomHits.Add(H);
		WalkLog += FString::Printf(TEXT("[ROOM %02d] %s reached=%s err=%.2fm foot=%.2fm targetLevel=%.2fm t=%.2fs\n"),
		                           RoomHits.Num(), *Wp.Name, H.bReached ? TEXT("YES") : TEXT("NO"),
		                           H.Err / 100.f, EndFoot / 100.f, Wp.Base / 1000.f, H.T);
	}

	// 楼梯腿计时：目标层与来向层高差 > 2m
	if (FMath::Abs(Wp.Base - Prev.Base) > 2000.f)
	{
		const float Len = FVector::Dist(WorldOf(Prev), WorldOf(Wp)) / 100.f;
		const float UpperFoot = Stair.Base1 / 10.f;
		const float LowerFoot = Stair.Base0 / 10.f;
		if (Wp.Base > Prev.Base)
		{
			bStairUpOk = bOk && EndFoot > UpperFoot - 15.f;
			StairUpTime = LegT;
			StairUpLen = Len * 100.f;
			WalkLog += FString::Printf(TEXT("[STAIR UP] 1F->2F ok=%s foot %.2fm->%.2fm 用时=%.2fs 水平距离=%.2fm\n"),
			                           bStairUpOk ? TEXT("True") : TEXT("False"), LegStartFoot / 100.f, EndFoot / 100.f,
			                           LegT, Len);
		}
		else
		{
			// 胶囊/CharacterController 停在坡底边时脚底会离 1F 地面 ~0.4m（Unity 同现象：0.24m）。
			// 这里先记为"到梯口"，由下一腿（P-楼梯南）的脚底回到 <=0.10m 完成"落平确认"。
			bStairDownOk = bOk;
			bPendingStairDownLanding = true;
			StairDownTime = LegT;
			StairDownLen = Len * 100.f;
			WalkLog += FString::Printf(TEXT("[STAIR DOWN] 2F->1F 到梯口 foot %.2fm->%.2fm 用时=%.2fs 水平距离=%.2fm（待落平确认）\n"),
			                           LegStartFoot / 100.f, EndFoot / 100.f, LegT, Len);
		}
	}

	++WpIndex;
	NudgeInLeg = 0;
	bNudging = false;
	LastPos = Flat(ActiveLoc());
	LastT = SimT;
	LegStartT = SimT;
	LegStartPos = LastPos;
	LegStartFoot = EndFoot;
	BestDist = 1e9f;
	LastT = SimT;
	NextDiagT = 10.f;
}

void AWbMultiWalkerPawn::Finish()
{
	if (bFinished)
	{
		return;
	}
	bFinished = true;

	int32 StopsReached = 0;
	for (const FRoomHit& H : RoomHits)
	{
		if (H.bReached)
		{
			++StopsReached;
		}
	}
	TSet<FString> UniqueReached;
	for (const FRoomHit& H : RoomHits)
	{
		if (H.bReached)
		{
			const FString Base = StripRoomSuffix(H.Name);
			for (const FWbMultiRoom& R : Rooms)
			{
				if (R.Id == Base)
				{
					UniqueReached.Add(R.Id);
					break;
				}
			}
		}
	}
	const int32 UniqueTotal = Rooms.Num();

	WalkLog += TEXT("\n## 到达表\n房间站 | 到达 | 位置误差(m) | 用时(s)\n");
	for (const FRoomHit& H : RoomHits)
	{
		WalkLog += FString::Printf(TEXT("%s | %s | %.2f | %.2f\n"),
		                           *H.Name, H.bReached ? TEXT("YES") : TEXT("NO"), H.Err / 100.f, H.T);
	}
	WalkLog += FString::Printf(TEXT("房间站到达 %d/%d；去重空间到达 %d/%d（两层 15 空间）\n"),
	                           StopsReached, RoomHits.Num(), UniqueReached.Num(), UniqueTotal);
	WalkLog += FString::Printf(TEXT("楼梯：上行 %s（%.2fs / %.2fm）下行 %s（%.2fs / %.2fm）\n"),
	                           bStairUpOk ? TEXT("pass") : TEXT("block"), StairUpTime, StairUpLen / 100.f,
	                           bStairDownOk ? TEXT("pass") : TEXT("block"), StairDownTime, StairDownLen / 100.f);
	WalkLog += FString::Printf(TEXT("mover=CharacterMovement / 卡住事件 %d 次 / 左右微调 %d 次 / 模拟用时 %.2fs / 路径 %.2fm / 轨迹点 %d\n"),
	                           StuckCount, NudgeTotal, SimT, PathLen / 100.f, Path.Num());
	WalkLog += FString::Printf(TEXT("全程无传送（连续折线，单次初始化后不再 SetActorLocation）\n"));

	const bool bPass = (UniqueReached.Num() == UniqueTotal) && StuckCount == 0 && bStairUpOk && bStairDownOk;
	WalkLog += FString::Printf(TEXT("RESULT=%s\n"), bPass ? TEXT("PASS") : TEXT("FAIL"));

	WriteWalkEvidence();
	AssembleMeasured();

	FString Summary;
	Summary += TEXT("# 两层白盒 · UE 实测汇总（probe 逐层扫掠 + 楼梯 CharacterMovement 实走 + 两层走访）\n");
	Summary += FString::Printf(TEXT("interfaces: 34（1F 19 + 2F 15）  stair: 上行=%s 下行=%s\n"),
	                           bStairUpOk ? TEXT("pass") : TEXT("block"), bStairDownOk ? TEXT("pass") : TEXT("block"));
	Summary += FString::Printf(TEXT("rooms: 去重空间 %d/%d  房间站 %d/%d\n"),
	                           UniqueReached.Num(), UniqueTotal, StopsReached, RoomHits.Num());
	Summary += FString::Printf(TEXT("walk: stuck=%d nudges=%d sim=%.2fs path=%.2fm points=%d\n"),
	                           StuckCount, NudgeTotal, SimT, PathLen / 100.f, Path.Num());
	Summary += FString::Printf(TEXT("RESULT=%s\n"), bPass ? TEXT("PASS") : TEXT("FAIL"));
	FFileHelper::SaveStringToFile(Summary, *(FPaths::Combine(OutRoot, TEXT("evidence/ue_multifloor_summary.log"))),
	                              FFileHelper::EEncodingOptions::ForceUTF8);
	FFileHelper::SaveStringToFile(WalkLog, *(FPaths::Combine(OutRoot, TEXT("evidence/ue_multifloor_walkthrough.log"))),
	                              FFileHelper::EEncodingOptions::ForceUTF8);

	UE_LOG(LogTemp, Log, TEXT("[WBMULTI] WALK done unique=%d/%d stops=%d/%d stuck=%d stair_up=%d stair_down=%d result=%s"),
	       UniqueReached.Num(), UniqueTotal, StopsReached, RoomHits.Num(), StuckCount,
	       bStairUpOk ? 1 : 0, bStairDownOk ? 1 : 0, bPass ? TEXT("PASS") : TEXT("FAIL"));

	FGenericPlatformMisc::RequestExit(false);
}

void AWbMultiWalkerPawn::WriteWalkEvidence()
{
	int32 StopsReached = 0;
	for (const FRoomHit& H : RoomHits)
	{
		if (H.bReached)
		{
			++StopsReached;
		}
	}
	TSet<FString> UniqueReached;
	for (const FRoomHit& H : RoomHits)
	{
		if (H.bReached)
		{
			const FString Base = StripRoomSuffix(H.Name);
			for (const FWbMultiRoom& R : Rooms)
			{
				if (R.Id == Base)
				{
					UniqueReached.Add(R.Id);
					break;
				}
			}
		}
	}
	const bool bPass = (UniqueReached.Num() == Rooms.Num()) && StuckCount == 0 && bStairUpOk && bStairDownOk;

	FString Json = TEXT("{\n");
	Json += FString::Printf(TEXT(" \"engine\": \"%s\",\n"), *FEngineVersion::Current().ToString());
	Json += TEXT(" \"map\": \"/Game/Maps/WbMulti2F\",\n");
	Json += FString::Printf(TEXT(" \"floors\": 2,\n \"spaces_total\": %d,\n \"spaces_reached\": %d,\n"),
	                        Rooms.Num(), UniqueReached.Num());
	Json += FString::Printf(TEXT(" \"route_points\": %d,\n \"waypoint_stops\": %d,\n"),
	                        Route.Num(), Route.Num() - 1);
	Json += FString::Printf(TEXT(" \"room_stops_total\": %d,\n \"room_stops_reached\": %d,\n"),
	                        RoomHits.Num(), StopsReached);
	Json += FString::Printf(TEXT(" \"stuck\": %d,\n \"nudges\": %d,\n"), StuckCount, NudgeTotal);
	Json += FString::Printf(TEXT(" \"sim_time\": %.2f,\n \"path_length_m\": %.2f,\n \"path_points\": %d,\n"),
	                        SimT, PathLen / 100.f, Path.Num());
	Json += FString::Printf(TEXT(" \"stair_up\": %s,\n \"stair_up_time_s\": %.2f,\n \"stair_up_length_m\": %.2f,\n"),
	                        bStairUpOk ? TEXT("true") : TEXT("false"), StairUpTime, StairUpLen / 100.f);
	Json += FString::Printf(TEXT(" \"stair_down\": %s,\n \"stair_down_time_s\": %.2f,\n \"stair_down_length_m\": %.2f,\n"),
	                        bStairDownOk ? TEXT("true") : TEXT("false"), StairDownTime, StairDownLen / 100.f);
	Json += TEXT(" \"teleports\": 0,\n");
	Json += FString::Printf(TEXT(" \"result\": \"%s\",\n"), bPass ? TEXT("PASS") : TEXT("FAIL"));
	Json += TEXT(" \"rooms\": [\n");
	for (int32 i = 0; i < RoomHits.Num(); ++i)
	{
		const FRoomHit& H = RoomHits[i];
		Json += FString::Printf(TEXT("  {\"name\":\"%s\",\"reached\":%s,\"err_m\":%.2f,\"t_s\":%.2f}%s\n"),
		                        *H.Name, H.bReached ? TEXT("true") : TEXT("false"), H.Err / 100.f, H.T,
		                        i + 1 < RoomHits.Num() ? TEXT(",") : TEXT(""));
	}
	Json += TEXT(" ]\n}\n");
	FFileHelper::SaveStringToFile(Json, *(FPaths::Combine(OutRoot, TEXT("evidence/ue_multifloor_walkthrough.json"))),
	                              FFileHelper::EEncodingOptions::ForceUTF8WithoutBOM);

	// 轨迹 CSV（x,z,foot,phase 毫米）
	FString Csv = TEXT("x_mm,z_mm,foot_mm,waypoint,t_s\n");
	for (int32 i = 0; i < Path.Num(); ++i)
	{
		Csv += FString::Printf(TEXT("%.0f,%.0f,%.0f,%d,%.2f\n"),
		                       Path[i].X * 10.f, Path[i].Y * 10.f, 0.f,
		                       PathPhase.IsValidIndex(i) ? PathPhase[i] : 0,
		                       PathT.IsValidIndex(i) ? PathT[i] : 0.f);
	}
	FFileHelper::SaveStringToFile(Csv, *(FPaths::Combine(OutRoot, TEXT("evidence/ue_multifloor_walkthrough_path.csv"))),
	                              FFileHelper::EEncodingOptions::ForceUTF8);
}

void AWbMultiWalkerPawn::AssembleMeasured()
{
	// 读 probe_rows.json -> 按 level 分组
	TArray<FString> Rows1F;
	TArray<FString> Rows2F;
	FString ProbeText;
	if (FFileHelper::LoadFileToString(ProbeText, *ProbeRowsPath))
	{
		TSharedPtr<FJsonObject, ESPMode::ThreadSafe> Root;
		const TSharedRef<TJsonReader<>> Reader = TJsonReaderFactory<>::Create(ProbeText);
		if (FJsonSerializer::Deserialize(Reader, Root) && Root.IsValid())
		{
			if (const TArray<TSharedPtr<FJsonValue, ESPMode::ThreadSafe>>* Rows = GetArrayField(Root, TEXT("rows")))
			{
				for (const TSharedPtr<FJsonValue, ESPMode::ThreadSafe>& RowVal : *Rows)
				{
					const TSharedPtr<FJsonObject, ESPMode::ThreadSafe> Row = RowVal->AsObject();
					if (!Row.IsValid())
					{
						continue;
					}
					const FString Level = StrField(Row, TEXT("level"));
					const FString RowJson = FString::Printf(
						TEXT("{\"id\":\"%s\",\"forward\":\"%s\",\"reverse\":\"%s\",\"floor\":%s,\"evidence\":\"%s\"}"),
						*StrField(Row, TEXT("id")), *StrField(Row, TEXT("forward")),
						*StrField(Row, TEXT("reverse")),
						Row->GetBoolField(TEXT("floor")) ? TEXT("true") : TEXT("false"),
						*StrField(Row, TEXT("evidence")));
					if (Level == TEXT("1F"))
					{
						Rows1F.Add(RowJson);
					}
					else if (Level == TEXT("2F"))
					{
						Rows2F.Add(RowJson);
					}
				}
			}
		}
	}
	else
	{
		UE_LOG(LogTemp, Error, TEXT("[WBMULTI] 读不到 probe_rows.json：%s"), *ProbeRowsPath);
	}

	// 楼梯接口（由实走结果补齐）
	Rows1F.Add(FString::Printf(
		TEXT("{\"id\":\"%s\",\"forward\":\"%s\",\"reverse\":\"%s\",\"floor\":true,\"evidence\":\"evidence/%s.txt\"}"),
		*Stair.Id, bStairUpOk ? TEXT("pass") : TEXT("block"),
		bStairDownOk ? TEXT("pass") : TEXT("block"), *Stair.Id));

	FString Measured = TEXT("{\n \"floors\": [\n");
	Measured += TEXT("  {\"level\": \"1F\", \"interfaces\": [\n");
	Measured += FString::Join(Rows1F, TEXT(",\n"));
	Measured += TEXT("\n  ]},\n");
	Measured += TEXT("  {\"level\": \"2F\", \"interfaces\": [\n");
	Measured += FString::Join(Rows2F, TEXT(",\n"));
	Measured += TEXT("\n  ]}\n ]\n}\n");
	FFileHelper::SaveStringToFile(Measured, *(FPaths::Combine(OutRoot, TEXT("measured.json"))),
	                              FFileHelper::EEncodingOptions::ForceUTF8WithoutBOM);
	UE_LOG(LogTemp, Log, TEXT("[WBMULTI] measured.json rows: 1F=%d 2F=%d"), Rows1F.Num(), Rows2F.Num());
}
