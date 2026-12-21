/// Web entry point of the shared Flutter UI (opt-in): served by the bridge
/// under /app/ (docs/FLUTTER_MIGRATION.md). The bridge's status, pairing,
/// diagnostics, system and playback-target pages with live data, through the
/// WebUI session (CSRF + Origin). The classic server-rendered pages stay: they
/// are the fallback and the home of every section not migrated yet.
///
///   flutter build web -t lib/main_web.dart --base-href /app/ --no-web-resources-cdn
library;

import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';

import 'src/status_page/bridge_app.dart';
import 'src/status_page/live_port.dart';
import 'src/target/target_api.dart';
import 'src/target/target_l10n.dart';
import 'src/target/web_channel.dart' as web;
import 'src/ui/app_theme.dart';

void main() => runApp(const WebConfigApp());

/// The web build bundles its font (no CDN on the bridge).
ThemeData webTheme(Brightness b) {
  final base = appTheme(b);
  return base.copyWith(
    textTheme: base.textTheme.apply(fontFamily: 'BridgeSans'),
    primaryTextTheme: base.primaryTextTheme.apply(fontFamily: 'BridgeSans'),
  );
}

class WebConfigApp extends StatefulWidget {
  const WebConfigApp({
    super.key,
    this.start = web.startSession,
    this.navigate = web.navigate,
    this.channelFor,
  });

  /// The CSRF token of the existing WebUI session, or why there is none.
  final Future<web.WebStart> Function() start;
  final void Function(String url) navigate;

  /// Tests: a fake channel instead of fetch.
  final JsonChannel Function(String csrf, void Function() onSessionLost)?
  channelFor;

  @override
  State<WebConfigApp> createState() => _WebConfigAppState();
}

class _WebConfigAppState extends State<WebConfigApp> {
  web.WebStart? _start;
  LiveStatusPort? _port;
  JsonChannel? _channel;
  final _idle = ValueNotifier<int>(0);

  @override
  void initState() {
    super.initState();
    _check();
  }

  @override
  void dispose() {
    _port?.dispose();
    _idle.dispose();
    super.dispose();
  }

  Future<void> _check() async {
    final s = await widget.start();
    if (!mounted) return;
    final csrf = s.csrf;
    setState(() {
      _start = s;
      if (csrf != null && _port == null) {
        final channel =
            (widget.channelFor ??
            (csrf, lost) =>
                web.WebChannel(csrf, onSessionLost: lost))(csrf, _lost);
        _channel = channel;
        _port = LiveStatusPort(channel, testSoundAvailable: true);
      }
    });
  }

  /// A call of another page found the session gone (401 / stale CSRF).
  void _lost() => _port?.markSignedOut();

  void _classic(String path) => widget.navigate(path);

  @override
  Widget build(BuildContext context) {
    final port = _port;
    return ListenableBuilder(
      listenable: port ?? _idle,
      builder: (context, _) {
        final data = port != null && port.hasData ? port.data : null;
        return MaterialApp(
          title: 'Hi-Fi Bridge',
          debugShowCheckedModeBanner: false,
          theme: webTheme(Brightness.light),
          darkTheme: webTheme(Brightness.dark),
          // the bridge's own setting; "auto": the browser's
          themeMode: switch (data?.theme) {
            'light' => ThemeMode.light,
            'dark' => ThemeMode.dark,
            _ => ThemeMode.system,
          },
          locale: switch (data?.language) {
            'en' => const Locale('en'),
            'de' => const Locale('de'),
            _ => null,
          },
          supportedLocales: const [Locale('de'), Locale('en')],
          localizationsDelegates: GlobalMaterialLocalizations.delegates,
          // German unless the browser asks for English
          localeResolutionCallback: (locale, _) => locale?.languageCode == 'en'
              ? const Locale('en')
              : const Locale('de'),
          home: port != null && _channel != null
              ? Scaffold(
                  body: BridgeApp(
                    port: port,
                    channel: _channel!,
                    onOpenClassic: _classic,
                    sessionSettings: true,
                    onLogout: () => widget.navigate('/'),
                    onSignIn: () => widget.navigate(web.loginUrl),
                    targetActions: [
                      Builder(
                        builder: (context) => TextButton(
                          onPressed: () => _classic('/'),
                          child: Text(T.of(context)('web.bridge_page')),
                        ),
                      ),
                    ],
                  ),
                )
              : _Gate(
                  start: _start,
                  onRetry: _check,
                  navigate: widget.navigate,
                ),
        );
      },
    );
  }
}

/// Before a session exists: loading, "sign in", "bridge too old", unreachable.
class _Gate extends StatelessWidget {
  const _Gate({
    required this.start,
    required this.onRetry,
    required this.navigate,
  });
  final web.WebStart? start;
  final VoidCallback onRetry;
  final void Function(String url) navigate;

  @override
  Widget build(BuildContext context) {
    final t = T.of(context);
    final s = start;
    final theme = Theme.of(context);
    final Widget content;
    if (s == null) {
      content = const Center(child: CircularProgressIndicator());
    } else {
      final signedOut = s.error == 'signed_out';
      content = Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Text(switch (s.error) {
            'signed_out' => t('web.sign_in_hint'),
            'upgrade' => t('err.upgrade'),
            'unreachable' => t('err.unreachable'),
            _ => t('err.refused', {'code': s.error}),
          }, key: const ValueKey('gate-text')),
          const SizedBox(height: 12),
          if (signedOut)
            FilledButton(
              onPressed: () => navigate(web.loginUrl),
              child: Text(t('web.sign_in')),
            )
          else
            OutlinedButton(onPressed: onRetry, child: Text(t('retry'))),
          if (s.error == 'upgrade')
            TextButton(
              onPressed: () => navigate('/'),
              child: Text(t('web.bridge_page')),
            ),
        ],
      );
    }
    return Scaffold(
      appBar: AppBar(title: Text(t('title'))),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          Align(
            alignment: Alignment.topCenter,
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 480),
              child: Card(
                semanticContainer: false,
                child: Padding(
                  padding: const EdgeInsets.all(16),
                  child: DefaultTextStyle.merge(
                    style: theme.textTheme.bodyMedium,
                    child: content,
                  ),
                ),
              ),
            ),
          ),
        ],
      ),
    );
  }
}
