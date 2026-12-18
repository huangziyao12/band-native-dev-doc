# 05 · 固件 ABI 与能力表

模块能调固件，靠的是加载器递进来的一张函数表。这一章讲清这张表的规矩，以及怎么在"固件升级"这种事上不被撞死。

> 一句话原则：**不写死任何函数地址。** 所有交叉调用都经过能力表。

---

## 5.1 为什么不能用固定地址

固定地址的代价，写代码时看不见，换固件时才爆发：

| 做法 | 换固件后 | 换机型后 |
|---|---|---|
| 写死地址 | 全部失效，甚至调到别的函数上（崩得莫名其妙） | 全部失效 |
| 走能力表 | 版本号不匹配就拒绝加载，干净失败 | 同一份代码直接可用 |

"干净失败"的价值：加载返回非 0，日志里明确写 `-3`，你立刻知道是版本不匹配，而不是花两天怀疑自己的绘制代码。

---

## 5.2 能力表的结构

表本身是一个定长结构体数组，第一项固定是头：

```rust
#[repr(C)]
pub struct Api {
    pub magic: u32,                     // 0x56454C41  "VELA"
    pub version: u32,                   // major<<16 | minor<<8 | patch
    pub log:        unsafe extern "C" fn(*const c_char),
    pub alloc:      unsafe extern "C" fn(size: u32, align: u32) -> *mut c_void,
    pub free:       unsafe extern "C" fn(p: *mut c_void),
    pub now_ms:     unsafe extern "C" fn() -> u32,
    // ---- 1.1 起追加 ----
    pub fill_rect:  unsafe extern "C" fn(x: i16, y: i16, w: i16, h: i16, argb: u32),
    pub draw_text:  unsafe extern "C" fn(x: i16, y: i16, text: *const u8, len: u32, size: u8, argb: u32),
    pub invalidate: unsafe extern "C" fn(x: i16, y: i16, w: i16, h: i16),
    // ---- 1.2 起追加 ----
    pub cfg_get:    unsafe extern "C" fn(key: *const c_char, out: *mut u8, cap: u32) -> u32,
    pub cfg_set:    unsafe extern "C" fn(key: *const c_char, val: *const u8, len: u32) -> c_int,
    pub version:    unsafe extern "C" fn() -> u32,
}
```

三条 ABI 规矩，破坏任何一条都会得到"看起来能跑、偶尔崩"的模块：

| 规矩 | 原因 |
|---|---|
| 只追加字段，不插队、不删除、不改顺序 | 老模块按偏移读，插一个字段后面全错位 |
| 追加字段必须抬 minor 版本 | 让新模块能判断"这张表有没有我要的函数" |
| 破坏性改动抬 major | 老模块必须被拒绝加载 |

---

## 5.3 版本协商

```rust
if a.magic != API_MAGIC { return -2; }
if a.version >> 16 != API_VERSION >> 16 { return -3; }
```

只比 major，理由：

- major 不同 → 结构体布局不兼容，**必须**拒绝。
- minor 不同 → 老模块能用新表（新字段它不碰）；新模块在老表上要自己降级。

降级写法：

```rust
let minor = (a.version >> 8) & 0xFF;
let has_cfg = minor >= 2;              // 1.2 才有配置读写
if has_cfg { load_state(); }
```

---

## 5.4 类型与调用约定

| 项 | 规定 | 违反后果 |
|---|---|---|
| 调用约定 | `extern "C"` | 参数错位，读到垃圾 |
| 浮点 | 软浮点（`-fpregs`） | 传 f32/f64 时寄存器不对齐，值乱 |
| 结构体返回 | 别用，改成出参指针 | ABI 对不上，栈被踩 |
| 字符串 | UTF-8 + 显式长度，不强求 0 结尾 | 传 `&str` 时用 `as_ptr()` + `len()` |
| 颜色 | ARGB8888（`0xAARRGGBB`） | 透明度写反，全透明看不见 |

浮点这条最容易忽略：`-C target-feature=-fpregs` 关掉了浮点寄存器保存，模块里**能算浮点**，但不能指望调用边界上浮点参数按硬浮点规矩传。涉及浮点的固件函数，用整数换算（毫米、毫秒代替米、秒）。

---

## 5.5 内存：没有 `alloc`，只有 `alloc`

模块没有堆管理，`Api::alloc/free` 就是唯一的分配器：

```rust
let p = (a.alloc)(1024, 4) as *mut u8;
if p.is_null() { return; }
// ... 用 ...
(a.free)(p as *mut c_void);
```

三条实践建议：

1. **能用栈就用栈**：几百字节的缓冲区放在函数里，`[0u8; 512]` 这种，比 `alloc` 快且不会泄漏。
2. **`alloc` 的返回值必须判空**：失败返回 null，不判就是空指针写。
3. **长生命周期的东西别每次 alloc**：页面结构体用 `static mut`，一次性初始化。

单核、无 MMU 的世界里，一次越界写就是 HardFault，手环直接重启，没有异常可以恢复。

---

## 5.6 页面生命周期

加载器会在这些时机回调你导出的符号（没有导出就跳过，不会报错）：

| 符号 | 时机 | 该做什么 |
|---|---|---|
| `module_main` | 加载时，最先 | 校验表、存表、返回 0 |
| 构造入口（`.init_array`） | 搬完段之后 | 一次性初始化，别做重活 |
| `on_create` | 页面首次创建 | 建状态、首绘 |
| `on_resume` | 从后台回来 | 重读可能被外部改过的数据，重绘 |
| `on_pause` | 被切走 | 落盘 |
| `on_ui_destroy` | 页面销毁 | 再落盘一次 |
| `on_key(code, pressed)` | 按键 | 返回 1 已消费 / 0 继续冒泡 |

`on_key` 的返回值决定事件是否继续往上层传：返回 0 就等于"我不处理"，系统会把它当返回键之类的默认行为——这正好可以用来实现"退出"。

---

## 5.7 跨固件版本的自检

发版前建议在模块里加一个自检入口，把关键能力是否可用打出来：

```rust
#[no_mangle]
pub unsafe extern "C" fn selfcheck() -> c_int {
    let Some(a) = api() else { return -1 };
    let minor = (a.version >> 8) & 0xFF;
    log(if minor >= 2 { "selfcheck: cfg ok" } else { "selfcheck: cfg missing" });
    0
}
```

装到设备上跑一次，日志就是这台机器的"能力清单"。用户报 bug 时让他发这一屏，比问十个问题都准。

---

## 5.8 检查清单

- [ ] 代码里没有任何裸地址（`0x0800_xxxx` 之类）
- [ ] `Api` 字段只追加过，没有重排
- [ ] major 不匹配时返回非 0
- [ ] 用到了 1.1+ 的能力时，有 minor 判断或明确的版本下限要求
- [ ] 所有 `alloc` 返回值都判空
- [ ] 浮点参数用整数换算，不跨边界传 `f32`

下一步：[06 界面与绘制](06-界面与绘制.md)。
