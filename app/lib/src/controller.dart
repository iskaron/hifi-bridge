/// State of the selected bridge: foreground refresh, staleness and actions.
/// Nothing is shown as done before the bridge reports it.
library;

import 'dart:async';

import 'package:flutter/foundation.dart';

import 'api.dart';
import 'gateway.dart';
import 'model.dart';
import 'store.dart';
import 'widget_sync.dart';

const Duration refreshInterval = Duration(seconds: 5);
const Duration staleAfter = Duration(seconds: 15);

class BridgeController extends ChangeNotifier {
  BridgeController({
    required this.bridge,
    required this.gateway,
    required this.store,
    required this.widgets,
    this.now = DateTime.now,
  });

  Bridge bridge;
  final BridgeGateway gateway;
  final BridgeStore store;
  final WidgetSync widgets;
  final DateTime Function() now;

  BridgeApi? _api;
  Timer? _timer;
  bool _disposed = false;
  bool _refreshing = false;

  /// Raised by every action: an older answer must not overwrite a newer one.
  int _generation = 0;

  bool loading = true;
  bool wantsDevices = false;
  bool wantsSystem = false;
  BridgeStatus? status;
  DeviceList? devices;
  SystemInfo? system;
  PairingRequest? request;
  DateTime? lastSuccess;

  /// Why the last refresh failed; null when it worked.
  BridgeException? error;

  /// Why the last action failed.
  BridgeException? actionError;
  final Set<String> busy = {};

  bool get signedIn => _api != null;
  bool get canControl => _api?.canControl ?? false;

  bool get stale =>
      status != null &&
      (error != null ||
          lastSuccess == null ||
          now().difference(lastSuccess!) > staleAfter);

  /// Controls need a fresh picture of the bridge.
  bool get controlsEnabled => canControl && !stale && status != null;

  bool get _blocked =>
      error?.failure == Failure.certificateChanged ||
      error?.failure == Failure.identityChanged;

  void _notify() {
    if (!_disposed) notifyListeners();
  }

  /// Starts (or resumes) the foreground refresh.
  Future<void> start() async {
    _timer?.cancel();
    _timer = Timer.periodic(refreshInterval, (_) => refresh());
    try {
      _api ??= await gateway.open(bridge);
    } on Object {
      error = const BridgeException(Failure.badResponse);
    }
    await refresh();
    loading = false;
    _notify();
  }

  /// The app left the foreground.
  void pause() {
    _timer?.cancel();
    _timer = null;
  }

  Future<void> refresh() async {
    final api = _api;
    if (api == null || _refreshing || _disposed || _blocked) return;
    _refreshing = true;
    final generation = _generation;
    try {
      final fresh = await api.status();
      final asks = api.canControl && fresh.pairing.requestId != null
          ? await api.pairingRequest()
          : null;
      final list = wantsDevices && api.canControl ? await api.devices() : null;
      final info = wantsSystem ? await api.system() : null;
      if (generation != _generation || _disposed) return;
      _accept(fresh);
      request = asks;
      devices = list ?? devices;
      system = info ?? system;
    } on BridgeException catch (e) {
      if (generation == _generation) await _fail(e);
    } finally {
      _refreshing = false;
      _notify();
    }
  }

  void _accept(BridgeStatus fresh) {
    if (bridge.bridgeId != null &&
        fresh.bridgeId != null &&
        fresh.bridgeId != bridge.bridgeId) {
      status = null;
      error = const BridgeException(Failure.identityChanged);
      return;
    }
    status = fresh;
    error = null;
    lastSuccess = now();
    widgets.snapshot(bridge.id, fresh, lastSuccess!);
  }

  Future<void> _fail(BridgeException e) async {
    if (e.failure == Failure.signedOut) {
      // Revoked or expired. The other token of this sign-in may still be valid:
      // revoke what can be revoked, then forget everything.
      try {
        await gateway.signOut(bridge);
      } on Object {
        // Forgotten below in any case.
      }
      for (final s in [Secret.token, Secret.widgetToken, Secret.session]) {
        await store.delete(s, bridge.id);
      }
      _api = null;
      status = null;
      devices = null;
      system = null;
      request = null;
      await widgets.publish(store);
    }
    error = e;
  }

  Future<void> _act(String key, Future<void> Function(BridgeApi) run) async {
    final api = _api;
    if (api == null || busy.contains(key) || !controlsEnabled) return;
    busy.add(key);
    actionError = null;
    _generation++;
    _notify();
    try {
      await run(api);
    } on BridgeException catch (e) {
      actionError = e;
      if (e.failure == Failure.signedOut) await _fail(e);
    }
    busy.remove(key);
    _generation++;
    _notify();
    // A refresh still under way is discarded by the generation check; the
    // timer fetches again.
    await refresh();
  }

  Future<void> setAudio(bool allowed) =>
      _act('audio', (api) async => _accept(await api.setAudio(allowed)));

  Future<void> setPairing(bool open) =>
      _act('pairing', (api) async => _accept(await api.setPairing(open)));

  Future<void> confirmPairing(String id, bool allow) =>
      _act('confirm', (api) async {
        await api.confirmPairing(id, allow);
        request = null;
      });

  Future<void> setDeviceEnabled(String address, bool enabled) => _act(
    'device:$address',
    (api) async => devices = await api.setDeviceEnabled(address, enabled),
  );

  Future<void> setDeviceLabel(String address, String label) => _act(
    'device:$address',
    (api) async => devices = await api.setDeviceLabel(address, label),
  );

  Future<void> removeDevice(String address) => _act(
    'device:$address',
    (api) async => devices = await api.removeDevice(address),
  );

  /// The owner accepted a new certificate: the old secrets are dropped.
  Future<void> trust(TrustPin pin) async {
    bridge = bridge.copyWith(pin: pin);
    await store.save(bridge);
    _api = null;
    status = null;
    error = null;
    await widgets.publish(store);
    _notify();
  }

  Future<void> signIn(String password, String label) async {
    busy.add('signIn');
    actionError = null;
    _notify();
    try {
      bridge = await gateway.signIn(bridge, password, label);
      _api = await gateway.open(bridge);
      error = null;
      await widgets.publish(store);
      await refresh();
    } on BridgeException catch (e) {
      actionError = e;
    }
    busy.remove('signIn');
    _notify();
  }

  /// False when the bridge did not confirm the revocation.
  Future<bool> signOut() async {
    _generation++;
    final confirmed = await gateway.signOut(bridge);
    _api = null;
    status = null;
    devices = null;
    system = null;
    request = null;
    error = null;
    await widgets.publish(store);
    _notify();
    return confirmed;
  }

  @override
  void dispose() {
    _disposed = true;
    pause();
    super.dispose();
  }
}
