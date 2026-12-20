/*
 * LAB 03   这台机器的序列号和程序里写好的一样吗？
 *
 * 第一次读，建议先跳到文件下方的 void entry(...)，从那里开始。
 * C 文件里写在最前面的函数，不一定最先执行。构建脚本用 -e entry
 * 指定了程序入口。UEFI 固件加载 gamma.efi 后，就从 entry 开始执行。
 *
 * 可以分三遍读：
 *   1. 看 entry，先把 read_serial 当作“帮我读序列号”的工具。
 *   2. 看 read_serial，跟着示例找出序列号存在哪儿。
 *   3. 回来看 Smbios 结构体，理解程序怎么调用固件提供的函数。
 *
 * 两份数据来自不同地方：
 *   expected   编译时写入 EFI 的允许值。改这里要重新编译。
 *   serial     每次启动时从本机固件读取的值。在这个实验里由 QEMU
 *              的 -smbios 参数设置，换这个值不需要重新编译 EFI。
 *
 * 这是教学实验。ALLOW 和 DENY 都只显示结果并停留在屏幕上。
 * 序列号可以由虚拟机配置指定，单凭它无法证明设备身份。
 */

// 引入项目自己的头文件。下文的 SystemTable、Console、BootServices、
// Guid、Status 和 hold() 都在 http-lab/www/uefi.h 里定义。
// 构建脚本通过 -Iwww 告诉编译器去哪里找这个头文件。
#include "uefi.h"

// static 在文件最外层表示这个名字只供本文件使用。
// const 表示程序不应修改数组里的内容。[] 留空让编译器计算数组长度。
// L 前缀表示宽字符串。这里用的 MinGW 工具链中，wchar_t 占 2 字节，
// 与 UEFI 文本输出接口需要的字符宽度一致。
// 数组实际有 10 个元素：G A M M A - 0 0 1 \0
// 最后的 \0 是数值 0，标记字符串结束。它和能看见的数字字符 '0' 不同。
static const wchar_t expected[] = L"GAMMA-001";

// UEFI 把一组可供调用的功能称为“协议”。每种协议有自己的标识符 GUID。
// 下面是 SMBIOS 协议的固定标识符。0x 表示后面的数字采用十六进制。
// 所有要找这个协议的机器都用同一个 GUID，设备序列号要另外读取。
static Guid smbios_id = {0x03583ff6, 0xcb36, 0x4940,
                         {0x94,0x7e,0xb9,0xb3,0x9f,0x4a,0xfa,0xf7}};

// struct 把多个成员按声明的顺序组织在一起。
// 先给 struct Smbios 起一个简短的类型名 Smbios，下面就能用 Smbios *
// 表示“指向这个结构体的指针”。指针是一个保存内存地址的变量。
typedef struct Smbios Smbios;
struct Smbios {
    // 固件已经排好了这张函数表。前面有三个本程序不用的函数指针。
    // 在 x64 上每个指针占 8 字节，所以 GetNext 位于偏移 24 字节处。
    // 必须给前三项留位置，否则调用时就会从错误的位置取函数地址。
    void *unused[3];

    // 看这条声明时，先找中间的名字 GetNext，再向两边读：
    //   (*GetNext)   这个成员保存一个函数的地址。
    //   Status       调用后返回的状态码，本程序只接受 0（成功）。
    //   后面括号里   是这个函数需要的五种参数类型。
    // 单个 * 表示指针，两个 ** 表示“指向指针的指针”。
    // 为什么会有两个星号？下面调用 GetNext 时会用 &record 举例。
    Status (*GetNext)(Smbios *, unsigned short *, unsigned char *,
                      unsigned char **, void **);
};

/*
 * 从固件读取系统序列号。
 *   boot    调用者传来的启动服务表地址，用它查找 SMBIOS 协议。
 *   serial  调用者提供的存储空间。这里写入的字符，entry 能直接看到。
 *   返回值  1 表示读到了完整有效的字符串，0 表示失败。
 *
 * 注意两种约定恰好相反：固件函数返回 0 表示成功，本函数返回 1 表示成功。
 * 形参里的 serial[64] 会按指针传递，C 不会自动检查空间大小。
 * 真正分配 64 个元素的是 entry 里的 wchar_t serial[64]。
 */
static int read_serial(BootServices *boot, wchar_t serial[64])
{
    // 第一步，向固件要一张 SMBIOS 函数表。
    // void * 可以保存不同类型的数据地址。NULL 表示目前还没有有效地址。
    void *protocol = NULL;

    // boot->LocateProtocol 表示通过 boot 指针找到表里的 LocateProtocol。
    // & 是取地址。三个参数依次是：
    //   &smbios_id  要找哪种协议。
    //   NULL        这里不使用注册信息。
    //   &protocol   把变量 protocol 自己的地址交给固件，让固件填入结果。
    // || 表示“或者”，! 表示“取反”。调用返回非零，或者返回的指针为空，
    // 任一情况都立即退出 read_serial，把失败结果 0 交给 entry。
    if (boot->LocateProtocol(&smbios_id, NULL, &protocol) || !protocol)
        return 0;

    // 第二步，在 SMBIOS（固件提供的硬件信息表）里找系统信息记录。
    // 告诉编译器按上面定义的 Smbios 布局来理解这个地址。
    Smbios *bios = protocol;

    // handle 是查找记录时使用的编号。0xfffe 是协议约定的特殊起点，
    // 表示从头开始查找。这里只调用一次，所以只取第一条匹配的记录。
    unsigned short handle = 0xfffe;

    // 这行同时声明了两个变量。type 是一个字节，record 是一个指针。
    // Type 1 表示系统信息，里面有整台机器的序列号。
    unsigned char type = 1, *record = NULL;

    // 五个参数依次为协议本身、记录编号的地址、类型的地址、
    // 接收记录地址的变量的位置，以及不需要的额外输出（传 NULL）。
    //
    // record 保存“记录在哪里”，&record 表示“record 变量在哪里”。
    // 固件要修改 record 的值，所以这里传 &record，对应声明中的
    // unsigned char **。成功后，record 指向记录的第一个字节。
    //
    // C 从左往右检查 || 的各项，遇到真就停止，称为“短路求值”。
    // 因此，如果 record 为空，就不会继续去读 record[1]。
    // record[1] 是固定部分的字节数。要读下标 7，至少得有 8 个字节。
    // record[7] 为 0 表示没有提供序列号字符串。
    if (bios->GetNext(bios, &handle, &type, &record, NULL) ||
        !record || record[1] < 8 || !record[7])
        return 0;

    /*
     * 第三步，从记录末尾的字符串列表里找出序列号。
     *
     * 关键点：record[7] 存的是“第几个字符串”，而非序列号的首字符。
     * 假设拿到这样一条记录（为方便阅读，省略了无关字段）：
     *
     *   固定部分                                   紧跟其后的字符串列表
     *   [0]   [1]   [2] ... [7] ... [26]          Acme\0ModelX\0GAMMA-001\0\0
     *    1     27            3                     ^     ^       ^
     *   类型   长度          序列号是第 3 项        第1项 第2项   第3项
     *
     * C 数组下标从 0 开始，SMBIOS 字符串编号从 1 开始。
     * 上例中 record + 27 就是第一个字符串 Acme 的地址。
     * 每个 \0 占一个字节，最后连续两个零表示整个列表结束。
     */
    const unsigned char *p = record + record[1];

    // p 指向当前字节，*p 读取该字节。p 可以往前移动，const 表示
    // 不通过 p 修改固件提供的数据。unsigned 表示无符号整数。
    // remaining 限制跳过和读取字符串时总共可扫描的字节数，沿用原程序。
    // 4095 是程序设定的上限，并非固件告知的实际长度。这里仍依赖
    // 固件返回格式正确、可访问的记录。
    unsigned index = record[7], remaining = 4095;

    // index 等于 3 时要跳过两项。每跳过一项，index 就减 1。
    // index 变成 1 时，p 正好指向要读取的字符串。
    while (index > 1) {
        // 已经用完扫描额度，或列表提前结束，都说明找不到目标项。
        if (!remaining || !*p) return 0;

        // && 表示“并且”。只要还有额度，并且当前字节不是结束符，
        // 就让 p 前进一个字节（++p），同时让剩余额度减一（--remaining）。
        while (remaining && *p) { ++p; --remaining; }
        if (!remaining) return 0;

        // 内层循环停在 \0 上，还得再走一步，才能到下一项的开头。
        ++p;
        --remaining;
        --index;
    }

    // 第四步，把找到的单字节文本逐个复制到宽字符数组。
    // for 的三段依次是：开始时令 i=0、每轮开始前检查条件、
    // 每轮结束后把 i 加一并把 remaining 减一。
    for (unsigned i = 0; i < 64 && remaining; ++i, --remaining) {
        // *p++ 等价于先做 c = *p，再做 p++。移动的是指针。
        unsigned char c = *p++;
        serial[i] = c;

        // 结束符已经写入 serial。若第一个字节就是 0，字符串为空，
        // i != 0 的结果为 0（失败）。否则结果为 1（成功）。
        if (!c) return i != 0;

        // 本实验只接受可打印的 ASCII 字符，从空格到 ~。
        if (c < 32 || c > 126) return 0;
    }
    // 没能在限制内读到结束符。数组共 64 个位置，最后至少要留一个
    // 给 \0，所以最多接受 63 个可见或空格字符。失败时调用者不会打印它。
    return 0;
}

// 【从这里开始读】固件调用 entry 时会传入两个参数。
// image 是当前 EFI 程序的句柄（固件用来指代它的标识），本实验没用到。
// system 指向 UEFI 系统表，我们从中取得屏幕输出接口和启动服务。
// 本程序一直停留在 hold()，没有返回固件的执行路径。
void entry(void *image, SystemTable *system)
{
    // 第一步，准备屏幕和存放序列号的空间。
    // system->ConOut 读作“取出 system 指向的系统表中的 ConOut 成员”。
    Console *out = system->ConOut;
    wchar_t serial[64];

    // 第二步，清屏并显示固定文字。函数名左侧的 out-> 用于找到函数，
    // 括号里的第一个 out 则告诉函数要操作哪个控制台。
    // \r 让光标回到行首，\n 让光标下移一行。连用两组可以空一行。
    out->ClearScreen(out);
    out->OutputString(out, L"LAB 03  /  GAMMA.EFI  /  SMBIOS TYPE 1\r\n\r\nAuthorized serial : ");
    out->OutputString(out, expected);
    out->OutputString(out, L"\r\nDetected serial   : ");

    // 第三步，读取本机序列号。现在可以跳回上面的 read_serial 看细节。
    // 如果读取失败，返回 0，前面的 ! 把 0 变成真，于是进入花括号。
    if (!read_serial(system->BootServices, serial)) {
        out->OutputString(out, L"<unavailable or invalid>\r\nDENY - SERIAL UNAVAILABLE\r\n");
        // hold 在 uefi.h 中定义，会一直循环等待。程序不会再往下执行。
        hold();
    }

    // 能走到这里就说明读取成功，可以放心把 serial 作为字符串显示。
    out->OutputString(out, serial);

    // 第四步，从下标 0 开始逐个比较。直接写 expected == serial
    // 比较的是两个数组起始地址，无法判断两段文字内容是否相同。
    unsigned i = 0;
    // 当允许值还没结束，并且两个字符相同，就继续看下一位。
    while (expected[i] && expected[i] == serial[i]) ++i;

    // 循环停下时，再比较当前这一位。用三个例子跟着走一遍：
    //   GAMMA-001   前 9 个字符都一样，i=9 时两边都是 \0，允许。
    //   DELTA-001   i=0 时 'G' 和 'D' 就不同，拒绝。
    //   GAMMA-001X  i=9 时左边是 \0，右边是 'X'，也拒绝。
    // 这里区分大小写，要求长度和每个字符都一致。
    if (expected[i] == serial[i])
        out->OutputString(out, L"\r\nALLOW - SERIAL MATCH\r\nNext stage: test marker only.\r\n");
    else
        out->OutputString(out, L"\r\nDENY - SERIAL MISMATCH\r\nStopped before next stage.\r\n");

    // 两条分支最后都会执行这一行，保留屏幕结果供观察。
    hold();
}
