/// What the shared bridge UI knows of the owner app's management right, without any platform code (the web build compiles this too):
/// the channel that can also send a file, the control to unlock or give back the right, and which calls go with which token.
library;

import 'package:flutter/foundation.dart' show ChangeNotifier, Listenable;

import 'target_api.dart';

/// A channel that can also send a file as the request body.
abstract interface class UploadChannel implements JsonChannel {
  /// Streams [data] ([length] bytes) as the body of POST [path]; the answer as it is.
  Future<JsonReply> upload(
    String path,
    Stream<List<int>> data,
    int length, {
    String? fileName,
    void Function(int sent)? onProgress,
  });

  /// Whether this channel holds the management right.
  bool get canManage;
}

/// What the shared bridge UI needs to offer the management right: whether this phone holds it, asking for it with the owner password
/// (null: granted, else the reason: a code of the bridge or the failure name) and giving it back (true: the bridge confirmed).
abstract interface class ManageControl implements Listenable {
  bool get unlocked;
  Future<String?> unlock(String password);
  Future<bool> lock();
}

/// Paths the app token (not the management token) serves: first path segment.
const Set<String> appTokenRoots = {
  'status',
  'system',
  'audio',
  'pairing',
  'devices',
  'playback',
  'lyrion',
  'dlna',
};

/// `system/details` belongs to the management side although `system` does not.
bool isManagePath(String path) {
  final parts = path.split('/');
  if (parts.first == 'system') return parts.length > 1;
  return !appTokenRoots.contains(parts.first);
}

/// [ManageControl] that tells its listeners only when the right is gained or lost, not at every refresh of the thing it wraps (the
/// app's controller notifies every few seconds).
class DistinctManage extends ChangeNotifier implements ManageControl {
  DistinctManage(this._inner) : _last = _inner.unlocked {
    _inner.addListener(_changed);
  }
  final ManageControl _inner;
  bool _last;

  void _changed() {
    if (_inner.unlocked == _last) return;
    _last = _inner.unlocked;
    notifyListeners();
  }

  @override
  bool get unlocked => _inner.unlocked;
  @override
  Future<String?> unlock(String password) => _inner.unlock(password);
  @override
  Future<bool> lock() => _inner.lock();

  @override
  void dispose() {
    _inner.removeListener(_changed);
    super.dispose();
  }
}
