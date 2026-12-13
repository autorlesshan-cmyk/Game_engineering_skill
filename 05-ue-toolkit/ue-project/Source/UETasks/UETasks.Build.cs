using UnrealBuildTool;
public class UETasks : ModuleRules
{
    public UETasks(ReadOnlyTargetRules Target) : base(Target)
    {
        PCHUsage = PCHUsageMode.UseExplicitOrSharedPCHs;
        PublicDependencyModuleNames.AddRange(new string[] {
            "Core", "CoreUObject", "Engine", "AIModule", "GameplayTasks", "NavigationSystem",
            "Json"   // WbProbeRunner 运行时读 plan.json（与 Unity 侧同一份冻结清单）
        });
        // 编辑器侧的校验器/工具在独立 Editor 模块 UETasksEditor 里（见该模块 Build.cs 注释）。
    }
}
