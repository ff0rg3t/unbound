#include "UBZip.h"
#include <string.h>
#include <sys/stat.h>

static bool begin(UBOutput dst) {
    zip_fileinfo info = {0};
    info.dosDate = dst.date ? dst.date : 0x00210000;
    bool directory = S_ISDIR(dst.mode);
    info.external_fa = (dst.mode << 16) | (directory ? 16 : 0);
    return zipOpenNewFileInZip4_64(dst.archive, dst.path, &info, NULL, 0, NULL, 0,
        NULL, directory ? 0 : Z_DEFLATED, Z_BEST_SPEED, 0, -MAX_WBITS, DEF_MEM_LEVEL,
        Z_DEFAULT_STRATEGY, NULL, 0, (3 << 8) | 20, 1 << 11, 0) == ZIP_OK;
}

bool UBWriteData(UBOutput dst, const void *bytes, unsigned size) {
    if (!begin(dst)) return false;
    bool ok = zipWriteInFileInZip(dst.archive, bytes, size) == ZIP_OK;
    return zipCloseFileInZip(dst.archive) == ZIP_OK && ok;
}

bool UBTransfer(UBInput src, UBOutput dst, UBAdvance advance, void *context) {
    unsigned char buffer[64 * 1024];
    if (src.archive && unzOpenCurrentFile(src.archive) != UNZ_OK) return false;
    bool opened = dst.archive && begin(dst);
    bool ok = !dst.archive || opened;
    size_t done = 0;
    while (ok) {
        int count = src.archive ? unzReadCurrentFile(src.archive, buffer, sizeof buffer)
                                : (int)fread(buffer, 1, sizeof buffer, src.file);
        if (!count) break;
        if (count < 0 || (size_t)count > src.length - done) {
            ok = false;
            break;
        }
        if (dst.archive) ok = zipWriteInFileInZip(dst.archive, buffer, count) == ZIP_OK;
        else if (dst.file) ok = fwrite(buffer, 1, count, dst.file) == (size_t)count;
        else if (dst.buffer) memcpy(dst.buffer+done, buffer, count);
        done += count;
        if (advance && !advance(context, count)) ok = false;
    }
    if (opened && zipCloseFileInZip(dst.archive) != ZIP_OK) ok = false;
    if (src.archive && unzCloseCurrentFile(src.archive) != UNZ_OK) ok = false;
    if (src.file && ferror(src.file)) ok = false;
    return ok && done == src.length;
}
