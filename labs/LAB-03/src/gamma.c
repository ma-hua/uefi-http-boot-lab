#include "uefi.h"

// 允许的序列号在编译时写入 EFI，实际序列号在启动时从本机读取。
static const wchar_t expected[] = L"GAMMA-001";

static Guid smbios_id = {0x03583ff6, 0xcb36, 0x4940,
                         {0x94,0x7e,0xb9,0xb3,0x9f,0x4a,0xfa,0xf7}};

typedef struct Smbios Smbios;
struct Smbios {
    // 保留 EFI_SMBIOS_PROTOCOL 的前三个函数指针位置，确保 GetNext 的偏移正确。
    void *unused[3];
    Status (*GetNext)(Smbios *, unsigned short *, unsigned char *,
                      unsigned char **, void **);
};

static int read_serial(BootServices *boot, wchar_t serial[64])
{
    void *protocol = NULL;

    if (boot->LocateProtocol(&smbios_id, NULL, &protocol) || !protocol)
        return 0;

    Smbios *bios = protocol;

    // 从起始句柄 0xfffe 查找第一条系统信息记录（Type 1）。
    unsigned short handle = 0xfffe;
    unsigned char type = 1, *record = NULL;

    // record[1] 是固定部分的长度。偏移 7 存放序列号的字符串编号，0 表示未提供。
    if (bios->GetNext(bios, &handle, &type, &record, NULL) ||
        !record || record[1] < 8 || !record[7])
        return 0;

    // 字符串表紧随固定部分，编号从 1 开始，每项以 \0 结束。
    const unsigned char *p = record + record[1];

    // 4095 只限制扫描字节数，无法保证记录在此范围内都可读。
    unsigned index = record[7], remaining = 4095;

    while (index > 1) {
        if (!remaining || !*p) return 0;
        while (remaining && *p) { ++p; --remaining; }
        if (!remaining) return 0;
        ++p;
        --remaining;
        --index;
    }

    // 仅接受 1 到 63 个可打印 ASCII 字符，转为 UEFI 宽字符串。
    for (unsigned i = 0; i < 64 && remaining; ++i, --remaining) {
        unsigned char c = *p++;
        serial[i] = c;
        if (!c) return i != 0;
        if (c < 32 || c > 126) return 0;
    }
    return 0;
}

void entry(void *image, SystemTable *system)
{
    Console *out = system->ConOut;
    wchar_t serial[64];

    out->ClearScreen(out);
    out->OutputString(out, L"LAB 03  /  GAMMA.EFI  /  SMBIOS TYPE 1\r\n\r\nAuthorized serial : ");
    out->OutputString(out, expected);
    out->OutputString(out, L"\r\nDetected serial   : ");

    if (!read_serial(system->BootServices, serial)) {
        out->OutputString(out, L"<unavailable or invalid>\r\nDENY - SERIAL UNAVAILABLE\r\n");
        hold();
    }

    out->OutputString(out, serial);

    // 逐字符比较，要求两个字符串在同一位置结束。
    unsigned i = 0;
    while (expected[i] && expected[i] == serial[i]) ++i;

    if (expected[i] == serial[i])
        out->OutputString(out, L"\r\nALLOW - SERIAL MATCH\r\nNext stage: test marker only.\r\n");
    else
        out->OutputString(out, L"\r\nDENY - SERIAL MISMATCH\r\nStopped before next stage.\r\n");

    // ALLOW 也只显示测试结果，不启动下一阶段。
    hold();
}
