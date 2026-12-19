#import "UBPatcher.h"
#import "UBMachO.h"
#import "UBZip.h"
#import <sys/stat.h>

static NSString *const archiveError = @"The IPA is damaged, unsupported, or could not be written. Check free space.";
static const size_t maxPlist = 4 * 1024 * 1024;
static const size_t maxEntry = 2ULL << 30;

static BOOL fail(NSError *__strong *error, NSString *message) {
    if (error) *error = [NSError errorWithDomain:@"dev.unbound.patcher" code:1
                                       userInfo:@{NSLocalizedDescriptionKey:message}];
    return NO;
}

static BOOL safePath(NSString *path) {
    if (!path.length || [path containsString:@"\\"] || [path containsString:@":"] ||
        [path rangeOfCharacterFromSet:NSCharacterSet.controlCharacterSet].location != NSNotFound) return NO;
    if ([path hasSuffix:@"/"]) path = [path substringToIndex:path.length-1];
    NSArray *parts = [path componentsSeparatedByString:@"/"];
    return parts.count <= 64 && ![parts containsObject:@""] &&
           ![parts containsObject:@"."] && ![parts containsObject:@".."];
}

static NSString *entryName(unzFile archive, unz_file_info64 *info) {
    char name[2048];
    if (unzGetCurrentFileInfo64(archive, info, name, sizeof name, NULL, 0, NULL, 0) != UNZ_OK ||
        info->size_filename >= sizeof name || memchr(name, 0, info->size_filename) ||
        info->uncompressed_size > maxEntry || (info->flag & 1) ||
        (info->compression_method && info->compression_method != Z_DEFLATED)) return nil;
    NSString *path = [[NSString alloc] initWithBytes:name length:info->size_filename encoding:NSUTF8StringEncoding];
    BOOL directory = [path hasSuffix:@"/"];
    unsigned type = (info->external_fa >> 16) & S_IFMT;
    if ((type && type != (directory ? S_IFDIR : S_IFREG)) ||
        (directory && info->uncompressed_size) || !safePath(path)) return nil;
    return path;
}

static NSMutableDictionary *readPlist(unzFile archive, size_t length) {
    if (!length || length > maxPlist) return nil;
    NSMutableData *data = [NSMutableData dataWithLength:length];
    if (!UBTransfer((UBInput){.archive=archive, .length=length},
                    (UBOutput){.buffer=data.mutableBytes}, NULL, NULL)) return nil;
    id plist = [NSPropertyListSerialization propertyListWithData:data
        options:NSPropertyListMutableContainers format:NULL error:NULL];
    return [plist isKindOfClass:NSMutableDictionary.class] ? plist : nil;
}

typedef struct {
    __unsafe_unretained NSProgress *progress;
    uint64_t completed;
    uint64_t total;
} UBStatus;

static bool advance(void *context, size_t bytes) {
    UBStatus *status = context;
    status->completed += bytes;
    int64_t units = 40 + 930 * status->completed / MAX(status->total, 1ULL);
    if (status->progress.completedUnitCount != units) status->progress.completedUnitCount = units;
    return !status->progress.cancelled;
}

@interface UBArchive : NSObject {
    unzFile _source;
    zipFile _target;
    NSProgress *_progress;
    UBStatus _status;
    NSString *_app;
    NSString *_executable;
    NSString *_frameworks;
    NSUInteger _entries;
    NSURL *_scratch;
}
- (BOOL)rewrite:(NSURL *)input destination:(NSURL *)destination
       progress:(NSProgress *)progress error:(NSError *__strong *)error;
@end

@implementation UBArchive

- (BOOL)inspect:(NSError *__strong *)error {
    _progress.localizedDescription = @"Checking the IPA";
    unz_global_info64 global;
    if (unzGetGlobalInfo64(_source, &global) != UNZ_OK || !global.number_entry ||
        global.number_entry > 120000 || unzGoToFirstFile(_source) != UNZ_OK) return fail(error, archiveError);
    _entries = global.number_entry;
    NSMutableSet *paths = [NSMutableSet set];
    NSMutableSet *files = [NSMutableSet set];
    uint64_t nameBytes = 0;
    for (NSUInteger i = 0; i < _entries; ++i) @autoreleasepool {
        if (_progress.cancelled) return NO;
        if (i && unzGoToNextFile(_source) != UNZ_OK) return fail(error, archiveError);
        unz_file_info64 info;
        NSString *path = entryName(_source, &info);
        if (!path || (nameBytes += info.size_filename) > 24 * 1024 * 1024 ||
            (_status.total += info.uncompressed_size) > (6ULL << 30))
            return fail(error, @"Unsafe path, unsupported ZIP entry, or oversized IPA.");
        NSString *key = path.lowercaseString.precomposedStringWithCanonicalMapping;
        BOOL directory = [key hasSuffix:@"/"];
        if (directory) key = [key substringToIndex:key.length-1];
        if ([paths containsObject:key]) return fail(error, @"Duplicate paths in the IPA.");
        [paths addObject:key];
        if (!directory) [files addObject:key];
        NSArray<NSString *> *parts = path.pathComponents;
        if (parts.count >= 2 && [parts[0] isEqual:@"Payload"] && [parts[1] hasSuffix:@".app"]) {
            NSString *app = [@"Payload" stringByAppendingPathComponent:parts[1]];
            if (_app && ![_app isEqual:app]) return fail(error, @"The IPA contains multiple apps.");
            _app = app;
            if (parts.count == 3 && [parts[2] isEqual:@"Info.plist"]) {
                NSDictionary *plist = readPlist(_source, info.uncompressed_size);
                NSString *identifier = plist[@"CFBundleIdentifier"];
                NSString *name = plist[@"CFBundleExecutable"];
                if (![@[@"com.zhiliaoapp.musically", @"com.ss.iphone.ugc.Ame"] containsObject:identifier] ||
                    ![name isKindOfClass:NSString.class] || !safePath(name) || [name containsString:@"/"])
                    return fail(error, @"Select an original TikTok IPA with a valid Info.plist.");
                _executable = [app stringByAppendingPathComponent:name];
            }
        }
        if (!(i % 128)) _progress.completedUnitCount = 40 * i / _entries;
    }
    if (!_executable || ![files containsObject:_executable.lowercaseString.precomposedStringWithCanonicalMapping])
        return fail(error, @"The TikTok executable is missing.");
    _frameworks = [_app stringByAppendingPathComponent:@"Frameworks"];
    NSString *folder = _frameworks.lowercaseString.precomposedStringWithCanonicalMapping;
    NSString *library = [folder stringByAppendingPathComponent:@"unbound.dylib"];
    NSString *resources = [folder stringByAppendingPathComponent:@"infinitok.bundle"];
    NSString *prefix = [resources stringByAppendingString:@"/"];
    if ([files containsObject:folder] || [paths containsObject:library] || [paths containsObject:resources])
        return fail(error, @"The IPA already contains Unbound or an incompatible Frameworks folder.");
    for (NSString *key in paths) @autoreleasepool {
        if (_progress.cancelled) return NO;
        if ([key hasPrefix:prefix] || [key hasPrefix:[library stringByAppendingString:@"/"]])
            return fail(error, @"The IPA already contains Unbound resources.");
        NSString *parent = key.stringByDeletingLastPathComponent;
        while (parent.length) {
            if ([files containsObject:parent]) return fail(error, @"Conflicting file paths in the IPA.");
            parent = parent.stringByDeletingLastPathComponent;
        }
    }
    return YES;
}

- (BOOL)patchExecutable:(UBInput)src output:(UBOutput)dst error:(NSError *__strong *)error {
    _progress.localizedDescription = @"Adding Unbound to TikTok";
    FILE *file = fopen(_scratch.fileSystemRepresentation, "w+b");
    if (!file) return fail(error, archiveError);
    // Count the read and rewrite separately for accurate large-file progress.
    BOOL ok = UBTransfer(src, (UBOutput){.file=file}, advance, &_status);
    const char *reason = ok ? UBInsertLibrary(file) : NULL;
    if (ok && !reason) {
        dst.mode = S_IFREG | 0755;
        ok = !fseeko(file, 0, SEEK_SET) &&
             UBTransfer((UBInput){.file=file, .length=src.length}, dst, advance, &_status);
    }
    if (fclose(file)) ok = NO;
    [NSFileManager.defaultManager removeItemAtURL:_scratch error:NULL];
    _progress.localizedDescription = @"Writing the IPA";
    if (reason) return fail(error, [NSString stringWithUTF8String:reason]);
    return ok || fail(error, archiveError);
}

- (BOOL)copyEntries:(NSError *__strong *)error {
    if (unzLocateFile(_source, _executable.UTF8String, 1) != UNZ_OK)
        return fail(error, @"Missing TikTok executable.");
    unz_file_info64 main;
    if (!entryName(_source, &main)) return fail(error, archiveError);
    _status.total += main.uncompressed_size;
    UBOutput executable = {.archive=_target, .path=_executable.UTF8String, .date=(unsigned)main.dosDate};
    if (![self patchExecutable:(UBInput){.archive=_source, .length=main.uncompressed_size}
                        output:executable error:error]) return NO;
    NSString *plist = [_app stringByAppendingPathComponent:@"Info.plist"];
    NSString *signature = [_app stringByAppendingPathComponent:@"_CodeSignature"];
    NSString *profile = [_app stringByAppendingPathComponent:@"embedded.mobileprovision"];
    if (unzGoToFirstFile(_source) != UNZ_OK) return fail(error, archiveError);
    for (NSUInteger i = 0; i < _entries; ++i) @autoreleasepool {
        if (_progress.cancelled) return NO;
        if (i && unzGoToNextFile(_source) != UNZ_OK) return fail(error, archiveError);
        unz_file_info64 info;
        NSString *path = entryName(_source, &info);
        if (!path) return fail(error, archiveError);
        if ([path isEqual:_executable]) continue;
        BOOL directory = [path hasSuffix:@"/"];
        unsigned mode = directory ? (S_IFDIR | 0755) :
            (S_IFREG | (((info.external_fa >> 16) & 0111) ? 0755 : 0644));
        UBOutput dst = {.archive=_target, .path=path.UTF8String, .mode=mode, .date=(unsigned)info.dosDate};
        UBInput src = {.archive=_source, .length=info.uncompressed_size};
        NSString *parent = path.stringByDeletingLastPathComponent;
        BOOL localized = [path.lastPathComponent isEqual:@"InfoPlist.strings"] &&
            [parent hasSuffix:@".lproj"] && [parent.stringByDeletingLastPathComponent isEqual:_app];
        if ([path isEqual:plist] || localized) {
            NSMutableDictionary *data = readPlist(_source, src.length);
            if (!data) return fail(error, @"Invalid app metadata or localized InfoPlist.strings.");
            data[@"CFBundleDisplayName"] = @"Unbound";
            NSData *binary = [NSPropertyListSerialization dataWithPropertyList:data
                format:NSPropertyListBinaryFormat_v1_0 options:0 error:NULL];
            if (!binary) return fail(error, @"Cannot update the app metadata.");
            if (!UBWriteData(dst, binary.bytes, (unsigned)binary.length)) return fail(error, archiveError);
            advance(&_status, src.length);
            continue;
        }
        if ([path hasPrefix:[signature stringByAppendingString:@"/"]] || [path isEqual:profile])
            dst = (UBOutput){0};
        if (!UBTransfer(src, dst, advance, &_status)) return fail(error, archiveError);
    }
    return YES;
}

- (BOOL)addFile:(NSURL *)file name:(NSString *)name executable:(BOOL)executable error:(NSError *__strong *)error {
    struct stat attr;
    if (lstat(file.fileSystemRepresentation, &attr) || !S_ISREG(attr.st_mode) ||
        attr.st_size < 0 || attr.st_size > 64 * 1024 * 1024 || !safePath(name))
        return fail(error, @"Invalid Unbound resource.");
    FILE *source = fopen(file.fileSystemRepresentation, "rb");
    if (!source) return fail(error, @"Cannot read the Unbound resources.");
    NSString *path = [_frameworks stringByAppendingPathComponent:name];
    UBOutput dst = {.archive=_target, .path=path.UTF8String, .mode=S_IFREG | (executable ? 0755u : 0644u)};
    BOOL ok = UBTransfer((UBInput){.file=source, .length=(size_t)attr.st_size}, dst, NULL, NULL);
    fclose(source);
    return ok || fail(error, archiveError);
}

- (BOOL)addResources:(NSError *__strong *)error {
    _progress.localizedDescription = @"Adding Unbound resources";
    NSURL *bundle = NSBundle.mainBundle.resourceURL;
    NSURL *dylib = [bundle URLByAppendingPathComponent:@"Unbound.dylib"];
    if (![self addFile:dylib name:@"Unbound.dylib" executable:YES error:error]) return NO;
    NSURL *resources = [bundle URLByAppendingPathComponent:@"Infinitok.bundle"];
    NSFileManager *manager = NSFileManager.defaultManager;
    if (![manager fileExistsAtPath:resources.path]) return YES;
    NSArray *paths = [manager subpathsOfDirectoryAtPath:resources.path error:NULL];
    if (!paths) return fail(error, @"Cannot list the Unbound resources.");
    for (NSString *path in paths) {
        if (_progress.cancelled) return NO;
        NSURL *file = [resources URLByAppendingPathComponent:path];
        BOOL directory = NO;
        if (![manager fileExistsAtPath:file.path isDirectory:&directory]) return fail(error, archiveError);
        if (directory) continue;
        NSString *name = [@"Infinitok.bundle" stringByAppendingPathComponent:path];
        if (![self addFile:file name:name executable:NO error:error]) return NO;
    }
    return YES;
}

- (BOOL)rewrite:(NSURL *)input destination:(NSURL *)destination
       progress:(NSProgress *)progress error:(NSError *__strong *)error {
    _progress = progress;
    _status.progress = progress;
    _scratch = [destination.URLByDeletingLastPathComponent URLByAppendingPathComponent:@"executable"];
    _source = unzOpen64(input.fileSystemRepresentation);
    if (!_source) return fail(error, @"Cannot open the selected IPA.");
    BOOL ok = [self inspect:error];
    if (ok) {
        _target = zipOpen64(destination.fileSystemRepresentation, APPEND_STATUS_CREATE);
        ok = _target ? [self copyEntries:error] && [self addResources:error] : fail(error, archiveError);
    }
    if (_target && zipClose(_target, NULL) != ZIP_OK && ok) ok = fail(error, archiveError);
    if (unzClose(_source) != UNZ_OK && ok) ok = fail(error, archiveError);
    return ok;
}
@end

@implementation UBPatcher
+ (BOOL)patchIPA:(NSURL *)input toURL:(NSURL *)output
        progress:(NSProgress *)progress error:(NSError **)error {
    NSFileManager *manager = NSFileManager.defaultManager;
    if (!input.isFileURL || !output.isFileURL || [manager fileExistsAtPath:output.path]) {
        NSError *invalid = nil;
        fail(&invalid, @"Choose a new local destination for the IPA.");
        if (error) *error = invalid;
        return NO;
    }
    NSURL *work = [output.URLByDeletingLastPathComponent URLByAppendingPathComponent:NSUUID.UUID.UUIDString];
    if (![manager createDirectoryAtURL:work withIntermediateDirectories:NO attributes:nil error:error]) return NO;
    NSURL *temporary = [work URLByAppendingPathComponent:@"Unbound.ipa"];
    progress.totalUnitCount = 1000;
    NSError *patchError = nil;
    BOOL ok = [[UBArchive new] rewrite:input destination:temporary progress:progress error:&patchError];
    if (!ok && error) *error = patchError;
    if (progress.cancelled) {
        ok = NO;
        if (error) *error = [NSError errorWithDomain:NSCocoaErrorDomain code:NSUserCancelledError userInfo:nil];
    } else if (ok) {
        ok = [manager moveItemAtURL:temporary toURL:output error:error];
    }
    [manager removeItemAtURL:work error:NULL];
    if (ok) progress.completedUnitCount = 1000;
    return ok;
}
@end
