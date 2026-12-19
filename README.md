# Unbound

An iOS TikTok tweak forked from [Infinitok](https://github.com/SideloadLabs/Infinitok-public), built with Theos.

The first Unbound version keeps the existing feature set and introduces its own settings appearance, package identity and localization. The feature inventory below describes inherited functionality. Availability depends on the installed TikTok version and iOS environment.

## Features

### Feed
No Ads, Auto Play Next Video, Show Progress Bar, Persistent Progress Slider, Faster Feed Scrolling, Show/Hide UI Button, Skip Recommendations, Disable Live Broadcast, Disable Pull-to-refresh, Disable Feed Refresh, Hide Tako Button, Hide AI Videos, Hide Caption/Hashtags, Hide Comments Button, Hide Likes Button, Hide Audio Title, Hide Share Button, Hide Search Button, Hide Account Suggestions, Show Exact Post Timestamp, Show Content Region Badge, Extended Comment Limit, Stop Playback, Buttons on Right Side, Show Usernames, Video Like Count, Video Upload Date, Hide Live Button, Hide Download Button (TikTok's native one), Hide Video Button (the tab bar "+"), Hide Find Similar, Hide Feed Tabs (Following/Friends/For You strip), Hide Friends Tab, Hide Profile Tab, Hide Tab Bar Text, Hide UI Button Behavior (ask each time / this video only / all videos), Blurred Video Behind Menus (comments/share/other panels show a full-size blurred video instead of the shrunk one)

### Video & Photos
Download Videos, Download HD Video, Download Photos (all or a specific one, no watermark), Download Music, Remove Watermark, Download Button / Share Sheet toggles, Persistent Playback Speed, Copy Description, Copy Video Link, Copy Music Link, Post Stats

### Comments
Save Images From Comments, Copy Comment Without Username, Translate Comments, Full-Length Comments, Enable Comment Reposts, Like/Dislike Comment Confirmation

### Stories
Story Download, Story View Count, Watch Stories Anonymously

### Favorites
Show Only Favorites

### Profile
Show Username Instead Of Name, Save Avatars With Long Press, Copy Profile Info, Exact Follower Count, Exact View Count, Fake Follower/Following Count, Fake Profile Likes, Fake Verified Badge, Visit Profiles Privately, Extended Bio, Lock Favorites, Profile Save, Force New Profile UI, Profile Background (Change Background), Delete All Reposts, Show/Hide UI Button

### Messages
Hide Typing Indicator, Read Chats Anonymously, Anti Delete Messages, DM Delete Confirmation, Save Media From DMs, Streak Keeper, Enable Voice Messages

### Media Vault
Save Downloads To Vault, Media Vault (browse/share/delete everything saved)

### Privacy & Anonymity
Ghost Mode (anonymous story views, private profile visits, hidden read receipts and typing indicator), with its own screen to pick exactly what is hidden (online status, Friends-feed views, repost views) and a list of excluded users who still get normal activity

### Clean Identity
Hide video usernames, all avatars, the music disc and comment usernames/@mentions (everything off by default)

### Offline Videos
Choose how many videos TikTok's offline list downloads (opens TikTok's own picker)

### Other
Like Confirmation, Follow Confirmation, Confirm Repost, Confirm Add To Favorites, Confirm Sending Comment, Always Open Safari, Always Upload HD, Region Changing, Disable Sensitive Content, Disable Warnings, Share Sheet For Custom Save Location, App Lock, Lock Chats, Fast Logout, Auto Clear History, OLED Mode, Custom Accent Color, Enable Liquid Glass UI (with separate toggles for buttons/menus, toasts/notices, and modals/sheets), Liquid Glass Tab Bar (iOS 26+ only, verified against TikTok 48.1.0), Open FLEX (shown only when FLEX is present), Remove Logged-In Account Limit, Disable Phone Binding Popup, Live Button Action (default / Unbound settings / playback speed), Custom Font (import/reset a .ttf/.otf/.ttc), Alternate App Icons, Settings Search, Debug Logging & Export/Clear Debug Log, Contributors screen

## Settings
Open Unbound from TikTok’s Settings using the sliders icon. If the row is unavailable, long-press the tab bar. Settings use compact native lists, search, and the Unbound graphite palette. The existing preference keys and resource bundle path are retained for continuity with Infinitok data.

## Credits
- [Mod4](https://github.com/M0d-4)
- [faroukbmiled](https://github.com/faroukbmiled)
- [jaydenjcpy](https://github.com/jaydenjcpy)
- [raulsaeed](https://github.com/raulsaeed)
- [BandarHL](https://github.com/BandarHL)

## Localization
English, Russian, Arabic, Turkish and Ukrainian settings.

## Unbound Patcher

Unbound Patcher is a separate iOS application for preparing TikTok IPAs. It reads the public SkyTok release catalog at https://skytok.site/releases.json, shows TikTok IPA versions and downloads the selected original IPA directly to the phone. The catalog belongs to SkyTok; this project is independent and uses it as a third-party source. You can also import a decrypted IPA from Files.

The downloaded archive is verified against the size and SHA-256 published by its source. Patcher injects the bundled Unbound dynamic library, copies the localization resources, changes the installed app's displayed name and exports a new IPA through Files. The output requires signing with your own installer. Stock iOS does not provide an API to extract a decrypted IPA from another installed application.

## Desktop Patcher

The desktop patcher is a PySide6 application in `desktop/`. It loads the public SkyTok catalog, lets you pick a TikTok IPA version, downloads and verifies it, injects `Unbound.dylib` and `Infinitok.bundle`, renames the app to Unbound and writes an unsigned IPA to the selected folder. The patcher verifies size and SHA-256 before patching and removes the old signature so the output can be signed with Sideloadly, AltStore, Feather or another installer.

Requirements: Python 3.10+, PySide6, and generated Unbound resources (`./patcher/build.sh` creates `Unbound.dylib` and `layout/Library/Application Support/Infinitok.bundle`).

```sh
python3 -m pip install -r desktop/requirements.txt
python3 desktop/run.py
```

Run the desktop tests with `python3 -m unittest discover -s desktop/tests -v`.

## Build

The deployment target is iOS 14.0. Install [Theos](https://theos.dev/docs/installation) with an iOS 16.5 SDK and its iOS cross-compilation toolchain. On Linux the installed toolchain is detected at `~/.cache/unbound/theos`.

```sh
./patcher/build.sh
```

The build produces `Unbound.dylib` and `Unbound-Patcher.ipa` in the repository root. The Patcher bundles the same arm64 dylib and resources. The tweak uses the internal Logos Objective-C hook generator and does not link to an external Substrate library. The Patcher contains MiniZip from zlib under its original license. The GPL-3.0 source and upstream credits are retained.

The manually triggered workflow at `.github/workflows/build-and-inject.yml` builds the same artifacts; IPA modification happens in the Patcher on the phone.

## Privacy and diagnostics

Debug logging is controlled by Unbound’s debug-logging switch. Feature-specific requests retain their upstream behavior. HD download can contact TikWM and comment translation can contact Google Translate when invoked.
