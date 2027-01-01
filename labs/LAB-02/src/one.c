#include "uefi.h"

Status entry(void *image, SystemTable *system)
{
    Console *out = system->ConOut;
    out->OutputString(out, L"\r\n*** HTTP LAB / CLIENT ONE / EFI RUNNING ***\r\n");
    hold();
}
