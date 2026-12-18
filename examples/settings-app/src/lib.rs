//! 示例 3：带持久化的应用骨架 —— 页面 + 开关项 + 配置读写 + 版本上报。
//!
//! 和示例 2 的差别只有一处：多了 `cfg_get / cfg_set / version` 三个固件调用，
//! 并且把「当前选中项」写进设备配置，重启后能读回来。
//!
//! 这一步做完，你就有了一个"能装、能开、能记住设置、能升版本"的应用骨架，
//! 后面接计时器、秒表、通知都只是往 `ITEMS` 里加行。

#![no_std]

use core::ffi::{c_char, c_int, c_void};
use core::ptr;

#[repr(C)]
pub struct Api {
    pub magic: u32,
    pub version: u32,
    pub log: unsafe extern "C" fn(*const c_char),
    pub alloc: unsafe extern "C" fn(size: u32, align: u32) -> *mut c_void,
    pub free: unsafe extern "C" fn(p: *mut c_void),
    pub now_ms: unsafe extern "C" fn() -> u32,
    pub fill_rect: unsafe extern "C" fn(x: i16, y: i16, w: i16, h: i16, argb: u32),
    pub draw_text: unsafe extern "C" fn(
        x: i16,
        y: i16,
        text: *const u8,
        len: u32,
        size: u8,
        argb: u32,
    ),
    pub invalidate: unsafe extern "C" fn(x: i16, y: i16, w: i16, h: i16),
    /// 读配置：返回写入 out 的字节数，0 表示没有这一项
    pub cfg_get: unsafe extern "C" fn(key: *const c_char, out: *mut u8, cap: u32) -> u32,
    /// 写配置：返回 0 表示成功
    pub cfg_set: unsafe extern "C" fn(key: *const c_char, val: *const u8, len: u32) -> c_int,
    /// 给安装器读的版本号：major<<16 | minor<<8 | patch
    pub version: unsafe extern "C" fn() -> u32,
}

const API_MAGIC: u32 = 0x5645_4C41;
const API_VERSION: u32 = 0x0001_0200; // 1.2：加了配置表与版本号

static mut API: *const Api = ptr::null();

fn api() -> Option<&'static Api> {
    unsafe { (API as *const Api).as_ref() }
}

fn log(msg: &str) {
    if let Some(a) = api() {
        let mut buf = [0u8; 80];
        let n = msg.len().min(79);
        buf[..n].copy_from_slice(&msg.as_bytes()[..n]);
        buf[n] = 0;
        unsafe { (a.log)(buf.as_ptr() as *const c_char) };
    }
}

// ---------- 机型：与示例 2 同一套做法 ----------
mod profile {
    const fn n(s: &str) -> i16 {
        let b = s.as_bytes();
        let (mut i, mut v) = (0usize, 0i32);
        while i < b.len() {
            if b[i].is_ascii_digit() {
                v = v * 10 + (b[i] - b'0') as i32;
            }
            i += 1;
        }
        v as i16
    }
    pub const W: i16 = n(env!("SCREEN_W"));
    pub const H: i16 = n(env!("SCREEN_H"));
    pub const TOP: i16 = n(env!("SAFE_TOP"));
    pub const BOTTOM: i16 = n(env!("SAFE_BOTTOM"));
    pub const LEFT: i16 = n(env!("SAFE_LEFT"));
    pub const RIGHT: i16 = n(env!("SAFE_RIGHT"));
}

use profile::*;

const COL_BG: u32 = 0xFF0D_0D11;
const COL_ROW: u32 = 0xFF1B_1B22;
const COL_TEXT: u32 = 0xFFEF_EFF3;
const COL_DIM: u32 = 0xFF8A_8A96;
const COL_ON: u32 = 0xFF3D_D56C;
const COL_OFF: u32 = 0xFF44_444C;
const COL_SEL: u32 = 0xFF4C_8DFF;

const ROW_H: i16 = 44;
const ITEMS: [&str; 4] = ["震动", "常亮", "抬手亮屏", "通知转发"];

#[derive(Clone, Copy)]
struct State {
    cursor: u8,
    flags: u8, // 每 bit 对应一个开关
}

static mut ST: State = State { cursor: 0, flags: 0b0101 };

// ---------- 配置读写 ----------

const KEY: &[u8] = b"settings_app/state\0";

unsafe fn load_state() {
    let Some(a) = api() else { return };
    let mut buf = [0u8; 8];
    let n = (a.cfg_get)(KEY.as_ptr() as *const c_char, buf.as_mut_ptr(), buf.len() as u32);
    if n == 0 {
        log("settings: 首次运行，用默认值");
        return;
    }
    let v = *buf.get_unchecked(0);
    ST.cursor = v & 0x0F;
    ST.flags = v >> 4;
    log("settings: 读到上次状态");
}

unsafe fn save_state() {
    let Some(a) = api() else { return };
    let packed = (ST.cursor & 0x0F) | (ST.flags << 4);
    let rc = (a.cfg_set)(
        KEY.as_ptr() as *const c_char,
        &packed as *const u8,
        1,
    );
    if rc != 0 {
        log("settings: 保存失败");
    }
}

// ---------- 生命周期 ----------

#[no_mangle]
pub unsafe extern "C" fn module_main(raw: *const c_void) -> c_int {
    if raw.is_null() {
        return -1;
    }
    let a = &*(raw as *const Api);
    if a.magic != API_MAGIC || a.version >> 16 != API_VERSION >> 16 {
        return -2;
    }
    API = a;
    log("settings: module_main ok");
    0
}

#[no_mangle]
pub unsafe extern "C" fn on_create() {
    load_state();
    paint();
}

#[no_mangle]
pub unsafe extern "C" fn on_resume() {
    // 从后台回来时配置可能被别的页面改过，重读一次
    load_state();
    paint();
}

#[no_mangle]
pub unsafe extern "C" fn on_pause() {
    save_state();
}

#[no_mangle]
pub unsafe extern "C" fn on_ui_destroy() {
    save_state();
}

/// 设备上"版本"入口读这个，安装器也用它判断要不要升级
#[no_mangle]
pub unsafe extern "C" fn version() -> u32 {
    // 0.2.0 → (0<<16)|(2<<8)|0
    (0u32 << 16) | (2u32 << 8) | 0
}

// ---------- 绘制与按键 ----------

#[no_mangle]
pub unsafe extern "C" fn paint() {
    let Some(a) = api() else { return };
    let x = LEFT;
    let w = W - LEFT - RIGHT;

    (a.fill_rect)(0, 0, W, H, COL_BG);

    // 标题：机型 + 版本，一行两用
    let mut head = [0u8; 32];
    let mut n = 0usize;
    for b in env!("PROFILE_KEY").as_bytes() {
        if n < head.len() {
            head[n] = *b;
            n += 1;
        }
    }
    let v = version();
    for b in [b' ', b'v', b'0' + ((v >> 8) & 0xFF) as u8, b'.', b'0' + (v & 0xFF) as u8] {
        if n < head.len() {
            head[n] = b;
            n += 1;
        }
    }
    (a.draw_text)(x, TOP, head.as_ptr(), n as u32, 14, COL_DIM);

    let list_y = TOP + 26;
    let mut i = 0u8;
    while i < ITEMS.len() as u8 {
        let row_y = list_y + i as i16 * ROW_H;
        if row_y + ROW_H > H - BOTTOM {
            break;
        }
        let sel = i == ST.cursor;
        (a.fill_rect)(x, row_y, w, ROW_H - 6, COL_ROW);
        if sel {
            (a.fill_rect)(x, row_y, 4, ROW_H - 6, COL_SEL);
        }
        let label = ITEMS[i as usize];
        (a.draw_text)(x + 14, row_y + 12, label.as_ptr(), label.len() as u32, 16, COL_TEXT);

        // 开关：右侧 36×20 的胶囊
        let on = ST.flags & (1 << i) != 0;
        let track = if on { COL_ON } else { COL_OFF };
        (a.fill_rect)(x + w - 50, row_y + 11, 36, 20, track);
        i += 1;
    }

    (a.invalidate)(0, 0, W, H);
}

/// 键值约定：1=上 2=下 3=确认 4=返回
#[no_mangle]
pub unsafe extern "C" fn on_key(code: u8, pressed: u8) -> u8 {
    if pressed == 0 {
        return 0;
    }
    match code {
        1 => ST.cursor = ST.cursor.saturating_sub(1),
        2 => {
            if (ST.cursor as usize) + 1 < ITEMS.len() {
                ST.cursor += 1;
            }
        }
        3 => {
            ST.flags ^= 1 << ST.cursor;
            save_state();
        }
        4 => {
            save_state();
            return 0; // 不消费，让系统退回表盘
        }
        _ => return 0,
    }
    paint();
    1
}

#[panic_handler]
fn panic(_: &core::panic::PanicInfo) -> ! {
    log("settings: panic");
    loop {}
}
