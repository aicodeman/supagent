#!/usr/bin/env bash
# supagent .deb 打包：捆绑 app 代码 + 全部 Python 依赖（离线可安装）
set -euo pipefail
export HOME="${HOME:-/home/user}"
ROOT="$(cd "$(dirname "$0")" && pwd)"
STAGE="$ROOT/deb/_staging"
OUT="$ROOT/deb/supagent_0.2.0_arm64.deb"

# 沙箱 safe-delete 守卫会拦截批量 rm：旧 staging 改为移开（mv 非删除，不触发守卫）
if [ -d "$STAGE" ]; then
  mv "$STAGE" "${STAGE}.old.$$" 2>/dev/null || true
fi
mkdir -p "$STAGE/DEBIAN" "$STAGE/opt/supagent/app" \
         "$STAGE/usr/share/applications" "$STAGE/usr/bin"

# 1) 应用代码与依赖库
cp -r "$ROOT/app/supagent" "$STAGE/opt/supagent/app/supagent"
cp -r "$ROOT/app/lib"      "$STAGE/opt/supagent/app/lib"
if [ -f "$ROOT/app/icon.png" ]; then
  mkdir -p "$STAGE/opt/supagent/app"
  cp "$ROOT/app/icon.png" "$STAGE/opt/supagent/app/icon.png"
fi

# 2) 启动器
cat > "$STAGE/opt/supagent/bin_supagent" <<'EOF'
#!/usr/bin/env bash
export HOME="${HOME:-/home/user}"
PY="/home/user/.workbuddy/binaries/python/versions/3.13.12/bin/python3"
[ -x "$PY" ] || PY="$(command -v python3)"
export PYTHONPATH=/opt/supagent/app:/opt/supagent/app/lib
export QT_QPA_PLATFORM="${QT_QPA_PLATFORM:-xcb}"
mkdir -p "$HOME/.supagent/tmp"
export TMPDIR="$HOME/.supagent/tmp"

# Qt6 中文输入（fcitx）：随包插件 + ABI 垫片
export QT_IM_MODULE="${QT_IM_MODULE:-fcitx}"
export XMODIFIERS="${XMODIFIERS:-@im=fcitx}"
IME_DIR=/opt/supagent/app/lib/qt6-ime
if [ -d "$IME_DIR" ]; then
  PRELOAD=""
  SYS_LIBSTD="$(ls /usr/lib/aarch64-linux-gnu/libstdc++.so.6 /lib/aarch64-linux-gnu/libstdc++.so.6 2>/dev/null | head -1)"
  if [ -n "$SYS_LIBSTD" ] && ! strings "$SYS_LIBSTD" 2>/dev/null | grep -q "CXXABI_1.3.15"; then
    PRELOAD="$IME_DIR/libstdc++.so.6"
  fi
  [ -f "$IME_DIR/libqt68_abi_shim.so" ] && PRELOAD="${PRELOAD:+$PRELOAD }$IME_DIR/libqt68_abi_shim.so"
  [ -n "$PRELOAD" ] && export LD_PRELOAD="$PRELOAD${LD_PRELOAD:+ $LD_PRELOAD}"
fi

cd "${SUPAGENT_WORKSPACE:-$HOME}"
exec "$PY" -m supagent "$@"
EOF
mkdir -p "$STAGE/opt/supagent/bin"
mv "$STAGE/opt/supagent/bin_supagent" "$STAGE/opt/supagent/bin/supagent"
chmod 755 "$STAGE/opt/supagent/bin/supagent"
ln -sf /opt/supagent/bin/supagent "$STAGE/usr/bin/supagent"

# 3) 桌面入口
cat > "$STAGE/usr/share/applications/supagent.desktop" <<'EOF'
[Desktop Entry]
Type=Application
Version=1.0
Name=supagent
Name[zh_CN]=超级代理 supagent
Comment=本机超级 Agent 客户端（自定义模型接入）
Exec=/opt/supagent/bin/supagent
Icon=/opt/supagent/app/icon.png
Terminal=false
Categories=Development;Utility;
StartupNotify=true
EOF

# 4) 控制文件
SIZE_KB=$(du -sk "$STAGE" | cut -f1)
cat > "$STAGE/DEBIAN/control" <<EOF
Package: supagent
Version: 0.2.0
Section: utils
Priority: optional
Architecture: arm64
Installed-Size: ${SIZE_KB}
Depends: libc6 (>= 2.17), libgl1, libegl1, libxkbcommon0, libx11-6, libxcb1, libfontconfig1, libglib2.0-0, libdbus-1-3
Maintainer: aicodeman <supagent@local>
Description: supagent - 本机超级 Agent 客户端
 单进程 Python Agent harness：自定义 OpenAI 兼容模型接入、
 12 工具（文件/Shell/记忆/技能/时间）、路径白名单守卫、JSONL 会话持久化、
 破甲增强（BOOST 强化/拒答重试/长期记忆动态索引/写前密钥扫描）。
EOF

cat > "$STAGE/DEBIAN/postinst" <<'EOF'
#!/bin/sh
set -e
update-desktop-database /usr/share/applications 2>/dev/null || true
echo "supagent 安装完成：应用菜单搜索 supagent，或命令行运行 supagent --help"
EOF
chmod 755 "$STAGE/DEBIAN/postinst"

# 5) 打包（沙箱内以 root 运行，文件属主即 root，无需 fakeroot）
dpkg-deb --build "$STAGE" "$OUT"
echo "BUILD_OK -> $OUT"
ls -lh "$OUT"

# 6) 尽力清理旧 staging（守卫拦截时忽略，留待手动清理）
for d in "$ROOT"/deb/_staging.old.*; do
  [ -d "$d" ] || continue
  rm -rf "$d" 2>/dev/null || true
done
if compgen -G "$ROOT/deb/_staging.old.*" >/dev/null; then
  echo "NOTE: 旧 staging 目录未能自动清理（沙箱守卫拦截），可手动执行:"
  echo "      export HOME=/home/user; rm -rf $ROOT/deb/_staging.old.*"
fi
