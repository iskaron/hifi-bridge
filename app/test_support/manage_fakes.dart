// Stand-ins for the management tests: the management control, the scripted bridge with file endpoints, the locked channel and the
// file platform. Test only.
import 'dart:async';
import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:hifi_bridge/src/status_page/files.dart';
import 'package:hifi_bridge/src/target/manage_api.dart';
import 'package:hifi_bridge/src/target/target_api.dart';

import 'fake_bridge.dart' as scripted;

class ManageStub extends ChangeNotifier implements ManageControl {
  ManageStub({bool unlocked = false}) : unlockedNow = unlocked;
  bool unlockedNow;
  final asked = <String>[];
  String? answer;
  int revoked = 0;

  void ping() => notifyListeners();

  @override
  bool get unlocked => unlockedNow;

  @override
  Future<String?> unlock(String password) async {
    asked.add(password);
    if (answer == null) unlockedNow = true;
    notifyListeners();
    return answer;
  }

  @override
  Future<bool> lock() async {
    revoked++;
    unlockedNow = false;
    notifyListeners();
    return true;
  }
}

/// The scripted bridge, with the file endpoints of the management right.
class UploaderStub extends scripted.FakeBridge implements UploadChannel {
  final uploads = <(String, int, String?)>[];
  (int, Map<String, Object?>) uploadAnswer = (
    200,
    {'ok': true, 'version': '0.4.0'},
  );
  Map<String, Object?> importAnswer = {
    'ok': true,
    'changed': 3,
    'skipped': <String>[],
    'secrets': <String>[],
    'signed_out': false,
  };

  @override
  bool get canManage => true;

  @override
  Future<JsonReply> call(String path, [Map<String, Object?>? body]) async {
    if (path == 'backup/import') {
      calls.add('POST $path');
      (bodies[path] ??= []).add(body!);
      return JsonReply(200, jsonEncode(importAnswer));
    }
    return super.call(path, body);
  }

  @override
  Future<JsonReply> upload(
    String path,
    Stream<List<int>> data,
    int length, {
    String? fileName,
    void Function(int sent)? onProgress,
  }) async {
    var sent = 0;
    await for (final chunk in data) {
      sent += chunk.length;
      onProgress?.call(sent);
    }
    uploads.add((path, length, fileName));
    return JsonReply(uploadAnswer.$1, jsonEncode(uploadAnswer.$2));
  }
}

/// What a page gets before the right is held: the bridge's own refusal, with no request.
class LockedStub implements JsonChannel {
  LockedStub(this.inner);
  final scripted.FakeBridge inner;
  @override
  Future<JsonReply> call(String path, [Map<String, Object?>? body]) {
    if (isManagePath(path)) {
      return Future.value(
        const JsonReply(403, '{"error":"scope","required":"admin"}'),
      );
    }
    return inner.call(path, body);
  }
}

class FilesStub implements FilePlatform {
  PickedFile? next;
  String? problem;
  String text = '{}';
  bool notText = false, cancelSave = false;
  final discarded = <String>[];
  final saved = <(String, String, String)>[];

  @override
  Future<PickedFile?> pick({
    required int maxBytes,
    List<String> types = const [],
  }) async {
    if (problem != null) throw FileProblem(problem!);
    final f = next;
    next = null;
    return f;
  }

  @override
  Stream<List<int>> open(PickedFile file) =>
      Stream.fromIterable([List<int>.filled(file.size, 1)]);

  @override
  Future<String> readText(PickedFile file) async {
    if (notText) throw const FormatException('not text');
    return text;
  }

  @override
  Future<bool> saveText(String name, String mime, String text) async {
    if (problem != null) throw FileProblem(problem!);
    if (cancelSave) return false;
    saved.add((name, mime, text));
    return true;
  }

  @override
  Future<void> discard(PickedFile file) async => discarded.add(file.path);
}
