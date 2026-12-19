#pragma once
#include <stdio.h>

// Operates on a private scratch file. Discard the file on failure.
// Returns NULL on success, otherwise a static diagnostic.
const char *UBInsertLibrary(FILE *scratch);
