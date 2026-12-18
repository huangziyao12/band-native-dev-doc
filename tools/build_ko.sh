#!/usr/bin/env bash
# build_ko.sh —— 一条命令：Rust 工程 → 可加载 .ko → 自检
#
#   ./tools/build_ko.sh examples/minimal-module
#   ./tools/build_ko.sh examples/hello-page --profile capsule-212x520
#   ./tools/build_ko.sh examples/settings-app --release
#
# 环境：bash（git bash / WSL / Linux 均可），rustup + thumbv8m 目标，python3。
# 退出码：0 = 产出并自检通过；非 0 = 见打印的原因。
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PROJ="${1:-}"
shift || true
PROFILE="rect-336x480"
MODE="debug"
ZAP_SYMS=0

while [ $# -gt 0 ]; do
  case "$1" in
    --profile) PROFILE="$2"; shift 2 ;;
    --release) MODE="release"; shift ;;
    --strip|--zap) ZAP_SYMS=1; shift ;;
    *) echo "未知参数：$1"; exit 2 ;;
  esac
done

[ -n "$PROJ" ] || { echo "用法： $0 <工程目录> [--profile NAME] [--release] [--zap]"; exit 2; }
[ -f "$PROJ/Cargo.toml" ] || { echo "不是 Cargo 工程：$PROJ"; exit 2; }
[ -f "$ROOT/examples/device-profiles/$PROFILE.json" ] || {
  echo "没有这个机型档案：$PROFILE"; ls "$ROOT/examples/device-profiles"; exit 2; }

command -v cargo >/dev/null || { echo "缺 cargo：先按 docs/00 装 rustup"; exit 3; }
command -v rust-lld >/dev/null || rust-lld --version >/dev/null 2>&1 || {
  echo "缺 rust-lld：rustup component add llvm-tools"; exit 3; }
rustup target list --installed | grep -q thumbv8m.main-none-eabi || {
  echo "缺目标：rustup target add thumbv8m.main-none-eabi"; exit 3; }

echo "== 1/5 编译（$MODE，机型 $PROFILE）"
export PROFILE_FILE="$ROOT/examples/device-profiles/$PROFILE.json"
export PROFILE="$PROFILE"
CARGO_ARGS=(build --target thumbv8m.main-none-eabi)
[ "$MODE" = "release" ] && CARGO_ARGS+=(--release)
( cd "$PROJ" && cargo "${CARGO_ARGS[@]}" )

OUT="$PROJ/target/thumbv8m.main-none-eabi/$MODE"
LIB="$(ls "$OUT"/*.a 2>/dev/null | head -n1 || true)"
[ -n "$LIB" ] || { echo "没找到静态库：$OUT/*.a（Cargo.toml 里 crate-type 要有 \"staticlib\"）"; exit 4; }
echo "   静态库 $LIB"

echo "== 2/5 合并段 + 只链接一次"
KO="$OUT/module.ko"
rust-lld -r --gc-sections \
  -u module_main -u _start \
  -T "$ROOT/tools/merge_sections.ld" \
  --whole-archive "$LIB" --no-whole-archive \
  -o "$KO"
echo "   $KO （$(wc -c < "$KO") 字节）"

echo "== 3/5 铺开段地址"
python3 "$ROOT/tools/fix_ko_layout.py" "$KO" >/dev/null
echo "   ok"

if [ "$ZAP_SYMS" = "1" ]; then
  echo "== 3.5/5 抹掉符号名（去掉可读标识，体积不变）"
  python3 "$ROOT/tools/zap_syms.py" "$KO"
fi

echo "== 4/5 自检"
python3 "$ROOT/tools/ko_check.py" "$KO"

echo "== 5/5 产物清单"
ls -l "$KO"
echo
echo "下发：把 $KO 放到设备的 /data/local/tmp/ 下，再 insmod /data/local/tmp/module.ko"
echo "打容器：python3 tools/p67.py pack <assets目录> dist/app.bin --device xiaomi-band-10-pro"
