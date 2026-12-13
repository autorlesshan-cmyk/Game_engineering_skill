#include "Test/TestAgentPawn.h"
#include "Components/SphereComponent.h"
#include "Components/SkeletalMeshComponent.h"
#include "Engine/SkeletalMesh.h"

namespace
{
    /** 真实骨骼网格（Archer Animation Pack 导入产物，94 骨骼）。 */
    const TCHAR* DefaultSkeletalMeshPath = TEXT("/Game/Archer/SK_Archer.SK_Archer");
}

ATestAgentPawn::ATestAgentPawn()
{
    PrimaryActorTick.bCanEverTick = false;
    PrimaryActorTick.bStartWithTickEnabled = false;

    Sphere = CreateDefaultSubobject<USphereComponent>(TEXT("Sphere"));
    Sphere->InitSphereRadius(40.f);
    Sphere->SetCollisionProfileName(TEXT("Pawn"));
    RootComponent = Sphere;

    SkelMesh = CreateDefaultSubobject<USkeletalMeshComponent>(TEXT("SkelMesh"));
    SkelMesh->SetupAttachment(Sphere);
    SkelMesh->SetCollisionEnabled(ECollisionEnabled::NoCollision);
    SkelMesh->SetGenerateOverlapEvents(false);
    // -game -nullrhi 下不渲染：必须强制 tick pose + 刷新骨骼，否则动画进度/骨骼变换不更新
    SkelMesh->VisibilityBasedAnimTickOption = EVisibilityBasedAnimTickOption::AlwaysTickPoseAndRefreshBones;
    SkelMesh->bPauseAnims = false;
}

void ATestAgentPawn::BeginPlay()
{
    Super::BeginPlay();

    // 已经有资产（例如生成后立刻 SetSkeletalMeshAsset）就不覆盖
    if (!SkelMesh->GetSkeletalMeshAsset())
    {
        if (USkeletalMesh* Mesh = LoadObject<USkeletalMesh>(nullptr, DefaultSkeletalMeshPath))
        {
            SetSkeletalMeshAsset(Mesh);
        }
        else
        {
            UE_LOG(LogTemp, Log, TEXT("[TEST] agent skelmesh skipped: %s not found"), DefaultSkeletalMeshPath);
        }
    }
}

void ATestAgentPawn::SetSkeletalMeshAsset(USkeletalMesh* Mesh)
{
    if (!SkelMesh)
    {
        return;
    }
    SkelMesh->SetSkeletalMeshAsset(Mesh);
    SkelMesh->SetAnimationMode(EAnimationMode::AnimationSingleNode);
    const int32 Bones = GetSkeletonBoneCount();
    UE_LOG(LogTemp, Log, TEXT("[TEST] agent skelmesh mesh=%s bones=%d animMode=%d"),
        Mesh ? *Mesh->GetName() : TEXT("None"), Bones, static_cast<int32>(SkelMesh->GetAnimationMode()));
}

int32 ATestAgentPawn::GetSkeletonBoneCount() const
{
    const USkeletalMesh* Mesh = SkelMesh ? SkelMesh->GetSkeletalMeshAsset() : nullptr;
    return Mesh ? Mesh->GetRefSkeleton().GetNum() : -1;
}
