#pragma once

#include "CoreMinimal.h"
#include "GameFramework/Pawn.h"
#include "TestAgentPawn.generated.h"

/** 运行期验证用的最小 AI Pawn：带一个球形根组件，保证位置能变、能被命中判定查询到。 */
UCLASS()
class UETASKS_API ATestAgentPawn : public APawn
{
    GENERATED_BODY()

public:
    ATestAgentPawn();

    UPROPERTY(VisibleAnywhere, Category = "Test")
    class USphereComponent* Sphere;
};
