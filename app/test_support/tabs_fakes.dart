// Stand-ins for the tab tests and the review images: a mock app API whose shared pages go through a channel that refuses management
// paths until this phone holds the right, like the real token channel. Test only.
import 'package:hifi_bridge/src/target/manage_api.dart';
import 'package:hifi_bridge/src/target/target_api.dart';

import 'fake_bridge.dart';
import 'fakes.dart';

/// The shared pages' channel as the real one behaves: management paths are refused until this phone holds the right.
class GateChannel implements JsonChannel {
  GateChannel(this.api, this.inner);
  final MockApi api;
  final FakeBridge inner;
  final refused = <String>[];

  @override
  Future<JsonReply> call(String path, [Map<String, Object?>? body]) {
    if (!api.canManage && isManagePath(path)) {
      refused.add(path);
      return Future.value(
        const JsonReply(403, '{"error":"scope","required":"admin"}'),
      );
    }
    return inner.call(path, body);
  }
}

class TabsMockApi extends MockApi implements TargetSource {
  TabsMockApi(this.bridge) {
    gate = GateChannel(this, bridge);
  }
  final FakeBridge bridge;
  late final GateChannel gate;
  @override
  JsonChannel get targetChannel => gate;
}
