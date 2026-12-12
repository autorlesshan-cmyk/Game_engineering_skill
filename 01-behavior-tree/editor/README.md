# 技能编辑器（Unity 编辑器扩展，可选）

在 Unity 里可视化编辑 `skills/*.json`，保存为**运行时可直接加载**的技能 JSON。
编辑器产物与手写 JSON 完全等价：同一份内容经过编辑器保存后，除格式空白外逐 token 一致；
手写文件载入编辑器、不改动直接保存也保持等价（幂等）。等价性由 Unity batchmode 测试证明
（`editor/SkillEditorBatchTests.cs`，证据 `evidence/equivalence_test.log`）。

本目录只放编辑器代码，**不属于运行时**。`runtime/` 仍是零依赖（不引用 Unity / UnityEditor /
第三方库）。编辑器代码全部包在 `#if UNITY_EDITOR` 里，并且必须放在 Unity 的 `Editor` 目录
（`Assets/Editor/`），因此不会进入玩家构建。

## 安装

1. 把 `runtime/*.cs` 复制到工程的普通脚本目录（例如 `Assets/Scripts/Runtime/`）；
2. 把 `editor/*.cs` 复制到 `Assets/Editor/`（**必须**是 Editor 目录；不要放到运行时目录）；
3. 回到 Unity，等待编译；菜单 `Tools → DSH → 技能编辑器` 打开窗口。

不需要任何第三方包，不依赖 Newtonsoft / System.Text.Json —— 编辑器内置最小 JSON 读写器
（`SkillJson.cs`），并为"字段顺序稳定 / 数字原样写回"做了有序对象与数字字面量保留。

## 技能目录

按以下顺序探测 `skills/`：

1. 窗口工具栏「选择目录…」手动指定；
2. 环境变量 `DSH_SKILLS_DIR`；
3. `<Unity 工程根>/skills`；
4. `Assets/Skills`、`Assets/skills`、`Assets/Resources/Skills`。

工程根 = `Application.dataPath` 的父目录。找不到时默认使用 `<工程根>/skills`，新建/保存时自动创建。

## 功能

| 功能 | 说明 |
|---|---|
| 技能列表 | 列出技能目录下所有 `*.json`；`●` 正常、`✗` 运行时加载失败（鼠标悬停可看列表里的错误行） |
| 字段编辑 | 技能 ID、名称、`cooldown`、`animClip`、`animEnd`、`cancelableFrom`、阶段列表、事件 |
| 阶段 | 每个阶段显示**开始/结束时间（由 duration 前向累加自动计算）**、可编辑阶段名与时长；上移/下移/删除 |
| 事件 | `playAnim`（clip）、`hitbox`（**命中半径 / 前向偏移 / 伤害 / 最大目标数**）、`vfx`（id）、`move`（distance/duration）、自定义类型（通用参数表） |
| 校验（保存前） | 必填项非空、阶段时间单调递增且不重叠、事件 at 落在阶段内、`animEnd ∈ [0,1]`、`cooldown ≥ 0`；**有错误时拒绝保存**，字段红字高亮并列出错误 |
| 保存 | 写回 `<skills>/<id>.json`，规范格式（字段顺序固定、2 空格缩进、事件单行内联），原子写入 |
| 新建 / 复制 / 删除 | 新建自动起唯一 ID；复制生成深拷贝副本；删除需确认 |
| 运行时一致性 | 每次载入/保存后调用运行时 `SkillBook.AddJson` 实际加载，展示 `id / 阶段数 / 总时长 / cooldown / animEnd`；若编辑器模型与运行时解析结果有字段差异会列出来 |
| 运行时校验 | 工具栏「用运行时重新校验」手动触发上述检查 |

> 说明：运行时 schema 里 `animEnd` 是**技能级**字段（不是每阶段一个）；阶段的"开始/结束"
> 由各阶段 `duration` 顺序累加得到，JSON 不单独存 start/end。编辑器按运行时真实 schema 实现，
> 不额外发明字段，因此编辑器产物与手写 JSON 能严格等价。

## 保存格式

```json
{
  "id": "editor_sword_dance",
  "name": "编辑器生成·旋刃乱舞",
  "cooldown": 2.5,
  "animClip": "Combo_Attack_02_All",
  "animEnd": 0.4,
  "cancelableFrom": 0.65,
  "phases": [
    {
      "name": "前摇",
      "duration": 0.4,
      "events": [
        { "type": "playAnim", "at": 0.0, "args": { "clip": "attack" } },
        { "type": "vfx", "at": 0.15, "args": { "id": "windup_glow" } }
      ]
    }
  ]
}
```

- 可选字段（`cooldown` / `animClip` / `animEnd` / `cancelableFrom`）载入时"有就保留、没有就不补"，
  保证手写文件幂等；新建技能默认写 `cooldown` 与 `animEnd`。
- 载入时保留数字字面量（`"3.0"` 不会变成 `"3"`、`"0"` 不会变成 `"0.0"`），只有真正编辑过的
  数字才按规范格式写回（浮点带小数点、整数型参数不带）。
- 不在运行时 schema 内的额外字段会**原样保留**（顶层/阶段/事件都保留），不会因为过一遍编辑器而丢失。

## 等价性 / 幂等测试（Unity batchmode）

```bash
UNITY="/Applications/Unity/Hub/Editor/2022.3.62f3c1/Unity.app/Contents/MacOS/Unity"
# 工程需包含：Assets/Scripts/Runtime/(runtime/*.cs)、Assets/Editor/(editor/*.cs)、<工程根>/skills/(skills/*.json)
"$UNITY" -batchmode -nographics -projectPath /tmp/unity-skill-editor \
  -executeMethod DSH.SkillEditor.SkillEditorBatchTests.Run \
  -logFile /tmp/equivalence.log
```

判据（测试自己打印）：

- `T2.2` 编辑器从零生成的技能 JSON ↔ 手写基准 `skills/editor_sword_dance.json`：除格式空白外逐 token 等价；
- `T2.3` 规范化后 SHA256 一致；`T2.4` 逐字段无差异；`T2.5` 运行时 `SkillParser` 解析两份 JSON 语义一致；
- `T3` 每个现有手写技能：载入 → 不改动 → 保存，与原文件逐 token 等价、回读字段无变化；
- `T4` 校验门禁：空 ID / animEnd 越界 / 时长为 0 / 负冷却 / 事件越界 / 零阶段 / 空名称全部拦截，
  非法模型 `SaveFile` 拒绝写盘；合法模型可保存；
- `T5` 写盘文件可回读、通过运行时一致性检查；
- `T6` 运行时 `SkillBook` 真实加载编辑器产物、施放、触发 hitbox、冷却从施放结束起算；
- `T7` 所有现有技能与异常内容检查（异常内容不会被静默放过）；
- `T8` 新建/复制/阶段窗口计算。

最后一行 `ALL PASS (N/N)` 即通过；报告落在 `<工程根>/editor_output/equivalence_test.log`。

## 已知限制

- 窗口按钮的**手动点选流程**没有自动化（batchmode 无 GUI）；自动化覆盖的是 UI 背后的模型 /
  JSON 读写 / 校验 / 保存 / 运行时一致性逻辑，UI 本身只做了编译验证，见 README「未验证项」。
- 数值字段用 Unity 的 `FloatField` 编辑，保存精度到小数点后 5 位；手写 JSON 里超过 5 位小数的
  数值若在 UI 里点过（即使没改），会按 5 位精度回写。不用 UI 的批处理路径不受影响。
- 自定义事件类型的参数用通用 key/value 表编辑（支持 string/number/bool）；运行时只读这三种类型。
- 编辑器文件必须放在 `Assets/Editor/` 之类的 Editor 目录；否则普通程序集编译时找不到
  `UnityEditor` 命名空间（`#if UNITY_EDITOR` 只保证玩家构建不编译这些代码）。
