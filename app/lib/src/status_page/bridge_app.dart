/// The shared bridge UI (Android app and web build): the classic web UI's
/// frame and pages as Flutter widgets - status, pairing, settings,
/// diagnostics, system - over one [LiveStatusPort]. "Playback target" is the
/// existing target page. Sections without a Flutter page open the classic
/// page of the bridge (the fallback that always stays).
library;

import 'package:flutter/foundation.dart' show kIsWeb;
import 'package:flutter/material.dart';

import '../target/manage_api.dart';
import '../target/target_api.dart';
import '../theming.dart';
import 'look.dart';
import 'manage_gate.dart';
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
    this.manage,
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

  /// The owner app: the management right is a separate permission of this phone ([ManageControl]). While it is not held the
  /// management pages ask for it (the owner password, once); once it is held they work exactly as in the web build.
  final ManageControl? manage;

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
    _quiet.dispose();
    _scroll.dispose();
    super.dispose();
  }

  /// The management pages work: a web session, or the app holds the management right.
  bool get _session =>
      widget.sessionSettings || (widget.manage?.unlocked ?? false);

  /// The app without the right: the management pages open, but as the request for it.
  bool get _gated => !_session && widget.manage != null;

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
        ((_session || _gated) &&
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

  void _flashMessage(Flash f) {
    if (mounted) setState(() => _flash = f);
  }

  /// Pages that work only with the management right (every settings section but the playback target).
  static bool _needsManage(String route) =>
      route.startsWith('/settings/') && route != '/settings/target';

  /// System and diagnostics show what they can without the right and ask for it above the rest.
  Widget _withHint(Widget view) => _gated
      ? Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            ManageGate(
              manage: widget.manage!,
              onFlash: _flashMessage,
              compact: true,
            ),
            const SizedBox(height: rem),
            view,
          ],
        )
      : view;

  /// The target pages' messages sit above a long page: show them.
  void _targetFlash(Flash f) {
    _flashMessage(f);
    if (_scroll.hasClients) _scroll.jumpTo(0);
  }

  final _quiet = ValueNotifier<int>(0);

  /// Unlocking or giving back the management right changes what every page offers.
  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: widget.manage ?? _quiet,
    builder: (context, _) => _page(context),
  );

  Widget _page(BuildContext context) {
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
                child: _gated && _needsManage(_route)
                    ? ManageGate(manage: widget.manage!, onFlash: _flashMessage)
                    : switch (_route) {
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
                        '/system' => _withHint(
                          SystemView(
                            key: ValueKey('system-$_session'),
                            port: widget.port,
                            onSignIn: widget.onSignIn,
                            channel: _session ? widget.channel : null,
                          ),
                        ),
                        '/diagnostics' => _withHint(
                          DiagnosticsView(
                            key: ValueKey('diagnostics-$_session'),
                            port: widget.port,
                            onFlash: _flashMessage,
                            onOpenClassic: widget.onOpenClassic,
                            onSignIn: widget.onSignIn,
                            channel: _session ? widget.channel : null,
                          ),
                        ),
                        '/settings/security' => Column(
                          crossAxisAlignment: CrossAxisAlignment.stretch,
                          children: [
                            SecurityView(
                              channel: widget.channel,
                              onFlash: _flashMessage,
                              onBack: () => _go('/settings'),
                              onOpenClassic: widget.onOpenClassic,
                              onSignIn: widget.onSignIn,
                            ),
                            if (widget.manage != null && _session) ...[
                              const SizedBox(height: rem),
                              ManageActiveCard(
                                manage: widget.manage!,
                                onFlash: _flashMessage,
                              ),
                            ],
                          ],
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
                          sections: _session || _gated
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
