// "Playback target" of the shared Flutter configuration (lib/src/target):
// API mapping and widgets against a FAKE channel - no bridge, no network.
import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:hifi_bridge/main.dart';
import 'package:hifi_bridge/src/target/target_api.dart';
import 'package:hifi_bridge/src/ui/app_theme.dart';
import 'package:hifi_bridge/src/status_page/controls.dart';
import 'package:hifi_bridge/src/status_page/target_view.dart';

import '../test_support/fakes.dart';

const arb = 'aa:bb:cc:00:00:0a';

Map<String, Object?> overview({
  String active = 'lyrion',
  String? lyrionLabel = 'Wohnzimmer + Arbeitszimmer',
  String state = 'unconfirmed',
  bool lyrionReady = true,
  String? dlnaLabel = 'RX-V575',
  bool dlnaReady = true,
}) => {
  'active': active,
  'lyrion': {
    'host': '192.168.0.100',
    'port': 9000,
    'saved': lyrionLabel == null ? null : {'label': lyrionLabel},
    'saved_state': lyrionLabel == null ? 'none' : state,
    'ready': lyrionReady,
  },
  'dlna': {
    'saved': dlnaLabel == null ? null : {'label': dlnaLabel},
    'ready': dlnaReady,
  },
};

final liveList = {
  'saved_state': 'changed',
  'targets': [
    {
      'kind': 'group',
      'id': arb,
      'name': 'Arbeitszimmer + Wohnzimmer',
      'model': null,
      'connected': true,
      'saved': false,
    },
    {
      'kind': 'player',
      'id': 'dev-4087ed2b',
      'name': 'Wohnzimmer',
      'model': 'SqueezeESP32',
      'connected': true,
      'saved': false,
    },
    {
      'kind': 'player',
      'id': arb,
      'name': 'Arbeitszimmer',
      'model': 'CastBridge',
      'connected': false,
      'saved': false,
    },
  ],
};

/// Answers by path; records every call as "GET path" / "POST path {json}".
class FakeChannel implements JsonChannel {
  FakeChannel(this.routes);
  final Map<String, JsonReply Function(Map<String, Object?>? body)> routes;
  final calls = <String>[];

  static JsonReply ok(Object json) => JsonReply(200, jsonEncode(json));

  @override
  Future<JsonReply> call(String path, [Map<String, Object?>? body]) async {
    calls.add(body == null ? 'GET $path' : 'POST $path ${jsonEncode(body)}');
    final route = routes[path];
    if (route == null) return const JsonReply(404, '{"error": "not_found"}');
    return route(body);
  }
}

class TargetMockApi extends MockApi implements TargetSource {
  TargetMockApi(this.channel);
  final FakeChannel channel;
  @override
  JsonChannel get targetChannel => channel;
}

Future<void> settle(WidgetTester tester) async {
  for (var i = 0; i < 10; i++) {
    await tester.pump(const Duration(milliseconds: 100));
  }
}

Future<void> pumpPage(
  WidgetTester tester,
  FakeChannel ch, {
  String lang = 'de',
}) async {
  tester.view.physicalSize = const Size(412, 915);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(
    MaterialApp(
      theme: appTheme(Brightness.light),
      locale: Locale(lang),
      supportedLocales: const [Locale('de'), Locale('en')],
      localizationsDelegates: GlobalMaterialLocalizations.delegates,
      home: TargetShellPage(api: TargetApi(ch), deviceName: 'Küche'),
    ),
  );
  await settle(tester);
}

Future<void> tap(WidgetTester tester, Finder f) async {
  await tester.ensureVisible(f);
  await settle(tester);
  await tester.tap(f);
  await settle(tester);
}

void main() {
  testWidgets(
    'overview: one card per system, unconfirmed name labelled, no server asked',
    (tester) async {
      final ch = FakeChannel({
        'playback/targets': (_) => FakeChannel.ok(overview()),
      });
      await pumpPage(tester, ch);
      expect(ch.calls, ['GET playback/targets']);
      expect(find.text('Wiedergabeziel'), findsOneWidget);
      expect(find.byKey(const ValueKey('card-lyrion')), findsOneWidget);
      expect(find.byKey(const ValueKey('card-dlna')), findsOneWidget);
      expect(find.text('Aktiv'), findsOneWidget);
      expect(find.text('Wohnzimmer + Arbeitszimmer'), findsOneWidget);
      expect(
        tester.widget<Text>(find.byKey(const ValueKey('label-lyrion'))).data,
        'Gespeichertes Ziel',
      );
      expect(
        tester.widget<Text>(find.byKey(const ValueKey('label-dlna'))).data,
        'Ziel',
      );
      expect(find.text('RX-V575'), findsOneWidget);
      // no intro, no repeated explanation, no "(saved name)" suffix, no hint
      expect(find.textContaining('Es spielt nur'), findsNothing);
      expect(find.textContaining('gespeicherter Name'), findsNothing);
      expect(find.byKey(const ValueKey('reselect')), findsNothing);
      expect(find.text('UPnP/DLNA verwenden'), findsOneWidget);
      expect(find.text('Lyrion verwenden'), findsNothing); // active: no "use"
      expect(find.text('Ziel ändern'), findsNWidgets(2));
      expect(
        find.textContaining('dev-4087ed2b', findRichText: true),
        findsNothing,
      );
      expect(find.textContaining('Heute', findRichText: true), findsNothing);
      expect(
        find.textContaining('Jetzt aktiv', findRichText: true),
        findsNothing,
      );
    },
  );

  testWidgets('cards keep separate semantics nodes (no merged labels)', (
    tester,
  ) async {
    final ch = FakeChannel({
      'playback/targets': (_) => FakeChannel.ok(overview()),
    });
    final handle = tester.ensureSemantics();
    await pumpPage(tester, ch);
    expect(find.bySemanticsLabel('Lyrion'), findsOneWidget);
    expect(
      find.bySemanticsLabel(
        RegExp(r'^Gespeichertes Ziel\nWohnzimmer \+ Arbeitszimmer$'),
      ),
      findsOneWidget,
    );
    expect(find.bySemanticsLabel('UPnP/DLNA verwenden'), findsOneWidget);
    handle.dispose();
  });

  testWidgets('a confirmed name is shown plainly', (tester) async {
    final ch = FakeChannel({
      'playback/targets': (_) =>
          FakeChannel.ok(overview(lyrionLabel: 'Wohnzimmer', state: 'match')),
    });
    await pumpPage(tester, ch);
    expect(find.text('Gespeichertes Ziel'), findsNothing);
    expect(
      tester.widget<Text>(find.byKey(const ValueKey('label-lyrion'))).data,
      'Ziel',
    );
    expect(find.text('Wohnzimmer'), findsOneWidget);
  });

  testWidgets('a stale or unclear saved target asks to choose again', (
    tester,
  ) async {
    for (final state in ['changed', 'ambiguous', 'missing']) {
      final ch = FakeChannel({
        'playback/targets': (_) => FakeChannel.ok(overview(state: state)),
      });
      await pumpPage(tester, ch);
      expect(find.text('Bitte das Ziel erneut auswählen.'), findsOneWidget);
      expect(find.text('Gespeichertes Ziel'), findsOneWidget);
      expect(find.text('Wohnzimmer + Arbeitszimmer'), findsOneWidget);
      await tester.pumpWidget(const SizedBox());
    }
  });

  testWidgets('"use" is explicit and only for the inactive, ready system', (
    tester,
  ) async {
    var active = 'lyrion';
    final ch = FakeChannel({
      'playback/targets': (_) => FakeChannel.ok(overview(active: active)),
      'playback/activate': (b) {
        active = b!['backend'] as String;
        return FakeChannel.ok(overview(active: active));
      },
    });
    await pumpPage(tester, ch);
    await tap(tester, find.text('UPnP/DLNA verwenden'));
    expect(ch.calls.last, 'POST playback/activate {"backend":"dlna"}');
    expect(find.text('UPnP/DLNA ist jetzt aktiv.'), findsOneWidget);
    expect(find.text('Lyrion verwenden'), findsOneWidget);
    expect(find.text('UPnP/DLNA verwenden'), findsNothing);
  });

  testWidgets('an inactive system without a saved target has no "use" button', (
    tester,
  ) async {
    final ch = FakeChannel({
      'playback/targets': (_) =>
          FakeChannel.ok(overview(dlnaLabel: null, dlnaReady: false)),
    });
    await pumpPage(tester, ch);
    expect(find.text('UPnP/DLNA verwenden'), findsNothing);
    expect(find.text('Zuerst ein Gerät suchen und speichern.'), findsOneWidget);
    expect(
      find.textContaining('Noch keins gespeichert', findRichText: true),
      findsOneWidget,
    );
  });

  testWidgets(
    'Lyrion: stale name preselects nothing; saving a group switches nothing',
    (tester) async {
      final ch = FakeChannel({
        'playback/targets': (_) => FakeChannel.ok(overview(active: 'dlna')),
        'lyrion/targets': (_) => FakeChannel.ok(liveList),
        'lyrion/target': (b) => FakeChannel.ok(
          overview(
            active: 'dlna',
            lyrionLabel: 'Arbeitszimmer + Wohnzimmer',
            state: 'match',
          ),
        ),
      });
      await pumpPage(tester, ch);
      await tap(
        tester,
        find.descendant(
          of: find.byKey(const ValueKey('card-lyrion')),
          matching: find.text('Ziel ändern'),
        ),
      );
      expect(ch.calls.last, 'GET lyrion/targets');
      expect(find.byKey(const ValueKey('unclear')), findsOneWidget);
      expect(find.text('Bitte das Ziel erneut auswählen.'), findsOneWidget);
      // the saved name is not repeated on this page
      expect(find.textContaining('Wohnzimmer + Arbeitszimmer'), findsNothing);
      final save = find.widgetWithText(WebButton, 'Ziel speichern');
      expect(tester.widget<WebButton>(save).onTap, isNull); // nothing selected
      await tap(tester, find.byKey(const ValueKey('entry-group:$arb')));
      await tap(tester, save);
      expect(
        ch.calls,
        contains('POST lyrion/target {"kind":"group","id":"$arb"}'),
      );
      expect(ch.calls.where((c) => c.contains('activate')), isEmpty);
      expect(
        find.textContaining('gilt erst nach „Lyrion verwenden“'),
        findsOneWidget,
      );
    },
  );

  testWidgets('Lyrion offline: error, server form still usable and validated', (
    tester,
  ) async {
    final ch = FakeChannel({
      'playback/targets': (_) => FakeChannel.ok(overview()),
      'lyrion/targets': (_) =>
          const JsonReply(503, '{"error": "lms_unreachable"}'),
      'lyrion/server': (b) => FakeChannel.ok(overview()),
    });
    await pumpPage(tester, ch);
    await tap(
      tester,
      find.descendant(
        of: find.byKey(const ValueKey('card-lyrion')),
        matching: find.text('Ziel ändern'),
      ),
    );
    expect(
      find.textContaining('Lyrion-Server ist nicht erreichbar'),
      findsOneWidget,
    );
    await tester.enterText(find.byKey(const ValueKey('port')), '70000');
    await tap(tester, find.text('Server speichern'));
    expect(find.text('Port 1–65535'), findsOneWidget);
    expect(ch.calls.where((c) => c.startsWith('POST lyrion/server')), isEmpty);
    await tester.enterText(find.byKey(const ValueKey('port')), '9001');
    await tap(tester, find.text('Server speichern'));
    expect(
      ch.calls,
      contains('POST lyrion/server {"host":"192.168.0.100","port":9001}'),
    );
  });

  testWidgets('UPnP/DLNA: searches only on request, saves without switching', (
    tester,
  ) async {
    final ch = FakeChannel({
      'playback/targets': (_) => FakeChannel.ok(overview()),
      'dlna/search': (_) => FakeChannel.ok({
        'renderers': [
          {
            'id': 'uuid:rx',
            'name': 'RX-V575',
            'model': 'Yamaha',
            'saved': true,
          },
          {'id': 'uuid:k', 'name': 'Küche', 'model': null, 'saved': false},
        ],
      }),
      'dlna/renderer': (b) => FakeChannel.ok(overview(dlnaLabel: 'Küche')),
    });
    await pumpPage(tester, ch);
    await tap(
      tester,
      find.descendant(
        of: find.byKey(const ValueKey('card-dlna')),
        matching: find.text('Ziel ändern'),
      ),
    );
    expect(ch.calls, ['GET playback/targets']); // opening does not search
    await tap(tester, find.text('Geräte suchen'));
    expect(ch.calls.last, 'POST dlna/search {}');
    await tap(tester, find.byKey(const ValueKey('renderer-Küche')));
    await tap(tester, find.widgetWithText(WebButton, 'Ziel speichern'));
    expect(ch.calls.last, 'POST dlna/renderer {"id":"uuid:k"}');
    expect(ch.calls.where((c) => c.contains('activate')), isEmpty);
    expect(
      find.textContaining('gilt erst nach „UPnP/DLNA verwenden“'),
      findsOneWidget,
    );
  });

  testWidgets('older bridge software is said as such (named and unnamed 404)', (
    tester,
  ) async {
    for (final body in ['{"error": "not_found"}', '<html>404</html>']) {
      final ch = FakeChannel({'playback/targets': (_) => JsonReply(404, body)});
      await pumpPage(tester, ch);
      expect(
        find.textContaining('Bridge-Software bietet diese Seite noch nicht'),
        findsOneWidget,
      );
      await tester.pumpWidget(const SizedBox());
    }
  });

  testWidgets('English texts', (tester) async {
    final ch = FakeChannel({
      'playback/targets': (_) => FakeChannel.ok(overview()),
    });
    await pumpPage(tester, ch, lang: 'en');
    expect(find.text('Playback target'), findsOneWidget);
    expect(find.text('Use UPnP/DLNA'), findsOneWidget);
    expect(find.text('Saved target'), findsOneWidget);
    expect(find.text('Target'), findsOneWidget);
  });

  test('API errors: refused codes, sign-out, bad answers', () async {
    Future<TargetError> err(JsonReply r) async {
      try {
        await TargetApi(FakeChannel({'playback/targets': (_) => r})).overview();
      } on TargetError catch (e) {
        return e;
      }
      fail('no error');
    }

    expect(
      (await err(const JsonReply(401, '{"error": "unauthorized"}'))).failure,
      TargetFailure.signedOut,
    );
    final scope = await err(
      const JsonReply(403, '{"error": "scope", "required": "manage"}'),
    );
    expect((scope.failure, scope.code), (TargetFailure.refused, 'scope'));
    expect(
      (await err(const JsonReply(200, 'not json'))).failure,
      TargetFailure.badResponse,
    );
    expect(
      (await err(const JsonReply(200, '{"active": 1}'))).failure,
      TargetFailure.badResponse,
    );
    expect(
      (await err(const JsonReply(500, 'boom'))).failure,
      TargetFailure.badResponse,
    );
  });

  testWidgets('same shell as the Bluetooth settings: brand, nav, back link', (
    tester,
  ) async {
    final ch = FakeChannel({
      'playback/targets': (_) => FakeChannel.ok(overview()),
    });
    await pumpPage(tester, ch);
    expect(find.text('KÜCHE'), findsOneWidget); // device name in the brand
    expect(find.text('‹ Einstellungen'), findsOneWidget);
    expect(find.byType(AppBar), findsNothing); // no foreign full-screen app bar
    expect(find.text('Bridge-Seite'), findsNothing);
    expect(find.text('Wiedergabeziel'), findsOneWidget);
  });

  testWidgets('back goes one level: sub-page -> overview -> app', (
    tester,
  ) async {
    final ch = FakeChannel({
      'playback/targets': (_) => FakeChannel.ok(overview()),
      'lyrion/targets': (_) => FakeChannel.ok(liveList),
    });
    tester.view.physicalSize = const Size(412, 915);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final nav = GlobalKey<NavigatorState>();
    await tester.pumpWidget(
      MaterialApp(
        theme: appTheme(Brightness.light),
        navigatorKey: nav,
        locale: const Locale('de'),
        supportedLocales: const [Locale('de'), Locale('en')],
        localizationsDelegates: GlobalMaterialLocalizations.delegates,
        home: const Scaffold(body: Text('app-home')),
      ),
    );
    nav.currentState!.push(
      MaterialPageRoute<void>(
        builder: (_) => TargetShellPage(api: TargetApi(ch), deviceName: 'K'),
      ),
    );
    await settle(tester);
    await tap(
      tester,
      find.descendant(
        of: find.byKey(const ValueKey('card-lyrion')),
        matching: find.text('Ziel ändern'),
      ),
    );
    expect(find.text('Lyrion-Server & Player'), findsOneWidget);
    expect(find.text('‹ Wiedergabeziel'), findsOneWidget);
    expect(find.byKey(const ValueKey('card-lyrion')), findsNothing);
    // the system's back (Android) closes the sub-page first ...
    await nav.currentState!.maybePop();
    await settle(tester);
    expect(find.byKey(const ValueKey('card-lyrion')), findsOneWidget);
    expect(find.text('app-home'), findsNothing);
    // ... then the page; the back link does the same
    await tap(tester, find.text('‹ Einstellungen'));
    expect(find.text('app-home'), findsOneWidget);
  });

  testWidgets('the sub-page back link returns to the overview', (tester) async {
    final ch = FakeChannel({
      'playback/targets': (_) => FakeChannel.ok(overview()),
    });
    await pumpPage(tester, ch);
    await tap(
      tester,
      find.descendant(
        of: find.byKey(const ValueKey('card-dlna')),
        matching: find.text('Ziel ändern'),
      ),
    );
    expect(find.text('Geräte suchen'), findsOneWidget);
    await tap(tester, find.text('‹ Wiedergabeziel'));
    expect(find.byKey(const ValueKey('card-dlna')), findsOneWidget);
    expect(ch.calls.where((c) => c == 'GET playback/targets').length, 2);
  });

  testWidgets('dark theme renders without overflow at 320 px', (tester) async {
    final ch = FakeChannel({
      'playback/targets': (_) => FakeChannel.ok(overview()),
      'lyrion/targets': (_) => FakeChannel.ok(liveList),
    });
    tester.view.physicalSize = const Size(320, 640);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    await tester.pumpWidget(
      MaterialApp(
        theme: appTheme(Brightness.dark),
        locale: const Locale('en'),
        supportedLocales: const [Locale('de'), Locale('en')],
        localizationsDelegates: GlobalMaterialLocalizations.delegates,
        home: TargetShellPage(api: TargetApi(ch), deviceName: 'K'),
      ),
    );
    await settle(tester);
    expect(find.text('Playback target'), findsOneWidget);
    await tap(
      tester,
      find.descendant(
        of: find.byKey(const ValueKey('card-lyrion')),
        matching: find.text('Change target'),
      ),
    );
    expect(tester.takeException(), isNull);
  });

  testWidgets('the app reaches the screen from the System tab', (tester) async {
    final ch = FakeChannel({
      'playback/targets': (_) => FakeChannel.ok(overview()),
    });
    final rig = Rig(mock: TargetMockApi(ch));
    await rig.addBridge('1', 'Kitchen');
    tester.view.physicalSize = const Size(412, 915);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    await tester.pumpWidget(HifiBridgeApp(services: rig.services));
    await settle(tester);
    addTearDown(() => tester.pumpWidget(const SizedBox()));
    await tap(tester, find.text('System').last);
    await tap(tester, find.byKey(const ValueKey('open-target')));
    expect(find.byKey(const ValueKey('card-lyrion')), findsOneWidget);
    expect(find.byType(AppBar), findsNothing); // the shell, not a foreign bar
    expect(find.text('‹ Settings'), findsOneWidget); // test locale: English
    expect(ch.calls, ['GET playback/targets']);
  });
}
