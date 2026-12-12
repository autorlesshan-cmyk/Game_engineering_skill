using UnrealBuildTool;
public class UETasks : ModuleRules
{
    public UETasks(ReadOnlyTargetRules Target) : base(Target)
    {
        PCHUsage = PCHUsageMode.UseExplicitOrSharedPCHs;
        PublicDependencyModuleNames.AddRange(new string[] {
            "Core", "CoreUObject", "Engine", "AIModule", "GameplayTasks", "NavigationSystem"
        });
    }
}
