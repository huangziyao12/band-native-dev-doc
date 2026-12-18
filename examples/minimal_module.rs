//! 最小可加载模块：只验证「加载链 + exec 链」是否通。
//!
//! 编译：
//!   cargo +nightly build --release --target thumbv8m.main-none-eabi \
//!     -Z build-std=core,compiler_builtins \
//!     -C target-cpu=cortex-m33 -C target-feature=-fpregs
//!   rust-lld -r --gc-sections -u module_main -u chaos_ctor \
//!     -T merge_sections.ld -o out.ko \
//!     target/thumbv8m.main-none-eabi/release/libmy_module.a
//!   python3 fix_ko_layout.py out.ko
#![no_std]
#![allow(static_mut_refs)]

use core::ptr::write_volatile;

/// 约定好的标记区（开发期用它确认模块走到哪一步）
const MARK: usize = 0x2001_E000;
const MARK_MAGIC: u32 = 0x4D4F_4456; // "VMOD"

#[inline(always)]
unsafe fn wr32(a: usize, v: u32) {
    write_volatile(a as *mut u32, v);
}

/// Lua exec 入口（installer 会 exec base+1，即 Thumb 位地址）
#[no_mangle]
#[inline(never)]
#[link_section = ".text.module_main"]
pub extern "C" fn module_main() -> i32 {
    unsafe {
        wr32(MARK, MARK_MAGIC);
        wr32(MARK + 4, 1); // 1 = 走 exec 链
    }
    0
}

/// 加载即执行（modlib 的 insmod 语义会跑 .init_array）
#[used]
#[link_section = ".init_array"]
static MOD_CTOR: unsafe extern "C" fn() -> i32 = chaos_mod_ctor;

#[no_mangle]
#[inline(never)]
#[link_section = ".text.module_main"]
unsafe extern "C" fn chaos_mod_ctor() -> i32 {
    wr32(MARK, MARK_MAGIC);
    wr32(MARK + 4, 2); // 2 = 走加载链
    0
}

/// 防 gc 的第二道保险（链接时还加了 -u）
#[no_mangle]
#[inline(never)]
#[link_section = ".text.module_main"]
pub extern "C" fn __keepers() -> i32 {
    let mut r = module_main();
    unsafe {
        r += chaos_mod_ctor();
    }
    r
}

#[panic_handler]
fn panic(_info: &core::panic::PanicInfo) -> ! {
    loop {}
}
