/// The shared bridge UI (Android app and web build): the classic web UI's
/// frame and pages as Flutter widgets - status, pairing, settings,
/// diagnostics, system - over one [LiveStatusPort]. "Playback target" is the
/// existing target page. Sections without a Flutter page open the classic
/// page of the bridge (the fallback that always stays).
library;

import 'package:flutter/foundation.dart' show kIsWeb;
import 'package:flutter/material.dart';

import '../target/target_api.dart';
import '../theming.dart';
import 'look.dart';
import 'port.dart';
import 'network_view.dart';
import 'security_view.dart';
import 'target_view.dart';
import 'update_view.dart';
import 'settings_pages.dart';
import 'shell.dart';
import 'status_page.dart';
import 'views.dart';

class BridgeApp extends StatefulWidget {
  const BridgeApp({
    super.key,
    required this.port,
    required this.channel,
    required this.onOpenClassic,
    this.onLogout,
    this.onSignIn,
    this.initialRoute = '/',
    this.sessionSettings = false,
  });

  final StatusPort port;

  /// The channel of [port]'s bridge, for the pages that call more functions.
  final JsonChannel channel;

  /// A path of the classic UI (`/settings/mqtt`) or an absolute URL.
  final ValueChanged<String> onOpenClassic;

  /// Null hides "Log out" (the app).
  final VoidCallback? onLogout;

  /// Sign in again (web: the bridge's login page); null: no such button.
  final VoidCallback? onSignIn;
  final String initialRoute;

  /// The web build's session may use `settings/<section>`; an app token may not.
  final bool sessionSettings;

  @override
  State<BridgeApp> createState() => _BridgeAppState();
}

class _BridgeAppState extends State<BridgeApp> with WidgetsBindingObserver {
  late String _route = widget.initialRoute;
  Flash? _flash;
  final _scroll = ScrollController();

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    widget.port.setActive(_foreground(WidgetsBinding.instance.lifecycleState));
  }

  static bool _foreground(AppLifecycleState? s) =>
      s == null || s == AppLifecycleState.resumed;

  /// One polling switch for every page: off in the background.
  @override
  void didChangeAppLifecycleState(AppLifecycleState state) =>
      widget.port.setActive(_foreground(state));

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    widget.port.setActive(false);
    _scroll.dispose();
    super.dispose();
  }

  void _go(String route) {
    if (route.startsWith('http')) {
      widget.onOpenClassic(route);
    } else if (const {
          '/',
          '/pairing',
          '/settings',
          '/diagnostics',
          '/system',
          '/settings/target',
        }.contains(route) ||
        (widget.sessionSettings &&
            route.startsWith('/settings/') &&
            sessionSections.contains(route.substring('/settings/'.length)))) {
      setState(() {
        _route = route;
        _flash = null;
      });
    } else {
      widget.onOpenClassic(route);
    }
  }

  void _flashMessage(Flash f) => setState(() => _flash = f);

  /// The target pages' messages sit above a long page: show them.
  void _targetFlash(Flash f) {
    _flashMessage(f);
    if (_scroll.hasClients) _scroll.jumpTo(0);
  }

  @override
  Widget build(BuildContext context) {
    final data = widget.port.hasData ? widget.port.data : null;
    final brightness = Theme.of(context).brightness;
    final lang = Localizations.localeOf(context).languageCode == 'en'
        ? 'en'
        : 'de';
    final look = WebLook(ThemeSpec.builtIn('spectrum'), brightness, lang: lang);
    return WebLookScope(
      look: look,
      child: Builder(
        builder: (context) {
          if (_route == '/') {
            return StatusScreen(
              port: widget.port,
              onNavigate: _go,
              onLogout: widget.onLogout,
              onSignIn: widget.onSignIn,
              managesLifecycle: false,
            );
          }
          // Not the status page: one frame, the view as its child.
          return ListenableBuilder(
            listenable: widget.port,
            builder: (context, _) {
              final d = widget.port.hasData ? widget.port.data : data;
              return BridgeWebShell(
                active: _route.startsWith('/settings') ? '/settings' : _route,
                deviceName: d?.deviceName ?? productName,
                version: d?.status.version ?? '',
                onNavigate: _go,
                onLogout: widget.onLogout,
                flash: _flash,
                scrollController: _scroll,
                child: switch (_route) {
                  '/settings/target' => TargetView(
                    api: TargetApi(widget.channel),
                    onFlash: _targetFlash,
                    onBack: () => _go('/settings'),
                    systemBack: !kIsWeb,
                  ),
                  '/pairing' => PairingView(
                    port: widget.port,
                    channel: widget.channel,
                    onFlash: _flashMessage,
                    onSignIn: widget.onSignIn,
                  ),
                  '/system' => SystemView(
                    port: widget.port,
                    onSignIn: widget.onSignIn,
                    channel: widget.sessionSettings ? widget.channel : null,
                  ),
                  '/diagnostics' => DiagnosticsView(
                    port: widget.port,
                    onFlash: _flashMessage,
                    onOpenClassic: widget.onOpenClassic,
                    onSignIn: widget.onSignIn,
                    channel: widget.sessionSettings ? widget.channel : null,
                  ),
                  '/settings/security' => SecurityView(
                    channel: widget.channel,
                    onFlash: _flashMessage,
                    onBack: () => _go('/settings'),
                    onOpenClassic: widget.onOpenClassic,
                    onSignIn: widget.onSignIn,
                  ),
                  '/settings/network' => NetworkView(
                    channel: widget.channel,
                    onFlash: _flashMessage,
                    onBack: () => _go('/settings'),
                  ),
                  '/settings/update' => UpdateView(
                    channel: widget.channel,
                    onFlash: _flashMessage,
                    onBack: () => _go('/settings'),
                    onOpenClassic: widget.onOpenClassic,
                  ),
                  '/settings/backup' => BackupView(
                    channel: widget.channel,
                    onFlash: _flashMessage,
                    onBack: () => _go('/settings'),
                    onOpenClassic: widget.onOpenClassic,
                  ),
                  final r when r.startsWith('/settings/') =>
                    SettingsSectionView(
                      key: ValueKey(r),
                      section: r.substring('/settings/'.length),
                      channel: widget.channel,
                      onFlash: _flashMessage,
                      onBack: () => _go('/settings'),
                      onOpenClassic: widget.onOpenClassic,
                      onSignIn: widget.onSignIn,
                    ),
                  _ => SettingsView(
                    sections: widget.sessionSettings
                        ? {...flutterSections, ...sessionSections}
                        : flutterSections,
                    onOpenSection: (n) => _go('/settings/$n'),
                    onOpenClassic: widget.onOpenClassic,
                  ),
                },
              );
            },
          );
        },
      ),
    );
  }
}
