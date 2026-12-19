SDK_VERSION ?= 16.5
TARGET := iphone:clang:$(SDK_VERSION):14.0
INSTALL_TARGET_PROCESSES = TikTok
include $(THEOS)/makefiles/common.mk

TWEAK_NAME = Unbound
Unbound_LOGOS_DEFAULT_GENERATOR = internal
Unbound_INSTALL_PATH = @rpath

# Keeps the version shown in Settings in sync with control automatically, instead of a second
# hardcoded copy that could drift out of sync with the .deb's actual version.
INFINITOK_VERSION := $(shell awk -F': ' '/^Version:/{print $$2}' control)

Unbound_FILES = Tweak.x clean_identity/identity.x clean_identity/CleanIdentityPrefs.m $(wildcard *.m JGProgressHUD/*.m Settings/*.m)
Unbound_FRAMEWORKS = UIKit Foundation CoreGraphics Photos ImageIO CoreServices SystemConfiguration SafariServices Security QuartzCore
Unbound_CFLAGS = -fobjc-arc -Wno-unused-variable -Wno-unused-value -Wno-deprecated-declarations -Wno-nullability-completeness -Wno-unused-function -Wno-incompatible-pointer-types -Wno-arc-performSelector-leaks -DINFINITOK_VERSION_STRING='"$(INFINITOK_VERSION)"'

include $(THEOS)/makefiles/tweak.mk

after-stage::
	@echo "Staged Unbound.dylib + layout/Library/Application Support/Infinitok.bundle"
