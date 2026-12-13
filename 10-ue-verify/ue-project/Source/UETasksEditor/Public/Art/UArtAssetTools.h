#pragma once

#include "CoreMinimal.h"
#include "UArtAssetTools.generated.h"

#if WITH_EDITOR
/** 静态网格结构统计（供 Python 结构统计输出）。 */
USTRUCT(BlueprintType)
struct UETASKSEDITOR_API FArtMeshStats
{
	GENERATED_BODY()

	UPROPERTY(BlueprintReadOnly, Category = "ArtAssetTools")
	int32 Triangles = 0;

	UPROPERTY(BlueprintReadOnly, Category = "ArtAssetTools")
	int32 Vertices = 0;

	UPROPERTY(BlueprintReadOnly, Category = "ArtAssetTools")
	int32 MaterialSlots = 0;

	UPROPERTY(BlueprintReadOnly, Category = "ArtAssetTools")
	int32 LODs = 0;

	UPROPERTY(BlueprintReadOnly, Category = "ArtAssetTools")
	TArray<FString> Sockets;
};

/**
 * 骨骼网格结构统计（v1.9.0，真实 FBX 导入后验证骨骼数 / Socket）。
 */
USTRUCT(BlueprintType)
struct UETASKSEDITOR_API FArtSkeletalMeshStats
{
	GENERATED_BODY()

	UPROPERTY(BlueprintReadOnly, Category = "ArtAssetTools")
	int32 Bones = 0;

	UPROPERTY(BlueprintReadOnly, Category = "ArtAssetTools")
	int32 Sockets = 0;

	UPROPERTY(BlueprintReadOnly, Category = "ArtAssetTools")
	FString SkeletonPath;

	/** 每个 Socket 一行：Name|Bone|RelLoc|RelRot */
	UPROPERTY(BlueprintReadOnly, Category = "ArtAssetTools")
	TArray<FString> SocketDetails;

	/** 骨骼名（按 RefSkeleton 顺序，供导入证据比对 94/97 这类差异）。 */
	UPROPERTY(BlueprintReadOnly, Category = "ArtAssetTools")
	TArray<FString> BoneNames;
};

/**
 * 动画序列结构统计（v1.9.0）：长度 / 帧数 / 帧率 / 骨骼。
 */
USTRUCT(BlueprintType)
struct UETASKSEDITOR_API FArtAnimStats
{
	GENERATED_BODY()

	UPROPERTY(BlueprintReadOnly, Category = "ArtAssetTools")
	float Length = 0.f;

	UPROPERTY(BlueprintReadOnly, Category = "ArtAssetTools")
	int32 Frames = 0;

	UPROPERTY(BlueprintReadOnly, Category = "ArtAssetTools")
	float FrameRate = 0.f;

	UPROPERTY(BlueprintReadOnly, Category = "ArtAssetTools")
	int32 TrackBones = 0;

	UPROPERTY(BlueprintReadOnly, Category = "ArtAssetTools")
	FString SkeletonPath;
};

/**
 * 编辑器侧美术接入工具（Python 可调，仅编辑器构建存在）。
 *
 * 职责：
 *  - EnsureTestCube()：保证 /Game/AI/SM_TestCube 存在（100x100x100 cm 立方体，
 *    12 三角面），并在其上确保 Socket "Sock_Prop"（相对位置 0,0,100、相对旋转 0,0,45）。
 *    运行期 AArtWiringProbe 加载该资产验证「挂点=Socket 跟随父组件变换」，
 *    同时给 Data Validation 与结构统计提供真实的静态网格样本。
 *    幂等：已存在则只补齐 Socket，不重建几何。
 *  - GetStaticMeshStats()：三角面/顶点/材质槽/LOD/Socket 统计（Python 的
 *    EditorStaticMeshLibrary 没有三角面接口，由 C++ 直接取）。
 *  - v1.9.0 真实骨骼资产：
 *    GetSkeletalMeshStats() / GetAnimSequenceStats()：导入后骨骼数、Socket、动画长度/帧数；
 *    EnsureSocketOnSkeletalMesh()：在骨骼网格上创建/校准骨骼 Socket（如 WeaponSocket@hand_r）；
 *    ConfigureAnimEndTree()：把 AnimSequence 软引用 + animEnd/Duration/RetractDuration
 *    写进行为树里的 BTTask_CastSkill 节点并保存（运行期日志 clock=real 的资产侧来源）。
 */
UCLASS()
class UETASKSEDITOR_API UArtAssetTools : public UObject
{
	GENERATED_BODY()

public:
	/** 确保测试立方体 + Socket 存在，返回资产对象路径（如 /Game/AI/SM_TestCube.SM_TestCube）。 */
	UFUNCTION(BlueprintCallable, Category = "ArtAssetTools")
	static FString EnsureTestCube();

	/** 给一个静态网格确保指定 Socket 存在（幂等），返回 Socket 名。 */
	UFUNCTION(BlueprintCallable, Category = "ArtAssetTools")
	static FString EnsureSocketOnMesh(UStaticMesh* Mesh, const FString& SocketName,
		FVector RelativeLocation, FRotator RelativeRotation);

	/** 静态网格结构统计。 */
	UFUNCTION(BlueprintCallable, Category = "ArtAssetTools")
	static FArtMeshStats GetStaticMeshStats(UStaticMesh* Mesh);

	/** 骨骼网格结构统计（骨骼数 / Socket 列表 / 骨架路径）。 */
	UFUNCTION(BlueprintCallable, Category = "ArtAssetTools")
	static FArtSkeletalMeshStats GetSkeletalMeshStats(class USkeletalMesh* Mesh);

	/** 动画序列结构统计（长度 / 帧数 / 帧率 / 骨骼轨道数 / 骨架路径）。 */
	UFUNCTION(BlueprintCallable, Category = "ArtAssetTools")
	static FArtAnimStats GetAnimSequenceStats(class UAnimSequence* Sequence);

	/**
	 * 在骨骼网格上确保骨骼 Socket 存在（幂等）：SocketName 挂在 BoneName 上，
	 * 相对变换按参数校准并保存资产。BoneName 不存在时返回空串并报错。
	 */
	UFUNCTION(BlueprintCallable, Category = "ArtAssetTools")
	static FString EnsureSocketOnSkeletalMesh(class USkeletalMesh* Mesh, const FString& SocketName,
		const FString& BoneName, FVector RelativeLocation, FRotator RelativeRotation);

	/**
	 * 把真实动画配置进行为树里的 BTTask_CastSkill 节点并保存：
	 * AnimSequence / IdleSequence 软引用 + AnimEnd / Duration / RetractDuration。
	 * 返回摘要（cast_tasks=N saved=0/1）；每个命中节点都会打一行 [ARTTOOLS] BT task ... 日志。
	 */
	UFUNCTION(BlueprintCallable, Category = "ArtAssetTools")
	static FString ConfigureAnimEndTree(const FString& TreePath, const FString& AnimSequencePath,
		const FString& IdleSequencePath, float AnimEnd, float Duration, float RetractDuration);
};
#endif // WITH_EDITOR
