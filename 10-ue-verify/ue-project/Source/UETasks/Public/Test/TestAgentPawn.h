#pragma once

#include "CoreMinimal.h"
#include "GameFramework/Pawn.h"
#include "TestAgentPawn.generated.h"

/**
 * 运行期验证用的最小 AI Pawn：
 *  - 球形根组件保证位置能变、能被命中判定查询到；
 *  - 附带一个 USkeletalMeshComponent（v1.9.0），`BTTask_CastSkill` 的 real 动画时钟
 *    把它当作「AI 的骨骼网格组件」，真实播放 AnimSequence 并读取播放进度。
 *
 * 骨骼网格默认懒加载 /Game/Archer/SK_Archer（真实 94 骨骼弓手网格）；
 * 资产不存在时保持空网格，CastSkill 会如实回退 clock=simulated。
 */
UCLASS()
class UETASKS_API ATestAgentPawn : public APawn
{
    GENERATED_BODY()

public:
    ATestAgentPawn();

    virtual void BeginPlay() override;

    UPROPERTY(VisibleAnywhere, Category = "Test")
    class USphereComponent* Sphere;

    UPROPERTY(VisibleAnywhere, Category = "Test")
    class USkeletalMeshComponent* SkelMesh;

    /** 运行时换骨骼网格（在 BeginPlay 之后调用会重新设置资产）。 */
    UFUNCTION(BlueprintCallable, Category = "Test")
    void SetSkeletalMeshAsset(class USkeletalMesh* Mesh);

    /** 当前骨骼网格资产的骨骼数（无网格返回 -1）。 */
    UFUNCTION(BlueprintCallable, Category = "Test")
    int32 GetSkeletonBoneCount() const;
};
