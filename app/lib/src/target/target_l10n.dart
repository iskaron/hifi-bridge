/// Texts of the "Playback target" screen, German and English (no platform
/// code, so the web build can use them; the app's l10n.dart is not).
library;

import 'package:flutter/widgets.dart';

import 'target_api.dart';

class T {
  const T(this.german);
  final bool german;

  static T of(BuildContext context) =>
      T(Localizations.localeOf(context).languageCode == 'de');

  String call(String key, [Map<String, Object?> values = const {}]) {
    final entry = targetTexts[key];
    if (entry == null) return key;
    var text = german ? entry.$2 : entry.$1;
    values.forEach((k, v) => text = text.replaceAll('{$k}', '$v'));
    return text;
  }

  String error(TargetError e) => switch (e.failure) {
    TargetFailure.upgradeRequired => this('err.upgrade'),
    TargetFailure.signedOut => this('err.signed_out'),
    TargetFailure.unreachable => this('err.unreachable'),
    TargetFailure.badResponse => this('err.bad_response'),
    TargetFailure.refused =>
      targetTexts.containsKey('err.${e.code}')
          ? this('err.${e.code}')
          : this('err.refused', {'code': e.code}),
  };
}

const Map<String, (String, String)> targetTexts = {
  'title': ('Playback target', 'Wiedergabeziel'),
  'lyrion': ('Lyrion', 'Lyrion'),
  'dlna': ('UPnP/DLNA', 'UPnP/DLNA'),
  'active': ('Active', 'Aktiv'),
  'target': ('Target', 'Ziel'),
  'none_saved': ('None saved yet', 'Noch keins gespeichert'),
  'saved_target': ('Saved target', 'Gespeichertes Ziel'),
  'reselect': (
    'Please choose the target again.',
    'Bitte das Ziel erneut auswählen.',
  ),
  'no_name': ('Saved device without a name', 'Gespeichertes Gerät ohne Namen'),
  'change': ('Change target', 'Ziel ändern'),
  'use.lyrion': ('Use Lyrion', 'Lyrion verwenden'),
  'use.dlna': ('Use UPnP/DLNA', 'UPnP/DLNA verwenden'),
  'not_ready.lyrion': (
    'Save a server and a player or group first.',
    'Zuerst Server und Player oder Gruppe speichern.',
  ),
  'not_ready.dlna': (
    'Search for a device and save it first.',
    'Zuerst ein Gerät suchen und speichern.',
  ),
  'activated.lyrion': ('Lyrion is now active.', 'Lyrion ist jetzt aktiv.'),
  'activated.dlna': ('UPnP/DLNA is now active.', 'UPnP/DLNA ist jetzt aktiv.'),
  'saved': ('Saved.', 'Gespeichert.'),
  'saved.inactive.lyrion': (
    'Saved. Lyrion is not active – it applies after “Use Lyrion”.',
    'Gespeichert. Lyrion ist nicht aktiv – gilt erst nach „Lyrion verwenden“.',
  ),
  'saved.inactive.dlna': (
    'Saved. UPnP/DLNA is not active – it applies after “Use UPnP/DLNA”.',
    'Gespeichert. UPnP/DLNA ist nicht aktiv – gilt erst nach „UPnP/DLNA verwenden“.',
  ),
  'retry': ('Try again', 'Erneut versuchen'),
  'reload': ('Reload', 'Neu laden'),
  // Lyrion detail
  'lyrion.title': ('Lyrion server & player', 'Lyrion-Server & Player'),
  'server': ('Server', 'Server'),
  'server.host': ('Server address', 'Server-Adresse'),
  'server.port': ('Port', 'Port'),
  'server.save': ('Save server', 'Server speichern'),
  'server.bad_port': ('Port 1–65535', 'Port 1–65535'),
  'choice': ('Player or group', 'Player oder Gruppe'),
  'group': ('Synchronised group', 'Synchronisierte Gruppe'),
  'player': ('Player', 'Player'),
  'online': ('online', 'online'),
  'offline': ('offline', 'offline'),
  'saved_mark': ('saved', 'gespeichert'),
  'save_target': ('Save target', 'Ziel speichern'),
  'no_targets': (
    'The server lists no players.',
    'Der Server meldet keine Player.',
  ),
  'never_groups': (
    'The bridge never creates or changes groups.',
    'Die Bridge legt nie Gruppen an und ändert sie nie.',
  ),
  // DLNA detail
  'dlna.title': ('UPnP/DLNA device', 'UPnP/DLNA-Gerät'),
  'search': ('Search for devices', 'Geräte suchen'),
  'searching': ('Searching …', 'Suche läuft …'),
  'search.help': (
    'Searches the home network once. Nothing is switched.',
    'Sucht einmal im Heimnetz. Es wird nichts umgeschaltet.',
  ),
  'found_none': ('No devices found.', 'Keine Geräte gefunden.'),
  'device': ('Device', 'Gerät'),
  // errors
  'err.upgrade': (
    'This bridge software does not offer this page yet. Please update the bridge or use its web page.',
    'Diese Bridge-Software bietet diese Seite noch nicht. Bitte die Bridge aktualisieren oder ihre Webseite verwenden.',
  ),
  'err.signed_out': (
    'Signed out. Please sign in again.',
    'Abgemeldet. Bitte erneut anmelden.',
  ),
  'err.unreachable': (
    'The bridge is not reachable.',
    'Die Bridge ist nicht erreichbar.',
  ),
  'err.bad_response': (
    'Unexpected answer from the bridge.',
    'Unerwartete Antwort der Bridge.',
  ),
  'err.refused': (
    'Refused by the bridge ({code}).',
    'Von der Bridge abgelehnt ({code}).',
  ),
  'err.lms_unreachable': (
    'The Lyrion server is not reachable. Check the address or try again later.',
    'Der Lyrion-Server ist nicht erreichbar. Adresse prüfen oder später erneut versuchen.',
  ),
  'err.no_server': ('Save a server first.', 'Zuerst einen Server speichern.'),
  'err.unknown_target': (
    'This player or group is no longer in the server’s list.',
    'Dieser Player bzw. diese Gruppe ist nicht mehr in der Liste des Servers.',
  ),
  'err.unknown_renderer': (
    'This device is not in the last search. Please search again.',
    'Dieses Gerät ist nicht in der letzten Suche. Bitte erneut suchen.',
  ),
  'err.bad_renderer': (
    'This device cannot be used (its address is not accepted).',
    'Dieses Gerät kann nicht verwendet werden (seine Adresse wird nicht akzeptiert).',
  ),
  'err.not_ready': (
    'Nothing is saved for this system yet.',
    'Für dieses System ist noch nichts gespeichert.',
  ),
  'err.search_busy': (
    'A search is already running.',
    'Es läuft bereits eine Suche.',
  ),
  'err.search_too_soon': (
    'Please wait a few seconds before searching again.',
    'Bitte einige Sekunden bis zur nächsten Suche warten.',
  ),
  'err.search_network': (
    'The search failed (network).',
    'Die Suche ist fehlgeschlagen (Netzwerk).',
  ),
  'err.proxyLogin': (
    'Something in front of the bridge asks for a login. Check the proxy access in the app.',
    'Etwas vor der Bridge verlangt eine Anmeldung. Bitte den Proxy-Zugang in der App prüfen.',
  ),
  'err.certificateChanged': (
    'The bridge’s certificate has changed. Please check the connection in the app.',
    'Das Zertifikat der Bridge hat sich geändert. Bitte die Verbindung in der App prüfen.',
  ),
  'err.certificateInvalid': (
    'The bridge’s certificate is not valid.',
    'Das Zertifikat der Bridge ist nicht gültig.',
  ),
  'err.identityChanged': (
    'This is a different bridge than the one saved.',
    'Das ist eine andere Bridge als die gespeicherte.',
  ),
  'err.bad_field': ('Please check your input.', 'Bitte Eingabe prüfen.'),
  'err.scope': (
    'This access may only view.',
    'Dieser Zugang darf nur ansehen.',
  ),
  // web build: the bridge's existing login and session
  'web.sign_in': ('Sign in', 'Anmelden'),
  'web.sign_in_hint': (
    'Please sign in on the bridge with the owner password.',
    'Bitte mit dem Besitzer-Passwort der Bridge anmelden.',
  ),
  'web.bridge_page': ('Bridge page', 'Bridge-Seite'),
};
