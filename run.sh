#!/usr/bin/env bash
# supagent 启动器（开发/免安装运行；相对本脚本定位，clone 后直接可用）
export HOME="${HOME:-/home/user}"
APP="$(cd "$(dirname "$0")" && pwd)/app"
export PYTHONPATH="$APP:$APP/lib${PYTHONPATH:+:$PYTHONPATH}"
export QT_QPA_PLATFORM="${QT_QPA_PLATFORM:-xcb}"

# ── Qt6 中文输入（fcitx）──
# PySide6 自带插件缺 fcitx 前端，随包补充 Qt6 版 fcitx 平台输入法插件（app/lib/qt6-ime）。
export QT_IM_MODULE="${QT_IM_MODULE:-fcitx}"
export XMODIFIERS="${XMODIFIERS:-@im=fcitx}"
IME_DIR="$APP/lib/qt6-ime"
if [ -d "$IME_DIR" ]; then
  PRELOAD=""
  # 本机 libstdc++ 缺 CXXABI_1.3.15 时，预载随包新版 libstdc++（向后兼容）
  SYS_LIBSTD="$(ls /usr/lib/aarch64-linux-gnu/libstdc++.so.6 /lib/aarch64-linux-gnu/libstdc++.so.6 2>/dev/null | head -1)"
  if [ -n "$SYS_LIBSTD" ] && ! strings "$SYS_LIBSTD" 2>/dev/null | grep -q "CXXABI_1.3.15"; then
    PRELOAD="$IME_DIR/libstdc++.so.6"
  fi
  # Qt 6.8.0 运行时与插件（6.8.3 构建）的 1 个私有 API 符号垫片
  if [ -f "$IME_DIR/libqt68_abi_shim.so" ]; then
    PRELOAD="${PRELOAD:+$PRELOAD }$IME_DIR/libqt68_abi_shim.so"
  fi
  if [ -n "$PRELOAD" ]; then
    export LD_PRELOAD="$PRELOAD${LD_PRELOAD:+ $LD_PRELOAD}"
  fi
fi

PY="/home/user/.workbuddy/binaries/python/versions/3.13.12/bin/python3"
[ -x "$PY" ] || PY="$(command -v python3)"
cd "${SUPAGENT_WORKSPACE:-$PWD}"
exec "$PY" -m supagent "$@"
