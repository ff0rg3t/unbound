SDK_VERSION ?= 16.5
TARGET := iphone:clang:$(SDK_VERSION):14.0
ARCHS := arm64
include $(THEOS)/makefiles/common.mk

APPLICATION_NAME = UnboundPatcher
UnboundPatcher_FILES = $(wildcard App/*.m Source/*.m Core/*.m Core/*.c Core/minizip/*.c)
UnboundPatcher_FRAMEWORKS = UIKit Foundation CoreGraphics Security UniformTypeIdentifiers
UnboundPatcher_LIBRARIES = z
UnboundPatcher_CFLAGS = -fobjc-arc -DNOCRYPT -DNOUNCRYPT -I$(CURDIR) -Wno-deprecated-declarations
UnboundPatcher_RESOURCE_DIRS = Resources
UnboundPatcher_RESOURCE_FILES = App/Info.plist

include $(THEOS_MAKE_PATH)/application.mk
