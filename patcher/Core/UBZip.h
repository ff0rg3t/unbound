#pragma once
#include "minizip/unzip.h"
#include "minizip/zip.h"
#include <stdbool.h>

// Read one ZIP entry, checking its length and CRC, or read a regular file.
// At most one input and one output are active. A null output discards data.
typedef struct {
    unzFile archive;
    FILE *file;
    size_t length;
} UBInput;

typedef struct {
    zipFile archive;
    const char *path;
    unsigned mode;
    unsigned date;
    FILE *file;
    unsigned char *buffer;
} UBOutput;

typedef bool (*UBAdvance)(void *context, size_t count);
bool UBTransfer(UBInput src, UBOutput dst, UBAdvance advance, void *context);
bool UBWriteData(UBOutput dst, const void *bytes, unsigned size);
