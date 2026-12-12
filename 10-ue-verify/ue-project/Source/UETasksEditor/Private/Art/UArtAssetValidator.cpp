#include "Art/UArtAssetValidator.h"

#if WITH_EDITOR
#include "Misc/DataValidation.h"
#include "Misc/PackageName.h"
#include "AssetRegistry/AssetData.h"
#include "BehaviorTree/BehaviorTree.h"
#include "BehaviorTree/BlackboardData.h"
#include "Engine/StaticMesh.h"
#include "Engine/SkeletalMesh.h"
#include "Engine/Texture2D.h"
#include "Materials/Material.h"
#include "Engine/Blueprint.h"

namespace
{
	bool IsValidReference(const UObject* Obj)
	{
		return Obj && Obj->IsValidLowLevelFast() && !Obj->IsUnreachable();
	}

	/** 软引用指向的包是否真实存在于磁盘（不加载，只看文件）。 */
	bool SoftPathExists(const FSoftObjectPath& Path)
	{
		if (Path.IsNull())
		{
			return true; // 空软引用不算悬空，由具体语义决定是否告警
		}
		const FString PackageName = Path.GetLongPackageName();
		return FPackageName::DoesPackageExist(PackageName);
	}
}

const TMap<FName, FString>& UArtAssetValidator::NamingConventions()
{
	static const TMap<FName, FString> Conventions = {
		{ TEXT("BehaviorTree"),    TEXT("BT_") },
		{ TEXT("BlackboardData"),  TEXT("BB_") },
		{ TEXT("StaticMesh"),      TEXT("SM_") },
		{ TEXT("SkeletalMesh"),    TEXT("SK_") },
		{ TEXT("Texture2D"),       TEXT("T_")  },
		{ TEXT("Material"),        TEXT("M_")  },
		{ TEXT("Blueprint"),       TEXT("BP_") },
	};
	return Conventions;
}

bool UArtAssetValidator::CanValidateAsset_Implementation(const FAssetData& InAssetData, UObject* InAsset, FDataValidationContext& InContext) const
{
	if (!InAsset)
	{
		return false;
	}
	const UClass* AssetClass = InAsset->GetClass();
	return AssetClass->IsChildOf<UBehaviorTree>()
		|| AssetClass->IsChildOf<UBlackboardData>()
		|| AssetClass->IsChildOf<UStaticMesh>()
		|| AssetClass->IsChildOf<USkeletalMesh>()
		|| AssetClass->IsChildOf<UTexture2D>()
		|| AssetClass->IsChildOf<UMaterial>()
		|| AssetClass->IsChildOf<UBlueprint>();
}

void UArtAssetValidator::RunArtChecks(UObject* InAsset, TArray<FString>& OutErrors, TArray<FString>& OutWarnings)
{
		if (!InAsset)
		{
			OutErrors.Add(TEXT("资产为空"));
			return;
		}

		// ---- 1. 命名前缀 ----
		const FName ClassName = InAsset->GetClass()->GetFName();
		if (const FString* Prefix = UArtAssetValidator::NamingConventions().Find(ClassName))
		{
			if (!InAsset->GetName().StartsWith(*Prefix))
			{
				OutWarnings.Add(FString::Printf(
					TEXT("命名前缀不符合约定：%s 应使用 %s 前缀，实际名为 %s"),
					*ClassName.ToString(), **Prefix, *InAsset->GetName()));
			}
		}

		// ---- 2. 悬空引用：硬引用 + 软引用 ----
		// 说明：直接扫描对象属性（非数组元素/嵌套结构体内部）；数组内对象引用由
		// UHT 生成代码保证生命周期，不在此最小验证器覆盖范围（文档已声明）。
		for (TFieldIterator<FProperty> It(InAsset->GetClass()); It; ++It)
		{
			const FProperty* Prop = *It;
			if (Prop->HasAnyPropertyFlags(CPF_Transient))
			{
				continue;
			}

			if (const FObjectPropertyBase* ObjProp = CastField<FObjectPropertyBase>(Prop))
			{
				UObject* Value = ObjProp->GetObjectPropertyValue_InContainer(InAsset);
				if (Value != nullptr && !IsValidReference(Value))
				{
					OutErrors.Add(FString::Printf(TEXT("悬空硬引用：%s 指向无效对象 %s"),
						*Prop->GetName(), *Value->GetName()));
				}
			}
			else if (const FSoftObjectProperty* SoftProp = CastField<FSoftObjectProperty>(Prop))
			{
				const FSoftObjectPtr* SoftPtr = SoftProp->ContainerPtrToValuePtr<FSoftObjectPtr>(InAsset);
				if (SoftPtr && !SoftPtr->IsNull() && !SoftPathExists(SoftPtr->ToSoftObjectPath()))
				{
					OutErrors.Add(FString::Printf(TEXT("悬空软引用：%s -> %s（磁盘上不存在）"),
						*Prop->GetName(), *SoftPtr->ToSoftObjectPath().ToString()));
				}
			}
		}

		// ---- 3. 行为树黑板 ----
		if (const UBehaviorTree* BT = Cast<UBehaviorTree>(InAsset))
		{
			if (BT->BlackboardAsset == nullptr)
			{
				OutWarnings.Add(TEXT("行为树未设置黑板（BlackboardAsset 为空）：任务里用到黑板键时运行期会失败"));
			}
			else if (!IsValidReference(BT->BlackboardAsset))
			{
				OutErrors.Add(TEXT("行为树黑板引用无效（悬空）"));
			}
		}
}

FArtValidationReport UArtAssetValidator::ValidateArtAsset(UObject* InAsset)
{
	FArtValidationReport Report;
	if (!InAsset)
	{
		Report.bPassed = false;
		Report.NumErrors = 1;
		Report.Messages = TEXT("资产为空");
		return Report;
	}

	TArray<FString> Errors, Warnings;
	RunArtChecks(InAsset, Errors, Warnings);

	Report.NumErrors = Errors.Num();
	Report.NumWarnings = Warnings.Num();
	Report.bPassed = Errors.Num() == 0;

	TArray<FString> Lines;
	for (const FString& E : Errors)
	{
		Lines.Add(FString::Printf(TEXT("ERROR %s: %s"), *InAsset->GetName(), *E));
	}
	for (const FString& W : Warnings)
	{
		Lines.Add(FString::Printf(TEXT("WARN  %s: %s"), *InAsset->GetName(), *W));
	}
	if (Lines.Num() == 0)
	{
		Lines.Add(FString::Printf(TEXT("OK    %s (%s)"), *InAsset->GetName(), *InAsset->GetClass()->GetName()));
	}
	Report.Messages = FString::Join(Lines, TEXT("\n"));
	return Report;
}

EDataValidationResult UArtAssetValidator::ValidateLoadedAsset_Implementation(const FAssetData& InAssetData, UObject* InAsset, FDataValidationContext& InContext)
{
	if (!InAsset)
	{
		InContext.AddError(FText::FromString(TEXT("资产为空，无法校验")));
		return EDataValidationResult::Invalid;
	}

	TArray<FString> Errors, Warnings;
	RunArtChecks(InAsset, Errors, Warnings);

	for (const FString& E : Errors)
	{
		InContext.AddError(FText::FromString(E));
	}
	for (const FString& W : Warnings)
	{
		InContext.AddWarning(FText::FromString(W));
	}

	// 警告不阻断（资产仍可通过），有错误才判 Invalid。
	return Errors.Num() > 0 ? EDataValidationResult::Invalid : EDataValidationResult::Valid;
}
#endif // WITH_EDITOR
