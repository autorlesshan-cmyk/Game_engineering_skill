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
};
#endif // WITH_EDITOR
