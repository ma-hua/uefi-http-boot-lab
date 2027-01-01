#pragma once
#include <stddef.h>

// Minimal x64 UEFI layouts. MinGW uses the Microsoft x64 calling convention.
typedef unsigned long long Status;
typedef struct Console Console;
struct Console {
    void *Reset;
    Status (*OutputString)(Console *, const wchar_t *);
    void *unused[4];
    Status (*ClearScreen)(Console *);
};

typedef struct {
    unsigned int a;
    unsigned short b, c;
    unsigned char d[8];
} Guid;

typedef struct {
    unsigned char unused[320];
    Status (*LocateProtocol)(Guid *, void *, void **);
} BootServices;

typedef struct {
    unsigned char unused[64];
    Console *ConOut;
    void *other[3];
    BootServices *BootServices;
} SystemTable;

_Static_assert(sizeof(wchar_t) == 2 && sizeof(void *) == 8, "UEFI x64 required");
_Static_assert(offsetof(SystemTable, BootServices) == 96, "system table layout");

// Leave the marker visible without returning to the firmware boot menu.
static inline _Noreturn void hold(void)
{
    for (;;) __builtin_ia32_pause();
}

// Keep an absolute pointer so the linker emits a PE relocation directory.
Status entry(void *, SystemTable *);
Status (*const relocation_anchor)(void *, SystemTable *) = entry;
