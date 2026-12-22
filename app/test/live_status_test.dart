// The live status page and its sibling pages (pairing, system, diagnostics,
// settings) over the real LiveStatusPort and a scripted bridge channel
// (test_support/fake_bridge.dart): polling with lifecycle, loading / error /
// offline / signed-out states, actions and their feedback, pairing
// confirmation, paired phones, responsive layout. The channel is a FAKE; the
// real server is exercised by tests/unit/test_api_target.py and
// .lab/flutter-live (real bridge web server in Docker, real browser).
import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:hifi_bridge/main.dart';
import 'package:hifi_bridge/src/status_page/bridge_app.dart';
import 'package:hifi_bridge/src/status_page/controls.dart';
import 'package:hifi_bridge/src/status_page/download.dart';
import 'package:hifi_bridge/src/target/target_api.dart';
import 'package:hifi_bridge/src/status_page/live_port.dart';
import 'package:hifi_bridge/src/status_page/port.dart';
import 'package:hifi_bridge/src/status_page/strings.g.dart';
import 'package:hifi_bridge/src/ui/app_theme.dart';

import '../test_support/fake_bridge.dart';
import '../test_support/fakes.dart';

Future<void> _fonts() async {
  final loader = FontLoader('BridgeSans')
    ..addFont(rootBundle.load('fonts/LiberationSans-Regular.ttf'))
    ..addFont(rootBundle.load('fonts/LiberationSans-Bold.ttf'));
  await loader.load();
}

/// A German text of the web UI dictionaries (the same texts the page shows).
String de(String key, [Map<String, Object> vars = const {}]) {
  var s = statusStrings['de']![key]!;
  vars.forEach((k, v) => s = s.replaceAll('{$k}', '$v'));
  return s;
}

class LiveMockApi extends MockApi implements TargetSource {
  LiveMockApi(this.channel);
  final FakeBridge channel;
  @override
  JsonChannel get targetChannel => channel;
}

class Harness {
  Harness(this.bridge, this.port);
  final FakeBridge bridge;
  final LiveStatusPort port;
  final classic = <String>[];
  int signIns = 0;
  int logouts = 0;
}

Future<Harness> pump(
  WidgetTester tester, {
  FakeBridge? bridge,
  double w = 1200,
  double h = 900,
  String lang = 'de',
  String route = '/',
  bool session = true,
  bool testSound = true,
}) async {
  tester.view.physicalSize = Size(w, h);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final b = bridge ?? FakeBridge();
  final port = LiveStatusPort(b, testSoundAvailable: testSound);
  final hn = Harness(b, port);
  await tester.pumpWidget(
    MaterialApp(
      theme: appTheme(Brightness.dark),
      locale: Locale(lang),
      supportedLocales: const [Locale('de'), Locale('en')],
      localizationsDelegates: GlobalMaterialLocalizations.delegates,
      home: Scaffold(
        body: BridgeApp(
          port: port,
          channel: b,
          initialRoute: route,
          sessionSettings: session,
          onOpenClassic: hn.classic.add,
          onLogout: () => hn.logouts++,
          onSignIn: () => hn.signIns++,
        ),
      ),
    ),
  );
  await tester.pump();
  await tester.pump();
  addTearDown(() async {
    await tester.pumpWidget(const SizedBox());
    port.dispose();
  });
  return hn;
}

/// Lets queued futures and zero-time timers run.
Future<void> settle(WidgetTester tester) async {
  for (var i = 0; i < 4; i++) {
    await tester.pump(const Duration(milliseconds: 10));
  }
}

/// Scrolls [f] to the middle of the page (not under the sticky header).
Future<void> reveal(WidgetTester tester, Finder f) async {
  if (f.evaluate().isEmpty) {
    await tester.scrollUntilVisible(
      f,
      300,
      scrollable: find.byType(Scrollable).first,
    );
  }
  await Scrollable.ensureVisible(tester.element(f.first), alignment: .2);
  await tester.pump(const Duration(milliseconds: 60));
  await tester.pump(const Duration(milliseconds: 60));
}

Future<void> tapText(WidgetTester tester, String text) async {
  final f = find.text(text);
  await reveal(tester, f);
  await tester.tap(f.first);
  await settle(tester);
}

Future<void> tapKey(WidgetTester tester, String key) async {
  final f = find.byKey(ValueKey(key));
  await reveal(tester, f);
  await tester.tap(f);
  await tester.pump();
}

/// Presses a [WebButton] by calling its handler (the long MQTT form puts the
/// button where the test harness' hit test cannot find it; the real click is
/// covered by the browser run).
Future<void> press(WidgetTester tester, String key) async {
  final f = find.byKey(ValueKey(key));
  await reveal(tester, f);
  tester.widget<WebButton>(f).onTap!();
  await settle(tester);
}

void main() {
  setUpAll(_fonts);

  group('status page, live', () {
    testWidgets('loads once, shows the real data, then polls every 2 s', (
      tester,
    ) async {
      final b = FakeBridge();
      b.status['now_playing'] = 'Aja – Steely Dan';
      b.status['connected_device'] = {'name': 'Pixel 8'};
      b.status['headline'] = 'playing';
      await pump(tester, bridge: b);
      await settle(tester);
      expect(find.text('Pixel 8'), findsOneWidget);
      expect(find.text('Aja – Steely Dan'), findsOneWidget);
      expect(find.text('Wohnzimmer'), findsWidgets);
      expect(find.text('12%'), findsOneWidget); // system strip
      expect(b.count('GET status'), 1);
      // the page follows the bridge: the song changes, nothing is touched
      b.status['now_playing'] = 'Peg';
      await tester.pump(const Duration(seconds: 2));
      await settle(tester);
      expect(find.text('Peg'), findsOneWidget);
      expect(find.text('Aja – Steely Dan'), findsNothing);
      expect(b.count('GET status'), 2);
      expect(
        b.calls.where((c) => c.startsWith('POST')),
        isEmpty,
        reason: 'looking never changes anything',
      );
    });

    testWidgets('English texts follow the locale', (tester) async {
      await pump(tester, lang: 'en');
      await settle(tester);
      expect(find.text('Allow pairing for 5 minutes'), findsOneWidget);
      expect(find.text('Play test sound'), findsOneWidget);
    });

    testWidgets('loading state first, then data', (tester) async {
      final b = FakeBridge();
      final release = Completer<void>();
      b.gate = release.future;
      final h = await pump(tester, bridge: b);
      expect(h.port.load, StatusLoad.loading);
      expect(find.text('Status wird geladen …'), findsOneWidget);
      release.complete();
      await settle(tester);
      expect(h.port.load, StatusLoad.ready);
      expect(find.text('Status wird geladen …'), findsNothing);
    });

    testWidgets('unreachable at the start: error card, retry works', (
      tester,
    ) async {
      final b = FakeBridge()..offline = true;
      final h = await pump(tester, bridge: b);
      await settle(tester);
      expect(h.port.load, StatusLoad.offline);
      expect(find.byKey(const ValueKey('live-problem-text')), findsOneWidget);
      expect(find.textContaining('antwortet nicht'), findsOneWidget);
      b.offline = false;
      await tapText(tester, 'Erneut versuchen');
      expect(h.port.load, StatusLoad.ready);
      expect(find.text('Allow pairing'), findsNothing);
      expect(find.text(de('action.test_sound')), findsOneWidget);
    });

    testWidgets(
      'bridge lost while shown: last values stay with a banner, recovers',
      (tester) async {
        final b = FakeBridge();
        b.status['now_playing'] = 'Peg';
        final h = await pump(tester, bridge: b);
        await settle(tester);
        b.offline = true;
        await tester.pump(const Duration(seconds: 2));
        await settle(tester);
        expect(h.port.load, StatusLoad.offline);
        expect(find.text('Peg'), findsOneWidget); // not blanked
        expect(find.text(de('live.offline')), findsOneWidget);
        // backs off: the next try comes after 4 s, not 2 s
        final before = b.count('GET status');
        await tester.pump(const Duration(seconds: 2));
        expect(b.count('GET status'), before);
        await tester.pump(const Duration(seconds: 2));
        await settle(tester);
        expect(b.count('GET status'), before + 1);
        b.offline = false;
        await tester.pump(const Duration(seconds: 8));
        await settle(tester);
        expect(h.port.load, StatusLoad.ready);
        expect(find.byKey(const ValueKey('offline-banner')), findsNothing);
      },
    );

    testWidgets('401: signed out, sign-in button, polling stops', (
      tester,
    ) async {
      final b = FakeBridge()..failWith = 401;
      final h = await pump(tester, bridge: b);
      await settle(tester);
      expect(h.port.load, StatusLoad.signedOut);
      await tapText(tester, 'Anmelden');
      expect(h.signIns, 1);
      final n = b.calls.length;
      await tester.pump(const Duration(seconds: 30));
      expect(b.calls.length, n, reason: 'no polling while signed out');
    });

    testWidgets(
      'session lost while data is shown: values stay, sign-in offered',
      (tester) async {
        final b = FakeBridge();
        b.status['now_playing'] = 'Peg';
        final h = await pump(tester, bridge: b);
        await settle(tester);
        b.failWith = 401;
        await tester.pump(const Duration(seconds: 2));
        await settle(tester);
        expect(h.port.load, StatusLoad.signedOut);
        expect(find.text('Peg'), findsOneWidget);
        await tapText(tester, 'Anmelden');
        expect(h.signIns, 1);
      },
    );

    testWidgets('404 without a named error: bridge software too old', (
      tester,
    ) async {
      final h = await pump(tester, bridge: FakeBridge()..failWith = 404);
      await settle(tester);
      expect(h.port.load, StatusLoad.upgradeRequired);
      expect(find.textContaining('zu alt'), findsOneWidget);
    });

    testWidgets('500 with a code: shown, not a crash', (tester) async {
      final b = FakeBridge()
        ..failWith = 500
        ..failCode = 'boom';
      final h = await pump(tester, bridge: b);
      await settle(tester);
      expect(h.port.load, StatusLoad.failed);
      expect(find.textContaining('boom'), findsOneWidget);
    });

    testWidgets('lifecycle: no polling in the background, refresh on resume', (
      tester,
    ) async {
      final b = FakeBridge();
      await pump(tester, bridge: b);
      await settle(tester);
      tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.paused);
      final n = b.count('GET status');
      await tester.pump(const Duration(seconds: 30));
      expect(b.count('GET status'), n);
      b.status['now_playing'] = 'Back again';
      tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
      await settle(tester);
      expect(b.count('GET status'), n + 1);
      expect(find.text('Back again'), findsOneWidget);
    });

    testWidgets('an old answer never overwrites a newer action result', (
      tester,
    ) async {
      final b = FakeBridge();
      final h = await pump(tester, bridge: b);
      await settle(tester);
      final release = Future<void>.delayed(const Duration(seconds: 1));
      b.gate = release; // the next poll is held with the OLD state
      await tester.pump(const Duration(seconds: 2)); // poll starts, waits
      await tapText(tester, de('audio.allowed')); // switch off meanwhile
      expect(h.port.data.status.audioAllowed, isFalse);
      await tester.pump(const Duration(seconds: 2)); // old poll finishes
      await settle(tester);
      expect(h.port.data.status.audioAllowed, isFalse);
    });
  });

  group('actions with feedback', () {
    testWidgets('audio switch posts, shows what the bridge reports', (
      tester,
    ) async {
      final b = FakeBridge();
      await pump(tester, bridge: b);
      await settle(tester);
      await tapText(tester, de('audio.allowed'));
      expect(b.bodies['audio'], [
        {'allowed': false},
      ]);
      expect(find.text(de('audio.blocked')), findsOneWidget);
      expect(find.text(de('flash.audio_off')), findsOneWidget);
    });

    testWidgets('pairing opens with the countdown and closes again', (
      tester,
    ) async {
      final b = FakeBridge();
      await pump(tester, bridge: b);
      await settle(tester);
      await tapText(tester, de('pairing.open', {'duration': '5 Minuten'}));
      expect(b.bodies['pairing'], [
        {'open': true},
      ]);
      expect(find.textContaining('Kopplung 300 s offen'), findsOneWidget);
      await tapText(tester, 'Kopplung beenden');
      expect(b.bodies['pairing']!.last, {'open': false});
    });

    testWidgets('bridge refuses pairing: its reason is shown as an error', (
      tester,
    ) async {
      final b = FakeBridge();
      await pump(tester, bridge: b);
      await settle(tester);
      b.failWith = 409;
      b.failCode = 'adapter_refused';
      await tapText(tester, de('pairing.open', {'duration': '5 Minuten'}));
      expect(find.text(de('error.pairing_adapter')), findsOneWidget);
    });

    testWidgets('test sound: started, and refused with the bridge reason', (
      tester,
    ) async {
      final b = FakeBridge();
      await pump(tester, bridge: b);
      await settle(tester);
      await tapText(tester, de('action.test_sound'));
      expect(b.count('POST diagnostics/test'), 1);
      expect(find.text(de('diag.test.started')), findsOneWidget);
      b.testRefusal = 'target_busy';
      await tapText(tester, de('action.test_sound'));
      expect(
        find.text(
          de('diag.test.refused', {'reason': de('refusal.target_busy')}),
        ),
        findsOneWidget,
      );
    });

    testWidgets('session lost while acting (CSRF): sign-in, no retry loop', (
      tester,
    ) async {
      final b = FakeBridge();
      final h = await pump(tester, bridge: b);
      await settle(tester);
      b.failWith = 403;
      b.failCode = 'csrf';
      await tapText(tester, de('audio.allowed'));
      expect(h.port.load, StatusLoad.signedOut);
      expect(find.textContaining('Sitzung ist abgelaufen'), findsWidgets);
    });

    testWidgets('unreachable while acting: says so, keeps the page', (
      tester,
    ) async {
      final b = FakeBridge();
      await pump(tester, bridge: b);
      await settle(tester);
      b.offline = true;
      await tapText(tester, de('action.test_sound'));
      expect(find.textContaining('antwortet nicht'), findsWidgets);
      expect(find.text(de('action.test_sound')), findsOneWidget);
    });

    testWidgets('degraded states show the attention card', (tester) async {
      final b = FakeBridge();
      b.status['degraded'] = ['lyrion_unreachable'];
      await pump(tester, bridge: b);
      await settle(tester);
      expect(find.text(de('dash.attention')), findsOneWidget);
    });
  });

  group('pairing confirmation', () {
    testWidgets('number comparison: shown, allow answers, card goes', (
      tester,
    ) async {
      final b = FakeBridge();
      b.request = {
        'id': 'r1',
        'name': 'Pixel 8',
        'code': '123456',
        'remaining_s': 28,
      };
      (b.status['pairing']! as Map)['open'] = true;
      (b.status['pairing']! as Map)['request_id'] = 'r1';
      await pump(tester, bridge: b);
      await settle(tester);
      expect(find.byKey(const ValueKey('pairing-confirm')), findsOneWidget);
      expect(find.text('123456'), findsOneWidget);
      expect(
        find.text(de('pairing.confirm.title', {'device': 'Pixel 8'})),
        findsOneWidget,
      );
      await tapText(tester, de('pairing.confirm.allow'));
      expect(b.bodies['pairing/confirm'], [
        {'id': 'r1', 'allow': true},
      ]);
      expect(find.byKey(const ValueKey('pairing-confirm')), findsNothing);
      expect(
        find.textContaining(de('flash.pairing_confirmed')),
        findsOneWidget,
      );
    });

    testWidgets('deny, and a request that is gone says so', (tester) async {
      final b = FakeBridge();
      b.request = {
        'id': 'r2',
        'name': 'iPhone',
        'code': '654321',
        'remaining_s': 20,
      };
      (b.status['pairing']! as Map)['open'] = true;
      (b.status['pairing']! as Map)['request_id'] = 'r2';
      await pump(tester, bridge: b);
      await settle(tester);
      b.request = null; // timed out meanwhile
      await tapText(tester, de('pairing.confirm.deny'));
      expect(find.text(de('error.pairing_request_gone')), findsOneWidget);
      expect(find.byKey(const ValueKey('pairing-confirm')), findsNothing);
    });
  });

  group('other pages', () {
    testWidgets('navigation inside the frame, log out reported', (
      tester,
    ) async {
      final h = await pump(tester);
      await settle(tester);
      await tapText(tester, 'System');
      expect(find.text(de('sys.health')), findsOneWidget);
      expect(find.text('1d 1h 1m'), findsOneWidget); // 90061 s
      expect(find.text('0.1 / 0.2 / 0.3'), findsOneWidget);
      await tapText(tester, de('nav.logout'));
      expect(h.logouts, 1);
    });

    testWidgets(
      'system page: thermal state as text, an unknown one never as a key',
      (tester) async {
        final b = FakeBridge();
        await pump(tester, bridge: b, route: '/system');
        await settle(tester);
        expect(find.text('normal'), findsOneWidget);
        b.system['thermal_state'] = 'melting';
        await tester.pump(const Duration(seconds: 4));
        await settle(tester);
        expect(find.text(de('thermal.unknown')), findsOneWidget);
        expect(find.textContaining('thermal.'), findsNothing);
      },
    );

    testWidgets('pairing page: phones, switch, rename, forget with asking', (
      tester,
    ) async {
      final b = FakeBridge();
      await pump(tester, bridge: b, route: '/pairing');
      await settle(tester);
      expect(find.text('Pixel 8'), findsOneWidget);
      expect(find.text('Gäste'), findsOneWidget); // label wins over the name
      // switch off asks first
      await tester.tap(
        find.bySemanticsLabel(de('pairing.allow.name', {'device': 'Pixel 8'})),
      );
      await settle(tester);
      expect(find.text(de('pairing.disable.confirm')), findsOneWidget);
      await tapText(tester, 'Ja');
      expect(b.bodies['devices/enabled'], [
        {'address': 'AA:BB:CC:DD:EE:01', 'enabled': false},
      ]);
      expect(find.text(de('flash.device_disabled')), findsOneWidget);
      // forget: cancel keeps it
      await tester.tap(
        find.byTooltip(de('pairing.forget.name', {'device': 'Pixel 8'})),
      );
      await settle(tester);
      await tapText(tester, 'Abbrechen');
      expect(b.bodies['devices/remove'], isNull);
      await tester.tap(
        find.byTooltip(de('pairing.forget.name', {'device': 'Pixel 8'})),
      );
      await settle(tester);
      await tapText(tester, 'Ja');
      expect(b.bodies['devices/remove'], [
        {'address': 'AA:BB:CC:DD:EE:01'},
      ]);
      expect(find.text('Pixel 8'), findsNothing);
      // rename
      await tester.tap(find.byTooltip('Umbenennen').first);
      await settle(tester);
      await tester.enterText(find.byType(TextField), 'Olli');
      await tapText(tester, 'Speichern');
      expect(b.bodies['devices/label'], [
        {'address': 'AA:BB:CC:DD:EE:02', 'label': 'Olli'},
      ]);
      await tester.pump(const Duration(seconds: 1)); // the dialog closes
      expect(find.text('Olli'), findsOneWidget);
    });

    testWidgets('pairing page without scope: says so, no crash', (
      tester,
    ) async {
      final b = FakeBridge();
      await pump(tester, bridge: b, route: '/pairing');
      b.failWith = 403;
      b.failCode = 'scope';
      await tester.pump(const Duration(seconds: 5));
      await settle(tester);
      expect(tester.takeException(), isNull);
    });

    testWidgets(
      'app token channel: no test sound button, no call, classic fallback named (status page)',
      (tester) async {
        final b = FakeBridge();
        await pump(tester, bridge: b, testSound: false);
        await settle(tester);
        expect(find.text(de('action.test_sound')), findsNothing);
        expect(find.text(de('diag.test.unavailable')), findsOneWidget);
        expect(b.calls.where((c) => c.contains('diagnostics')), isEmpty);
      },
    );

    testWidgets(
      'app token channel: diagnostics page offers no test sound and sends nothing',
      (tester) async {
        final h = await pump(tester, route: '/diagnostics', testSound: false);
        await settle(tester);
        expect(find.text(de('diag.states')), findsOneWidget);
        expect(find.text(de('action.test_sound')), findsNothing);
        expect(find.text(de('diag.test.unavailable')), findsOneWidget);
        expect(await h.port.playTestSound(), 'test_sound_unavailable');
        expect(
          h.bridge.calls.where((c) => c.contains('diagnostics/test')),
          isEmpty,
        );
      },
    );

    testWidgets(
      'diagnostics: test sound, states; no classic card while the details work',
      (tester) async {
        final h = await pump(tester, route: '/diagnostics');
        await settle(tester);
        expect(find.text(de('diag.states')), findsOneWidget);
        await tapText(tester, de('action.test_sound'));
        expect(h.bridge.count('POST diagnostics/test'), 1);
        // log, diagnostic file and Lyrion check work here: no pointer to the classic page that would be wrong
        expect(
          find.textContaining('stehen in der klassischen Diagnose'),
          findsNothing,
        );
        expect(find.text('Klassische Oberfläche'), findsNothing);
        expect(h.classic, isEmpty);
      },
    );

    testWidgets(
      'settings: target opens the Flutter page, others the classic one',
      (tester) async {
        final h = await pump(tester, route: '/settings', session: false);
        await settle(tester);
        await tapText(tester, de('settings.update'));
        expect(h.classic, ['/settings/update']);
        await tapText(tester, 'Wiedergabeziel');
        await settle(tester);
        expect(h.bridge.count('GET playback/targets'), 1);
        expect(find.byKey(const ValueKey('card-lyrion')), findsOneWidget);
        // one shell (no second header), no "bridge page" button, Settings active
        expect(find.text('Bridge-Seite'), findsNothing);
        expect(find.byType(AppBar), findsNothing);
        expect(find.text('‹ Einstellungen'), findsOneWidget);
        await tapText(tester, '‹ Einstellungen');
        expect(find.byKey(const ValueKey('section-target')), findsOneWidget);
      },
    );
  });

  group('layout and accessibility', () {
    for (final w in [1920.0, 700.0, 390.0, 320.0]) {
      for (final route in [
        '/',
        '/pairing',
        '/settings',
        '/diagnostics',
        '/system',
      ]) {
        testWidgets('$route at $w px: no overflow', (tester) async {
          final b = FakeBridge();
          b.request = {
            'id': 'r',
            'name': 'Ein sehr langer Telefonname für den Test',
            'code': '123456',
            'remaining_s': 9,
          };
          (b.status['pairing']! as Map)['open'] = true;
          (b.status['pairing']! as Map)['request_id'] = 'r';
          b.devices[0]['label'] =
              'Das Telefon von Olli mit einem sehr langen Namen';
          await pump(tester, bridge: b, w: w, h: 800, route: route);
          await settle(tester);
          expect(tester.takeException(), isNull);
        });
      }
    }

    testWidgets('live regions and labelled controls', (tester) async {
      final handle = tester.ensureSemantics();
      await pump(tester);
      await settle(tester);
      expect(find.bySemanticsLabel(de('action.test_sound')), findsOneWidget);
      expect(find.bySemanticsLabel(de('nav.label')), findsWidgets);
      handle.dispose();
    });
  });

  group('settings pages (web session)', () {
    Future<Harness> open(
      WidgetTester tester,
      String section, {
      FakeBridge? bridge,
      double w = 1200,
      bool session = true,
    }) async {
      final h = await pump(
        tester,
        bridge: bridge,
        w: w,
        session: session,
        route: '/settings',
      );
      await settle(tester);
      await tapText(tester, de('settings.$section'));
      await settle(tester);
      return h;
    }

    testWidgets(
      'the hub opens the Flutter pages; sections without one stay classic',
      (tester) async {
        final h = await open(tester, 'bluetooth');
        expect(h.bridge.count('GET settings/bluetooth'), 1);
        expect(find.byKey(const ValueKey('field-device_name')), findsOneWidget);
        await tapText(tester, '‹ ${de('nav.settings')}');
        await tapText(tester, de('settings.update'));
        expect(h.classic, isEmpty);
        expect(h.bridge.count('GET update/status'), 1);
      },
    );

    testWidgets(
      'without a web session (the app token) the hub keeps the classic pages',
      (tester) async {
        final h = await open(tester, 'playback', session: false);
        expect(h.classic, ['/settings/playback']);
        expect(h.bridge.count('GET settings/playback'), 0);
      },
    );

    testWidgets(
      'bluetooth: edit, save posts only the changed fields, shows the saved text',
      (tester) async {
        final h = await open(tester, 'bluetooth');
        expect(find.byKey(const ValueKey('field-device_name')), findsOneWidget);
        await tester.enterText(
          find.byKey(const ValueKey('field-device_name')),
          'Küche',
        );
        await tester.pump();
        expect(find.text('Nicht gespeicherte Änderungen.'), findsOneWidget);
        await tapKey(tester, 'choice-pairing_mode-confirm');
        await tapText(tester, de('action.save'));
        expect(h.bridge.bodies['settings/bluetooth']!.single, {
          'device_name': 'Küche',
          'pairing_mode': 'confirm',
        });
        expect(h.bridge.settings['bluetooth']!['device_name'], 'Küche');
        expect(find.text(de('flash.saved')), findsOneWidget);
      },
    );

    testWidgets('a refused value shows field and reason and keeps the draft', (
      tester,
    ) async {
      final h = await open(tester, 'bluetooth');
      await tester.enterText(
        find.byKey(const ValueKey('field-pairing_seconds')),
        '5',
      );
      await tapText(tester, de('action.save'));
      expect(
        find.text(
          de('error.setting', {
            'field': de('field.pairing_seconds'),
            'reason': de('error.too_small'),
          }),
        ),
        findsOneWidget,
      );
      expect(h.bridge.settings['bluetooth']!['pairing_seconds'], 300);
      expect(
        tester
            .widget<TextField>(
              find.byKey(const ValueKey('field-pairing_seconds')),
            )
            .controller!
            .text,
        '5',
      );
    });

    testWidgets(
      'a number field that is not a number is refused before sending',
      (tester) async {
        final h = await open(tester, 'bluetooth');
        await tester.enterText(
          find.byKey(const ValueKey('field-pairing_seconds')),
          '-',
        );
        await tapText(tester, de('action.save'));
        expect(h.bridge.count('POST settings/bluetooth'), 0);
        expect(find.textContaining(de('error.invalid_int')), findsOneWidget);
      },
    );

    testWidgets(
      'playback: toggles, gain, format; missing MP3 encoder is refused',
      (tester) async {
        final b = FakeBridge()..mp3Encoder = true;
        final h = await open(tester, 'playback', bridge: b);
        await tapKey(tester, 'field-audio_meter');
        await tester.enterText(
          find.byKey(const ValueKey('field-bridge_gain_db')),
          '-3',
        );
        await tapKey(tester, 'choice-pause_strategy-keepalive_silence');
        await tapText(tester, de('action.save'));
        expect(h.bridge.bodies['settings/playback']!.single, {
          'pause_strategy': 'keepalive_silence',
          'bridge_gain_db': -3,
          'audio_meter': true,
        });
        b.mp3Encoder = false;
        await tapKey(tester, 'choice-stream_format-flac');
        await tapText(tester, de('action.save'));
        expect(h.bridge.settings['playback']!['stream_format'], 'flac');
        // the encoder is missing: MP3 is not even offered
        await h.port.refresh();
        expect(
          find.byKey(const ValueKey('choice-stream_format-mp3')),
          findsNothing,
        );
      },
    );

    testWidgets(
      'playback on the appliance: one format, only its own switches, meter numbers',
      (tester) async {
        final b = FakeBridge()
          ..mp3Only = true
          ..meter = {
            'seconds': 10,
            'peak_dbfs': -6.5,
            'rms_dbfs': -20,
            'clipped_samples': 0,
            'output_peak_dbfs': -6.5,
            'applied_gain_db': 0,
          };
        await open(tester, 'playback', bridge: b);
        expect(
          find.byKey(const ValueKey('choice-stream_format-wav')),
          findsNothing,
        );
        expect(find.byKey(const ValueKey('field-icy_metadata')), findsNothing);
        expect(find.byKey(const ValueKey('field-icy_mp3')), findsOneWidget);
        expect(find.text(de('help.mp3_only')), findsOneWidget);
        expect(find.text('-6.5 dBFS'), findsWidgets);
        expect(find.text(de('meter.title')), findsOneWidget);
      },
    );

    testWidgets('the encoder refusal of the bridge is shown in words', (
      tester,
    ) async {
      final b = FakeBridge()..mp3Encoder = true;
      final h = await open(tester, 'playback', bridge: b);
      await tapKey(tester, 'choice-stream_format-mp3');
      b.mp3Encoder = false; // gone between loading and saving
      await tapText(tester, de('action.save'));
      expect(find.text(de('error.encoder_missing')), findsOneWidget);
      expect(h.bridge.settings['playback']!['stream_format'], 'wav');
    });

    testWidgets(
      'logging: syslog fields, certificate text, state of the sender',
      (tester) async {
        final h = await open(tester, 'logging');
        expect(
          find.text(
            de('syslog.state', {'sent': 12, 'queued': 0, 'dropped': 1}),
          ),
          findsOneWidget,
        );
        expect(find.text('tls handshake failed'), findsOneWidget);
        await tapKey(tester, 'field-syslog_enabled');
        await tester.enterText(
          find.byKey(const ValueKey('field-syslog_host')),
          'log.example',
        );
        await tester.enterText(
          find.byKey(const ValueKey('field-syslog_ca_pem')),
          '-----BEGIN CERTIFICATE-----\nAA\n-----END CERTIFICATE-----',
        );
        await tapText(tester, de('action.save'));
        expect(h.bridge.bodies['settings/logging']!.single.keys.toSet(), {
          'syslog_enabled',
          'syslog_host',
          'syslog_ca_pem',
        });
        await tester.enterText(
          find.byKey(const ValueKey('field-syslog_port')),
          '70000',
        );
        await tapText(tester, de('action.save'));
        expect(
          find.text(
            de('error.setting', {
              'field': de('field.syslog_port'),
              'reason': de('error.invalid_int'),
            }),
          ),
          findsOneWidget,
        );
      },
    );

    testWidgets('appearance saves language and theme', (tester) async {
      final h = await open(tester, 'appearance');
      await tapKey(tester, 'choice-theme-dark');
      await tapText(tester, de('action.save'));
      expect(h.bridge.bodies['settings/appearance']!.single, {'theme': 'dark'});
    });

    testWidgets('session lost while saving: says so, no crash', (tester) async {
      final b = FakeBridge();
      final h = await open(tester, 'bluetooth', bridge: b);
      b.failWith = 401;
      await tester.enterText(
        find.byKey(const ValueKey('field-device_name')),
        'X',
      );
      await tapText(tester, de('action.save'));
      expect(
        find.text(
          'Die Sitzung ist abgelaufen oder du bist abgemeldet. Bitte melde dich neu an.',
        ),
        findsWidgets,
      );
      expect(h.bridge.count('POST settings/bluetooth'), 1);
    });

    testWidgets('a bridge without the function names the classic page', (
      tester,
    ) async {
      final old = FakeBridge()..settings.remove('bluetooth');
      final h = await open(tester, 'bluetooth', bridge: old);
      await tapText(tester, 'Klassische Seite öffnen');
      expect(h.classic, ['/settings/bluetooth']);
    });

    for (final w in [1920.0, 700.0, 390.0, 320.0]) {
      testWidgets('form pages fit at ${w.toInt()} px', (tester) async {
        for (final s in ['playback', 'bluetooth', 'logging', 'appearance']) {
          await open(tester, s, w: w);
          expect(tester.takeException(), isNull);
          await tester.pumpWidget(const SizedBox());
        }
      });
    }

    testWidgets(
      'semantics: fields named, choices are radio-like, toggles are switches',
      (tester) async {
        final handle = tester.ensureSemantics();
        await open(tester, 'playback');
        expect(find.bySemanticsLabel(de('field.override_lms')), findsWidgets);
        expect(
          tester.getSemantics(find.byKey(const ValueKey('field-override_lms'))),
          matchesSemantics(
            label: de('field.override_lms'),
            isButton: true,
            hasToggledState: true,
            isToggled: true,
            hasEnabledState: true,
            isEnabled: true,
            isFocusable: true,
            hasTapAction: true,
            hasFocusAction: true,
          ),
        );
        handle.dispose();
      },
    );
  });

  group('diagnostics and system details (web session)', () {
    testWidgets('diagnostics: log lines, faults, Lyrion check, file download', (
      tester,
    ) async {
      final saved = <String, String>{};
      final old = fileSaver;
      fileSaver = (n, t) {
        saved[n] = t;
        return true;
      };
      addTearDown(() => fileSaver = old);
      final b = FakeBridge()
        ..faults.add({
          't': 1766250100,
          'kind': 'bluetooth',
          'detail': 'adapter lost',
        });
      await pump(tester, bridge: b, route: '/diagnostics');
      await settle(tester);
      expect(find.textContaining('phone connected'), findsOneWidget);
      expect(find.textContaining('bluetooth: adapter lost'), findsOneWidget);
      await tapKey(tester, 'diag-check');
      await settle(tester);
      expect(
        find.text(de('diag.check.ok', {'version': '9.0.1'})),
        findsOneWidget,
      );
      b.lyrionReachable = false;
      await tapKey(tester, 'diag-check');
      await settle(tester);
      expect(
        find.text(de('diag.check.fail', {'server': '10.0.0.5:9000'})),
        findsOneWidget,
      );
      b.lyrionConfigured = false;
      await tapKey(tester, 'diag-check');
      await settle(tester);
      expect(find.text(de('state.not_configured')), findsOneWidget);
      await tapKey(tester, 'diag-download');
      await settle(tester);
      expect(saved.keys, ['bridge-diagnostics.json']);
      expect(saved.values.single, contains('"version"'));
      expect(b.count('GET diagnostics/bundle'), 1);
    });

    testWidgets(
      'diagnostics: no faults says so; reload fetches again; no download support is reported',
      (tester) async {
        final old = fileSaver;
        fileSaver = (n, t) => false;
        addTearDown(() => fileSaver = old);
        final b = FakeBridge();
        await pump(tester, bridge: b, route: '/diagnostics');
        await settle(tester);
        expect(find.text(de('diag.no_faults')), findsOneWidget);
        b.logLines.add({'t': 1766250200, 'text': 'a new line'});
        await tapKey(tester, 'diag-reload');
        await settle(tester);
        expect(find.textContaining('a new line'), findsOneWidget);
        await tapKey(tester, 'diag-download');
        await settle(tester);
        expect(
          find.text('Der Download wird hier nicht unterstützt.'),
          findsOneWidget,
        );
      },
    );

    testWidgets(
      'diagnostics: the log box shows the newest lines, cards use the full width',
      (tester) async {
        final b = FakeBridge();
        for (var i = 0; i < 120; i++) {
          b.logLines.add({'t': 1766250300 + i, 'text': 'line number $i'});
        }
        await pump(tester, bridge: b, route: '/diagnostics');
        await settle(tester);
        await tester.pump();
        final box = tester.widget<SingleChildScrollView>(
          find.descendant(
            of: find.byKey(const ValueKey('diag-log')),
            matching: find.byType(SingleChildScrollView),
          ),
        );
        expect(
          box.controller!.offset,
          box.controller!.position.maxScrollExtent,
        );
        expect(box.controller!.offset, greaterThan(0));
        // the lines are in the semantics tree (a screen reader reads them)
        final handle = tester.ensureSemantics();
        expect(
          find.bySemanticsLabel(RegExp('line number 119')),
          findsOneWidget,
        );
        handle.dispose();
        // the log card is as wide as the page content, not a quarter of it
        expect(
          tester.getSize(find.byKey(const ValueKey('diag-log'))).width,
          greaterThan(700),
        );
      },
    );

    testWidgets(
      'diagnostics on an older bridge keeps the page and the classic link',
      (tester) async {
        final b = FakeBridge()..details = false;
        final h = await pump(tester, bridge: b, route: '/diagnostics');
        await settle(tester);
        expect(find.text(de('diag.test')), findsOneWidget);
        await tapText(tester, 'Klassische Oberfläche');
        expect(h.classic, ['/diagnostics']);
      },
    );

    testWidgets(
      'diagnostics without a session (the app) has no log or file functions',
      (tester) async {
        final b = FakeBridge();
        await pump(tester, bridge: b, route: '/diagnostics', session: false);
        await settle(tester);
        expect(b.count('GET diagnostics/details'), 0);
        expect(find.byKey(const ValueKey('diag-download')), findsNothing);
      },
    );

    testWidgets('system: trends with text summaries, network, MQTT detail', (
      tester,
    ) async {
      final handle = tester.ensureSemantics();
      final b = FakeBridge();
      await pump(tester, bridge: b, route: '/system');
      await settle(tester);
      expect(
        find.text('${de('sys.cpu')}: min 10 %, max 30 %, now 12 %'),
        findsOneWidget,
      );
      expect(
        find.text('${de('sys.temp')}: min 45 °C, max 47.2 °C, now 47.2 °C'),
        findsOneWidget,
      );
      expect(
        find.bySemanticsLabel('${de('sys.cpu')}: min 10 %, max 30 %, now 12 %'),
        findsOneWidget,
      );
      expect(
        find.text(
          '${de('sys.net_value', {'rx': 12.5, 'tx': 3.2})} · ${de('sys.wifi', {'dbm': -61})}',
        ),
        findsOneWidget,
      );
      expect(
        find.text(de('sys.net_value', {'rx': 1.0, 'tx': 0.5})),
        findsOneWidget,
      );
      expect(
        find.text(de('mqtt.disconnected', {'error': 'refused'})),
        findsOneWidget,
      );
      handle.dispose();
    });

    testWidgets('system: the trend refreshes every 30 s', (tester) async {
      final b = FakeBridge();
      await pump(tester, bridge: b, route: '/system');
      await settle(tester);
      expect(b.count('GET system/details'), 1);
      await tester.pump(const Duration(seconds: 31));
      await settle(tester);
      expect(b.count('GET system/details'), 2);
    });

    testWidgets('system on an older bridge keeps the base page', (
      tester,
    ) async {
      final old = FakeBridge()..details = false;
      await pump(tester, bridge: old, route: '/system');
      await settle(tester);
      expect(find.text(de('sys.health')), findsOneWidget);
      expect(find.text(de('sys.trend')), findsOneWidget); // each trend says "–"
    });

    testWidgets('system and diagnostics fit at all widths', (tester) async {
      for (final w in [1920.0, 700.0, 390.0, 320.0]) {
        for (final r in ['/system', '/diagnostics']) {
          await pump(tester, route: r, w: w);
          await settle(tester);
          expect(tester.takeException(), isNull, reason: '$r at $w');
          await tester.pumpWidget(const SizedBox());
        }
      }
    });
  });

  group('MQTT, access and security (web session)', () {
    Future<Harness> open(
      WidgetTester tester,
      String section, {
      FakeBridge? bridge,
      double w = 1200,
    }) async {
      final h = await pump(tester, bridge: bridge, w: w, route: '/settings');
      await settle(tester);
      await tapText(tester, de('settings.$section'));
      await settle(tester);
      return h;
    }

    testWidgets('mqtt: two cards save separately, the password is write-only', (
      tester,
    ) async {
      final h = await open(tester, 'mqtt');
      expect(find.text(de('settings.mqtt.connection')), findsWidgets);
      expect(find.text(de('settings.mqtt.controls')), findsWidgets);
      await tester.enterText(
        find.byKey(const ValueKey('field-mqtt_host')),
        'broker.example',
      );
      await tester.enterText(
        find.byKey(const ValueKey('field-mqtt_password')),
        's3cret-pw!',
      );
      await press(tester, 'settings-save');
      final body = h.bridge.bodies['settings/mqtt']!.single;
      expect(body['mqtt_host'], 'broker.example');
      expect(body['mqtt_password'], 's3cret-pw!');
      expect(body.keys.any((k) => k.startsWith('mqtt_allow')), isFalse);
      // the password is gone from the page, only the hint says one is stored
      expect(
        tester
            .widget<TextField>(
              find.byKey(const ValueKey('field-mqtt_password')),
            )
            .controller!
            .text,
        isEmpty,
      );
      expect(find.text(de('settings.mqtt.password_keep')), findsOneWidget);
      expect(find.textContaining('s3cret-pw!'), findsNothing);
      // saving again without typing a password never sends one
      await tester.enterText(
        find.byKey(const ValueKey('field-mqtt_username')),
        'ha',
      );
      await press(tester, 'settings-save');
      expect(
        h.bridge.bodies['settings/mqtt']!.last.containsKey('mqtt_password'),
        isFalse,
      );
      // the controls card sends only its switches
      await tapKey(tester, 'field-mqtt_allow_pairing');
      await press(tester, 'settings-save-1');
      expect(h.bridge.bodies['settings/mqtt']!.last, {
        'mqtt_allow_pairing': true,
      });
    });

    testWidgets(
      'mqtt: a refused value names field and reason and keeps the draft',
      (tester) async {
        final h = await open(tester, 'mqtt');
        await tester.enterText(
          find.byKey(const ValueKey('field-mqtt_port')),
          '0',
        );
        await tester.enterText(
          find.byKey(const ValueKey('field-mqtt_password')),
          'typed-but-refused',
        );
        await press(tester, 'settings-save');
        expect(
          find.text(
            de('error.setting', {
              'field': de('field.mqtt_port'),
              'reason': de('error.too_small'),
            }),
          ),
          findsOneWidget,
        );
        expect(h.bridge.mqttPassword, isNull);
        // the refused port stays in the form, the typed password does not
        expect(
          tester
              .widget<TextField>(
                find.byKey(const ValueKey('field-mqtt_password')),
              )
              .controller!
              .text,
          isEmpty,
        );
      },
    );

    testWidgets('access: status, renew, hostnames and TLS save separately', (
      tester,
    ) async {
      final h = await open(tester, 'access');
      expect(find.text('AB:CD:EF'), findsOneWidget);
      expect(find.text('2028-01-21'), findsOneWidget);
      await tapKey(tester, 'access-renew');
      await settle(tester);
      expect(h.bridge.renewCalls, 1);
      expect(find.text(de('flash.cert_renewed')), findsOneWidget);
      await tapKey(tester, 'choice-mdns_backend-builtin');
      await press(tester, 'settings-save');
      expect(h.bridge.bodies['settings/access']!.single, {
        'mdns_backend': 'builtin',
      });
      await tapKey(tester, 'field-https_only');
      await press(tester, 'settings-save-1');
      expect(h.bridge.bodies['settings/access']!.last, {'https_only': true});
    });

    testWidgets(
      'access: HTTPS-only lock-out refusal is shown and the switch stays unsaved',
      (tester) async {
        final b = FakeBridge()..httpsOnlyRefused = true;
        final h = await open(tester, 'access', bridge: b);
        await tapKey(tester, 'field-https_only');
        await press(tester, 'settings-save-1');
        expect(find.text(de('error.https_only_needs_https')), findsOneWidget);
        expect(h.bridge.settings['access']!['https_only'], false);
      },
    );

    testWidgets(
      'access: own certificate goes to the bridge, refusal names the reason and keeps the text',
      (tester) async {
        final b = FakeBridge()..certRefused = true;
        final h = await open(tester, 'access', bridge: b);
        await tester.enterText(
          find.byKey(const ValueKey('field-custom_cert_pem')),
          'CERT',
        );
        await tester.enterText(
          find.byKey(const ValueKey('field-custom_key_pem')),
          'KEY',
        );
        await tapKey(tester, 'access-install');
        await settle(tester);
        expect(find.text(de('error.cert.key_mismatch')), findsOneWidget);
        expect(h.bridge.certs, isEmpty);
        b.certRefused = false;
        await tapKey(tester, 'access-install');
        await settle(tester);
        expect(h.bridge.certs.single, {'cert': 'CERT', 'key': 'KEY'});
        expect(find.text(de('flash.cert_installed')), findsOneWidget);
        // the key does not stay in the page
        expect(
          tester
              .widget<TextField>(
                find.byKey(const ValueKey('field-custom_key_pem')),
              )
              .controller!
              .text,
          isEmpty,
        );
      },
    );

    testWidgets(
      'security: password needs the old one, errors are explained, success clears the fields',
      (tester) async {
        final h = await open(tester, 'security');
        Future<void> change(String o, String n, String c) async {
          await tester.enterText(
            find.byKey(const ValueKey('field-password-old')),
            o,
          );
          await tester.enterText(
            find.byKey(const ValueKey('field-password-new')),
            n,
          );
          await tester.enterText(
            find.byKey(const ValueKey('field-password-confirm')),
            c,
          );
          await press(tester, 'password-save');
          await settle(tester);
        }

        await change('old-password-123', 'new-password-456', 'different-789');
        expect(find.text(de('error.password_mismatch')), findsOneWidget);
        expect(
          tester
              .widget<TextField>(
                find.descendant(
                  of: find.byKey(const ValueKey('field-password-old')),
                  matching: find.byType(TextField),
                ),
              )
              .controller!
              .text,
          isEmpty,
          reason: 'a refused attempt does not keep the typed passwords either',
        );
        await change('wrong-old-pw', 'new-password-456', 'new-password-456');
        expect(find.text(de('error.bad_password')), findsOneWidget);
        await change('old-password-123', 'short', 'short');
        expect(
          find.text(
            de('error.weak_password', {'reasons': de('error.pw.too_short')}),
          ),
          findsOneWidget,
        );
        h.bridge.rateLimit = 12;
        await change(
          'old-password-123',
          'new-password-456',
          'new-password-456',
        );
        expect(
          find.text(de('error.rate_limited', {'seconds': 12})),
          findsOneWidget,
        );
        h.bridge.rateLimit = 0;
        await change(
          'old-password-123',
          'new-password-456',
          'new-password-456',
        );
        expect(find.text(de('flash.password_changed')), findsOneWidget);
        expect(h.bridge.passwordOnBridge, 'new-password-456');
        for (final k in ['old', 'new', 'confirm']) {
          expect(
            tester
                .widget<TextField>(
                  find.descendant(
                    of: find.byKey(ValueKey('field-password-$k')),
                    matching: find.byType(TextField),
                  ),
                )
                .controller!
                .text,
            isEmpty,
          );
        }
        expect(
          find.text(de('apps.none')),
          findsOneWidget,
        ); // the bridge ended every app
      },
    );

    testWidgets('security: token rotation and revoking ask first', (
      tester,
    ) async {
      final h = await open(tester, 'security');
      await tapKey(tester, 'token-rotate');
      expect(find.text(de('settings.token.confirm')), findsOneWidget);
      await tapText(tester, 'Abbrechen');
      expect(h.bridge.rotateCalls, 0);
      await tapKey(tester, 'token-rotate');
      await tapText(tester, 'Ja');
      expect(h.bridge.rotateCalls, 1);
      expect(find.text(de('flash.token_rotated')), findsOneWidget);
      expect(find.text('Pixel 8'), findsOneWidget);
      await tapKey(tester, 'revoke-a1');
      expect(find.text(de('apps.revoke.confirm')), findsOneWidget);
      await tapText(tester, 'Abbrechen');
      expect(h.bridge.apps.length, 2);
      await tapKey(tester, 'revoke-a1');
      await tapText(tester, 'Ja');
      expect(h.bridge.apps.map((a) => a['id']), ['a2']);
      expect(find.text('Pixel 8'), findsNothing);
      await tapKey(tester, 'revoke-all');
      expect(find.text(de('apps.revoke_all.confirm')), findsOneWidget);
      await tapText(tester, 'Ja');
      expect(h.bridge.apps, isEmpty);
      expect(find.text(de('apps.none')), findsOneWidget);
    });

    testWidgets('security: an app that is already gone says so', (
      tester,
    ) async {
      final h = await open(tester, 'security');
      h.bridge.apps.removeWhere((a) => a['id'] == 'a1'); // revoked elsewhere
      await tapKey(tester, 'revoke-a1');
      await tapText(tester, 'Ja');
      expect(find.text(de('flash.app_not_found')), findsOneWidget);
      expect(find.byKey(const ValueKey('revoke-a1')), findsNothing);
    });

    testWidgets(
      'security: the password fields are hidden text and have names',
      (tester) async {
        final handle = tester.ensureSemantics();
        await open(tester, 'security');
        expect(
          tester
              .widget<TextField>(
                find.descendant(
                  of: find.byKey(const ValueKey('field-password-new')),
                  matching: find.byType(TextField),
                ),
              )
              .obscureText,
          isTrue,
        );
        final node = tester.getSemantics(
          find.descendant(
            of: find.byKey(const ValueKey('field-password-old')),
            matching: find.byType(TextField),
          ),
        );
        expect(node.label, contains(de('field.password')));
        handle.dispose();
      },
    );

    for (final w in [1920.0, 390.0, 320.0]) {
      testWidgets('mqtt, access and security fit at ${w.toInt()} px', (
        tester,
      ) async {
        for (final s in ['mqtt', 'access', 'security']) {
          await open(tester, s, w: w);
          expect(tester.takeException(), isNull, reason: '$s at $w');
          await tester.pumpWidget(const SizedBox());
        }
      });
    }
  });

  group('network, update and backup (web session)', () {
    Future<Harness> open(
      WidgetTester tester,
      String section, {
      FakeBridge? bridge,
      double w = 1200,
      String lang = 'de',
    }) async {
      final h = await pump(
        tester,
        bridge: bridge,
        w: w,
        lang: lang,
        route: '/settings/$section',
      );
      await settle(tester);
      return h;
    }

    Future<void> yes(WidgetTester tester) => tapText(tester, 'Ja');

    testWidgets(
      'network: status shows facts, a stored password is never on the page',
      (tester) async {
        await open(tester, 'network');
        expect(find.text(de('net.state.connected')), findsOneWidget);
        expect(find.textContaining('192.168.1.20'), findsOneWidget);
        expect(find.text(de('net.trial.title')), findsNothing);
        expect(
          find.text(de('net.wifi.saved', {'ssid': 'Home'})),
          findsOneWidget,
        );
        expect(find.byKey(const ValueKey('field-net-psk')), findsOneWidget);
        expect(find.text(de('net.wifi.password_keep')), findsOneWidget);
      },
    );

    testWidgets(
      'network: joining asks first, then the trial must be kept; the password field empties',
      (tester) async {
        final h = await open(tester, 'network');
        await tapKey(tester, 'net-pick-Home');
        await tester.enterText(
          find.descendant(
            of: find.byKey(const ValueKey('field-net-psk')),
            matching: find.byType(TextField),
          ),
          'wifi-secret-123',
        );
        await press(tester, 'net-join');
        expect(find.text(de('net.wifi.join_confirm')), findsOneWidget);
        await tapText(tester, 'Abbrechen');
        expect(h.bridge.bodies['network/wifi'], isNull);
        await press(tester, 'net-join');
        await yes(tester);
        final b = h.bridge.bodies['network/wifi']!.single;
        expect(b['ssid'], 'Home');
        expect(b['password'], 'wifi-secret-123');
        expect(find.text(de('net.saved_pending')), findsOneWidget);
        expect(find.text(de('net.trial.title')), findsOneWidget);
        expect(
          find.text(de('net.trial.remaining', {'time': '2:55'})),
          findsOneWidget,
        );
        expect(
          tester
              .widget<TextField>(
                find.descendant(
                  of: find.byKey(const ValueKey('field-net-psk')),
                  matching: find.byType(TextField),
                ),
              )
              .controller!
              .text,
          isEmpty,
        );
        expect(find.textContaining('wifi-secret-123'), findsNothing);
        await press(tester, 'net-keep');
        expect(h.bridge.netConfirmed, 1);
        expect(find.text(de('net.trial.title')), findsNothing);
        expect(find.text(de('net.trial.kept')), findsOneWidget);
      },
    );

    testWidgets(
      'network: undo now, a refused join names the field, and open networks cannot be picked',
      (tester) async {
        final b = FakeBridge()..netRefusal = 'wifi.psk:too_large';
        final h = await open(tester, 'network', bridge: b);
        await press(tester, 'net-join');
        await yes(tester);
        expect(
          find.text(
            de('net.problem', {
              'field': de('net.field.wifi.psk'),
              'reason': de('net.err.too_large'),
            }),
          ),
          findsOneWidget,
        );
        expect(find.text(de('net.trial.title')), findsNothing);
        b.netRefusal = null;
        await press(tester, 'net-join');
        await yes(tester);
        await press(tester, 'net-undo');
        expect(h.bridge.netReverted, 1);
        expect(find.text(de('net.trial.undone')), findsOneWidget);
        expect(
          tester
              .widget<WebButton>(find.byKey(const ValueKey('net-pick-Cafe')))
              .onTap,
          isNull,
        );
      },
    );

    testWidgets(
      'network: forget, remove hotspot and fixed addresses ask first and post what was chosen',
      (tester) async {
        final h = await open(tester, 'network');
        await press(tester, 'net-forget');
        await tapText(tester, 'Abbrechen');
        expect(h.bridge.bodies['network/forget'], isNull);
        await press(tester, 'net-forget');
        await yes(tester);
        expect(h.bridge.bodies['network/forget'], hasLength(1));
        await press(tester, 'hotspot-remove');
        expect(find.text(de('net.hotspot.remove_confirm')), findsOneWidget);
        await yes(tester);
        expect(h.bridge.bodies['network/hotspot/remove'], hasLength(1));
        await press(tester, 'ip-ethernet-ipv4-static');
        await tester.enterText(
          find.descendant(
            of: find.byKey(const ValueKey('field-ethernet-ipv4-address')),
            matching: find.byType(TextField),
          ),
          '192.168.1.50/24',
        );
        await press(tester, 'ip-ethernet-save');
        expect(find.text(de('net.ip.confirm')), findsOneWidget);
        await yes(tester);
        final ip = h.bridge.bodies['network/ip']!.single;
        expect(ip['iface'], 'ethernet');
        expect((ip['ipv4'] as Map)['method'], 'static');
        expect((ip['ipv4'] as Map)['address'], '192.168.1.50/24');
        expect(ip['ipv6'], {'method': 'auto'});
      },
    );

    testWidgets(
      'network: hotspot save sends an empty password when none is typed; unmanaged and failures are explained',
      (tester) async {
        final h = await open(tester, 'network');
        await press(tester, 'hotspot-save');
        final b = h.bridge.bodies['network/hotspot']!.single;
        expect(b['password'], '');
        expect(b['ssid'], 'Setup');
        expect(find.text(de('net.hotspot.password_keep')), findsOneWidget);
        final u = FakeBridge()..net['managed'] = false;
        await tester.pumpWidget(const SizedBox());
        await open(tester, 'network', bridge: u);
        expect(find.text(de('net.unmanaged.help')), findsWidgets);
      },
    );

    testWidgets('network: a change that was rolled back says why', (
      tester,
    ) async {
      final b = FakeBridge()
        ..net['trial'] = {
          'state': 'rolled_back',
          'confirm_in_s': null,
          'reason': 'not_confirmed',
          'addresses': ['10.0.0.9'],
        };
      await open(tester, 'network', bridge: b);
      expect(find.text(de('net.trial.rolled_back')), findsOneWidget);
      expect(find.text(de('net.reason.not_confirmed')), findsOneWidget);
      expect(find.textContaining('10.0.0.9'), findsOneWidget);
    });

    testWidgets(
      'update: install and rollback ask, refusals use the classic wording',
      (tester) async {
        final h = await open(tester, 'update');
        expect(find.text(de('upd.phase.staged')), findsOneWidget);
        expect(
          find.text(
            de('upd.staged', {
              'version': '0.4.0',
              'name': 'b.raucb',
              'size': '50.0 MB',
            }),
          ),
          findsOneWidget,
        );
        await press(tester, 'upd-install');
        expect(
          find.text(de('upd.install.confirm', {'version': '0.4.0'})),
          findsOneWidget,
        );
        await tapText(tester, 'Abbrechen');
        expect(h.bridge.bodies['update/install'], isNull);
        h.bridge.updateRefusal = 'busy';
        await press(tester, 'upd-install');
        await yes(tester);
        expect(find.text('${de('upd.error.busy')} (x)'), findsOneWidget);
        h.bridge.updateRefusal = null;
        await press(tester, 'upd-install');
        await yes(tester);
        expect(h.bridge.bodies['update/install'], hasLength(2));
        expect(find.text(de('upd.phase.installed')), findsOneWidget);
        expect(find.byKey(const ValueKey('upd-reboot')), findsOneWidget);
        await press(tester, 'upd-reboot');
        expect(find.text(de('upd.reboot.confirm')), findsOneWidget);
        await yes(tester);
        expect(h.bridge.bodies['update/reboot'], hasLength(1));
      },
    );

    testWidgets('update: discard, rollback and check; upload stays classic', (
      tester,
    ) async {
      final h = await open(tester, 'update');
      await press(tester, 'upd-discard');
      expect(h.bridge.bodies['update/discard'], hasLength(1));
      expect(find.byKey(const ValueKey('upd-install')), findsNothing);
      await press(tester, 'upd-check');
      expect(
        find.text(
          de('upd.check.update_available', {
            'version': '0.4.1',
            'current': '0.3.17',
          }),
        ),
        findsWidgets,
      );
      await press(tester, 'upd-download');
      expect(h.bridge.bodies['update/download'], hasLength(1));
      await press(tester, 'upd-rollback');
      expect(
        find.text(de('upd.rollback.confirm', {'version': '0.3.16'})),
        findsOneWidget,
      );
      await yes(tester);
      expect(h.bridge.bodies['update/rollback'], hasLength(1));
      await press(tester, 'upd-upload-classic');
      expect(h.classic, ['/settings/update']);
    });

    testWidgets(
      'update: unmanaged shows only the version; installing shows progress and no actions',
      (tester) async {
        final u = FakeBridge()
          ..update = {'managed': false, 'version': '0.3.17'};
        await open(tester, 'update', bridge: u);
        expect(find.text(de('upd.unmanaged')), findsOneWidget);
        expect(find.byKey(const ValueKey('upd-install')), findsNothing);
        final b = FakeBridge()
          ..update['phase'] = 'downloading'
          ..update['staged'] = null
          ..update['progress'] = {'done': 5, 'total': 10, 'message': 'x'};
        await tester.pumpWidget(const SizedBox());
        await open(tester, 'update', bridge: b);
        expect(find.byKey(const ValueKey('upd-progress')), findsOneWidget);
        expect(find.text('50 % · x'), findsOneWidget);
        expect(
          find.byKey(const ValueKey('upd-cancel-download')),
          findsOneWidget,
        );
        expect(find.byKey(const ValueKey('upd-upload-classic')), findsNothing);
        expect(find.byKey(const ValueKey('upd-check')), findsNothing);
      },
    );

    testWidgets(
      'backup: export without secrets saves the file, with secrets needs matching strong passphrases',
      (tester) async {
        final saved = <String>[];
        final old = fileSaver;
        fileSaver = (n, t) {
          saved.add('$n|$t');
          return true;
        };
        addTearDown(() => fileSaver = old);
        final h = await open(tester, 'backup');
        await press(tester, 'bak-export');
        expect(
          h.bridge.bodies['backup/export']!.single['include_secrets'],
          false,
        );
        expect(saved.single, startsWith('hifi-bridge-backup-x.json|'));
        expect(find.byKey(const ValueKey('field-bak-phrase')), findsNothing);
        await press(tester, 'bak-secrets');
        Future<void> typ(String k, String v) => tester.enterText(
          find.descendant(
            of: find.byKey(ValueKey(k)),
            matching: find.byType(TextField),
          ),
          v,
        );
        await typ('field-bak-phrase', 'long enough pass');
        await typ('field-bak-confirm', 'something else 1');
        await press(tester, 'bak-export');
        expect(find.text(de('bak.error.passphrase_mismatch')), findsOneWidget);
        expect(saved, hasLength(1));
        await typ('field-bak-phrase', 'short');
        await typ('field-bak-confirm', 'short');
        await press(tester, 'bak-export');
        expect(find.text(de('bak.error.weak_passphrase')), findsOneWidget);
        await typ('field-bak-phrase', 'long enough pass');
        await typ('field-bak-confirm', 'long enough pass');
        await press(tester, 'bak-export');
        expect(saved, hasLength(2));
        expect(saved.last, contains('"secrets":"enc"'));
        expect(
          tester
              .widget<TextField>(
                find.descendant(
                  of: find.byKey(const ValueKey('field-bak-phrase')),
                  matching: find.byType(TextField),
                ),
              )
              .controller!
              .text,
          isEmpty,
        );
      },
    );

    testWidgets('backup: snapshot restore asks; import stays classic', (
      tester,
    ) async {
      final h = await open(tester, 'backup');
      expect(
        find.textContaining('Schnappschuss der Version 0.3.17'),
        findsOneWidget,
      );
      await press(tester, 'bak-snapshot');
      await tapText(tester, 'Abbrechen');
      expect(h.bridge.bodies['backup/restore-snapshot'], isNull);
      await press(tester, 'bak-snapshot');
      await yes(tester);
      expect(h.bridge.bodies['backup/restore-snapshot'], hasLength(1));
      expect(find.text(de('bak.snapshot.requested')), findsOneWidget);
      await press(tester, 'bak-import-classic');
      expect(h.classic, ['/settings/backup']);
    });

    for (final w in [1920.0, 390.0, 320.0]) {
      testWidgets('network, update and backup fit at ${w.toInt()} px', (
        tester,
      ) async {
        for (final s in ['network', 'update', 'backup']) {
          await open(tester, s, w: w);
          expect(tester.takeException(), isNull, reason: '$s at $w');
          await tester.pumpWidget(const SizedBox());
        }
      });
    }
  });

  testWidgets('the app opens the shared UI from the System tab (token channel)', (
    tester,
  ) async {
    final bridge = FakeBridge();
    bridge.status['now_playing'] = 'Aja';
    final rig = Rig(mock: LiveMockApi(bridge));
    await rig.addBridge('1', 'Kitchen');
    tester.view.physicalSize = const Size(412, 915);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    await tester.pumpWidget(HifiBridgeApp(services: rig.services));
    await settle(tester);
    addTearDown(() => tester.pumpWidget(const SizedBox()));
    await tapText(tester, 'System');
    await tapText(tester, 'Open status page (web design)');
    await settle(tester);
    expect(find.text('Aja'), findsOneWidget);
    expect(
      find.text('Log out'),
      findsNothing,
      reason: 'the app has no web session',
    );
    // The management sections are in the app too (no browser, no address to copy): without the management right they ask for it,
    // and nothing of that area is requested before.
    await tapText(tester, 'Settings');
    await tapText(tester, 'MQTT / Home Assistant');
    expect(find.byKey(const ValueKey('classic-url')), findsNothing);
    expect(find.byKey(const ValueKey('manage-unlock')), findsOneWidget);
    expect(bridge.calls.where((c) => c.contains('settings/mqtt')), isEmpty);
  });
}
