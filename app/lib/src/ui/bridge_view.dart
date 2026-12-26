import '../demo/demo_mode.dart';
import 'package:flutter/material.dart';

import '../api.dart';
import '../controller.dart';
import '../l10n.dart';
import 'common.dart';
import 'devices.dart';
import 'bridge_session.dart';
import 'native_pages.dart';
import 'overview.dart';
import 'settings_tab.dart';
import 'system.dart';
import 'tab_bar.dart';

/// The pages of the selected bridge with all their states: loading, signed
/// out, certificate changed, offline, stale.
class BridgeView extends StatefulWidget {
  const BridgeView({
    super.key,
    required this.controller,
    required this.page,
    required this.sessionOf,
    required this.open,
  });
  final BridgeController controller;

  /// The selected tab: [AppTab].
  final int page;

  /// The shared pages of this bridge (settings, diagnostics, target); null while it has none.
  final BridgeSession? Function() sessionOf;

  /// Pushes a page over the tabs; it returns here when that page is left.
  final Future<void> Function(Widget page) open;

  @override
  State<BridgeView> createState() => _BridgeViewState();
}

class _BridgeViewState extends State<BridgeView> {
  final _password = TextEditingController();

  BridgeController get c => widget.controller;

  @override
  void dispose() {
    _password.dispose();
    super.dispose();
  }

  Future<void> _signIn() async {
    final password = _password.text;
    if (password.isEmpty) return;
    _password.clear();
    await c.signIn(password, 'Hi-Fi Bridge App');
  }

  Future<void> _reviewCertificate() async {
    final pin = c.error!.presented!;
    final bridge = c.bridge;
    if (!await confirmTrust(context, '${bridge.host}:${bridge.port}', pin)) {
      return;
    }
    if (!mounted) return;
    final messenger = ScaffoldMessenger.of(context);
    final text = S.of(context);
    try {
      if (!await c.trust(pin)) {
        messenger.showSnackBar(
          SnackBar(content: Text(text('signout.unconfirmed'))),
        );
      }
    } catch (_) {
      // The decision could not be stored: nothing was trusted. The warning
      // about an unconfirmed revocation is on screen until dismissed.
      messenger.showSnackBar(SnackBar(content: Text(text('edit.saveFailed'))));
    }
  }

  Widget _banner(IconData icon, String text, Color color, [Widget? action]) =>
      Semantics(
        liveRegion: true,
        child: Card(
          color: color,
          child: ListTile(
            leading: Icon(icon),
            title: Text(text),
            trailing: action,
          ),
        ),
      );

  @override
  Widget build(BuildContext context) {
    return ListenableBuilder(
      listenable: c,
      builder: (context, _) {
        final s = S.of(context);
        final colors = Theme.of(context).colorScheme;
        final error = c.error;
        final changed = error?.failure == Failure.certificateChanged;
        final top = <Widget>[
          if (c.actionError != null)
            _banner(
              Icons.error_outline,
              s.error(c.actionError!),
              colors.errorContainer,
            ),
          if (c.status != null && c.stale)
            _banner(
              Icons.cloud_off,
              '${s('offline.since', {'time': clockTime(context, c.lastSuccess!)})}${error == null ? '' : '\n${s.error(error)}'}',
              colors.errorContainer,
            ),
        ];

        if (c.loading) {
          return Center(
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                const CircularProgressIndicator(),
                const SizedBox(height: 16),
                Text(s('loading')),
              ],
            ),
          );
        }
        if (changed) return _changedView(context);
        if (!c.signedIn) return _signInView(context, top);
        if (c.status == null) {
          return CardColumns(
            onRefresh: c.refresh,
            top: top,
            cards: [
              Section(
                title: s('offline'),
                icon: Icons.cloud_off,
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      error == null ? s('error.unreachable') : s.error(error),
                    ),
                    const SizedBox(height: 12),
                    FilledButton.tonal(
                      onPressed: c.refresh,
                      child: Text(s('retry')),
                    ),
                  ],
                ),
              ),
            ],
          );
        }
        final session = widget.sessionOf();
        return switch (AppTab.values[widget.page]) {
          AppTab.devices => Devices(controller: c, top: top),
          AppTab.settings => SettingsTab(
            controller: c,
            session: session,
            top: top,
            open: widget.open,
          ),
          AppTab.system => SystemPage(
            controller: c,
            top: top,
            session: session,
          ),
          AppTab.overview => Overview(
            controller: c,
            top: top,
            onTarget: session == null
                ? null
                : () => widget.open(
                    NativeRoutePage(
                      session: session,
                      route: '/settings/target',
                    ),
                  ),
          ),
        };
      },
    );
  }

  Widget _signInView(BuildContext context, List<Widget> top) {
    final s = S.of(context);
    final busy = c.busy.contains('signIn');
    final error = c.error;
    return CardColumns(
      top: top,
      cards: [
        Section(
          title: s('signin.title'),
          icon: Icons.lock_outline,
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              if (error != null)
                Text(
                  s.error(error),
                  style: TextStyle(color: Theme.of(context).colorScheme.error),
                ),
              Text(s('signin.text')),
              const SizedBox(height: 16),
              TextField(
                key: const Key('password'),
                controller: _password,
                obscureText: true,
                enabled: !DemoMode.active,
                autocorrect: false,
                enableSuggestions: false,
                autofillHints: const [AutofillHints.password],
                decoration: InputDecoration(labelText: s('signin.password')),
                onSubmitted: (_) => _signIn(),
              ),
              const SizedBox(height: 12),
              FilledButton(
                key: const Key('signIn'),
                onPressed: busy ? null : _signIn,
                child: busy
                    ? const SizedBox.square(
                        dimension: 20,
                        child: CircularProgressIndicator(strokeWidth: 2),
                      )
                    : Text(s('signin.button')),
              ),
            ],
          ),
        ),
      ],
    );
  }

  Widget _changedView(BuildContext context) {
    final s = S.of(context);
    final colors = Theme.of(context).colorScheme;
    const mono = TextStyle(fontFamily: 'monospace');
    return CardColumns(
      cards: [
        Card(
          color: colors.errorContainer,
          child: Padding(
            padding: const EdgeInsets.all(20),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  s('changed.title'),
                  style: Theme.of(context).textTheme.titleLarge,
                ),
                const SizedBox(height: 8),
                Text(s('changed.text')),
                const SizedBox(height: 16),
                Text(s('changed.before')),
                SelectableText(c.bridge.pin.sha256, style: mono),
                const SizedBox(height: 8),
                Text(s('changed.now')),
                SelectableText(c.error!.presented!.sha256, style: mono),
                const SizedBox(height: 16),
                OutlinedButton(
                  onPressed: _reviewCertificate,
                  child: Text(s('changed.review')),
                ),
              ],
            ),
          ),
        ),
      ],
    );
  }
}
