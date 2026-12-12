#include "Test/TestAgentPawn.h"
#include "Components/SphereComponent.h"

ATestAgentPawn::ATestAgentPawn()
{
    PrimaryActorTick.bCanEverTick = false;

    Sphere = CreateDefaultSubobject<USphereComponent>(TEXT("Sphere"));
    Sphere->InitSphereRadius(40.f);
    Sphere->SetCollisionProfileName(TEXT("Pawn"));
    RootComponent = Sphere;
}
