#!/bin/bash
# FKB 全量回归入口。
#
# 每项都是一个独立进程（Tk 全局状态、SIP 都怕互相污染），任何一项挂了
# 都会继续跑完后面的，最后统一汇总 —— 一次就能看到所有问题。
#
# 用法: bash tests/run_all.sh
set -u

cd "$(dirname "$0")/.." || exit 1
export PYTHONIOENCODING=utf-8

PY="py"
PYVER="-3.14"
FAILED=()
PASSED=()

run_one() {
    local name="$1"; shift
    echo
    echo "=================================================================="
    echo ">>> $name"
    echo "=================================================================="
    if "$@"; then
        PASSED+=("$name")
    else
        FAILED+=("$name")
        echo ">>> $name 失败"
    fi
}

run_one "1/11 主回归"        $PY $PYVER tests/main_check.py
run_one "2/11 隐形命中层"    $PY $PYVER tests/hitlayer_check.py
run_one "3/11 运行态镂空"    $PY $PYVER tests/hollow_check.py
run_one "4/11 切换配置按钮"  $PY $PYVER tests/switch_cfg_check.py
run_one "5/11 手柄驱动安装"  $PY $PYVER tests/vigem_check.py
run_one "6/11 悬浮球拖动"    $PY $PYVER tests/ball_drag_check.py
run_one "7/11 手柄设置"      $PY $PYVER tests/gamepad_stick_check.py
run_one "8/11 配置缓存"      $PY $PYVER tests/cfg_cache_check.py
run_one "9/11 批量编辑/默认模式" $PY $PYVER tests/batch_edit_check.py
run_one "10/11 方形摇杆"    $PY $PYVER tests/square_stick_check.py
run_one "11/11 切换按下"    $PY $PYVER tests/toggle_press_check.py

echo
echo "=================================================================="
echo "汇总: ${#PASSED[@]} 组通过, ${#FAILED[@]} 组失败"
for f in "${FAILED[@]:-}"; do
    [ -n "$f" ] && echo "  失败: $f"
done
echo "=================================================================="

[ ${#FAILED[@]} -eq 0 ]
