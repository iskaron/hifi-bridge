/// Preview of the shared status page (classic web route `/` rebuilt in
/// Flutter) with fake data and fake actions - nothing talks to a bridge.
/// Separate from the real app (lib/main.dart) and the web build
/// (lib/main_web.dart): `flutter run -t lib/main_preview.dart` on Android, or
/// `flutter build web -t lib/main_preview.dart` (.lab/status-parity/flutter.sh).
/// Query `?lang=en` and `?theme=light` switch language and theme.
library;

import 'package:flutter/material.dart';
import 'package:flutter/scheduler.dart';

import 'src/status_page/fake_port.dart';
import 'src/status_page/look.dart';
import 'src/status_page/probe.dart';
import 'src/status_page/shell.dart';
import 'src/status_page/status_page.dart';
import 'src/theming.dart';
import 'src/ui/app_theme.dart';

void main() {
  final q = Uri.base.queryParameters;
  runApp(
    StatusPreviewApp(
      lang: q['lang'] == 'en' ? 'en' : 'de',
      brightness: q['theme'] == 'light' ? Brightness.light : Brightness.dark,
    ),
  );
}

class StatusPreviewApp extends StatefulWidget {
  const StatusPreviewApp({
    super.key,
    this.lang = 'de',
    this.brightness = Brightness.dark,
    this.port,
  });
  final String lang;

  /// The bridge's theme setting of the preview data ("dark").
  final Brightness brightness;
  final FakeStatusPort? port;

  @override
  State<StatusPreviewApp> createState() => _StatusPreviewAppState();
}

class _StatusPreviewAppState extends State<StatusPreviewApp> {
  late final FakeStatusPort _port = widget.port ?? FakeStatusPort();
  final _keys = {
    for (final k in [
      'header',
      'brand',
      'nav',
      'logout',
      'main',
      'hero',
      'ring',
      'h1',
      'facts',
      'card0',
      'card1',
      'card2',
      'card3',
      'footer',
    ])
      k: GlobalKey(debugLabel: k),
  };
  final _navigation = <String>[];

  @override
  void initState() {
    super.initState();
    _port.addListener(_report);
    SchedulerBinding.instance.addPersistentFrameCallback(
      (_) => SchedulerBinding.instance.addPostFrameCallback((_) => _report()),
    );
  }

  @override
  void dispose() {
    _port.removeListener(_report);
    if (widget.port == null) _port.dispose();
    super.dispose();
  }

  void _navigate(String route) {
    _navigation.add(route); // the preview never leaves the page
    _report();
  }

  /// Page-relative boxes of the parts and the full content height (scroll
  /// position included), for the comparison with the classic page.
  void _report() {
    List<int>? box(GlobalKey k) {
      final r = k.currentContext?.findRenderObject();
      if (r is! RenderBox || !r.hasSize || !r.attached) return null;
      final o = r.localToGlobal(Offset.zero);
      return [
        o.dx.round(),
        o.dy.round(),
        r.size.width.round(),
        r.size.height.round(),
      ];
    }

    final footer = box(_keys['footer']!);
    if (footer == null) return;
    publish('statusPreviewBoxes', {
      for (final e in _keys.entries) e.key: box(e.value),
    });
    publish('statusPreviewHeight', footer[1] + footer[3]);
    publish('statusPreviewInfo', {
      'actions': _port.actions,
      'navigation': _navigation,
    });
  }

  @override
  Widget build(BuildContext context) {
    final look = WebLook(
      ThemeSpec.builtIn('spectrum'),
      widget.brightness,
      lang: widget.lang,
    );
    return MaterialApp(
      title: '$productName – Status (Vorschau)',
      debugShowCheckedModeBanner: false,
      theme: appTheme(widget.brightness),
      home: WebLookScope(
        look: look,
        child: Scaffold(
          backgroundColor: look.bg,
          body: StatusScreen(
            port: _port,
            keys: _keys,
            onNavigate: _navigate,
            onLogout: () => _navigate('/logout'),
          ),
        ),
      ),
    );
  }
}
