// The owner app's management right (api/v1 scope "admin"): how it is asked for and stored, which token goes where, that it never
// reaches the widgets, revocation, files (update package upload, backup import and export, diagnostics file) and the pages that
// ask for it. The bridge is a STUB over real TLS (pinning, no redirects, real streamed request bodies) or a scripted channel; the
// real server side is tests/unit/test_api_manage.py.
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:hifi_bridge/src/status_page/bridge_app.dart';
import 'package:hifi_bridge/src/status_page/files.dart';
import 'package:hifi_bridge/src/status_page/live_port.dart';
import 'package:hifi_bridge/src/ui/app_theme.dart';

import '../test_support/manage_fakes.dart';

void main() {
  group('the pages', () {
    Future<
      ({
        UploaderStub bridge,
        ManageStub manage,
        LiveStatusPort port,
        List<String> classic,
      })
    >
    pumpApp(
      WidgetTester tester, {
      bool unlocked = false,
      String route = '/settings/security',
      FilesStub? files,
    }) async {
      tester.view.physicalSize = const Size(1000, 1800);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.reset);
      final loader = FontLoader('BridgeSans')
        ..addFont(rootBundle.load('fonts/LiberationSans-Regular.ttf'))
        ..addFont(rootBundle.load('fonts/LiberationSans-Bold.ttf'));
      await loader.load();
      final bridge = UploaderStub();
      final manage = ManageStub(unlocked: unlocked);
      final port = LiveStatusPort(bridge, testSoundAvailable: unlocked);
      final classic = <String>[];
      filePlatform = files;
      addTearDown(() => filePlatform = null);
      await tester.pumpWidget(
        MaterialApp(
          theme: appTheme(Brightness.dark),
          locale: const Locale('de'),
          supportedLocales: const [Locale('de'), Locale('en')],
          localizationsDelegates: GlobalMaterialLocalizations.delegates,
          home: Scaffold(
            body: BridgeApp(
              port: port,
              channel: unlocked ? bridge : LockedStub(bridge),
              initialRoute: route,
              manage: manage,
              onOpenClassic: classic.add,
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
      return (bridge: bridge, manage: manage, port: port, classic: classic);
    }

    for (final route in [
      '/settings/security',
      '/settings/network',
      '/settings/update',
      '/settings/backup',
      '/settings/mqtt',
      '/settings/access',
      '/settings/playback',
      '/settings/bluetooth',
      '/settings/logging',
      '/settings/appearance',
    ]) {
      testWidgets('without the right $route asks for it and calls nothing', (
        tester,
      ) async {
        final h = await pumpApp(tester, route: route);
        expect(find.byKey(const ValueKey('manage-unlock')), findsOneWidget);
        expect(find.byKey(const ValueKey('manage-password')), findsOneWidget);
        expect(
          h.bridge.calls.where(
            (c) => !c.endsWith(' status') && !c.endsWith(' system'),
          ),
          isEmpty,
          reason: 'nothing of the management area is requested',
        );
        expect(h.classic, isEmpty, reason: 'no redirect to the browser');
      });
    }

    testWidgets('the password is sent once, cleared, and the page appears', (
      tester,
    ) async {
      final h = await pumpApp(tester);
      await tester.enterText(
        find.byKey(const ValueKey('manage-password')),
        'owner-pw',
      );
      await tester.pump();
      await tester.tap(find.byKey(const ValueKey('manage-unlock')));
      await tester.pump();
      await tester.tap(find.text('Ja')); // the owner's own confirmation
      await tester.pump();
      await tester.pump();
      expect(h.manage.asked, ['owner-pw']);
      expect(find.byKey(const ValueKey('manage-unlock')), findsNothing);
      expect(find.byKey(const ValueKey('manage-revoke')), findsOneWidget);
      expect(find.text('owner-pw'), findsNothing);
    });

    testWidgets(
      'the password alone does not unlock: an own confirmation comes first',
      (tester) async {
        final h = await pumpApp(tester);
        await tester.enterText(
          find.byKey(const ValueKey('manage-password')),
          'owner-pw',
        );
        await tester.pump();
        await tester.tap(find.byKey(const ValueKey('manage-unlock')));
        await tester.pump();
        expect(
          find.textContaining('darf danach diese Bridge verwalten'),
          findsOneWidget,
        );
        expect(
          h.manage.asked,
          isEmpty,
          reason: 'nothing is sent before the answer',
        );
        await tester.tap(find.text('Abbrechen'));
        await tester.pump();
        await tester.pump();
        expect(h.manage.asked, isEmpty);
        expect(find.byKey(const ValueKey('manage-unlock')), findsOneWidget);
        expect(find.byKey(const ValueKey('manage-error')), findsNothing);
        // the typed password is still there (the owner may think again); it is cleared only once it was used
        final field = tester.widget<TextField>(
          find.descendant(
            of: find.byKey(const ValueKey('manage-password')),
            matching: find.byType(TextField),
          ),
        );
        expect(field.controller!.text, 'owner-pw');
        await tester.tap(find.byKey(const ValueKey('manage-unlock')));
        await tester.pump();
        await tester.tap(find.text('Ja'));
        await tester.pump();
        await tester.pump();
        expect(h.manage.asked, ['owner-pw']);
      },
    );

    testWidgets('an unknown outcome is not described as "nothing was sent"', (
      tester,
    ) async {
      final h = await pumpApp(tester);
      h.manage.answer = 'grantUnknown';
      await tester.enterText(
        find.byKey(const ValueKey('manage-password')),
        'x',
      );
      await tester.pump();
      await tester.tap(find.byKey(const ValueKey('manage-unlock')));
      await tester.pump();
      await tester.tap(find.text('Ja'));
      await tester.pump();
      await tester.pump();
      expect(find.textContaining('möglicherweise'), findsOneWidget);
      expect(
        find.textContaining('ob ein Eintrag „Hi-Fi Bridge App …“'),
        findsOneWidget,
      );
      expect(find.textContaining('nicht gesendet'), findsNothing);
      expect(find.textContaining('nichts gesendet'), findsNothing);
      h.manage.answer = 'proxyLoginSent';
      await tester.enterText(
        find.byKey(const ValueKey('manage-password')),
        'x',
      );
      await tester.pump();
      await tester.tap(find.byKey(const ValueKey('manage-unlock')));
      await tester.pump();
      await tester.tap(find.text('Ja'));
      await tester.pump();
      await tester.pump();
      expect(
        find.textContaining('Passwort wurde also gesendet'),
        findsOneWidget,
      );
    });

    testWidgets('a refusal is shown in words and the field is empty again', (
      tester,
    ) async {
      final h = await pumpApp(tester);
      h.manage.answer = 'bad_password';
      await tester.enterText(
        find.byKey(const ValueKey('manage-password')),
        'nope',
      );
      await tester.pump();
      await tester.tap(find.byKey(const ValueKey('manage-unlock')));
      await tester.pump();
      await tester.tap(find.text('Ja')); // the owner's own confirmation
      await tester.pump();
      await tester.pump();
      expect(find.text('Das Passwort ist falsch.'), findsOneWidget);
      final field = tester.widget<TextField>(
        find.descendant(
          of: find.byKey(const ValueKey('manage-password')),
          matching: find.byType(TextField),
        ),
      );
      expect(field.controller!.text, isEmpty);
      expect(field.obscureText, isTrue);
      h.manage.answer = 'upgradeRequired';
      await tester.enterText(
        find.byKey(const ValueKey('manage-password')),
        'x',
      );
      await tester.pump();
      await tester.tap(find.byKey(const ValueKey('manage-unlock')));
      await tester.pump();
      await tester.tap(find.text('Ja')); // the owner's own confirmation
      await tester.pump();
      await tester.pump();
      expect(
        find.textContaining('kennt die Verwaltung per App noch nicht'),
        findsOneWidget,
      );
    });

    testWidgets('giving the right back asks first, then the gate returns', (
      tester,
    ) async {
      final h = await pumpApp(tester, unlocked: true);
      await tester.tap(find.byKey(const ValueKey('manage-revoke')));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 300));
      expect(find.textContaining('beenden?'), findsOneWidget);
      await tester.tap(find.text('Ja'));
      await tester.pump();
      await tester.pump();
      expect(h.manage.revoked, 1);
      expect(find.byKey(const ValueKey('manage-unlock')), findsOneWidget);
    });

    testWidgets('system and diagnostics show what they can and ask above it', (
      tester,
    ) async {
      for (final route in ['/system', '/diagnostics']) {
        final h = await pumpApp(tester, route: route);
        expect(
          find.byKey(const ValueKey('manage-unlock')),
          findsOneWidget,
          reason: route,
        );
        expect(
          h.bridge.calls.where(
            (c) => c.contains('details') || c.contains('diagnostics'),
          ),
          isEmpty,
          reason: route,
        );
        await tester.pumpWidget(const SizedBox());
      }
    });

    testWidgets(
      'the classic-diagnostics card shows only where the app cannot do it itself',
      (tester) async {
        const card = 'stehen in der klassischen Diagnose';
        await pumpApp(tester, route: '/diagnostics');
        expect(
          find.textContaining(card),
          findsOneWidget,
          reason: 'no right: the way out',
        );
        await tester.pumpWidget(const SizedBox());
        final h = await pumpApp(tester, unlocked: true, route: '/diagnostics');
        await tester.pump();
        await tester.pump();
        expect(h.classic, isEmpty);
        expect(
          find.textContaining(card),
          findsNothing,
          reason: 'with the right it works in the app',
        );
      },
    );

    testWidgets('the test tone follows the right', (tester) async {
      final h = await pumpApp(tester, route: '/diagnostics');
      expect(h.port.testSoundAvailable, isFalse);
      expect(await h.port.playTestSound(), 'test_sound_unavailable');
      expect(
        h.bridge.calls.where((c) => c.contains('diagnostics/test')),
        isEmpty,
      );
      h.port.testSoundAvailable = true;
      expect(await h.port.playTestSound(), isNull);
      expect(h.bridge.calls, contains('POST diagnostics/test'));
    });

    testWidgets(
      'the update package is chosen, confirmed, streamed and the private copy removed',
      (tester) async {
        final files = FilesStub()
          ..next = const PickedFile('/p/a.bin', 'hifi-0.4.0.raucb', 4096);
        final h = await pumpApp(
          tester,
          unlocked: true,
          route: '/settings/update',
          files: files,
        );
        expect(find.byKey(const ValueKey('upd-upload-classic')), findsNothing);
        await tester.tap(find.byKey(const ValueKey('upd-upload')));
        await tester.pump();
        await tester.pump(const Duration(milliseconds: 300));
        expect(find.textContaining('hifi-0.4.0.raucb'), findsWidgets);
        expect(
          h.bridge.uploads,
          isEmpty,
          reason: 'nothing is sent before the confirmation',
        );
        await tester.tap(find.text('Ja'));
        await tester.pump();
        await tester.pump();
        await tester.pump();
        expect(h.bridge.uploads, [('update/upload', 4096, 'hifi-0.4.0.raucb')]);
        expect(files.discarded, ['/p/a.bin']);
        expect(find.textContaining('0.4.0'), findsWidgets);
      },
    );

    testWidgets(
      'declining the confirmation sends nothing and still removes the copy',
      (tester) async {
        final files = FilesStub()
          ..next = const PickedFile('/p/b.bin', 'x.raucb', 10);
        final h = await pumpApp(
          tester,
          unlocked: true,
          route: '/settings/update',
          files: files,
        );
        await tester.tap(find.byKey(const ValueKey('upd-upload')));
        await tester.pump();
        await tester.pump(const Duration(milliseconds: 300));
        await tester.tap(find.text('Abbrechen'));
        await tester.pump();
        await tester.pump();
        expect(h.bridge.uploads, isEmpty);
        expect(files.discarded, ['/p/b.bin']);
      },
    );

    testWidgets('a cancelled picker and a refused file change nothing', (
      tester,
    ) async {
      final files = FilesStub();
      final h = await pumpApp(
        tester,
        unlocked: true,
        route: '/settings/update',
        files: files,
      );
      await tester.tap(find.byKey(const ValueKey('upd-upload')));
      await tester.pump();
      await tester.pump();
      expect(h.bridge.uploads, isEmpty);
      files.problem = 'too_large';
      await tester.tap(find.byKey(const ValueKey('upd-upload')));
      await tester.pump();
      await tester.pump();
      expect(find.text('Die Datei ist zu groß.'), findsOneWidget);
      expect(h.bridge.uploads, isEmpty);
    });

    testWidgets('a refused upload shows the bridge\'s reason', (tester) async {
      final files = FilesStub()
        ..next = const PickedFile('/p/c.bin', 'x.raucb', 10);
      final h = await pumpApp(
        tester,
        unlocked: true,
        route: '/settings/update',
        files: files,
      );
      h.bridge.uploadAnswer = (
        409,
        {'error': 'update_error', 'reason': 'busy', 'detail': ''},
      );
      await tester.tap(find.byKey(const ValueKey('upd-upload')));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 300));
      await tester.tap(find.text('Ja'));
      await tester.pump();
      await tester.pump();
      await tester.pump();
      expect(
        find.text('Ein anderer Update-Schritt läuft gerade.'),
        findsOneWidget,
      );
    });

    testWidgets('on the web build (no picker) the classic upload stays', (
      tester,
    ) async {
      await pumpApp(tester, unlocked: true, route: '/settings/update');
      expect(find.byKey(const ValueKey('upd-upload')), findsNothing);
      expect(find.byKey(const ValueKey('upd-upload-classic')), findsOneWidget);
    });

    testWidgets('a backup is restored from a chosen file after the question', (
      tester,
    ) async {
      final files = FilesStub()
        ..next = const PickedFile('/p/b.json', 'backup.json', 120)
        ..text = '{"format":"hifi-bridge-backup"}';
      final h = await pumpApp(
        tester,
        unlocked: true,
        route: '/settings/backup',
        files: files,
      );
      await tester.tap(find.byKey(const ValueKey('bak-import')));
      await tester.pump();
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 300));
      expect(
        find.textContaining('Einstellungen durch die Sicherung ersetzen'),
        findsOneWidget,
      );
      await tester.tap(find.text('Ja'));
      await tester.pump();
      await tester.pump();
      await tester.pump();
      expect(
        h.bridge.bodies['backup/import']!.single['content'],
        '{"format":"hifi-bridge-backup"}',
      );
      expect(files.discarded, ['/p/b.json']);
      expect(
        find.textContaining('Sicherung wiederhergestellt: 3'),
        findsOneWidget,
      );
    });

    testWidgets('a restored password ends the app access and says so', (
      tester,
    ) async {
      final files = FilesStub()
        ..next = const PickedFile('/p/b.json', 'backup.json', 120)
        ..text = '{}';
      final h = await pumpApp(
        tester,
        unlocked: true,
        route: '/settings/backup',
        files: files,
      );
      h.bridge.importAnswer = {
        'ok': true,
        'changed': 1,
        'skipped': <String>[],
        'secrets': ['admin_password_hash'],
        'signed_out': true,
      };
      await tester.tap(find.byKey(const ValueKey('bak-import')));
      await tester.pump();
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 300));
      await tester.tap(find.text('Ja'));
      await tester.pump();
      await tester.pump();
      await tester.pump();
      expect(
        find.textContaining('alle App-Zugänge sind beendet'),
        findsOneWidget,
      );
    });

    testWidgets(
      'a file that is not text or a backup that is refused changes nothing',
      (tester) async {
        final files = FilesStub()
          ..next = const PickedFile('/p/b.bin', 'x.bin', 12)
          ..notText = true;
        final h = await pumpApp(
          tester,
          unlocked: true,
          route: '/settings/backup',
          files: files,
        );
        await tester.tap(find.byKey(const ValueKey('bak-import')));
        await tester.pump();
        await tester.pump();
        expect(find.text('Die Datei ist keine Textdatei.'), findsOneWidget);
        expect(h.bridge.bodies['backup/import'], isNull);
        expect(files.discarded, ['/p/b.bin']);
      },
    );

    testWidgets(
      'the backup export is saved through the picker; a cancel says nothing was saved',
      (tester) async {
        final files = FilesStub();
        final h = await pumpApp(
          tester,
          unlocked: true,
          route: '/settings/backup',
          files: files,
        );
        await tester.tap(find.byKey(const ValueKey('bak-export')));
        await tester.pump();
        await tester.pump();
        await tester.pump();
        expect(files.saved.single.$2, 'application/json');
        expect(files.saved.single.$1, startsWith('hifi-bridge-backup'));
        expect(find.text('Datei gespeichert.'), findsOneWidget);
        files.cancelSave = true;
        await tester.tap(find.byKey(const ValueKey('bak-export')));
        await tester.pump();
        await tester.pump();
        await tester.pump();
        expect(
          find.textContaining('Es wurde nichts gespeichert'),
          findsOneWidget,
        );
        expect(h.bridge.bodies['backup/export'], hasLength(2));
      },
    );
  });
}
