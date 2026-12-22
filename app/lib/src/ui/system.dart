import 'package:flutter/material.dart';

import '../controller.dart';
import '../l10n.dart';
import '../status.dart';
import '../status_page/target_view.dart';
import 'live_page.dart';
import 'common.dart';

String uptime(num seconds) {
  final d = seconds ~/ 86400, h = seconds % 86400 ~/ 3600;
  final m = seconds % 3600 ~/ 60;
  return d > 0 ? '${d}d ${h}h' : '${h}h ${m}min';
}

class SystemPage extends StatelessWidget {
  const SystemPage({super.key, required this.controller, required this.top});
  final BridgeController controller;
  final List<Widget> top;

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
        if (controller.liveChannel case final channel?)
          Section(
            title: s('system.live'),
            icon: Icons.dashboard_outlined,
            child: Align(
              alignment: Alignment.centerLeft,
              child: OutlinedButton(
                key: const ValueKey('open-live'),
                onPressed: () => Navigator.of(context).push(
                  MaterialPageRoute<void>(
                    builder: (_) => LivePage(
                      channel: channel,
                      manage: controller,
                      baseUrl: 'https://${bridge.host}:${bridge.port}',
                    ),
                  ),
                ),
                child: Text(s('system.live.open')),
              ),
            ),
          ),
        if (controller.targetApi case final api?)
          Section(
            title: s('system.target_settings'),
            icon: Icons.speaker_group_outlined,
            child: Align(
              alignment: Alignment.centerLeft,
              child: OutlinedButton(
                key: const ValueKey('open-target'),
                onPressed: () => Navigator.of(context).push(
                  MaterialPageRoute<void>(
                    builder: (_) => TargetShellPage(
                      api: api,
                      deviceName: bridge.name,
                      version: status.version,
                    ),
                  ),
                ),
                child: Text(s('system.target_settings.open')),
              ),
            ),
          ),
      ],
    );
  }
}
