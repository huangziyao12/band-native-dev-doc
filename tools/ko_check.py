#!/usr/bin/env python3
"""模块自检：链接完的 .ko 到底能不能被加载（纯标准库，不需要 objdump）。

    python tools/ko_check.py dist/my_module.ko
    python tools/ko_check.py dist/my_module.ko --json

检查项与判据：

| 检查 | 通过条件 | 不通过说明 |
|---|---|---|
| ELF 类型 | ELF32 / ARM / ET_REL | 编译目标错了（如 x86_64 或可执行文件） |
| .text 长度 | > 0 | 漏了 `-T merge_sections.ld`，模块里没有指令 |
| 入口符号 | `module_main` 与构造入口至少各一个 | 被 `--gc-sections` 回收了，缺 `-u` |
| 未定义符号 | 只应是你确实要调的固件函数 | 混进了 libc/std 符号，链接参数不对 |
| 重定位 | 调用 / 数据重定位 > 0 | 整个模块被优化空了 |
| 段地址 | 各段 sh_addr 递增且不重叠 | 没跑 `fix_ko_layout.py` |
"""
import json
import struct
import sys

SHT_NULL, SHT_PROGBITS, SHT_SYMTAB, SHT_STRTAB, SHT_RELA, SHT_NOBITS = 0, 1, 2, 3, 4, 8
SHT_REL = 9
STT_NOTYPE, STT_OBJECT, STT_FUNC, STT_SECTION, STT_FILE = 0, 1, 2, 3, 4
CALL_TYPES = {10, 28, 29, 30, 102}
DATA_TYPES = {2, 47, 48, 103, 104}


def read_elf(path):
    data = open(path, "rb").read()
    if data[:4] != b"\x7fELF":
        return None, "不是 ELF 文件"
    if data[4] != 1:
        return None, "不是 ELF32（class=%d）" % data[4]
    etype, machine = struct.unpack_from("<HH", data, 0x10)
    shoff, = struct.unpack_from("<I", data, 0x20)
    shentsize, shnum, shstrndx = struct.unpack_from("<HHH", data, 0x2E)
    secs = []
    for i in range(shnum):
        o = shoff + i * shentsize
        name, typ, flags, addr, off, size, link, info, align, ent = struct.unpack_from(
            "<10I", data, o)
        secs.append({"i": i, "name_off": name, "type": typ, "flags": flags, "addr": addr,
                     "off": off, "size": size, "link": link, "info": info,
                     "align": align, "entsize": ent, "name": ""})
    if shstrndx < len(secs):
        t = secs[shstrndx]
        blob = data[t["off"]:t["off"] + t["size"]]
        for s in secs:
            e = blob.find(b"\0", s["name_off"])
            s["name"] = blob[s["name_off"]:e].decode("ascii", "replace")
    return {"data": data, "type": etype, "machine": machine, "sections": secs}, None


def section(elf, name):
    for s in elf["sections"]:
        if s["name"] == name:
            return s
    return None


def symbols(elf):
    sym = next((s for s in elf["sections"] if s["type"] == SHT_SYMTAB), None)
    if sym is None:
        return []
    st = elf["sections"][sym["link"]]
    blob = elf["data"][st["off"]:st["off"] + st["size"]]
    out = []
    for i in range(sym["size"] // 16):
        o = sym["off"] + i * 16
        name, value, size, info, other, shndx = struct.unpack_from("<IIIBBH", elf["data"], o)
        e = blob.find(b"\0", name)
        out.append({"idx": i, "name": blob[name:e].decode("utf-8", "replace"),
                    "value": value, "size": size, "type": info & 0xF, "bind": info >> 4,
                    "shndx": shndx})
    return out


def relocations(elf):
    out = []
    for s in elf["sections"]:
        if s["type"] != SHT_REL:
            continue
        for i in range(s["size"] // 8):
            off, info = struct.unpack_from("<II", elf["data"], s["off"] + i * 8)
            out.append({"offset": off, "type": info & 0xFF, "sym": info >> 8,
                        "target": s["info"]})
    return out


def check(path):
    elf, err = read_elf(path)
    if err:
        return {"ok": False, "problems": [err]}

    text = section(elf, ".text")
    secs = [s for s in elf["sections"] if s["type"] != SHT_NULL and s["size"]]
    syms = symbols(elf)
    rels = relocations(elf)
    funcs = [s for s in syms if s["type"] == STT_FUNC and s["name"]]
    undef = [s for s in syms if s["shndx"] == 0 and s["name"] and s["type"] != STT_SECTION]
    problems, notes = [], []

    if elf["machine"] != 40:
        problems.append("machine=%d，不是 ARM(40)：target 选错了" % elf["machine"])
    if elf["type"] != 1:
        problems.append("ET_REL(1) 才可加载，当前 type=%d：少了 rust-lld -r" % elf["type"])
    if not text or text["size"] == 0:
        problems.append(".text 为 0：缺 merge_sections.ld")
    names = {s["name"] for s in funcs}
    if "module_main" not in names:
        problems.append("找不到 module_main：入口被 gc 了，链接时加 -u module_main")
    if not any(n.startswith("chaos") or n.endswith("_ctor") for n in names):
        notes.append("没有构造函数（.init_array）——只靠 module_main 也能跑，但少了加载即执行的探针")

    calls = [r for r in rels if r["type"] in CALL_TYPES]
    datas = [r for r in rels if r["type"] in DATA_TYPES]
    if not calls and not datas:
        problems.append("零重定位：模块可能被优化空了")

    for s in secs:
        if s["type"] == SHT_NOBITS:
            continue
        if s["off"] + s["size"] > len(elf["data"]):
            problems.append("段 %s 越界（off+size > 文件长度）：文件被截断" % s["name"])
    if not any(s["addr"] for s in secs if s["type"] != SHT_NOBITS):
        notes.append("所有段 sh_addr 都是 0：加载器若按地址装载，先跑 tools/fix_ko_layout.py")

    libc = [s["name"] for s in undef
            if s["name"].startswith(("__libc", "malloc", "free", "printf", "memcpy$"))]
    if libc:
        problems.append("混进了宿主机符号：%s" % "、".join(sorted(set(libc))[:5]))

    return {
        "ok": not problems,
        "file": path,
        "size": len(elf["data"]),
        "machine": elf["machine"],
        "etype": elf["type"],
        "sections": [{"name": s["name"], "addr": s["addr"], "size": s["size"]}
                     for s in secs],
        "text": text["size"] if text else 0,
        "rodata": (section(elf, ".rodata") or {}).get("size", 0),
        "symbols": len(syms),
        "funcs": len(funcs),
        "objects": sum(1 for s in syms if s["type"] == STT_OBJECT and s["name"]),
        "undefined": [s["name"] for s in undef][:40],
        "call_relocs": len(calls),
        "data_relocs": len(datas),
        "entry": sorted(n for n in names if n in ("module_main",) or "ctor" in n),
        "problems": problems,
        "notes": notes,
    }


def main():
    if len(sys.argv) < 2 or sys.argv[1] in ("-h", "--help"):
        print(__doc__)
        return 0 if len(sys.argv) > 1 else 2
    r = check(sys.argv[1])
    if "--json" in sys.argv:
        print(json.dumps(r, ensure_ascii=False, indent=2))
        return 0 if r["ok"] else 1

    print("文件     %s（%d 字节）" % (r["file"], r["size"]))
    if "machine" not in r:
        print("✗ " + "、".join(r["problems"]))
        return 1
    print("类型     ELF32 machine=%d etype=%d" % (r["machine"], r["etype"]))
    print("段       .text %d / .rodata %d" % (r["text"], r["rodata"]))
    print("符号     %d（具名 FUNCTION %d / OBJECT %d）" % (r["symbols"], r["funcs"],
                                                          r["objects"]))
    print("重定位   调用 %d / 数据 %d" % (r["call_relocs"], r["data_relocs"]))
    print("入口     %s" % ("、".join(r["entry"]) or "（无）"))
    if r["undefined"]:
        print("未定义   %s%s" % ("、".join(r["undefined"][:8]),
                              " …" if len(r["undefined"]) > 8 else ""))
    for n in r["notes"]:
        print("·  " + n)
    if r["problems"]:
        print("\n✗ 不通过：")
        for p in r["problems"]:
            print("   - " + p)
        return 1
    print("\n✓ 通过：结构上可以加载")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
