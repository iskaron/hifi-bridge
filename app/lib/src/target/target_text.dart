/// Platform-free text rules of the "Playback target" pages (the shared Flutter
/// configuration of Android app and web build, docs/FLUTTER_MIGRATION.md): the
/// saved target's name and label, when to ask for a new choice, the "saved"
/// message. The pages themselves are in status_page/target_view.dart, in the
/// look of the other settings pages.
library;

import 'target_api.dart';
import 'target_l10n.dart';

/// The saved target's name, shown once.
String targetText(T t, System s, TargetOverview o) {
  if (s == System.dlna) {
    if (!o.dlnaSaved) return t('none_saved');
    return o.dlnaLabel ?? t('no_name');
  }
  if (!o.lyrionSaved) return t('none_saved');
  return o.lyrionLabel ?? t('no_name');
}

/// The label above the name: "Saved target" while no list of the Lyrion
/// server confirms the name (never a live statement from saved data).
String targetLabel(T t, System s, TargetOverview o) =>
    s == System.lyrion && o.lyrionNameUnconfirmed
    ? t('saved_target')
    : t('target');

/// The saved Lyrion target no longer clearly matches the server's list.
bool needsReselect(System s, TargetOverview o) =>
    s == System.lyrion &&
    o.lyrionSaved &&
    const {
      SavedState.changed,
      SavedState.ambiguous,
      SavedState.missing,
    }.contains(o.lyrionState);

String savedMessage(T t, System s, TargetOverview o) =>
    o.active == s ? t('saved') : t('saved.inactive.${s.name}');
