/// Actions on a stored bridge that the menu and the connection screen share: revoking over the stored address, forgetting the bridge
/// and telling the widgets.
library;

import '../model.dart';
import '../services.dart';

/// Asks the bridge, at the address it is stored with, to end this phone's tokens, then answers for this and any earlier step that the
/// bridge did not confirm (a flag stays for the owner until dismissed).
Future<bool> revokeStoredAccess(Services services, Bridge bridge) async {
  var confirmed = false;
  try {
    confirmed = await services.gateway.signOut(bridge);
  } on Object {
    // Nothing is known about the revocation.
  }
  return services.store.settleRevocation(bridge.id, confirmed, bridge.name);
}

/// The widgets catch up with the next publish: a failure here does not undo what was saved.
Future<void> publishWidgets(Services services) async {
  try {
    await services.widgets.publish(services.store);
  } on Object {
    // see above
  }
}

/// Revokes over the stored address, then forgets the bridge (its secrets, pin and proxy login). False when the bridge did not
/// confirm the revocation; throws when the removal itself could not be stored.
Future<bool> removeBridge(Services services, Bridge bridge) async {
  final confirmed = await revokeStoredAccess(services, bridge);
  await services.store.remove(bridge.id);
  await publishWidgets(services);
  return confirmed;
}
