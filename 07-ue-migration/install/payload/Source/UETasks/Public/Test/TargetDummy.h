#pragma once
#include "CoreMinimal.h"
#include "GameFramework/Actor.h"
#include "TargetDummy.generated.h"

UCLASS()
class UETASKS_API ATargetDummy : public AActor
{
    GENERATED_BODY()
public:
    ATargetDummy();
    virtual float TakeDamage(float DamageAmount, struct FDamageEvent const& DamageEvent,
                             class AController* EventInstigator, AActor* DamageCauser) override;

    UPROPERTY(BlueprintReadOnly, Category = "Test")
    float Health = 100.f;

    UPROPERTY(BlueprintReadOnly, Category = "Test")
    int32 HitsTaken = 0;
};
