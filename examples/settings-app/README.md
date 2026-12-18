# 示例 3 · 带持久化的完整应用骨架

这一步把前两个示例拼起来：**页面 + 开关 + 配置读写 + 版本上报 + 安装器**。
跑通之后，你手上就是一套可以往上堆功能的应用骨架。

```bash
# 1. 模块
./tools/build_ko.sh examples/settings-app --profile rect-336x480 --release

# 2. 容器（把 assets/ 打进去）
python tools/p67.py pack examples/settings-app/assets dist/settings.bin \
  --pkg 979820260927 --name "设置示例" --device xiaomi-band-10-pro

# 3. 检查容器自洽
python tools/p67.py check dist/settings.bin
```

`p67.py check` 会验证四件事：魔数、预览偏移自洽、每个资源块不越界、一定有 `main.lua`。

## 目录含义

```
settings-app/
├── src/lib.rs          模块本体：页面、开关、on_key、配置读写
├── build.rs            把机型档案写进编译期常量
├── installer/main.lua  安装器：卸旧→装新→铺资源→登记版本（幂等）
└── assets/
    ├── main.lua        容器启动脚本：检查模块 → 拉页面
    └── app.json        应用清单：包名、版本、支持的机型、导出的符号
```

## 三个生命周期函数什么时候被调用

| 符号 | 时机 | 这里做什么 |
|---|---|---|
| `on_create` | 页面第一次创建 | 读配置、首次绘制 |
| `on_resume` | 从后台回来 | 重读配置（别的页面可能改过）后重绘 |
| `on_pause` | 被切走 | 落盘，防止被强杀丢状态 |
| `on_ui_destroy` | 页面销毁 | 再落盘一次，双保险 |

## 配置怎么存

只用一个字节：低 4 位存光标位置，高 4 位存四个开关。

```rust
let packed = (ST.cursor & 0x0F) | (ST.flags << 4);
(a.cfg_set)(KEY.as_ptr() as *const c_char, &packed as *const u8, 1);
```

key 用 `应用名/字段名` 的命名空间，避免和别的应用撞车。第一次运行 `cfg_get`
返回 0，走默认值分支——这条分支必须在真机上验证一次，否则容易写成"永远是默认值"。

## 安装器为什么坚持"先 rmmod 再 insmod"

烧录/推送新 `.ko` 之后，内核里跑的还是旧代码。只 insmod 会返回
`File exists`，看起来"装成功"，实际是旧的。安装器里显式卸一次，
卸载失败就整个放弃——宁可装不上，也不要跑半新半旧的代码。

## 版本号要改两处

| 位置 | 作用 |
|---|---|
| `Cargo.toml` 的 `version` | 产物命名、日志 |
| `src/lib.rs` 的 `version()` | 设备端读到的版本，安装器用它判断要不要升级 |
| `assets/app.json` 的 `version` | 容器元信息，安装页显示 |

三处不一致会出现"显示 0.2.0、实际 0.1.0"这种问题，发版前 `grep` 一遍。

## 常见失败

| 现象 | 原因 | 修法 |
|---|---|---|
| 装完重启又变默认值 | `on_pause` 没被调，且没在 `on_key` 里存 | 用示例里的写法：改完立刻 `save_state()` |
| `cfg_get` 一直返回 0 | key 里有中文或长度 ≥ 32 | key 只用 ASCII，控制在 24 字节内 |
| 安装器报 insmod 失败 | `.ko` 的段地址没铺 | `python tools/fix_ko_layout.py dist/settings_app.ko` |
| 容器装上了但起不来 | `main.lua` 的路径前缀与设备键不匹配 | `p67.py pack` 的 `--device` 要和目标机型一致 |
