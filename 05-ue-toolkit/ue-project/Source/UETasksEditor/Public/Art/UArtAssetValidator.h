#pragma once

#include "CoreMinimal.h"
#include "EditorValidatorBase.h"
#include "UArtAssetValidator.generated.h"

/** 校验结果摘要（供 Python 断言：校验 N 个资产、X 通过/Y 警告）。 */
USTRUCT(BlueprintType)
struct UETASKSEDITOR_API FArtValidationReport
{
	GENERATED_BODY()

	/** 无错误（允许有警告）。 */
	UPROPERTY(BlueprintReadOnly, Category = "ArtValidation")
	bool bPassed = true;

	UPROPERTY(BlueprintReadOnly, Category = "ArtValidation")
	int32 NumErrors = 0;

	UPROPERTY(BlueprintReadOnly, Category = "ArtValidation")
	int32 NumWarnings = 0;

	UPROPERTY(BlueprintReadOnly, Category = "ArtValidation")
	FString Messages;
};

#if WITH_EDITOR
/**
 * 美术资产最小验证器（对应 Unity 侧的制作单校验 check_recipe.py，但跑在 UE 的
 * EditorValidatorSubsystem / Data Validation 体系里）。
 *
 * 覆盖检查：
 *  1. 资产命名前缀：BT_（行为树）、BB_（黑板）、SM_（静态网格）、SK_（骨骼网格）、
 *     T_（贴图）、M_（材质）、BP_（蓝图）——不符合给警告，不阻断。
 *  2. 无悬空引用：
 *     a. 硬引用：对象属性指向的 UObject 必须有效（IsValidLowLevelFast 且未被标记销毁）；
 *     b. 软引用：FSoftObjectProperty 指向的包必须真实存在于磁盘（FPackageName::DoesPackageExist）；
 *     c. 行为树黑板：BlackboardAsset 若为空给警告（无黑板的行为树不可运行），非空则必须有效。
 *
 * 用法（Python / Data Validation 面板）：
 *   EditorValidatorSubsystem.AddValidator(UArtAssetValidator())
 *   EditorValidatorSubsystem.ValidateAssetsWithSettings(...)
 * 或直接调用静态函数 ValidateArtAsset() 拿逐资产报告。
 */
UCLASS()
class UETASKSEDITOR_API UArtAssetValidator : public UEditorValidatorBase
{
	GENERATED_BODY()

protected:
	virtual bool CanValidateAsset_Implementation(const FAssetData& InAssetData, UObject* InAsset, FDataValidationContext& InContext) const override;
	virtual EDataValidationResult ValidateLoadedAsset_Implementation(const FAssetData& InAssetData, UObject* InAsset, FDataValidationContext& InContext) override;

public:
	/** 逐资产校验（Python 可调），返回通过/错误/警告计数与消息摘要。 */
	UFUNCTION(BlueprintCallable, Category = "ArtValidation")
	static FArtValidationReport ValidateArtAsset(UObject* InAsset);

private:
	/** 类 -> 命名前缀约定；不在表里的类跳过命名检查。 */
	static const TMap<FName, FString>& NamingConventions();
	/** 与 ValidateLoadedAsset_Implementation 共用同一套检查逻辑。 */
	static void RunArtChecks(UObject* InAsset, TArray<FString>& OutErrors, TArray<FString>& OutWarnings);
};
#endif // WITH_EDITOR
