#include "Skills/UTSkillCooldownSubsystem.h"
#include "Engine/GameInstance.h"
#include "Engine/World.h"

void UUTSkillCooldownSubsystem::Initialize(FSubsystemCollectionBase& Collection)
{
    Super::Initialize(Collection);
    CooldownEndTimes.Reset();
    OwnerStats.Reset();
    UE_LOG(LogTemp, Log, TEXT("[BT] skill cooldown subsystem initialized"));
}

void UUTSkillCooldownSubsystem::Deinitialize()
{
    CooldownEndTimes.Reset();
    OwnerStats.Reset();
    Super::Deinitialize();
}

double UUTSkillCooldownSubsystem::GetNowSeconds() const
{
    const UGameInstance* GameInstance = GetGameInstance();
    const UWorld* World = GameInstance ? GameInstance->GetWorld() : nullptr;
    return World ? static_cast<double>(World->GetTimeSeconds()) : -1.0;
}

bool UUTSkillCooldownSubsystem::IsSkillCoolingDown(const AActor* Owner, const FString& SkillId,
                                                   float& OutRemaining) const
{
    OutRemaining = 0.f;
    if (!Owner)
    {
        return false;
    }

    const TMap<FString, double>* Skills = CooldownEndTimes.Find(TWeakObjectPtr<AActor>(const_cast<AActor*>(Owner)));
    if (!Skills)
    {
        return false;
    }

    const double* EndTime = Skills->Find(SkillId);
    if (!EndTime)
    {
        return false;
    }

    const double Remaining = *EndTime - GetNowSeconds();
    if (Remaining <= 0.0)
    {
        return false;
    }

    OutRemaining = static_cast<float>(Remaining);
    return true;
}

void UUTSkillCooldownSubsystem::StartSkillCooldown(const AActor* Owner, const FString& SkillId,
                                                   float CooldownSeconds)
{
    if (!Owner || CooldownSeconds <= 0.f)
    {
        return;
    }

    const double EndTime = GetNowSeconds() + static_cast<double>(CooldownSeconds);
    CooldownEndTimes.FindOrAdd(TWeakObjectPtr<AActor>(const_cast<AActor*>(Owner))).Add(SkillId, EndTime);
}

void UUTSkillCooldownSubsystem::ResetCooldowns(const AActor* Owner)
{
    if (Owner)
    {
        CooldownEndTimes.Remove(TWeakObjectPtr<AActor>(const_cast<AActor*>(Owner)));
    }
}

FString UUTSkillCooldownSubsystem::DescribeCooldowns(const AActor* Owner) const
{
    if (!Owner)
    {
        return TEXT("None");
    }

    const TMap<FString, double>* Skills = CooldownEndTimes.Find(TWeakObjectPtr<AActor>(const_cast<AActor*>(Owner)));
    if (!Skills || Skills->Num() == 0)
    {
        return TEXT("None");
    }

    const double Now = GetNowSeconds();
    TArray<FString> Parts;
    for (const TPair<FString, double>& Pair : *Skills)
    {
        const double Remaining = Pair.Value - Now;
        Parts.Add(FString::Printf(TEXT("%s:%.2fs"), *Pair.Key, FMath::Max(0.0, Remaining)));
    }
    return FString::Join(Parts, TEXT(","));
}

void UUTSkillCooldownSubsystem::RecordCast(const AActor* Owner, const FString& SkillId)
{
    if (!Owner)
    {
        return;
    }

    FUTSkillOwnerStats& Stats = FindOrAddStats(Owner);
    ++Stats.CastCount;
    Stats.SkillCastCounts.FindOrAdd(SkillId) += 1;
}

void UUTSkillCooldownSubsystem::RecordHit(const AActor* Owner, const AActor* Target)
{
    if (!Owner || !Target)
    {
        return;
    }

    ++FindOrAddStats(Owner).HitCount;
}

void UUTSkillCooldownSubsystem::RecordInterruptedCast(const AActor* Owner, const FString& SkillId)
{
    if (!Owner || SkillId.IsEmpty())
    {
        return;
    }

    FUTSkillOwnerStats& Stats = FindOrAddStats(Owner);
    ++Stats.InterruptCount;
    Stats.LastInterruptedSkill = SkillId;
}

void UUTSkillCooldownSubsystem::RecordCooldownReject(const AActor* Owner, const FString& SkillId)
{
    if (!Owner)
    {
        return;
    }

    ++FindOrAddStats(Owner).CooldownRejectCount;
}

int32 UUTSkillCooldownSubsystem::GetCastCount(const AActor* Owner) const
{
    const FUTSkillOwnerStats* Stats = FindStats(Owner);
    return Stats ? Stats->CastCount : 0;
}

int32 UUTSkillCooldownSubsystem::GetSkillCastCount(const AActor* Owner, const FString& SkillId) const
{
    const FUTSkillOwnerStats* Stats = FindStats(Owner);
    if (!Stats)
    {
        return 0;
    }
    const int32* Count = Stats->SkillCastCounts.Find(SkillId);
    return Count ? *Count : 0;
}

int32 UUTSkillCooldownSubsystem::GetHitCount(const AActor* Owner) const
{
    const FUTSkillOwnerStats* Stats = FindStats(Owner);
    return Stats ? Stats->HitCount : 0;
}

int32 UUTSkillCooldownSubsystem::GetInterruptCount(const AActor* Owner) const
{
    const FUTSkillOwnerStats* Stats = FindStats(Owner);
    return Stats ? Stats->InterruptCount : 0;
}

int32 UUTSkillCooldownSubsystem::GetCooldownRejectCount(const AActor* Owner) const
{
    const FUTSkillOwnerStats* Stats = FindStats(Owner);
    return Stats ? Stats->CooldownRejectCount : 0;
}

bool UUTSkillCooldownSubsystem::TakeLastInterruptedCast(const AActor* Owner, FString& OutSkillId)
{
    OutSkillId.Reset();
    if (!Owner)
    {
        return false;
    }

    // Reset() 而不是 Remove：打断次数要保留，只有“最近一次技能 id”是消费型数据。
    FUTSkillOwnerStats* Stats = OwnerStats.Find(TWeakObjectPtr<AActor>(const_cast<AActor*>(Owner)));
    if (!Stats || Stats->LastInterruptedSkill.IsEmpty())
    {
        return false;
    }

    OutSkillId = Stats->LastInterruptedSkill;
    Stats->LastInterruptedSkill.Reset();
    return true;
}

FString UUTSkillCooldownSubsystem::DescribeSkillStats(const AActor* Owner) const
{
    const FUTSkillOwnerStats* Stats = FindStats(Owner);
    if (!Stats)
    {
        return TEXT("casts=0 hits=0 interrupts=0 rejects=0");
    }

    TArray<FString> Skills;
    for (const TPair<FString, int32>& Pair : Stats->SkillCastCounts)
    {
        Skills.Add(FString::Printf(TEXT("%s=%d"), *Pair.Key, Pair.Value));
    }
    Skills.Sort();

    TArray<FString> Parts;
    Parts.Add(FString::Printf(TEXT("casts=%d"), Stats->CastCount));
    Parts.Add(FString::Printf(TEXT("[%s]"), *FString::Join(Skills, TEXT(","))));
    Parts.Add(FString::Printf(TEXT("hits=%d"), Stats->HitCount));
    Parts.Add(FString::Printf(TEXT("interrupts=%d"), Stats->InterruptCount));
    Parts.Add(FString::Printf(TEXT("rejects=%d"), Stats->CooldownRejectCount));
    return FString::Join(Parts, TEXT(" "));
}

const UUTSkillCooldownSubsystem::FUTSkillOwnerStats* UUTSkillCooldownSubsystem::FindStats(
    const AActor* Owner) const
{
    if (!Owner)
    {
        return nullptr;
    }
    return OwnerStats.Find(TWeakObjectPtr<AActor>(const_cast<AActor*>(Owner)));
}

UUTSkillCooldownSubsystem::FUTSkillOwnerStats& UUTSkillCooldownSubsystem::FindOrAddStats(const AActor* Owner)
{
    return OwnerStats.FindOrAdd(TWeakObjectPtr<AActor>(const_cast<AActor*>(Owner)));
}
