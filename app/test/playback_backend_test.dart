/// The app names the playback system and its target (0.3.16-dev): Lyrion
/// keeps server + player/group, UPnP/DLNA shows the renderer's name, never
/// its UUID; firmware without `playback` stays Lyrion. MOCK bridge, real
/// v1 parser, payloads modelled on real `/api/v1/status` bodies.
library;

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:hifi_bridge/main.dart';
import 'package:hifi_bridge/src/status.dart';
import 'package:hifi_bridge/src/store.dart';

import '../test_support/fakes.dart';

Future<void> settle(WidgetTester tester) async {
  for (var i = 0; i < 10; i++) {
    await tester.pump(const Duration(milliseconds: 100));
  }
}

Future<void> start(
  WidgetTester tester,
  Rig rig, {
  Size size = const Size(412, 915),
  double textScale = 1,
}) async {
  tester.view.physicalSize = size;
  tester.view.devicePixelRatio = 1;
  tester.platformDispatcher.textScaleFactorTestValue = textScale;
  addTearDown(tester.view.reset);
  addTearDown(tester.platformDispatcher.clearAllTestValues);
  await tester.pumpWidget(HifiBridgeApp(services: rig.services));
  await settle(tester);
  addTearDown(() => tester.pumpWidget(const SizedBox()));
}

Future<void> tap(WidgetTester tester, Finder finder) async {
  await tester.ensureVisible(finder);
  await settle(tester);
  await tester.tap(finder);
  await settle(tester);
}

const uuid = 'uuid:5f9ec1b3-ed59-1900-4530-00a0dea00bbb';

Map<String, dynamic> base() => {
  'bridge_id': 'b1',
  'name': 'Hi-Fi Bridge',
  'version': '0.3.16-dev',
  'headline': 'ready',
  'degraded': <String>[],
  'configured': true,
  'audio_allowed': true,
  'now_playing': null,
  'connected_device': null,
  'pairing': {'open': false, 'remaining_s': 0},
  'states': {'lyrion_reachability': 'reachable'},
};

/// 0.3.15-dev with UPnP/DLNA active (as on the owner's bridge).
Map<String, dynamic> dlna({String? label = 'RX-V575'}) => base()
  ..['lyrion'] = {'server': null, 'target': null, 'target_label': null}
  ..['playback'] = {
    'backend': 'dlna',
    'target': uuid,
    'target_label': label,
    'capabilities': {'power': false, 'volume': false},
    'stream_format': 'mp3',
  };

/// Lyrion with a synchronised group, addressed by its first player.
Map<String, dynamic> lyrion() => base()
  ..['lyrion'] = {
    'server': '192.168.0.100:9000',
    'target': 'dev-4087ed2b',
    'target_label': 'Wohnzimmer + Arbeitszimmer',
  }
  ..['playback'] = {
    'backend': 'lyrion',
    'target': 'dev-4087ed2b',
    'target_label': 'Wohnzimmer + Arbeitszimmer',
    'capabilities': {'power': true, 'volume': true},
    'stream_format': 'flac',
  };

/// Firmware before 0.3.13: no `playback`, Lyrion only.
Map<String, dynamic> old() => base()
  ..['lyrion'] = {
    'server': '192.168.0.100:9000',
    'target': '00:04:20:aa:bb:cc',
    'target_label': null,
  };

void main() {
  group('parser', () {
    test('UPnP/DLNA: renderer name, no Lyrion server', () {
      final s = BridgeStatus.fromV1(dlna());
      expect(s.backend, Backend.dlna);
      expect(s.target, 'RX-V575');
      expect(s.lyrionServer, isNull);
    });
    test('UPnP/DLNA without a name: no UUID fallback', () {
      for (final label in [null, '']) {
        final s = BridgeStatus.fromV1(dlna(label: label));
        expect(s.target, isNull);
      }
    });
    test('Lyrion: server and group label', () {
      final s = BridgeStatus.fromV1(lyrion());
      expect(s.backend, Backend.lyrion);
      expect(s.lyrionServer, '192.168.0.100:9000');
      expect(s.target, 'Wohnzimmer + Arbeitszimmer');
    });
    test('old firmware without playback stays Lyrion as before', () {
      final s = BridgeStatus.fromV1(old());
      expect(s.backend, Backend.lyrion);
      expect(s.lyrionServer, '192.168.0.100:9000');
      expect(s.target, '00:04:20:aa:bb:cc');
    });
    test('unknown or malformed backend is safe', () {
      for (final pb in <Object?>[
        {'backend': 'airplay', 'target': 'x', 'target_label': 'Den'},
        {'backend': 7},
        {},
      ]) {
        final j = dlna()..['playback'] = pb;
        final s = BridgeStatus.fromV1(j);
        expect(s.backend, Backend.unknown);
        expect(s.lyrionServer, isNull);
        expect(s.target, (pb as Map)['target_label']);
      }
      // not a map at all: treated like old firmware
      expect(
        BridgeStatus.fromV1(old()..['playback'] = 'x').backend,
        Backend.lyrion,
      );
    });
  });

  Future<void> openSystem(
    WidgetTester tester,
    Map<String, dynamic> v1, {
    String language = 'en',
    Size size = const Size(412, 915),
  }) async {
    final rig = Rig()..api.v1 = v1;
    await rig.store.setPreferences(Preferences(language: language));
    await rig.addBridge('1', 'Kitchen');
    await start(tester, rig, size: size);
  }

  for (final language in ['en', 'de']) {
    final en = language == 'en';
    final system = en ? 'Playback system' : 'Wiedergabesystem';
    final playsOn = en ? 'Plays on' : 'Spielt auf';
    final server = en ? 'Lyrion server' : 'Lyrion-Server';
    const systemTab = 'System';

    testWidgets('$language: UPnP/DLNA idle shows system and renderer', (
      tester,
    ) async {
      await openSystem(tester, dlna(), language: language);
      expect(find.text('RX-V575 · UPnP/DLNA'), findsOneWidget); // overview
      await tap(tester, find.text(systemTab).last);
      expect(find.text(system), findsOneWidget);
      expect(find.text('UPnP/DLNA'), findsOneWidget);
      expect(find.text(playsOn), findsOneWidget);
      expect(find.text('RX-V575'), findsOneWidget);
      expect(find.text(server), findsNothing);
      expect(find.textContaining('uuid:'), findsNothing);
      expect(tester.takeException(), isNull);
    });

    testWidgets('$language: Lyrion keeps server and group', (tester) async {
      await openSystem(tester, lyrion(), language: language);
      expect(find.text('Wohnzimmer + Arbeitszimmer · Lyrion'), findsOneWidget);
      await tap(tester, find.text(systemTab).last);
      expect(find.text('Lyrion'), findsOneWidget);
      expect(find.text(server), findsOneWidget);
      expect(find.text('192.168.0.100:9000'), findsOneWidget);
      expect(find.text('Wohnzimmer + Arbeitszimmer'), findsOneWidget);
    });
  }

  testWidgets('UPnP/DLNA without a name: dash, never the UUID', (tester) async {
    await openSystem(tester, dlna(label: null));
    expect(find.textContaining('UPnP/DLNA'), findsNothing); // no target line
    await tap(tester, find.text('System').last);
    expect(find.text('UPnP/DLNA'), findsOneWidget);
    expect(find.textContaining('uuid:'), findsNothing);
    expect(find.text('—'), findsWidgets);
  });

  testWidgets('old firmware: as before, plus Lyrion as the system', (
    tester,
  ) async {
    await openSystem(tester, old());
    await tap(tester, find.text('System').last);
    expect(find.text('Lyrion server'), findsOneWidget);
    expect(find.text('00:04:20:aa:bb:cc'), findsOneWidget);
    expect(find.text('Lyrion'), findsOneWidget);
  });

  testWidgets('unknown system: neutral label', (tester) async {
    await openSystem(
      tester,
      dlna()..['playback'] = {'backend': 'airplay', 'target_label': 'Den'},
      language: 'de',
    );
    await tap(tester, find.text('System').last);
    expect(find.text('Unbekannt'), findsOneWidget);
    expect(find.text('Lyrion-Server'), findsNothing);
  });

  testWidgets('switching system updates without restarting the app', (
    tester,
  ) async {
    final rig = Rig()..api.v1 = lyrion();
    await rig.addBridge('1', 'Kitchen');
    await start(tester, rig);
    expect(find.text('Wohnzimmer + Arbeitszimmer · Lyrion'), findsOneWidget);
    rig.api.v1 = dlna();
    await tester.pump(const Duration(seconds: 6)); // periodic refresh
    await settle(tester);
    expect(find.text('RX-V575 · UPnP/DLNA'), findsOneWidget);
    expect(find.textContaining('Wohnzimmer'), findsNothing);
  });

  for (final size in const [Size(320, 640), Size(1280, 800)]) {
    testWidgets('no overflow, large text, ${size.width.toInt()}', (
      tester,
    ) async {
      final rig = Rig()..api.v1 = dlna(label: 'Yamaha RX-V575 Wohnzimmer');
      await rig.store.setPreferences(
        const Preferences(language: 'de', theme: 'dark'),
      );
      await rig.addBridge('1', 'Kitchen');
      await start(tester, rig, size: size, textScale: 2);
      expect(tester.takeException(), isNull);
      await tap(tester, find.text('System').last);
      expect(tester.takeException(), isNull);
    });
  }
}
