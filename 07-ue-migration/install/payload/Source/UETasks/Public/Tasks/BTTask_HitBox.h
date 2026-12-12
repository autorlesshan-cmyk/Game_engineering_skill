#pragma once
#include "CoreMinimal.h"
#include "BehaviorTree/BTTaskNode.h"
#include "BTTask_HitBox.generated.h"

/** 在角色前方做一次球形判定并造成伤害（对应技能判定帧）。 */
UCLASS()
class UETASKS_API UBTTask_HitBox : public UBTTaskNode
{
    GENERATED_BODY()
public:
    UBTTask_HitBox();
    virtual EBTNodeResult::Type ExecuteTask(UBehaviorTreeComponent& OwnerComp, uint8* NodeMemory) override;

    UPROPERTY(EditAnywhere, Category = "HitBox")
    float Radius = 150.f;

    UPROPERTY(EditAnywhere, Category = "HitBox")
    float ForwardOffset = 100.f;

    UPROPERTY(EditAnywhere, Category = "HitBox")
    float Damage = 20.f;

    UPROPERTY(EditAnywhere, Category = "HitBox")
    int32 MaxTargets = 4;

    /** 只命中该类的 Actor；留空则命中所有非自身 Pawn。 */
    UPROPERTY(EditAnywhere, Category = "HitBox")
    TSubclassOf<AActor> TargetClass;
};
