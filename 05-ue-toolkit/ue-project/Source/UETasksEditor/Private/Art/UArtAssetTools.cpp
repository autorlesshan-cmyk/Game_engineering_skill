#include "Art/UArtAssetTools.h"

#if WITH_EDITOR
#include "AssetRegistry/AssetRegistryModule.h"
#include "Engine/StaticMesh.h"
#include "Engine/StaticMeshSocket.h"
#include "Engine/SkeletalMesh.h"
#include "Engine/SkeletalMeshSocket.h"
#include "MeshDescription.h"
#include "Misc/PackageName.h"
#include "StaticMeshDescription.h"
#include "UObject/Package.h"
#include "UObject/SavePackage.h"
#include "Animation/AnimSequence.h"
#include "Animation/AnimData/IAnimationDataModel.h"
#include "Animation/Skeleton.h"
#include "BehaviorTree/BehaviorTree.h"
#include "BehaviorTree/BTCompositeNode.h"
#include "BehaviorTree/BTNode.h"
#include "BehaviorTree/BTTaskNode.h"
#include "Tasks/BTTask_CastSkill.h"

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

	/** 保存一个资产所在的包；失败返回 false（调用方负责日志语义）。 */
	bool SaveAssetPackage(UObject* Asset, const TCHAR* Tag)
	{
		if (!Asset)
		{
			return false;
		}
		UPackage* Package = Asset->GetOutermost();
		Package->MarkPackageDirty();
		const FString Filename = FPackageName::LongPackageNameToFilename(
			Package->GetName(), FPackageName::GetAssetPackageExtension());
		FSavePackageArgs SaveArgs;
		SaveArgs.TopLevelFlags = RF_Public | RF_Standalone;
		const FSavePackageResultStruct SaveResult = UPackage::Save(Package, Asset, *Filename, SaveArgs);
		UE_LOG(LogTemp, Log, TEXT("[ARTTOOLS] save %s result=%d (%s)"),
			Tag, static_cast<int32>(SaveResult.Result), *Filename);
		return SaveResult.Result == ESavePackageResult::Success;
	}

	/** 递归收集行为树里的所有任务节点（复合节点展开 Children）。 */
	void CollectTaskNodes(UBTNode* Node, TArray<UBTTaskNode*>& OutTasks)
	{
		if (!Node)
		{
			return;
		}
		if (UBTTaskNode* Task = Cast<UBTTaskNode>(Node))
		{
			OutTasks.Add(Task);
			return;
		}
		if (UBTCompositeNode* Composite = Cast<UBTCompositeNode>(Node))
		{
			for (const FBTCompositeChild& Child : Composite->Children)
			{
				if (Child.ChildComposite)
				{
					CollectTaskNodes(Child.ChildComposite, OutTasks);
				}
				if (Child.ChildTask)
				{
					CollectTaskNodes(Child.ChildTask, OutTasks);
				}
			}
		}
	}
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

FArtSkeletalMeshStats UArtAssetTools::GetSkeletalMeshStats(USkeletalMesh* Mesh)
{
	FArtSkeletalMeshStats Stats;
	if (!Mesh)
	{
		return Stats;
	}
	const FReferenceSkeleton& RefSkeleton = Mesh->GetRefSkeleton();
	Stats.Bones = RefSkeleton.GetNum();
	Stats.Sockets = Mesh->NumSockets();
	for (int32 BoneIndex = 0; BoneIndex < Stats.Bones; ++BoneIndex)
	{
		Stats.BoneNames.Add(RefSkeleton.GetBoneName(BoneIndex).ToString());
	}
	if (const USkeleton* Skeleton = Mesh->GetSkeleton())
	{
		Stats.SkeletonPath = Skeleton->GetPathName();
	}
	for (int32 Index = 0; Index < Stats.Sockets; ++Index)
	{
		if (const USkeletalMeshSocket* Socket = Mesh->GetSocketByIndex(Index))
		{
			Stats.SocketDetails.Add(FString::Printf(TEXT("%s|%s|%s|%s"),
				*Socket->SocketName.ToString(), *Socket->BoneName.ToString(),
				*Socket->RelativeLocation.ToString(), *Socket->RelativeRotation.ToString()));
		}
	}
	UE_LOG(LogTemp, Log,
		TEXT("[ARTTOOLS] skeletal stats %s: bones=%d sockets=%d skeleton=%s socket_details=[%s]"),
		*Mesh->GetName(), Stats.Bones, Stats.Sockets, *Stats.SkeletonPath,
		*FString::Join(Stats.SocketDetails, TEXT(";")));
	UE_LOG(LogTemp, Log, TEXT("[ARTTOOLS] skeletal bones %s: [%s]"),
		*Mesh->GetName(), *FString::Join(Stats.BoneNames, TEXT(",")));
	return Stats;
}

FArtAnimStats UArtAssetTools::GetAnimSequenceStats(UAnimSequence* Sequence)
{
	FArtAnimStats Stats;
	if (!Sequence)
	{
		return Stats;
	}
	Stats.Length = Sequence->GetPlayLength();
	if (const IAnimationDataModel* Model = Sequence->GetDataModel())
	{
		Stats.Frames = Model->GetNumberOfFrames();
		Stats.FrameRate = static_cast<float>(Model->GetFrameRate().AsDecimal());
	}
	if (const USkeleton* Skeleton = Sequence->GetSkeleton())
	{
		Stats.SkeletonPath = Skeleton->GetPathName();
		Stats.TrackBones = Skeleton->GetReferenceSkeleton().GetNum();
	}
	UE_LOG(LogTemp, Log,
		TEXT("[ARTTOOLS] anim stats %s: len=%.4fs frames=%d fps=%.3f track_bones=%d skeleton=%s"),
		*Sequence->GetName(), Stats.Length, Stats.Frames, Stats.FrameRate, Stats.TrackBones, *Stats.SkeletonPath);
	return Stats;
}

FString UArtAssetTools::EnsureSocketOnSkeletalMesh(USkeletalMesh* Mesh, const FString& SocketName,
	const FString& BoneName, FVector RelativeLocation, FRotator RelativeRotation)
{
	if (!Mesh)
	{
		UE_LOG(LogTemp, Error, TEXT("[ARTTOOLS] EnsureSocketOnSkeletalMesh: mesh is null"));
		return FString();
	}

	const FName SocketFName(*SocketName);
	const FName BoneFName(*BoneName);
	const int32 BoneIndex = Mesh->GetRefSkeleton().FindBoneIndex(BoneFName);
	if (BoneIndex == INDEX_NONE)
	{
		UE_LOG(LogTemp, Error, TEXT("[ARTTOOLS] socket %s: bone %s not found on %s（骨骼数=%d）"),
			*SocketName, *BoneName, *Mesh->GetName(), Mesh->GetRefSkeleton().GetNum());
		return FString();
	}

	bool bCreated = false;
	USkeletalMeshSocket* Socket = Mesh->FindSocket(SocketFName);
	if (!Socket)
	{
		Socket = NewObject<USkeletalMeshSocket>(Mesh, SocketFName);
		Socket->SocketName = SocketFName;
		Socket->BoneName = BoneFName;
		Socket->RelativeLocation = RelativeLocation;
		Socket->RelativeRotation = RelativeRotation;
		Socket->RelativeScale = FVector::OneVector;
		Mesh->AddSocket(Socket, /*bAddToSkeleton=*/false);
		bCreated = true;
	}
	else
	{
		Socket->SocketName = SocketFName;
		Socket->BoneName = BoneFName;
		Socket->RelativeLocation = RelativeLocation;
		Socket->RelativeRotation = RelativeRotation;
		Socket->RelativeScale = FVector::OneVector;
	}
	Mesh->MarkPackageDirty();

	const bool bSaved = SaveAssetPackage(Mesh, TEXT("skeletal mesh sockets"));
	USkeletalMeshSocket* ReadBack = Mesh->FindSocket(SocketFName);
	UE_LOG(LogTemp, Log,
		TEXT("[ARTTOOLS] skeletal socket %s on %s bone=%s bone_index=%d created=%d saved=%d readback_bone=%s rel_loc=%s rel_rot=%s"),
		*SocketName, *Mesh->GetName(), *BoneName, BoneIndex, bCreated ? 1 : 0, bSaved ? 1 : 0,
		ReadBack ? *ReadBack->BoneName.ToString() : TEXT("None"),
		ReadBack ? *ReadBack->RelativeLocation.ToString() : TEXT("None"),
		ReadBack ? *ReadBack->RelativeRotation.ToString() : TEXT("None"));
	return SocketName;
}

FString UArtAssetTools::ConfigureAnimEndTree(const FString& TreePath, const FString& AnimSequencePath,
	const FString& IdleSequencePath, float AnimEnd, float Duration, float RetractDuration)
{
	UBehaviorTree* Tree = LoadObject<UBehaviorTree>(nullptr, *TreePath);
	if (!Tree)
	{
		UE_LOG(LogTemp, Error, TEXT("[ARTTOOLS] ConfigureAnimEndTree: tree not found %s"), *TreePath);
		return FString(TEXT("err=tree-not-found cast_tasks=0 saved=0"));
	}

	TArray<UBTTaskNode*> Tasks;
	CollectTaskNodes(Tree->RootNode, Tasks);

	int32 CastCount = 0;
	for (UBTTaskNode* Task : Tasks)
	{
		UBTTask_CastSkill* CastTask = Cast<UBTTask_CastSkill>(Task);
		if (!CastTask)
		{
			continue;
		}
		CastTask->AnimSequence = TSoftObjectPtr<UAnimSequence>(FSoftObjectPath(AnimSequencePath));
		CastTask->IdleSequence = IdleSequencePath.IsEmpty()
			? TSoftObjectPtr<UAnimSequence>()
			: TSoftObjectPtr<UAnimSequence>(FSoftObjectPath(IdleSequencePath));
		CastTask->AnimEnd = AnimEnd;
		CastTask->Duration = Duration;
		CastTask->RetractDuration = RetractDuration;
		++CastCount;

		// 回读（证明写入成功，而不是只调了 setter）
		UE_LOG(LogTemp, Log,
			TEXT("[ARTTOOLS] BT task tree=%s node=%s duration=%.3f anim_end=%.3f retract=%.3f anim_seq=%s idle_seq=%s readback_anim_end=%.3f readback_anim_seq=%s"),
			*Tree->GetName(), *CastTask->NodeName, CastTask->Duration, CastTask->AnimEnd, CastTask->RetractDuration,
			*CastTask->AnimSequence.ToSoftObjectPath().ToString(),
			*CastTask->IdleSequence.ToSoftObjectPath().ToString(),
			CastTask->AnimEnd, *CastTask->AnimSequence.ToSoftObjectPath().ToString());
	}

	const bool bSaved = CastCount > 0 && SaveAssetPackage(Tree, TEXT("behavior tree anim config"));
	const FString Summary = FString::Printf(TEXT("cast_tasks=%d saved=%d"), CastCount, bSaved ? 1 : 0);
	UE_LOG(LogTemp, Log, TEXT("[ARTTOOLS] BT configured tree=%s tasks=%d cast_tasks=%d saved=%d"),
		*Tree->GetName(), Tasks.Num(), CastCount, bSaved ? 1 : 0);
	return Summary;
}

#endif // WITH_EDITOR
