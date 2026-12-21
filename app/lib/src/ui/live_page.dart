/// The app's entry to the shared bridge UI (status, pairing, settings,
/// diagnostics, system in the web UI's design) over the app's own token
/// channel: pinned TLS, token and proxy rules stay those of every other call.
library;

import 'package:flutter/material.dart';

import '../status_page/bridge_app.dart';
import '../status_page/live_port.dart';
import '../target/target_api.dart';

class LivePage extends StatefulWidget {
  const LivePage({super.key, required this.channel, required this.baseUrl});
  final JsonChannel channel;

  /// `https://host:port`: the bridge's classic pages (fallback for sections
  /// that have no page in the shared UI yet) are named there, to open in a browser.
  final String baseUrl;

  @override
  State<LivePage> createState() => _LivePageState();
}

class _LivePageState extends State<LivePage> {
  late final LiveStatusPort _port = LiveStatusPort(widget.channel);

  @override
  void dispose() {
    _port.dispose();
    super.dispose();
  }

  void _classic(String path) {
    final url = path.startsWith('http') ? path : '${widget.baseUrl}$path';
    showDialog<void>(
      context: context,
      builder: (ctx) => AlertDialog(
        content: SelectableText(url, key: const ValueKey('classic-url')),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx),
            child: Text(MaterialLocalizations.of(ctx).okButtonLabel),
          ),
        ],
      ),
    );
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(toolbarHeight: 44, title: const Text('Hi-Fi Bridge')),
    body: SafeArea(
      child: BridgeApp(
        port: _port,
        channel: widget.channel,
        onOpenClassic: _classic,
      ),
    ),
  );
}
