// The web build's start: start screen, session check, login and logout.
import 'dart:async';
import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:hifi_bridge/src/status_page/web_config_app.dart';
import 'package:hifi_bridge/src/target/target_api.dart';
import 'package:hifi_bridge/src/target/web_session.dart';
import 'package:hifi_bridge/src/ui/brand.dart';
import 'package:hifi_bridge/src/ui/splash.dart';

import '../test_support/fake_bridge.dart';

/// [FakeBridge], but the first status can be held back or replaced.
class _Channel implements JsonChannel {
  _Channel(this.bridge);
  final FakeBridge bridge;
  Completer<void>? hold;
  Object? status; // a JsonReply or a TargetError instead of the fake's
  Future<JsonReply> Function()? send; // or a request of the test's own

  @override
  Future<JsonReply> call(String path, [Map<String, Object?>? body]) async {
    if (path == 'status') {
      await hold?.future;
      if (send != null) return send!();
      final s = status;
      if (s is TargetError) throw s;
      if (s is JsonReply) return s;
    }
    return bridge.call(path, body);
  }
}

class _Rig {
  _Rig({this.theme}) {
    channel = _Channel(bridge);
  }
  final String? theme;
  final bridge = FakeBridge();
  late final _Channel channel;
  final sessions = <Completer<WebStart>>[];
  final navigated = <String>[];
  final replaced = <String>[];
  int logouts = 0;
  bool logoutWorks = true;
  Future<bool>? logoutAnswer;

  Widget get app => WebConfigApp(
    theme: theme,
    start: () => (sessions..add(Completer())).last.future,
    navigate: navigated.add,
    replace: replaced.add,
    logout: (_) async {
      logouts++;
      return logoutAnswer ?? logoutWorks;
    },
    channelFor: (csrf, lost) => channel,
  );

  Future<void> answer(WidgetTester tester, WebStart s) async {
    sessions.last.complete(s);
    await steps(tester);
  }
}

Future<void> steps(WidgetTester tester) async {
  for (var i = 0; i < 5; i++) {
    await tester.pump(const Duration(milliseconds: 100));
  }
}

const ok = WebStart(csrf: 'c');

/// Only the mark and the product name.
void expectSplash() {
  expect(find.byType(SplashScreen), findsOneWidget);
  expect(find.byType(BrandMark), findsOneWidget);
  expect(find.text('Hi-Fi Bridge'), findsOneWidget);
  expect(find.byType(Text), findsOneWidget);
  expect(find.byType(Card), findsNothing);
  expect(find.byType(AppBar), findsNothing);
  expect(find.byType(CircularProgressIndicator), findsNothing);
}

void main() {
  setUpAll(() async {
    final loader = FontLoader('BridgeSans')
      ..addFont(rootBundle.load('fonts/LiberationSans-Regular.ttf'))
      ..addFont(rootBundle.load('fonts/LiberationSans-Bold.ttf'));
    await loader.load();
  });

  Future<_Rig> open(WidgetTester tester, {String? theme}) async {
    final rig = _Rig(theme: theme);
    await tester.pumpWidget(rig.app);
    addTearDown(() => tester.pumpWidget(const SizedBox()));
    return rig;
  }

  testWidgets('a slow session check and a slow first status show only the '
      'start screen, then the pages', (tester) async {
    final rig = await open(tester);
    await tester.pump(const Duration(seconds: 5));
    expectSplash();
    // no Navigator yet: it would add a browser history entry
    expect(find.byType(Navigator), findsNothing);
    rig.channel.hold = Completer();
    await rig.answer(tester, ok);
    expectSplash();
    rig.channel.hold!.complete();
    await steps(tester);
    expect(find.byType(SplashScreen), findsNothing);
    expect(find.text('Abmelden'), findsOneWidget);
    expect(find.byType(Navigator), findsOneWidget);
    expect(rig.replaced, isEmpty);
    expect(rig.navigated, isEmpty);
    expect(tester.takeException(), isNull);
  });

  testWidgets('a status that never answers does not keep the start screen', (
    tester,
  ) async {
    final rig = await open(tester);
    rig.channel.hold = Completer();
    await rig.answer(tester, ok);
    await tester.pump(const Duration(seconds: 16));
    expect(find.byType(SplashScreen), findsNothing);
    expect(rig.replaced, isEmpty);
    rig.channel.hold!.complete();
    await steps(tester);
  });

  testWidgets('no session: once to the login, no card, no button', (
    tester,
  ) async {
    final rig = await open(tester);
    await rig.answer(tester, const WebStart(error: 'signed_out'));
    await tester.pump(const Duration(seconds: 30));
    expect(rig.replaced, ['/login?next=/app/']);
    expect(rig.navigated, isEmpty);
    expect(rig.sessions, hasLength(1));
    expectSplash();
  });

  for (final (name, status) in <(String, Object)>[
    ('401', const JsonReply(401, '{"error": "unauthenticated"}')),
    ('signed out', const TargetError(TargetFailure.signedOut)),
  ]) {
    testWidgets('session gone before the first status ($name): to the login', (
      tester,
    ) async {
      final rig = await open(tester);
      rig.channel.status = status;
      await rig.answer(tester, ok);
      await tester.pump(const Duration(seconds: 30));
      expect(rig.replaced, ['/login?next=/app/']);
      expectSplash();
    });
  }

  for (final error in ['unreachable', 'upgrade', 'scope', 'bad_response']) {
    testWidgets('$error: stays, says why, retry asks again', (tester) async {
      final rig = await open(tester);
      await rig.answer(tester, WebStart(error: error));
      expect(find.byKey(const ValueKey('gate-text')), findsOneWidget);
      expect(find.byType(BrandMark), findsOneWidget);
      expect(find.text('Hi-Fi Bridge'), findsOneWidget);
      expect(find.text('Wiedergabeziel'), findsNothing);
      await tester.tap(find.byType(OutlinedButton));
      await tester.pump();
      expectSplash();
      expect(rig.sessions, hasLength(2));
      await rig.answer(tester, ok);
      expect(find.byType(SplashScreen), findsNothing);
      expect(rig.replaced, isEmpty);
      expect(rig.navigated, isEmpty);
    });
  }

  testWidgets('a failing first status shows the pages with retry, no login', (
    tester,
  ) async {
    final rig = await open(tester);
    rig.channel.status = const TargetError(TargetFailure.unreachable);
    await rig.answer(tester, ok);
    expect(find.byType(SplashScreen), findsNothing);
    expect(find.byKey(const ValueKey('live-problem-text')), findsOneWidget);
    expect(rig.replaced, isEmpty);
  });

  testWidgets('a session lost later keeps the page and offers the login', (
    tester,
  ) async {
    final rig = await open(tester);
    await rig.answer(tester, ok);
    rig.channel.status = const JsonReply(401, '{}');
    await tester.pump(const Duration(seconds: 3));
    await steps(tester);
    expect(rig.replaced, isEmpty);
    await tester.tap(find.text('Anmelden'));
    expect(rig.navigated, ['/login?next=/app/']);
  });

  for (final works in [true, false]) {
    testWidgets('log out ${works ? 'ends the session' : 'falls back'}', (
      tester,
    ) async {
      final rig = await open(tester);
      rig.logoutWorks = works;
      await rig.answer(tester, ok);
      await tester.tap(find.text('Abmelden'));
      await steps(tester);
      expect(rig.logouts, 1);
      expect(rig.replaced, works ? ['/login?next=/app/'] : isEmpty);
      expect(rig.navigated, works ? isEmpty : ['/']);
    });
  }

  for (final theme in ['light', 'dark']) {
    testWidgets('start screen follows the bridge setting ($theme)', (
      tester,
    ) async {
      await open(tester, theme: theme);
      expect(
        Theme.of(tester.element(find.byType(BrandLockup))).brightness.name,
        theme,
      );
    });
  }

  testWidgets('500 claiming signed_out stays on the page', (tester) async {
    final rig = await open(tester);
    await rig.answer(
      tester,
      await readSession(
        () async => const JsonReply(500, '{"error": "signed_out"}'),
      ),
    );
    await tester.pump(const Duration(seconds: 30));
    expect(find.byKey(const ValueKey('gate-text')), findsOneWidget);
    expect(rig.replaced, isEmpty);
    expect(rig.navigated, isEmpty);
  });

  testWidgets('a first status that is given up: message, retry that works, '
      'no overlap, no late data', (tester) async {
    final rig = await open(tester);
    final sent = <Completer<JsonReply>>[];
    var aborted = 0;
    rig.channel.send = () =>
        withLimit(() => (sent..add(Completer())).last.future, () => aborted++);
    await rig.answer(tester, ok);
    expectSplash();
    await tester.pump(readLimit);
    await steps(tester);
    expect(aborted, 1);
    expect(find.byKey(const ValueKey('live-problem-text')), findsOneWidget);
    await tester.tap(find.text('Try again')); // no data yet: en
    await tester.tap(find.text('Try again')); // no data yet: en
    await steps(tester);
    expect(sent, hasLength(2)); // one new request, not two
    // the answer to the given-up request arrives after all: ignored
    sent.first.complete(const JsonReply(401, '{}'));
    await steps(tester);
    expect(rig.replaced, isEmpty);
    expect(find.byKey(const ValueKey('live-problem-text')), findsOneWidget);
    rig.channel.send = null;
    sent.last.complete(await rig.bridge.call('status'));
    await steps(tester);
    expect(find.byKey(const ValueKey('live-problem-text')), findsNothing);
    expect(find.text('Abmelden'), findsOneWidget);
    expect(rig.replaced, isEmpty);
    expect(rig.navigated, isEmpty);
  });

  testWidgets('log out is sent once; a failure leads to the classic page', (
    tester,
  ) async {
    final rig = await open(tester);
    final answer = Completer<bool>();
    rig.logoutAnswer = answer.future;
    await rig.answer(tester, ok);
    await tester.tap(find.text('Abmelden'));
    await tester.tap(find.text('Abmelden'));
    await steps(tester);
    expect(rig.logouts, 1);
    answer.completeError(StateError('no clear answer'));
    await steps(tester);
    expect(rig.logouts, 1);
    expect(rig.navigated, ['/']);
    expect(rig.replaced, isEmpty);
  });

  test('a lost session: 401, or a stale token on a POST only', () {
    expect(sessionLost(401, null, post: false), isTrue);
    expect(sessionLost(403, 'csrf', post: true), isTrue);
    expect(sessionLost(403, 'csrf', post: false), isFalse);
    expect(sessionLost(403, 'scope', post: true), isFalse);
    expect(sessionLost(500, 'signed_out', post: false), isFalse);
  });

  group('session answer', () {
    Future<WebStart> read(int status, String body) =>
        readSession(() async => JsonReply(status, body));

    test('codes', () async {
      expect((await read(200, jsonEncode({'csrf': 't'}))).csrf, 't');
      for (final (status, body, code) in [
        (401, '', 'signed_out'),
        (404, 'not found', 'upgrade'),
        (403, '{"error": "scope"}', 'scope'),
        (500, '<html>', 'bad_response'),
        (200, '<html>', 'bad_response'),
        (200, '{}', 'bad_response'),
        (401, '<html>', 'signed_out'),
        (500, '{"error": "signed_out"}', 'bad_response'),
        (403, '{"error": "signed_out"}', 'bad_response'),
        (200, '{"error": "signed_out"}', 'bad_response'),
        (500, '{"error": "upgrade"}', 'bad_response'),
        (500, '{"error": 5}', 'bad_response'),
        (200, '{"csrf": ""}', 'bad_response'),
        (200, '{"csrf": 5}', 'bad_response'),
        (200, '[]', 'bad_response'),
        (200, 'null', 'bad_response'),
        (201, '{"csrf": "t"}', 'bad_response'),
      ]) {
        final s = await read(status, body);
        expect((s.csrf, s.error), (null, code), reason: '$status $body');
      }
    });

    test('no answer and a network error are unreachable', () async {
      expect(
        (await readSession(
          () => Completer<JsonReply>().future,
          timeout: const Duration(milliseconds: 10),
        )).error,
        'unreachable',
      );
      expect(
        (await readSession(
          () async => throw const TargetError(TargetFailure.unreachable),
        )).error,
        'unreachable',
      );
    });
  });
}
