#include "Art/UArtAssetTools.h"

#if WITH_EDITOR
#include "AssetRegistry/AssetRegistryModule.h"
#include "Engine/StaticMesh.h"
#include "Engine/StaticMeshSocket.h"
#include "MeshDescription.h"
#include "Misc/PackageName.h"
#include "StaticMeshDescription.h"
#include "UObject/Package.h"
#include "UObject/SavePackage.h"

namespace
{
	const FString TestCubePackageName = TEXT("/Game/AI/SM_TestCube");
	const FString TestCubeObjectName = TEXT("SM_TestCube");
	const FString PropSocketName = TEXT("Sock_Prop");
	/** 立方体半边长 50cm（引擎基本形状同规格，100x100x100）。 */
	constexpr float CubeHalfExtent = 50.0f;
	/** Socket 相对位置：立方体顶面中心（局部 Z 轴 +100cm）。 */
	const FVector PropSocketLocation = FVector(0.0f, 0.0f, 100.0f);
	/** Socket 相对旋转：绕局部 Z 轴 45 度。 */
	const FRotator PropSocketRotation = FRotator(0.0f, 0.0f, 45.0f);
}

FString UArtAssetTools::EnsureSocketOnMesh(UStaticMesh* Mesh, const FString& SocketName, FVector RelativeLocation, FRotator RelativeRotation)
{
	if (!Mesh)
	{
		UE_LOG(LogTemp, Error, TEXT("[ARTTOOLS] EnsureSocketOnMesh: mesh is null"));
		return FString();
	}

	const FName SocketFName(*SocketName);
	bool bChanged = false;
	if (UStaticMeshSocket* Existing = Mesh->FindSocket(SocketFName))
	{
		// 幂等：已存在则校准相对变换
		bChanged = !Existing->RelativeLocation.Equals(RelativeLocation, 1e-4f)
			|| !Existing->RelativeRotation.Equals(RelativeRotation, 1e-4f);
		Existing->RelativeLocation = RelativeLocation;
		Existing->RelativeRotation = RelativeRotation;
		UE_LOG(LogTemp, Log, TEXT("[ARTTOOLS] socket %s already on %s, calibrated=%d"),
			*SocketName, *Mesh->GetName(), bChanged ? 1 : 0);
	}
	else
	{
		UStaticMeshSocket* Socket = NewObject<UStaticMeshSocket>(Mesh, SocketFName);
		Socket->SocketName = SocketFName;
		Socket->RelativeLocation = RelativeLocation;
		Socket->RelativeRotation = RelativeRotation;
		Socket->RelativeScale = FVector::OneVector;
		Mesh->AddSocket(Socket);
		bChanged = true;
		UE_LOG(LogTemp, Log, TEXT("[ARTTOOLS] socket %s added to %s"), *SocketName, *Mesh->GetName());
	}

	if (bChanged)
	{
		Mesh->MarkPackageDirty();
	}
	return SocketName;
}

FString UArtAssetTools::EnsureTestCube()
{
	// 已存在：只补 Socket（幂等，不重建几何）
	if (UStaticMesh* Existing = LoadObject<UStaticMesh>(nullptr, *TestCubePackageName))
	{
		EnsureSocketOnMesh(Existing, PropSocketName, PropSocketLocation, PropSocketRotation);
		const FString Path = Existing->GetPathName();
		UE_LOG(LogTemp, Log, TEXT("[ARTTOOLS] test cube already exists: %s"), *Path);
		return Path;
	}

	// 新建：/Game/AI/SM_TestCube（100x100x100 cm，12 三角面，24 顶点，1 材质槽，1 LOD）
	UPackage* Package = CreatePackage(*TestCubePackageName);
	UStaticMesh* Mesh = NewObject<UStaticMesh>(Package, FName(*TestCubeObjectName), RF_Public | RF_Standalone);

	UStaticMeshDescription* Desc = NewObject<UStaticMeshDescription>(Mesh);
	// 基类构造函数里的虚调用只会命中 UMeshDescriptionBase::RegisterAttributes（通用属性集），
	// CreateCube 需要 FStaticMeshAttributes（顶点位置等），必须显式再注册一次派生版本。
	Desc->RegisterAttributes();
	const FPolygonGroupID Group = Desc->CreatePolygonGroup();
	FPolygonID PlusX, MinusX, PlusY, MinusY, PlusZ, MinusZ;
	Desc->CreateCube(FVector::ZeroVector, FVector(CubeHalfExtent, CubeHalfExtent, CubeHalfExtent),
		Group, PlusX, MinusX, PlusY, MinusY, PlusZ, MinusZ);
	Desc->SetPolygonGroupMaterialSlotName(Group, FName(TEXT("Material_0")));

	TArray<UStaticMeshDescription*> Descriptions;
	Descriptions.Add(Desc);
	Mesh->BuildFromStaticMeshDescriptions(Descriptions, /* bBuildSimpleCollision = */ false, /* bFastBuild = */ false);

	EnsureSocketOnMesh(Mesh, PropSocketName, PropSocketLocation, PropSocketRotation);

	Mesh->MarkPackageDirty();
	FAssetRegistryModule::AssetCreated(Mesh);

	const FString Filename = FPackageName::LongPackageNameToFilename(TestCubePackageName, FPackageName::GetAssetPackageExtension());
	FSavePackageArgs SaveArgs;
	SaveArgs.TopLevelFlags = RF_Public | RF_Standalone;
	const FSavePackageResultStruct SaveResult = UPackage::Save(Package, Mesh, *Filename, SaveArgs);

	const FString Path = Mesh->GetPathName();
	UE_LOG(LogTemp, Log, TEXT("[ARTTOOLS] created %s save_result=%d (%s)"),
		*Path, static_cast<int32>(SaveResult.Result), *Filename);
	if (SaveResult.Result != ESavePackageResult::Success)
	{
		UE_LOG(LogTemp, Error, TEXT("[ARTTOOLS] failed to save %s"), *Filename);
	}
	return Path;
}
FArtMeshStats UArtAssetTools::GetStaticMeshStats(UStaticMesh* Mesh)
{
	FArtMeshStats Stats;
	if (!Mesh)
	{
		return Stats;
	}
	Stats.Triangles = Mesh->GetNumTriangles(0);
	Stats.Vertices = Mesh->GetNumVertices(0);
	Stats.MaterialSlots = Mesh->GetStaticMaterials().Num();
	Stats.LODs = Mesh->GetNumLODs();
	for (const UStaticMeshSocket* Socket : Mesh->Sockets)
	{
		if (Socket)
		{
			Stats.Sockets.Add(Socket->SocketName.ToString());
		}
	}
	UE_LOG(LogTemp, Log, TEXT("[ARTTOOLS] stats %s: tris=%d verts=%d mats=%d lods=%d sockets=[%s]"),
		*Mesh->GetName(), Stats.Triangles, Stats.Vertices, Stats.MaterialSlots, Stats.LODs,
		*FString::Join(Stats.Sockets, TEXT(",")));
	return Stats;
}

#endif // WITH_EDITOR
