//! 把机型档案里的数字编译进代码。
//!
//! 读 `PROFILE_FILE` 指向的 JSON（`build_ko.sh --profile` 会设好），
//! 抓出 width/height/safe.top 等字段，写成 `cargo:rustc-env`，
//! 代码里用 `env!("SCREEN_W")` 取——编译器顺手做常量折叠，运行时零开销。
//!
//! 不引第三方 JSON 库：字段是固定几个整数，直接按 key 找冒号即可。

use std::env;
use std::fs;

fn num(text: &str, key: &str) -> Option<u32> {
    let k = format!("\"{}\"", key);
    let mut rest = &text[text.find(&k)? + k.len()..];
    // 跳过 ": " 之类的填充
    rest = &rest[rest.find(':')? + 1..];
    let digits: String = rest
        .trim_start()
        .chars()
        .take_while(|c| c.is_ascii_digit())
        .collect();
    digits.parse().ok()
}

fn main() {
    println!("cargo:rerun-if-env-changed=PROFILE_FILE");
    let path = env::var("PROFILE_FILE")
        .unwrap_or_else(|_| "../../examples/device-profiles/rect-336x480.json".into());
    let text = fs::read_to_string(&path)
        .unwrap_or_else(|e| panic!("读不到机型档案 {}：{}", path, e));

    let w = num(&text, "width").expect("档案缺 width");
    let h = num(&text, "height").expect("档案缺 height");
    let dpr = num(&text, "dpr").unwrap_or(2);
    // safe 是嵌套对象，取第一次出现的 top/bottom/left/right
    let top = num(&text, "top").unwrap_or(24);
    let bottom = num(&text, "bottom").unwrap_or(24);
    let left = num(&text, "left").unwrap_or(8);
    let right = num(&text, "right").unwrap_or(8);

    println!("cargo:rustc-env=SCREEN_W={}", w);
    println!("cargo:rustc-env=SCREEN_H={}", h);
    println!("cargo:rustc-env=SCREEN_DPR={}", dpr);
    println!("cargo:rustc-env=SAFE_TOP={}", top);
    println!("cargo:rustc-env=SAFE_BOTTOM={}", bottom);
    println!("cargo:rustc-env=SAFE_LEFT={}", left);
    println!("cargo:rustc-env=SAFE_RIGHT={}", right);
    println!(
        "cargo:rustc-env=PROFILE_KEY={}",
        env::var("PROFILE").unwrap_or_else(|_| "unknown".into())
    );
}
