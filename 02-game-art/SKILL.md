---
name: natural-language-game-art
description: Take a character, prop or monster asset from "we have a model and some animations" to "it is correctly wired into the game", and prove each step. Covers the production sheet (what must move independently, what must be attached where), grey-box structural checks, five-point action sampling, pivot vs mesh-center vs support-surface, first-frame visibility ordering, and object-pool reset. Generation from text or images is an optional pluggable step (Tripo reference client included). Do NOT use for: designing AI behavior (use monster-behavior-design), building levels (use plan-to-playable-whitebox), or judging pure art quality.
compatibility: 需要 Blender（命令行）+ Unity；脚本只用 Python 标准库（Blender 侧用 bpy）。3D 生成是可选适配层，不是前提。
metadata:
  version: "2.3.0"
  status: "recipe + blender audit tested; Unity wiring checklist not yet run on a real asset"
---

# 从资产到可用：验收优先的美术接入

目标不是"生成一个模型"，而是三件事：

1. **结构对**：比例、朝向、部件、骨架、UV、材质，都能分别检查；
2. **动作能验**：每个动作有起、触达、极值、回收、结束五段可采样；
3. **进引擎不出错**：挂点、承托面、可见性时序、对象池复位。

生成（文生 3D / 图生 3D）只是**入口之一**，可插拔。

---

## 0. 模式门禁

| 模式 | 触发 | 允许 | 禁止 |
|---|---|---|---|
| **审查模式**（默认） | "看看这个资产行不行" | 只读检查、出问题清单 | 改资产、改工程 |
| **接入模式** | "接到游戏里 / 修一下" | 改导入设置、写挂点、接动画 | 覆盖原资产、丢弃备份 |

---

## 1. 制作单（Production Sheet）

任何资产先写一张制作单，哪怕是已有模型。

| 字段 | 回答什么 |
|---|---|
| `identity` | 这是什么、给谁用、视觉上必须保留什么 |
| `parts` | 哪些部件要**独立运动**（披风、尾巴、武器、头发） |
| `attachments` | 挂点在哪：手、背、头、腰；朝向与缩放 |
| `support` | 承托面：脚底、坐面、桌面（**不是包围盒最低点**） |
| `actions` | 每个动作的名字、时长、关键帧、判定帧（如有） |
| `budget` | 三角面、材质数、贴图尺寸、骨骼数 |
| `quality` | 什么程度算通过（轮廓？细节？） |

模板与校验：`assets/recipe.example.json` + `scripts/check_recipe.py`。

> 制作单的价值：把"看着像"拆成**可以分别验证的决定**。

---

## 2. 结构检查（灰模）

不看材质，先看几何：

- 脸与胸前图案是否**同侧**；
- 后脑与背饰是否同侧；
- 手脚方向、是否有多余肢体、是否出现内腔；
- 左右不对称部件（耳、角、单侧武器）是否在正确一侧；
- 三角面、UV、骨架、形态键数量是否在预算内。

自动化：`scripts/blender_audit.py`（Blender 命令行跑）。

```bash
B="$(python3 scripts/blender_env.py --blender)"   # Windows PowerShell: $B = python scripts\blender_env.py --blender
"$B" -b model.blend --python scripts/blender_audit.py -- --out audit.json
```

它输出包围盒、三角面、UV 层、骨架、形态键、动作与时长、指定帧的关键骨骼坐标。
**它只查结构，不判断好不好看，也不判断动作自不自然。**

---

## 3. 动作验收（五段采样）

每个动作至少采五个时刻：

```
起 → 触达 → 极值 → 回收 → 结束
```

检查点：

- 正、侧两个视角各看一遍（衣袍、手指、武器穿透）；
- 判定帧（如有）是否落在"触达"附近；
- 动作首尾是否可循环、是否有跳帧；
- 位移类动作（冲锋/跳劈）要看根位移与脚是否打滑。

---

## 4. 装进引擎

### 4.1 枢轴、中心、承托面

三者不是一回事：

| 概念 | 用途 |
|---|---|
| 枢轴（pivot） | 旋转中心，通常在脚底或关节 |
| 包围盒中心 | 只用于粗略定位 |
| 承托面 | 真正接触地面的那一面（可能是脚底，也可能是坐面） |

**包围盒最低点常常是披风或尾巴**，拿它当落地高度会浮空或陷地。

### 4.2 可见性时序（防首帧闪现）

```
创建前声明 → 入场初始化隐藏 → 渲染前应用
```

- 实体从"隐藏"到"显现"只应发生**一次**；
- 保留原渲染器启用状态，不要把原本就禁用的节点全打开；
- 结束、中断、切场景、回收时恢复状态并释放临时材质。

### 4.3 对象池

- 复用时要复位：动画、材质属性、粒子、挂点上的临时物体；
- 池里拿出来的第一帧也要走上面的可见性时序。

---

## 5. 分层验收

| 层 | 通过标准 | 证据 |
|---|---|---|
| L1 结构 | 制作单字段齐全；灰模检查无阻断项 | `blender_audit.json` |
| L2 动作 | 五段采样 + 双方位，判定帧位置正确 | 截图/录屏 + 帧号 |
| L3 接入 | 挂点正确、承托面贴合、无首帧闪现 | 运行日志/首帧截图 |
| L4 生命周期 | 池复用、死亡、切场景后状态正确 | 日志 |
| L5 观感 | 用户终验 | 主观，不反推技术层 |

**每一层只能写：通过 / 失败 / 未执行 / 不适用（附依据）。**

---

## 6. 生成（可选适配层）

如果要从图或文字生成候选模型：

- 任何满足"上传 → 任务 ID → 轮询 → 下载 GLB"的服务都能接；
- 仓库附带 Tripo 参考实现 `scripts/tripo_client.py`（**需要账号余额**）；
- 生成结果**只是候选**，必须过第 2 节结构检查才算可用。

明确边界：生成成功 ≠ 绑定成功 ≠ 动作可用。

---

## 参考

- `assets/recipe.example.json`：制作单模板
- `scripts/check_recipe.py`：制作单校验（字段/预算/挂点/动作）
- `scripts/blender_env.py`：跨平台探测 Blender 可执行文件
- `scripts/blender_audit.py`：Blender 结构审计
- `scripts/tripo_client.py`：3D 生成参考客户端
- `docs/verification.md`：本仓库实测到哪一步
