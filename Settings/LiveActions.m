#import "LiveActions.h"
#import "UnboundSettingsAppearance.h"
#import "../Localization.h"

@interface LiveActions () <UITableViewDelegate, UITableViewDataSource>

@property (nonatomic, strong) NSArray *liveFuncValues;
@property (nonatomic, strong) UITableView *tableView;
@property (nonatomic, strong) NSArray *liveFuncTitles;

@end

@implementation LiveActions

- (void)viewDidLoad {
    [super viewDidLoad];
    self.title = IKLocalize(@"section.live_button");
    UnboundSettingsStyleController(self);

    self.navigationItem.rightBarButtonItem = [[UIBarButtonItem alloc] initWithBarButtonSystemItem:UIBarButtonSystemItemDone target:self action:@selector(dismissSelf)];
    self.liveFuncTitles = @[IKLocalize(@"settings.live_action.default"), IKLocalize(@"settings.title"), IKLocalize(@"section.playback_speed")];
    self.liveFuncValues = @[@0, @1, @2];
    self.tableView = [[UITableView alloc] initWithFrame:CGRectZero style:UITableViewStyleInsetGrouped];
    UnboundSettingsStyleTable(self.tableView);
    self.tableView.delegate = self;
    self.tableView.dataSource = self;
    self.tableView.translatesAutoresizingMaskIntoConstraints = NO;
    [self.view addSubview:self.tableView];
    [NSLayoutConstraint activateConstraints:@[
        [self.tableView.leadingAnchor constraintEqualToAnchor:self.view.leadingAnchor],
        [self.tableView.trailingAnchor constraintEqualToAnchor:self.view.trailingAnchor],
        [self.tableView.topAnchor constraintEqualToAnchor:self.view.topAnchor],
        [self.tableView.bottomAnchor constraintEqualToAnchor:self.view.bottomAnchor]
    ]];
}

#pragma mark - UITableView DataSource

- (NSInteger)tableView:(UITableView *)tableView numberOfRowsInSection:(NSInteger)section {
    return self.liveFuncValues.count;
}

- (UITableViewCell *)tableView:(UITableView *)tableView cellForRowAtIndexPath:(NSIndexPath *)indexPath {
    static NSString *cellIdentifier = @"Cell";
    UITableViewCell *cell = [tableView dequeueReusableCellWithIdentifier:cellIdentifier];

    if (cell == nil) {
        cell = UnboundSettingsCell(UITableViewCellStyleDefault, cellIdentifier);
    }

    cell.textLabel.text = self.liveFuncTitles[indexPath.row];
    NSInteger selection = [[NSUserDefaults standardUserDefaults] integerForKey:@"live_action"];
    BOOL isSelected = [self.liveFuncValues[indexPath.row] integerValue] == selection;
    cell.accessoryType = isSelected ? UITableViewCellAccessoryCheckmark : UITableViewCellAccessoryNone;
    if (isSelected) {
        cell.accessibilityTraits |= UIAccessibilityTraitSelected;
    } else {
        cell.accessibilityTraits &= ~UIAccessibilityTraitSelected;
    }

    return cell;
}

#pragma mark - UITableView Delegate

- (void)tableView:(UITableView *)tableView didSelectRowAtIndexPath:(NSIndexPath *)indexPath {
    [tableView deselectRowAtIndexPath:indexPath animated:YES];

    NSString *selectedLiveOption = self.liveFuncTitles[indexPath.row];

    NSUserDefaults *defaults = [NSUserDefaults standardUserDefaults];
    [defaults setValue:self.liveFuncValues[indexPath.row] forKey:@"live_action"];
    [defaults synchronize];

    [tableView reloadData];
    [[NSNotificationCenter defaultCenter] postNotificationName:@"RegionSelectedNotification"
                                                        object:nil
                                                      userInfo:@{@"selected action": selectedLiveOption}];
}

- (void)dismissSelf {
    [self dismissViewControllerAnimated:YES completion:nil];
}

@end
