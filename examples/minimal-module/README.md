# 示例 1 · 最小可加载模块

这是整条链路的第一个台阶：**只验证"能编译、能链接、能加载、能打日志"**，不画界面、不读配置。

## 跑起来

```bash
# 1. 编
./tools/build_ko.sh examples/minimal-module

# 出来的东西
examples/minimal-module/target/thumbv8m.main-none-eabi/debug/module.ko
```

预期自检输出（体积会随 rustc 版本浮动，量级是几百字节到 2 KB）：

```
类型     ELF32 machine=40 etype=1
段       .text 1024 / .rodata 368
符号     ...（具名 FUNCTION 2 / OBJECT 2）
重定位   调用 0 / 数据 3
入口     minimal_ctor、module_main

✓ 通过：结构上可以加载
```

## 逐项看懂了再往下走

| 文件 | 它在做什么 | 改动它会怎样 |
|---|---|---|
| `Cargo.toml` | `staticlib` + `panic="abort"` + `opt-level="s"` | 改成 `cdylib` 会生成动态库，`rust-lld -r` 直接报错 |
| `.cargo/config.toml` | 固定 `thumbv8m.main-none-eabi` 与 `cortex-m33` | 去掉 target-cpu 会编出 Cortex-M0 也能跑的代码，但体积变大 |
| `src/lib.rs` 的 `Api` | 唯一的固件入口，字段顺序即 ABI | 加字段必须抬 `API_VERSION` |
| `module_main` | 校验 magic/version，存表，返回 0 | 返回非 0 时加载器回滚，日志里能看到错误码 |
| `INIT` + `.init_array` | 加载即执行的探针 | 去掉 `#[used]` 后链接器会丢这一项 |

## 常见失败

| 现象 | 原因 | 修法 |
|---|---|---|
| `ko_check` 报 `.text 为 0` | 少了 `-T merge_sections.ld` | 用 `tools/build_ko.sh`，别手敲 rust-lld |
| 报 `找不到 module_main` | `--gc-sections` 把它回收了 | 链接参数补 `-u module_main` |
| 加载成功但日志没输出 | 探针被丢 | 确认 `.init_array` 段非空（`ko_check` 会打印段表） |
| 设备上 insmod 报 `Invalid argument` | 段地址乱 | `python tools/fix_ko_layout.py module.ko` 重铺一次 |

## 下一步

改 `log("minimal: hello")` 里的字符串，重编，确认设备日志跟着变——这说明你手上的链路是活的，后面所有示例都建立在这条链路上。
