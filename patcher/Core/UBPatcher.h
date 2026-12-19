#import <Foundation/Foundation.h>

NS_ASSUME_NONNULL_BEGIN
@interface UBPatcher : NSObject
/// Synchronous. Use a worker queue and a fresh cancellable progress with 1000 units.
/// The destination parent directory must exist and the destination must be new.
+ (BOOL)patchIPA:(NSURL *)input toURL:(NSURL *)output
        progress:(NSProgress *)progress error:(NSError **)error;
@end
NS_ASSUME_NONNULL_END
