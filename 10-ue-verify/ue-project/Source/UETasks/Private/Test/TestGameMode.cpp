#include "Test/TestGameMode.h"
#include "Test/ArtWiringProbe.h"
#include "Test/SkeletalSocketProbe.h"
#include "Test/RuntimeTestRunnerFull.h"
#include "Engine/World.h"
#include "EngineUtils.h"
#include "Kismet/GameplayStatics.h"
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
    /** v1.9.0：animEnd 真实动画时钟运行开关（同 animEnd 树，跑 12s 观察 2 次完整施放） */
    const TCHAR* RealAnimFlag = TEXT("btrealanim");
    const TCHAR* RealAnimTree = TEXT("/Game/AI/BT_MonsterAnimEnd.BT_MonsterAnimEnd");
    constexpr float RealAnimSeconds = 12.f;
    /** v1.9.0：骨骼 Socket 跟随探针开关（SK_Archer + AS_Combo_02） */
    const TCHAR* RealSocketFlag = TEXT("realsocketprobe");
    /** v1.9.0：模拟时钟回退证据（BT_MonsterFull 未配置 AnimSequence -> clock=simulated） */
    const TCHAR* SimFallbackFlag = TEXT("btsimulatedfallback");
    const TCHAR* SimFallbackTree = TEXT("/Game/AI/BT_MonsterFull.BT_MonsterFull");
    constexpr float SimFallbackSeconds = 5.f;
}

AUTTestGameMode::AUTTestGameMode()
{
    PrimaryActorTick.bCanEverTick = false;
}

void AUTTestGameMode::StartPlay()
{
    Super::StartPlay();

    if (!FParse::Param(FCommandLine::Get(), PackagedTestFlag) &&
        !FParse::Param(FCommandLine::Get(), ArtProbeFlag) &&
        !FParse::Param(FCommandLine::Get(), RealAnimFlag) &&
        !FParse::Param(FCommandLine::Get(), RealSocketFlag) &&
        !FParse::Param(FCommandLine::Get(), SimFallbackFlag))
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

    // v1.9.0：骨骼 Socket 跟随探针：-realsocketprobe（~6s 采样完自行退出）
    if (FParse::Param(FCommandLine::Get(), RealSocketFlag))
    {
        bool bHasProbeInMap = false;
        for (TActorIterator<ASkeletalSocketProbe> It(World); It; ++It)
        {
            bHasProbeInMap = true;
        }
        if (bHasProbeInMap)
        {
            UE_LOG(LogTemp, Log, TEXT("[TEST] realsocketprobe: probe already in map, skip spawn"));
        }
        else
        {
            FActorSpawnParameters SocketParams;
            SocketParams.SpawnCollisionHandlingOverride = ESpawnActorCollisionHandlingMethod::AlwaysSpawn;
            ASkeletalSocketProbe* Probe = World->SpawnActor<ASkeletalSocketProbe>(
                ASkeletalSocketProbe::StaticClass(), FVector(0.f, -600.f, 0.f), FRotator::ZeroRotator, SocketParams);
            UE_LOG(LogTemp, Log, TEXT("[TEST] realsocketprobe: spawned probe=%d"), Probe ? 1 : 0);
        }
    }

    // v1.9.0：animEnd 真实动画时钟运行（BT_MonsterAnimEnd 节点已配置 AnimSequence=AS_Combo_02）
    if (FParse::Param(FCommandLine::Get(), RealAnimFlag))
    {
        SpawnFullRunner(World, RealAnimTree, RealAnimSeconds, TEXT("realanim"));
    }

    // v1.9.0：模拟时钟回退证据（树里没有 AnimSequence -> 必须回退 clock=simulated）
    if (FParse::Param(FCommandLine::Get(), SimFallbackFlag))
    {
        SpawnFullRunner(World, SimFallbackTree, SimFallbackSeconds, TEXT("simulated-fallback"));
    }

    if (!FParse::Param(FCommandLine::Get(), PackagedTestFlag))
    {
        return;
    }

    // 打包验证入口（地图里已经放了 runner 就别重复 spawn）
    SpawnFullRunner(World, PackagedTestTree, PackagedTestSeconds, TEXT("packaged run"));
}

void AUTTestGameMode::SpawnFullRunner(UWorld* World, const TCHAR* TreePath, float RunSeconds, const TCHAR* Tag)
{
    bool bHasRunnerInMap = false;
    for (TActorIterator<ARuntimeTestRunnerFull> It(World); It; ++It)
    {
        bHasRunnerInMap = true;
    }
    if (bHasRunnerInMap)
    {
        UE_LOG(LogTemp, Log, TEXT("[TEST] %s: runner already in map, skip spawn"), Tag);
        return;
    }

    // 注意：世界已经 BeginPlay，普通 SpawnActor 会立刻跑 BeginPlay（用的是默认 TreePath）。
    // 必须先 SpawnActorDeferred 配置参数，再 FinishSpawning 触发 BeginPlay。
    const FTransform SpawnTransform(FVector::ZeroVector);
    ARuntimeTestRunnerFull* Runner = World->SpawnActorDeferred<ARuntimeTestRunnerFull>(
        ARuntimeTestRunnerFull::StaticClass(), SpawnTransform, nullptr, nullptr,
        ESpawnActorCollisionHandlingMethod::AlwaysSpawn);
    if (!Runner)
    {
        UE_LOG(LogTemp, Error, TEXT("[TEST] %s: spawn runner failed"), Tag);
        return;
    }

    Runner->ConfigureForRun(TreePath, RunSeconds);
    UGameplayStatics::FinishSpawningActor(Runner, SpawnTransform);
    UE_LOG(LogTemp, Log, TEXT("[TEST] %s: spawned runner tree=%s runSeconds=%.1f"), Tag, TreePath, RunSeconds);
}
