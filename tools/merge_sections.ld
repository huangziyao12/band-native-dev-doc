/* merge_sections.ld —— 把所有输入段合并成单段。
 *
 * 为什么必须有它：
 * rust-lld -r 默认把每个 crate 的 .text.<hash> 保留成独立段，模块被搬到设备上之后
 * 加载器只认 .text / .rodata / .data / .bss 这几个标准段名，剩下的段被静默丢弃，
 * 结果就是 insmod 成功、模块里一条指令都没有。
 *
 * 用法： rust-lld -r --gc-sections -u module_main -u _start -T merge_sections.ld ...
 */
SECTIONS
{
  .text : {
    KEEP(*(.text.module_main))
    KEEP(*(.text._start))
    *(.text .text.*)
  }

  .rodata : {
    *(.rodata .rodata.*)
    *(.data.rel.ro .data.rel.ro.*)
  }

  .data : {
    *(.data .data.*)
    *(.got .got.*)
  }

  .bss : {
    *(.bss .bss.*)
    *(COMMON)
  }

  /* 构造/析构表：加载即执行的探针靠它，别丢 */
  .init_array : { KEEP(*(SORT_BY_INIT_PRIORITY(.init_array.*))) KEEP(*(.init_array)) }
  .fini_array : { KEEP(*(SORT_BY_INIT_PRIORITY(.fini_array.*))) KEEP(*(.fini_array)) }

  .ARM.exidx : { *(.ARM.exidx .ARM.exidx.*) }
  .ARM.attributes : { *(.ARM.attributes) }

  /DISCARD/ : { *(.comment) *(.note .note.*) *(.eh_frame .eh_frame_hdr) }
}
