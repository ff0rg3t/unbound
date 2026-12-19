#include "UBZip.h"
#include "UBMachO.h"
#include <assert.h>
#include <string.h>

// The caller supplies a trusted fixture path inside the zip and a fresh destination.
int main(int argc, char **argv) {
    assert(argc == 4);
    unzFile zip = unzOpen64(argv[1]);
    assert(zip && unzLocateFile(zip, argv[2], 1) == UNZ_OK);
    unz_file_info64 info;
    assert(unzGetCurrentFileInfo64(zip, &info, NULL, 0, NULL, 0, NULL, 0) == UNZ_OK);
    FILE *temporary = tmpfile();
    assert(temporary);
    size_t length = info.uncompressed_size;
    bool ok = UBTransfer((UBInput){.archive=zip, .length=length}, (UBOutput){.file=temporary}, NULL, NULL);
    assert(unzClose(zip) == UNZ_OK);
    const char *reason = ok ? UBInsertLibrary(temporary) : "CRC or length failure";
    if (reason) {
        fprintf(stderr, "%s\n", reason);
        fclose(temporary);
        return 1;
    }
    rewind(temporary);
    zipFile output = zipOpen64(argv[3], APPEND_STATUS_CREATE);
    assert(output);
    UBOutput dst = {.archive=output, .path=argv[2], .mode=0100755};
    assert(UBTransfer((UBInput){.file=temporary, .length=length}, dst, NULL, NULL));
    assert(!fclose(temporary));
    dst.path = "Payload/Sample.app/Info.plist";
    dst.mode = 0100644;
    assert(UBWriteData(dst, "data", 4));
    assert(zipClose(output, NULL) == ZIP_OK);
    return 0;
}
