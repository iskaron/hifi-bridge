import 'package:flutter_test/flutter_test.dart';
import 'package:hifi_bridge/src/api.dart';
import 'package:hifi_bridge/src/controller.dart';
import 'package:hifi_bridge/src/store.dart';

import '../test_support/fakes.dart';

void main() {
  late Rig rig;
  late BridgeController c;

  setUp(() async {
    rig = Rig();
    await rig.addBridge('1', 'Kitchen');
    c = BridgeController(
      bridge: (await rig.store.bridges()).single,
      gateway: rig.gateway,
      store: rig.store,
      widgets: rig.widgets,
      now: () => rig.clock,
    );
    await c.start();
    addTearDown(c.dispose);
  });

  test(
    'a failed refresh keeps the old picture, marked stale, no controls',
    () async {
      expect(c.stale, isFalse);
      rig.api.failure = const BridgeException(Failure.unreachable);
      await c.refresh();
      expect(c.status, isNotNull);
      expect((c.stale, c.controlsEnabled), (true, false));
      await c.setAudio(false);
      expect(rig.api.calls.where((x) => x.startsWith('audio')), isEmpty);
      rig.api.failure = null;
      await c.refresh();
      expect((c.stale, c.controlsEnabled), (false, true));
    },
  );

  test('age alone makes the picture stale', () {
    rig.clock = rig.clock.add(staleAfter + const Duration(seconds: 1));
    expect((c.stale, c.controlsEnabled), (true, false));
  });

  test(
    'no optimistic success: a refused change shows the bridge state',
    () async {
      rig.api.refuse = const BridgeException(Failure.refused, code: 'scope');
      await c.setAudio(false);
      expect(c.status!.audioAllowed, isTrue);
      expect(c.actionError!.code, 'scope');
      rig.api.refuse = null;
      await c.setAudio(false);
      expect((c.status!.audioAllowed, c.actionError), (false, null));
    },
  );

  test('a 401 of the bridge shape stops the app, keeps the tokens', () async {
    await rig.store.put(Secret.token, '1', 'app-token');
    await rig.store.put(Secret.widgetToken, '1', 'widget-token');
    rig.api.failure = const BridgeException(Failure.signedOut);
    await c.refresh();
    expect((c.signedIn, c.status), (false, null));
    expect(c.error?.failure, Failure.signedOut);
    // A proxy can send the same answer: nothing is revoked or deleted.
    expect(rig.gateway.signedOut, isEmpty);
    expect(await rig.store.read(Secret.token, '1'), 'app-token');
    expect(await rig.store.read(Secret.widgetToken, '1'), 'widget-token');
  });

  test('another bridge behind the address shows nothing', () async {
    c.bridge = c.bridge.copyWith(bridgeId: 'b1');
    rig.api.bridgeId = 'b2';
    await c.refresh();
    expect(c.status, isNull);
    expect(c.error!.failure, Failure.identityChanged);
    final before = rig.api.calls.length;
    await c.refresh();
    expect(rig.api.calls.length, before, reason: 'polling stops');
  });

  testWidgets('refresh runs in the foreground only', (tester) async {
    final other = BridgeController(
      bridge: c.bridge,
      gateway: rig.gateway,
      store: rig.store,
      widgets: rig.widgets,
      now: () => rig.clock,
    );
    await other.start();
    rig.api.calls.clear();
    await tester.pump(refreshInterval);
    expect(rig.api.calls, contains('status'));
    other.pause();
    rig.api.calls.clear();
    await tester.pump(refreshInterval * 3);
    // c's own timer was created outside the fake clock.
    expect(rig.api.calls, isEmpty);
    other.dispose();
  });
}
