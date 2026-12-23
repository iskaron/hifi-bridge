/// What the pages of the shared bridge UI (settings, diagnostics, target) need of the selected bridge, created once per bridge: the
/// status port, the management right of this phone and the channel with the right token. Everything goes through the controller's
/// channel, so pinned TLS, token and proxy rules are those of every other call.
library;

import 'package:flutter/foundation.dart';

import '../controller.dart';
import '../status_page/live_port.dart';
import '../target/manage_api.dart';
import '../target/target_api.dart';

class BridgeSession {
  BridgeSession._(this.controller, this.channel)
    : manage = DistinctManage(controller) {
    port = LiveStatusPort(channel, testSoundAvailable: manage.unlocked);
    manage.addListener(_manageChanged);
  }

  /// The session of [controller], or null while it has no channel (not signed in, or a bridge that predates the shared pages).
  static BridgeSession? of(BridgeController controller) {
    final channel = controller.liveChannel;
    return channel == null ? null : BridgeSession._(controller, channel);
  }

  final BridgeController controller;
  final JsonChannel channel;
  final DistinctManage manage;
  late final LiveStatusPort port;

  int _users = 0;
  bool _foreground = true;
  bool _disposed = false;

  void _manageChanged() {
    // the test tone is the management right's
    port.testSoundAvailable = manage.unlocked;
  }

  void _apply() {
    if (!_disposed) port.setActive(_foreground && _users > 0);
  }

  /// A visible page starts the polling of the port and stops it when it goes ([use] returns the way to give it up).
  VoidCallback use() {
    _users++;
    _apply();
    var released = false;
    return () {
      if (released) return;
      released = true;
      _users--;
      _apply();
    };
  }

  set foreground(bool value) {
    _foreground = value;
    _apply();
  }

  void dispose() {
    _disposed = true;
    manage.removeListener(_manageChanged);
    manage.dispose();
    port.setActive(false);
    port.dispose();
  }
}
