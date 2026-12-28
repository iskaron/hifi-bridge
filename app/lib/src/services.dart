import 'discovery.dart';
import 'gateway.dart';
import 'store.dart';
import 'widget_sync.dart';

/// What the screens depend on; tests replace the network and platform parts.
class Services {
  Services({
    required this.store,
    required this.discovery,
    required this.gateway,
    required this.widgets,
    this.now = DateTime.now,
    this.demo = false,
  });

  final BridgeStore store;
  final Discovery discovery;
  final BridgeGateway gateway;
  final WidgetSync widgets;
  final DateTime Function() now;

  /// True only for the in-memory demo (lib/src/demo): the screens then show that nothing is real.
  final bool demo;
}
