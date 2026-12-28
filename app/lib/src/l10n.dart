/// German and English. Every entry has both languages by construction.
library;

import 'package:flutter/widgets.dart';

import 'api.dart';

class S {
  const S(this.german);
  final bool german;

  static S of(BuildContext context) =>
      S(Localizations.localeOf(context).languageCode == 'de');

  String call(String key, [Map<String, Object?> values = const {}]) {
    final entry = texts[key];
    if (entry == null) return key;
    var text = german ? entry.$2 : entry.$1;
    values.forEach((k, v) => text = text.replaceAll('{$k}', '$v'));
    return text;
  }

  /// A key the bridge sent; unknown ones are shown as they are.
  String bridge(String prefix, String code) =>
      texts.containsKey('$prefix.$code') ? this('$prefix.$code') : code;

  String error(BridgeException e) {
    if (e.failure == Failure.refused) {
      return texts.containsKey('refused.${e.code}')
          ? this('refused.${e.code}')
          : this('refused', {'code': e.code ?? '?'});
    }
    return this('error.${e.failure.name}');
  }
}

const Map<String, (String, String)> texts = {
  'app': ('Hi-Fi Bridge', 'Hi-Fi Bridge'),
  'nav.overview': ('Overview', 'Übersicht'),
  'nav.devices': ('Phones', 'Telefone'),
  'nav.settings': ('Settings', 'Einstellungen'),
  'nav.system': ('System', 'System'),
  'cancel': ('Cancel', 'Abbrechen'),
  'save': ('Save', 'Speichern'),
  'retry': ('Try again', 'Erneut versuchen'),
  'refresh': ('Refresh now', 'Jetzt aktualisieren'),

  'empty.title': ('No bridge yet', 'Noch keine Bridge'),
  'empty.text': (
    'Add your Hi-Fi Bridge. Your phone must be in the same network.',
    'Fügen Sie Ihre Hi-Fi Bridge hinzu. Das Telefon muss im selben Netzwerk sein.',
  ),
  'bridge.add': ('Add bridge', 'Bridge hinzufügen'),
  'demo.try': ('Try without a bridge', 'Ohne Bridge ausprobieren'),
  'demo.try.text': (
    'See how the app works with a simulated bridge. Nothing is connected, sent or saved.',
    'Sieh dir die App mit einer simulierten Bridge an. Nichts wird verbunden, gesendet oder gespeichert.',
  ),
  'demo.banner': (
    'Demo mode: simulated bridge, nothing real is connected, sent or saved.',
    'Demo-Modus: simulierte Bridge, nichts Echtes wird verbunden, gesendet oder gespeichert.',
  ),
  'demo.exit': ('Exit demo', 'Demo beenden'),
  'bridge.select': ('Choose bridge', 'Bridge wählen'),
  'bridge.settings': ('Edit connection', 'Verbindung bearbeiten'),
  'storage.error': (
    'The secure storage cannot be read.',
    'Der sichere Speicher kann nicht gelesen werden.',
  ),

  'add.found': ('Found on this network', 'Im Netzwerk gefunden'),
  'add.searching': (
    'Searching… If nothing appears, enter the address below.',
    'Suche läuft… Erscheint nichts, geben Sie die Adresse unten ein.',
  ),
  'add.noDiscovery': (
    'Discovery is not available. Enter the address below.',
    'Die automatische Suche ist nicht verfügbar. Geben Sie die Adresse unten ein.',
  ),
  'add.manual': ('Enter address', 'Adresse eingeben'),
  'add.address': ('Address', 'Adresse'),
  'add.connect': ('Connect', 'Verbinden'),
  'add.badAddress': (
    'Enter a host name or IP address, optionally with :port. Only HTTPS is supported.',
    'Hostname oder IP-Adresse eingeben, optional mit :Port. Nur HTTPS wird unterstützt.',
  ),
  'add.noConnection': (
    'No secure connection to {address}.',
    'Keine sichere Verbindung zu {address}.',
  ),
  'add.duplicate': (
    'This bridge was already added. Change its address in the bridge settings if it moved.',
    'Diese Bridge ist bereits hinzugefügt. Ändern Sie bei Umzug die Adresse in den Bridge-Einstellungen.',
  ),

  'trust.title': ('Check the certificate', 'Zertifikat prüfen'),
  'trust.warning': (
    '{address} cannot be verified automatically. Trust it only if the fingerprint matches; otherwise somebody may be able to read your password.',
    '{address} kann nicht automatisch geprüft werden. Vertrauen Sie nur, wenn der Fingerabdruck übereinstimmt; sonst könnte jemand Ihr Passwort mitlesen.',
  ),
  'trust.ca': (
    'Fingerprint of the bridge\'s own certificate authority. Compare it with “Secure access → Trust this device” in its web page, or with hifi-status.txt on its SD card.',
    'Fingerabdruck der eigenen Zertifizierungsstelle der Bridge. Vergleichen Sie ihn mit „Sicherer Zugriff → Diesem Gerät vertrauen“ in der Weboberfläche oder mit hifi-status.txt auf der SD-Karte.',
  ),
  'trust.leaf': (
    'Fingerprint of a certificate not issued by the bridge. Compare it with the certificate you installed. The app warns when it is renewed.',
    'Fingerabdruck eines nicht von der Bridge ausgestellten Zertifikats. Vergleichen Sie ihn mit dem installierten Zertifikat. Die App warnt bei einer Erneuerung.',
  ),
  'trust.accept': ('Fingerprint matches', 'Fingerabdruck stimmt'),
  'changed.title': (
    'Warning: the certificate has changed',
    'Warnung: Das Zertifikat hat sich geändert',
  ),
  'changed.text': (
    'Nothing was sent. This happens after a reset or a new certificate, and also when another device pretends to be your bridge.',
    'Es wurde nichts gesendet. Das passiert nach einem Zurücksetzen oder mit einem neuen Zertifikat, aber auch, wenn sich ein anderes Gerät als Ihre Bridge ausgibt.',
  ),
  'changed.before': ('Trusted before', 'Bisher vertraut'),
  'changed.now': ('Presented now', 'Jetzt vorgelegt'),
  'changed.review': ('Review new certificate', 'Neues Zertifikat prüfen'),

  'signin.title': ('Sign in', 'Anmelden'),
  'signin.text': (
    'Enter the owner password of this bridge. It is not stored; the app gets its own access that you can revoke at any time.',
    'Geben Sie das Besitzer-Passwort der Bridge ein. Es wird nicht gespeichert; die App erhält einen eigenen Zugang, den Sie jederzeit widerrufen können.',
  ),
  'signin.password': ('Password', 'Passwort'),
  'signin.button': ('Sign in', 'Anmelden'),
  'signout': ('Sign out', 'Abmelden'),
  'signout.unconfirmed': (
    'Signed out on this phone. Revocation on the bridge could not be confirmed (unreachable, not positively the same bridge, or no clear answer), so assume the access still works: revoke it under Settings → Security in the bridge web page.',
    'Auf diesem Telefon abgemeldet. Der Widerruf auf der Bridge konnte nicht bestätigt werden (nicht erreichbar, nicht eindeutig dieselbe Bridge oder keine klare Antwort). Gehen Sie davon aus, dass der Zugang noch gilt: Widerrufen Sie ihn in der Weboberfläche unter Einstellungen → Sicherheit.',
  ),

  'revoke.title': (
    'Access not revoked: {name}',
    'Zugang nicht widerrufen: {name}',
  ),
  'revoke.dismiss': ('I have revoked it', 'Ich habe ihn widerrufen'),
  'revoke.ackFailed': (
    'Could not store the dismissal. The warning stays; try again.',
    'Das Ausblenden konnte nicht gespeichert werden. Die Warnung bleibt; bitte erneut versuchen.',
  ),

  'loading': ('Connecting…', 'Verbinde…'),
  'offline': ('Offline', 'Offline'),
  'offline.since': (
    'Offline · showing the state of {time}',
    'Offline · Stand von {time}',
  ),
  'updated': ('Updated {time}', 'Stand {time}'),

  'headline.not_configured': ('Setup needed', 'Einrichtung nötig'),
  'headline.bluetooth_reset': (
    'Bluetooth is being reset',
    'Bluetooth wird zurückgesetzt',
  ),
  'headline.bluetooth_unavailable': (
    'Bluetooth unavailable',
    'Bluetooth nicht verfügbar',
  ),
  'headline.audio_unavailable': ('Audio unavailable', 'Audio nicht verfügbar'),
  'headline.stream_encoder_unavailable': (
    'Audio encoder unavailable',
    'Audio-Encoder nicht verfügbar',
  ),
  'headline.audio_disabled': ('Playback blocked', 'Wiedergabe gesperrt'),
  'headline.lyrion_unreachable': (
    'Lyrion unreachable',
    'Lyrion nicht erreichbar',
  ),
  'headline.ready': ('Ready', 'Bereit'),
  'headline.playing': ('Playing', 'Spielt'),
  'headline.waiting_for_target': (
    'Waiting for the player',
    'Wartet auf den Player',
  ),
  'headline.paused': ('Paused', 'Pausiert'),
  'headline.connected': ('Phone connected', 'Telefon verbunden'),
  'degraded.bluetooth_unavailable': (
    'The Bluetooth adapter is not available.',
    'Der Bluetooth-Adapter ist nicht verfügbar.',
  ),
  'degraded.audio_unavailable': (
    'No audio can be captured.',
    'Es kann kein Ton aufgenommen werden.',
  ),
  'degraded.bluetooth_reset_pending': (
    'Old pairings are still being removed.',
    'Alte Kopplungen werden noch entfernt.',
  ),
  'degraded.factory_reset_incomplete': (
    'The factory reset is incomplete.',
    'Das Zurücksetzen ist unvollständig.',
  ),
  'degraded.network_reset_pending': (
    'The network reset is pending.',
    'Das Zurücksetzen des Netzwerks steht aus.',
  ),
  'degraded.not_configured': (
    'Lyrion server or player not chosen.',
    'Lyrion-Server oder Player nicht gewählt.',
  ),
  'degraded.lyrion_unreachable': (
    'The Lyrion server does not answer.',
    'Der Lyrion-Server antwortet nicht.',
  ),
  'degraded.stream_address_unavailable': (
    'No stream address for the player.',
    'Keine Stream-Adresse für den Player.',
  ),
  'degraded.stream_encoder_unavailable': (
    'The audio encoder does not work.',
    'Der Audio-Encoder funktioniert nicht.',
  ),
  'degraded.thermal_warning': ('The bridge is hot.', 'Die Bridge ist heiß.'),
  'degraded.thermal_critical': (
    'The bridge is critically hot.',
    'Die Bridge ist kritisch heiß.',
  ),
  'degraded.mqtt_disconnected': (
    'MQTT is not connected.',
    'MQTT ist nicht verbunden.',
  ),
  'degraded.pairing_adapter_error': (
    'Bluetooth refused the pairing setting.',
    'Bluetooth hat die Kopplungseinstellung abgelehnt.',
  ),

  'now.title': ('Now playing', 'Läuft gerade'),
  'now.nothing': ('Nothing is playing', 'Es läuft nichts'),
  'phone.connected': ('Connected phone', 'Verbundenes Telefon'),
  'phone.none': ('No phone connected', 'Kein Telefon verbunden'),
  'target': ('Plays on', 'Spielt auf'),
  'target.none': ('Not chosen yet', 'Noch nicht gewählt'),
  'audio.title': ('Playback permission', 'Wiedergabe-Freigabe'),
  'audio.allowed': (
    'Phones may play on the speakers.',
    'Telefone dürfen auf den Lautsprechern spielen.',
  ),
  'audio.blocked': (
    'Phones stay connected, nothing is played.',
    'Telefone bleiben verbunden, nichts wird abgespielt.',
  ),
  'audio.unknown': ('State unknown', 'Zustand unbekannt'),
  'health.title': ('Bridge health', 'Zustand der Bridge'),
  'health.ok': ('Everything works', 'Alles in Ordnung'),
  'health.unknown': (
    'Unknown: there is no current status.',
    'Unbekannt: Es gibt keinen aktuellen Status.',
  ),
  'health.problems': ('{n} problem(s)', '{n} Problem(e)'),

  'pairing.title': ('Pairing', 'Kopplung'),
  'pairing.closed': (
    'Open the window to add a new phone.',
    'Öffnen Sie das Fenster, um ein neues Telefon hinzuzufügen.',
  ),
  'pairing.open': (
    'Open for “{name}” · {s} s left',
    'Offen für „{name}“ · noch {s} s',
  ),
  'pairing.start': ('Pair a phone', 'Telefon koppeln'),
  'pairing.nowOpen': (
    'The bridge reports: pairing is open.',
    'Die Bridge meldet: Die Kopplung ist geöffnet.',
  ),
  'pairing.nowClosed': (
    'The bridge reports: pairing is closed.',
    'Die Bridge meldet: Die Kopplung ist geschlossen.',
  ),
  'pairing.notOpened': (
    'The bridge did not open pairing.',
    'Die Bridge hat die Kopplung nicht geöffnet.',
  ),
  'pairing.notClosed': (
    'The bridge did not close pairing.',
    'Die Bridge hat die Kopplung nicht geschlossen.',
  ),
  'pairing.stop': ('Close pairing', 'Kopplung schließen'),
  'pairing.request': (
    '{device} wants to pair. Is this number shown on the phone?',
    '{device} möchte koppeln. Zeigt das Telefon diese Zahl?',
  ),
  'pairing.allow': ('Numbers match, allow', 'Zahlen stimmen, erlauben'),
  'pairing.deny': ('Deny', 'Ablehnen'),

  'devices.title': ('Paired phones', 'Gekoppelte Telefone'),
  'devices.none': ('No phone is paired.', 'Kein Telefon ist gekoppelt.'),
  'devices.unavailable': (
    'The paired phones cannot be read right now.',
    'Die gekoppelten Telefone können gerade nicht gelesen werden.',
  ),
  'device.connected': ('Connected', 'Verbunden'),
  'device.idle': ('Not connected', 'Nicht verbunden'),
  'device.off': ('Switched off', 'Ausgeschaltet'),
  'device.pending': ('Change pending', 'Änderung ausstehend'),
  'device.allow': ('Allow {name}', '{name} erlauben'),
  'device.options': ('Options for {name}', 'Optionen für {name}'),
  'device.rename': ('Rename', 'Umbenennen'),
  'device.forget': ('Forget', 'Entfernen'),
  'device.forgetAsk': (
    'Forget {name}? It has to be paired again.',
    '{name} entfernen? Es muss neu gekoppelt werden.',
  ),
  'device.offAsk': (
    'Switch {name} off? It is disconnected and refused until switched on.',
    '{name} ausschalten? Es wird getrennt und bis zum Einschalten abgewiesen.',
  ),
  'device.switchOff': ('Switch off', 'Ausschalten'),
  'device.label': ('Name shown', 'Angezeigter Name'),

  'settings.unavailable': (
    'This bridge offers no settings for the app. Sign in, or update the bridge software.',
    'Diese Bridge bietet der App keine Einstellungen an. Melden Sie sich an oder aktualisieren Sie die Bridge-Software.',
  ),
  'system.title': ('Device', 'Gerät'),
  'system.version': ('Software', 'Software'),
  'system.uptime': ('Running for', 'Läuft seit'),
  'system.cpu': ('Processor', 'Prozessor'),
  'system.temperature': ('Temperature', 'Temperatur'),
  'system.memory': ('Memory used', 'Arbeitsspeicher belegt'),
  'system.storage': ('Storage used', 'Speicher belegt'),
  'system.audio': ('Audio system', 'Audiosystem'),
  'system.connection': ('Connection', 'Verbindung'),
  'system.address': ('Address', 'Adresse'),
  'system.lyrion': ('Lyrion server', 'Lyrion-Server'),
  'system.backend': ('Playback system', 'Wiedergabesystem'),
  'system.target_settings': ('Playback target', 'Wiedergabeziel'),
  'backend.lyrion': ('Lyrion', 'Lyrion'),
  'backend.dlna': ('UPnP/DLNA', 'UPnP/DLNA'),
  'backend.unknown': ('Unknown', 'Unbekannt'),
  'system.trust': ('Certificate check', 'Zertifikatsprüfung'),
  'system.trust.ca': (
    'Pinned bridge authority',
    'Gepinnte Bridge-Zertifizierungsstelle',
  ),
  'system.trust.leaf': ('Pinned certificate', 'Gepinntes Zertifikat'),
  'system.trust.system': ('Public certificate', 'Öffentliches Zertifikat'),

  'privacy': ('Privacy policy', 'Datenschutzerklärung'),
  'privacy.failed': (
    'Could not open the privacy policy.',
    'Die Datenschutzerklärung konnte nicht geöffnet werden.',
  ),
  'settings.title': ('App settings', 'App-Einstellungen'),
  'settings.theme': ('Light or dark', 'Hell oder dunkel'),
  'settings.family': ('Theme', 'Design'),
  'settings.classic': ('Classic', 'Klassisch'),
  'settings.import': ('Import theme', 'Design importieren'),
  'settings.export': ('Export theme', 'Design exportieren'),
  'settings.reset': ('Reset theme', 'Design zurücksetzen'),
  'settings.paste': ('Theme file (JSON)', 'Designdatei (JSON)'),
  'settings.apply': ('Apply', 'Übernehmen'),
  'settings.copy': ('Copy', 'Kopieren'),
  'theme.size': ('The file is too large.', 'Die Datei ist zu groß.'),
  'theme.format': (
    'This is not a theme file of a known version.',
    'Das ist keine Designdatei einer bekannten Version.',
  ),
  'theme.value': (
    'The file contains a value that is not allowed.',
    'Die Datei enthält einen nicht erlaubten Wert.',
  ),
  'theme.contrast': (
    'The colours would be hard to read.',
    'Die Farben wären schlecht lesbar.',
  ),
  'settings.language': ('Language', 'Sprache'),
  'settings.system': ('Like the phone', 'Wie das Telefon'),
  'settings.light': ('Light', 'Hell'),
  'settings.dark': ('Dark', 'Dunkel'),
  'settings.widgets': (
    'Widgets: long-press the home screen, choose Widgets, then Hi-Fi Bridge.',
    'Widgets: Startbildschirm lange drücken, Widgets wählen, dann Hi-Fi Bridge.',
  ),

  'edit.address': ('Address', 'Adresse'),
  'edit.name': ('Name', 'Name'),
  'edit.proxy': (
    'Reverse proxy sign-in (optional)',
    'Reverse-Proxy-Anmeldung (optional)',
  ),
  'edit.proxyHelp': (
    'HTTP Basic credentials, only if a proxy in front of the bridge asks for them. Sent to this address only.',
    'HTTP-Basic-Zugangsdaten, nur falls ein vorgeschalteter Proxy sie verlangt. Sie werden nur an diese Adresse gesendet.',
  ),
  'edit.proxyKeep': (
    'Leave empty to keep the stored password. A new address needs it again.',
    'Leer lassen, um das gespeicherte Passwort zu behalten. Eine neue Adresse braucht es erneut.',
  ),
  'edit.user': ('User name', 'Benutzername'),
  'edit.proxyPassword': ('Proxy password', 'Proxy-Passwort'),
  'edit.remove': ('Remove bridge', 'Bridge entfernen'),
  'edit.saveFailed': (
    'Could not save. Please try again.',
    'Speichern fehlgeschlagen. Bitte erneut versuchen.',
  ),
  'edit.removeAsk': (
    'Remove “{name}” from this phone?',
    '„{name}“ von diesem Telefon entfernen?',
  ),

  'error.unreachable': (
    'The bridge cannot be reached.',
    'Die Bridge ist nicht erreichbar.',
  ),
  'error.timeout': (
    'The bridge did not answer in time.',
    'Die Bridge hat nicht rechtzeitig geantwortet.',
  ),
  'error.certificateChanged': (
    'The certificate has changed.',
    'Das Zertifikat hat sich geändert.',
  ),
  'error.certificateInvalid': (
    'The certificate is not valid. Check the address and the clocks of bridge and phone.',
    'Das Zertifikat ist nicht gültig. Prüfen Sie Adresse und Uhrzeit von Bridge und Telefon.',
  ),
  'error.proxyLogin': (
    'A reverse proxy refused the request. Check its sign-in in the bridge settings.',
    'Ein Reverse Proxy hat die Anfrage abgelehnt. Prüfen Sie seine Anmeldung in den Bridge-Einstellungen.',
  ),
  'error.signedOut': (
    'The bridge did not accept the saved access. It may have been revoked, or something in front of the bridge answered in its place. The app stopped using it; sign in again, or sign out.',
    'Die Bridge hat den gespeicherten Zugang nicht akzeptiert. Er kann widerrufen sein, oder etwas vor der Bridge hat an ihrer Stelle geantwortet. Die App verwendet ihn nicht mehr; melden Sie sich neu an oder ab.',
  ),
  'error.identityChanged': (
    'Another bridge answers at this address. Nothing is shown or changed.',
    'Unter dieser Adresse antwortet eine andere Bridge. Es wird nichts angezeigt oder geändert.',
  ),
  'error.upgradeRequired': (
    'The bridge software is too old for this app. Update the bridge to 0.3.9 or newer, then sign in.',
    'Die Bridge-Software ist für diese App zu alt. Aktualisieren Sie die Bridge auf 0.3.9 oder neuer und melden Sie sich dann an.',
  ),
  'error.badResponse': (
    'The bridge sent an unreadable answer.',
    'Die Bridge hat unlesbar geantwortet.',
  ),
  'refused': (
    'The bridge refused ({code}).',
    'Die Bridge hat abgelehnt ({code}).',
  ),
  'refused.bad_password': ('Wrong password.', 'Falsches Passwort.'),
  'refused.rate_limited': (
    'Too many attempts. Wait a moment.',
    'Zu viele Versuche. Bitte kurz warten.',
  ),
  'refused.setup_incomplete': (
    'Finish the setup in the web page of the bridge first.',
    'Schließen Sie zuerst die Einrichtung in der Weboberfläche ab.',
  ),
  'refused.too_many_tokens': (
    'Too many apps have access. Revoke one in the web page.',
    'Zu viele Apps haben Zugriff. Widerrufen Sie eine in der Weboberfläche.',
  ),
  'refused.adapter_refused': (
    'Bluetooth refused the change.',
    'Bluetooth hat die Änderung abgelehnt.',
  ),
  'refused.request_gone': (
    'That pairing request is gone.',
    'Diese Kopplungsanfrage gibt es nicht mehr.',
  ),
  'refused.unknown_device': (
    'That phone is not paired any more.',
    'Dieses Telefon ist nicht mehr gekoppelt.',
  ),
  'refused.not_switchable': (
    'This phone cannot be switched.',
    'Dieses Telefon lässt sich nicht schalten.',
  ),
  'refused.bad_field': (
    'That value is not accepted.',
    'Dieser Wert wird nicht akzeptiert.',
  ),
};
