import 'package:flutter/material.dart';

import '../controller.dart';
import '../l10n.dart';
import '../status.dart';
import '../status_page/bridge_pages.dart';
import 'bridge_session.dart';
import 'common.dart';
import 'native_pages.dart';

String uptime(num seconds) {
  final d = seconds ~/ 86400, h = seconds % 86400 ~/ 3600;
  final m = seconds % 3600 ~/ 60;
  return d > 0 ? '${d}d ${h}h' : '${h}h ${m}min';
}

class SystemPage extends StatelessWidget {
  const SystemPage({
    super.key,
    required this.controller,
    required this.top,
    this.session,
  });
  final BridgeController controller;
  final List<Widget> top;

  /// The shared pages of this bridge; null while it has none (diagnostics are then not offered).
  final BridgeSession? session;

  @override
  Widget build(BuildContext context) {
    final s = S.of(context);
    final status = controller.status!;
    final info = controller.system;
    final bridge = controller.bridge;
    Widget row(String label, String? value) => MergeSemantics(
      child: Padding(
        padding: const EdgeInsets.symmetric(vertical: 6),
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Expanded(child: Text(s(label))),
            const SizedBox(width: 12),
            Expanded(
              child: Text(
                value ?? '—',
                textAlign: TextAlign.end,
                style: const TextStyle(fontWeight: FontWeight.w600),
              ),
            ),
          ],
        ),
      ),
    );
    String? unit(num? v, String u) => v == null ? null : '${v.round()} $u';
    return CardColumns(
      top: top,
      onRefresh: controller.refresh,
      cards: [
        Section(
          title: s('system.title'),
          icon: Icons.memory,
          child: Column(
            children: [
              row('system.version', status.version),
              row(
                'system.uptime',
                info?.uptimeS == null ? null : uptime(info!.uptimeS!),
              ),
              row('system.cpu', unit(info?.cpuPercent, '%')),
              row('system.temperature', unit(info?.temperatureC, '°C')),
              row('system.memory', unit(info?.memoryPercent, '%')),
              row('system.storage', unit(info?.storagePercent, '%')),
              row('system.audio', info?.audioStack),
            ],
          ),
        ),
        Section(
          title: s('system.connection'),
          icon: Icons.lan_outlined,
          child: Column(
            children: [
              row('system.address', '${bridge.host}:${bridge.port}'),
              row('system.trust', s('system.trust.${bridge.pin.kind.name}')),
              row('system.backend', s('backend.${status.backend.name}')),
              if (status.backend == Backend.lyrion)
                row('system.lyrion', status.lyrionServer),
              row('target', status.target),
            ],
          ),
        ),
        if (session != null)
          // Diagnostics with the log, the Lyrion check, the test tone and the diagnostics file: the shared page in the app's design.
          NativeScope(
            child: _UsesSession(
              session: session!,
              child: BridgeRoutePage(
                route: '/diagnostics',
                port: session!.port,
                channel: session!.channel,
                manage: session!.manage,
                onGo: (_) {},
                onFlash: (f) => showFlash(context, f),
                onOpenClassic: (_) {},
                manageCard: false,
              ),
            ),
          ),
      ],
    );
  }
}

/// Keeps the polling of the shared pages' port on while the page is shown.
class _UsesSession extends StatefulWidget {
  const _UsesSession({required this.session, required this.child});
  final BridgeSession session;
  final Widget child;

  @override
  State<_UsesSession> createState() => _UsesSessionState();
}

class _UsesSessionState extends State<_UsesSession> {
  late final VoidCallback _release;

  @override
  void initState() {
    super.initState();
    _release = widget.session.use();
  }

  @override
  void dispose() {
    _release();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => widget.child;
}
