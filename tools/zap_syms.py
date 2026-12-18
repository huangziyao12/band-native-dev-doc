#!/usr/bin/env python3
"""清符号名：把 .strtab 里除白名单外的名字抹成 f 占位（体积不变，去标识）。

    python tools/zap_syms.py dist/module.ko            # 保留入口符号
    python tools/zap_syms.py dist/module.ko --keep module_main,chaos_ctor

只改字符串内容，不改符号表条目、不改重定位，所以抹完之后模块行为不变，
只是崩溃栈里看不到函数名了。文件大小不变（要缩体积得重排 strtab，本脚本不做）。
"""
import shutil
import struct
import sys

SHT_STRTAB, SHT_SYMTAB = 3, 2


def main():
    if len(sys.argv) < 2 or sys.argv[1] in ("-h", "--help"):
        print(__doc__)
        return 0 if len(sys.argv) > 1 else 2
    path = sys.argv[1]
    keep = {"module_main", "_start"}
    if "--keep" in sys.argv:
        keep |= {s for s in sys.argv[sys.argv.index("--keep") + 1].split(",") if s}

    data = bytearray(open(path, "rb").read())
    shoff, = struct.unpack_from("<I", data, 0x20)
    shentsize, shnum = struct.unpack_from("<HH", data, 0x2E)
    symtab = None
    for i in range(shnum):
        o = shoff + i * shentsize
        typ = struct.unpack_from("<I", data, o + 4)[0]
        if typ == SHT_SYMTAB:
            symtab = o
            break
    if symtab is None:
        print("没有 .symtab，无需处理")
        return 0

    strndx, = struct.unpack_from("<I", data, symtab + 24)
    st_o = shoff + strndx * shentsize
    s_off, s_size = struct.unpack_from("<II", data, st_o + 16)
    strtab = data[s_off:s_off + s_size]

    def name_at(off):
        e = strtab.find(b"\0", off)
        return strtab[off:e].decode("utf-8", "replace")

    before = 0
    # 符号表内容偏移与条目数都从 symtab 的段头取（别用段头偏移当内容偏移）
    s_table_off, s_table_size = struct.unpack_from("<II", data, symtab + 16)
    nenty = s_table_size // 16
    for k in range(nenty):
        o = s_table_off + k * 16
        if o + 16 > len(data):
            break
        st_name, = struct.unpack_from("<I", data, o)
        nm = name_at(st_name)
        if not nm or nm in keep or nm.startswith("__"):
            continue
        repl = b"f" * len(nm)
        data[s_off + st_name:s_off + st_name + len(nm)] = repl
        before += len(nm)

    shutil.copyfile(path, path + ".bak")
    open(path, "wb").write(bytes(data))
    print("抹掉 %d 字节符号名 → %s（%d 字节，备份 %s.bak）"
          % (before, path, len(data), path))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
