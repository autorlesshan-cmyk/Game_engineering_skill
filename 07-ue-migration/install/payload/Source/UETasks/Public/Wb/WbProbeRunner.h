#pragma once

#include "CoreMinimal.h"
#include "GameFramework/Actor.h"
#include "WbProbeRunner.generated.h"

class FJsonObject;

/**
 * UE 关卡白盒的运行时测量器（对应 Unity 侧 WbRooms.cs）。
 *
 * 放在 /Game/Maps/Wb5F 关卡里（由 scripts/build_floor.py 生成关卡时一并放置），
 * 用 -game -wbprobe 启动后：
 *   1. 读同一份 plan.json（路径 WB_UE_PLAN，默认 ~/Desktop/ue-whitebox-skill/plan.json）；
 *   2. 对 22 个接口逐个做双向胶囊扫掠 + 落脚面射线，写 measured.json + evidence/5F-*.txt；
 *   3. 10 道实墙反向自检（必须 block），写 evidence/5F-SOLID-selftest.txt；
 *   4. 生成 AWbWalkerPawn 从入户连续走访 15 个房间（无传送），写 walkthrough.log/json。
 *
 * 单位：plan.json 为毫米，UE 世界 1uu=1cm，全部坐标 /10 换算；探测参数与 Unity 一致
 * （胶囊 r=0.30m 半高 0.30m、中心高 0.90m、起止=墙中心线±0.65m）。
 */
UCLASS()
class UETASKS_API AWbProbeRunner : public AActor
{
	GENERATED_BODY()

public:
	AWbProbeRunner();

	virtual void BeginPlay() override;
	virtual void Tick(float DeltaSeconds) override;

	/** 执行测量（22 接口 + 10 实墙自检），写 measured.json 与 evidence/。 */
	void RunMeasurement();

	/** 测量完成后生成走访角色。 */
	void SpawnWalker();

	FString OutRoot;   // 输出根目录（WB_UE_OUT 覆盖）
	FString PlanPath;  // plan.json 路径（WB_UE_PLAN 覆盖）

	int32 TickCount = 0;
	bool bEnabled = false;
	bool bRan = false;
	bool bMeasurementOk = false;
};
