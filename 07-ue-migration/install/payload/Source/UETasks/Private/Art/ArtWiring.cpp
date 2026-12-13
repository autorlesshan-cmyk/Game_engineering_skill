#include "Art/ArtWiring.h"

#include "Components/StaticMeshComponent.h"
#include "Components/SkeletalMeshComponent.h"
#include "Components/MeshComponent.h"
#include "Engine/StaticMesh.h"

bool UArtWiringLibrary::CaptureAndHide(AActor* Actor)
{
	if (!Actor)
	{
		return false;
	}
	const bool bOriginalVisible = !Actor->IsHidden();
	Actor->SetActorHiddenInGame(true);
	return bOriginalVisible;
}

bool UArtWiringLibrary::ApplyVisibility(FArtVisibilityState& State, AActor* Actor, bool bOriginalVisible)
{
	if (State.bApplied || !Actor)
	{
		return false;
	}
	State.bApplied = true;
	Actor->SetActorHiddenInGame(!bOriginalVisible);   // 恢复原始状态，而不是一律打开
	return true;
}

bool UArtWiringLibrary::AttachToSocket(USceneComponent* Prop, USceneComponent* Parent, FName SocketName)
{
	if (!Prop || !Parent)
	{
		return false;
	}

	// 没有指定 Socket 或目标组件上找不到该 Socket：挂到组件根并如实返回失败原因。
	// SnapToTarget = 吸附到 Socket 的相对变换；挂上后父组件怎么动，Prop 就怎么跟。
	const bool bHasSocket = !SocketName.IsNone() && UArtWiringLibrary::ListSockets(Parent).Contains(SocketName);
	if (!bHasSocket)
	{
		return false;
	}

	const FAttachmentTransformRules Rules(
		EAttachmentRule::SnapToTarget,
		EAttachmentRule::SnapToTarget,
		EAttachmentRule::SnapToTarget,
		false /* bWeldSimulatedBodies */);
	return Prop->AttachToComponent(Parent, Rules, SocketName);
}

TArray<FName> UArtWiringLibrary::ListSockets(const USceneComponent* Component)
{
	TArray<FName> Out;
	if (!Component)
	{
		return Out;
	}
	if (const UStaticMeshComponent* StaticMesh = Cast<UStaticMeshComponent>(Component))
	{
		if (const UStaticMesh* Mesh = StaticMesh->GetStaticMesh())
		{
			for (const UStaticMeshSocket* Socket : Mesh->Sockets)
			{
				if (Socket)
				{
					Out.Add(Socket->SocketName);
				}
			}
		}
	}
	else if (const USkeletalMeshComponent* SkeletalMesh = Cast<USkeletalMeshComponent>(Component))
	{
		Out = SkeletalMesh->GetAllSocketNames();
	}
	return Out;
}

void UArtWiringLibrary::PoolReset(USceneComponent* Component, bool bRestoreRelativeTransform)
{
	if (!Component)
	{
		return;
	}
	Component->SetVisibility(false, /* bPropagateToChildren = */ true);
	if (bRestoreRelativeTransform)
	{
		Component->SetRelativeTransform(FTransform::Identity);
	}
	// 覆盖材质在 UMeshComponent 上（5.x 里从 UPrimitiveComponent 移到 MeshComponent）
	if (UMeshComponent* MeshComponent = Cast<UMeshComponent>(Component))
	{
		MeshComponent->EmptyOverrideMaterials();
	}
}
