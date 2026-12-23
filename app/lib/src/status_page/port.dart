/// What the status page shows and the actions it offers, behind one
/// injectable interface: the real bridge connection on Android and in the web
/// build later, [FakeStatusPort] (fake_port.dart) in the preview and in tests.
library;

import 'package:flutter/foundation.dart';

import '../status.dart';

/// Everything the status page needs, in the app's existing status model
/// ([BridgeStatus], [SystemInfo]) plus the few values only this page uses.
@immutable
class StatusPageData {
  const StatusPageData({
    required this.status,
    required this.system,
    required this.deviceName,
    this.pairingSeconds = 300,
    this.savedNameUnconfirmed = false,
    this.language = 'auto',
    this.theme = 'auto',
  });

  final BridgeStatus status;
  final SystemInfo system;

  /// The owner-chosen name (header, and the Bluetooth name guests select).
  final String deviceName;

  /// How long "allow pairing" opens pairing (setting, 60-1800 s).
  final int pairingSeconds;

  /// Lyrion only: the last loaded list shows that the saved player/group name
  /// no longer matches - the page adds "(saved name)", like the web page.
  final bool savedNameUnconfirmed;

  /// The bridge's appearance settings: `auto`, `de`, `en` and `auto`, `light`, `dark`.
  final String language;
  final String theme;

  StatusPageData copyWith({BridgeStatus? status}) => StatusPageData(
    status: status ?? this.status,
    system: system,
    deviceName: deviceName,
    pairingSeconds: pairingSeconds,
    savedNameUnconfirmed: savedNameUnconfirmed,
    language: language,
    theme: theme,
  );
}

/// Where the live connection stands. [ready] and [offline] both have data
/// ([offline]: the last known, shown with a banner while retrying).
enum StatusLoad { loading, ready, offline, signedOut, upgradeRequired, failed }

/// Result of an action: null when it worked, else a reason to show.
typedef ActionResult = String?;

/// The page's only way to read and change the bridge. Listenable: the page
/// rebuilds when [data] changes (live status).
abstract interface class StatusPort implements Listenable {
  /// The last known data; only valid while [hasData].
  StatusPageData get data;
  bool get hasData;
  StatusLoad get load;

  /// [StatusLoad.failed]: the bridge's error code or a short description.
  String? get problem;

  /// The number-comparison request a phone is waiting on, if any.
  PairingRequest? get pairingRequest;

  /// Polling follows the page's lifecycle: false while the app or tab is in
  /// the background, true again refreshes at once.
  void setActive(bool active);

  /// Load now (retry button, pull to refresh).
  Future<void> refresh();

  /// Answers the pairing confirmation: null when it worked, else a reason.
  Future<ActionResult> decidePairing(String id, bool allow);

  Future<ActionResult> setAudioAllowed(bool allowed);
  Future<ActionResult> openPairing();
  Future<ActionResult> closePairing();

  /// Whether this port may play the test tone. Only the web build (same-origin
  /// session) can: the bridge offers the test tone to the web session alone,
  /// never to an app or widget token. When false the pages say so and point to the
  /// classic web interface; [playTestSound] then sends nothing.
  bool get testSoundAvailable;

  Future<ActionResult> playTestSound();
}
