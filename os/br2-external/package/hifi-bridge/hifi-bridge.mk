################################################################################
#
# hifi-bridge (the product's own service; Python stdlib + jeepney)
#
################################################################################

HIFI_BRIDGE_VERSION = $(shell sed -n 's/^__version__ = "\(.*\)"/\1/p' $(BR2_EXTERNAL_HIFI_BRIDGE_PATH)/../../bridge/btbridge/__init__.py)
HIFI_BRIDGE_SITE = $(BR2_EXTERNAL_HIFI_BRIDGE_PATH)/../../bridge
HIFI_BRIDGE_SITE_METHOD = local
HIFI_BRIDGE_LICENSE = AGPL-3.0-only
# bridge/LICENSE is an identical copy of the repository LICENSE (checked by scripts/run_static.sh)
HIFI_BRIDGE_LICENSE_FILES = LICENSE
# lame: the optional live MP3 stream mode runs the `lame` CLI as a child process (DECISIONS #147); an image always carries it
HIFI_BRIDGE_DEPENDENCIES = python3 python-jeepney lame

HIFI_BRIDGE_PACKAGING = $(BR2_EXTERNAL_HIFI_BRIDGE_PATH)/../../packaging

define HIFI_BRIDGE_INSTALL_TARGET_CMDS
	mkdir -p $(TARGET_DIR)/usr/lib/hifi-bridge
	rsync -a --chmod=D755,F644 --delete --exclude '__pycache__' --exclude '*.pyc' --exclude '_generate*.py' \
		$(@D)/btbridge/ $(TARGET_DIR)/usr/lib/hifi-bridge/btbridge/
	rm -rf $(TARGET_DIR)/usr/lib/hifi-bridge/flutter-web
	if [ -f $(@D)/flutter-web/index.html ]; then \
		rsync -a --chmod=D755,F644 --delete $(@D)/flutter-web/ $(TARGET_DIR)/usr/lib/hifi-bridge/flutter-web/; fi
endef
# bridge/flutter-web: the web build of the shared Flutter configuration, staged by scripts/stage_flutter_web.sh (not in Git).
# Without it the image has no /app/ and Settings -> Playback target stays the server-rendered page.

# Bytecode for the read-only root: Python cannot write __pycache__ there and would recompile every imported module in memory at each
# start. "unchecked-hash" pycs carry no source timestamp (reproducible); source and bytecode always come from the same image.
# host-python3 is the same Python version as the target's (one python3 package in Buildroot).
HIFI_BRIDGE_DEPENDENCIES += host-python3
define HIFI_BRIDGE_COMPILE_PYC
	$(HOST_DIR)/bin/python3 -m compileall -q --invalidation-mode unchecked-hash \
		-s $(TARGET_DIR) -p / $(TARGET_DIR)/usr/lib/hifi-bridge/btbridge
endef
HIFI_BRIDGE_POST_INSTALL_TARGET_HOOKS += HIFI_BRIDGE_COMPILE_PYC

define HIFI_BRIDGE_INSTALL_INIT_SYSTEMD
	$(INSTALL) -D -m 0644 $(HIFI_BRIDGE_PACKAGING)/systemd/hifi-bridge.service \
		$(TARGET_DIR)/usr/lib/systemd/system/hifi-bridge.service
	$(INSTALL) -D -m 0644 $(HIFI_BRIDGE_PACKAGING)/systemd/hifi-bridge-boot.service \
		$(TARGET_DIR)/usr/lib/systemd/system/hifi-bridge-boot.service
endef

# hifi-boot (group only, no members): write access to the root-owned boot FAT (fstab in post-build.sh). Only hifi-bridge-boot.service
# joins it (SupplementaryGroups); the service user itself is not a member (review N-14).
define HIFI_BRIDGE_USERS
	hifi-bridge 990 hifi-bridge 990 * /var/lib/hifi-bridge - bluetooth,audio,pipewire,hifi-btlog Hi-Fi Bridge service
	- - hifi-boot 991 * - - - Hi-Fi Bridge boot partition writers
	- - hifi-btlog 993 * - - - Hi-Fi Bridge link diagnostics: the collector writes, the bridge reads
	hifi-btevents 992 hifi-btlog 993 * - /bin/false systemd-journal Hi-Fi Bridge Bluetooth link event collector
endef

$(eval $(generic-package))
