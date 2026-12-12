#include "Test/TargetDummy.h"
#include "Components/SphereComponent.h"

ATargetDummy::ATargetDummy()
{
    PrimaryActorTick.bCanEverTick = false;
    USphereComponent* Sphere = CreateDefaultSubobject<USphereComponent>(TEXT("Sphere"));
    Sphere->InitSphereRadius(60.f);
    Sphere->SetCollisionProfileName(TEXT("Pawn"));
    RootComponent = Sphere;
}

float ATargetDummy::TakeDamage(float DamageAmount, FDamageEvent const& DamageEvent,
                               AController* EventInstigator, AActor* DamageCauser)
{
    Health -= DamageAmount;
    HitsTaken++;
    UE_LOG(LogTemp, Log, TEXT("[TEST] dummy hit dmg=%.1f hp=%.1f hits=%d"), DamageAmount, Health, HitsTaken);
    return DamageAmount;
}
