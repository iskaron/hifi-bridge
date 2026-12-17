import 'dart:async';

import 'package:nsd/nsd.dart' as nsd;

class FoundBridge {
  const FoundBridge(this.name, this.host, this.port);
  final String name;
  final String host;
  final int port;
}

/// The bridge announces the generic `_https._tcp` type; its instance name is
/// "Hi-Fi Bridge (`<device name>`)". A name proves nothing: trust comes from the
/// certificate only.
const String serviceType = '_https._tcp';
const String instancePrefix = 'Hi-Fi Bridge';

FoundBridge? foundBridge({
  String? name,
  String? host,
  int? port,
  String? address,
}) {
  var target = address ?? host;
  if (name == null || !name.startsWith(instancePrefix)) return null;
  if (target == null || port == null || port < 1) return null;
  if (target.endsWith('.')) target = target.substring(0, target.length - 1);
  return FoundBridge(name, target, port);
}

abstract class Discovery {
  /// Emits the current list while somebody listens.
  Stream<List<FoundBridge>> watch();
}

class NsdDiscovery implements Discovery {
  @override
  Stream<List<FoundBridge>> watch() {
    nsd.Discovery? running;
    var cancelled = false;
    late final StreamController<List<FoundBridge>> controller;
    void publish() {
      final list = <FoundBridge>[];
      for (final s in running?.services ?? const <nsd.Service>[]) {
        final addresses = s.addresses;
        final f = foundBridge(
          name: s.name,
          host: s.host,
          port: s.port,
          address: addresses == null || addresses.isEmpty
              ? null
              : addresses.first.address,
        );
        if (f != null) list.add(f);
      }
      if (!cancelled) controller.add(list);
    }

    controller = StreamController<List<FoundBridge>>(
      onListen: () async {
        try {
          final d = await nsd.startDiscovery(
            serviceType,
            ipLookupType: nsd.IpLookupType.v4,
          );
          if (cancelled) {
            await nsd.stopDiscovery(d);
            return;
          }
          running = d..addListener(publish);
          publish();
        } catch (e) {
          if (!cancelled) controller.addError(e);
        }
      },
      onCancel: () async {
        cancelled = true;
        final d = running;
        running = null;
        if (d != null) {
          d.removeListener(publish);
          await nsd.stopDiscovery(d);
        }
      },
    );
    return controller.stream;
  }
}
