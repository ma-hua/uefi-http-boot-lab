#include "uefi.h"

Status entry(void *image, SystemTable *system)
{
    Console *out = system->ConOut;
    out->OutputString(out, L"\r\n*** LAB-02 / HTTP / EFI RUNNING ***\r\n");
    hold();
}
