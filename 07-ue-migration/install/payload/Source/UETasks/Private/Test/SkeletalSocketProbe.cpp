#include "Test/SkeletalSocketProbe.h"

#include "Components/SkeletalMeshComponent.h"
#include "Components/StaticMeshComponent.h"
#include "Engine/SkeletalMesh.h"
#include "Engine/SkeletalMeshSocket.h"
#include "Engine/StaticMesh.h"
#include "Animation/AnimSequence.h"
#include "Engine/World.h"
#include "TimerManager.h"
#include "Misc/App.h"

namespace
{
    /** 挂点跟随误差阈值（cm）。UE 单位是 cm，1e-3 cm = 0.01 mm。 */
    constexpr float FollowToleranceCm = 1e-3f;
    /** 道具随动画的最小位移（cm）：任务要求 > 1cm。 */
    constexpr float MinDisplacementCm = 1.0f;
    /** 至少需要多少个采样点才判定（少于此数视为证据不足，PASS=0）。 */
    constexpr int32 MinSamples = 5;

    FString FormatLoc(const FVector& V)
    {
        return FString::Printf(TEXT("(%.4f,%.4f,%.4f)"), V.X, V.Y, V.Z);
    }
}

// ---------------------------------------------------------------- 挂在 Socket 上的道具

ASkeletalPropActor::ASkeletalPropActor()
{
    PrimaryActorTick.bCanEverTick = false;

    MeshComp = CreateDefaultSubobject<UStaticMeshComponent>(TEXT("MeshComp"));
    // 运行期 spawn 并挂在会动的骨骼 Socket 上：必须 Movable
    MeshComp->SetMobility(EComponentMobility::Movable);
    MeshComp->SetCollisionEnabled(ECollisionEnabled::NoCollision);
    MeshComp->SetGenerateOverlapEvents(false);
    SetRootComponent(MeshComp);
}

// ---------------------------------------------------------------- 骨骼 Socket 跟随探针

ASkeletalSocketProbe::ASkeletalSocketProbe()
{
    PrimaryActorTick.bCanEverTick = false;

    SkelMesh = CreateDefaultSubobject<USkeletalMeshComponent>(TEXT("SkelMesh"));
    SkelMesh->SetMobility(EComponentMobility::Movable);
    SkelMesh->SetCollisionEnabled(ECollisionEnabled::NoCollision);
    SkelMesh->SetGenerateOverlapEvents(false);
    // -nullrhi 不渲染：强制 tick pose 并刷新骨骼，保证骨骼变换逐帧更新
    SkelMesh->VisibilityBasedAnimTickOption = EVisibilityBasedAnimTickOption::AlwaysTickPoseAndRefreshBones;
    SkelMesh->bPauseAnims = false;
    SetRootComponent(SkelMesh);
}

FVector ASkeletalSocketProbe::GetExpectedSocketWorld() const
{
    if (!SkelMesh)
    {
        return FVector::ZeroVector;
    }
    return SkelMesh->GetSocketTransform(SocketName, RTS_World).GetLocation();
}

FVector ASkeletalSocketProbe::GetPropWorld() const
{
    return Prop ? Prop->GetActorLocation() : FVector::ZeroVector;
}

void ASkeletalSocketProbe::BeginPlay()
{
    Super::BeginPlay();

    UWorld* World = GetWorld();
    StartTime = World ? World->GetTimeSeconds() : -1.f;
    if (!World)
    {
        UE_LOG(LogTemp, Error, TEXT("[ARTPROBE] SKELETAL no world"));
        FGenericPlatformMisc::RequestExit(false);
        return;
    }

    // ---- 1. 骨骼网格 ----
    USkeletalMesh* Mesh = LoadObject<USkeletalMesh>(nullptr, *SkeletalMeshPath);
    if (!Mesh)
    {
        UE_LOG(LogTemp, Error, TEXT("[ARTPROBE] SKELETAL mesh load failed: %s"), *SkeletalMeshPath);
        UE_LOG(LogTemp, Log, TEXT("[ARTPROBE] SKELETAL SOCKET RESULT socket=%s bone=%s samples=0 max_disp_cm=0.000 max_error_cm=-1.000000 tolerance_cm=0.001 PASS=0"),
            *SocketName.ToString(), *BoneName.ToString());
        UE_LOG(LogTemp, Log, TEXT("[ARTPROBE] SKELETAL DONE socket_pass=0"));
        FGenericPlatformMisc::RequestExit(false);
        return;
    }

    SkelMesh->SetSkeletalMeshAsset(Mesh);
    SkelMesh->SetAnimationMode(EAnimationMode::AnimationSingleNode);

    const int32 BoneCount = Mesh->GetRefSkeleton().GetNum();
    const int32 BoneIndex = Mesh->GetRefSkeleton().FindBoneIndex(BoneName);
    USkeletalMeshSocket* Socket = Mesh->FindSocket(SocketName);
    UE_LOG(LogTemp, Log,
        TEXT("[ARTPROBE] SKELETAL mesh=%s bones=%d sockets=%d socket=%s socket_found=%d socket_bone=%s bone=%s bone_index=%d"),
        *Mesh->GetName(), BoneCount, Mesh->NumSockets(), *SocketName.ToString(), Socket ? 1 : 0,
        Socket ? *Socket->BoneName.ToString() : TEXT("None"), *BoneName.ToString(), BoneIndex);

    if (!Socket)
    {
        UE_LOG(LogTemp, Error,
            TEXT("[ARTPROBE] SKELETAL mesh has no socket %s（先用编辑器工具创建）"), *SocketName.ToString());
        UE_LOG(LogTemp, Log, TEXT("[ARTPROBE] SKELETAL SOCKET RESULT socket=%s bone=%s samples=0 max_disp_cm=0.000 max_error_cm=-1.000000 tolerance_cm=0.001 PASS=0"),
            *SocketName.ToString(), *BoneName.ToString());
        UE_LOG(LogTemp, Log, TEXT("[ARTPROBE] SKELETAL DONE socket_pass=0"));
        FGenericPlatformMisc::RequestExit(false);
        return;
    }

    // ---- 2. 真实动画：加载并在骨骼网格组件上播放 ----
    UAnimSequence* Anim = LoadObject<UAnimSequence>(nullptr, *AnimSequencePath);
    if (!Anim)
    {
        UE_LOG(LogTemp, Error, TEXT("[ARTPROBE] SKELETAL anim load failed: %s"), *AnimSequencePath);
    }
    else
    {
        SkelMesh->PlayAnimation(Anim, false);
        bAnimPlayed = true;
        UE_LOG(LogTemp, Log,
            TEXT("[ARTPROBE] SKELETAL anim seq=%s animLen=%.3fs play=1 clock=real"),
            *Anim->GetName(), Anim->GetPlayLength());
    }

    // ---- 3. 道具挂到 Socket ----
    UStaticMesh* PropMesh = LoadObject<UStaticMesh>(nullptr, *PropMeshPath);
    if (!PropMesh)
    {
        UE_LOG(LogTemp, Error, TEXT("[ARTPROBE] SKELETAL prop mesh load failed: %s"), *PropMeshPath);
    }

    FActorSpawnParameters SpawnParams;
    SpawnParams.SpawnCollisionHandlingOverride = ESpawnActorCollisionHandlingMethod::AlwaysSpawn;
    Prop = World->SpawnActor<ASkeletalPropActor>(ASkeletalPropActor::StaticClass(),
        FVector(0.f, 900.f, 0.f), FRotator::ZeroRotator, SpawnParams);
    if (!Prop)
    {
        UE_LOG(LogTemp, Error, TEXT("[ARTPROBE] SKELETAL prop spawn failed"));
    }
    else
    {
        Prop->MeshComp->SetStaticMesh(PropMesh);
        // 显式 Snap 到 Socket，再把相对变换清零：道具世界坐标 == Socket 世界坐标
        bAttached = Prop->AttachToComponent(SkelMesh,
            FAttachmentTransformRules::SnapToTargetNotIncludingScale, SocketName);
        Prop->SetActorRelativeLocation(FVector::ZeroVector);
        Prop->SetActorRelativeRotation(FRotator::ZeroRotator);
        UE_LOG(LogTemp, Log,
            TEXT("[ARTPROBE] SKELETAL attach prop=%s parent=%s socket=%s attached=%d prop_loc=%s socket_loc=%s"),
            *Prop->GetName(), *SkelMesh->GetName(), *SocketName.ToString(), bAttached ? 1 : 0,
            *FormatLoc(GetPropWorld()), *FormatLoc(GetExpectedSocketWorld()));
    }

    // ---- 4. 多时间点采样 ----
    const int32 Samples = FMath::Max(SampleCount, 1);
    World->GetTimerManager().SetTimer(SampleTimerHandle, FTimerDelegate::CreateUObject(this, &ASkeletalSocketProbe::DoSample),
        FMath::Max(SampleInterval, 0.05f), true, FMath::Max(FirstSampleDelay, 0.f));
    UE_LOG(LogTemp, Log, TEXT("[ARTPROBE] SKELETAL schedule samples=%d interval=%.2fs first=%.2fs finish=%.2fs"),
        Samples, SampleInterval, FirstSampleDelay, FinishDelay);
    World->GetTimerManager().SetTimer(FinishTimerHandle, FTimerDelegate::CreateUObject(this, &ASkeletalSocketProbe::Finish),
        FMath::Max(FinishDelay, 0.5f), false);
}

void ASkeletalSocketProbe::DoSample()
{
    if (bFinished || !GetWorld())
    {
        return;
    }

    const float Now = GetWorld()->GetTimeSeconds();
    const float T = Now - StartTime;
    const FVector PropLoc = GetPropWorld();
    const FVector SocketLoc = GetExpectedSocketWorld();
    const FVector BoneLoc = SkelMesh ? SkelMesh->GetSocketTransform(BoneName, RTS_World).GetLocation() : FVector::ZeroVector;
    const float ErrorCm = FVector::Dist(PropLoc, SocketLoc);

    const int32 Index = PropLocations.Num();
    PropLocations.Add(PropLoc);
    SocketLocations.Add(SocketLoc);
    ErrorsCm.Add(ErrorCm);
    MaxErrorCm = (MaxErrorCm < 0.f) ? ErrorCm : FMath::Max(MaxErrorCm, ErrorCm);

    float DispCm = 0.f;
    if (Index > 0)
    {
        DispCm = static_cast<float>(FVector::Dist(PropLoc, PropLocations[0]));
        MaxDisplacementCm = FMath::Max(MaxDisplacementCm, DispCm);
    }

    UE_LOG(LogTemp, Log,
        TEXT("[ARTPROBE] SKELETAL SAMPLE i=%d t=%.2f prop=%s socket=%s bone=%s error_cm=%.6f disp_cm=%.3f"),
        Index, T, *FormatLoc(PropLoc), *FormatLoc(SocketLoc), *FormatLoc(BoneLoc), ErrorCm, DispCm);

    // 采样次数到齐：提前收尾（不用等 finish timer）
    if (PropLocations.Num() >= FMath::Max(SampleCount, 1))
    {
        Finish();
    }
}

void ASkeletalSocketProbe::Finish()
{
    if (bFinished)
    {
        return;
    }
    bFinished = true;

    if (UWorld* World = GetWorld())
    {
        World->GetTimerManager().ClearTimer(SampleTimerHandle);
        World->GetTimerManager().ClearTimer(FinishTimerHandle);
    }

    const int32 Samples = PropLocations.Num();
    // 位移口径：任意两次采样之间的最大世界距离
    float MaxPairwiseDispCm = 0.f;
    for (int32 A = 0; A < Samples; ++A)
    {
        for (int32 B = A + 1; B < Samples; ++B)
        {
            MaxPairwiseDispCm = FMath::Max(MaxPairwiseDispCm,
                static_cast<float>(FVector::Dist(PropLocations[A], PropLocations[B])));
        }
    }
    const float ReportedDispCm = FMath::Max(MaxDisplacementCm, MaxPairwiseDispCm);

    const bool bEnoughSamples = Samples >= MinSamples;
    const bool bMoved = ReportedDispCm > MinDisplacementCm;
    const bool bFollowOk = MaxErrorCm >= 0.f && MaxErrorCm < FollowToleranceCm;
    const bool bPass = bEnoughSamples && bMoved && bFollowOk && bAttached && bAnimPlayed;

    UE_LOG(LogTemp, Log,
        TEXT("[ARTPROBE] SKELETAL SOCKET RESULT socket=%s bone=%s samples=%d max_disp_cm=%.3f max_error_cm=%.6f ")
        TEXT("tolerance_cm=%.4f attached=%d anim_play=%d pass_samples=%d pass_moved=%d pass_follow=%d PASS=%d"),
        *SocketName.ToString(), *BoneName.ToString(), Samples, ReportedDispCm, MaxErrorCm,
        FollowToleranceCm, bAttached ? 1 : 0, bAnimPlayed ? 1 : 0,
        bEnoughSamples ? 1 : 0, bMoved ? 1 : 0, bFollowOk ? 1 : 0, bPass ? 1 : 0);
    UE_LOG(LogTemp, Log, TEXT("[ARTPROBE] SKELETAL DONE socket_pass=%d"), bPass ? 1 : 0);

    FGenericPlatformMisc::RequestExit(false);
}
