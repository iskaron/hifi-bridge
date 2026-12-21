/// The web build's frame: start screen, session, then the shared [BridgeApp].
/// Browser access comes in from lib/main_web.dart, so all of this runs in
/// widget tests.
library;

import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';

import '../target/target_api.dart';
import '../target/target_l10n.dart';
import '../target/web_session.dart';
import '../ui/app_theme.dart';
import '../ui/splash.dart';
import 'bridge_app.dart';
import 'live_port.dart';
import 'port.dart';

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
    required this.start,
    required this.navigate,
    required this.replace,
    required this.logout,
    required this.channelFor,
    this.theme,
    this.startupLimit = const Duration(seconds: 15),
  });

  /// The CSRF token of the existing WebUI session, or why there is none.
  final Future<WebStart> Function() start;
  final void Function(String url) navigate;

  /// Like [navigate], without a history entry.
  final void Function(String url) replace;

  /// Ends the WebUI session; true once it is gone.
  final Future<bool> Function(JsonChannel channel) logout;
  final JsonChannel Function(String csrf, void Function() onSessionLost)
  channelFor;

  /// `light` or `dark` while the bridge's setting is not yet loaded.
  final String? theme;

  /// Longest the start screen waits for the first status.
  final Duration startupLimit;

  @override
  State<WebConfigApp> createState() => _WebConfigAppState();
}

class _WebConfigAppState extends State<WebConfigApp> {
  WebStart? _start;
  LiveStatusPort? _port;
  JsonChannel? _channel;
  final _idle = ValueNotifier<int>(0);
  Timer? _limit;
  bool _waited = false;
  bool _toLogin = false;
  bool _loggingOut = false;

  @override
  void initState() {
    super.initState();
    _check();
  }

  @override
  void dispose() {
    _limit?.cancel();
    _port?.dispose();
    _idle.dispose();
    super.dispose();
  }

  Future<void> _check() async {
    if (_start != null) setState(() => _start = null); // retry
    final s = await widget.start();
    if (!mounted) return;
    if (s.error == 'signed_out') return _signIn();
    final csrf = s.csrf;
    setState(() {
      _start = s;
      if (csrf != null && _port == null) {
        final channel = widget.channelFor(csrf, _lost);
        _channel = channel;
        final port = LiveStatusPort(channel, testSoundAvailable: true);
        _port = port;
        port.addListener(_onPort);
        _limit = Timer(
          widget.startupLimit,
          () => setState(() => _waited = true),
        );
        port.setActive(true);
      }
    });
  }

  /// The session went away between its check and the first status.
  void _onPort() {
    final port = _port!;
    if (port.hasData) {
      _limit?.cancel();
    } else if (port.load == StatusLoad.signedOut) {
      _limit?.cancel();
      _signIn();
    }
  }

  /// Start without a session: to the classic login, once; the start screen
  /// stays until the browser has left.
  void _signIn() {
    if (_toLogin) return;
    _toLogin = true;
    widget.replace(loginUrl);
  }

  Future<void> _logout() async {
    if (_loggingOut) return; // one request, however often it is pressed
    _loggingOut = true;
    _port!.setActive(false);
    var done = false;
    try {
      done = await widget.logout(_channel!);
    } on Object {
      done = false; // not known to be gone
    }
    if (!mounted) return;
    _loggingOut = false;
    if (done) {
      widget.replace(loginUrl);
    } else {
      widget.navigate('/'); // the classic page has its own "log out"
    }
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
        // the normal pages once there is something to show: data, or why not
        final shown =
            port != null &&
            !_toLogin &&
            (port.hasData ||
                _waited ||
                (port.load != StatusLoad.loading &&
                    port.load != StatusLoad.signedOut));
        final start = _start;
        return MaterialApp(
          title: 'Hi-Fi Bridge',
          debugShowCheckedModeBanner: false,
          theme: webTheme(Brightness.light),
          darkTheme: webTheme(Brightness.dark),
          // the bridge's own setting; "auto": the browser's
          themeMode: switch (data?.theme ?? widget.theme) {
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
          // No Navigator before the normal pages: it would add a browser
          // history entry, and "back" from the login would come back here.
          home: shown
              ? Scaffold(
                  body: BridgeApp(
                    port: port,
                    channel: _channel!,
                    onOpenClassic: _classic,
                    sessionSettings: true,
                    onLogout: _logout,
                    onSignIn: () => widget.navigate(loginUrl),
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
              : null,
          builder: shown
              ? null
              : (context, _) => start != null && start.csrf == null
                    ? _Gate(
                        error: start.error ?? 'bad_response',
                        onRetry: _check,
                        navigate: widget.navigate,
                      )
                    : const SplashScreen(),
        );
      },
    );
  }
}

/// No session could be asked for: unreachable, bridge too old, refused.
class _Gate extends StatelessWidget {
  const _Gate({
    required this.error,
    required this.onRetry,
    required this.navigate,
  });
  final String error;
  final VoidCallback onRetry;
  final void Function(String url) navigate;

  @override
  Widget build(BuildContext context) {
    final t = T.of(context);
    return Scaffold(
      body: Center(
        child: SingleChildScrollView(
          padding: const EdgeInsets.all(16),
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 480),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                const BrandLockup(),
                const SizedBox(height: 24),
                Card(
                  semanticContainer: false,
                  child: Padding(
                    padding: const EdgeInsets.all(16),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: [
                        Text(switch (error) {
                          'upgrade' => t('err.upgrade'),
                          'unreachable' => t('err.unreachable'),
                          _ => t('err.refused', {'code': error}),
                        }, key: const ValueKey('gate-text')),
                        const SizedBox(height: 12),
                        OutlinedButton(
                          onPressed: onRetry,
                          child: Text(t('retry')),
                        ),
                        if (error == 'upgrade')
                          TextButton(
                            onPressed: () => navigate('/'),
                            child: Text(t('web.bridge_page')),
                          ),
                      ],
                    ),
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
