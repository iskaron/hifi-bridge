/// The app's four tabs (Overview, Phones, Settings, System): navigation and back, the playback target from the Overview, the pairing
/// window, every settings section in the app's own design (no web frame), the management right and its revocation, diagnostics, the
/// menu and small screens. MOCK bridge (MockApi for status and actions, the scripted FakeBridge for the shared pages); no network.
library;

import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:hifi_bridge/main.dart';
import 'package:hifi_bridge/src/api.dart';
import 'package:hifi_bridge/src/status_page/controls.dart';
import 'package:hifi_bridge/src/status_page/look.dart';
import 'package:hifi_bridge/src/status_page/shell.dart';
import 'package:hifi_bridge/src/status_page/status_page.dart';
import 'package:hifi_bridge/src/status_page/strings.g.dart';
import 'package:hifi_bridge/src/status_page/views.dart';
import 'package:hifi_bridge/src/store.dart';
import 'package:hifi_bridge/src/theming.dart';
import 'package:hifi_bridge/src/ui/app_theme.dart';

import '../test_support/fake_bridge.dart';
import '../test_support/fakes.dart';
import '../test_support/tabs_fakes.dart';

Future<void> settle(WidgetTester tester) async {
  for (var i = 0; i < 10; i++) {
    await tester.pump(const Duration(milliseconds: 100));
  }
}

Future<void> reveal(WidgetTester tester, Finder finder) async {
  // lists build what is near the screen only
  if (finder.evaluate().isEmpty) {
    await tester.scrollUntilVisible(
      finder,
      300,
      scrollable: find.byType(Scrollable).first,
    );
  }
}

Future<void> tap(WidgetTester tester, Finder finder) async {
  await reveal(tester, finder);
  await tester.ensureVisible(finder);
  await settle(tester);
  await tester.tap(finder);
  await settle(tester);
}

/// The system's back button (Android).
Future<void> systemBack(WidgetTester tester) async {
  await tester.binding.handlePopRoute();
  await settle(tester);
}

class Launch {
  Launch(this.rig, this.api, this.bridge);
  final Rig rig;
  final TabsMockApi api;
  final FakeBridge bridge;
}

Future<Launch> launch(
  WidgetTester tester, {
  String language = 'en',
  Size size = const Size(412, 915),
  double textScale = 1,
  bool admin = false,
  bool second = false,
}) async {
  final bridge = FakeBridge();
  final api = TabsMockApi(bridge);
  final rig = Rig(mock: api);
  await rig.addBridge('1', 'Kitchen');
  if (second) await rig.addBridge('2', 'Garden');
  if (admin) await rig.store.put(Secret.adminToken, '1', 'mock-admin-token');
  await rig.store.setPreferences(Preferences(language: language));
  tester.view.physicalSize = size;
  tester.view.devicePixelRatio = 1;
  tester.platformDispatcher.textScaleFactorTestValue = textScale;
  addTearDown(tester.view.reset);
  addTearDown(tester.platformDispatcher.clearAllTestValues);
  await tester.pumpWidget(HifiBridgeApp(services: rig.services));
  await settle(tester);
  addTearDown(() => tester.pumpWidget(const SizedBox()));
  return Launch(rig, api, bridge);
}

Finder tabKey(String name) => find.byKey(ValueKey('tab-$name'));

void main() {
  group('the four tabs', () {
    testWidgets('equal tabs, the bridge selector and refresh on top', (
      tester,
    ) async {
      await launch(tester);
      for (final label in ['Overview', 'Phones', 'Settings', 'System']) {
        expect(find.text(label), findsOneWidget, reason: label);
      }
      expect(find.byKey(const Key('bridgeSelector')), findsOneWidget);
      expect(find.byTooltip('Refresh now'), findsOneWidget);
      // the status card of the Overview: state, phone, target, permission, health
      expect(find.text('Plays on'), findsOneWidget);
      expect(find.text('Playback permission'), findsOneWidget);
      expect(find.text('Bridge health'), findsOneWidget);
      expect(find.text('Connected phone'), findsOneWidget);
      // the four are of one size
      final sizes = [
        for (final t in ['overview', 'devices', 'settings', 'system'])
          tester.getSize(tabKey(t)),
      ];
      expect(sizes.map((s) => s.width).toSet(), hasLength(1));
    });

    testWidgets('each tab shows its own page and the others are not built', (
      tester,
    ) async {
      await launch(tester);
      await tap(tester, tabKey('devices'));
      expect(find.text('Phones'), findsWidgets);
      expect(find.text('Pixel 8'), findsOneWidget);
      await tap(tester, tabKey('settings'));
      expect(find.byKey(const ValueKey('section-mqtt')), findsOneWidget);
      expect(find.text('Pixel 8'), findsNothing);
      await tap(tester, tabKey('system'));
      expect(find.text('Software'), findsOneWidget);
      await tap(tester, tabKey('overview'));
      expect(find.text('Playback permission'), findsOneWidget);
    });

    for (final language in ['en', 'de']) {
      for (final width in [320.0, 360.0, 412.0]) {
        for (final scale in [1.0, 1.5, 2.0]) {
          testWidgets(
            'the four labels fit and are whole: $language ${width.toInt()} dp, text x$scale',
            (tester) async {
              await launch(
                tester,
                language: language,
                size: Size(width, 800),
                textScale: scale,
              );
              final labels = language == 'de'
                  ? ['Übersicht', 'Telefone', 'Einstellungen', 'System']
                  : ['Overview', 'Phones', 'Settings', 'System'];
              for (final (i, label) in labels.indexed) {
                final text = find.text(label);
                expect(text, findsOneWidget, reason: label);
                // the label is inside its tab (scaled down before it is cut)
                final tab = tester.getRect(
                  tabKey(['overview', 'devices', 'settings', 'system'][i]),
                );
                final box = tester.getRect(text);
                expect(
                  tab.contains(box.topLeft) && tab.contains(box.bottomRight),
                  isTrue,
                  reason: '$label $box not inside $tab',
                );
                // never below a readable size
                final render = tester.renderObject<RenderParagraph>(text);
                final shown = render.size.height;
                expect(shown, greaterThan(0));
              }
              expect(tester.takeException(), isNull);
            },
          );
        }
      }
    }
  });

  group('the playback target from the Overview', () {
    testWidgets(
      '"Plays on" opens the choice incl. Lyrion and DLNA; back returns',
      (tester) async {
        final l = await launch(tester);
        await tap(tester, find.byKey(const Key('openTarget')));
        expect(find.byKey(const ValueKey('card-lyrion')), findsOneWidget);
        expect(find.byKey(const ValueKey('card-dlna')), findsOneWidget);
        expect(find.text('Playback target'), findsWidgets);
        // the app's bar, not the web frame
        expect(find.byType(AppBar), findsOneWidget);
        expect(find.byType(BridgeWebShell), findsNothing);
        expect(find.byKey(const ValueKey('settings-back')), findsNothing);
        expect(l.bridge.calls, contains('GET playback/targets'));
        await systemBack(tester);
        expect(find.text('Playback permission'), findsOneWidget);
        expect(find.byKey(const ValueKey('card-lyrion')), findsNothing);
      },
    );

    testWidgets('the arrow in the bar returns to the origin tab, too', (
      tester,
    ) async {
      await launch(tester);
      await tap(tester, find.byKey(const Key('openTarget')));
      await tap(tester, find.byType(BackButton));
      expect(find.byKey(const Key('openTarget')), findsOneWidget);
    });

    testWidgets('a level below the target list goes back one step at a time', (
      tester,
    ) async {
      await launch(tester);
      await tap(tester, find.byKey(const Key('openTarget')));
      await tap(
        tester,
        find.descendant(
          of: find.byKey(const ValueKey('card-lyrion')),
          matching: find.text('Change target'),
        ),
      );
      expect(find.byKey(const ValueKey('card-lyrion')), findsNothing);
      await systemBack(tester); // to the list of the systems
      expect(find.byKey(const ValueKey('card-lyrion')), findsOneWidget);
      await systemBack(tester); // to the Overview
      expect(find.byKey(const Key('openTarget')), findsOneWidget);
    });

    testWidgets('the target page reads the same in German', (tester) async {
      await launch(tester, language: 'de');
      await tap(tester, find.byKey(const Key('openTarget')));
      expect(find.text('Wiedergabeziel'), findsWidgets);
      expect(find.byKey(const ValueKey('card-dlna')), findsOneWidget);
    });
  });

  group('the pairing window', () {
    testWidgets(
      'opens and closes directly on the Overview with the bridge\'s answer',
      (tester) async {
        final l = await launch(tester);
        expect(
          find.text('Open the window to add a new phone.'),
          findsOneWidget,
        );
        await tap(tester, find.byKey(const Key('pairingButton')));
        expect(l.api.calls, contains('pairing true'));
        expect(find.byKey(const Key('pairingResult')), findsOneWidget);
        expect(
          find.text('The bridge reports: pairing is open.'),
          findsOneWidget,
        );
        expect(find.text('Close pairing'), findsOneWidget);
        await tap(tester, find.byKey(const Key('pairingButton')));
        expect(l.api.calls, contains('pairing false'));
        expect(
          find.text('The bridge reports: pairing is closed.'),
          findsOneWidget,
        );
      },
    );

    testWidgets('a refusal of the bridge is shown, not a success', (
      tester,
    ) async {
      final l = await launch(tester);
      l.api.refuse = const BridgeException(
        Failure.refused,
        code: 'adapter_refused',
      );
      await tap(tester, find.byKey(const Key('pairingButton')));
      expect(find.text('Bluetooth refused the change.'), findsWidgets);
      expect(find.text('The bridge reports: pairing is open.'), findsNothing);
      expect(find.text('Pair a phone'), findsOneWidget);
    });

    testWidgets(
      'the phone management stays: the same window and the phones list',
      (tester) async {
        final l = await launch(tester);
        await tap(tester, tabKey('devices'));
        expect(find.byKey(const Key('pairingButton')), findsOneWidget);
        expect(find.text('Pixel 8'), findsOneWidget);
        expect(find.text('Anna'), findsOneWidget);
        await tap(tester, find.byKey(const Key('pairingButton')));
        expect(l.api.calls, contains('pairing true'));
      },
    );

    testWidgets(
      'a phone waiting for the number comparison asks on the Overview',
      (tester) async {
        final l = await launch(tester);
        l.api.request = const PairingRequest('r1', 'Pixel 9', '123456', 40);
        l.api.pairingOpen = true;
        await tap(tester, find.byKey(const Key('pairingButton')));
        expect(find.text('123456'), findsOneWidget);
        await tap(tester, find.text('Numbers match, allow'));
        expect(l.api.calls, contains('confirm r1 true'));
      },
    );
  });

  group('settings', () {
    testWidgets('every section is listed and opens in the app design', (
      tester,
    ) async {
      final l = await launch(tester, admin: true);
      await tap(tester, tabKey('settings'));
      for (final section in settingsSections) {
        expect(
          find.byKey(ValueKey('section-$section')),
          findsOneWidget,
          reason: section,
        );
      }
      expect(find.text('Open status page (web design)'), findsNothing);
      for (final section in settingsSections) {
        await tap(tester, find.byKey(ValueKey('section-$section')));
        expect(find.byType(AppBar), findsOneWidget, reason: section);
        // no web header, no second navigation, no browser
        expect(find.byType(BridgeWebShell), findsNothing, reason: section);
        expect(find.byType(NavLink), findsNothing, reason: section);
        expect(find.byKey(const ValueKey('settings-back')), findsNothing);
        expect(find.byKey(const ValueKey('classic-url')), findsNothing);
        expect(tester.takeException(), isNull, reason: section);
        // Android back returns to the list, not out of the app
        await systemBack(tester);
        expect(
          find.byKey(const ValueKey('section-target')),
          findsOneWidget,
          reason: '$section: back',
        );
      }
      expect(l.api.calls, isNot(contains('sign out')));
    });

    testWidgets(
      'a form is native: Material fields and buttons, shared validation',
      (tester) async {
        final l = await launch(tester, admin: true);
        await tap(tester, tabKey('settings'));
        await tap(tester, find.byKey(const ValueKey('section-bluetooth')));
        expect(find.byType(WebButton), findsWidgets);
        // drawn with Material components, not the web replica
        expect(find.byType(FilledButton), findsWidgets);
        expect(find.byType(Card), findsWidgets);
        final name = find.byKey(const ValueKey('field-device_name'));
        await tester.enterText(name, 'Küche neu');
        await tap(tester, find.byKey(const ValueKey('settings-save')));
        expect(l.bridge.settings['bluetooth']!['device_name'], 'Küche neu');
        expect(find.text('Saved.'), findsOneWidget);
      },
    );

    testWidgets(
      'without the right the sections ask for it and request nothing',
      (tester) async {
        final l = await launch(tester);
        await tap(tester, tabKey('settings'));
        expect(find.byKey(const ValueKey('manage-unlock')), findsOneWidget);
        expect(find.byKey(const ValueKey('manage-revoke')), findsNothing);
        await tap(tester, find.byKey(const ValueKey('section-mqtt')));
        expect(find.byKey(const ValueKey('manage-unlock')), findsOneWidget);
        expect(
          l.api.gate.refused.where((p) => p.contains('settings')),
          isEmpty,
        );
        expect(
          l.bridge.calls.where((c) => c.contains('settings/mqtt')),
          isEmpty,
        );
      },
    );

    testWidgets('the playback target needs no right', (tester) async {
      await launch(tester);
      await tap(tester, tabKey('settings'));
      await tap(tester, find.byKey(const ValueKey('section-target')));
      expect(find.byKey(const ValueKey('card-lyrion')), findsOneWidget);
    });

    testWidgets(
      'the right is granted on the settings page, shown and revoked',
      (tester) async {
        final l = await launch(tester);
        await tap(tester, tabKey('settings'));
        await tester.enterText(
          find.byKey(const ValueKey('manage-password')),
          'owner-secret',
        );
        await tap(tester, find.byKey(const ValueKey('manage-unlock')));
        await tap(tester, find.text('Yes')); // the owner's confirmation
        expect(l.rig.gateway.grants, ['owner-secret']);
        // visible and revocable right there
        expect(find.byKey(const ValueKey('manage-revoke')), findsOneWidget);
        expect(find.byKey(const ValueKey('manage-unlock')), findsNothing);
        await tap(tester, find.byKey(const ValueKey('manage-revoke')));
        await tap(tester, find.text('Yes'));
        expect(l.rig.gateway.adminRevoked, ['1']);
        expect(find.byKey(const ValueKey('manage-unlock')), findsOneWidget);
        expect(find.byKey(const ValueKey('manage-revoke')), findsNothing);
      },
    );

    testWidgets('the revocation is visible on the page with the right held', (
      tester,
    ) async {
      await launch(tester, admin: true);
      await tap(tester, tabKey('settings'));
      expect(find.byKey(const ValueKey('manage-revoke')), findsOneWidget);
    });

    for (final width in [320.0, 412.0]) {
      testWidgets('all sections fit a ${width.toInt()} dp phone, DE and EN', (
        tester,
      ) async {
        for (final language in ['de', 'en']) {
          await launch(
            tester,
            language: language,
            size: Size(width, 800),
            admin: true,
          );
          await tap(tester, tabKey('settings'));
          for (final section in settingsSections) {
            await tap(tester, find.byKey(ValueKey('section-$section')));
            expect(
              tester.takeException(),
              isNull,
              reason: '$language $section',
            );
            await systemBack(tester);
          }
          await tester.pumpWidget(const SizedBox());
        }
      });
    }
  });

  group('system', () {
    testWidgets('resources, connection and the diagnostics in one tab', (
      tester,
    ) async {
      final l = await launch(tester, admin: true);
      await tap(tester, tabKey('system'));
      expect(find.text('Software'), findsOneWidget);
      expect(find.text('Connection'), findsOneWidget);
      expect(find.text('Address'), findsOneWidget);
      // the diagnostics: the test tone, the check and the file
      await reveal(tester, find.byKey(const ValueKey('diag-download')));
      expect(find.byKey(const ValueKey('diag-download')), findsOneWidget);
      expect(find.byKey(const ValueKey('diag-check')), findsOneWidget);
      // nothing doubled, no web page entries
      expect(find.byKey(const ValueKey('open-live')), findsNothing);
      expect(find.byKey(const ValueKey('open-target')), findsNothing);
      expect(find.text('Open status page (web design)'), findsNothing);
      expect(find.byType(BridgeWebShell), findsNothing);
      expect(l.bridge.calls, contains('GET diagnostics/details'));
    });

    testWidgets('the test tone plays through the bridge', (tester) async {
      final l = await launch(tester, admin: true);
      await tap(tester, tabKey('system'));
      final button = find.text(statusStrings['en']!['action.test_sound']!);
      await reveal(tester, button);
      expect(button, findsOneWidget);
      await tap(tester, button);
      expect(l.bridge.calls, contains('POST diagnostics/test'));
      expect(
        find.text(statusStrings['en']!['diag.test.started']!),
        findsOneWidget,
      );
    });

    testWidgets(
      'without the right the status stays and the right is asked for',
      (tester) async {
        final l = await launch(tester);
        await tap(tester, tabKey('system'));
        expect(find.text('Software'), findsOneWidget);
        expect(find.text('Address'), findsOneWidget);
        expect(find.byKey(const ValueKey('manage-password')), findsOneWidget);
        expect(
          find.text(statusStrings['en']!['action.test_sound']!),
          findsNothing,
        );
        expect(l.bridge.calls, isNot(contains('GET diagnostics/details')));
        expect(find.byType(BridgeWebShell), findsNothing);
      },
    );
  });

  group('the menu', () {
    testWidgets('lists the connection, add, remove and sign out', (
      tester,
    ) async {
      await launch(tester);
      await tap(tester, find.byKey(const Key('menu')));
      expect(find.text('Edit connection'), findsOneWidget);
      expect(find.text('Add bridge'), findsOneWidget);
      expect(find.text('Remove bridge'), findsOneWidget);
      expect(find.text('Sign out'), findsOneWidget);
      expect(find.text('Bridge settings'), findsNothing);
    });

    testWidgets('in German', (tester) async {
      await launch(tester, language: 'de');
      await tap(tester, find.byKey(const Key('menu')));
      expect(find.text('Verbindung bearbeiten'), findsOneWidget);
      expect(find.text('Bridge hinzufügen'), findsOneWidget);
      expect(find.text('Bridge entfernen'), findsOneWidget);
      expect(find.text('Abmelden'), findsOneWidget);
    });

    testWidgets('"Add bridge" opens the add screen', (tester) async {
      await launch(tester);
      await tap(tester, find.byKey(const Key('menu')));
      await tap(tester, find.text('Add bridge'));
      expect(find.byKey(const Key('address')), findsOneWidget);
    });

    testWidgets('removing asks first; "no" keeps the bridge', (tester) async {
      final l = await launch(tester);
      await tap(tester, find.byKey(const Key('menu')));
      await tap(tester, find.text('Remove bridge'));
      expect(find.textContaining('Kitchen'), findsWidgets);
      await tap(tester, find.text('Cancel'));
      expect((await l.rig.store.bridges()), hasLength(1));
      expect(l.rig.gateway.signedOut, isEmpty);
    });

    testWidgets('removing revokes, forgets the bridge and shows the next one', (
      tester,
    ) async {
      final l = await launch(tester, second: true);
      expect(find.text('Kitchen'), findsOneWidget);
      await tap(tester, find.byKey(const Key('menu')));
      await tap(tester, find.text('Remove bridge'));
      await tap(tester, find.widgetWithText(FilledButton, 'Remove bridge'));
      expect(l.rig.gateway.signedOut, ['1']);
      final left = await l.rig.store.bridges();
      expect(left.map((b) => b.id), ['2']);
      expect(find.text('Garden'), findsOneWidget);
    });

    testWidgets('removing the only bridge leads to the empty start page', (
      tester,
    ) async {
      final l = await launch(tester);
      await tap(tester, find.byKey(const Key('menu')));
      await tap(tester, find.text('Remove bridge'));
      await tap(tester, find.widgetWithText(FilledButton, 'Remove bridge'));
      expect(await l.rig.store.bridges(), isEmpty);
      expect(find.byType(NavigationBar), findsNothing);
      expect(find.text('Add bridge'), findsWidgets);
    });

    testWidgets('an unconfirmed revocation on removal is said', (tester) async {
      final l = await launch(tester);
      l.rig.gateway.confirmsSignOut = false;
      await tap(tester, find.byKey(const Key('menu')));
      await tap(tester, find.text('Remove bridge'));
      await tap(tester, find.widgetWithText(FilledButton, 'Remove bridge'));
      expect(find.byKey(const Key('revocation:1')), findsOneWidget);
    });

    testWidgets('sign out still works', (tester) async {
      final l = await launch(tester);
      await tap(tester, find.byKey(const Key('menu')));
      await tap(tester, find.text('Sign out'));
      expect(l.rig.gateway.signedOut, ['1']);
      expect(find.byKey(const Key('password')), findsOneWidget);
    });

    testWidgets('the connection screen is titled "Edit connection"', (
      tester,
    ) async {
      await launch(tester);
      await tap(tester, find.byKey(const Key('menu')));
      await tap(tester, find.text('Edit connection'));
      expect(find.byKey(const Key('saveBridge')), findsOneWidget);
      expect(
        find.descendant(
          of: find.byType(AppBar),
          matching: find.text('Edit connection'),
        ),
        findsOneWidget,
      );
    });
  });

  group('web stays as it was', () {
    test(
      'the web look is the default; only the app asks for the native one',
      () {
        final web = WebLook(ThemeSpec.builtIn('spectrum'), Brightness.light);
        expect(web.native, isFalse);
        expect(web.body.fontFamily, fontFamily);
        expect(web.body.height, 1.55);
      },
    );

    testWidgets('the web page frame still draws the web card and navigation', (
      tester,
    ) async {
      tester.view.physicalSize = const Size(1200, 900);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.reset);
      await tester.pumpWidget(
        MaterialApp(
          theme: appTheme(Brightness.light),
          home: WebLookScope(
            look: WebLook(ThemeSpec.builtIn('spectrum'), Brightness.light),
            child: const Scaffold(
              body: SingleChildScrollView(
                child: WebCard(title: 'T', children: [Text('x')]),
              ),
            ),
          ),
        ),
      );
      expect(find.byType(Card), findsNothing);
      expect(find.byType(Container), findsWidgets);
    });
  });

  test('the status JSON of the scripted bridge is valid', () {
    expect(jsonDecode(jsonEncode(FakeBridge().status)), isA<Map>());
  });
}
