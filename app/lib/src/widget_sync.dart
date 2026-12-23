/// Hands the Android home screen widgets what they need. The widgets keep
/// their own Keystore-encrypted copy and only get the reduced widget token.
library;

import 'dart:convert';

import 'package:flutter/services.dart';

import 'status.dart';
import 'store.dart';

const MethodChannel widgetChannel = MethodChannel(
  'net.cativa.apps.hifi_bridge/widgets',
);

abstract class WidgetSync {
  Future<void> publish(BridgeStore store);
  Future<void> snapshot(String id, BridgeStatus status, DateTime at);

  /// The colours of the selected theme.
  Future<void> theme(String palette);
}

/// The bridges a widget may use, as plain data.
Future<String> widgetConfig(BridgeStore store) async {
  final out = <Map<String, Object?>>[];
  for (final b in await store.bridges()) {
    final token = await store.read(Secret.widgetToken, b.id);
    final proxy = token == null ? null : await store.proxy(b.id);
    out.add({
      'id': b.id,
      'name': b.name,
      'host': b.host,
      'port': b.port,
      'pinKind': b.pin.kind.name,
      'pinSha256': b.pin.sha256,
      'caPem': b.pin.caPem,
      'bridgeId': b.bridgeId,
      'token': token,
      'authorization': proxy?.header,
    });
  }
  return jsonEncode(out);
}

class ChannelWidgetSync implements WidgetSync {
  const ChannelWidgetSync();

  Future<void> _call(String method, Object argument) async {
    try {
      await widgetChannel.invokeMethod<void>(method, argument);
    } on MissingPluginException {
      // iOS: there are no widgets.
    } on PlatformException {
      // The widgets keep their last state and show its age.
    }
  }

  @override
  Future<void> theme(String palette) => _call('theme', palette);

  @override
  Future<void> publish(BridgeStore store) async =>
      _call('publish', await widgetConfig(store));

  @override
  Future<void> snapshot(String id, BridgeStatus status, DateTime at) => _call(
    'snapshot',
    jsonEncode({
      'id': id,
      'at': at.millisecondsSinceEpoch,
      'headline': status.headline,
      'audioAllowed': status.audioAllowed,
      'nowPlaying': status.nowPlaying,
      'connectedDevice': status.connectedDevice,
      'name': status.name,
    }),
  );
}
