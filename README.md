# 小米手环原生应用开发指南

从装工具链到做出能装进手环的应用，一份照着敲就能跑通的教程。三档难度、三个示例工程、六个机型档案，全在本仓库里。

**这份文档只讲开发。** 怎么把已有的安装包拆开、怎么读别人的二进制，不在讨论范围——你需要的信息，全在"从零写一个"这条路径上。

## 你能做出什么

| 层级 | 产物 | 能力 | 示例 |
|---|---|---|---|
| L1 | `.ko` 内核模块 | 能加载、能打日志、能被生命周期调用 | [`examples/minimal-module`](examples/minimal-module) |
| L2 | `.ko` + 页面绘制 | 画界面、响应按键、按机型自适应 | [`examples/hello-page`](examples/hello-page) |
| L3 | `.ko` + `p67` 容器 | 可安装、带资源、有安装器、配置持久化 | [`examples/settings-app`](examples/settings-app) |

## 学习路径（按顺序，别跳）

| # | 章节 | 做完你就有 |
|---|---|---|
| 00 | [开发环境部署](docs/00-开发环境部署.md) | rustup + thumbv8m 目标 + python，并验证工具链是对的 |
| 01 | [机型矩阵与屏幕适配](docs/01-机型矩阵与屏幕适配.md) | 一眼看出目标机型属于哪档屏幕、安全区怎么定 |
| 02 | [第一个模块](docs/02-第一个模块.md) | 一个能加载、能在日志里说话的 `.ko` |
| 03 | [容器与安装器](docs/03-容器与安装器.md) | 一个能被系统安装入口识别并执行的 `.bin` |
| 04 | [模块工程与链接](docs/04-模块工程与链接.md) | 明白为什么少一个 `.ld` 就编译出空模块 |
| 05 | [固件 ABI 与能力表](docs/05-固件ABI与能力表.md) | 会自己扩能力表、做版本兼容 |
| 06 | [界面与绘制](docs/06-界面与绘制.md) | 列表页、开关页、滚动、按键路由 |
| 07 | [移植到其他机型](docs/07-移植到其他机型.md) | 一份代码覆盖胶囊屏 / 矩形屏 / 圆屏 |
| 08 | [构建与发版](docs/08-构建与发版.md) | 一条命令出包 + 自检 + 版本三处对齐 |
| 09 | [用 AI 协作开发](docs/09-AI协作开发.md) | 一套能约束 AI、结果可验证的提示词流程 |
| 10 | [排障手册](docs/10-排障手册.md) | 加载失败、白屏、装不上时的定位顺序 |

## 快速开始

```bash
# 1. 工具链（详见 docs/00）
rustup target add thumbv8m.main-none-eabi
rustup component add llvm-tools

# 2. 编译 + 链接 + 铺段 + 自检，一条命令
./tools/build_ko.sh examples/minimal-module

# 3. 自检通过时长这样
#    ✓ 通过：结构上可以加载
```

Windows 上没装 git bash 就用手敲版：

```powershell
cd examples\minimal-module
cargo build --target thumbv8m.main-none-eabi
rust-lld -r --gc-sections -u module_main -u minimal_ctor `
  -T ..\..\tools\merge_sections.ld `
  --whole-archive target\thumbv8m.main-none-eabi\debug\libminimal_module.a --no-whole-archive `
  -o target\thumbv8m.main-none-eabi\debug\module.ko
python ..\..\tools\fix_ko_layout.py target\thumbv8m.main-none-eabi\debug\module.ko
python ..\..\tools\ko_check.py       target\thumbv8m.main-none-eabi\debug\module.ko
```

## 仓库结构

```
band-native-dev-doc/
├── docs/                    教程正文（00→10）
├── examples/
│   ├── minimal-module/      示例 1：最小可加载模块
│   ├── hello-page/          示例 2：一个页面，多机型共用
│   ├── settings-app/        示例 3：完整应用骨架（页面 + 配置 + 安装器）
│   └── device-profiles/     机型档案（6 个 JSON，屏幕参数唯一来源）
└── tools/
    ├── build_ko.sh          编译 → 链接 → 铺段 → 自检，一条命令
    ├── merge_sections.ld    合并段（少了它模块里没有指令）
    ├── fix_ko_layout.py     重排段地址
    ├── ko_check.py          模块自检（结构层面判定能否加载）
    ├── zap_syms.py          抹掉符号名（去标识，体积不变）
    └── p67.py               容器打包 / 查看 / 校验
```

## 机型支持

| 档案 | 屏幕 | 代表机型 |
|---|---|---|
| `rect-336x480` | 矩形 336×480 | 手环 8 Pro / 9 Pro |
| `capsule-192x490` | 胶囊 192×490 | 手环 9 |
| `capsule-212x520` | 胶囊 212×520 | 手环 10 |
| `rect-432x514` | 矩形 432×514 | REDMI Watch 5 |
| `circle-466x466` | 圆屏 466×466 | Watch S3 / S4 / H1 |
| `xiaomi-band-10-pro` | 矩形 336×480（待实测复核） | 手环 10 Pro |

屏幕参数取自小米 Vela 多屏设计文档的官方机型表。10 Pro 不在该表中，档案里写清了依据与复核方法，先别当定论。

## 环境要求

| 组件 | 版本 | 用途 |
|---|---|---|
| rustup / cargo | 1.78+ | 编译 |
| `thumbv8m.main-none-eabi` | — | ARM Cortex-M33 目标 |
| `llvm-tools`（含 rust-lld） | 随 rustup | `-r` 单次链接 |
| python | 3.9+ | 三个校验/打包脚本，纯标准库，无需 pip |
| bash（git bash 即可） | — | 跑 `build_ko.sh`；没有就用上面的 PowerShell 版 |

## 三条硬约束（写代码前先接受）

1. **单核、无 MMU、无异常恢复**：越界写就是 HardFault，手环直接重启。所有指针先判空。
2. **软浮点 ABI**：模块必须按软浮点编译（`-C target-feature=-fpregs`），别指望硬件 FPU。
3. **能力表随固件走**：不写死函数地址，靠加载器递进来的 `Api` 表；表变了就抬版本号、拒绝加载。

## 约定

- 示例工程按 `docs/00` 装好工具链后可直接 `build_ko.sh`；**仓库不附带预编译产物**，`.ko` 与 `.bin` 一律本地生成。
- 屏幕尺寸只从 `examples/device-profiles/*.json` 取，代码里不写死像素值。
- 与固件交互一律走能力表，这是跨机型、跨固件版本的前提。
