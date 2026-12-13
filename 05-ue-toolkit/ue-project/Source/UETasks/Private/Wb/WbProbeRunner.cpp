#include "Wb/WbProbeRunner.h"
#include "Wb/WbWalkerPawn.h"

#include "Engine/World.h"
#include "Engine/Engine.h"
#include "GameFramework/Actor.h"
#include "Misc/FileHelper.h"
#include "Misc/Paths.h"
#include "Misc/CommandLine.h"
#include "Misc/EngineVersion.h"
#include "HAL/PlatformProcess.h"
#include "HAL/FileManager.h"
#include "Dom/JsonObject.h"
#include "Serialization/JsonReader.h"
#include "Serialization/JsonSerializer.h"
#include "CollisionShape.h"
#include "EngineUtils.h"
#include "Engine/StaticMeshActor.h"

namespace
{
// 与 Unity WbRooms.cs 一致的探测常量（mm -> cm）
const float PROBE_RADIUS = 30.f;   // 300 mm
const float PROBE_HALF = 30.f;     // 胶囊半高 300 mm
const float PROBE_HEIGHT = 90.f;   // 探测中心高 900 mm
const float CLEARANCE = 65.f;      // 起止 = 墙中心线 ± 650 mm

// spec.py SOLID：10 道实墙反向自检（必须 block）。axisX=true 表示墙沿 X（探测沿 Y）。
struct FSolidProbe
{
	const TCHAR* Name;
	bool bAxisX;
	float Line; // mm 墙中心线
	float At;   // mm 沿墙方向取样点
};
const FSolidProbe Solids[] = {
	{ TEXT("EXT-S-low 南外墙"),  true,  -875.f,  3000.f },
	{ TEXT("EXT-N-up 北外墙"),   true,  22172.f, 4000.f },
	{ TEXT("EXT-W-up 西外墙"),   false, 1746.f,  17000.f },
	{ TEXT("EXT-E-up 东外墙"),   false, 7732.f,  16000.f },
	{ TEXT("EXT-E-mid 东外墙"),  false, 14745.f, 5000.f },
	{ TEXT("INT-livN 客厅北墙"), true,  9822.f,  4000.f },
	{ TEXT("INT-kidW1 儿童房西"),false, 6474.f,  12000.f },
	{ TEXT("INT-washN 洗手区北"),true,  8530.f,  13000.f },
	{ TEXT("INT-kitN 厨房北"),   true,  2948.f,  12000.f },
	{ TEXT("INT-gamW 电竞房西"), false, 11589.f, 4000.f },
};

FString EnsureDir(const FString& Dir)
{
	IFileManager::Get().MakeDirectory(*Dir, /*Tree=*/true);
	return Dir;
}
}

AWbProbeRunner::AWbProbeRunner()
{
	PrimaryActorTick.bCanEverTick = true;
}

void AWbProbeRunner::BeginPlay()
{
	Super::BeginPlay();
	// 仅当命令行带 -wbprobe 时执行（放行其他用途的 -game 启动）
	bEnabled = FParse::Param(FCommandLine::Get(), TEXT("wbprobe"));
	if (!bEnabled)
	{
		SetActorTickEnabled(false);
		return;
	}

	OutRoot = FPlatformMisc::GetEnvironmentVariable(TEXT("WB_UE_OUT"));
	if (OutRoot.IsEmpty())
	{
		OutRoot = FPaths::Combine(FPlatformProcess::UserHomeDir(), TEXT("Desktop/ue-whitebox-skill"));
	}
	PlanPath = FPlatformMisc::GetEnvironmentVariable(TEXT("WB_UE_PLAN"));
	if (PlanPath.IsEmpty())
	{
		PlanPath = FPaths::Combine(OutRoot, TEXT("plan.json"));
	}
	UE_LOG(LogTemp, Log, TEXT("[WBPROBE] enabled, out=%s plan=%s"), *OutRoot, *PlanPath);
}

void AWbProbeRunner::Tick(float DeltaSeconds)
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

void AWbProbeRunner::RunMeasurement()
{
	UWorld* World = GetWorld();
	const FString EvDir = EnsureDir(FPaths::Combine(OutRoot, TEXT("evidence")));

	// 诊断：本关卡的静态网格体数量（70 墙块 + 玻璃 + 楼板）
	int32 StaticMeshActors = 0;
	for (TActorIterator<AStaticMeshActor> It(World); It; ++It)
	{
		++StaticMeshActors;
	}
	UE_LOG(LogTemp, Log, TEXT("[WBPROBE] DIAG static_mesh_actors=%d"), StaticMeshActors);

	// ---- 读 plan.json（与 Unity 侧同一份冻结清单） ----
	FString JsonText;
	TArray<TSharedPtr<FJsonValue, ESPMode::ThreadSafe>> Rows;
	if (!FFileHelper::LoadFileToString(JsonText, *PlanPath))
	{
		UE_LOG(LogTemp, Error, TEXT("[WBPROBE] FATAL: cannot read plan.json at %s"), *PlanPath);
		return;
	}
	TSharedPtr<FJsonValue, ESPMode::ThreadSafe> RootValue;
	TArray<TSharedPtr<FJsonValue, ESPMode::ThreadSafe>>* RowsPtr = &Rows;
	const TSharedRef<TJsonReader<>> Reader = TJsonReaderFactory<>::Create(JsonText);
	if (!FJsonSerializer::Deserialize(Reader, RootValue) || !RootValue.IsValid()
		|| !RootValue->TryGetArray(RowsPtr))
	{
		UE_LOG(LogTemp, Error, TEXT("[WBPROBE] FATAL: plan.json is not a JSON array"));
		return;
	}

	// ---- 10 道实墙反向自检 ----
	{
		FString SolidLog = TEXT("实墙反向自检（必须全部 block）\n");
		int32 Ok = 0;
		for (const FSolidProbe& S : Solids)
		{
			const FVector Center(S.bAxisX ? S.At / 10.f : S.Line / 10.f,
			                    S.bAxisX ? S.Line / 10.f : S.At / 10.f, PROBE_HEIGHT);
			const FVector Dir = S.bAxisX ? FVector(0.f, 1.f, 0.f) : FVector(1.f, 0.f, 0.f);
			FHitResult Hit;
			FCollisionQueryParams Params(SCENE_QUERY_STAT(WbSolid), false, this);
			const bool bHit = World->SweepSingleByChannel(Hit, Center - Dir * CLEARANCE, Center + Dir * CLEARANCE,
				FQuat::Identity, ECC_Pawn, FCollisionShape::MakeCapsule(PROBE_RADIUS, PROBE_HALF), Params);
			if (bHit) { ++Ok; }
			const FString Blocker = bHit ? FString::Printf(TEXT("%s @%.2f"), *GetNameSafe(Hit.GetActor()), Hit.Distance) : TEXT("-");
			SolidLog += FString::Printf(TEXT("%s %s (expect block) hit=%s @(%.2f,%.2f)\n"),
				S.Name, bHit ? TEXT("block") : TEXT("LEAK"), *Blocker, Center.X, Center.Y);
			UE_LOG(LogTemp, Log, TEXT("[WBPROBE] SOLID %s -> %s"), S.Name, bHit ? TEXT("block") : TEXT("LEAK"));
		}
		SolidLog += FString::Printf(TEXT("合计 %d/%d 判阻挡\n"), Ok, static_cast<int32>(UE_ARRAY_COUNT(Solids)));
		FFileHelper::SaveStringToFile(SolidLog, *(EvDir / TEXT("5F-SOLID-selftest.txt")), FFileHelper::EEncodingOptions::ForceUTF8);
		UE_LOG(LogTemp, Log, TEXT("[WBPROBE] 实墙自检 %d/%d"), Ok, static_cast<int32>(UE_ARRAY_COUNT(Solids)));
	}

	// ---- 22 接口双向实测 ----
	TArray<FString> OutRows;
	UE_LOG(LogTemp, Log, TEXT("[WBPROBE] plan rows parsed=%d json_len=%d"), Rows.Num(), JsonText.Len());
	for (const TSharedPtr<FJsonValue, ESPMode::ThreadSafe>& RowVal : *RowsPtr)
	{
		const TSharedPtr<FJsonObject, ESPMode::ThreadSafe> Row = RowVal->AsObject();
		const FString Id = Row->GetStringField(TEXT("id"));
		const FString Level = Row->GetStringField(TEXT("level"));
		const FString Expect = Row->GetStringField(TEXT("expect"));
		const TSharedPtr<FJsonObject, ESPMode::ThreadSafe> Probe = Row->GetObjectField(TEXT("probe"));
		const FString Axis = Probe->GetStringField(TEXT("axis"));
		const double Line = Probe->GetNumberField(TEXT("line"));
		const double At = Probe->GetNumberField(TEXT("at"));
		const double Width = Probe->GetNumberField(TEXT("width"));
		const double Radius = Probe->GetNumberField(TEXT("radius"));
		const double Height = Probe->GetNumberField(TEXT("height"));
		const double Clear = Probe->GetNumberField(TEXT("clearance"));

		const bool bAxisX = Axis == TEXT("x");
		const float LineCm = static_cast<float>(Line) / 10.f;
		const float AtCm = static_cast<float>(At) / 10.f;
		const float HeightCm = static_cast<float>(Height) / 10.f;
		const float ClearCm = static_cast<float>(Clear) / 10.f;
		const float RadiusCm = static_cast<float>(Radius) / 10.f;
		const FVector Center(bAxisX ? AtCm : LineCm, bAxisX ? LineCm : AtCm, HeightCm);
		const FVector Dir = bAxisX ? FVector(0.f, 1.f, 0.f) : FVector(1.f, 0.f, 0.f);

		FCollisionQueryParams Params(SCENE_QUERY_STAT(WbProbe), false, this);
		FHitResult HitF, HitR;
		const bool bHitF = World->SweepSingleByChannel(HitF, Center - Dir * ClearCm, Center + Dir * ClearCm,
			FQuat::Identity, ECC_Pawn, FCollisionShape::MakeCapsule(RadiusCm, RadiusCm), Params);
		const bool bHitR = World->SweepSingleByChannel(HitR, Center + Dir * ClearCm, Center - Dir * ClearCm,
			FQuat::Identity, ECC_Pawn, FCollisionShape::MakeCapsule(RadiusCm, RadiusCm), Params);

		// 落脚面：从 2m 高往下打 4m（Unity 同款判定：任何命中都算有支撑）
		FHitResult FloorHit;
		FCollisionQueryParams FloorParams(SCENE_QUERY_STAT(WbFloor), false, this);
		const bool bFloor = World->LineTraceSingleByChannel(FloorHit,
			FVector(Center.X, Center.Y, 200.f), FVector(Center.X, Center.Y, -200.f), ECC_Visibility, FloorParams);

		const FString F = bHitF ? TEXT("block") : TEXT("pass");
		const FString R = bHitR ? TEXT("block") : TEXT("pass");
		const FString AxisDesc = bAxisX ? TEXT("墙沿X(探测沿Z)") : TEXT("墙沿Z(探测沿X)");
		const FString HitFDesc = bHitF ? FString::Printf(TEXT("%s @%.3f"), *GetNameSafe(HitF.GetActor()), HitF.Distance) : TEXT("-");
		const FString HitRDesc = bHitR ? FString::Printf(TEXT("%s @%.3f"), *GetNameSafe(HitR.GetActor()), HitR.Distance) : TEXT("-");

		const FString EvTxt = FString::Printf(
			TEXT("%s\naxis=%s  墙中心线=%.3fm  洞口中心=%.3fm  洞口宽=%.3fm\n")
			TEXT("探测: CapsuleSweep r=%.3f z=%.3f 起止=中心±%.3fm\n")
			TEXT("forward=%s  reverse=%s  floor=%s\n")
			TEXT("forward hit=%s\nreverse hit=%s\nexpect=%s\n"),
			*Id, *AxisDesc, Line / 1000.0, At / 1000.0, Width / 1000.0,
			Radius / 1000.0, Height / 1000.0, Clear / 1000.0,
			*F, *R, bFloor ? TEXT("true") : TEXT("false"),
			*HitFDesc, *HitRDesc, *Expect);
		FFileHelper::SaveStringToFile(EvTxt, *(EvDir / FString::Printf(TEXT("%s.txt"), *Id)), FFileHelper::EEncodingOptions::ForceUTF8);

		OutRows.Add(FString::Printf(
			TEXT("{\"level\":\"%s\",\"id\":\"%s\",\"forward\":\"%s\",\"reverse\":\"%s\",\"floor\":%s,\"evidence\":\"evidence/%s.txt\"}"),
			*Level, *Id, *F, *R, bFloor ? TEXT("true") : TEXT("false"), *Id));
		UE_LOG(LogTemp, Log, TEXT("[WBPROBE] %s forward=%s reverse=%s floor=%s expect=%s"),
			*Id, *F, *R, bFloor ? TEXT("true") : TEXT("false"), *Expect);
	}

	const FString Measured = FString::Printf(TEXT("[\n%s\n]\n"), *FString::Join(OutRows, TEXT(",\n")));
	FFileHelper::SaveStringToFile(Measured, *(OutRoot / TEXT("measured.json")), FFileHelper::EEncodingOptions::ForceUTF8WithoutBOM);
	UE_LOG(LogTemp, Log, TEXT("[WBPROBE] %d interfaces -> %s"), OutRows.Num(), *OutRoot);
	bMeasurementOk = OutRows.Num() == 22;
}

void AWbProbeRunner::SpawnWalker()
{
	// 图纸坐标 (8977,13400)mm = 室外公共走道（入户门 D01 北侧）；脚底 10cm + 胶囊半高 90cm
	const FVector SpawnLoc(897.7f, 1340.0f, 100.0f);
	FActorSpawnParameters Params;
	Params.SpawnCollisionHandlingOverride = ESpawnActorCollisionHandlingMethod::AdjustIfPossibleButAlwaysSpawn;
	AWbWalkerPawn* Walker = GetWorld()->SpawnActor<AWbWalkerPawn>(AWbWalkerPawn::StaticClass(), SpawnLoc, FRotator::ZeroRotator, Params);
	if (Walker)
	{
		Walker->OutDir = OutRoot;
		UE_LOG(LogTemp, Log, TEXT("[WBPROBE] walker spawned at %s"), *SpawnLoc.ToString());
	}
	else
	{
		UE_LOG(LogTemp, Error, TEXT("[WBPROBE] FATAL: failed to spawn walker"));
	}
}
