#!/usr/bin/env python3
"""p67 容器打包 / 校验（纯标准库，可独立使用，不依赖 velatool）。

    python p67_pack.py inspect  xxx.bin
    python p67_pack.py pack     ./assets ./out.bin --pkg 979820260926 --name 我的应用
    python p67_pack.py check    ./out.bin

格式见 docs/03-p67容器格式.md。
"""
import argparse
import json
import os
import struct

MAGIC = 0x1234A55A
VERSION = 0x00010104
PREVIEW_TAG = 0x410
BASE_OFF = 0x148
SCRIPT_OFF = 0x158
DEF = 16
PKG_OFF, PKG_LEN = 0x28, 12
NAME_OFF, NAME_LEN = 0x68, 60
STYLE_OFF, STYLE_LEN = 0x100, 72


def pad(b, n):
    return b[:n].ljust(n, b"\0")


def _def(idx, typ, off, ln):
    b = bytearray(DEF)
    struct.pack_into("<H", b, 0, idx)
    b[3] = typ
    struct.pack_into("<II", b, 8, off, ln)
    return bytes(b)


def inspect(path):
    buf = open(path, "rb").read()
    pairs = [struct.unpack_from("<II", buf, 0xA8 + i * 8) for i in range(11)]
    magic, version = struct.unpack_from("<II", buf, 0)
    n, s_off = pairs[6]
    props = s_off + n * DEF
    prev_off, = struct.unpack_from("<I", buf, 0x20)
    files = []
    for i in range(n):
        o = s_off + i * DEF
        idx, = struct.unpack_from("<H", buf, o)
        typ = buf[o + 3]
        boff, bln = struct.unpack_from("<II", buf, o + 8)
        packed, = struct.unpack_from("<I", buf, boff)
        plen, dlen = packed >> 24, packed & 0xFFFFFF
        files.append({"slot": idx, "type": typ, "block": boff, "block_len": bln,
                      "path": buf[boff + 20:boff + 20 + plen].decode("ascii", "replace"),
                      "size": dlen})
    tag, w, h, plen = struct.unpack_from("<IHHI", buf, prev_off) \
        if prev_off + 12 <= len(buf) else (0, 0, 0, 0)
    return {
        "magic": "%#x" % magic, "version": "%d.%d.%d" % (version >> 16, (version >> 8) & 0xFF,
                                                         version & 0xFF),
        "package": buf[PKG_OFF:PKG_OFF + PKG_LEN].split(b"\0")[0].decode("latin1", "replace"),
        "display": buf[NAME_OFF:NAME_OFF + NAME_LEN].split(b"\0")[0].decode("utf-8", "replace"),
        "style": buf[STYLE_OFF:STYLE_OFF + STYLE_LEN].split(b"\0")[0].decode("utf-8", "replace"),
        "count": n, "script_off": hex(s_off), "props_off": hex(props),
        "preview_off": hex(prev_off), "preview": "%dx%d/%d" % (w, h, plen),
        "size": len(buf), "files": files,
    }


def check(path):
    buf = open(path, "rb").read()
    info = inspect(path)
    n = info["count"]
    props = SCRIPT_OFF + n * DEF
    prev_off, = struct.unpack_from("<I", buf, 0x20)
    pairs0, = struct.unpack_from("<I", buf, 0xAC)   # pairs[0] 的 offset
    issues = []
    if struct.unpack_from("<I", buf, 0)[0] != MAGIC:
        issues.append("魔数不对")
    if not (prev_off == pairs0 == props + DEF):
        issues.append("预览偏移不自洽：0x20=%#x pairs[0]=%#x props+16=%#x"
                      % (prev_off, pairs0, props + DEF))
    for f in info["files"]:
        if f["block"] + f["block_len"] > len(buf):
            issues.append("块越界：%s" % f["path"])
    return issues


def pack(srcdir, out, pkg="979820260926", display="新应用", preview=None,
         entry=0, prefix="_lua/xiaomi-band-10-pro/"):
    names = sorted((f for f in os.listdir(srcdir) if os.path.isfile(os.path.join(srcdir, f))),
                   key=lambda f: (f != "main.lua", f))
    if preview:
        pv = open(preview, "rb").read()
    else:
        body = b"\0" * (336 * 480 * 4)
        pv = struct.pack("<IHHI", PREVIEW_TAG, 336, 480, len(body)) + body

    n = len(names)
    props = SCRIPT_OFF + n * DEF
    prev_off = props + DEF
    cursor = prev_off + len(pv)
    blocks, defs = [], []
    for i, fn in enumerate(names):
        body = open(os.path.join(srcdir, fn), "rb").read()
        p = (prefix + fn).encode("ascii")
        blk = struct.pack("<I", len(body) | (len(p) << 24)) + b"\0" * 16 + p + body
        defs.append(_def(i, 5, cursor, len(blk)))
        blocks.append(blk)
        cursor += len(blk)

    buf = bytearray(cursor)
    struct.pack_into("<II", buf, 0, MAGIC, VERSION)
    struct.pack_into("<I", buf, 0x10, 0x800)
    struct.pack_into("<I", buf, 0x14, 0x10000)
    struct.pack_into("<H", buf, 0x1C, 1)
    struct.pack_into("<I", buf, 0x20, prev_off)
    buf[PKG_OFF:PKG_OFF + PKG_LEN] = pad(pkg.encode("latin1"), PKG_LEN)
    buf[NAME_OFF:NAME_OFF + NAME_LEN] = pad(display.encode("utf-8"), NAME_LEN)
    buf[STYLE_OFF:STYLE_OFF + STYLE_LEN] = pad(display.encode("utf-8"), STYLE_LEN)

    pairs = [(0x80000000, prev_off), (1, BASE_OFF)] + [(0, SCRIPT_OFF)] * 4 \
        + [(n, SCRIPT_OFF)] + [(0, props)] * 4
    for i, (c, o) in enumerate(pairs):
        struct.pack_into("<II", buf, 0xA8 + i * 8, c, o)

    buf[BASE_OFF:BASE_OFF + DEF] = _def(0, 0, props, DEF)
    for i, d in enumerate(defs):
        buf[SCRIPT_OFF + i * DEF:SCRIPT_OFF + (i + 1) * DEF] = d
    struct.pack_into("<H", buf, props, entry)
    buf[props + 3] = 5
    buf[prev_off:prev_off + len(pv)] = pv

    off = prev_off + len(pv)
    for blk in blocks:
        buf[off:off + len(blk)] = blk
        off += len(blk)

    open(out, "wb").write(bytes(buf))
    return {"out": out, "size": len(buf), "files": names}


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("inspect"); p.add_argument("file")
    p = sub.add_parser("check"); p.add_argument("file")
    p = sub.add_parser("pack")
    p.add_argument("dir"); p.add_argument("out")
    p.add_argument("--pkg", default="979820260926")
    p.add_argument("--name", default="新应用")
    p.add_argument("--preview", default=None)
    a = ap.parse_args()

    if a.cmd in ("inspect", "check"):
        info = inspect(a.file)
        print(json.dumps(info, ensure_ascii=False, indent=2))
        if a.cmd == "check":
            issues = check(a.file)
            print("\n自检：%s" % ("通过" if not issues else "、".join(issues)))
            return 0 if not issues else 1
        return 0

    print(json.dumps(pack(a.dir, a.out, a.pkg, a.name, a.preview), ensure_ascii=False))
    issues = check(a.out)
    print("自检：%s" % ("通过" if not issues else "、".join(issues)))
    return 0 if not issues else 1


if __name__ == "__main__":
    raise SystemExit(main())
