# 变更记录

## 2.3.0 — Blender 路径跨平台探测

- 新增 `scripts/blender_env.py`：纯标准库探测 Blender（`BLENDER_PATH` → macOS
  `/Applications/Blender.app` 与 Steam → Windows `C:\Program Files\Blender Foundation\Blender*\blender.exe`），
  支持 `--json` / `--blender` / `--version`，找不到时退出码 1 并打印手动指定方法。
- `README.md`、`SKILL.md`、`docs/verification.md` 的 Blender 命令改为
  `B="$(python3 scripts/blender_env.py --blender)"`，不再写死 Steam 路径。

## 2.2.0 — 五段采样与运行时判定帧对照

## 2.1.0 — 五段动作采样

- 新增 `scripts/blender_five_segment.py`：逐帧采样手部骨骼，输出起/触达/极值/回收/结束；
- 两段真实动画的采样结果与轨迹图（`evidence/five_segment_*.json` / `.png`）；
- 明确标注启发式判定（起/极值/回收），触达为速度峰值（确定）；
- 发现该 Combo 实为 4 段连击拼接，五段只锚定最快一击。

# 变更记录

## 2.0.0 — 验收优先重写

**保留**
- 制作单（视觉身份、独立部件、挂点、预算、质量）
- 灰模结构检查（同侧、朝向、多余肢体、内腔）
- 五段动作采样（起/触达/极值/回收/结束）
- 枢轴 ≠ 包围盒中心 ≠ 承托面
- 可见性时序（创建前声明 → 入场隐藏 → 渲染前应用）
- 对象池复位

**替换**
- 公司内部媒体平台通道 → 可插拔生成适配层 + 公开 API 参考实现
- 公司路径与案例 → 通用表述

**新增**
- 制作单校验脚本 + 6 条自测
- Blender 结构审计脚本（只读）+ 测试场景生成器
- 验证记录 `docs/verification.md`
- Unity 接入小工具：`VisibilityGate` / `AttachmentPoint` / `PoolReset`
- Unity 接入自检播放器（合成资源 7/7）

**未做**
- Tripo 生成（余额不足）；Unity 接入未在真实资产上执行

## 1.0.0 — 内部版

公司资产管线专用（内部媒体平台 + 内部路径）。仅存档。
