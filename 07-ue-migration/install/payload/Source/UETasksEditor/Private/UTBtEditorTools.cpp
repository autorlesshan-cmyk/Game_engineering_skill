#include "UTBtEditorTools.h"
#include "BehaviorTree/BlackboardData.h"
#include "BehaviorTree/Blackboard/BlackboardKeyType.h"
#include "BehaviorTree/Blackboard/BlackboardKeyType_Bool.h"
#include "BehaviorTree/Blackboard/BlackboardKeyType_Int.h"
#include "BehaviorTree/Blackboard/BlackboardKeyType_Float.h"
#include "BehaviorTree/Blackboard/BlackboardKeyType_Object.h"
#include "BehaviorTree/Blackboard/BlackboardKeyType_Vector.h"
#include "BehaviorTree/Blackboard/BlackboardKeyType_Name.h"
#include "BehaviorTree/Blackboard/BlackboardKeyType_Class.h"
#include "UObject/Package.h"

bool UUTBtEditorTools::AddBlackboardKey(UBlackboardData* Blackboard, FName KeyName,
                                        FName KeyTypeClassName, UClass* BaseObjectClass,
                                        bool bInstanceSynced)
{
    if (!Blackboard || KeyName.IsNone())
    {
        return false;
    }
    UClass* KeyClass = nullptr;
    const FString TypeName = KeyTypeClassName.ToString().ToLower();
    if (TypeName == TEXT("object"))      { KeyClass = UBlackboardKeyType_Object::StaticClass(); }
    else if (TypeName == TEXT("bool"))   { KeyClass = UBlackboardKeyType_Bool::StaticClass(); }
    else if (TypeName == TEXT("int"))    { KeyClass = UBlackboardKeyType_Int::StaticClass(); }
    else if (TypeName == TEXT("float"))  { KeyClass = UBlackboardKeyType_Float::StaticClass(); }
    else if (TypeName == TEXT("vector")) { KeyClass = UBlackboardKeyType_Vector::StaticClass(); }
    else if (TypeName == TEXT("name"))   { KeyClass = UBlackboardKeyType_Name::StaticClass(); }
    else if (TypeName == TEXT("class"))  { KeyClass = UBlackboardKeyType_Class::StaticClass(); }
    if (!KeyClass)
    {
        return false;
    }

    // 已存在同名键则直接返回成功（幂等）
    for (const FBlackboardEntry& Entry : Blackboard->Keys)
    {
        if (Entry.EntryName == KeyName)
        {
            return true;
        }
    }

    UBlackboardKeyType* KeyType = NewObject<UBlackboardKeyType>(
        Blackboard, KeyClass, NAME_None, RF_Transactional);
    if (!KeyType)
    {
        return false;
    }
    if (UBlackboardKeyType_Object* ObjectType = Cast<UBlackboardKeyType_Object>(KeyType))
    {
        ObjectType->BaseClass = BaseObjectClass;
    }

    FBlackboardEntry Entry;
    Entry.EntryName = KeyName;
    Entry.KeyType = KeyType;
    Entry.bInstanceSynced = bInstanceSynced;
    Blackboard->Keys.Add(Entry);
    Blackboard->MarkPackageDirty();
    return true;
}

TArray<FName> UUTBtEditorTools::GetBlackboardKeyNames(UBlackboardData* Blackboard)
{
    TArray<FName> Names;
    if (Blackboard)
    {
        for (const FBlackboardEntry& Entry : Blackboard->Keys)
        {
            Names.Add(Entry.EntryName);
        }
    }
    return Names;
}
