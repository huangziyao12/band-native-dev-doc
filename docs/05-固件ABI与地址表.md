# 05 固件 ABI 与地址表

这一章讲的是"为什么这类应用必须按固件版本发布"，以及怎么把地址表维护成可长期使用的东西。

## 5.1 地址表的组织

把地址常量收进**一个**文件（参考实现是 `fw_api/fwaddr.rs`），并按视图分组：

```rust
//! 固件地址表 —— 固件 3.101.043 / p67
//!
//! 三种视图基址不同，用之前确认这条地址属于哪个视图：
//!   CODE_BASE  : 代码段
//!   RODATA_BASE: 只读数据
//!   FLASH_BASE : flash 映射
//!
//! 规则：常量只写「文件内偏移」，调用点统一走 `code(off)` / `rodata(off)` 包装。

pub const FW_VERSION: &str = "3.101.043";

pub const CODE_BASE: usize = 0x____;     // ← 用你自己的标定结果填
pub const RODATA_BASE: usize = 0x____;
pub const FLASH_BASE: usize = 0x____;

#[inline(always)]
pub const fn code(off: usize) -> usize { CODE_BASE + off }
#[inline(always)]
pub const fn rodata(off: usize) -> usize { RODATA_BASE + off }

// ---- 已验证：界面 ----
pub const LV_LABEL_CREATE: usize = code(0x0_0000);
pub const LV_LABEL_SET_TEXT: usize = code(0x0_0000);
// ---- 已验证：文件 ----
pub const FS_OPEN: usize = code(0x0_0000);
// ---- 已验证：网络 ----
pub const NET_IF_UP: usize = code(0x0_0000);
```

为什么必须"偏移 + 基址"分开写：固件升级时常常只有基址变（镜像被搬了），偏移不变。
把两者分开，重新标定时只改三行。

## 5.2 调用封装

地址常量不要直接 `transmute` 成函数指针散落在业务代码里，包一层：

```rust
#[inline(always)]
pub unsafe fn label_set_text(obj: usize, text: *const u8) {
    let f: extern "C" fn(usize, *const u8) = core::mem::transmute(LV_LABEL_SET_TEXT);
    f(obj, text);
}
```

好处：ABI 类型错误在编译期暴露；将来发现某个函数是硬浮点，只需要改这一处。

## 5.3 软 / 硬浮点的判定与混用

| 情况 | 传参方式 | 处理 |
|---|---|---|
| 模块自己内部算 | 软浮点（`-fpregs` 关闭） | 不用管 |
| 调固件软浮点函数 | 整数寄存器传 `f32` 的位模式 | 直接 `extern "C" fn(f32)` 即可 |
| 调固件**硬浮点**函数（少数，如 `lv_arc_set_value`） | `s0`/`d0` 传值 | 必须内联汇编 |

内联汇编模板：

```rust
#[inline(always)]
pub unsafe fn call_hardfloat_f32(addr: usize, v: f32, extra: u32) {
    core::arch::asm!(
        "vmov s0, {v}",
        "mov r0, {a}",
        "blx {f}",
        v = in(reg) v.to_bits(),
        a = in(reg) extra,
        f = in(reg) addr,
        out("lr") _,
        clobber_abi("C"),
    );
}
```

判定方法（不要猜）：

```bash
python -m velatool native xxx.ko -o out            # 先出符号与反汇编
grep -A30 "lv_arc_set_value" out/disasm/*.s        # 看它读 s0 还是 r0
```

## 5.4 标定新固件的流程

固件换了之后，需要重新找地址。推荐的顺序（从便宜到贵）：

1. **符号优先**：如果新固件镜像里还留着符号表（很多厂商镜像并没有 strip），直接按名字取地址。
   `python -m velatool native firmware.elf -o out` 出 `exports.txt`，按名字 grep。
2. **字符串定位**：找函数里独有的字符串（例如界面文案、错误信息），
   在 `.rodata` 定位字符串地址 → 找引用它的代码 → 那就是你要的函数。
3. **调用图定位**：`calls.txt` 里按 callee 聚合，找"被调很多次的小函数"，通常是 LVGL 基础 API。
4. **行为对拍**：在旧固件上已知行为的函数，按特征码（前 16 字节）在新固件里搜。
5. **兜底**：真找不到就改设计，避开这个 API（比如不画弧线，改用进度条）。

## 5.5 固件耦合的风险清单

| 风险 | 表现 | 缓解 |
|---|---|---|
| 地址漂移 | 加载成功，一点就重启 | 模块里加固件版本校验：读版本串，不匹配就直接返回错误、不注入页面 |
| 结构体偏移变化 | 界面花屏 / 数据错乱 | 私有结构访问全部集中在 `fw_api`，标注固件版本 |
| ABI 变化（软硬浮点互换） | 参数错乱、数值乱跳 | 关键函数内联汇编传参 |
| 符号被裁 | 链接期 `undefined symbol` | 只依赖"确实被其他模块用过"的函数，或用偏移直调 |

**版本校验的写法**（强烈建议加）：

```rust
unsafe fn firmware_ok() -> bool {
    let v = fw_version_string();          // 你自己的封装，读版本串地址
    v.starts_with(b"3.101.043")
}
// ctor 里：if !firmware_ok() { return -1; }  ——宁可不工作，也不要把机器带崩
```

## 5.6 不要做的事

- 不要在没有固件镜像的情况下"凭经验"填地址。
- 不要把地址写成"函数名注释 + 裸数字"两套来源，最后一定对不上。
- 不要让业务代码直接 `transmute` 地址；集中封装。
- 不要假设"加载成功 = 地址对"，两者无关。
