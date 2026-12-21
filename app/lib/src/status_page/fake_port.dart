/// A [StatusPort] that talks to nothing: fixed preview data and an action
/// log. Used by the preview entry (lib/main_preview.dart) and the tests.
library;

import 'dart:async';

import 'package:flutter/foundation.dart';

import '../status.dart';
import 'port.dart';

/// The data of the screenshot comparison (.lab/status-parity/parity.py uses
/// the same values for the classic page).
StatusPageData previewData() => const StatusPageData(
  deviceName: 'dem olm seine Anlage',
  pairingSeconds: 300,
  savedNameUnconfirmed: true,
  status: BridgeStatus(
    headline: 'ready',
    version: '0.3.17-dev',
    audioAllowed: true,
    name: 'dem olm seine Anlage',
    backend: Backend.lyrion,
    target: 'Wohnzimmer + Arbeitszimmer',
  ),
  system: SystemInfo(cpuPercent: 12, temperatureC: 47.2, memoryPercent: 38),
);

class FakeStatusPort extends ChangeNotifier implements StatusPort {
  FakeStatusPort([StatusPageData? data]) : _data = data ?? previewData();

  StatusPageData _data;
  Timer? _countdown;

  /// Every action, in order ("audio:true", "pairing:open", "test_sound"...).
  final List<String> actions = [];

  /// Non-null: [playTestSound] is refused with this reason.
  String? testSoundRefusal;

  /// False: behaves like the app's token channel (no test tone, nothing sent).
  @override
  bool testSoundAvailable = true;

  @override
  StatusPageData get data => _data;
  @override
  bool get hasData => true;
  @override
  StatusLoad get load => StatusLoad.ready;
  @override
  String? get problem => null;
  @override
  PairingRequest? pairingRequest;
  @override
  void setActive(bool active) {}
  @override
  Future<void> refresh() async {}
  @override
  Future<ActionResult> decidePairing(String id, bool allow) async {
    actions.add('confirm:$allow');
    pairingRequest = null;
    notifyListeners();
    return null;
  }

  void _status(BridgeStatus Function(BridgeStatus s) change) {
    _data = _data.copyWith(status: change(_data.status));
    notifyListeners();
  }

  static BridgeStatus _with(
    BridgeStatus s, {
    bool? audioAllowed,
    Pairing? pairing,
  }) => BridgeStatus(
    headline: s.headline,
    version: s.version,
    audioAllowed: audioAllowed ?? s.audioAllowed,
    bridgeId: s.bridgeId,
    name: s.name,
    nowPlaying: s.nowPlaying,
    connectedDevice: s.connectedDevice,
    lyrionServer: s.lyrionServer,
    target: s.target,
    backend: s.backend,
    degraded: s.degraded,
    pairing: pairing ?? s.pairing,
    states: s.states,
  );

  @override
  Future<ActionResult> setAudioAllowed(bool allowed) async {
    actions.add('audio:$allowed');
    _status((s) => _with(s, audioAllowed: allowed));
    return null;
  }

  @override
  Future<ActionResult> openPairing() async {
    actions.add('pairing:open');
    _status(
      (s) => _with(
        s,
        pairing: Pairing(open: true, remainingS: _data.pairingSeconds),
      ),
    );
    _countdown?.cancel();
    _countdown = Timer.periodic(const Duration(seconds: 1), (t) {
      final left = _data.status.pairing.remainingS - 1;
      if (left <= 0) t.cancel();
      _status(
        (s) => _with(
          s,
          pairing: left > 0
              ? Pairing(open: true, remainingS: left)
              : const Pairing(),
        ),
      );
    });
    return null;
  }

  @override
  Future<ActionResult> closePairing() async {
    actions.add('pairing:close');
    _countdown?.cancel();
    _status((s) => _with(s, pairing: const Pairing()));
    return null;
  }

  @override
  Future<ActionResult> playTestSound() async {
    if (!testSoundAvailable) return 'test_sound_unavailable';
    actions.add('test_sound');
    return testSoundRefusal;
  }

  @override
  void dispose() {
    _countdown?.cancel();
    super.dispose();
  }
}
