import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:hifi_bridge/src/discovery.dart';
import 'package:hifi_bridge/src/l10n.dart';
import 'package:hifi_bridge/src/model.dart';
import 'package:hifi_bridge/src/store.dart';
import 'package:hifi_bridge/src/widget_sync.dart';

import '../test_support/fakes.dart';

const pinA = TrustPin(kind: PinKind.leaf, sha256: 'AA');
const pinB = TrustPin(kind: PinKind.leaf, sha256: 'BB');
Bridge bridge(String id, [TrustPin pin = pinA]) =>
    Bridge(id: id, name: id, host: 'h', port: 443, pin: pin);

Future<void> fill(BridgeStore store, String id) async {
  await store.put(Secret.token, id, 't$id');
  await store.put(Secret.widgetToken, id, 'w$id');
  await store.setProxy(id, const ProxyLogin('u', 'p'));
}

Future<List<bool>> held(BridgeStore store, String id) async => [
  await store.read(Secret.token, id) != null,
  await store.read(Secret.widgetToken, id) != null,
  await store.proxy(id) != null,
];

void main() {
  test('several bridges keep separate secrets; removal deletes one', () async {
    final kv = MemoryStore();
    final store = BridgeStore(kv);
    await store.save(bridge('1'));
    await store.save(bridge('2', pinB));
    await fill(store, '1');
    await fill(store, '2');
    expect((await BridgeStore(kv).bridges()).map((b) => b.id), ['1', '2']);
    await store.remove('1');
    expect(await held(store, '1'), [false, false, false]);
    expect(await held(store, '2'), [true, true, true]);
  });

  test('which secrets follow a changed bridge', () async {
    final store = BridgeStore(MemoryStore());
    // Pinned: the pin proves the identity at the new address. The proxy
    // credentials never follow to another address.
    await store.save(bridge('1'));
    await fill(store, '1');
    await store.save(bridge('1').copyWith(name: 'new name'));
    expect(await held(store, '1'), [true, true, true]);
    await store.save(bridge('1').copyWith(host: 'other'));
    expect(await held(store, '1'), [true, true, false]);
    await store.save(bridge('1', pinB));
    expect(await held(store, '1'), [false, false, false]);
    // Publicly trusted: another host name may be another owner.
    await store.save(bridge('2', const TrustPin.system()));
    await fill(store, '2');
    await store.save(
      bridge('2', const TrustPin.system()).copyWith(host: 'elsewhere'),
    );
    expect(await held(store, '2'), [false, false, false]);
  });

  test('a bridge saved by app 0.1.0 is still readable', () async {
    final kv = MemoryStore();
    kv.values['bridges'] = jsonEncode([
      {
        'id': '1',
        'name': 'n',
        'host': 'h',
        'port': 443,
        'pin': {'kind': 'ca', 'sha256': 'AA', 'caPem': 'x'},
      },
    ]);
    kv.values['session:1'] = 'old';
    final store = BridgeStore(kv);
    expect((await store.bridges()).single.bridgeId, isNull);
    await store.retireLegacySession('1');
    expect(kv.values.containsKey('session:1'), isFalse);
    expect(await store.upgradeRequired('1'), isTrue);
    await store.remove('1');
    expect(await store.upgradeRequired('1'), isFalse);
  });

  test('widgets get the reduced token only', () async {
    final store = BridgeStore(MemoryStore());
    await store.save(bridge('1'));
    await fill(store, '1');
    final config = await widgetConfig(store);
    final b = (jsonDecode(config) as List).single as Map<String, dynamic>;
    // The keys the Kotlin side (widget/Model.kt) reads.
    expect(b.keys, [
      'id',
      'name',
      'host',
      'port',
      'pinKind',
      'pinSha256',
      'caPem',
      'bridgeId',
      'token',
      'authorization',
    ]);
    expect(b['token'], 'w1');
    expect(config, isNot(contains('t1')));
    expect(b['authorization'], 'Basic ${base64.encode(utf8.encode('u:p'))}');
  });

  test('manual addresses', () {
    void ok(String input, String host, int port) {
      final a = Address.parse(input)!;
      expect((a.host, a.port), (host, port), reason: input);
    }

    ok(' 192.168.1.20 ', '192.168.1.20', 443);
    ok('hifi-bridge.local:8443', 'hifi-bridge.local', 8443);
    ok('https://10.0.0.2/', '10.0.0.2', 443);
    ok('https://10.0.0.2:443', '10.0.0.2', 443);
    ok('fd00::5', 'fd00::5', 443);
    ok('[fd00::5]:8443', 'fd00::5', 8443);
    for (final bad in [
      '',
      'http://10.0.0.2',
      'a b',
      'user@host',
      'host/path',
      'host:0',
      'host:70000',
    ]) {
      expect(Address.parse(bad), isNull, reason: bad);
    }
  });

  test('only Hi-Fi Bridge services are listed; address preferred', () {
    expect(foundBridge(name: 'Printer', host: 'p.local', port: 443), isNull);
    final f = foundBridge(
      name: 'Hi-Fi Bridge (Kitchen) #2',
      host: 'a.local.',
      port: 443,
    )!;
    expect(f.host, 'a.local');
    expect(
      foundBridge(
        name: 'Hi-Fi Bridge (K)',
        host: 'a.local',
        port: 443,
        address: '10.0.0.3',
      )!.host,
      '10.0.0.3',
    );
  });

  test(
    'every text exists in German and English with the same placeholders',
    () {
      final holes = RegExp(r'\{\w+\}');
      Set<String> of(String t) => holes.allMatches(t).map((m) => m[0]!).toSet();
      for (final e in texts.entries) {
        expect(e.value.$1.trim(), isNotEmpty, reason: e.key);
        expect(e.value.$2.trim(), isNotEmpty, reason: e.key);
        expect(of(e.value.$1), of(e.value.$2), reason: e.key);
      }
    },
  );
}
