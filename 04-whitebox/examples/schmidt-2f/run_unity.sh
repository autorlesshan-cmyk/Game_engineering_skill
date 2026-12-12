#!/usr/bin/env bash
# 一键复现：从 spec.py 生成数据 → 建 Unity 工程 → 建两层白模 → headless 播放器实测+走访。
#
#   bash examples/schmidt-2f/run_unity.sh
#
# 依赖：Unity 2022.3（用 scripts/unity_env.py 探测；也可 UNITY_EDITOR_PATH 指定）。
# 产物：examples/schmidt-2f/{plan.json,measured.json,evidence/*}
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
WORK="${WB_MULTI_WORK:-/tmp/wbmulti}"
PROJ="$WORK/unity"
U="${UNITY_EDITOR_PATH:-$(python3 "$ROOT/scripts/unity_env.py" --editor)}"

echo "== 1/5 解析原图 + 生成数据"
python3 "$HERE/parse_svg.py"
python3 "$HERE/build_data.py"
python3 "$HERE/validate_model.py"

echo "== 2/5 建 Unity 工程（$PROJ）"
rm -rf "$PROJ" "$WORK/WbMultiPlayer.app"
"$U" -batchmode -nographics -quit -createProject "$PROJ" -logFile "$WORK/create.log"
mkdir -p "$PROJ/Assets/Scripts" "$PROJ/Assets/Editor"
cp "$HERE/WbMultiData.cs" "$HERE/WbMulti.cs" "$PROJ/Assets/Scripts/"
cp "$HERE/BuildWbMulti.cs" "$PROJ/Assets/Editor/"

echo "== 3/5 建场景 + 打 headless 播放器"
"$U" -batchmode -nographics -quit -projectPath "$PROJ" \
     -executeMethod BuildWbMulti.Run -logFile "$WORK/build.log"

echo "== 4/5 播放器里做逐接口实测 + 上下楼 + 连续走访"
"$WORK/WbMultiPlayer.app/Contents/MacOS/wbmulti" -batchmode -nographics \
     -logFile "$WORK/player.log" -wbout "$HERE" || true

echo "== 5/5 对账"
python3 "$ROOT/scripts/check_interfaces.py" "$HERE/plan.json" "$HERE/measured.json"
echo "完成。证据：$HERE/evidence/"
