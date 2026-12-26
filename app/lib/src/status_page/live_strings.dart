/// Texts and small widgets of the live pages that the classic web UI has no
/// dictionary entry for (its pages are rendered by the server): loading,
/// retry, signed out, "bridge too old". Everything else is generated from the
/// web UI dictionaries (strings.g.dart).
library;

import 'package:flutter/material.dart';

import '../status.dart';
import 'controls.dart';
import 'look.dart';
import 'port.dart';
import 'status_page.dart';

const _live = <String, Map<String, String>>{
  'de': {
    'loading': 'Status wird geladen …',
    'retry': 'Erneut versuchen',
    'sign_in': 'Anmelden',
    'err.signed_out':
        'Die Sitzung ist abgelaufen oder du bist abgemeldet. Bitte melde dich neu an.',
    'err.upgrade':
        'Die Software der Bridge ist zu alt für diese Seite. Die klassische Oberfläche funktioniert weiter.',
    'err.unreachable':
        'Die Bridge antwortet nicht. Prüfe Strom und Netzwerk; die Seite versucht es weiter.',
    'err.failed': 'Die Bridge hat die Anfrage abgelehnt ({code}).',
    'err.generic': 'Das hat nicht geklappt ({code}).',
    'err.forbidden':
        'Dafür fehlt die Berechtigung. Der App-Zugang braucht die Stufe „verwalten“.',
    'classic': 'Klassische Oberfläche',
    'updated': 'Nur gespeicherte Werte – wird neu geladen …',
    'back': 'Zurück',
    'sys.details': 'Systemwerte',
    'sys.audio_stack': 'Audio-Stack',
    'sys.mqtt_connected': 'verbunden',
    'sys.mqtt_disconnected': 'nicht verbunden',
    'sys.storage_unknown': 'unbekannt',
    'settings.classic_hint':
        'Dieser Bereich ist noch nicht in der neuen Oberfläche; er öffnet sich in der klassischen Ansicht.',
    'settings.here': 'In dieser Oberfläche',
    'settings.classic': 'Klassische Ansicht',
    'diag.test.needs_manage':
        'Der Testton braucht die Verwaltungsfreigabe dieses Telefons. Oben erlauben, dann hier abspielen.',
    'diag.classic':
        'Protokoll, Diagnosedatei und Prüfung der Lyrion-Verbindung stehen in der klassischen Diagnose.',
    'pairing.available':
        'Die Liste der gekoppelten Telefone ist gerade nicht verfügbar.',
    'pairing.rename_title': 'Telefon umbenennen',
    'cancel': 'Abbrechen',
    'devices.loading': 'Telefone werden geladen …',
    'name_too_long': 'Der Name darf höchstens 40 Zeichen haben.',
    'yes': 'Ja',
    'target.open': 'Wiedergabeziel öffnen',
    'uptime.fmt': '{d} d {h} h {m} min',
    'unsaved': 'Nicht gespeicherte Änderungen.',
    'download_failed': 'Der Download wird hier nicht unterstützt.',
    'reload': 'Neu laden',
    'open_classic': 'Klassische Seite öffnen',
    'manage.title': 'Verwaltung freischalten',
    'manage.text':
        'Diese App verwaltet die Bridge nur mit einer eigenen, getrennten Berechtigung. Sie wird erst nach Eingabe des Besitzer-Passworts erteilt, gilt nur für diese Bridge und dieses Telefon und lässt sich jederzeit hier oder in der Weboberfläche unter „Sicherheit“ widerrufen. Das Passwort wird nicht gespeichert; die Widgets bekommen die Berechtigung nie.',
    'demo.nopassword': 'Im Demo-Modus gesperrt: kein echtes Passwort eingeben',
    'demo.manage':
        'Demo: Es wird kein Passwort abgefragt. Die Verwaltung wird nur simuliert freigeschaltet.',
    'manage.password': 'Besitzer-Passwort',
    'manage.button': 'Verwaltung auf diesem Telefon erlauben',
    'manage.working': 'Wird freigeschaltet …',
    'manage.done': 'Verwaltung freigeschaltet.',
    'manage.hint':
        'Diese Seite braucht die Verwaltungs-Berechtigung dieses Telefons.',
    'manage.err.bad_password': 'Das Passwort ist falsch.',
    'manage.err.rate_limited':
        'Zu viele Versuche. Bitte warte einen Moment und versuche es erneut.',
    'manage.confirm':
        'Dieses Telefon darf danach diese Bridge verwalten: Einstellungen, Sicherheit, Netzwerk, Updates und Backup. Das gilt, bis du es beendest oder das Passwort geändert wird. Freigeben?',
    'manage.err.too_many_tokens':
        'Diese Bridge hat die höchste Zahl an Verwaltungs-Zugängen (3) erreicht. Widerrufe in der Weboberfläche unter „Sicherheit“ einen Eintrag „Hi-Fi Bridge App …“, den du nicht mehr brauchst. Ein Telefon, das schon freigegeben ist, ersetzt seinen eigenen Zugang beim erneuten Freigeben selbst.',
    'manage.err.grantUnknown':
        'Die Antwort der Bridge ist ausgeblieben oder unbrauchbar. Die Freigabe ist möglicherweise trotzdem erfolgt und belegt dann einen von 3 Plätzen, ohne dass dieses Telefon den Zugang hat. Prüfe in der Weboberfläche unter „Sicherheit“, ob ein Eintrag „Hi-Fi Bridge App …“ hinzugekommen ist, den du nicht kennst, und widerrufe ihn. Danach kannst du erneut freigeben.',
    'manage.err.setup_incomplete':
        'Die Einrichtung der Bridge ist noch nicht abgeschlossen.',
    'manage.err.upgradeRequired':
        'Die Software dieser Bridge kennt die Verwaltung per App noch nicht. Aktualisiere sie über die Weboberfläche; Status, Kopplung und Wiedergabeziel funktionieren weiter.',
    'manage.err.unreachable':
        'Die Bridge ist nicht erreichbar. Das Passwort wurde nicht gesendet.',
    'manage.err.timeout':
        'Die Bridge antwortet nicht. Das Passwort wurde nicht gesendet.',
    'manage.err.identityChanged':
        'Unter dieser Adresse meldet sich eine andere Bridge. Das Passwort wurde nicht gesendet.',
    'manage.err.certificateChanged':
        'Das Zertifikat der Bridge hat sich geändert. Das Passwort wurde nicht gesendet.',
    'manage.err.certificateInvalid':
        'Das Zertifikat der Bridge ist nicht gültig. Das Passwort wurde nicht gesendet.',
    'manage.err.proxyLogin':
        'Etwas vor der Bridge verlangt eine Anmeldung. Das Passwort wurde nicht gesendet.',
    'manage.err.proxyLoginSent':
        'Etwas vor der Bridge hat die Anfrage samt Passwort mit einer Anmeldeforderung abgewiesen. Das Passwort wurde also gesendet, die Bridge hat die Anfrage vermutlich nicht erhalten. Prüfe in der Weboberfläche unter „Sicherheit“, ob ein neuer Eintrag „Hi-Fi Bridge App …“ entstanden ist.',
    'manage.err.signedOut':
        'Dieses Telefon ist bei der Bridge nicht mehr angemeldet. Bitte melde dich neu an.',
    'manage.err.busy': 'Es läuft schon eine Anfrage.',
    'manage.err.generic': 'Die Freigabe hat nicht geklappt ({code}).',
    'manage.active.title': 'Verwaltung auf diesem Telefon',
    'manage.active.text':
        'Dieses Telefon darf diese Bridge verwalten. Das gilt nur hier; andere Telefone und die Widgets sind davon nicht betroffen.',
    'manage.revoke': 'Verwaltung auf diesem Telefon beenden',
    'manage.revoke.confirm':
        'Die Verwaltung dieser Bridge auf diesem Telefon beenden? Du kannst sie später mit dem Passwort wieder erlauben.',
    'manage.revoked': 'Die Verwaltung auf diesem Telefon ist beendet.',
    'manage.revoke_unconfirmed':
        'Die Bridge hat den Widerruf nicht bestätigt. Widerrufe den Zugang in der Weboberfläche unter „Sicherheit“.',
    'file.error.too_large': 'Die Datei ist zu groß.',
    'file.error.unreadable': 'Die Datei konnte nicht gelesen werden.',
    'file.error.unwritable': 'Die Datei konnte nicht gespeichert werden.',
    'file.error.unsupported':
        'Dieses Gerät kann hier keine Dateien auswählen oder speichern.',
    'file.error.busy': 'Es läuft schon eine Dateiauswahl.',
    'file.error.not_text': 'Die Datei ist keine Textdatei.',
    'file.error.no_connection':
        'Die Verbindung wurde unterbrochen. Prüfe, ob die Bridge das Paket angenommen hat, bevor du es erneut sendest.',
    'file.upload.choose': 'Paket auswählen und hochladen',
    'file.upload.confirm':
        '„{name}“ ({size}) an die Bridge senden und prüfen lassen? Installiert wird erst nach deiner Bestätigung.',
    'file.upload.progress': 'Wird gesendet … {percent} %',
    'file.import.choose': 'Sicherung auswählen und wiederherstellen',
    'file.import.too_large': 'Die Sicherung ist zu groß (höchstens 256 KB).',
    'file.import.signed_out':
        'Das Besitzer-Passwort wurde wiederhergestellt: alle App-Zugänge sind beendet. Bitte melde dich neu an.',
    'file.saved': 'Datei gespeichert.',
    'file.cancelled': 'Abgebrochen. Es wurde nichts gespeichert.',
    'diag.download.saved': 'Die Diagnosedatei wurde gespeichert.',
  },
  'en': {
    'loading': 'Loading status …',
    'retry': 'Try again',
    'sign_in': 'Sign in',
    'err.signed_out':
        'The session has ended or you are signed out. Please sign in again.',
    'err.upgrade':
        'The bridge software is too old for this page. The classic interface keeps working.',
    'err.unreachable':
        'The bridge does not answer. Check power and network; the page keeps trying.',
    'err.failed': 'The bridge refused the request ({code}).',
    'err.generic': 'That did not work ({code}).',
    'err.forbidden':
        'Permission is missing. The app access needs the level “manage”.',
    'classic': 'Classic interface',
    'updated': 'Saved values only – reloading …',
    'back': 'Back',
    'sys.details': 'System values',
    'sys.audio_stack': 'Audio stack',
    'sys.mqtt_connected': 'connected',
    'sys.mqtt_disconnected': 'not connected',
    'sys.storage_unknown': 'unknown',
    'settings.classic_hint':
        'This section is not in the new interface yet; it opens in the classic view.',
    'settings.here': 'In this interface',
    'settings.classic': 'Classic view',
    'diag.test.needs_manage':
        'The test sound needs this phone\'s management permission. Allow it above, then play it here.',
    'diag.classic':
        'Log, diagnostics file and the Lyrion connection check are in the classic diagnostics.',
    'pairing.available':
        'The list of paired phones is not available right now.',
    'pairing.rename_title': 'Rename phone',
    'cancel': 'Cancel',
    'devices.loading': 'Loading phones …',
    'name_too_long': 'The name can have 40 characters at most.',
    'yes': 'Yes',
    'target.open': 'Open playback target',
    'uptime.fmt': '{d} d {h} h {m} min',
    'unsaved': 'Unsaved changes.',
    'download_failed': 'Downloads are not supported here.',
    'reload': 'Reload',
    'open_classic': 'Open the classic page',
    'manage.title': 'Unlock management',
    'manage.text':
        'This app manages the bridge only with its own, separate permission. It is granted only after you enter the owner password, applies to this bridge and this phone only, and can be revoked here or in the web interface under “Security” at any time. The password is not stored; the widgets never get this permission.',
    'demo.nopassword': 'Disabled in demo mode: do not enter a real password',
    'demo.manage':
        'Demo: no password is asked. Management is only unlocked in the simulation.',
    'manage.password': 'Owner password',
    'manage.button': 'Allow management on this phone',
    'manage.working': 'Unlocking …',
    'manage.done': 'Management unlocked.',
    'manage.hint': 'This page needs this phone’s management permission.',
    'manage.err.bad_password': 'The password is wrong.',
    'manage.err.rate_limited':
        'Too many attempts. Please wait a moment and try again.',
    'manage.confirm':
        'Afterwards this phone may manage this bridge: settings, security, network, updates and backup. This lasts until you end it or the password is changed. Allow it?',
    'manage.err.too_many_tokens':
        'This bridge has reached its maximum number of management accesses (3). In the web interface under “Security” revoke an entry “Hi-Fi Bridge App …” you no longer need. A phone that is already allowed replaces its own access when you allow it again.',
    'manage.err.grantUnknown':
        'The bridge’s answer did not arrive or could not be used. The access may have been created anyway and then takes one of 3 places without this phone having it. In the web interface under “Security” check whether an entry “Hi-Fi Bridge App …” you do not know has been added, and revoke it. Then you can allow it again.',
    'manage.err.setup_incomplete': 'The bridge setup is not finished yet.',
    'manage.err.upgradeRequired':
        'This bridge’s software does not know management by app yet. Update it in the web interface; status, pairing and playback target keep working.',
    'manage.err.unreachable':
        'The bridge cannot be reached. The password was not sent.',
    'manage.err.timeout':
        'The bridge does not answer. The password was not sent.',
    'manage.err.identityChanged':
        'A different bridge answers at this address. The password was not sent.',
    'manage.err.certificateChanged':
        'The bridge’s certificate has changed. The password was not sent.',
    'manage.err.certificateInvalid':
        'The bridge’s certificate is not valid. The password was not sent.',
    'manage.err.proxyLogin':
        'Something in front of the bridge asks for a login. The password was not sent.',
    'manage.err.proxyLoginSent':
        'Something in front of the bridge rejected the request, password included, with a login demand. So the password was sent; the bridge probably did not receive the request. In the web interface under “Security” check whether a new entry “Hi-Fi Bridge App …” has appeared.',
    'manage.err.signedOut':
        'This phone is no longer signed in to the bridge. Please sign in again.',
    'manage.err.busy': 'A request is already running.',
    'manage.err.generic': 'Unlocking did not work ({code}).',
    'manage.active.title': 'Management on this phone',
    'manage.active.text':
        'This phone may manage this bridge. This applies here only; other phones and the widgets are not affected.',
    'manage.revoke': 'End management on this phone',
    'manage.revoke.confirm':
        'End management of this bridge on this phone? You can allow it again later with the password.',
    'manage.revoked': 'Management on this phone has ended.',
    'manage.revoke_unconfirmed':
        'The bridge did not confirm the revocation. Revoke the access in the web interface under “Security”.',
    'file.error.too_large': 'The file is too large.',
    'file.error.unreadable': 'The file could not be read.',
    'file.error.unwritable': 'The file could not be saved.',
    'file.error.unsupported': 'This device cannot choose or save files here.',
    'file.error.busy': 'A file choice is already open.',
    'file.error.not_text': 'The file is not a text file.',
    'file.error.no_connection':
        'The connection was interrupted. Check whether the bridge accepted the package before sending it again.',
    'file.upload.choose': 'Choose a package and upload',
    'file.upload.confirm':
        'Send “{name}” ({size}) to the bridge to be verified? Nothing is installed until you confirm.',
    'file.upload.progress': 'Sending … {percent} %',
    'file.import.choose': 'Choose a backup and restore',
    'file.import.too_large': 'The backup is too large (256 KB at most).',
    'file.import.signed_out':
        'The owner password was restored: every app access has ended. Please sign in again.',
    'file.saved': 'File saved.',
    'file.cancelled': 'Cancelled. Nothing was saved.',
    'diag.download.saved': 'The diagnostics file was saved.',
  },
};

extension LiveText on WebLook {
  /// Text of the live pages (own dictionary), `{var}` placeholders filled.
  String l(String key, [Map<String, Object> vars = const {}]) {
    var s = (_live[lang] ?? _live['en']!)[key] ?? key;
    vars.forEach((k, v) => s = s.replaceAll('{$k}', '$v'));
    return s;
  }
}

/// A failed action's reason (a code of the bridge or of the port, or already
/// a text) as the message the owner reads.
String reasonText(WebLook look, String code) => switch (code) {
  'adapter_refused' => look.t('error.pairing_adapter'),
  'request_gone' => look.t('error.pairing_request_gone'),
  'setup_incomplete' || 'not_configured' => look.t('refusal.not_configured'),
  'unreachable' => look.l('err.unreachable'),
  'signed_out' => look.l('err.signed_out'),
  'upgrade' => look.l('err.upgrade'),
  'scope' => look.l('err.forbidden'),
  'encoder_missing' => look.t('error.encoder_missing'),
  'unknown_device' || 'not_found' => look.t('flash.device_not_found'),
  _ when RegExp(r'^[a-z_0-9]+$').hasMatch(code) => look.l('err.generic', {
    'code': code,
  }),
  _ => code, // already a sentence
};

/// The reason a test sound was refused: "the player is playing something".
String refusalText(WebLook look, String code) {
  final key = 'refusal.$code';
  final text = look.t(key);
  if (text != key) return text;
  return RegExp(r'^[a-z_0-9]+$').hasMatch(code) ? reasonText(look, code) : code;
}

/// Everything before the first data: loading, signed out, too old, offline.
class LiveProblem extends StatelessWidget {
  const LiveProblem({super.key, required this.port, this.onSignIn});
  final StatusPort port;
  final VoidCallback? onSignIn;

  @override
  Widget build(BuildContext context) {
    final look = WebLook.of(context);
    final load = port.load;
    final loading = load == StatusLoad.loading;
    final text = switch (load) {
      StatusLoad.loading => look.l('loading'),
      StatusLoad.signedOut => look.l('err.signed_out'),
      StatusLoad.upgradeRequired => look.l('err.upgrade'),
      StatusLoad.offline => look.l('err.unreachable'),
      _ => look.l('err.failed', {'code': port.problem ?? '?'}),
    };
    return Semantics(
      liveRegion: true,
      container: true,
      child: WebCard(
        border: loading ? null : look.warn,
        children: [
          if (loading)
            const Padding(
              padding: EdgeInsets.only(bottom: .75 * rem),
              child: Align(
                alignment: Alignment.centerLeft,
                child: SizedBox(
                  width: 24,
                  height: 24,
                  child: CircularProgressIndicator(strokeWidth: 3),
                ),
              ),
            ),
          CssText(text, key: const ValueKey('live-problem-text')),
          if (!loading)
            Padding(
              padding: const EdgeInsets.only(top: rem),
              child: Align(
                alignment: AlignmentDirectional.centerStart,
                child: load == StatusLoad.signedOut && onSignIn != null
                    ? WebButton(
                        label: look.l('sign_in'),
                        kind: WebButtonKind.primary,
                        onTap: onSignIn,
                      )
                    : WebButton(
                        label: look.l('retry'),
                        onTap: () => port.refresh(),
                      ),
              ),
            ),
        ],
      ),
    );
  }
}

/// A page that has no data of its own yet (settings sections): why, and the way
/// on - sign in, retry, or the classic page of the same section.
class LiveProblemBox extends StatelessWidget {
  const LiveProblemBox({
    super.key,
    required this.code,
    required this.onRetry,
    this.onSignIn,
    this.classic,
  });
  final String code;
  final VoidCallback onRetry;
  final VoidCallback? onSignIn;
  final VoidCallback? classic;

  @override
  Widget build(BuildContext context) {
    final look = WebLook.of(context);
    final signedOut = code == 'signed_out' && onSignIn != null;
    return Semantics(
      liveRegion: true,
      container: true,
      child: WebCard(
        border: look.warn,
        children: [
          CssText(
            reasonText(look, code),
            key: const ValueKey('live-problem-text'),
          ),
          Padding(
            padding: const EdgeInsets.only(top: rem),
            child: Wrap(
              spacing: .6 * rem,
              runSpacing: .6 * rem,
              children: [
                if (signedOut)
                  WebButton(
                    label: look.l('sign_in'),
                    kind: WebButtonKind.primary,
                    onTap: onSignIn,
                  )
                else
                  WebButton(label: look.l('retry'), onTap: onRetry),
                if (classic != null && (code == 'upgrade' || code == 'scope'))
                  WebButton(label: look.l('open_classic'), onTap: classic),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

/// With data on screen but the bridge not answering: the last values stay,
/// the banner says so (web page: "live.offline").
class OfflineBanner extends StatelessWidget {
  const OfflineBanner({super.key, required this.port, this.onSignIn});
  final StatusPort port;

  /// Offered when the session is gone.
  final VoidCallback? onSignIn;

  @override
  Widget build(BuildContext context) {
    final look = WebLook.of(context);
    final text = switch (port.load) {
      StatusLoad.signedOut => look.l('err.signed_out'),
      StatusLoad.upgradeRequired => look.l('err.upgrade'),
      StatusLoad.failed => look.l('err.failed', {'code': port.problem ?? '?'}),
      _ => look.t('live.offline'),
    };
    return Semantics(
      liveRegion: true,
      container: true,
      child: Padding(
        padding: const EdgeInsets.only(bottom: rem),
        child: WebCard(
          border: look.warn,
          children: [
            CssText(text, key: const ValueKey('offline-banner')),
            if (port.load == StatusLoad.signedOut && onSignIn != null)
              Padding(
                padding: const EdgeInsets.only(top: rem),
                child: Align(
                  alignment: AlignmentDirectional.centerStart,
                  child: WebButton(
                    label: look.l('sign_in'),
                    kind: WebButtonKind.primary,
                    onTap: onSignIn,
                  ),
                ),
              ),
          ],
        ),
      ),
    );
  }
}

/// `pairing_confirm_card`: the number the phone shows, and the two answers.
class PairingConfirmCard extends StatelessWidget {
  const PairingConfirmCard({
    super.key,
    required this.request,
    required this.onAnswer,
  });
  final PairingRequest request;
  final ValueChanged<bool> onAnswer;

  @override
  Widget build(BuildContext context) {
    final look = WebLook.of(context);
    return Padding(
      padding: const EdgeInsets.only(bottom: rem),
      child: Semantics(
        liveRegion: true,
        scopesRoute: false,
        child: WebCard(
          key: const ValueKey('pairing-confirm'),
          title: look.t('pairing.confirm.title', {'device': request.name}),
          children: [
            Semantics(
              label: request.code.split('').join(' '),
              excludeSemantics: true,
              child: Padding(
                padding: const EdgeInsets.symmetric(vertical: .3 * rem),
                child: Text(
                  request.code,
                  key: const ValueKey('pairing-code'),
                  style: look.body
                      .copyWith(
                        fontSize: 2.8 * rem,
                        letterSpacing: .18 * 2.8 * rem,
                        height: 1.2,
                        fontWeight: FontWeight.w700,
                      )
                      .merge(look.tabular),
                ),
              ),
            ),
            CssText(
              look.t('pairing.confirm.help', {'seconds': request.remainingS}),
            ),
            const SizedBox(height: .75 * rem),
            Wrap(
              spacing: .6 * rem,
              runSpacing: .6 * rem,
              children: [
                WebButton(
                  label: look.t('pairing.confirm.allow'),
                  kind: WebButtonKind.primary,
                  onTap: () => onAnswer(true),
                ),
                WebButton(
                  label: look.t('pairing.confirm.deny'),
                  kind: WebButtonKind.danger,
                  onTap: () => onAnswer(false),
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}

/// The last refusal while pairing is open (`pairing.refused.*`).
class PairingRefusalCard extends StatelessWidget {
  const PairingRefusalCard({super.key, required this.why});
  final String why;

  @override
  Widget build(BuildContext context) {
    final look = WebLook.of(context);
    final key = 'pairing.refused.$why';
    final text = look.t(key);
    if (text == key) return const SizedBox.shrink();
    return Padding(
      padding: const EdgeInsets.only(bottom: rem),
      child: Semantics(
        liveRegion: true,
        child: WebCard(border: look.warn, children: [CssText(text)]),
      ),
    );
  }
}
