//! 示例 1：最小可加载模块。
//!
//! 目标：编译出来 2 KB 左右，`tools/ko_check.py` 全绿，设备上 insmod 之后
//! 能在系统日志里看到一行 `minimal: hello`。
//!
//! 关键约定（三件事全做对才算数）：
//! 1. `crate-type = ["staticlib"]` + `#![no_std]` + 自己的 `#[panic_handler]`
//! 2. 导出 `module_main`，并用 `-u module_main` 防止被 `--gc-sections` 回收
//! 3. 所有与固件打交道的函数都不直接写死地址，而是从加载器递进来的 `Api` 表里取

#![no_std]

use core::ffi::{c_char, c_int, c_void};
use core::ptr;

/// 固件递进来的能力表。版本号不匹配就拒绝加载，别硬跑。
///
/// 顺序即 ABI：改动任何字段都必须抬 `API_VERSION`，否则老模块会读错位置。
#[repr(C)]
pub struct Api {
    pub magic: u32,
    pub version: u32,
    pub log: unsafe extern "C" fn(*const c_char),
    pub alloc: unsafe extern "C" fn(size: u32, align: u32) -> *mut c_void,
    pub free: unsafe extern "C" fn(ptr: *mut c_void),
    pub now_ms: unsafe extern "C" fn() -> u32,
}

pub const API_MAGIC: u32 = 0x5645_4C41; // 'V''E''L''A'
pub const API_VERSION: u32 = 0x0001_0000;

static mut API: *const Api = ptr::null();

#[inline]
fn api() -> Option<&'static Api> {
    unsafe { (API as *const Api).as_ref() }
}

/// 往系统日志写一行。没有 API 表就静默丢弃（早期构造阶段会走到这里）。
pub fn log(msg: &str) {
    let Some(a) = api() else { return };
    let mut buf = [0u8; 96];
    let n = msg.len().min(buf.len() - 1);
    buf[..n].copy_from_slice(&msg.as_bytes()[..n]);
    buf[n] = 0;
    unsafe { (a.log)(buf.as_ptr() as *const c_char) };
}

/// 加载器入口。返回 0 表示接手成功，非 0 会被加载器回滚。
#[no_mangle]
pub unsafe extern "C" fn module_main(raw: *const c_void) -> c_int {
    if raw.is_null() {
        return -1;
    }
    let a = &*(raw as *const Api);
    if a.magic != API_MAGIC {
        return -2;
    }
    // 只比主版本：次版本号向后兼容
    if a.version >> 16 != API_VERSION >> 16 {
        return -3;
    }
    API = a;
    log("minimal: hello");
    0
}

/// 生命周期：创建。加载即刻执行的探针，用来确认 .init_array 没被丢掉。
#[no_mangle]
pub unsafe extern "C" fn minimal_ctor() {
    log("minimal: ctor");
}

/// 把构造函数挂进 .init_array。少了这个 `#[used]`，链接器会把它优化掉。
#[used]
#[link_section = ".init_array"]
static INIT: unsafe extern "C" fn() = minimal_ctor;

#[panic_handler]
fn panic(_: &core::panic::PanicInfo) -> ! {
    log("minimal: panic");
    loop {}
}
