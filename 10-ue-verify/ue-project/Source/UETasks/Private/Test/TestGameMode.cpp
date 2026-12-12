#include "Test/TestGameMode.h"
#include "Test/ArtWiringProbe.h"
#include "Test/RuntimeTestRunnerFull.h"
#include "Engine/World.h"
#include "EngineUtils.h"
#include "Misc/CommandLine.h"

namespace
{
    /** 打包运行验证开关：命令行出现 -btpackagedtest 时才自动 spawn runner */
    const TCHAR* PackagedTestFlag = TEXT("btpackagedtest");
    /** 打包运行验证默认树：animEnd 动画覆盖（与 L3 证据同一棵树） */
    const TCHAR* PackagedTestTree = TEXT("/Game/AI/BT_MonsterAnimEnd.BT_MonsterAnimEnd");
    constexpr float PackagedTestSeconds = 8.f;
    /** 美术接线探针开关：命令行出现 -artprobe 时 spawn（Socket 挂点跟随 + 可见性时序） */
    const TCHAR* ArtProbeFlag = TEXT("artprobe");
}

AUTTestGameMode::AUTTestGameMode()
{
    PrimaryActorTick.bCanEverTick = false;
}

void AUTTestGameMode::StartPlay()
{
    Super::StartPlay();

    if (!FParse::Param(FCommandLine::Get(), PackagedTestFlag) &&
        !FParse::Param(FCommandLine::Get(), ArtProbeFlag))
    {
        return;
    }

    UWorld* World = GetWorld();
    if (!World)
    {
        UE_LOG(LogTemp, Error, TEXT("[TEST] packaged run: no world"));
        return;
    }

    // 美术接线探针：-artprobe（Socket 挂点跟随 + 可见性时序，~1.6s 后自行退出）
    if (FParse::Param(FCommandLine::Get(), ArtProbeFlag))
    {
        bool bHasProbeInMap = false;
        for (TActorIterator<AArtWiringProbe> It(World); It; ++It)
        {
            bHasProbeInMap = true;
        }
        if (bHasProbeInMap)
        {
            UE_LOG(LogTemp, Log, TEXT("[TEST] artprobe: probe already in map, skip spawn"));
        }
        else
        {
            FActorSpawnParameters ArtParams;
            ArtParams.SpawnCollisionHandlingOverride = ESpawnActorCollisionHandlingMethod::AlwaysSpawn;
            AArtWiringProbe* Probe = World->SpawnActor<AArtWiringProbe>(
                AArtWiringProbe::StaticClass(), FVector::ZeroVector, FRotator::ZeroRotator, ArtParams);
            UE_LOG(LogTemp, Log, TEXT("[TEST] artprobe: spawned probe=%d"), Probe ? 1 : 0);
        }
    }

    if (!FParse::Param(FCommandLine::Get(), PackagedTestFlag))
    {
        return;
    }

    // 地图里已经放了 runner（编辑器路径）就别重复 spawn
    bool bHasRunnerInMap = false;
    for (TActorIterator<ARuntimeTestRunnerFull> It(World); It; ++It)
    {
        bHasRunnerInMap = true;
    }
    if (bHasRunnerInMap)
    {
        UE_LOG(LogTemp, Log, TEXT("[TEST] packaged run: runner already in map, skip spawn"));
        return;
    }

    FActorSpawnParameters Params;
    Params.SpawnCollisionHandlingOverride = ESpawnActorCollisionHandlingMethod::AlwaysSpawn;
    ARuntimeTestRunnerFull* Runner = World->SpawnActor<ARuntimeTestRunnerFull>(
        ARuntimeTestRunnerFull::StaticClass(), FVector::ZeroVector, FRotator::ZeroRotator, Params);
    if (!Runner)
    {
        UE_LOG(LogTemp, Error, TEXT("[TEST] packaged run: spawn runner failed"));
        return;
    }

    Runner->ConfigureForRun(PackagedTestTree, PackagedTestSeconds);
    UE_LOG(LogTemp, Log, TEXT("[TEST] packaged run: spawned runner tree=%s runSeconds=%.1f"),
        PackagedTestTree, PackagedTestSeconds);
}
