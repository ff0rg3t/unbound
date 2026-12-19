#import "UBPatcherViewController.h"
#import "Core/UBPatcher.h"
#import "Source/UBPReleaseSource.h"
#import <UniformTypeIdentifiers/UniformTypeIdentifiers.h>

static UIColor *UBPColor(NSUInteger rgb) {
    return [UIColor colorWithRed:((rgb >> 16) & 0xFF) / 255.0
                           green:((rgb >> 8) & 0xFF) / 255.0
                            blue:(rgb & 0xFF) / 255.0 alpha:1.0];
}

static UIColor *UBPBackground(void) { return UBPColor(0x111316); }
static UIColor *UBPSurface(void) { return UBPColor(0x1D2025); }
static UIColor *UBPElevated(void) { return UBPColor(0x25292F); }
static UIColor *UBPBorder(void) { return UBPColor(0x30343A); }
static UIColor *UBPText(void) { return UBPColor(0xF0F1F3); }
static UIColor *UBPSecondary(void) { return UBPColor(0xA1A7B0); }
static UIColor *UBPAccent(void) { return UBPColor(0xA9B6C8); }
static UIColor *UBPSuccess(void) { return UBPColor(0x78AC94); }
static UIColor *UBPError(void) { return UBPColor(0xD77F81); }

static UILabel *UBPLabel(CGFloat size, UIFontWeight weight, UIFontTextStyle style, UIColor *color) {
    UILabel *label = [UILabel new];
    label.font = [[UIFontMetrics metricsForTextStyle:style] scaledFontForFont:[UIFont systemFontOfSize:size weight:weight]];
    label.adjustsFontForContentSizeCategory = YES;
    label.textColor = color;
    label.numberOfLines = 0;
    [label setContentCompressionResistancePriority:UILayoutPriorityRequired forAxis:UILayoutConstraintAxisVertical];
    return label;
}

static UIStackView *UBPVerticalStack(NSArray<UIView *> *views, CGFloat spacing) {
    UIStackView *stack = [[UIStackView alloc] initWithArrangedSubviews:views];
    stack.axis = UILayoutConstraintAxisVertical;
    stack.spacing = spacing;
    return stack;
}

static UIImage *UBPSymbol(NSString *name) {
    UIImageSymbolConfiguration *configuration = [UIImageSymbolConfiguration configurationWithPointSize:18 weight:UIImageSymbolWeightMedium];
    return [UIImage systemImageNamed:name withConfiguration:configuration];
}

static NSString *UBPReleaseDetail(UBPRelease *release) {
    return [NSString stringWithFormat:@"%@ · %@", release.version,
            [NSByteCountFormatter stringFromByteCount:release.size countStyle:NSByteCountFormatterCountStyleFile]];
}

@interface UBPSourceRow : UIControl
@property (nonatomic, strong) UILabel *titleLabel;
@property (nonatomic, strong) UILabel *detailLabel;
@property (nonatomic, strong) UIImageView *selectionView;
- (instancetype)initWithTitle:(NSString *)title;
- (void)showDetail:(NSString *)detail chosen:(BOOL)chosen;
@end

@implementation UBPSourceRow

- (instancetype)initWithTitle:(NSString *)title {
    self = [super initWithFrame:CGRectZero];
    if (!self) return nil;

    self.backgroundColor = UBPSurface();
    self.titleLabel = UBPLabel(17, UIFontWeightMedium, UIFontTextStyleBody, UBPText());
    self.titleLabel.text = title;
    self.detailLabel = UBPLabel(14, UIFontWeightRegular, UIFontTextStyleSubheadline, UBPSecondary());
    self.detailLabel.lineBreakMode = NSLineBreakByTruncatingMiddle;
    self.detailLabel.numberOfLines = 2;

    self.selectionView = [UIImageView new];
    self.selectionView.contentMode = UIViewContentModeScaleAspectFit;
    self.selectionView.tintColor = UBPSecondary();
    [self.selectionView.widthAnchor constraintEqualToConstant:24].active = YES;
    [self.selectionView.heightAnchor constraintEqualToConstant:24].active = YES;

    UIImageView *chevron = [[UIImageView alloc] initWithImage:UBPSymbol(@"chevron.forward")];
    chevron.contentMode = UIViewContentModeScaleAspectFit;
    chevron.tintColor = UBPSecondary();
    [chevron.widthAnchor constraintEqualToConstant:16].active = YES;
    [chevron.heightAnchor constraintEqualToConstant:24].active = YES;

    UIStackView *text = UBPVerticalStack(@[self.titleLabel, self.detailLabel], 4);
    UIStackView *content = [[UIStackView alloc] initWithArrangedSubviews:@[self.selectionView, text, chevron]];
    content.spacing = 12;
    content.alignment = UIStackViewAlignmentCenter;
    content.userInteractionEnabled = NO;
    content.translatesAutoresizingMaskIntoConstraints = NO;
    [self addSubview:content];
    [NSLayoutConstraint activateConstraints:@[
        [content.leadingAnchor constraintEqualToAnchor:self.leadingAnchor constant:16],
        [content.trailingAnchor constraintEqualToAnchor:self.trailingAnchor constant:-16],
        [content.topAnchor constraintEqualToAnchor:self.topAnchor constant:16],
        [content.bottomAnchor constraintEqualToAnchor:self.bottomAnchor constant:-16],
        [self.heightAnchor constraintGreaterThanOrEqualToConstant:76],
    ]];
    self.isAccessibilityElement = YES;
    self.accessibilityLabel = title;
    self.accessibilityTraits = UIAccessibilityTraitButton;
    return self;
}

- (void)showDetail:(NSString *)detail chosen:(BOOL)chosen {
    self.detailLabel.text = detail;
    self.selectionView.image = UBPSymbol(chosen ? @"checkmark.circle.fill" : @"circle");
    self.selectionView.tintColor = chosen ? UBPAccent() : UBPSecondary();
    self.accessibilityValue = detail;
    self.accessibilityTraits = UIAccessibilityTraitButton | (chosen ? UIAccessibilityTraitSelected : 0) |
        (self.enabled ? 0 : UIAccessibilityTraitNotEnabled);
}

- (void)setHighlighted:(BOOL)highlighted {
    [super setHighlighted:highlighted];
    self.backgroundColor = highlighted ? UBPElevated() : UBPSurface();
}

@end

@interface UBPReleaseListViewController : UITableViewController
@property (nonatomic, copy) NSArray<UBPRelease *> *releases;
@property (nonatomic, strong) NSURL *selectedURL;
@property (nonatomic, strong) NSError *loadError;
@property (nonatomic) BOOL loading;
@property (nonatomic, copy) void (^selectionHandler)(UBPRelease *release);
@property (nonatomic, copy) void (^refreshHandler)(void);
- (void)reloadState;
@end

@implementation UBPReleaseListViewController

- (void)viewDidLoad {
    [super viewDidLoad];
    self.title = @"SkyTok versions";
    self.tableView.backgroundColor = UBPBackground();
    self.tableView.separatorColor = UBPBorder();
    self.tableView.tintColor = UBPAccent();
    self.tableView.rowHeight = UITableViewAutomaticDimension;
    self.tableView.estimatedRowHeight = 76;
    UIBarButtonItem *refresh = [[UIBarButtonItem alloc] initWithImage:UBPSymbol(@"arrow.clockwise")
                                                               style:UIBarButtonItemStylePlain target:self action:@selector(refresh)];
    refresh.accessibilityLabel = @"Refresh versions";
    self.navigationItem.rightBarButtonItem = refresh;
    [self reloadState];
}

- (void)viewWillAppear:(BOOL)animated {
    [super viewWillAppear:animated];
    [self.navigationController setNavigationBarHidden:NO animated:animated];
}

- (void)refresh {
    if (self.refreshHandler) self.refreshHandler();
}

- (void)reloadState {
    if (!self.isViewLoaded) return;
    self.navigationItem.rightBarButtonItem.enabled = !self.loading;
    self.navigationItem.prompt = self.loadError && self.releases.count ? @"Refresh failed" : nil;

    if (self.releases.count) {
        self.tableView.backgroundView = nil;
    } else {
        UIView *background = [UIView new];
        UILabel *label = UBPLabel(16, UIFontWeightRegular, UIFontTextStyleBody, UBPSecondary());
        label.textAlignment = NSTextAlignmentCenter;
        label.text = self.loading ? @"Loading versions…" :
            (self.loadError ? self.loadError.localizedDescription : @"No IPA versions available");
        label.translatesAutoresizingMaskIntoConstraints = NO;
        [background addSubview:label];
        [NSLayoutConstraint activateConstraints:@[
            [label.centerYAnchor constraintEqualToAnchor:background.centerYAnchor],
            [label.leadingAnchor constraintEqualToAnchor:background.leadingAnchor constant:24],
            [label.trailingAnchor constraintEqualToAnchor:background.trailingAnchor constant:-24],
        ]];
        self.tableView.backgroundView = background;
    }
    [self.tableView reloadData];
}

- (NSInteger)tableView:(UITableView *)tableView numberOfRowsInSection:(NSInteger)section {
    return self.releases.count;
}

- (UITableViewCell *)tableView:(UITableView *)tableView cellForRowAtIndexPath:(NSIndexPath *)indexPath {
    UITableViewCell *cell = [tableView dequeueReusableCellWithIdentifier:@"Release"];
    if (!cell) cell = [[UITableViewCell alloc] initWithStyle:UITableViewCellStyleSubtitle reuseIdentifier:@"Release"];
    UBPRelease *release = self.releases[indexPath.row];
    cell.backgroundColor = UBPSurface();
    cell.textLabel.font = [UIFont preferredFontForTextStyle:UIFontTextStyleBody];
    cell.textLabel.adjustsFontForContentSizeCategory = YES;
    cell.textLabel.textColor = UBPText();
    cell.textLabel.text = release.version;
    cell.detailTextLabel.font = [UIFont preferredFontForTextStyle:UIFontTextStyleSubheadline];
    cell.detailTextLabel.adjustsFontForContentSizeCategory = YES;
    cell.detailTextLabel.textColor = UBPSecondary();
    cell.detailTextLabel.numberOfLines = 2;
    cell.detailTextLabel.text = [NSString stringWithFormat:@"%@ · %@", release.fileName,
                                 [NSByteCountFormatter stringFromByteCount:release.size countStyle:NSByteCountFormatterCountStyleFile]];
    cell.accessoryType = [release.downloadURL isEqual:self.selectedURL] ? UITableViewCellAccessoryCheckmark : UITableViewCellAccessoryNone;
    UIView *selectedBackground = [UIView new];
    selectedBackground.backgroundColor = UBPElevated();
    cell.selectedBackgroundView = selectedBackground;
    return cell;
}

- (void)tableView:(UITableView *)tableView didSelectRowAtIndexPath:(NSIndexPath *)indexPath {
    [tableView deselectRowAtIndexPath:indexPath animated:YES];
    if (self.selectionHandler) self.selectionHandler(self.releases[indexPath.row]);
    [self.navigationController popViewControllerAnimated:YES];
}

@end

@interface UBPatcherViewController () <UIDocumentPickerDelegate>
@property (nonatomic, strong) UBPSourceRow *feedRow;
@property (nonatomic, strong) UBPSourceRow *filesRow;
@property (nonatomic, strong) UILabel *statusLabel;
@property (nonatomic, strong) UILabel *percentLabel;
@property (nonatomic, strong) UIProgressView *progressBar;
@property (nonatomic, strong) UIStackView *progressGroup;
@property (nonatomic, strong) UIButton *actionButton;

@property (nonatomic, copy) NSArray<UBPRelease *> *releases;
@property (nonatomic, strong) UBPRelease *selectedRelease;
@property (nonatomic, strong) NSURL *localIPA;
@property (nonatomic) BOOL usingLocal;
@property (nonatomic, strong) NSProgress *feedProgress;
@property (nonatomic, strong) NSError *feedError;
@property (nonatomic, weak) UBPReleaseListViewController *releaseList;

@property (nonatomic) BOOL running;
@property (nonatomic) BOOL cancelling;
@property (nonatomic, strong) NSProgress *activeProgress;
@property (nonatomic, strong) NSTimer *patchTimer;
@property (nonatomic, strong) NSURL *operationDirectory;
@property (nonatomic, strong) NSURL *resultURL;
@property (nonatomic, weak) UIDocumentPickerViewController *exportPicker;
@property (nonatomic) UIBackgroundTaskIdentifier backgroundTask;
@end

@implementation UBPatcherViewController

- (void)viewDidLoad {
    [super viewDidLoad];
    self.title = @"Patcher";
    self.view.backgroundColor = UBPBackground();
    self.view.tintColor = UBPAccent();
    self.navigationController.navigationBar.tintColor = UBPAccent();

    UINavigationBarAppearance *appearance = [UINavigationBarAppearance new];
    [appearance configureWithOpaqueBackground];
    appearance.backgroundColor = UBPBackground();
    appearance.shadowColor = UBPBorder();
    appearance.titleTextAttributes = @{NSForegroundColorAttributeName:UBPText()};
    self.navigationController.navigationBar.standardAppearance = appearance;
    self.navigationController.navigationBar.scrollEdgeAppearance = appearance;
    self.backgroundTask = UIBackgroundTaskInvalid;

    [self buildView];
    [self updateControls];
    [self loadFeed];
}

- (void)viewWillAppear:(BOOL)animated {
    [super viewWillAppear:animated];
    [self.navigationController setNavigationBarHidden:YES animated:animated];
}

- (void)buildView {
    UIScrollView *scroll = [UIScrollView new];
    scroll.translatesAutoresizingMaskIntoConstraints = NO;
    scroll.alwaysBounceVertical = YES;
    [self.view addSubview:scroll];

    UIImageView *logo = [[UIImageView alloc] initWithImage:[UIImage imageNamed:@"PatcherLogo"]];
    logo.contentMode = UIViewContentModeScaleAspectFit;
    logo.layer.cornerRadius = 12;
    logo.clipsToBounds = YES;
    [logo.widthAnchor constraintEqualToConstant:64].active = YES;
    [logo.heightAnchor constraintEqualToConstant:64].active = YES;
    UILabel *heading = UBPLabel(26, UIFontWeightSemibold, UIFontTextStyleTitle1, UBPText());
    heading.text = @"Unbound Patcher";
    heading.accessibilityTraits |= UIAccessibilityTraitHeader;
    UIStackView *brand = [[UIStackView alloc] initWithArrangedSubviews:@[logo, heading]];
    brand.spacing = 12;
    brand.alignment = UIStackViewAlignmentCenter;

    UILabel *inputHeading = UBPLabel(17, UIFontWeightMedium, UIFontTextStyleHeadline, UBPText());
    inputHeading.text = @"TikTok IPA";
    inputHeading.accessibilityTraits |= UIAccessibilityTraitHeader;
    self.feedRow = [[UBPSourceRow alloc] initWithTitle:@"SkyTok feed"];
    [self.feedRow addTarget:self action:@selector(chooseFeed) forControlEvents:UIControlEventTouchUpInside];
    self.filesRow = [[UBPSourceRow alloc] initWithTitle:@"Files"];
    [self.filesRow addTarget:self action:@selector(chooseFiles) forControlEvents:UIControlEventTouchUpInside];

    UIView *separator = [UIView new];
    separator.backgroundColor = UBPBorder();
    UIView *separatorContainer = [UIView new];
    separatorContainer.backgroundColor = UBPSurface();
    separator.translatesAutoresizingMaskIntoConstraints = NO;
    [separatorContainer addSubview:separator];
    [NSLayoutConstraint activateConstraints:@[
        [separatorContainer.heightAnchor constraintEqualToConstant:1.0 / UIScreen.mainScreen.scale],
        [separator.leadingAnchor constraintEqualToAnchor:separatorContainer.leadingAnchor constant:52],
        [separator.trailingAnchor constraintEqualToAnchor:separatorContainer.trailingAnchor],
        [separator.topAnchor constraintEqualToAnchor:separatorContainer.topAnchor],
        [separator.bottomAnchor constraintEqualToAnchor:separatorContainer.bottomAnchor],
    ]];
    UIStackView *sources = UBPVerticalStack(@[self.feedRow, separatorContainer, self.filesRow], 0);
    sources.layer.cornerRadius = 12;
    sources.layer.borderColor = UBPBorder().CGColor;
    sources.layer.borderWidth = 1.0 / UIScreen.mainScreen.scale;
    sources.clipsToBounds = YES;
    UIStackView *inputGroup = UBPVerticalStack(@[inputHeading, sources], 12);

    self.statusLabel = UBPLabel(15, UIFontWeightMedium, UIFontTextStyleSubheadline, UBPSecondary());
    self.percentLabel = UBPLabel(14, UIFontWeightRegular, UIFontTextStyleFootnote, UBPSecondary());
    self.percentLabel.font = [[UIFontMetrics metricsForTextStyle:UIFontTextStyleFootnote]
                               scaledFontForFont:[UIFont monospacedDigitSystemFontOfSize:14 weight:UIFontWeightRegular]];
    [self.percentLabel setContentCompressionResistancePriority:UILayoutPriorityRequired forAxis:UILayoutConstraintAxisHorizontal];
    self.percentLabel.text = @"0%";
    self.percentLabel.isAccessibilityElement = NO;
    self.progressBar = [[UIProgressView alloc] initWithProgressViewStyle:UIProgressViewStyleDefault];
    self.progressBar.progressTintColor = UBPAccent();
    self.progressBar.trackTintColor = UBPBorder();
    self.progressBar.accessibilityLabel = @"Operation progress";
    [self.progressBar.heightAnchor constraintGreaterThanOrEqualToConstant:4].active = YES;
    UIStackView *progressRow = [[UIStackView alloc] initWithArrangedSubviews:@[self.statusLabel, self.percentLabel]];
    progressRow.spacing = 12;
    progressRow.alignment = UIStackViewAlignmentFirstBaseline;
    self.progressGroup = UBPVerticalStack(@[progressRow, self.progressBar], 12);
    self.progressGroup.hidden = YES;

    self.actionButton = [UIButton buttonWithType:UIButtonTypeSystem];
    self.actionButton.layer.cornerRadius = 10;
    self.actionButton.clipsToBounds = YES;
    self.actionButton.titleLabel.font = [[UIFontMetrics metricsForTextStyle:UIFontTextStyleHeadline]
                                       scaledFontForFont:[UIFont systemFontOfSize:17 weight:UIFontWeightSemibold]];
    self.actionButton.titleLabel.adjustsFontForContentSizeCategory = YES;
    self.actionButton.contentEdgeInsets = UIEdgeInsetsMake(16, 16, 16, 16);
    [self.actionButton.heightAnchor constraintGreaterThanOrEqualToConstant:52].active = YES;
    [self.actionButton addTarget:self action:@selector(primaryAction) forControlEvents:UIControlEventTouchUpInside];
    UILabel *note = UBPLabel(14, UIFontWeightRegular, UIFontTextStyleFootnote, UBPSecondary());
    note.text = @"After patching, sign the exported IPA with your sideloading tool";
    UIStackView *actionGroup = UBPVerticalStack(@[self.progressGroup, self.actionButton, note], 12);

    UIStackView *page = UBPVerticalStack(@[brand, inputGroup, actionGroup], 24);
    page.translatesAutoresizingMaskIntoConstraints = NO;
    [scroll addSubview:page];
    NSLayoutConstraint *preferredWidth = [page.widthAnchor constraintEqualToAnchor:scroll.frameLayoutGuide.widthAnchor constant:-48];
    preferredWidth.priority = UILayoutPriorityDefaultHigh;
    [NSLayoutConstraint activateConstraints:@[
        [scroll.topAnchor constraintEqualToAnchor:self.view.safeAreaLayoutGuide.topAnchor],
        [scroll.bottomAnchor constraintEqualToAnchor:self.view.safeAreaLayoutGuide.bottomAnchor],
        [scroll.leadingAnchor constraintEqualToAnchor:self.view.safeAreaLayoutGuide.leadingAnchor],
        [scroll.trailingAnchor constraintEqualToAnchor:self.view.safeAreaLayoutGuide.trailingAnchor],
        [scroll.contentLayoutGuide.widthAnchor constraintEqualToAnchor:scroll.frameLayoutGuide.widthAnchor],
        [page.centerXAnchor constraintEqualToAnchor:scroll.contentLayoutGuide.centerXAnchor],
        [page.topAnchor constraintEqualToAnchor:scroll.contentLayoutGuide.topAnchor constant:24],
        [page.bottomAnchor constraintEqualToAnchor:scroll.contentLayoutGuide.bottomAnchor constant:-24],
        [page.widthAnchor constraintLessThanOrEqualToConstant:560],
        [page.widthAnchor constraintLessThanOrEqualToAnchor:scroll.frameLayoutGuide.widthAnchor constant:-48],
        preferredWidth,
    ]];
}

- (void)loadFeed {
    if (self.feedProgress) return;
    self.feedError = nil;
    __weak typeof(self) weakSelf = self;
    self.feedProgress = [UBPReleaseSource fetchReleasesWithCompletion:^(NSArray<UBPRelease *> *releases, NSError *error) {
        __strong typeof(weakSelf) self = weakSelf;
        if (!self) return;
        self.feedProgress = nil;
        self.feedError = error;
        if (releases) {
            self.releases = releases;
            if (!self.selectedRelease) self.selectedRelease = releases.firstObject;
        }
        [self updateControls];
        [self updateReleaseList];
    }];
    [self updateControls];
    [self updateReleaseList];
}

- (void)updateReleaseList {
    UBPReleaseListViewController *list = self.releaseList;
    list.releases = self.releases;
    list.selectedURL = self.usingLocal ? nil : self.selectedRelease.downloadURL;
    list.loadError = self.feedError;
    list.loading = self.feedProgress != nil;
    [list reloadState];
}

- (void)chooseFeed {
    if (self.running) return;
    UBPReleaseListViewController *list = [[UBPReleaseListViewController alloc] initWithStyle:UITableViewStyleInsetGrouped];
    self.releaseList = list;
    __weak typeof(self) weakSelf = self;
    list.selectionHandler = ^(UBPRelease *release) {
        __strong typeof(weakSelf) self = weakSelf;
        if (!self) return;
        if (self.usingLocal || ![self.selectedRelease.downloadURL isEqual:release.downloadURL]) [self resetResult];
        self.selectedRelease = release;
        self.usingLocal = NO;
        [self updateControls];
    };
    list.refreshHandler = ^{ [weakSelf loadFeed]; };
    [self updateReleaseList];
    [self.navigationController pushViewController:list animated:YES];
    if (!self.releases.count) [self loadFeed];
}

- (void)chooseFiles {
    if (self.running) return;
    UTType *ipaType = [UTType typeWithFilenameExtension:@"ipa"];
    UIDocumentPickerViewController *picker = [[UIDocumentPickerViewController alloc]
        initForOpeningContentTypes:@[ipaType ?: UTTypeData] asCopy:YES];
    picker.delegate = self;
    picker.allowsMultipleSelection = NO;
    [self presentViewController:picker animated:YES completion:nil];
}

- (void)documentPicker:(UIDocumentPickerViewController *)controller didPickDocumentsAtURLs:(NSArray<NSURL *> *)urls {
    if (controller == self.exportPicker) {
        if (urls.count) [self showMessage:@"IPA exported" color:UBPSuccess()];
        self.exportPicker = nil;
        return;
    }
    NSURL *input = urls.firstObject;
    if (!input) return;
    if (![input.pathExtension.lowercaseString isEqualToString:@"ipa"]) {
        [self showMessage:@"Choose a decrypted .ipa file" color:UBPError()];
        return;
    }
    [self resetResult];
    if (self.localIPA && ![self.localIPA isEqual:input]) {
        // The import picker creates a private copy of the selected document.
        [[NSFileManager defaultManager] removeItemAtURL:self.localIPA error:nil];
    }
    self.localIPA = input;
    self.usingLocal = YES;
    [self updateControls];
}

- (void)documentPickerWasCancelled:(UIDocumentPickerViewController *)controller {
    if (controller == self.exportPicker) self.exportPicker = nil;
}

- (void)updateControls {
    self.feedRow.enabled = !self.running;
    self.filesRow.enabled = !self.running;
    NSString *feedDetail = self.selectedRelease ? UBPReleaseDetail(self.selectedRelease) :
        (self.feedProgress ? @"Loading versions…" : (self.feedError ? @"Could not load versions · Tap to retry" : @"Choose a version"));
    [self.feedRow showDetail:feedDetail chosen:!self.usingLocal && self.selectedRelease != nil];
    [self.filesRow showDetail:self.localIPA.lastPathComponent ?: @"Choose a decrypted TikTok IPA" chosen:self.usingLocal];

    NSString *title = @"Patch IPA";
    BOOL enabled = self.usingLocal ? self.localIPA != nil : self.selectedRelease != nil;
    if (self.running) {
        title = self.cancelling ? @"Cancelling…" : @"Cancel";
        enabled = !self.cancelling;
    } else if (self.resultURL) {
        title = @"Export IPA";
        enabled = YES;
    }
    self.actionButton.enabled = enabled;
    self.actionButton.backgroundColor = enabled && !self.running ? UBPAccent() : UBPElevated();
    [self.actionButton setTitle:title forState:UIControlStateNormal];
    [self.actionButton setTitleColor:enabled && !self.running ? UBPBackground() : UBPText() forState:UIControlStateNormal];
    [self.actionButton setTitleColor:UBPSecondary() forState:UIControlStateDisabled];
}

- (void)primaryAction {
    if (self.running) {
        [self cancelOperation];
    } else if (self.resultURL) {
        [self exportResult];
    } else {
        [self beginPatch];
    }
}

- (void)cancelOperation {
    if (!self.running || self.cancelling) return;
    self.cancelling = YES;
    [self.activeProgress cancel];
    self.statusLabel.text = @"Cancelling…";
    [self updateControls];
}

- (void)showMessage:(NSString *)message color:(UIColor *)color {
    self.statusLabel.text = message;
    self.statusLabel.textColor = color;
    self.percentLabel.hidden = YES;
    self.progressBar.hidden = YES;
    self.progressGroup.hidden = !message.length;
    if (message.length) UIAccessibilityPostNotification(UIAccessibilityAnnouncementNotification, message);
}

- (void)showProgress:(double)fraction status:(NSString *)status {
    if (self.cancelling) return;
    fraction = MAX(0, MIN(1, fraction));
    self.statusLabel.text = status;
    self.statusLabel.textColor = UBPSecondary();
    self.percentLabel.text = [NSString stringWithFormat:@"%.0f%%", fraction * 100.0];
    self.percentLabel.hidden = NO;
    self.progressBar.progress = fraction;
    self.progressBar.hidden = NO;
    self.progressGroup.hidden = NO;
}

- (void)resetResult {
    self.resultURL = nil;
    [self removeOperationDirectory];
    [self showMessage:nil color:UBPSecondary()];
}

- (void)removeOperationDirectory {
    NSURL *directory = self.operationDirectory;
    self.operationDirectory = nil;
    if (directory) {
        dispatch_async(dispatch_get_global_queue(QOS_CLASS_UTILITY, 0), ^{
            [[NSFileManager defaultManager] removeItemAtURL:directory error:nil];
        });
    }
}

- (void)beginPatch {
    if (self.running || (self.usingLocal ? !self.localIPA : !self.selectedRelease)) return;
    [self resetResult];
    NSURL *directory = [NSFileManager.defaultManager.temporaryDirectory URLByAppendingPathComponent:NSUUID.UUID.UUIDString isDirectory:YES];
    NSError *error = nil;
    if (![[NSFileManager defaultManager] createDirectoryAtURL:directory withIntermediateDirectories:YES attributes:nil error:&error]) {
        [self showMessage:error.localizedDescription color:UBPError()];
        return;
    }
    self.operationDirectory = directory;
    self.running = YES;
    self.cancelling = NO;
    __weak typeof(self) weakSelf = self;
    self.backgroundTask = [UIApplication.sharedApplication beginBackgroundTaskWithName:@"Patch IPA" expirationHandler:^{
        __strong typeof(weakSelf) self = weakSelf;
        [self cancelOperation];
        [self endBackgroundTask];
    }];
    [self updateControls];

    if (self.usingLocal) {
        [self patchInput:self.localIPA];
        return;
    }

    NSURL *input = [directory URLByAppendingPathComponent:@"Input.ipa" isDirectory:NO];
    [self showProgress:0 status:@"Downloading IPA…"];
    self.activeProgress = [UBPReleaseSource downloadRelease:self.selectedRelease toURL:input progress:^(double fraction, NSString *status) {
        [weakSelf showProgress:fraction status:status];
    } completion:^(NSURL *fileURL, NSError *error) {
        __strong typeof(weakSelf) self = weakSelf;
        if (!self) return;
        if (self.cancelling || !fileURL || error) {
            [self finishWithURL:nil error:error];
        } else {
            [self patchInput:fileURL];
        }
    }];
}

- (void)patchInput:(NSURL *)input {
    NSURL *output = [self.operationDirectory URLByAppendingPathComponent:@"Unbound.ipa" isDirectory:NO];
    NSProgress *progress = [NSProgress progressWithTotalUnitCount:1000];
    progress.cancellable = YES;
    progress.localizedDescription = @"Preparing IPA…";
    self.activeProgress = progress;
    [self showProgress:0 status:progress.localizedDescription];
    __weak typeof(self) weakSelf = self;
    self.patchTimer = [NSTimer scheduledTimerWithTimeInterval:0.15 repeats:YES block:^(NSTimer *timer) {
        [weakSelf showProgress:progress.fractionCompleted status:progress.localizedDescription];
    }];

    dispatch_async(dispatch_get_global_queue(QOS_CLASS_USER_INITIATED, 0), ^{
        BOOL scoped = [input startAccessingSecurityScopedResource];
        NSError *error = nil;
        BOOL success = [UBPatcher patchIPA:input toURL:output progress:progress error:&error];
        if (scoped) [input stopAccessingSecurityScopedResource];
        dispatch_async(dispatch_get_main_queue(), ^{
            [weakSelf finishWithURL:success ? output : nil error:error];
        });
    });
}

- (void)finishWithURL:(NSURL *)url error:(NSError *)error {
    [self.patchTimer invalidate];
    self.patchTimer = nil;
    BOOL cancelled = self.cancelling || self.activeProgress.cancelled;
    self.activeProgress = nil;
    self.running = NO;
    self.cancelling = NO;
    [self endBackgroundTask];
    if (url && !cancelled) {
        self.resultURL = url;
        [self showMessage:@"IPA ready to export" color:UBPSuccess()];
        if (!self.usingLocal) {
            NSURL *download = [self.operationDirectory URLByAppendingPathComponent:@"Input.ipa"];
            dispatch_async(dispatch_get_global_queue(QOS_CLASS_UTILITY, 0), ^{
                [[NSFileManager defaultManager] removeItemAtURL:download error:nil];
            });
        }
    } else {
        [self removeOperationDirectory];
        [self showMessage:cancelled ? @"Patch cancelled" : (error.localizedDescription ?: @"Could not patch the IPA")
                    color:cancelled ? UBPSecondary() : UBPError()];
    }
    [self updateControls];
}

- (void)endBackgroundTask {
    if (self.backgroundTask == UIBackgroundTaskInvalid) return;
    UIBackgroundTaskIdentifier task = self.backgroundTask;
    self.backgroundTask = UIBackgroundTaskInvalid;
    [UIApplication.sharedApplication endBackgroundTask:task];
}

- (void)exportResult {
    if (![[NSFileManager defaultManager] fileExistsAtPath:self.resultURL.path]) {
        [self resetResult];
        [self showMessage:@"The output is no longer available. Patch the IPA again." color:UBPError()];
        [self updateControls];
        return;
    }
    UIDocumentPickerViewController *picker = [[UIDocumentPickerViewController alloc] initForExportingURLs:@[self.resultURL] asCopy:YES];
    picker.delegate = self;
    self.exportPicker = picker;
    [self presentViewController:picker animated:YES completion:nil];
}

@end
