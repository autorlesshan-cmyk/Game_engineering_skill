#pragma once

#include "CoreMinimal.h"
#include "Components/SceneComponent.h"
#include "Engine/StaticMeshSocket.h"
#include "ArtWiring.generated.h"

/**
 * UE 版美术接入最小接线层（对应 Unity 侧 unity/ArtWiring.cs）。
 *
 * 三件事在 UE 里的等价物：
 *   VisibilityGate  -> SetActorHiddenInGame + 只显现一次的状态门（FVisibilityState）
 *   AttachmentPoint -> USceneComponent::AttachToComponent(..., SocketName, SnapToTarget)
 *   PoolReset       -> 隐藏 + 复位相对变换 + 清空覆盖材质
 *
 * 运行期验证见 AArtWiringProbe（Source/UETasks/Private/Test/ArtWiringProbe.cpp）：
 *   挂点随父组件变换跟随、就绪前可见帧数=0 且只显现一次。
 */

/** 可见性状态。用 USTRUCT 按引用传递（对应 Unity 里用 class 而不是 struct 的原因）。 */
USTRUCT(BlueprintType)
struct UETASKS_API FArtVisibilityState
{
	GENERATED_BODY()

	/** 是否已经显现过一次；门只允许一次显现。 */
	UPROPERTY(BlueprintReadOnly, Category = "ArtWiring")
	bool bApplied = false;
};

/** 挂点参数（对应 Unity AttachmentPoint 的 LocalOffset / LocalRotation / Scale）。 */
USTRUCT(BlueprintType)
struct UETASKS_API FArtAttachmentParams
{
	GENERATED_BODY()

	/** 目标 Socket 名。留空表示挂到组件根。 */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "ArtWiring")
	FName SocketName = NAME_None;

	/** 相对 Socket 的额外偏移（cm）。 */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "ArtWiring")
	FVector LocalOffset = FVector::ZeroVector;

	/** 相对 Socket 的额外旋转。 */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "ArtWiring")
	FRotator LocalRotation = FRotator::ZeroRotator;

	/** 额外缩放。 */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "ArtWiring")
	FVector LocalScale = FVector::OneVector;
};

/**
 * 美术接线静态工具：可见性时序门、挂点、池复位。
 * 全部纯 C++ 可测（不依赖蓝图），运行期证据由 AArtWiringProbe 产出。
 */
UCLASS(BlueprintType)
class UETASKS_API UArtWiringLibrary : public UBlueprintFunctionLibrary
{
	GENERATED_BODY()

public:
	/**
	 * 可见性门第 1 步：创建/入场时调用。
	 * 立即隐藏 Actor，并返回其原始可见状态（供 Apply 恢复，而不是一律打开）。
	 * 返回 true 表示 Actor 原本可见（就绪后应当显现）。
	 */
	UFUNCTION(BlueprintCallable, Category = "ArtWiring|Visibility")
	static bool CaptureAndHide(AActor* Actor);

	/**
	 * 可见性门第 2 步：资源就绪后调用；只应生效一次。
	 * 返回是否真的发生了一次状态应用（第二次及以后调用返回 false）。
	 * 恢复的是「原始可见状态」：原本就隐藏的 Actor 不会被错误地打开。
	 */
	UFUNCTION(BlueprintCallable, Category = "ArtWiring|Visibility")
	static bool ApplyVisibility(UPARAM(ref) FArtVisibilityState& State, AActor* Actor, bool bOriginalVisible);

	/**
	 * 挂点：把 Prop 组件挂到 Parent 组件的指定 Socket 上（对应 Unity AttachmentPoint.Sync）。
	 * 采用 UE 标准挂载规则 SnapToTarget：Prop 立即吸附到 Socket 的相对变换，
	 * 之后随 Parent 组件变换逐帧跟随——这是 UE 里"武器挂手、背包挂背"的生产做法。
	 * 返回 false 表示挂载失败（组件为空或 Socket 不存在）。
	 */
	UFUNCTION(BlueprintCallable, Category = "ArtWiring|Attachment")
	static bool AttachToSocket(USceneComponent* Prop, USceneComponent* Parent, FName SocketName);

	/** 查询某组件当前可用的 Socket 名列表（打印/校验用）。 */
	UFUNCTION(BlueprintCallable, Category = "ArtWiring|Attachment")
	static TArray<FName> ListSockets(const USceneComponent* Component);

	/**
	 * 池化对象复位（对应 Unity PoolReset）：回池先隐藏、复位相对变换、清空覆盖材质。
	 * 从池里拿出来的第一帧仍应走 CaptureAndHide -> ApplyVisibility 时序。
	 */
	UFUNCTION(BlueprintCallable, Category = "ArtWiring|Pool")
	static void PoolReset(USceneComponent* Component, bool bRestoreRelativeTransform = true);
};
