#pragma once
#include "CoreMinimal.h"
#include "GameFramework/Actor.h"
#include "RuntimeTestRunner.generated.h"

UCLASS()
class UETASKS_API ARuntimeTestRunner : public AActor
{
    GENERATED_BODY()
public:
    ARuntimeTestRunner();
    virtual void BeginPlay() override;

private:
    void Report();
    TWeakObjectPtr<class ATargetDummy> Dummy;
    TWeakObjectPtr<class AAIController> AI;
};
