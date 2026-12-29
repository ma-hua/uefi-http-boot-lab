#include <stddef.h>

typedef struct Console Console;
struct Console {
    void *reset;
    unsigned long long (*print)(Console *, const wchar_t *);
};
typedef struct {
    unsigned char unused[64];
    Console *out;
} SystemTable;

void entry(void *image, SystemTable *system)
{
    system->out->print(system->out, L"\r\n*** HTTP LAB / CLIENT ONE / EFI RUNNING ***\r\n");
    for (;;) __builtin_ia32_pause();
}

// Keep a relocation for firmware loading away from the preferred base.
void (*const relocation_anchor)(void *, SystemTable *) = entry;
