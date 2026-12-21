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
