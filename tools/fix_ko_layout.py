#!/usr/bin/env python3
"""链接产物后处理：把各可分配段的 sh_addr 按顺序铺开。

`rust-lld -r` 出来的模块，`.text/.rodata/.data/.bss` 的 sh_addr 常常是 0 或互相重叠。
本脚本按「段在文件中的顺序 + 各自对齐」重新计算 sh_addr 写回，一次运行即可。

    python tools/fix_ko_layout.py dist/my_module.ko
    python tools/fix_ko_layout.py dist/my_module.ko --dry     # 只打印不落盘

注意：它只改 sh_addr，不动文件内容与偏移，所以不会破坏已有的重定位。
"""
import shutil
import struct
import sys

# 需要分配地址的段类型（PROGBITS / NOBITS / INIT_ARRAY / FINI_ARRAY）
ALLOC_TYPES = {1, 8, 14, 15}


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    path = sys.argv[1]
    dry = "--dry" in sys.argv
    data = bytearray(open(path, "rb").read())
    shoff, = struct.unpack_from("<I", data, 0x20)
    shentsize, shnum = struct.unpack_from("<HH", data, 0x2E)

    cur = 0
    plan = []
    for i in range(shnum):
        o = shoff + i * shentsize
        name, typ, flags, addr, off, size, link, info, align, ent = struct.unpack_from(
            "<10I", data, o)
        if typ not in ALLOC_TYPES or size == 0:
            continue
        a = align or 4
        cur = (cur + a - 1) & ~(a - 1)
        plan.append((i, cur, size, a))
        cur += size

    print("%-6s %-6s %10s %10s" % ("段号", "对齐", "旧 sh_addr", "新 sh_addr"))
    for i, new_addr, size, a in plan:
        o = shoff + i * shentsize
        old, = struct.unpack_from("<I", data, o + 12)
        print("%-6d %-6d %#10x %#10x  (size %d)" % (i, a, old, new_addr, size))
        if not dry:
            struct.pack_into("<I", data, o + 12, new_addr)

    if dry:
        print("\n（--dry：未写入）")
        return 0

    backup = path + ".bak"
    shutil.copyfile(path, backup)
    open(path, "wb").write(bytes(data))
    print("\n已写回 %s（原文件备份为 %s）" % (path, backup))
    print("接着跑： python tools/ko_check.py %s" % path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
