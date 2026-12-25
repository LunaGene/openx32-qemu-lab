/* SPDX-License-Identifier: GPL-2.0-only */
/* Isolated ARM926 diagnostic harness. Never intended for a physical mixer.
 * Reads public SDRAM-size fields. No storage or network is accessed.
 * The emulator supplies an exit trap and a write-string trap only.
 */
typedef unsigned int u32;
typedef unsigned long long u64;
#define __iomem
#define __noreturn __attribute__((noreturn))
#define IOMEM(address) ((void *)(address))
#define min_t(type,x,y) ({ type a=(x); type b=(y); a<b?a:b; })
static inline u32 readl(void *addr){return *(volatile const u32*)addr;}
static void __noreturn barebox_arm_entry(unsigned long, unsigned long, void *);
#include "ramcalc.h"

static inline void hostio(unsigned action, const void *p)
{
    register unsigned r0 __asm__("r0") = action;
    register const void *r1 __asm__("r1") = p;
    __asm__ volatile("svc 0x123456" : "+r"(r0), "+r"(r1) : : "memory","cc");
}
static inline void message(const char *s){hostio(4,s);}
static inline void print32(const char *label,u32 number)
{
    char hex[12]={'0','x',0,0,0,0,0,0,0,0,'\n',0};
    for (int i=9;i>=2;i--) {hex[i]="0123456789abcdef"[number&15];number>>=4;}
    message(label);message(hex);
}
static void __noreturn finish(unsigned reason)
{
    hostio(0x18,(const void*)reason);
    for (;;) __asm__ volatile("nop");
}
static void __noreturn barebox_arm_entry(unsigned long base,unsigned long size,void *ignored)
{
    (void)ignored;
    print32("barebox_arm_entry.base=",base);
    print32("barebox_arm_entry.size=",size);
    if (size==SZ_64M && base==MX25_CSD0_BASE_ADDR) message("RESULT=64 MiB\n");
    else if(size==0) message("RESULT=0 MiB\n");
    else message("RESULT=other\n");
    finish(0x20026);
}
static volatile u32 fixture[3]={DCD_FINAL_CS0,0,DCD_FINAL_CS1};
void __noreturn run_test(void)
{
    message("ARM926 | Barebox ARM i.MX25 RAM sizing\n");
    /* Fixtures only affect the local array. The final calculation below reads MMIO. */
    unsigned long s0=imx_v2_sdram_size((void*)fixture,0);
    unsigned long s1=imx_v2_sdram_size((void*)fixture,1);
    print32("fixture_cs0_bytes=",s0);
    print32("fixture_cs1_bytes=",s1);
    if (s0 != SZ_64M || s1 != 0) finish(0x20023);
    fixture[0]=0;
    if (imx_v2_sdram_size((void*)fixture,0)!=0) finish(0x20023);
    message("CONTROLS=PASS\n");
    print32("emulator_cs0=",readl(IOMEM(MX25_ESDCTL_BASE_ADDR + IMX_ESDCTL0)));
    print32("emulator_cs1=",readl(IOMEM(MX25_ESDCTL_BASE_ADDR + IMX_ESDCTL1)));
    imx25_barebox_entry((void *)0);
}
__asm__(".section .text.start,\"ax\",%progbits\n"
        ".arm\n.global _start\n.type _start,%function\n_start:\n"
        "ldr sp, =0x80080000\n"
        "b run_test\n.ltorg\n"
        ".text\n");
