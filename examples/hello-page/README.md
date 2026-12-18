# 示例 2 · 一个页面（多机型共用一份代码）

在示例 1 的链路上加两件事：**画东西**、**换机型不改代码**。

```bash
./tools/build_ko.sh examples/hello-page --profile rect-336x480
./tools/build_ko.sh examples/hello-page --profile capsule-212x520
./tools/build_ko.sh examples/hello-page --profile circle-466x466
```

三次编译出三个 `.ko`，源码一行没动，只有 `--profile` 换了。屏幕右下角会打
`336x480 6R` 这样的字，直接告诉你这一版是按哪档尺寸编的。

## 布局是怎么跟着机型变的

```
build.rs  读 PROFILE_FILE → width/height/safe.* → cargo:rustc-env
lib.rs     const W: i16 = const_parse::i16(env!("SCREEN_W"));
```

全部在编译期定值，没有运行时分支，也没有内存开销。换机型 = 换档案文件，不改代码。

关键几个派生量（见 `lib.rs` 顶部）：

| 常量 | 含义 | 为什么这么算 |
|---|---|---|
| `CONTENT_W` | 可用宽度 | `W - 左右安全区`，圆屏和胶囊屏靠它躲开被裁的边 |
| `LIST_Y` | 列表起始 y | 标题栏高度 + 顶安全区 |
| `VISIBLE_ROWS` | 一屏放几行 | `(H - 底安全区 - LIST_Y) / ROW_H`，192×490 上自然变成 8 行，432×514 上变成 10 行 |

## 换档时该看什么

| 档案 | 预期现象 | 说明 |
|---|---|---|
| `rect-336x480` | 6 行、左右各 8px 边 | 基准档，先在这跑通 |
| `capsule-192x490` | 行数变多、每行变窄，文字不能超 12 字 | 宽度只有 192，`CONTENT_W` 自动缩到 168 |
| `circle-466x466` | 四角空白变大 | 左右安全区 48 是圆屏下限，标题栏还能再往里收 |
| `rect-432x514` | 行数最多、字显得小 | 像素多，字号要按 `W/336` 缩放才协调 |

## 加一个按键回调

```rust
#[no_mangle]
pub unsafe extern "C" fn on_key(code: u8, pressed: u8) -> u8 {
    if pressed == 0 { return 0; }           // 只处理按下
    if let Some(a) = api() { log("key down"); }
    PAGE.scroll = (PAGE.scroll + 1) % 2;    // 翻一屏，够验证滚动链路
    paint();
    1                                       // 返回 1 = 已消费，别再往上冒泡
}
```

返回 0 表示不关心这个键，系统继续往上层派发。

## 常见失败

| 现象 | 原因 | 修法 |
|---|---|---|
| 编译报 `cannot find macro env` | 忘了 `env!("SCREEN_W")` 前缀 | 用 `env!`，不是 `std::env` |
| 画面全黑但日志正常 | 绘制表字段顺序与固件不一致 | 抬 `API_VERSION` 并核对 `Api` 字段顺序 |
| 圆屏两侧字被切 | 用了 `0` 而不是安全区 | 一律从 `PAD_LEFT/RIGHT` 起算 |
| 换档案不生效 | cargo 缓存认为没变 | `build_ko.sh` 已设 `rerun-if-env-changed`；手敲 cargo 时加 `touch build.rs` |
