using UnrealBuildTool;
public class UETasksEditor : ModuleRules
{
    public UETasksEditor(ReadOnlyTargetRules Target) : base(Target)
    {
        PCHUsage = PCHUsageMode.UseExplicitOrSharedPCHs;
        // 编辑器专用模块：美术资产校验器（UArtAssetValidator）与编辑器侧美术工具
        // （UArtAssetTools）。之所以独立成 Editor 模块而不是放进 UETasks：
        // UEditorValidatorBase 来自编辑器模块 DataValidation，游戏目标（Game target）
        // 的 UHT 解析运行时模块时无法解析其父类；Editor 类型的模块只参与编辑器构建，
        // 从根上避免该问题（UE 官方对编辑器专用 UCLASS 的推荐做法）。
        PrivateDependencyModuleNames.AddRange(new string[] {
            "Core",
            "CoreUObject",
            "Engine",
            "AIModule",              // UBehaviorTree / UBlackboardData
            "DataValidation",        // UEditorValidatorBase / EditorValidatorSubsystem
            "AssetRegistry",         // FAssetRegistryModule
            "MeshDescription",       // UMeshDescriptionBase / FPolygonGroupID
            "StaticMeshDescription", // UStaticMeshDescription::CreateCube
            "UETasks"                // BTTask_CastSkill（v1.9.0：把真实动画配置写进行为树节点）
        });
    }
}
