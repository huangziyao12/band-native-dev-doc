//! 示例 2：一个页面。
//!
//! 干三件事：验证机型档案能编译进代码、验证绘制调用能落到屏上、验证一页的布局
//! 由 `SCREEN_W/SCREEN_H` 算出来而不是写死。
//!
//! 编译期常量（来自 build.rs）：
//!   SCREEN_W / SCREEN_H   逻辑像素宽高
//!   SAFE_*                安全区，圆屏与胶囊屏必需
//!   PROFILE_KEY           机型档案名，打印出来方便确认编的是哪一档

#![no_std]

use core::ffi::{c_char, c_int, c_void};
use core::ptr;

// ---------- 与固件的 ABI ----------

#[repr(C)]
pub struct Api {
    pub magic: u32,
    pub version: u32,
    pub log: unsafe extern "C" fn(*const c_char),
    pub alloc: unsafe extern "C" fn(size: u32, align: u32) -> *mut c_void,
    pub free: unsafe extern "C" fn(p: *mut c_void),
    pub now_ms: unsafe extern "C" fn() -> u32,
    /// 填充矩形：坐标为逻辑像素，(x, y) 是左上角
    pub fill_rect: unsafe extern "C" fn(x: i16, y: i16, w: i16, h: i16, argb: u32),
    /// 画文字：UTF-8 指针 + 字节长度，size 是字号（px）
    pub draw_text: unsafe extern "C" fn(
        x: i16,
        y: i16,
        text: *const u8,
        len: u32,
        size: u8,
        argb: u32,
    ),
    /// 请求重绘某一区域
    pub invalidate: unsafe extern "C" fn(x: i16, y: i16, w: i16, h: i16),
}

const API_MAGIC: u32 = 0x5645_4C41;
const API_VERSION: u32 = 0x0001_0100; // 1.1：加了绘制表

static mut API: *const Api = ptr::null();

fn api() -> Option<&'static Api> {
    unsafe { (API as *const Api).as_ref() }
}

fn log(msg: &str) {
    if let Some(a) = api() {
        let mut buf = [0u8; 96];
        let n = msg.len().min(95);
        buf[..n].copy_from_slice(&msg.as_bytes()[..n]);
        buf[n] = 0;
        unsafe { (a.log)(buf.as_ptr() as *const c_char) };
    }
}

// ---------- 机型常量 ----------

const W: i16 = const_parse::i16(env!("SCREEN_W"));
const H: i16 = const_parse::i16(env!("SCREEN_H"));
const PAD_TOP: i16 = const_parse::i16(env!("SAFE_TOP"));
const PAD_BOTTOM: i16 = const_parse::i16(env!("SAFE_BOTTOM"));
const PAD_LEFT: i16 = const_parse::i16(env!("SAFE_LEFT"));
const PAD_RIGHT: i16 = const_parse::i16(env!("SAFE_RIGHT"));

/// `env!` 给的是字符串，nostd 里没有 `str::parse` 的 const 版本，自己解。
mod const_parse {
    pub const fn i16(s: &str) -> i16 {
        let b = s.as_bytes();
        let mut i = 0;
        let mut v: i32 = 0;
        while i < b.len() {
            let c = b[i];
            if c >= b'0' && c <= b'9' {
                v = v * 10 + (c - b'0') as i32;
            }
            i += 1;
        }
        v as i16
    }
}

const CONTENT_X: i16 = PAD_LEFT;
const CONTENT_W: i16 = W - PAD_LEFT - PAD_RIGHT;
const TITLE_Y: i16 = PAD_TOP;
const LIST_Y: i16 = PAD_TOP + 34;
const ROW_H: i16 = 40;
const VISIBLE_ROWS: i16 = (H - PAD_BOTTOM - LIST_Y) / ROW_H;

// ---------- 页面状态 ----------

const COL_BG: u32 = 0xFF10_1014;
const COL_CARD: u32 = 0xFF1C_1C22;
const COL_TEXT: u32 = 0xFFF2_F2F5;
const COL_DIM: u32 = 0xFF8A_8A94;
const COL_ACCENT: u32 = 0xFF4C_8DFF;

const ITEMS: [&str; 6] = ["计时器", "秒表", "闹钟", "设置", "关于", "退出"];

struct Page {
    scroll: i16, // 首行索引
}

static mut PAGE: Page = Page { scroll: 0 };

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
    log(concat!("hello-page: profile ", env!("PROFILE_KEY")));
    0
}

/// 生命周期：页面创建后第一次绘制
#[no_mangle]
pub unsafe extern "C" fn on_create() {
    log("hello-page: on_create");
    paint();
}

/// 完整重绘。所有坐标都由 W/H 与安全区算出来，因此同一份代码能在 192 宽和 432 宽上都成立。
#[no_mangle]
pub unsafe extern "C" fn paint() {
    let Some(a) = api() else { return };

    (a.fill_rect)(0, 0, W, H, COL_BG);

    // 标题栏 + 底部一条强调线，用来目测安全区是否真的生效
    (a.fill_rect)(CONTENT_X, TITLE_Y, CONTENT_W, 30, COL_CARD);
    title(a, "示例 · 页面");

    let mut i = 0i16;
    while i < VISIBLE_ROWS && start + i as usize < ITEMS.len() {
        let item = ITEMS[start + i as usize];
        let row_y = LIST_Y + i * ROW_H;
        (a.fill_rect)(CONTENT_X, row_y, CONTENT_W, ROW_H - 4, COL_CARD);
        (a.fill_rect)(CONTENT_X, row_y, 4, ROW_H - 4, COL_ACCENT);
        (a.draw_text)(
            CONTENT_X + 14,
            row_y + 10,
            item.as_ptr(),
            item.len() as u32,
            18,
            COL_TEXT,
        );
        i += 1;
    }
    y += i * ROW_H;

    // 底部：可见行数 + 屏幕宽高，一眼看出编的是哪一档机型
    let mut tail = [0u8; 40];
    let s = tail_text(&mut tail, W, H, VISIBLE_ROWS);
    (a.draw_text)(CONTENT_X, H - PAD_BOTTOM - 18, tail.as_ptr(), s, 14, COL_DIM);

    (a.invalidate)(0, 0, W, H);
}

fn title(a: &Api, text: &str) {
    unsafe { (a.draw_text)(CONTENT_X + 12, TITLE_Y + 6, text.as_ptr(), text.len() as u32, 20, COL_TEXT) };
}

/// 拼出 "336x480 6R" 这类尾巴文字，不依赖 alloc。
fn tail_text(buf: &mut [u8; 40], w: i16, h: i16, rows: i16) -> u32 {
    let mut n = 0usize;
    push_num(buf, &mut n, w as u32);
    push_byte(buf, &mut n, b'x');
    push_num(buf, &mut n, h as u32);
    push_byte(buf, &mut n, b' ');
    push_num(buf, &mut n, rows as u32);
    push_byte(buf, &mut n, b'R');
    n as u32
}

fn push_byte(buf: &mut [u8; 40], n: &mut usize, b: u8) {
    if *n < buf.len() {
        buf[*n] = b;
        *n += 1;
    }
}

fn push_num(buf: &mut [u8; 40], n: &mut usize, v: u32) {
    let mut tmp = [0u8; 10];
    let mut k = 0;
    let mut x = v;
    loop {
        tmp[k] = b'0' + (x % 10) as u8;
        k += 1;
        x /= 10;
        if x == 0 {
            break;
        }
    }
    while k > 0 {
        k -= 1;
        push_byte(buf, n, tmp[k]);
    }
}

#[panic_handler]
fn panic(_: &core::panic::PanicInfo) -> ! {
    log("hello-page: panic");
    loop {}
}
