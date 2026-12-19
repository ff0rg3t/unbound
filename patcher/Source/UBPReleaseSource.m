#import "UBPReleaseSource.h"
#import <CommonCrypto/CommonDigest.h>

static NSString *const UBPFeedURLString = @"https://skytok.site/releases.json";
static NSString *const UBPSourceErrorDomain = @"com.unbound.patcher.source";
static const NSUInteger UBPMaximumFeedSize = 8 * 1024 * 1024;

typedef NS_ENUM(NSInteger, UBPSourceErrorCode) {
    UBPSourceInvalidURL = 1,
    UBPSourceInvalidResponse,
    UBPSourceHTTPError,
    UBPSourceInvalidFeed,
    UBPSourceFeedTooLarge,
    UBPSourceSizeMismatch,
    UBPSourceDigestMismatch,
    UBPSourceInvalidDestination,
    UBPSourceMissingDownload
};

static NSError *UBPSourceError(UBPSourceErrorCode code, NSString *description) {
    return [NSError errorWithDomain:UBPSourceErrorDomain code:code userInfo:@{NSLocalizedDescriptionKey: description}];
}

static NSError *UBPCancellationError(void) {
    return [NSError errorWithDomain:NSURLErrorDomain code:NSURLErrorCancelled userInfo:nil];
}

static BOOL UBPIsHTTPSURL(NSURL *url) {
    return [url.scheme.lowercaseString isEqualToString:@"https"] && url.host.length > 0 && !url.user && !url.password;
}

static NSError *UBPResponseError(NSURLResponse *response) {
    if (![response isKindOfClass:NSHTTPURLResponse.class] || !UBPIsHTTPSURL(response.URL)) {
        return UBPSourceError(UBPSourceInvalidResponse, @"The source returned an invalid HTTPS response.");
    }
    NSInteger status = ((NSHTTPURLResponse *)response).statusCode;
    if (status != 200) {
        return UBPSourceError(UBPSourceHTTPError, [NSString stringWithFormat:@"The source returned HTTP %ld.", (long)status]);
    }
    return nil;
}

@interface UBPRelease ()
- (instancetype)initWithVersion:(NSString *)version fileName:(NSString *)fileName size:(int64_t)size
                         sha256:(NSString *)sha256 downloadURL:(NSURL *)downloadURL;
@end

@implementation UBPRelease

- (instancetype)initWithVersion:(NSString *)version fileName:(NSString *)fileName size:(int64_t)size
                         sha256:(NSString *)sha256 downloadURL:(NSURL *)downloadURL {
    self = [super init];
    if (self) {
        _version = [version copy];
        _fileName = [fileName copy];
        _size = size;
        _sha256 = [sha256 copy];
        _downloadURL = [downloadURL copy];
    }
    return self;
}

@end

static NSString *UBPDigestFromAsset(NSDictionary *asset) {
    NSString *value = asset[@"digest"];
    if (![value isKindOfClass:NSString.class]) return nil;
    value = value.lowercaseString;
    if (![value hasPrefix:@"sha256:"]) return nil;
    NSString *digest = [value substringFromIndex:7];
    NSCharacterSet *invalidCharacters = [[NSCharacterSet characterSetWithCharactersInString:@"0123456789abcdef"] invertedSet];
    if (digest.length != CC_SHA256_DIGEST_LENGTH * 2 || [digest rangeOfCharacterFromSet:invalidCharacters].location != NSNotFound) {
        return nil;
    }
    return digest;
}

static NSArray<UBPRelease *> *UBPParseReleases(NSData *data, NSError **error) {
    id json = [NSJSONSerialization JSONObjectWithData:data options:0 error:error];
    if (!json) return nil;
    if (![json isKindOfClass:NSArray.class]) {
        *error = UBPSourceError(UBPSourceInvalidFeed, @"The source release list has an unexpected format.");
        return nil;
    }

    NSRegularExpression *filePattern = [NSRegularExpression regularExpressionWithPattern:@"^TikTok-([0-9]+(?:\\.[0-9]+)+)\\.ipa$" options:0 error:nil];
    NSMutableDictionary<NSString *, UBPRelease *> *releases = [NSMutableDictionary dictionary];
    for (id releaseValue in json) {
        if (![releaseValue isKindOfClass:NSDictionary.class]) continue;
        NSDictionary *release = releaseValue;
        if (![release[@"draft"] isEqual:@NO] || ![release[@"prerelease"] isEqual:@NO]) continue;
        if (![release[@"assets"] isKindOfClass:NSArray.class]) continue;
        for (id assetValue in release[@"assets"]) {
            if (![assetValue isKindOfClass:NSDictionary.class]) continue;
            NSDictionary *asset = assetValue;
            NSString *fileName = asset[@"name"];
            if (![fileName isKindOfClass:NSString.class]) continue;
            NSTextCheckingResult *match = [filePattern firstMatchInString:fileName options:0 range:NSMakeRange(0, fileName.length)];
            if (!match || match.range.length != fileName.length) continue;
            NSString *version = [fileName substringWithRange:[match rangeAtIndex:1]];
            if (releases[version]) continue;

            NSNumber *sizeValue = asset[@"size"];
            if (![sizeValue isKindOfClass:NSNumber.class]) continue;
            int64_t size = sizeValue.longLongValue;
            if (size <= 0 || [sizeValue compare:@(size)] != NSOrderedSame) continue;
            NSString *digest = UBPDigestFromAsset(asset);
            if (!digest) continue;
            NSString *urlValue = asset[@"browser_download_url"];
            if (![urlValue isKindOfClass:NSString.class]) continue;
            NSURL *url = [NSURL URLWithString:urlValue];
            if (!UBPIsHTTPSURL(url)) continue;
            releases[version] = [[UBPRelease alloc] initWithVersion:version fileName:fileName size:size sha256:digest downloadURL:url];
        }
    }
    return [releases.allValues sortedArrayUsingComparator:^NSComparisonResult(UBPRelease *left, UBPRelease *right) {
        return [right.version compare:left.version options:NSNumericSearch];
    }];
}

// Every operation owns one ephemeral session and a serial delegate queue. This
// keeps transport state, the temporary file and the completion result together.
@interface UBPSourceRequest : NSObject <NSURLSessionDataDelegate, NSURLSessionDownloadDelegate>

@property (nonatomic, strong) NSProgress *operationProgress;
@property (nonatomic, strong) NSMutableData *feedData;
@property (nonatomic, copy) void (^feedCompletion)(NSArray<UBPRelease *> *, NSError *);
@property (nonatomic, strong) UBPRelease *selectedRelease;
@property (nonatomic, copy) NSURL *destinationURL;
@property (nonatomic, copy) NSURL *stagedURL;
@property (nonatomic, copy) void (^downloadProgress)(double, NSString *);
@property (nonatomic, copy) void (^downloadCompletion)(NSURL *, NSError *);
@property (nonatomic, strong) NSError *operationError;
@property (nonatomic, copy) NSString *progressStatus;

- (void)startWithURL:(NSURL *)url;

@end

@implementation UBPSourceRequest

- (void)startWithURL:(NSURL *)url {
    NSURLSessionConfiguration *configuration = [NSURLSessionConfiguration ephemeralSessionConfiguration];
    configuration.URLCredentialStorage = nil;
    configuration.HTTPCookieStorage = nil;
    configuration.HTTPShouldSetCookies = NO;
    configuration.URLCache = nil;
    configuration.requestCachePolicy = NSURLRequestReloadIgnoringLocalCacheData;
    configuration.timeoutIntervalForRequest = 60;
    configuration.timeoutIntervalForResource = self.selectedRelease ? 60 * 60 : 120;
    NSURLSession *session = [NSURLSession sessionWithConfiguration:configuration delegate:self delegateQueue:nil];
    NSURLSessionTask *task = self.selectedRelease ? [session downloadTaskWithURL:url] : [session dataTaskWithURL:url];
    __weak NSURLSessionTask *weakTask = task;
    self.operationProgress.cancellationHandler = ^{ [weakTask cancel]; };
    if (self.selectedRelease) [self publishProgress:0 status:@"Downloading IPA"];
    [task resume];
}

- (void)publishProgress:(int64_t)units status:(NSString *)status {
    BOOL changedStatus = ![self.progressStatus isEqualToString:status];
    if (units / 10 == self.operationProgress.completedUnitCount / 10 && !changedStatus) return;
    self.progressStatus = status;
    self.operationProgress.completedUnitCount = units;
    self.operationProgress.localizedDescription = status;
    void (^callback)(double, NSString *) = self.downloadProgress;
    if (callback) {
        dispatch_async(dispatch_get_main_queue(), ^{ callback((double)units / 1000, status); });
    }
}

- (void)URLSession:(NSURLSession *)session task:(NSURLSessionTask *)task
    willPerformHTTPRedirection:(NSHTTPURLResponse *)response newRequest:(NSURLRequest *)request
            completionHandler:(void (^)(NSURLRequest *))completionHandler {
    if (UBPIsHTTPSURL(request.URL)) {
        completionHandler(request);
        return;
    }
    self.operationError = UBPSourceError(UBPSourceInvalidURL, @"The source redirected to an invalid download address.");
    completionHandler(nil);
}

- (void)URLSession:(NSURLSession *)session dataTask:(NSURLSessionDataTask *)dataTask
    didReceiveResponse:(NSURLResponse *)response completionHandler:(void (^)(NSURLSessionResponseDisposition))completionHandler {
    self.operationError = self.operationError ?: UBPResponseError(response);
    if (!self.operationError && response.expectedContentLength > (int64_t)UBPMaximumFeedSize) {
        self.operationError = UBPSourceError(UBPSourceFeedTooLarge, @"The source release list is too large.");
    }
    completionHandler(self.operationError ? NSURLSessionResponseCancel : NSURLSessionResponseAllow);
}

- (void)URLSession:(NSURLSession *)session dataTask:(NSURLSessionDataTask *)dataTask didReceiveData:(NSData *)data {
    if (data.length > UBPMaximumFeedSize - self.feedData.length) {
        self.operationError = UBPSourceError(UBPSourceFeedTooLarge, @"The source release list is too large.");
        [dataTask cancel];
        return;
    }
    [self.feedData appendData:data];
}

- (void)URLSession:(NSURLSession *)session downloadTask:(NSURLSessionDownloadTask *)downloadTask
      didWriteData:(int64_t)bytesWritten totalBytesWritten:(int64_t)totalBytesWritten
totalBytesExpectedToWrite:(int64_t)totalBytesExpectedToWrite {
    if (!self.operationError) {
        self.operationError = UBPResponseError(downloadTask.response);
    }
    if (!self.operationError && totalBytesWritten > self.selectedRelease.size) {
        self.operationError = UBPSourceError(UBPSourceSizeMismatch, @"The download exceeds its published size.");
    }
    if (self.operationError) {
        [downloadTask cancel];
        return;
    }
    [self publishProgress:(int64_t)(900.0 * totalBytesWritten / self.selectedRelease.size) status:@"Downloading IPA"];
}

- (NSError *)verifyFile:(NSURL *)fileURL {
    NSError *error = nil;
    NSDictionary *attributes = [[NSFileManager defaultManager] attributesOfItemAtPath:fileURL.path error:&error];
    if (!attributes) return error;
    if (![attributes[NSFileType] isEqual:NSFileTypeRegular] || [attributes[NSFileSize] longLongValue] != self.selectedRelease.size) {
        return UBPSourceError(UBPSourceSizeMismatch, @"The download does not match its published size.");
    }

    [self publishProgress:900 status:@"Verifying SHA-256"];
    NSInputStream *stream = [NSInputStream inputStreamWithURL:fileURL];
    if (!stream) return UBPSourceError(UBPSourceMissingDownload, @"The downloaded file could not be opened.");
    [stream open];
    CC_SHA256_CTX hashContext;
    CC_SHA256_Init(&hashContext);
    uint8_t buffer[64 * 1024];
    int64_t totalBytesRead = 0;
    while (!self.operationProgress.cancelled) {
        NSInteger count = [stream read:buffer maxLength:sizeof(buffer)];
        if (count < 0) {
            error = stream.streamError ?: UBPSourceError(UBPSourceMissingDownload, @"The downloaded file could not be read.");
            break;
        }
        if (count == 0) break;
        CC_SHA256_Update(&hashContext, buffer, (CC_LONG)count);
        totalBytesRead += count;
        if (totalBytesRead > self.selectedRelease.size) {
            error = UBPSourceError(UBPSourceSizeMismatch, @"The download does not match its published size.");
            break;
        }
        [self publishProgress:900 + (int64_t)(90.0 * totalBytesRead / self.selectedRelease.size) status:@"Verifying SHA-256"];
    }
    [stream close];
    if (self.operationProgress.cancelled) return UBPCancellationError();
    if (error) return error;
    if (totalBytesRead != self.selectedRelease.size) {
        return UBPSourceError(UBPSourceSizeMismatch, @"The download does not match its published size.");
    }

    unsigned char hash[CC_SHA256_DIGEST_LENGTH];
    CC_SHA256_Final(hash, &hashContext);
    NSMutableString *digest = [NSMutableString stringWithCapacity:CC_SHA256_DIGEST_LENGTH * 2];
    for (NSUInteger i = 0; i < sizeof(hash); i++) [digest appendFormat:@"%02x", (unsigned int)hash[i]];
    if (![digest isEqualToString:self.selectedRelease.sha256]) {
        return UBPSourceError(UBPSourceDigestMismatch, @"The download failed SHA-256 verification. Please try again.");
    }
    return nil;
}

- (void)URLSession:(NSURLSession *)session downloadTask:(NSURLSessionDownloadTask *)downloadTask
didFinishDownloadingToURL:(NSURL *)location {
    self.operationError = self.operationError ?: UBPResponseError(downloadTask.response);
    if (self.operationError) return;
    if (self.operationProgress.cancelled) {
        self.operationError = UBPCancellationError();
        return;
    }
    self.operationError = [self verifyFile:location];
    if (self.operationError) return;

    // URLSession removes its temporary file on return. Move the verified file
    // to a private staging name and publish only when the task completes.
    NSString *name = [NSString stringWithFormat:@".unbound-%@.partial", NSUUID.UUID.UUIDString];
    NSURL *stage = [self.destinationURL.URLByDeletingLastPathComponent URLByAppendingPathComponent:name isDirectory:NO];
    NSError *error = nil;
    if ([[NSFileManager defaultManager] moveItemAtURL:location toURL:stage error:&error]) {
        self.stagedURL = stage;
    } else {
        self.operationError = error;
    }
}

- (void)URLSession:(NSURLSession *)session task:(NSURLSessionTask *)task didCompleteWithError:(NSError *)error {
    if (self.operationProgress.cancelled) {
        error = UBPCancellationError();
    } else {
        error = self.operationError ?: error;
    }
    self.operationProgress.cancellationHandler = nil;
    if (self.feedCompletion) {
        NSArray<UBPRelease *> *releases = nil;
        if (!error) releases = UBPParseReleases(self.feedData, &error);
        if (self.operationProgress.cancelled) {
            error = UBPCancellationError();
            releases = nil;
        }
        if (!error) self.operationProgress.completedUnitCount = 1;
        void (^completion)(NSArray<UBPRelease *> *, NSError *) = self.feedCompletion;
        dispatch_async(dispatch_get_main_queue(), ^{ completion(releases, error); });
    } else {
        if (!error && !self.stagedURL) {
            error = UBPSourceError(UBPSourceMissingDownload, @"The source did not return a file to download.");
        }
        if (!error && self.operationProgress.cancelled) error = UBPCancellationError();
        NSFileManager *manager = [NSFileManager defaultManager];
        NSURL *result = nil;
        if (!error && [manager moveItemAtURL:self.stagedURL toURL:self.destinationURL error:&error]) {
            result = self.destinationURL;
            [self publishProgress:1000 status:@"Download verified"];
        }
        if (self.stagedURL && !result) [manager removeItemAtURL:self.stagedURL error:nil];
        void (^completion)(NSURL *, NSError *) = self.downloadCompletion;
        dispatch_async(dispatch_get_main_queue(), ^{ completion(result, error); });
    }
    [session finishTasksAndInvalidate];
}

@end

@implementation UBPReleaseSource

+ (NSProgress *)fetchReleasesWithCompletion:(void (^)(NSArray<UBPRelease *> *, NSError *))completion {
    UBPSourceRequest *request = [UBPSourceRequest new];
    request.operationProgress = [NSProgress discreteProgressWithTotalUnitCount:1];
    request.feedData = [NSMutableData data];
    request.feedCompletion = completion;
    [request startWithURL:[NSURL URLWithString:UBPFeedURLString]];
    return request.operationProgress;
}

+ (NSProgress *)downloadRelease:(UBPRelease *)release toURL:(NSURL *)destinationURL
                        progress:(void (^)(double, NSString *))progress completion:(void (^)(NSURL *, NSError *))completion {
    NSProgress *operation = [NSProgress discreteProgressWithTotalUnitCount:1000];
    NSError *error = nil;
    if (!UBPIsHTTPSURL(release.downloadURL) || release.size <= 0 || release.sha256.length != CC_SHA256_DIGEST_LENGTH * 2) {
        error = UBPSourceError(UBPSourceInvalidURL, @"The release does not provide a valid HTTPS IPA download.");
    } else if (!destinationURL.isFileURL || [[NSFileManager defaultManager] fileExistsAtPath:destinationURL.path]) {
        error = UBPSourceError(UBPSourceInvalidDestination, @"Choose a new local file for the download.");
    } else {
        BOOL isDirectory = NO;
        BOOL parentExists = [[NSFileManager defaultManager] fileExistsAtPath:destinationURL.URLByDeletingLastPathComponent.path isDirectory:&isDirectory];
        if (!parentExists || !isDirectory) {
            error = UBPSourceError(UBPSourceInvalidDestination, @"The download directory is unavailable.");
        }
    }
    if (error) {
        operation.cancellable = NO;
        dispatch_async(dispatch_get_main_queue(), ^{ completion(nil, error); });
        return operation;
    }
    UBPSourceRequest *request = [UBPSourceRequest new];
    request.operationProgress = operation;
    request.selectedRelease = release;
    request.destinationURL = destinationURL;
    request.downloadProgress = progress;
    request.downloadCompletion = completion;
    [request startWithURL:release.downloadURL];
    return operation;
}

@end
