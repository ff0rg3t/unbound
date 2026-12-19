#include "UBMachO.h"
#include <stdbool.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

// The wire format is parsed with unaligned reads. Mach-O slices are little
// endian arm64. Universal headers use network order, including FAT_MAGIC_64.
static uint32_t word(const unsigned char *p) {
    uint32_t n;
    memcpy(&n, p, 4);
    return n;
}
static void put(unsigned char *p, uint32_t n) { memcpy(p, &n, 4); }
static uint32_t be32(const unsigned char *p) { return __builtin_bswap32(word(p)); }
static uint64_t be64(const unsigned char *p) { return (uint64_t)be32(p) << 32 | be32(p+4); }
static uint64_t le64(const unsigned char *p) { return (uint64_t)word(p+4) << 32 | word(p); }

enum {
    Arm64 = 0x0100000c, HeaderSize = 32, MaxHeader = 1024 * 1024,
    Segment64 = 0x19, LoadDylib = 0xc, Signature = 0x1d,
    Encryption = 0x21, Encryption64 = 0x2c
};
static const char library[] = "@executable_path/Frameworks/Unbound.dylib";
static const char malformed[] = "Invalid Mach-O load commands.";
static const char unsupported[] = "Use an IPA containing only arm64 iOS executable slices.";
static const char io[] = "Cannot read or write the temporary executable. Check free space.";

static const char *edit(unsigned char *bytes, size_t available, uint64_t length, size_t *written) {
    if (available < HeaderSize || word(bytes) != 0xfeedfacf ||
        word(bytes+4) != Arm64 || word(bytes+12) != 2) return unsupported;
    uint32_t count = word(bytes+16), size = word(bytes+20);
    if (size > available - HeaderSize || count > size / 8) return malformed;
    size_t cursor = HeaderSize, end = cursor + size, signature = 0;
    uint64_t first = length;
    bool text = false;
    for (uint32_t i = 0; i < count; ++i) {
        if (end - cursor < 8) return malformed;
        unsigned char *cmd = bytes + cursor;
        uint32_t type = word(cmd), n = word(cmd+4);
        if (n < 8 || n % 8 || n > end - cursor) return malformed;
        if (type == Encryption || type == Encryption64) {
            if (n < 24) return malformed;
            if (word(cmd+16)) return "This executable is encrypted. Select a decrypted IPA.";
        } else if (type == Segment64) {
            if (n < 72 || word(cmd+64) != (n - 72) / 80 || (n - 72) % 80) return malformed;
            uint64_t start = le64(cmd+40), span = le64(cmd+48);
            if (start > length || span > length - start) return malformed;
            if (start && span && start < first) first = start;
            bool headerSegment = !start && span >= end && !memcmp(cmd+8, "__TEXT\0", 7);
            for (size_t j = 72; j < n; j += 80) {
                unsigned char *section = cmd+j;
                uint32_t kind = word(section+64) & 255, offset = word(section+48);
                uint64_t bytesInSection = le64(section+40);
                if (kind == 1 || kind == 12 || kind == 18 || !bytesInSection) continue;
                if (offset < end || offset < start || offset > start+span ||
                    bytesInSection > start+span-offset) return malformed;
                if (offset < first) first = offset;
                if (headerSegment) text = true;
            }
        } else if (type == Signature) {
            if (n != 16 || signature || word(cmd+8) < end ||
                (uint64_t)word(cmd+8) + word(cmd+12) > length) return malformed;
            signature = cursor;
        } else if (type == LoadDylib || type == 0x80000018 || type == 0x8000001f ||
                   type == 0x80000023 || type == 0x20) {
            if (n < 24) return malformed;
            uint32_t offset = word(cmd+8);
            if (offset < 24 || offset >= n || !memchr(cmd+offset, 0, n-offset)) return malformed;
            const char *name = (const char *)cmd+offset;
            const char *base = strrchr(name, '/');
            if (!strcmp(base ? base+1 : name, "Unbound.dylib")) return "Unbound is already linked.";
        }
        cursor += n;
    }
    if (cursor != end || !text) return malformed;
    // Keep every section and FAT offset intact. Unreferenced old signature
    // bytes stay in __LINKEDIT until the external signing tool rewrites it.
    size_t commandSize = (24 + sizeof(library) + 7) & ~(size_t)7;
    size_t next = end - (signature ? 16 : 0);
    if (next+commandSize > first || next+commandSize > available)
        return "Insufficient Mach-O header padding.";
    for (size_t j = end; j < next+commandSize; ++j)
        if (bytes[j]) return "Mach-O header padding contains data.";
    if (signature) memmove(bytes+signature, bytes+signature+16, end-signature-16);
    unsigned char *cmd = bytes+next;
    memset(cmd, 0, commandSize);
    put(cmd, LoadDylib);
    put(cmd+4, (uint32_t)commandSize);
    put(cmd+8, 24);
    memcpy(cmd+24, library, sizeof library);
    *written = next+commandSize;
    put(bytes+16, count + (signature ? 0 : 1));
    put(bytes+20, (uint32_t)(*written - HeaderSize));
    return NULL;
}

const char *UBInsertLibrary(FILE *scratch) {
    if (fseeko(scratch, 0, SEEK_END)) return io;
    off_t length = ftello(scratch);
    unsigned char table[8 + 16 * 32];
    if (length < 8 || fseeko(scratch, 0, SEEK_SET) || fread(table, 1, 8, scratch) != 8) return io;
    uint64_t start[16] = {0}, size[16] = {(uint64_t)length};
    uint32_t count = 1, magic = be32(table);
    if (magic == 0xcafebabe || magic == 0xcafebabf) {
        size_t stride = magic == 0xcafebabe ? 20 : 32;
        count = be32(table+4);
        if (!count || count > 16 || fread(table+8, stride, count, scratch) != count) return malformed;
        for (uint32_t i = 0; i < count; ++i) {
            unsigned char *arch = table+8+i*stride;
            if (be32(arch) != Arm64) return unsupported;
            start[i] = stride == 20 ? be32(arch+8) : be64(arch+8);
            size[i] = stride == 20 ? be32(arch+12) : be64(arch+16);
            if (start[i] < 8 + stride*count || start[i] > (uint64_t)length ||
                size[i] > (uint64_t)length-start[i]) return malformed;
            for (unsigned j = 0; j < i; ++j)
                if (start[i] < start[j]+size[j] && start[j] < start[i]+size[i]) return malformed;
        }
    }
    unsigned char *header = malloc(MaxHeader);
    if (!header) return io;
    const char *error = NULL;
    for (uint32_t i = 0; i < count; ++i) {
        size_t used = size[i] < MaxHeader ? (size_t)size[i] : MaxHeader, written = 0;
        if (fseeko(scratch, start[i], SEEK_SET) || fread(header, 1, used, scratch) != used) {
            error = io;
            break;
        }
        error = edit(header, used, size[i], &written);
        if (error) break;
        if (fseeko(scratch, start[i], SEEK_SET) || fwrite(header, 1, written, scratch) != written) {
            error = io;
            break;
        }
    }
    free(header);
    if (fflush(scratch)) return io;
    return error;
}
