/// The app's frame around the shared bridge pages (status_page/bridge_pages.dart): the pages are the same widgets, models and
/// validation as in the web build, drawn in the app's own design (see [WebLook.native]) between the app's bar and the system's back.
library;

import 'package:flutter/material.dart';

import '../l10n.dart';
import '../status_page/bridge_pages.dart';
import '../status_page/look.dart';
import '../status_page/shell.dart' show Flash;
import 'bridge_session.dart';

/// Makes the shared pages below draw in the app's design.
class NativeScope extends StatelessWidget {
  const NativeScope({super.key, required this.child});
  final Widget child;

  @override
  Widget build(BuildContext context) =>
      WebLookScope(look: WebLook.forApp(context), child: child);
}

/// A message of a shared page (saved, refused, ...) as the app shows messages.
void showFlash(BuildContext context, Flash flash) {
  final colors = Theme.of(context).colorScheme;
  ScaffoldMessenger.of(context)
    ..hideCurrentSnackBar()
    ..showSnackBar(
      SnackBar(
        content: Text(
          flash.text,
          style: flash.error ? TextStyle(color: colors.onErrorContainer) : null,
        ),
        backgroundColor: flash.error ? colors.errorContainer : null,
        showCloseIcon: flash.error,
        duration: Duration(seconds: flash.error ? 10 : 4),
      ),
    );
}

/// The title the bar of a shared page shows.
String routeTitle(BuildContext context, String route) {
  final s = S.of(context);
  if (route == '/settings/target') return s('system.target_settings');
  final look = WebLook.forApp(context);
  return switch (route) {
    '/settings' => s('nav.settings'),
    '/diagnostics' => look.t('nav.diagnostics'),
    final r when r.startsWith('/settings/') => look.t(
      'settings.${r.substring('/settings/'.length)}',
    ),
    _ => s('app'),
  };
}

/// One page of the shared bridge UI on a route of its own: the bar's arrow and the system's back both return to where it was opened.
class NativeRoutePage extends StatefulWidget {
  const NativeRoutePage({
    super.key,
    required this.session,
    required this.route,
  });
  final BridgeSession session;
  final String route;

  @override
  State<NativeRoutePage> createState() => _NativeRoutePageState();
}

class _NativeRoutePageState extends State<NativeRoutePage> {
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
  Widget build(BuildContext context) {
    final session = widget.session;
    return Scaffold(
      appBar: AppBar(title: Text(routeTitle(context, widget.route))),
      body: SafeArea(
        child: ListenableBuilder(
          listenable: session.manage,
          builder: (context, _) => SingleChildScrollView(
            padding: const EdgeInsets.fromLTRB(16, 8, 16, 32),
            child: Center(
              child: ConstrainedBox(
                constraints: const BoxConstraints(maxWidth: 720),
                child: NativeScope(
                  child: BridgeRoutePage(
                    route: widget.route,
                    port: session.port,
                    channel: session.channel,
                    manage: session.manage,
                    // the pages' "back to settings" is the page below
                    onGo: (_) => Navigator.of(context).maybePop(),
                    onFlash: (f) => showFlash(context, f),
                    onOpenClassic: (_) {},
                    manageCard: false,
                  ),
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}
