/* 段合并脚本：不加这个，链接出来的 .text 长度会是 0
 * 用法： rust-lld -r --gc-sections -u module_main -u chaos_ctor -T merge_sections.ld
 */
SECTIONS
{
  .text : {
    *(.text.module_main)
    *(.text .text.*)
  }

  .rodata : {
    *(.rodata .rodata.*)
  }

  .data : {
    *(.data .data.*)
  }

  .bss : {
    *(.bss .bss.*)
    *(COMMON)
  }
}
