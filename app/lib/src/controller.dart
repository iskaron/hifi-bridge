/// State of the selected bridge: foreground refresh, staleness and actions.
/// Nothing is shown as done before the bridge reports it.
library;

import 'dart:async';

import 'package:flutter/foundation.dart';

import 'api.dart';
import 'gateway.dart';
import 'model.dart';
import 'store.dart';
import 'target/manage_api.dart';
import 'target/manage_channel.dart';
import 'target/target_api.dart';
import 'widget_sync.dart';

const Duration refreshInterval = Duration(seconds: 5);
const Duration staleAfter = Duration(seconds: 15);

class BridgeController extends ChangeNotifier implements ManageControl {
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

  /// The "Playback target" screen of the shared configuration: only with an
  /// app token (the bridge decides by its scopes what may be changed).
  TargetApi? get targetApi {
    final api = _api;
    return api is TargetSource
        ? TargetApi((api as TargetSource).targetChannel)
        : null;
  }

  /// The channel of the shared bridge UI (same transport, the app token for status and pairing, the management token for the rest).
  JsonChannel? get liveChannel {
    final api = _api;
    if (api is! TargetSource) return null;
    if (api is TokenApi) {
      // one channel for the whole sign-in: it follows the app's current API object, so a page that is open sees the right at once
      return _live ??= ManageChannel(
        () => _api is TokenApi ? _api as TokenApi : null,
        onManageLost: _manageLost,
      );
    }
    return (api as TargetSource).targetChannel;
  }

  ManageChannel? _live;

  /// Whether this phone holds the bridge's management right (a separate token, granted by the owner's password).
  @override
  bool get unlocked => _api is ManageSource && (_api as ManageSource).canManage;

  /// The bridge does not know the management token any more (revoked in the web UI, password changed): forget it. The app token is
  /// judged by its own calls.
  Future<void> _manageLost() async {
    if (_disposed || !unlocked) return;
    // Like every other end of a token: only after the bridge, identified again, was asked to end it (a bridge that does not know it
    // says so, which is the goal); what it does not confirm stays flagged for the owner. The token is gone from the phone either way.
    try {
      await gateway.revokeAdmin(bridge);
    } on Object {
      await store.delete(Secret.adminToken, bridge.id);
    }
    try {
      _api = await gateway.open(bridge);
    } on Object {
      // the next refresh finds out
    }
    _notify();
  }

  /// Grants the management right after the owner typed the password (not stored, not kept). Null: done; else why not.
  @override
  Future<String?> unlock(String password) async {
    if (_api == null || busy.contains('unlock')) return 'busy';
    busy.add('unlock');
    _notify();
    try {
      // "Hi-Fi Bridge App K7M2": the tag tells this phone's entry from other phones' in the bridge's list of accesses.
      final tag = await store.installTag();
      await gateway.grantAdmin(bridge, password, 'Hi-Fi Bridge App $tag');
      _api = await gateway.open(bridge);
      return null;
    } on BridgeException catch (e) {
      if (e.failure == Failure.proxyLogin && e.code == 'sent') {
        return 'proxyLoginSent';
      }
      return e.failure == Failure.refused
          ? (e.code ?? 'refused')
          : e.failure.name;
    } finally {
      busy.remove('unlock');
      _notify();
    }
  }

  /// Gives the management right back: the bridge revokes the token, the phone forgets it. False when the bridge did not confirm.
  @override
  Future<bool> lock() async {
    if (_api == null || busy.contains('lock')) return false;
    busy.add('lock');
    _notify();
    try {
      final confirmed = await gateway.revokeAdmin(bridge);
      try {
        _api = await gateway.open(bridge);
      } on Object {
        // the next refresh finds out
      }
      return confirmed;
    } finally {
      busy.remove('lock');
      _notify();
    }
  }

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
  bool get stale =>
      status != null &&
      (error != null ||
          lastSuccess == null ||
          now().difference(lastSuccess!) > staleAfter);

  /// Controls need a fresh picture of the bridge.
  bool get controlsEnabled => signedIn && !stale && status != null;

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
    } on BridgeException catch (e) {
      actionError = e;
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
      final asks = fresh.pairing.requestId != null
          ? await api.pairingRequest()
          : null;
      final list = wantsDevices ? await api.devices() : null;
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
      // The answer has the bridge's shape, but a reverse proxy can send the
      // same, so it does not prove the token is revoked. Nothing is deleted or
      // sent anywhere: the app stops using the access and asks to sign in
      // again (which replaces and revokes the old tokens once the bridge has
      // proved its identity) or to sign out (which asks the same).
      _api = null;
      status = null;
      devices = null;
      system = null;
      request = null;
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

  /// The owner accepted a new certificate: the old secrets are dropped. The
  /// tokens are first revoked over the old pin, so nothing is ever sent to the
  /// new certificate. False when the bridge did not confirm that.
  Future<bool> trust(TrustPin pin) {
    final running = _trusting;
    if (running != null) {
      // Never "success" without the bridge's confirmation: the same decision
      // shares the answer of the one under way, another one waits its turn.
      if (_trustingPin!.sameAs(pin)) return running;
      return running.then((_) => trust(pin), onError: (_) => trust(pin));
    }
    final done = _trust(pin);
    _trusting = done;
    _trustingPin = pin;
    void release() {
      if (identical(_trusting, done)) {
        _trusting = null;
        _trustingPin = null;
      }
    }

    done.then((_) => release(), onError: (_) => release());
    return done;
  }

  Future<bool>? _trusting;
  TrustPin? _trustingPin;

  Future<bool> _trust(TrustPin pin) async {
    busy.add('trust');
    _generation++;
    _api = null;
    status = null;
    devices = null;
    system = null;
    request = null;
    _notify();
    var confirmed = false;
    try {
      try {
        confirmed = await gateway.signOut(bridge);
      } on Object {
        // The secrets are dropped by the save below in any case.
      }
      confirmed = await store.settleRevocation(
        bridge.id,
        confirmed,
        bridge.name,
      );
      // Only what was stored becomes the effective state: after a failed write
      // the last saved pin stays, and so does the warning about it.
      final next = bridge.copyWith(pin: pin);
      await store.save(next);
      bridge = next;
      _api =
          null; // a resume during the revocation may have reopened the old one
      error = null;
      actionError = null;
    } finally {
      // Also when the save fails: the screen must not stay busy.
      busy.remove('trust');
      _notify();
    }
    try {
      await widgets.publish(store);
    } on Object {
      // The widgets catch up with the next publish; the decision is made.
    }
    _notify();
    return confirmed;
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
    var confirmed = false;
    try {
      confirmed = await gateway.signOut(bridge);
    } on Object {
      // Nothing is known about the revocation.
    }
    confirmed = await store.settleRevocation(bridge.id, confirmed, bridge.name);
    _api = null;
    status = null;
    devices = null;
    system = null;
    request = null;
    error = null;
    try {
      await widgets.publish(store);
    } on Object {
      // The widgets catch up with the next publish; the answer must be shown.
    }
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
