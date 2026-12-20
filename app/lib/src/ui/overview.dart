import 'package:flutter/material.dart';

import '../controller.dart';
import '../l10n.dart';
import '../status.dart';
import 'common.dart';

(IconData, Color Function(ColorScheme)) headlineStyle(String headline) =>
    switch (headline) {
      'playing' => (Icons.graphic_eq, (c) => c.primaryContainer),
      'ready' => (Icons.check_circle_outline, (c) => c.secondaryContainer),
      'connected' => (Icons.bluetooth_connected, (c) => c.secondaryContainer),
      'paused' => (Icons.pause_circle_outline, (c) => c.secondaryContainer),
      'waiting_for_target' => (Icons.hourglass_top, (c) => c.tertiaryContainer),
      'audio_disabled' => (
        Icons.volume_off_outlined,
        (c) => c.tertiaryContainer,
      ),
      _ => (Icons.error_outline, (c) => c.errorContainer),
    };

/// Now Playing, connected phone and target.
class HeroCard extends StatelessWidget {
  const HeroCard({super.key, required this.status, required this.stale});
  final BridgeStatus status;
  final bool stale;

  @override
  Widget build(BuildContext context) {
    final s = S.of(context);
    final theme = Theme.of(context);
    final colors = theme.colorScheme;
    final (icon, background) = headlineStyle(status.headline);
    final fill = stale ? colors.surfaceContainerHighest : background(colors);
    final on = ThemeData.estimateBrightnessForColor(fill) == Brightness.dark
        ? Colors.white
        : Colors.black87;
    Widget line(IconData i, String label, String value) => Padding(
      padding: const EdgeInsets.only(top: 12),
      child: MergeSemantics(
        child: Row(
          children: [
            Icon(i, color: on, size: 20),
            const SizedBox(width: 12),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    label,
                    style: theme.textTheme.labelSmall?.copyWith(color: on),
                  ),
                  Text(
                    value,
                    style: theme.textTheme.bodyLarge?.copyWith(color: on),
                  ),
                ],
              ),
            ),
          ],
        ),
      ),
    );
    return Card(
      color: fill,
      child: Padding(
        padding: const EdgeInsets.all(24),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Icon(icon, color: on, size: 28),
                const SizedBox(width: 12),
                Expanded(
                  child: Text(
                    s.bridge('headline', status.headline),
                    style: theme.textTheme.titleLarge?.copyWith(color: on),
                  ),
                ),
              ],
            ),
            const SizedBox(height: 20),
            Text(
              s('now.title'),
              style: theme.textTheme.labelMedium?.copyWith(color: on),
            ),
            const SizedBox(height: 4),
            Text(
              status.nowPlaying ?? s('now.nothing'),
              maxLines: 3,
              overflow: TextOverflow.ellipsis,
              style: theme.textTheme.headlineSmall?.copyWith(
                color: on,
                fontWeight: FontWeight.w600,
              ),
            ),
            const SizedBox(height: 8),
            line(
              Icons.smartphone,
              s('phone.connected'),
              status.connectedDevice ?? s('phone.none'),
            ),
            if (status.target != null)
              line(
                Icons.speaker_group_outlined,
                s('target'),
                '${status.target!} · ${s('backend.${status.backend.name}')}',
              ),
          ],
        ),
      ),
    );
  }
}

class Overview extends StatelessWidget {
  const Overview({
    super.key,
    required this.controller,
    required this.top,
    required this.onPairing,
  });
  final BridgeController controller;
  final List<Widget> top;
  final VoidCallback onPairing;

  @override
  Widget build(BuildContext context) {
    final s = S.of(context);
    final colors = Theme.of(context).colorScheme;
    final status = controller.status!;
    final allowed = status.audioAllowed;
    final busy = controller.busy.contains('audio');
    return CardColumns(
      top: top,
      onRefresh: controller.refresh,
      cards: [
        HeroCard(status: status, stale: controller.stale),
        Card(
          child: SwitchListTile(
            key: const Key('audioSwitch'),
            contentPadding: const EdgeInsets.symmetric(
              horizontal: 20,
              vertical: 8,
            ),
            secondary: busy
                ? const SizedBox.square(
                    dimension: 24,
                    child: CircularProgressIndicator(strokeWidth: 3),
                  )
                : Icon(allowed == false ? Icons.volume_off : Icons.volume_up),
            title: Text(s('audio.title')),
            subtitle: Text(
              s(switch (allowed) {
                true => 'audio.allowed',
                false => 'audio.blocked',
                null => 'audio.unknown',
              }),
            ),
            // Shows what the bridge reports, not what was tapped.
            value: allowed ?? false,
            onChanged: controller.controlsEnabled && allowed != null && !busy
                ? controller.setAudio
                : null,
          ),
        ),
        Section(
          title: s('health.title'),
          icon: Icons.monitor_heart_outlined,
          // An old "everything works" says nothing about now.
          child: controller.stale
              ? Text(s('health.unknown'))
              : status.degraded.isEmpty
              ? Row(
                  children: [
                    Icon(Icons.check_circle, color: colors.primary),
                    const SizedBox(width: 12),
                    Expanded(child: Text(s('health.ok'))),
                  ],
                )
              : Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(s('health.problems', {'n': status.degraded.length})),
                    for (final d in status.degraded)
                      Padding(
                        padding: const EdgeInsets.only(top: 8),
                        child: Row(
                          children: [
                            Icon(Icons.warning_amber, color: colors.error),
                            const SizedBox(width: 12),
                            Expanded(child: Text(s.bridge('degraded', d))),
                          ],
                        ),
                      ),
                  ],
                ),
        ),
        Section(
          title: s('pairing.title'),
          icon: Icons.bluetooth_searching,
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                status.pairing.open
                    ? s('pairing.open', {
                        'name': status.name ?? '',
                        's': status.pairing.remainingS,
                      })
                    : s('pairing.closed'),
              ),
              const SizedBox(height: 12),
              FilledButton.tonalIcon(
                onPressed: onPairing,
                icon: const Icon(Icons.add_link),
                label: Text(s('nav.devices')),
              ),
            ],
          ),
        ),
      ],
    );
  }
}
