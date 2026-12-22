/// The app's entry to the shared bridge UI (status, pairing, settings,
/// diagnostics, system in the web UI's design) over the app's own token
/// channel: pinned TLS, token and proxy rules stay those of every other call.
library;

import 'package:flutter/material.dart';

import '../status_page/bridge_app.dart';
import '../status_page/live_port.dart';
import '../target/manage_api.dart';
import '../target/target_api.dart';

class LivePage extends StatefulWidget {
  const LivePage({
    super.key,
    required this.channel,
    required this.baseUrl,
    this.manage,
  });
  final JsonChannel channel;

  /// The management right of this phone for this bridge: the pages that need it ask for it (the owner password, once).
  final ManageControl? manage;

  /// `https://host:port`: the bridge's classic pages (fallback for sections
  /// that have no page in the shared UI yet) are named there, to open in a browser.
  final String baseUrl;

  @override
  State<LivePage> createState() => _LivePageState();
}

class _LivePageState extends State<LivePage> {
  late final ManageControl? _manage = widget.manage == null
      ? null
      : DistinctManage(widget.manage!);
  late final LiveStatusPort _port = LiveStatusPort(
    widget.channel,
    testSoundAvailable: _manage?.unlocked ?? false,
  );

  @override
  void initState() {
    super.initState();
    _manage?.addListener(_manageChanged);
  }

  void _manageChanged() {
    _port.testSoundAvailable = _manage?.unlocked ?? false;
  }

  @override
  void dispose() {
    _manage?.removeListener(_manageChanged);
    (_manage as DistinctManage?)?.dispose();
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
        manage: _manage,
      ),
    ),
  );
}
