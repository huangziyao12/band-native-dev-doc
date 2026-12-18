#!/bin/sh
# 编译 + 链接一个手环原生模块（不需要 cargo 之外的工具，除了 python 修布局）
#
# 用法： sh build_ko.sh <crate_dir> <out.ko>
set -e

CRATE_DIR="${1:-.}"
OUT="${2:-dist/module.ko}"
TARGET=thumbv8m.main-none-eabi

cd "$CRATE_DIR"

cargo +nightly build --release --target "$TARGET" \
  -Z build-std=core,compiler_builtins \
  -C target-cpu=cortex-m33 -C target-feature=-fpregs

LIB="target/$TARGET/release/lib$(basename "$(pwd)").a"
[ -f "$LIB" ] || LIB="$(ls target/$TARGET/release/*.a | head -1)"

mkdir -p "$(dirname "$OUT")"

# -r 保留重定位；-u 保住入口；-T 合并节区（不加这一步 .text 会是 0）
rust-lld -r --gc-sections \
  -u module_main -u chaos_ctor \
  -T merge_sections.ld \
  -o "$OUT" "$LIB"

# 链接产物各节 sh_addr 全是 0，需要按顺序铺开
python3 fix_ko_layout.py "$OUT"

echo "OK → $OUT"
python3 -m velatool native "$OUT" -o "${OUT%.ko}-native" --limit 10 || true
