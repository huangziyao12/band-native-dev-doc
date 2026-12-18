#!/usr/bin/env python3
"""p67 安装器容器：打包 / 查看 / 校验（纯标准库）。

    python tools/p67.py inspect dist/app.bin
    python tools/p67.py check   dist/app.bin
    python tools/p67.py pack    examples/settings-app/assets dist/app.bin \
        --pkg 979820260926 --name "我的应用" --device xiaomi-band-10-pro

容器结构（逐字段说明见 docs/03）：

    0x000 主头 0xA8 ｜ 0x0A8 11×(count,offset) ｜ 0x100 风格名 72B
    0x148 基础定义表 16B ｜ 0x158 资源定义表 N×16B ｜ 根属性 16B
    之后  预览块（tag 0x410 + 宽 + 高 + 长 + 数据）
    之后  资源块：u32(数据长 | 路径长<<24) + 16B 0 + 路径 + 数据
"""
import argparse
import json
import os
import struct
import sys

MAGIC = 0x1234A55A
VERSION = 0x00010104
PREVIEW_TAG = 0x410
BASE_OFF, SCRIPT_OFF, DEF = 0x148, 0x158, 16
PKG_OFF, PKG_LEN = 0x28, 12
NAME_OFF, NAME_LEN = 0x68, 60
STYLE_OFF, STYLE_LEN = 0x100, 72
DEFAULT_DEVICE = "xiaomi-band-10-pro"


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
    magic, version = struct.unpack_from("<II", buf, 0)
    pairs = [struct.unpack_from("<II", buf, 0xA8 + i * 8) for i in range(11)]
    n, s_off = pairs[6]
    props = s_off + n * DEF
    prev_off, = struct.unpack_from("<I", buf, 0x20)
    files = []
    for i in range(n):
        o = s_off + i * DEF
        idx, = struct.unpack_from("<H", buf, o)
        boff, bln = struct.unpack_from("<II", buf, o + 8)
        packed, = struct.unpack_from("<I", buf, boff)
        plen, dlen = packed >> 24, packed & 0xFFFFFF
        files.append({
            "slot": idx,
            "path": buf[boff + 20:boff + 20 + plen].decode("ascii", "replace"),
            "size": dlen,
            "block": boff,
            "block_len": bln,
        })
    tag, w, h, plen = (struct.unpack_from("<IHHI", buf, prev_off)
                       if prev_off + 12 <= len(buf) else (0, 0, 0, 0))
    return {
        "magic": "%#x" % magic,
        "version": "%d.%d.%d" % (version >> 16, (version >> 8) & 0xFF, version & 0xFF),
        "package": buf[PKG_OFF:PKG_OFF + PKG_LEN].split(b"\0")[0].decode("latin1", "replace"),
        "display": buf[NAME_OFF:NAME_OFF + NAME_LEN].split(b"\0")[0].decode("utf-8", "replace"),
        "style": buf[STYLE_OFF:STYLE_OFF + STYLE_LEN].split(b"\0")[0].decode("utf-8", "replace"),
        "count": n,
        "script_off": "%#x" % s_off,
        "props_off": "%#x" % props,
        "preview_off": "%#x" % prev_off,
        "preview": "%dx%d / %d 字节" % (w, h, plen),
        "size": len(buf),
        "files": files,
    }


def check(path):
    buf = open(path, "rb").read()
    info = inspect(path)
    props = SCRIPT_OFF + info["count"] * DEF
    prev_off, = struct.unpack_from("<I", buf, 0x20)
    pairs0, = struct.unpack_from("<I", buf, 0xAC)
    issues = []
    if struct.unpack_from("<I", buf, 0)[0] != MAGIC:
        issues.append("魔数不是 0x1234A55A")
    if not (prev_off == pairs0 == props + DEF):
        issues.append("预览偏移不自洽：0x20=%#x pairs[0]=%#x props+16=%#x"
                      % (prev_off, pairs0, props + DEF))
    for f in info["files"]:
        if f["block"] + f["block_len"] > len(buf):
            issues.append("块越界：%s" % f["path"])
        if not f["path"].isascii():
            issues.append("路径不是纯 ASCII：%s" % f["path"])
    if not any(f["path"].endswith("main.lua") for f in info["files"]):
        issues.append("没有 main.lua：安装器找不到入口")
    return issues


def pack(srcdir, out, pkg="979820260926", display="新应用", device=DEFAULT_DEVICE,
         preview=None, entry=0, version=VERSION):
    names = sorted((f for f in os.listdir(srcdir) if os.path.isfile(os.path.join(srcdir, f))),
                   key=lambda f: (f != "main.lua", f))
    if not names:
        raise SystemExit("目录为空：%s" % srcdir)
    if preview:
        pv = open(preview, "rb").read()
    else:
        body = b"\0" * (336 * 480 * 4)
        pv = struct.pack("<IHHI", PREVIEW_TAG, 336, 480, len(body)) + body
        print("· 未给 --preview，用 336×480 黑色占位（%d 字节）" % len(pv))

    prefix = "_lua/%s/" % device
    n = len(names)
    props = SCRIPT_OFF + n * DEF
    prev_off = props + DEF
    cursor = prev_off + len(pv)

    blocks, defs = [], []
    for i, fn in enumerate(names):
        body = open(os.path.join(srcdir, fn), "rb").read()
        p = (prefix + fn).encode("ascii")
        if len(p) > 0xFF:
            raise SystemExit("路径过长（>255）：%s" % p.decode())
        blk = struct.pack("<I", len(body) | (len(p) << 24)) + b"\0" * 16 + p + body
        defs.append(_def(i, 5, cursor, len(blk)))
        blocks.append(blk)
        cursor += len(blk)
        print("  [%d] %-52s %8d" % (i, p.decode(), len(body)))

    buf = bytearray(cursor)
    struct.pack_into("<II", buf, 0, MAGIC, version)
    struct.pack_into("<I", buf, 0x10, 0x800)
    struct.pack_into("<I", buf, 0x14, 0x10000)
    struct.pack_into("<H", buf, 0x1C, 1)
    struct.pack_into("<I", buf, 0x20, prev_off)
    buf[PKG_OFF:PKG_OFF + PKG_LEN] = pad(pkg.encode("latin1"), PKG_LEN)
    buf[NAME_OFF:NAME_OFF + NAME_LEN] = pad(display.encode("utf-8"), NAME_LEN)
    buf[STYLE_OFF:STYLE_OFF + STYLE_LEN] = pad(display.encode("utf-8"), STYLE_LEN)

    pairs = ([(0x80000000, prev_off), (1, BASE_OFF)] + [(0, SCRIPT_OFF)] * 4
             + [(n, SCRIPT_OFF)] + [(0, props)] * 4)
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

    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    open(out, "wb").write(bytes(buf))
    print("\n写出 %s（%d 字节 / %d 个资源 / 设备键 %s）" % (out, len(buf), n, device))
    return out


def main():
    ap = argparse.ArgumentParser(description="p67 安装器容器")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("inspect", "check"):
        p = sub.add_parser(name)
        p.add_argument("file")
    p = sub.add_parser("pack")
    p.add_argument("dir")
    p.add_argument("out")
    p.add_argument("--pkg", default="979820260926")
    p.add_argument("--name", default="新应用")
    p.add_argument("--device", default=DEFAULT_DEVICE,
                   help="设备键，决定容器内路径前缀（默认 %s）" % DEFAULT_DEVICE)
    p.add_argument("--preview", default=None, help="预览块文件（含 12 字节头）")
    a = ap.parse_args()

    if a.cmd in ("inspect", "check"):
        info = inspect(a.file)
        print(json.dumps(info, ensure_ascii=False, indent=2))
        if a.cmd == "check":
            issues = check(a.file)
            print("\n自检：%s" % ("通过" if not issues else "、".join(issues)))
            return 0 if not issues else 1
        return 0

    pack(a.dir, a.out, a.pkg, a.name, a.device, a.preview)
    issues = check(a.out)
    print("自检：%s" % ("通过" if not issues else "、".join(issues)))
    return 0 if not issues else 1


if __name__ == "__main__":
    raise SystemExit(main())
