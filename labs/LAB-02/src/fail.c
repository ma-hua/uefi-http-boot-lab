#include "uefi.h"

#define EFI_UNSUPPORTED (0x8000000000000000ULL | 3ULL)

Status entry(void *image, SystemTable *system)
{
    Console *out = system->ConOut;
    out->OutputString(out, L"\r\n*** HTTP LAB / INTENTIONAL BOOT FAILURE ***\r\n");
    return EFI_UNSUPPORTED;
}
