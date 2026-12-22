import 'dart:convert';
import 'dart:io';

import 'package:flutter/services.dart';

import 'files.dart';

const MethodChannel _channel = MethodChannel(
  'net.cativa.apps.hifi_bridge/files',
);

/// Android: FileActions.kt. Elsewhere (no such channel) there are no file actions.
FilePlatform? createFilePlatform() =>
    Platform.isAndroid ? const ChannelFiles() : null;

class ChannelFiles implements FilePlatform {
  const ChannelFiles();

  Future<T?> _call<T>(String method, Map<String, Object?> args) async {
    try {
      return await _channel.invokeMethod<T>(method, args);
    } on MissingPluginException {
      throw const FileProblem('unsupported');
    } on PlatformException catch (e) {
      throw FileProblem(switch (e.code) {
        'too_large' => 'too_large',
        'busy' => 'busy',
        'unwritable' => 'unwritable',
        'no_picker' => 'unsupported',
        _ => 'unreadable',
      });
    }
  }

  @override
  Future<PickedFile?> pick({
    required int maxBytes,
    List<String> types = const [],
  }) async {
    final r = await _call<Map<Object?, Object?>>('pick', {
      'types': types,
      'maxBytes': maxBytes,
    });
    if (r == null) return null;
    final path = r['path'], name = r['name'], size = r['size'];
    if (path is! String || name is! String || size is! int) {
      throw const FileProblem('unreadable');
    }
    return PickedFile(path, name, size);
  }

  @override
  Stream<List<int>> open(PickedFile file) => File(file.path).openRead();

  @override
  Future<String> readText(PickedFile file) async =>
      utf8.decode(await File(file.path).readAsBytes());

  @override
  Future<bool> saveText(String name, String mime, String text) async =>
      await _call<bool>('save', {'name': name, 'mime': mime, 'text': text}) ??
      false;

  @override
  Future<void> discard(PickedFile file) async {
    try {
      await _call<bool>('discard', {'path': file.path});
    } on FileProblem {
      // the sweep at the next start removes it
    }
  }
}
