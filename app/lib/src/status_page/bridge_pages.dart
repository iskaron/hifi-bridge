/// One page of the bridge's configuration and diagnostics by route, for both frames: the web build's shell (bridge_app.dart) and the
/// Android app's own bars (ui/). Which pages exist, what needs the management right and which models validate and send is decided here
/// once; the frames only draw the title and the way back.
library;

import 'package:flutter/foundation.dart' show kIsWeb;
import 'package:flutter/material.dart';

import '../target/manage_api.dart';
import '../target/target_api.dart';
import 'look.dart';
import 'manage_gate.dart';
import 'network_view.dart';
import 'port.dart';
import 'security_view.dart';
import 'settings_pages.dart';
import 'shell.dart';
import 'target_view.dart';
import 'update_view.dart';
import 'views.dart';

/// Routes of the settings sections that exist as pages: `/settings/<section>`.
String settingsRoute(String section) => '/settings/$section';

class BridgeRoutePage extends StatelessWidget {
  const BridgeRoutePage({
    super.key,
    required this.route,
    required this.port,
    required this.channel,
    required this.onGo,
    required this.onFlash,
    required this.onOpenClassic,
    this.onTargetFlash,
    this.onSignIn,
    this.manage,
    this.session = false,
    this.manageCard = true,
  });

  /// `/settings`, `/settings/<section>`, `/settings/target`, `/pairing`, `/system`, `/diagnostics`.
  final String route;
  final StatusPort port;
  final JsonChannel channel;

  /// Leaves for another route (the sub-pages' way back is `/settings`).
  final ValueChanged<String> onGo;
  final ValueChanged<Flash> onFlash;
  final ValueChanged<String> onOpenClassic;

  /// The target pages' messages sit above a long page; null: [onFlash].
  final ValueChanged<Flash>? onTargetFlash;
  final VoidCallback? onSignIn;

  /// The owner app: the management right is a separate permission of this phone. Null: the web build with its session.
  final ManageControl? manage;

  /// The web build's session may use every settings section.
  final bool session;

  /// Shows the card that gives the management right back under the security page (the app shows it on its settings page).
  final bool manageCard;

  /// The management pages work: a web session, or the app holds the management right.
  bool get _inSession => session || (manage?.unlocked ?? false);

  /// The app without the right: the management pages open, but as the request for it.
  bool get _isGated => !_inSession && manage != null;

  /// Pages that work only with the management right (every settings section but the playback target).
  static bool _needsManage(String route) =>
      route.startsWith('/settings/') && route != '/settings/target';

  /// System and diagnostics show what they can without the right and ask for it above the rest.
  Widget _withHint(Widget view) => _isGated
      ? Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            ManageGate(manage: manage!, onFlash: onFlash, compact: true),
            const SizedBox(height: rem),
            view,
          ],
        )
      : view;

  @override
  Widget build(BuildContext context) {
    final onTargetFlash = this.onTargetFlash ?? onFlash;
    return _isGated && _needsManage(route)
        ? ManageGate(manage: manage!, onFlash: onFlash)
        : switch (route) {
            '/settings/target' => TargetView(
              api: TargetApi(channel),
              onFlash: onTargetFlash,
              onBack: () => onGo('/settings'),
              systemBack: !kIsWeb,
            ),
            '/pairing' => PairingView(
              port: port,
              channel: channel,
              onFlash: onFlash,
              onSignIn: onSignIn,
            ),
            '/system' => _withHint(
              SystemView(
                key: ValueKey('system-$_inSession'),
                port: port,
                onSignIn: onSignIn,
                channel: _inSession ? channel : null,
              ),
            ),
            '/diagnostics' => _withHint(
              DiagnosticsView(
                key: ValueKey('diagnostics-$_inSession'),
                port: port,
                onFlash: onFlash,
                onOpenClassic: onOpenClassic,
                onSignIn: onSignIn,
                channel: _inSession ? channel : null,
              ),
            ),
            '/settings/security' => Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                SecurityView(
                  channel: channel,
                  onFlash: onFlash,
                  onBack: () => onGo('/settings'),
                  onOpenClassic: onOpenClassic,
                  onSignIn: onSignIn,
                ),
                if (manage != null && _inSession && manageCard) ...[
                  const SizedBox(height: rem),
                  ManageActiveCard(manage: manage!, onFlash: onFlash),
                ],
              ],
            ),
            '/settings/network' => NetworkView(
              channel: channel,
              onFlash: onFlash,
              onBack: () => onGo('/settings'),
            ),
            '/settings/update' => UpdateView(
              channel: channel,
              onFlash: onFlash,
              onBack: () => onGo('/settings'),
              onOpenClassic: onOpenClassic,
            ),
            '/settings/backup' => BackupView(
              channel: channel,
              onFlash: onFlash,
              onBack: () => onGo('/settings'),
              onOpenClassic: onOpenClassic,
            ),
            final r when r.startsWith('/settings/') => SettingsSectionView(
              key: ValueKey(r),
              section: r.substring('/settings/'.length),
              channel: channel,
              onFlash: onFlash,
              onBack: () => onGo('/settings'),
              onOpenClassic: onOpenClassic,
              onSignIn: onSignIn,
            ),
            _ => SettingsView(
              sections: _inSession || _isGated
                  ? {...flutterSections, ...sessionSections}
                  : flutterSections,
              onOpenSection: (n) => onGo('/settings/$n'),
              onOpenClassic: onOpenClassic,
            ),
          };
  }
}
