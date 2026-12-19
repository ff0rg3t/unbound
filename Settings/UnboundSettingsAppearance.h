#pragma once
#import <UIKit/UIKit.h>

static inline UIColor *UnboundSettingsColor(NSUInteger hex) {
    return [UIColor colorWithRed:((hex >> 16) & 0xFF) / 255.0
                           green:((hex >> 8) & 0xFF) / 255.0
                            blue:(hex & 0xFF) / 255.0
                           alpha:1.0];
}

static inline UIColor *UnboundSettingsBackground(void) { return UnboundSettingsColor(0x111316); }
static inline UIColor *UnboundSettingsSurface(void) { return UnboundSettingsColor(0x1D2025); }
static inline UIColor *UnboundSettingsElevated(void) { return UnboundSettingsColor(0x25292F); }
static inline UIColor *UnboundSettingsBorder(void) { return UnboundSettingsColor(0x30343A); }
static inline UIColor *UnboundSettingsPrimaryText(void) { return UnboundSettingsColor(0xF0F1F3); }
static inline UIColor *UnboundSettingsSecondaryText(void) { return UnboundSettingsColor(0xA1A7B0); }
static inline UIColor *UnboundSettingsAccent(void) { return UnboundSettingsColor(0xA9B6C8); }
static inline UIColor *UnboundSettingsError(void) { return UnboundSettingsColor(0xD77F81); }

static inline void UnboundSettingsStyleController(UIViewController *controller) {
    // All settings entry points present a dedicated navigation controller.
    controller.overrideUserInterfaceStyle = UIUserInterfaceStyleDark;
    controller.navigationController.overrideUserInterfaceStyle = UIUserInterfaceStyleDark;
    controller.view.backgroundColor = UnboundSettingsBackground();
    controller.view.tintColor = UnboundSettingsAccent();

    UINavigationBar *navigationBar = controller.navigationController.navigationBar;
    navigationBar.tintColor = UnboundSettingsAccent();
    UINavigationBarAppearance *appearance = [UINavigationBarAppearance new];
    [appearance configureWithOpaqueBackground];
    appearance.backgroundColor = UnboundSettingsBackground();
    appearance.shadowColor = UnboundSettingsBorder();
    appearance.titleTextAttributes = @{NSForegroundColorAttributeName: UnboundSettingsPrimaryText()};
    appearance.largeTitleTextAttributes = appearance.titleTextAttributes;
    navigationBar.standardAppearance = appearance;
    navigationBar.scrollEdgeAppearance = appearance;
    navigationBar.compactAppearance = appearance;
    if (@available(iOS 15.0, *)) {
        navigationBar.compactScrollEdgeAppearance = appearance;
    }
}

static inline void UnboundSettingsStyleTable(UITableView *table) {
    table.backgroundColor = UnboundSettingsBackground();
    table.separatorColor = UnboundSettingsBorder();
    table.tintColor = UnboundSettingsAccent();
    table.rowHeight = UITableViewAutomaticDimension;
    table.estimatedRowHeight = 56;
    table.separatorInset = UIEdgeInsetsMake(0, 16, 0, 16);
    table.keyboardDismissMode = UIScrollViewKeyboardDismissModeOnDrag;
    table.tableFooterView = [UIView new];
}

static inline void UnboundSettingsStyleCell(UITableViewCell *cell) {
    cell.backgroundColor = UnboundSettingsSurface();
    cell.tintColor = UnboundSettingsAccent();
    cell.textLabel.font = [UIFont preferredFontForTextStyle:UIFontTextStyleBody];
    cell.textLabel.textColor = UnboundSettingsPrimaryText();
    cell.textLabel.adjustsFontForContentSizeCategory = YES;
    cell.textLabel.numberOfLines = 0;
    cell.detailTextLabel.font = [UIFont preferredFontForTextStyle:UIFontTextStyleFootnote];
    cell.detailTextLabel.textColor = UnboundSettingsSecondaryText();
    cell.detailTextLabel.adjustsFontForContentSizeCategory = YES;
    cell.detailTextLabel.numberOfLines = 0;
    cell.selectedBackgroundView = [UIView new];
    cell.selectedBackgroundView.backgroundColor = UnboundSettingsElevated();
}

static inline UITableViewCell *UnboundSettingsCell(UITableViewCellStyle style, NSString *reuseIdentifier) {
    UITableViewCell *cell = [[UITableViewCell alloc] initWithStyle:style reuseIdentifier:reuseIdentifier];
    UnboundSettingsStyleCell(cell);
    return cell;
}

static inline void UnboundSettingsStyleSectionHeading(UIView *view, NSString *title) {
    if (![view isKindOfClass:[UITableViewHeaderFooterView class]]) return;
    UITableViewHeaderFooterView *header = (UITableViewHeaderFooterView *)view;
    header.textLabel.text = title;
    header.textLabel.font = [UIFont preferredFontForTextStyle:UIFontTextStyleSubheadline];
    header.textLabel.adjustsFontForContentSizeCategory = YES;
    header.textLabel.textColor = UnboundSettingsSecondaryText();
}

static inline void UnboundSettingsStyleSwitch(UISwitch *control) {
    control.onTintColor = UnboundSettingsAccent();
}

static inline UIFont *UnboundSettingsMonospacedFont(void) {
    UIFont *font = [UIFont monospacedDigitSystemFontOfSize:17 weight:UIFontWeightRegular];
    return [[UIFontMetrics metricsForTextStyle:UIFontTextStyleBody] scaledFontForFont:font];
}
