// 编辑器侧黑板工具：直接改 UBlackboardData::Keys，绕开 Python 反射属性名差异。
// 背景：UE 5.9 上 Python 的 bb.get_editor_property("keys") 报
//   "Failed to find property 'keys'"，5.8 上可用；C++ 里 Keys 是公开成员，最稳。
#pragma once
#include "CoreMinimal.h"
#include "Kismet/BlueprintFunctionLibrary.h"
#include "UTBtEditorTools.generated.h"

class UBlackboardData;
class UBlackboardKeyType;

UCLASS()
class UUTBtEditorTools : public UBlueprintFunctionLibrary
{
    GENERATED_BODY()

public:
    /** 追加一个黑板键。KeyTypeClassName 允许 "Object"/"Bool"/"Int"/"Float"/"Vector"/"Name"/"Class"
     *  BaseObjectClass 仅 Object 类型需要（用于限定可指向的类）。返回 true 表示写入成功。 */
    UFUNCTION(BlueprintCallable, Category = "UTTools")
    static bool AddBlackboardKey(UBlackboardData* Blackboard, FName KeyName,
                                 FName KeyTypeClassName = FName(TEXT("Object")),
                                 UClass* BaseObjectClass = nullptr,
                                 bool bInstanceSynced = false);

    /** 只读：返回当前黑板键名列表，便于脚本断言。 */
    UFUNCTION(BlueprintCallable, Category = "UTTools")
    static TArray<FName> GetBlackboardKeyNames(UBlackboardData* Blackboard);
};
