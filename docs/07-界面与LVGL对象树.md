# 07 界面与 LVGL 对象树

手环上的界面不是 HTML/CSS，而是厂商**已经编译进固件的 LVGL（某个定制版本）**。
你的模块只是拿到它的 API 地址，然后按它的规则建对象、挂事件。

## 7.1 页面模型

```rust
pub trait Page {
    fn fill_title(&self, ctx: &mut Ctx);                        // 标题栏文字
    fn render(&self, ctx: &mut Ctx);                            // 建行（只在创建时调）
    fn on_click(&self, ctx: &mut Ctx, idx: usize);              // 点击派发，idx 是视图下标
    fn on_resume(&self, _ctx: &mut Ctx) {}                      // 可选：息屏唤醒
    fn on_destroy(&self, _ctx: &mut Ctx) {}                     // 可选：销毁前
}

pub static PAGE_TABLE: [&dyn Page; N] = [ &Home, &AppMgr, /* … */ ];
pub const PAGE_COUNT: usize = PAGE_TABLE.len();
```

页号 = 数组下标。新增页面就是往数组尾加一个元素，`PAGE_COUNT` 自动跟着变 —— 但要同步改
`state.rs` 里的槽位常量、图标/标题表，否则会出现"页存在但没标题"。

## 7.2 行控件统一构建

不要每个页面自己 `lv_obj_create` 一堆东西，用一个构建器：

```rust
pub struct RowSpec {
    pub text: &'static str,
    pub kind: RowKind,        // Label / Button / Switch / Slider / Arc
    pub on_click: bool,
}

pub fn build_rows(ctx: &mut Ctx, title: &str, specs: &[RowSpec]) {
    ctx.clear();
    ctx.set_title(title);
    for (i, s) in specs.iter().enumerate() {
        let row = ctx.create_row(i);              // 一行一个容器对象
        ctx.add_text(row, s.text);
        if s.on_click { ctx.mark_clickable(row, i); }
    }
    ctx.commit();                                 // 一次性生效，减少重绘
}
```

收益：所有页面的行高、间距、点击区域一致；改视觉只改一处。

## 7.3 事件派发：视图下标 ≠ 数据下标

这是最容易写出"点 A 行触发 B 功能"的地方。

```rust
fn on_click(&self, ctx: &mut Ctx, idx: usize) {
    // idx 是「当前可见的第几行」，不是数据数组下标
    let visible = ctx.view_count();
    if idx >= visible { return; }                 // 越界自守
    let data_idx = ctx.offset() + idx;            // 滚动偏移必须自己加回来
    match data_idx {
        0 => self.toggle_auto_inject(ctx),
        1 => self.open_log(ctx),
        _ => {}
    }
}
```

三条规矩：

1. 先判 `idx >= view_count()` 再解引用；
2. 滚动页必须 `offset + idx`；
3. 页面销毁后回调可能还会来一次，先用 `page_is_live(pid)` 挡住。

## 7.4 页面存活判定

固件在页面描述符 `+0x30` 处有一个"存活"字段。所有渲染和分发路径先过这道门：

```rust
#[inline(always)]
pub fn page_is_live(pid: usize) -> bool {
    unsafe { read_u8(page_desc(pid) + 0x30) != 0 }
}

fn render(&self, ctx: &mut Ctx) {
    if !page_is_live(ctx.pid) { return; }
    // …建行
}
```

不这么做的典型现象：切表盘回来后界面花屏、点击无响应、偶发重启。

## 7.5 句柄生命周期

```text
on_create   → 作废旧句柄 → 建行 → 保存新句柄
on_resume   → 句柄仍有效，只重绘需要刷新的部分
on_pause    → 不要释放（还会回来）
on_ui_destroy → 固件递归删对象前回调 → 把该页全部句柄清零（必须做）
```

`on_ui_destroy` 里不清零，下一次 `on_create` 就会用野指针去 `lv_obj_add_*`，直接崩。
参考实现的做法是每页一张句柄表，`on_ui_destroy` 里整张表清零。

## 7.6 视觉三板斧

| 需求 | 做法 |
|---|---|
| 通透/模糊背景 | 拿桌面对象的截图做纹理背景，或直接设置透明 + 模糊源 |
| 圆角卡片 | 容器对象 + 圆角 + 阴影，行内边距统一 9~11 px |
| 图标 | 位图（容器里的 `.bin`）或字体图标；位图注意 336×480 屏幕的 DPI |

字体是个坑：内置字体不含中文。要显示中文必须：

1. 用"字体投递包"把 `.ttf` 放到 `/data/chaos/font/`；
2. 在 `font/index.txt` 里登记槽位（定长文本）；
3. 切字体后触发重绘（退出重进或息屏唤醒）。

## 7.7 性能约束（单核）

| 操作 | 代价 | 建议 |
|---|---|---|
| 创建/删除对象 | 中 | 只在 `on_create`/`on_destroy` 做 |
| 改文字 | 低 | 可频繁（每秒 1 次没问题） |
| 读大文件 | 高 | 分帧读，每帧读一小块 |
| 网络请求 | 高 | 独立状态机 + 非阻塞轮询 |
| 全屏重绘 | 高 | 只更新变化的行 |

界面卡死 99% 是因为在定时器回调里做了"高"代价操作。判断方法：把回调体注释掉，如果不卡了，
就把它拆成状态机。

## 7.8 调试界面

- 用一个"运行日志"页直接把 `/data/chaos/chaos.log` 显示出来 —— 比连调试器快。
- 给每个页面留一个"调试行"（例如第 0 行显示 `pid / objs / clicks`），发布前用宏关掉。
- 崩溃定位：在 `on_click` 入口先写内存标记 `0xC11C`，返回前写 `0xD0E1`。
  重启后标记停在 `0xC11C` 就说明是这个页面的这条分支崩的。
