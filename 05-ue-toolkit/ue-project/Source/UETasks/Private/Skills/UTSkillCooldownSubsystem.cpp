#include "Skills/UTSkillCooldownSubsystem.h"
#include "Engine/GameInstance.h"
#include "Engine/World.h"

void UUTSkillCooldownSubsystem::Initialize(FSubsystemCollectionBase& Collection)
{
    Super::Initialize(Collection);
    CooldownEndTimes.Reset();
    UE_LOG(LogTemp, Log, TEXT("[BT] skill cooldown subsystem initialized"));
}

void UUTSkillCooldownSubsystem::Deinitialize()
{
    CooldownEndTimes.Reset();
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
