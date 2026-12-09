# 验证记录（如实）

执行日期：2026-12-02（五段动作采样：2026-12-07）

## 已验证

| 项 | 方式 | 结果 |
|---|---|---|
| 制作单校验 | `python scripts/check_recipe.py assets/recipe.example.json` | ✅ OK |
| 校验器自测 | `python scripts/selftest.py` | ✅ **6/6** |
| Blender 结构审计 | 生成测试场景（立方体 + 单骨 + attack 动作）→ `blender -b` 跑审计 | ✅ 输出三角面/UV/骨架/动作/采样帧 |
| Tripo 鉴权 | `python scripts/tripo_client.py auth-check` | ✅ key 有效 |
| Tripo 上传 | 真实图片上传 `/v3/files` | ✅ 返回 `file_token` |
| Unity 接入（合成资源） | 构建播放器跑 `WiringProbe` | ✅ **7/7** |
| **Unity 接入（真实资产）** | 9CG Archer prefab（4 个渲染器 / hand_r 骨骼），构建播放器 | ✅ **7/7**：零可见帧、只显现一次、挂点动画中跟随（误差 0.0000）、池化复位 |
| **五段动作采样（真实资产）** | Blender 逐帧采样 2 个真实 FBX（60 fps），速度/位移切五段 | ✅ 2 片段 × 5 点；坐标二次复算最大误差 **4.8e-5 m**；起/极值/回收为**启发式** |

## 五段动作采样（真实资产，Blender）

素材（`/tmp/archer-work/`，从 `Archer Animation Pack 1.0.unitypackage` 解包，未改原文件）：

| 片段 | 文件 | 帧范围 | 时长 | 骨骼 | 主手 |
|---|---|---|---|---|---|
| Combo_Attack_02_All | `Combo_Attack_02_All.fbx` | 1–256 | 4.25 s @60fps | 94 | hand_r |
| Hit_Combat_Death | `Hit_Combat_Death.fbx` | 1–181 | 3.00 s @60fps | 94 | hand_r |

**方法**（脚本 `scripts/blender_five_segment.py`，只读，不保存 .blend）：

1. Blender 导入 FBX，`frame_set` 逐帧求值，取 `pose.bone.head` 的 `matrix_world` 坐标（`pelvis / head / hand_l / hand_r`）；
2. 手部速度 `v[i] = |p[i]-p[i-1]| × fps`（m/s，首帧置 0）；另做 5 帧中心平滑仅用于「起」判定与画图；
3. 切段：`起`＝触达前首个「连续 3 帧平滑速度 ≤ 0.10×峰值」；`触达`＝手速原始 argmax；`极值`＝触达后至「手速首次低于全片均值 + 0.20 s」窗口内、相对触达帧位移最大的帧；`回收`＝极值后首个原始手速 < 全片均值的帧；`结束`＝末帧；
4. 输出 JSON（帧号／秒／归一化进度／关键骨骼世界坐标／手速，含逐帧序列与轨迹，可重画）与 PNG。

### 结果：Combo_Attack_02_All（全片均速 6.67 m/s）

| 段 | 帧 | 秒 | 归一化 | 手速 m/s | 判定 |
|---|---|---|---|---|---|
| 起 | 10 | 0.150 | 0.035 | 2.96 | heuristic |
| 触达 | 71 | 1.167 | 0.275 | 43.83 | deterministic |
| 极值 | 80 | 1.317 | 0.310 | 2.81 | heuristic |
| 回收 | 81 | 1.333 | 0.314 | 2.49 | heuristic |
| 结束 | 256 | 4.250 | 1.000 | 0.05 | deterministic |

- `hand_r` 峰值处单帧位移 **0.73 m**（f70→f71），是全片最快一击；
- 该 clip 是 **4 段连击拼接**：手速爆发检出 5 处（f25 / f71 / f118 / f134 / f188），五段只锚定**全局最快一击**（f71），其余三击未单独成段；
- 5 帧平滑后峰值落在 f127（23.11 m/s）而非 f71，说明原始峰值是**单帧跳变型**的快速出手；两值都写进 JSON（`method.smoothed_peak`）供对照；
- 极值与回收相邻（f80→f81）：手在极值处已接近静止（2.81 → 2.49 m/s，均低于全片均速 6.67），按字面规则回收帧就在极值后一帧——这是数据本身的形态，不做修饰。

### 结果：Hit_Combat_Death（全片均速 1.15 m/s）

| 段 | 帧 | 秒 | 归一化 | 手速 m/s | 判定 |
|---|---|---|---|---|---|
| 起 | 62 | 1.017 | 0.339 | 0.37 | heuristic |
| 触达 | 89 | 1.467 | 0.489 | 3.96 | deterministic |
| 极值 | 110 | 1.817 | 0.606 | 2.62 | heuristic |
| 回收 | 123 | 2.033 | 0.678 | 1.04 | heuristic |
| 结束 | 181 | 3.000 | 1.000 | 0.00 | deterministic |

- 该片前 1 s 仍在受击摆动，**第一个稳定帧落在 f62**（0.37 m/s），之前没有 3 帧连续稳定；
- 「触达」在受击死亡里**没有打击语义**，只是手速峰值（f89，倒地过程最快）；这一段的段名是机械映射，不能当"命中帧"用。

### 启发式边界（哪些不是精确判定）

| 段 | 为什么是启发式 |
|---|---|
| 起 | 「稳定」的阈值（峰值 10%）与确认窗（3 帧）是自定的；阈值改 15% 会前移 1–2 帧 |
| 极值 | 「位移」可从首帧、从触达帧、或从骨盆量；窗口长度也自定。本次用「相对触达帧」，换口径会得到不同帧 |
| 回收 | 按需求字面实现（首个低于全片均值的帧），但"平均"若改为某一击的局部均值，回收帧会后移 |
| 触达 | 规则确定（原始 argmax），但依赖采样帧率；60 fps 下 1 帧 = 16.7 ms，144 fps 重采样可能换帧 |

## 证据文件

| 文件 | 内容 |
|---|---|
| `evidence/five_segment_Combo_Attack_02_All.json` | 五段采样 + 逐帧手速/位移序列 + 四根关键骨骼轨迹 + 方法参数 |
| `evidence/five_segment_Combo_Attack_02_All.png` | 侧视/俯视轨迹（去根）＋手速曲线＋五段标注＋数值表 |
| `evidence/five_segment_Hit_Combat_Death.json` | 同上（受击死亡片段） |
| `evidence/five_segment_Hit_Combat_Death.png` | 同上 |

复现：

```bash
# Blender 路径由 scripts/blender_env.py 探测；B 也可以手动指定
B="$(python3 scripts/blender_env.py --blender)"   # Windows: $B = python scripts\blender_env.py --blender
PY="${PLOT_PYTHON:-python3}"   # 需要 Pillow；没有就只输出 JSON、不画 PNG
"$B" -b --python scripts/blender_five_segment.py -- \
  --fbx /tmp/archer-work/Combo_Attack_02_All.fbx \
  --out evidence/five_segment_Combo_Attack_02_All.json \
  --png evidence/five_segment_Combo_Attack_02_All.png --plot-python "$PY"
# 只重画（不跑 Blender）
"$PY" scripts/blender_five_segment.py --plot evidence/five_segment_Combo_Attack_02_All.json \
  --png evidence/five_segment_Combo_Attack_02_All.png
```

复核：另起一次 Blender 导入同一 FBX，直接读五个采样帧的 `hand_r` 世界坐标与 JSON 比对，最大误差 **4.8e-5 m**（四舍五入量级），非人工填数。

## 未验证

| 项 | 原因 |
|---|---|
| Tripo 生成 | 账号 **余额不足**（HTTP 403 `Insufficient balance`），提交被拒；不扣费 |
| Unity 接入（真实资产） | 用合成资源验证了逻辑；真实模型/动作/工程仍待在真实工程里跑 |
| 动作观感（好不好看 / 打击感） | 采样只给**帧位与数值**，不评价表演质量；需要人在引擎里看 |
| 触达帧与"判定帧"的一致性 | 本采样给的是手速峰值，是否等于策划配置的伤害判定帧，需在 Unity 里对照 Animator 事件验证（本轮按要求未开 Unity） |

## 证据边界

- Blender 审计证明**脚本能读**，不证明**资产合格**；
- Tripo 鉴权与上传证明**通路可用**，不证明**生成可用**；
- 五段采样证明**能算、能复现、数值自洽**，不证明**段位符合美术意图**——起/极值/回收是启发式，`Combo_Attack_02_All` 为 4 段连击拼接，五段只描述其中最快一击；
- 任何"验收通过"都必须来自真实资产在真实工程里的运行，不由上述任一项推断。
