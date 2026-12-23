/// The warning "the bridge did not confirm that the tokens are revoked" is
/// durable: only the owner's explicit dismissal clears it. SYNTHETIC local
/// mocks only (MemoryStore, MockGateway, MockApi); no network, no real bridge,
/// no credentials.
library;

import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:hifi_bridge/main.dart';
import 'package:hifi_bridge/src/api.dart';
import 'package:hifi_bridge/src/model.dart';
import 'package:hifi_bridge/src/store.dart';

import '../test_support/fakes.dart';

Bridge _bridge(String id, {TrustPin pin = const TrustPin.system()}) =>
    Bridge(id: id, name: 'Kitchen', host: 'h$id', port: 443, pin: pin);

Future<void> _settle(WidgetTester tester) async {
  for (var i = 0; i < 10; i++) {
    await tester.pump(const Duration(milliseconds: 100));
  }
}

Future<void> _tap(WidgetTester tester, Finder finder) async {
  await tester.ensureVisible(finder);
  await _settle(tester);
  await tester.tap(finder);
  await _settle(tester);
}

Future<void> _start(WidgetTester tester, Rig rig) async {
  tester.view.physicalSize = const Size(412, 915);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(HifiBridgeApp(services: rig.services));
  await _settle(tester);
  addTearDown(() => tester.pumpWidget(const SizedBox()));
}

/// Time passes: toasts expire, nothing else may change.
Future<void> _elapse(WidgetTester tester) async {
  for (var i = 0; i < 12; i++) {
    await tester.pump(const Duration(seconds: 5));
  }
}

Future<void> _openSettings(WidgetTester tester) async {
  await _tap(tester, find.byKey(const Key('menu')));
  await _tap(tester, find.text('Edit connection'));
}

final _warning = find.byKey(const Key('revocation:1'));
final _dismiss = find.byKey(const Key('ackRevocation:1'));

void main() {
  group('store: only an explicit acknowledgement clears the note', () {
    test('save, rename, move, re-pin, secrets and removal keep it', () async {
      final store = BridgeStore(MemoryStore());
      await store.save(_bridge('1'));
      await store.markRevocationUnconfirmed('1', 'Kitchen');
      await store.save(_bridge('1').copyWith(name: 'Other'));
      await store.save(_bridge('1').copyWith(host: 'moved'));
      await store.save(
        _bridge(
          '1',
          pin: const TrustPin(kind: PinKind.leaf, sha256: 'AA'),
        ),
      );
      await store.clearSecrets('1');
      await store.retireLegacySession('1');
      expect(await store.revocationUnconfirmed('1'), isTrue);
      await store.remove('1');
      expect(await store.revocationUnconfirmed('1'), isTrue);
      // A confirmed sign-out later does not turn it into a clean answer.
      expect(await store.settleRevocation('1', true), isFalse);
      expect(await store.revocationUnconfirmed('1'), isTrue);
    });

    test('a removed bridge is still listed, with its name', () async {
      final store = BridgeStore(MemoryStore());
      await store.save(_bridge('1'));
      await store.markRevocationUnconfirmed('1', 'Kitchen');
      await store.remove('1');
      expect(await store.pendingRevocations(const []), {'1': 'Kitchen'});
    });

    test(
      'a note of an older version is listed under the bridge name',
      () async {
        final kv = MemoryStore()..values['unrevoked:1'] = '1';
        final store = BridgeStore(kv);
        expect(await store.pendingRevocations([_bridge('1')]), {
          '1': 'Kitchen',
        });
      },
    );

    test('acknowledging clears note, record and memory', () async {
      final kv = MemoryStore();
      final store = BridgeStore(kv);
      await store.markRevocationUnconfirmed('1', 'Kitchen');
      await store.acknowledgeRevocation('1');
      expect(await store.revocationUnconfirmed('1'), isFalse);
      expect(await store.pendingRevocations(const []), isEmpty);
      expect(await BridgeStore(kv).revocationUnconfirmed('1'), isFalse);
    });

    test('a refused acknowledgement throws and keeps the note', () async {
      final kv = MemoryStore();
      final store = BridgeStore(kv);
      await store.markRevocationUnconfirmed('1', 'Kitchen');
      kv.failWrites = true;
      await expectLater(
        store.acknowledgeRevocation('1'),
        throwsA(isA<StateError>()),
      );
      kv.failWrites = false;
      expect(await store.revocationUnconfirmed('1'), isTrue);
      expect(await BridgeStore(kv).revocationUnconfirmed('1'), isTrue);
      expect(await store.pendingRevocations(const []), {'1': 'Kitchen'});
      // The store is not wedged by the failure.
      await store.acknowledgeRevocation('1');
      expect(await store.revocationUnconfirmed('1'), isFalse);
    });

    test('an acknowledgement that deleted the flag but could not rewrite the '
        'index leaves the note standing after a restart', () async {
      final kv = MemoryStore();
      final store = BridgeStore(kv);
      await store.markRevocationUnconfirmed('1', 'Kitchen');
      // Only the index record 'unrevoked' is refused, not 'unrevoked:1'.
      kv
        ..failWrites = true
        ..failOnly = {'unrevoked'};
      await expectLater(
        store.acknowledgeRevocation('1'),
        throwsA(isA<StateError>()),
      );
      kv.failWrites = false;
      expect(
        kv.values.containsKey('unrevoked:1'),
        isFalse,
        reason: 'flag gone',
      );
      expect(kv.values.containsKey('unrevoked'), isTrue, reason: 'index stays');
      // A restart: a fresh store over the same disk.
      final restarted = BridgeStore(kv);
      expect(await restarted.pendingRevocations(const []), {'1': 'Kitchen'});
      expect(await restarted.revocationUnconfirmed('1'), isTrue);
      expect(await restarted.settleRevocation('1', true), isFalse);
      // The explicit acknowledgement still clears it once the disk works.
      await restarted.acknowledgeRevocation('1');
      expect(await restarted.revocationUnconfirmed('1'), isFalse);
      expect(await BridgeStore(kv).pendingRevocations(const []), isEmpty);
    });

    test('a note that cannot be stored still holds in this process', () async {
      final kv = MemoryStore()..failWrites = true;
      final store = BridgeStore(kv);
      expect(await store.settleRevocation('1', false, 'Kitchen'), isFalse);
      expect(await store.revocationUnconfirmed('1'), isTrue);
      expect(await store.pendingRevocations(const []), {'1': 'Kitchen'});
    });

    test(
      'concurrent changes are serialized: no record entry is lost',
      () async {
        final store = BridgeStore(MemoryStore());
        await Future.wait([
          store.markRevocationUnconfirmed('1', 'A'),
          store.markRevocationUnconfirmed('2', 'B'),
          store.save(_bridge('3')),
          store.markRevocationUnconfirmed('4', 'D'),
          store.save(_bridge('3').copyWith(name: 'x')),
          store.remove('3'),
        ]);
        await store.acknowledgeRevocation('2');
        expect(await store.pendingRevocations(const []), {'1': 'A', '4': 'D'});
        expect(await store.bridges(), isEmpty);
      },
    );

    test('a failed change does not block the next one', () async {
      final kv = MemoryStore();
      final store = BridgeStore(kv);
      kv.failWrites = true;
      await expectLater(store.save(_bridge('1')), throwsA(isA<StateError>()));
      kv.failWrites = false;
      await store.save(_bridge('1'));
      expect((await store.bridges()).single.id, '1');
    });
  });

  group('the app: the warning is visible and durable', () {
    testWidgets('after an unconfirmed sign-out it outlasts the toast and '
        'navigation, and only the dismissal clears it', (tester) async {
      final rig = Rig();
      await rig.addBridge('1', 'Kitchen');
      rig.gateway.confirmsSignOut = false;
      await _start(tester, rig);
      await _tap(tester, find.byKey(const Key('menu')));
      await _tap(tester, find.text('Sign out'));
      expect(_warning, findsOneWidget);
      await _elapse(tester);
      expect(find.byType(SnackBar), findsNothing);
      expect(_warning, findsOneWidget);
      // Navigation does not clear it.
      await _tap(tester, find.text('Phones'));
      await _tap(tester, find.text('Overview'));
      await _openSettings(tester);
      expect(_warning, findsOneWidget);
      await tester.pageBack();
      await _settle(tester);
      expect(_warning, findsOneWidget);
      expect(await rig.store.revocationUnconfirmed('1'), isTrue);
      await _tap(tester, _dismiss);
      expect(_warning, findsNothing);
      expect(await rig.store.revocationUnconfirmed('1'), isFalse);
    });

    testWidgets('an ordinary edit, rename and move keep it', (tester) async {
      final rig = Rig();
      await rig.addBridge('1', 'Kitchen');
      await rig.store.markRevocationUnconfirmed('1', 'Kitchen');
      await _start(tester, rig);
      expect(_warning, findsOneWidget);
      await _openSettings(tester);
      await tester.enterText(find.widgetWithText(TextField, 'Kitchen'), 'Den');
      await tester.enterText(
        find.widgetWithText(TextField, '10.0.0.1:443'),
        '10.0.0.9',
      );
      await _tap(tester, find.byKey(const Key('saveBridge')));
      expect((await rig.store.bridges()).single.name, 'Den');
      expect(_warning, findsOneWidget);
      expect(await rig.store.revocationUnconfirmed('1'), isTrue);
    });

    testWidgets('a failed save keeps it and says the save failed', (
      tester,
    ) async {
      final rig = Rig();
      rig.gateway.pin = const TrustPin.system();
      rig.gateway.confirmsSignOut = false;
      await rig.addBridge('1', 'Kitchen');
      await _start(tester, rig);
      await _openSettings(tester);
      await tester.enterText(
        find.widgetWithText(TextField, '10.0.0.1:443'),
        'other.example.org',
      );
      rig.kv
        ..failWrites = true
        ..failOnly = {'bridges'};
      await _tap(tester, find.byKey(const Key('saveBridge')));
      expect(find.text('Could not save. Please try again.'), findsOneWidget);
      expect(_warning, findsOneWidget);
      rig.kv.failWrites = false;
      expect(await rig.store.revocationUnconfirmed('1'), isTrue);
    });

    testWidgets('removing the bridge keeps it on the home screen', (
      tester,
    ) async {
      final rig = Rig();
      rig.gateway.confirmsSignOut = false;
      await rig.addBridge('1', 'Kitchen');
      await _start(tester, rig);
      await _openSettings(tester);
      await _tap(tester, find.text('Remove bridge'));
      await _tap(tester, find.widgetWithText(FilledButton, 'Remove bridge'));
      expect(await rig.store.bridges(), isEmpty);
      await _elapse(tester);
      expect(find.text('No bridge yet'), findsOneWidget);
      expect(_warning, findsOneWidget);
      expect(find.textContaining('Kitchen'), findsWidgets);
      await _tap(tester, _dismiss);
      expect(_warning, findsNothing);
    });

    testWidgets(
      'a failing remove keeps the revocation warning and its record',
      (tester) async {
        final rig = Rig();
        rig.gateway.confirmsSignOut = false;
        await rig.addBridge('1', 'Kitchen');
        await _start(tester, rig);
        await _openSettings(tester);
        rig.kv
          ..failWrites = true
          ..failOnly = {'bridges'};
        await _tap(tester, find.text('Remove bridge'));
        await _tap(tester, find.widgetWithText(FilledButton, 'Remove bridge'));
        expect(find.text('Could not save. Please try again.'), findsOneWidget);
        expect(_warning, findsOneWidget);
        expect(await rig.store.revocationUnconfirmed('1'), isTrue);
      },
    );

    testWidgets('a saved trust decision with a refused dismissal says the '
        'dismissal failed, not the trust', (tester) async {
      final rig = Rig();
      rig.gateway.confirmsSignOut = false;
      await rig.addBridge('1', 'Kitchen');
      rig.api.failure = const BridgeException(
        Failure.certificateChanged,
        presented: TrustPin(kind: PinKind.ca, sha256: 'CC:DD', caPem: 'y'),
      );
      await _start(tester, rig);
      await _tap(tester, find.text('Review new certificate'));
      await _tap(tester, find.text('Fingerprint matches'));
      // Trust was saved ...
      expect((await rig.store.bridges()).single.pin.sha256, 'CC:DD');
      expect(find.text('Could not save. Please try again.'), findsNothing);
      expect(_warning, findsOneWidget);
      // ... and the dismissal is refused: said as such, warning stays.
      rig.kv.failWrites = true;
      await _tap(tester, _dismiss);
      expect(
        find.textContaining('Could not store the dismissal'),
        findsOneWidget,
      );
      expect(find.text('Could not save. Please try again.'), findsNothing);
      expect(_warning, findsOneWidget);
      expect(await rig.store.revocationUnconfirmed('1'), isTrue);
      expect((await rig.store.bridges()).single.pin.sha256, 'CC:DD');
      // Once storage works the same button clears it.
      rig.kv.failWrites = false;
      await _tap(tester, _dismiss);
      expect(_warning, findsNothing);
    });

    testWidgets('a double tap on Save runs one save, Remove is off while '
        'saving', (tester) async {
      final rig = Rig();
      rig.gateway.pin = const TrustPin.system();
      await rig.addBridge('1', 'Kitchen');
      await _start(tester, rig);
      await _openSettings(tester);
      await tester.enterText(
        find.widgetWithText(TextField, '10.0.0.1:443'),
        'other.example.org',
      );
      final save = find.byKey(const Key('saveBridge'));
      await tester.ensureVisible(save);
      await _settle(tester);
      final release = Completer<void>();
      rig.gateway.holdSignOut = release.future;
      await tester.tap(save);
      await tester.tap(save, warnIfMissed: false);
      // While the save is in progress, Remove cannot be started.
      await tester.pump();
      final remove = find.ancestor(
        of: find.text('Remove bridge'),
        matching: find.bySubtype<OutlinedButton>(),
      );
      expect(remove, findsOneWidget);
      expect(tester.widget<OutlinedButton>(remove).onPressed, isNull);
      expect(tester.widget<FilledButton>(save).onPressed, isNull);
      release.complete();
      await _settle(tester);
      expect(rig.gateway.signedOut, ['1'], reason: 'one revocation, one save');
      expect((await rig.store.bridges()).single.host, 'other.example.org');
    });
  });
}
