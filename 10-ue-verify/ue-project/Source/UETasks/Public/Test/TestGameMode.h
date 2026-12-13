#pragma once

#include "CoreMinimal.h"
#include "GameFramework/GameModeBase.h"
#include "TestGameMode.generated.h"

/**
 * 打包运行入口（v1.6.0）。
 *
 * 为什么需要它：`ARuntimeTestRunnerFull` 是作为 Actor 放进 TestMap 的，编辑器 `-game` 一定能跑到；
 * 但打包（cook）路径下关卡里的测试 Actor 可能被优化/剥离（实测 run2 cook 出来的 TestMap.umap
 * 只有 861 字节，地图里的 runner 没了）。打包验证不能依赖"地图里烘焙的测试 Actor"。
 *
 * 用法：打包后的可执行文件加 `-btpackagedtest`，游戏开始（StartPlay）时由 GameMode 在关卡里
 * spawn 一个 RuntimeTestRunnerFull 并配置树/时长——不依赖地图里有没有预放置的 runner。
 * 没带这个 flag 时行为与 AGameModeBase 完全一致（编辑器 `-game` 验证不受影响）。
 */
UCLASS()
class UETASKS_API AUTTestGameMode : public AGameModeBase
{
    GENERATED_BODY()

public:
    AUTTestGameMode();

    virtual void StartPlay() override;

private:
    /** spawn 一个 RuntimeTestRunnerFull（地图里已有则跳过），Tag 只用于日志。 */
    void SpawnFullRunner(class UWorld* World, const TCHAR* TreePath, float RunSeconds, const TCHAR* Tag);
};
