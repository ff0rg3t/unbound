#import <Foundation/Foundation.h>

NS_ASSUME_NONNULL_BEGIN

@interface UBPRelease : NSObject

@property (nonatomic, copy, readonly) NSString *version;
@property (nonatomic, copy, readonly) NSString *fileName;
@property (nonatomic, copy, readonly) NSString *sha256;
@property (nonatomic, readonly) int64_t size;
@property (nonatomic, copy, readonly) NSURL *downloadURL;

- (instancetype)init NS_UNAVAILABLE;
+ (instancetype)new NS_UNAVAILABLE;

@end

@interface UBPReleaseSource : NSObject

// Fetches the public release list. All callbacks run on the main queue.
// Cancel the returned progress to stop a request. Completion is delivered once.
+ (NSProgress *)fetchReleasesWithCompletion:(void (^)(NSArray<UBPRelease *> * _Nullable releases, NSError * _Nullable error))completion;

// The destination must be a new local file in an existing directory.
// It is created only after the HTTP response, file size and SHA-256 are verified.
+ (NSProgress *)downloadRelease:(UBPRelease *)release
                           toURL:(NSURL *)destinationURL
                        progress:(void (^ _Nullable)(double fraction, NSString *status))progress
                      completion:(void (^)(NSURL * _Nullable fileURL, NSError * _Nullable error))completion;

@end

NS_ASSUME_NONNULL_END
