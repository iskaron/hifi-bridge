// The shared status page (lib/src/status_page) with the fake port: texts equal
// to the web UI, layout at the web UI's breakpoints without overflow, actions
// only through the injected port, navigation only reported.
import 'dart:convert';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:hifi_bridge/main_preview.dart';
import 'package:hifi_bridge/src/status_page/fake_port.dart';
import 'package:hifi_bridge/src/status_page/look.dart';
import 'package:hifi_bridge/src/status_page/port.dart';
import 'package:hifi_bridge/src/status_page/status_page.dart';
import 'package:hifi_bridge/src/status_page/strings.g.dart';
import 'package:hifi_bridge/src/status.dart';
import 'package:hifi_bridge/src/theming.dart';
import 'package:hifi_bridge/src/ui/app_theme.dart';

Future<void> _fonts() async {
  final loader = FontLoader('BridgeSans')
    ..addFont(rootBundle.load('fonts/LiberationSans-Regular.ttf'))
    ..addFont(rootBundle.load('fonts/LiberationSans-Bold.ttf'));
  await loader.load();
}

Future<void> _size(WidgetTester tester, double w, double h) async {
  tester.view.physicalSize = Size(w, h);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
}

Future<void> _tap(WidgetTester tester, Finder f) async {
  await tester.ensureVisible(f.first);
  await tester.pump();
  await tester.tap(f.first);
}

Rect _rect(WidgetTester tester, String text) =>
    tester.getRect(find.text(text).first);

Widget _screen(
  StatusPort port, {
  List<String>? navigation,
  Brightness b = Brightness.dark,
}) => MaterialApp(
  theme: appTheme(b),
  home: WebLookScope(
    look: WebLook(ThemeSpec.builtIn('spectrum'), b),
    child: Scaffold(
      body: StatusScreen(
        port: port,
        onNavigate: (r) => navigation?.add(r),
        onLogout: () => navigation?.add('/logout'),
      ),
    ),
  ),
);

void main() {
  setUpAll(_fonts);

  test(
    'the texts are the web UI texts (scripts/gen_status_strings.py is up to date)',
    () {
      final dir = Directory('../bridge/btbridge/webui/i18n');
      expect(
        dir.existsSync(),
        isTrue,
        reason: 'web UI dictionaries not found at ${dir.absolute.path}',
      );
      for (final lang in ['de', 'en']) {
        final web = <String, dynamic>{};
        final files = [
          File('${dir.path}/$lang.json'),
          ...dir.listSync().whereType<File>().where(
            (f) => f.path.endsWith('.$lang.json'),
          ),
        ];
        files.sort(
          (a, b) => a.path == '${dir.path}/$lang.json'
              ? -1
              : a.path.compareTo(b.path),
        );
        for (final f in files) {
          web.addAll(jsonDecode(f.readAsStringSync()) as Map<String, dynamic>);
        }
        for (final e in statusStrings[lang]!.entries) {
          expect(e.value, web[e.key], reason: '$lang:${e.key}');
        }
        final headlines = web.keys
            .where(
              (k) => k.startsWith('headline.') || k.startsWith('degraded.'),
            )
            .toSet();
        expect(
          statusStrings[lang]!.keys.toSet().containsAll(headlines),
          isTrue,
          reason: '$lang: every headline and notice',
        );
      }
    },
  );

  test(
    'CSS filter matrix: grayscale(0) brightness(1) changes nothing, grayscale(1) is the luminance',
    () {
      expect(cssGrayscaleBrightness(0, 1), [
        1,
        0,
        0,
        0,
        0,
        0,
        1,
        0,
        0,
        0,
        0,
        0,
        1,
        0,
        0,
        0,
        0,
        0,
        1,
        0,
      ]);
      final g = cssGrayscaleBrightness(1, 1);
      for (final row in [0, 5, 10]) {
        expect(g.sublist(row, row + 3), [
          closeTo(.2126, 1e-9),
          closeTo(.7152, 1e-9),
          closeTo(.0722, 1e-9),
        ]);
      }
    },
  );

  for (final (name, w, h) in [
    ('desktop', 1920.0, 960.0),
    ('phone', 390.0, 844.0),
    ('small phone', 320.0, 640.0),
    ('tablet', 700.0, 900.0),
  ]) {
    testWidgets(
      '$name ${w.toInt()}x${h.toInt()}: the whole page without overflow',
      (tester) async {
        await _size(tester, w, h);
        await tester.pumpWidget(const StatusPreviewApp());
        await tester.pumpAndSettle();
        expect(tester.takeException(), isNull);
        for (final s in [
          'Hi-Fi Bridge',
          'DEM OLM SEINE ANLAGE',
          'Status',
          'Kopplung',
          'Einstellungen',
          'Diagnose',
          'System',
          'Abmelden',
          'JETZT',
          'Bereit',
          'Wartet auf die Verbindung eines Telefons.',
          'TELEFON',
          'AKTUELLER TITEL',
          'WIEDERGABESYSTEM',
          'SPIELT AUF',
          'Telefon koppeln',
          'Kopplung 5 Minuten erlauben',
          'Bridge-Wiedergabe',
          'An – Telefone dürfen spielen',
          'Testton',
          'Testton abspielen',
          'CPU',
          '12%',
          'TEMPERATUR',
          '47.2 °C',
          'SPEICHER',
          '38%',
          'Systemdetails',
        ]) {
          expect(find.text(s, findRichText: true), findsWidgets, reason: s);
        }
        expect(
          find.textContaining(
            'Wohnzimmer + Arbeitszimmer (gespeicherter Name)',
            findRichText: true,
          ),
          findsOneWidget,
        );
        // scroll to the end: the footer is there and nothing overflowed on the way
        await tester.drag(
          find.byType(SingleChildScrollView).last,
          const Offset(0, -3000),
        );
        await tester.pumpAndSettle();
        expect(
          find.textContaining(
            'Hi-Fi Bridge 0.3.17-dev · Bluetooth-Audio für Lyrion und UPnP/DLNA · Quellcode (AGPL-3.0-only)',
            findRichText: true,
          ),
          findsOneWidget,
        );
        expect(tester.takeException(), isNull);
      },
    );
  }

  testWidgets(
    'layout follows the web breakpoints: one header row and three columns from 900 px',
    (tester) async {
      await _size(tester, 1920, 960);
      await tester.pumpWidget(const StatusPreviewApp());
      await tester.pumpAndSettle();
      expect(
        _rect(tester, 'Abmelden').center.dy,
        closeTo(_rect(tester, 'Status').center.dy, 2),
      );
      expect(
        _rect(tester, 'Telefon koppeln').top,
        _rect(tester, 'Testton').top,
      );
      expect(
        _rect(tester, 'Bereit').left,
        greaterThan(_rect(tester, 'JETZT').left - 1),
      );
      // main column: 1100 px centred, 40 px padding -> content 450..1470
      expect(_rect(tester, 'Telefon koppeln').left, closeTo(450 + 21, 1));

      await _size(tester, 390, 844);
      await tester.pumpAndSettle();
      expect(
        _rect(tester, 'Status').top,
        greaterThan(_rect(tester, 'Abmelden').bottom - 1),
        reason: 'navigation in its own row',
      );
      expect(
        _rect(tester, 'Bridge-Wiedergabe').top,
        greaterThan(_rect(tester, 'Telefon koppeln').bottom),
        reason: 'one column',
      );
      expect(
        _rect(tester, 'Bereit').center.dx,
        closeTo(195, 1),
        reason: 'hero centred on a phone',
      );
    },
  );

  testWidgets(
    'without test sound support (app token) the status page offers no button and says where to find it',
    (tester) async {
      await _size(tester, 390, 844);
      final port = FakeStatusPort()..testSoundAvailable = false;
      await tester.pumpWidget(_screen(port));
      expect(find.text('Testton abspielen'), findsNothing);
      expect(
        find.textContaining('In dieser App nicht verfügbar'),
        findsOneWidget,
      );
      expect(port.actions, isEmpty);
    },
  );

  testWidgets(
    'actions go to the injected port only; the page follows its data and shows the flash',
    (tester) async {
      await _size(tester, 390, 844);
      final port = FakeStatusPort();
      final nav = <String>[];
      await tester.pumpWidget(_screen(port, navigation: nav));
      await _tap(tester, find.text('An – Telefone dürfen spielen'));
      await tester.pump();
      expect(port.actions, ['audio:false']);
      expect(find.text('Aus – es wird nichts abgespielt'), findsOneWidget);
      expect(find.text('Bridge-Wiedergabe aus.'), findsOneWidget);

      await _tap(tester, find.text('Kopplung 5 Minuten erlauben'));
      await tester.pump();
      expect(find.text('Kopplung beenden'), findsOneWidget);
      expect(
        find.text(
          'Kopplung 300 s offen – am Telefon „dem olm seine Anlage“ auswählen',
        ),
        findsOneWidget,
      );
      await tester.pump(const Duration(seconds: 1));
      expect(find.textContaining('Kopplung 299 s offen'), findsOneWidget);
      await _tap(tester, find.text('Kopplung beenden'));
      await tester.pump();
      expect(find.text('Kopplung beendet.'), findsOneWidget);

      port.testSoundRefusal = 'Ziel belegt';
      await _tap(tester, find.text('Testton abspielen'));
      await tester.pump();
      expect(find.text('Testton abgelehnt: Ziel belegt'), findsOneWidget);
      expect(port.actions, [
        'audio:false',
        'pairing:open',
        'pairing:close',
        'test_sound',
      ]);

      await _tap(tester, find.text('Diagnose'));
      await _tap(tester, find.text('Abmelden'));
      await tester.drag(
        find.byType(SingleChildScrollView).last,
        const Offset(0, -3000),
      );
      await tester.pumpAndSettle();
      await _tap(tester, find.text('Systemdetails'));
      expect(nav, ['/diagnostics', '/logout', '/system']);
      expect(tester.takeException(), isNull);
    },
  );

  testWidgets(
    '"(saved name)" only for an unconfirmed Lyrion name; nothing of a renderer id',
    (tester) async {
      await _size(tester, 1920, 960);
      final confirmed = StatusPageData(
        deviceName: 'x',
        system: const SystemInfo(),
        status: const BridgeStatus(
          headline: 'playing',
          version: '1',
          audioAllowed: true,
          target: 'Küche',
          nowPlaying: 'Song',
        ),
      );
      await tester.pumpWidget(_screen(FakeStatusPort(confirmed)));
      expect(find.text('Küche', findRichText: true), findsOneWidget);
      expect(
        find.textContaining('gespeicherter Name', findRichText: true),
        findsNothing,
      );
      expect(find.text('Song'), findsOneWidget);
      expect(
        find.text('–'),
        findsNWidgets(3),
        reason: 'CPU, temperature and memory unknown',
      );

      final dlna = StatusPageData(
        deviceName: 'x',
        savedNameUnconfirmed: true,
        system: const SystemInfo(),
        status: const BridgeStatus(
          headline: 'ready',
          version: '1',
          audioAllowed: false,
          backend: Backend.dlna,
          target: 'RX-V575',
        ),
      );
      await tester.pumpWidget(_screen(FakeStatusPort(dlna)));
      expect(find.text('RX-V575', findRichText: true), findsOneWidget);
      expect(find.text('UPnP/DLNA'), findsOneWidget);
      expect(
        find.textContaining('gespeicherter Name', findRichText: true),
        findsNothing,
      );
      expect(find.text('Aus – es wird nichts abgespielt'), findsOneWidget);
    },
  );

  testWidgets(
    'semantics: buttons, toggles, links and headings for screen readers',
    (tester) async {
      await _size(tester, 1920, 960);
      final handle = tester.ensureSemantics();
      await tester.pumpWidget(_screen(FakeStatusPort()));
      expect(
        tester.getSemantics(find.text('An – Telefone dürfen spielen')),
        matchesSemantics(
          label: 'An – Telefone dürfen spielen',
          isButton: true,
          hasToggledState: true,
          isToggled: true,
          hasTapAction: true,
          hasEnabledState: true,
          isEnabled: true,
          isFocusable: true,
          hasFocusAction: true,
        ),
      );
      expect(
        tester.getSemantics(find.text('Status')),
        isSemantics(isLink: true, isSelected: true),
      );
      expect(
        tester.getSemantics(find.text('Bereit')),
        isSemantics(isHeader: true),
      );
      expect(
        tester.getSemantics(find.text('DEM OLM SEINE ANLAGE')),
        isSemantics(label: 'Hi-Fi Bridge\nGerät: dem olm seine Anlage'),
      );
      handle.dispose();
    },
  );

  testWidgets('light theme and English use the same widgets', (tester) async {
    await _size(tester, 390, 844);
    await tester.pumpWidget(
      const StatusPreviewApp(lang: 'en', brightness: Brightness.light),
    );
    await tester.pumpAndSettle();
    expect(find.text('Ready'), findsOneWidget);
    expect(find.text('Allow pairing for 5 minutes'), findsOneWidget);
    expect(
      find.textContaining('(saved name)', findRichText: true),
      findsOneWidget,
    );
    expect(tester.takeException(), isNull);
  });
}
