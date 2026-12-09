# natural-language-game-art

Take a character or prop from "we have a model and animations" to "it is correctly wired into the game", and **prove each step**.

把一个角色/道具从"有模型和动作"做到"进游戏不出错"，并且每一步都能验。

---

## 为什么是"验收优先"

生成模型已经不是难点，难的是**生成/拿到的东西能不能用**：

```
灰模左右反了           → 进游戏才发现
动作判定帧对不上       → 打击感全靠调
包围盒最低点当落地高度 → 浮空或陷地
首帧闪现               → 玩家看到一瞬间的裸模
对象池复用没复位       → 第二只怪动作错乱
```

这份 skill 把这些拆成**分别可验证的决定**。

## 能做什么

| 输入 | 输出 |
|---|---|
| 已有模型 + 动作 | 制作单、结构审计报告、五段动作采样清单 |
| 参考图 | 生成候选（可选，需 3D 生成服务额度） |
| Unity 工程 | 挂点/承托面/可见性时序/对象池的接入检查表 |

## 用法

```bash
# 制作单校验
python3 scripts/check_recipe.py assets/recipe.example.json   # Windows 用 python
python3 scripts/selftest.py            # 6/6

# Blender 路径不写死：探测本机安装（macOS / Windows / Linux）
B="$(python3 scripts/blender_env.py --blender)"   # Windows PowerShell: $B = python scripts\blender_env.py --blender

# Blender 结构审计（只读，不改文件）
"$B" -b model.blend --python scripts/blender_audit.py -- --out audit.json

# 五段动作采样（起/触达/极值/回收/结束；只读 FBX，输出 JSON + 轨迹 PNG）
PY="${PLOT_PYTHON:-python3}"   # 需要 Pillow；没有就只输出 JSON、不画 PNG
"$B" -b --python scripts/blender_five_segment.py -- \
  --fbx attack.fbx --out evidence/five_segment_attack.json \
  --png evidence/five_segment_attack.png --hand hand_r \
  --plot-python "$PY"

# 可选：3D 生成（Tripo 参考实现，需要余额）
python3 scripts/tripo_client.py auth-check
python3 scripts/tripo_client.py image-to-model 参考图.png --out out/
```

`scripts/blender_env.py` 的探测顺序：`BLENDER_PATH` 环境变量 → macOS `/Applications/Blender.app`
与 Steam 安装 → Windows `C:\Program Files\Blender Foundation\Blender*\blender.exe`。
找不到时退出码 1，并打印手动指定方法。

## 验证状态

| 项 | 状态 |
|---|---|
| 制作单校验 + 自测 | ✅ 6/6 |
| Blender 审计脚本 | ✅ 在程序生成的测试场景上跑通 |
| Tripo 鉴权 / 上传 | ✅ 通路可用 |
| Tripo 生成 | ❌ 账号余额不足（如实记录） |
| Unity 接入（合成资源） | ✅ 7/7 |
| **Unity 接入（真实资产）** | ✅ **7/7**（9CG Archer，4 渲染器 / hand_r 挂点 / 池化） |
| 真实模型审计 | ✅ 39,194 面 / 94 骨骼 / 505 动作 |
| **五段动作采样** | ✅ 2 个真实片段各 5 点（60fps，坐标复算误差 < 5e-5 m）；起/极值/回收标注为启发式 |

详见 `docs/verification.md` 与 `docs/five-segment-vs-runtime.md`（两套方法差 7 帧的原因）。

## 目录

```
SKILL.md                 入口：模式门禁、制作单、结构、动作、接入、分层验收、生成适配
assets/recipe.example.json 制作单模板
scripts/check_recipe.py  制作单校验
scripts/blender_env.py   跨平台探测 Blender 可执行文件
scripts/blender_audit.py Blender 结构审计（只读）
scripts/blender_five_segment.py 五段动作采样（Blender 逐帧 → 速度/位移切段 → JSON+PNG）
scripts/make_test_scene.py 生成测试场景（验证审计脚本用）
scripts/tripo_client.py  3D 生成参考客户端
scripts/selftest.py      校验器自测
unity/ArtWiring.cs       可见性门 / 挂点 / 池化复位
unity/WiringProbe.cs     接入自检（合成资源）
unity/Editor/BuildWiring.cs 构建验证播放器
evidence/five_segment_*.json/.png 五段采样结果（Combo_Attack_02_All / Hit_Combat_Death）
docs/verification.md     验证记录与边界
```

## 许可

- 文档：CC BY 4.0（`LICENSE-docs`）
- 脚本：MIT（`LICENSE`）
