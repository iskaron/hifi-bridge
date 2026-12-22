/// The settings pages "Playback", "Bluetooth" and "Appearance" in the web UI's
/// form look (`.card` with labelled fields, `.check` toggles, selects). The same
/// fields, ranges, choices and texts as the classic forms; the bridge validates
/// (all-or-nothing) and the page shows its answer.
library;

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../target/target_api.dart';
import 'controls.dart';
import 'live_strings.dart';
import 'look.dart';
import 'settings_model.dart';
import 'shell.dart';
import 'status_page.dart';

enum FieldKind { toggle, number, text, area, choice, password }

class FieldSpec {
  const FieldSpec(
    this.key,
    this.kind, {
    this.help,
    this.choices = const [],
    this.min,
    this.max,
    this.step = 1,
    this.maxLength,
  });
  final String key;
  final FieldKind kind;
  final String? help;
  final List<String> choices;
  final int? min, max, step;
  final int? maxLength;
}

/// views.settings_*_get: the same fields in the same order, with their ranges.
const sectionFields = <String, List<List<FieldSpec>>>{
  'playback': [
    [
      FieldSpec('override_lms', FieldKind.toggle, help: 'help.override_lms'),
      FieldSpec(
        'pause_strategy',
        FieldKind.choice,
        choices: ['drop_restart', 'keepalive_silence'],
        help: 'help.pause_strategy',
      ),
      FieldSpec(
        'stream_format',
        FieldKind.choice,
        choices: ['wav', 'flac', 'mp3'],
        help: 'help.stream_format',
      ),
      FieldSpec(
        'icy_metadata',
        FieldKind.toggle,
        help: 'settings.playback.help',
      ),
      FieldSpec('icy_mp3', FieldKind.toggle, help: 'help.icy_mp3'),
      FieldSpec(
        'bridge_gain_db',
        FieldKind.number,
        help: 'help.bridge_gain_db',
        min: -12,
        max: 12,
      ),
      FieldSpec('audio_meter', FieldKind.toggle, help: 'help.audio_meter'),
    ],
  ],
  'bluetooth': [
    [
      FieldSpec(
        'device_name',
        FieldKind.text,
        help: 'help.device_name',
        maxLength: 32,
      ),
      FieldSpec(
        'pairing_seconds',
        FieldKind.number,
        min: 60,
        max: 1800,
        step: 30,
      ),
      FieldSpec(
        'pairing_mode',
        FieldKind.choice,
        choices: ['open', 'confirm'],
        help: 'help.pairing_mode',
      ),
    ],
  ],
  'mqtt': [
    [
      FieldSpec('mqtt_enabled', FieldKind.toggle),
      FieldSpec('mqtt_host', FieldKind.text),
      FieldSpec('mqtt_port', FieldKind.number, min: 1, max: 65535),
      FieldSpec('mqtt_username', FieldKind.text),
      FieldSpec('mqtt_password', FieldKind.password),
      FieldSpec('mqtt_tls', FieldKind.toggle),
      FieldSpec('mqtt_ca_pem', FieldKind.area, help: 'help.mqtt_ca_pem'),
      FieldSpec('mqtt_base_topic', FieldKind.text),
      FieldSpec('mqtt_discovery_prefix', FieldKind.text),
      FieldSpec(
        'mqtt_telemetry_s',
        FieldKind.number,
        min: 60,
        max: 3600,
        step: 60,
      ),
    ],
    [
      FieldSpec('mqtt_allow_pairing', FieldKind.toggle),
      FieldSpec('mqtt_allow_audio', FieldKind.toggle),
      FieldSpec('mqtt_allow_test', FieldKind.toggle),
      FieldSpec(
        'mqtt_allow_devices',
        FieldKind.toggle,
        help: 'help.mqtt_allow_devices',
      ),
      FieldSpec(
        'mqtt_expose_pairing_code',
        FieldKind.toggle,
        help: 'help.mqtt_expose_pairing_code',
      ),
    ],
  ],
  'access': [
    [
      FieldSpec('local_hostname', FieldKind.text, help: 'help.local_hostname'),
      FieldSpec('mdns_enabled', FieldKind.toggle),
      FieldSpec(
        'mdns_backend',
        FieldKind.choice,
        choices: ['auto', 'avahi', 'builtin'],
        help: 'help.mdns_backend',
      ),
      FieldSpec(
        'extra_hostnames',
        FieldKind.text,
        help: 'help.extra_hostnames',
      ),
    ],
    [
      FieldSpec(
        'tls_mode',
        FieldKind.choice,
        choices: ['local_ca', 'custom', 'proxy'],
        help: 'help.tls_mode',
      ),
      FieldSpec(
        'trusted_proxies',
        FieldKind.text,
        help: 'help.trusted_proxies',
      ),
      FieldSpec('https_only', FieldKind.toggle, help: 'help.https_only'),
    ],
  ],
  'logging': [
    [
      FieldSpec('syslog_enabled', FieldKind.toggle),
      FieldSpec('syslog_host', FieldKind.text),
      FieldSpec('syslog_port', FieldKind.number, min: 1, max: 65535),
      FieldSpec('syslog_ca_pem', FieldKind.area, help: 'help.syslog_ca_pem'),
    ],
  ],
  'appearance': [
    [
      FieldSpec('language', FieldKind.choice, choices: ['auto', 'de', 'en']),
      FieldSpec('theme', FieldKind.choice, choices: ['auto', 'light', 'dark']),
    ],
  ],
};

/// Card title and help of each form group (the classic page's forms); a
/// section without an entry has one card titled like the section.
const groupTitles = <String, List<(String, String?)>>{
  'mqtt': [
    ('settings.mqtt.connection', 'settings.mqtt.help'),
    ('settings.mqtt.controls', 'settings.mqtt.controls_help'),
  ],
  'access': [('access.names', null), ('access.tls', null)],
};

/// A refusal of a save as one sentence ("Field: reason").
String saveRefusalText(WebLook look, SaveResult r) {
  final code = r.code ?? '';
  if (code == 'encoder_missing') return look.t('error.encoder_missing');
  if (code == 'https_only_needs_https') {
    return look.t('error.https_only_needs_https');
  }
  if (code == 'cert_error') {
    final key = 'error.cert.${r.reason}';
    final text = look.t(key);
    return text == key ? look.t('error.cert.invalid') : text;
  }
  if (code == 'bad_field' && r.field != null) {
    final reasonKey = 'error.${r.reason}';
    final reason = look.t(reasonKey);
    return look.t('error.setting', {
      'field': look.t('field.${r.field}'),
      'reason': reason == reasonKey ? look.t('error.invalid') : reason,
    });
  }
  return reasonText(look, code);
}

class SettingsSectionView extends StatefulWidget {
  const SettingsSectionView({
    super.key,
    required this.section,
    required this.channel,
    required this.onFlash,
    required this.onBack,
    required this.onOpenClassic,
    this.onSignIn,
  });
  final String section;
  final JsonChannel channel;
  final ValueChanged<Flash> onFlash;
  final VoidCallback onBack;
  final ValueChanged<String> onOpenClassic;
  final VoidCallback? onSignIn;

  @override
  State<SettingsSectionView> createState() => _SettingsSectionViewState();
}

class _SettingsSectionViewState extends State<SettingsSectionView> {
  late SettingsModel _model = SettingsModel(widget.channel, widget.section)
    ..addListener(_changed);
  final _draft = <String, Object?>{};
  final _text = <String, TextEditingController>{};
  bool _saving = false;

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void didUpdateWidget(SettingsSectionView old) {
    super.didUpdateWidget(old);
    if (old.section != widget.section) {
      _model.dispose();
      _model = SettingsModel(widget.channel, widget.section)
        ..addListener(_changed);
      _draft.clear();
      _load();
    }
  }

  Future<void> _load() async {
    await _model.load();
    if (mounted) _reset();
  }

  void _changed() {
    if (mounted) setState(() {});
  }

  /// The draft is the bridge's saved values until the owner edits.
  void _reset() {
    final v = _model.values;
    if (v == null) return;
    _draft
      ..clear()
      ..addAll(v);
    for (final e in v.entries) {
      final c = _text[e.key];
      if (c != null) c.text = '${e.value}';
    }
    _text['mqtt_password']?.clear(); // never kept after a save
    setState(() {});
  }

  @override
  void dispose() {
    _model
      ..removeListener(_changed)
      ..dispose();
    for (final c in _text.values) {
      c.dispose();
    }
    super.dispose();
  }

  TextEditingController _controller(String key) => _text.putIfAbsent(
    key,
    () => TextEditingController(text: '${_model.values?[key] ?? ''}'),
  );

  Map<String, Object?> _changes(
    WebLook look,
    List<String> errors,
    int groupIndex,
  ) {
    final out = <String, Object?>{};
    final saved = _model.values!;
    for (final group in [sectionFields[widget.section]![groupIndex]]) {
      for (final f in group) {
        if (f.kind == FieldKind.password) {
          // write-only: only a typed value is sent; empty keeps the stored one
          final t = _controller(f.key).text;
          if (t.isNotEmpty) out[f.key] = t;
          continue;
        }
        if (!saved.containsKey(f.key)) continue;
        Object? v = _draft[f.key];
        if (f.kind == FieldKind.number) {
          v = int.tryParse(_controller(f.key).text.trim());
          if (v == null) {
            errors.add(
              look.t('error.setting', {
                'field': look.t('field.${f.key}'),
                'reason': look.t('error.invalid_int'),
              }),
            );
            continue;
          }
        } else if (f.kind == FieldKind.text || f.kind == FieldKind.area) {
          v = _controller(f.key).text;
        }
        if (v != saved[f.key]) out[f.key] = v;
      }
    }
    return out;
  }

  Future<void> _save(WebLook look, int groupIndex) async {
    final errors = <String>[];
    final changes = _changes(look, errors, groupIndex);
    if (errors.isNotEmpty) {
      widget.onFlash(Flash(errors.first, error: true));
      return;
    }
    if (changes.isEmpty) {
      widget.onFlash(Flash(look.t('flash.saved')));
      return;
    }
    setState(() => _saving = true);
    final r = await _model.save(changes);
    if (!mounted) return;
    setState(() => _saving = false);
    _text['mqtt_password']
        ?.clear(); // like the classic form: never kept, not even after a refusal
    if (r.ok) {
      _reset();
      widget.onFlash(Flash(look.t('flash.saved')));
    } else if (r.code == 'signed_out') {
      widget.onFlash(Flash(look.l('err.signed_out'), error: true));
    } else {
      widget.onFlash(Flash(saveRefusalText(look, r), error: true));
    }
  }

  @override
  Widget build(BuildContext context) {
    final look = WebLook.of(context);
    final head = Padding(
      padding: const EdgeInsets.only(bottom: rem),
      child: Semantics(
        header: true,
        child: CssText(
          look.t('settings.${widget.section}'),
          style: look.body.copyWith(
            fontSize: 1.7 * rem,
            fontWeight: FontWeight.w700,
          ),
        ),
      ),
    );
    final back = Padding(
      padding: const EdgeInsets.only(bottom: rem),
      child: Align(
        alignment: AlignmentDirectional.centerStart,
        child: TextLink(
          key: const ValueKey('settings-back'),
          label: '‹ ${look.t('nav.settings')}',
          onTap: widget.onBack,
        ),
      ),
    );
    final Widget body;
    if (_model.problem != null && !_model.loaded) {
      body = LiveProblemBox(
        code: _model.problem!,
        onRetry: _load,
        onSignIn: widget.onSignIn,
        classic: () => widget.onOpenClassic('/settings/${widget.section}'),
      );
    } else if (!_model.loaded) {
      body = WebHelp(look.l('loading'));
    } else {
      body = _form(look);
    }
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [back, head, body],
    );
  }

  Widget _form(WebLook look) {
    final saved = _model.values!;
    final groups = sectionFields[widget.section]!;
    final cards = <Widget>[];
    for (final (gi, group) in groups.indexed) {
      final fields = <Widget>[];
      if (gi == 0 && widget.section == 'playback' && _model.mp3Only) {
        fields.add(WebHelp(look.t('help.mp3_only')));
      }
      for (final f in group) {
        if (f.kind != FieldKind.password && !saved.containsKey(f.key)) continue;
        fields.add(
          Padding(
            padding: const EdgeInsets.only(top: .9 * rem),
            child: switch (f.kind) {
              FieldKind.toggle => _toggle(look, f),
              FieldKind.number ||
              FieldKind.text ||
              FieldKind.area ||
              FieldKind.password => _input(look, f),
              FieldKind.choice => _choice(look, f),
            },
          ),
        );
      }
      final titles = groupTitles[widget.section];
      final dirty = _dirty(group, saved);
      if (cards.isNotEmpty) cards.add(const SizedBox(height: rem));
      cards.add(
        WebCard(
          title: titles != null
              ? look.t(titles[gi].$1)
              : look.t('settings.${widget.section}'),
          children: [
            if (titles != null && titles[gi].$2 != null)
              WebHelp(look.t(titles[gi].$2!)),
            ...fields,
            const SizedBox(height: 1.1 * rem),
            Align(
              alignment: AlignmentDirectional.centerStart,
              child: WebButton(
                key: ValueKey(gi == 0 ? 'settings-save' : 'settings-save-$gi'),
                kind: WebButtonKind.primary,
                label: look.t('action.save'),
                onTap: _saving ? null : () => _save(look, gi),
              ),
            ),
            if (dirty) WebHelp(look.l('unsaved')),
          ],
        ),
      );
    }
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        if (widget.section == 'access') ...[
          _accessStatus(look),
          const SizedBox(height: rem),
        ],
        ...cards,
        if (widget.section == 'access') ...[
          const SizedBox(height: rem),
          _CustomCertCard(
            channel: widget.channel,
            onFlash: widget.onFlash,
            onSignIn: widget.onSignIn,
          ),
        ],
        if (widget.section == 'playback' && _model.meter != null) ...[
          const SizedBox(height: rem),
          _meterCard(look),
        ],
        if (widget.section == 'logging') ...[
          WebHelp(look.t('settings.logging.help')),
          if (_model.syslog != null) _syslogState(look),
        ],
      ],
    );
  }

  Widget _accessStatus(WebLook look) {
    final st = _model.status ?? const <String, dynamic>{};
    final rows = <(String, String)>[
      ('access.name', '${st['main_name'] ?? '–'}'),
      ('access.mdns', '${st['mdns_backend'] ?? 'off'}'),
      (
        'access.https',
        st['https_port'] != null
            ? look.t('access.on_port', {'port': '${st['https_port']}'})
            : look.t('access.off'),
      ),
      ('access.cert_until', '${st['cert_until'] ?? '–'}'),
      ('access.ca_fp', '${st['ca_sha256'] ?? '–'}'),
    ];
    return WebCard(
      title: look.t('access.status'),
      children: [
        for (final r in rows)
          Padding(
            padding: const EdgeInsets.only(bottom: .5 * rem),
            child: MergeSemantics(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  CssText(look.t(r.$1).toUpperCase(), style: look.label()),
                  CssText(
                    r.$2,
                    style: r.$1 == 'access.ca_fp'
                        ? look.body.copyWith(
                            fontFamily: 'monospace',
                            fontSize: .8 * rem,
                          )
                        : look.body,
                  ),
                ],
              ),
            ),
          ),
        if (st['error'] != null)
          CssText(
            look.t('access.error', {'error': '${st['error']}'}),
            style: look.body.copyWith(color: look.danger),
          ),
        const SizedBox(height: .4 * rem),
        Wrap(
          spacing: .6 * rem,
          runSpacing: .6 * rem,
          children: [
            WebButton(
              key: const ValueKey('access-trust'),
              label: look.t('access.trust_link'),
              onTap: () => widget.onOpenClassic('/trust'),
            ),
            if (st['can_renew'] == true)
              WebButton(
                key: const ValueKey('access-renew'),
                label: look.t('access.renew'),
                onTap: _renew,
              ),
          ],
        ),
      ],
    );
  }

  Future<void> _renew() async {
    final look = WebLook.of(context);
    final r = await _model.action('settings/access/renew');
    if (!mounted) return;
    widget.onFlash(
      r.ok
          ? Flash(look.t('flash.cert_renewed'))
          : Flash(saveRefusalText(look, r), error: true),
    );
    if (r.ok) await _model.load();
  }

  Widget _syslogState(WebLook look) {
    final st = _model.syslog!;
    final err = st['last_error'];
    return Padding(
      padding: const EdgeInsets.only(top: .75 * rem),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          CssText(
            look.t('syslog.state', {
              'sent': '${st['sent']}',
              'queued': '${st['queued']}',
              'dropped': '${st['dropped']}',
            }),
            key: const ValueKey('syslog-state'),
          ),
          if (err != null)
            CssText('$err', style: look.body.copyWith(color: look.danger)),
        ],
      ),
    );
  }

  bool _dirty(List<FieldSpec> group, Map<String, Object?> saved) {
    for (final f in group) {
      final c = _text[f.key];
      if (f.kind == FieldKind.password) {
        if (c != null && c.text.isNotEmpty) return true;
        continue;
      }
      if (!saved.containsKey(f.key)) continue;
      final now = c != null ? c.text : _draft[f.key];
      if ('$now' != '${saved[f.key]}') return true;
    }
    return false;
  }

  Widget _toggle(WebLook look, FieldSpec f) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: [
      Align(
        alignment: AlignmentDirectional.centerStart,
        child: WebButton(
          key: ValueKey('field-${f.key}'),
          label: look.t('field.${f.key}'),
          pressed: _draft[f.key] == true,
          onTap: () => setState(() => _draft[f.key] = _draft[f.key] != true),
        ),
      ),
      if (f.help != null) WebHelp(look.t(f.help!)),
    ],
  );

  Widget _input(WebLook look, FieldSpec f) {
    final number = f.kind == FieldKind.number;
    final secret = f.kind == FieldKind.password;
    final hint = secret && _model.passwordSet
        ? look.t('settings.mqtt.password_keep')
        : number && f.min != null
        ? '${f.min} – ${f.max}${f.step != 1 ? ' (${f.step})' : ''}'
        : null;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        CssText(look.t('field.${f.key}'), style: look.body),
        const SizedBox(height: .3 * rem),
        Semantics(
          label: look.t('field.${f.key}'),
          child: TextField(
            key: ValueKey('field-${f.key}'),
            controller: _controller(f.key),
            obscureText: secret,
            enableSuggestions: !secret,
            autocorrect: !secret,
            maxLength: f.maxLength,
            minLines: f.kind == FieldKind.area ? 4 : 1,
            maxLines: f.kind == FieldKind.area ? 8 : 1,
            keyboardType: f.kind == FieldKind.area
                ? TextInputType.multiline
                : number
                ? const TextInputType.numberWithOptions(signed: true)
                : TextInputType.text,
            inputFormatters: number
                ? [FilteringTextInputFormatter.allow(RegExp(r'^-?\d*'))]
                : null,
            style: look.body,
            onChanged: (_) => setState(() {}),
            decoration: InputDecoration(
              isDense: true,
              counterText: '',
              helperText: hint,
              filled: true,
              fillColor: look.raised,
              enabledBorder: OutlineInputBorder(
                borderRadius: BorderRadius.circular(8),
                borderSide: BorderSide(color: look.line),
              ),
              focusedBorder: OutlineInputBorder(
                borderRadius: BorderRadius.circular(8),
                borderSide: BorderSide(color: look.accent, width: 2),
              ),
            ),
          ),
        ),
        if (f.help != null) WebHelp(look.t(f.help!)),
      ],
    );
  }

  Widget _choice(WebLook look, FieldSpec f) {
    final label = look.t('field.${f.key}');
    final current = _draft[f.key];
    final options = [
      for (final c in f.choices)
        if (!(f.key == 'stream_format' &&
            c == 'mp3' &&
            !_model.mp3Encoder &&
            current != 'mp3'))
          c,
    ];
    return Semantics(
      container: true,
      label: label,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          CssText(label, style: look.body),
          const SizedBox(height: .3 * rem),
          for (final c in options)
            Padding(
              padding: const EdgeInsets.only(bottom: .35 * rem),
              child: WebRadio(
                key: ValueKey('choice-${f.key}-$c'),
                label: look.t('choice.${f.key}.$c'),
                selected: current == c,
                onTap: () => setState(() => _draft[f.key] = c),
              ),
            ),
          if (f.help != null) WebHelp(look.t(f.help!)),
        ],
      ),
    );
  }

  Widget _meterCard(WebLook look) {
    final m = _model.meter!;
    String db(Object? v) => v == null ? '–' : '$v dBFS';
    final rows = (m['seconds'] ?? 0) == 0
        ? null
        : [
            ('meter.peak', db(m['peak_dbfs'])),
            ('meter.rms', db(m['rms_dbfs'])),
            ('meter.clipped', '${m['clipped_samples']}'),
            ('meter.out_peak', db(m['output_peak_dbfs'])),
            ('meter.gain', '${m['applied_gain_db']} dB'),
          ];
    return WebCard(
      title: look.t('meter.title'),
      children: [
        if (rows == null)
          CssText(look.t('meter.none'), style: look.body)
        else
          for (final r in rows)
            Padding(
              padding: const EdgeInsets.only(bottom: .4 * rem),
              child: Row(
                mainAxisAlignment: MainAxisAlignment.spaceBetween,
                children: [
                  Flexible(child: CssText(look.t(r.$1), style: look.help)),
                  CssText(r.$2, style: look.body.merge(look.tabular)),
                ],
              ),
            ),
        const SizedBox(height: .4 * rem),
        Align(
          alignment: AlignmentDirectional.centerStart,
          child: WebButton(
            key: const ValueKey('meter-reload'),
            small: true,
            label: look.l('reload'),
            onTap: _model.load,
          ),
        ),
      ],
    );
  }
}

/// One radio-style option (`<select>` of the classic form, spread out so every
/// choice is visible and reachable by touch and keyboard).
class WebRadio extends StatelessWidget {
  const WebRadio({
    super.key,
    required this.label,
    required this.selected,
    required this.onTap,
    this.subtitle,
  });
  final String label;

  /// A second, muted line under [label].
  final String? subtitle;
  final bool selected;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final look = WebLook.of(context);
    return Semantics(
      inMutuallyExclusiveGroup: true,
      checked: selected,
      child: Pressable(
        onTap: onTap,
        selected: selected,
        builder: (context, hover, focus) => FocusOutline(
          show: focus,
          child: Container(
            constraints: const BoxConstraints(minHeight: 44),
            padding: const EdgeInsets.symmetric(
              horizontal: rem,
              vertical: .5 * rem,
            ),
            decoration: BoxDecoration(
              color: selected ? look.accentSoft : look.raised,
              border: Border.all(
                color: selected || hover ? look.accent : look.line,
              ),
              borderRadius: BorderRadius.circular(10),
            ),
            child: Row(
              children: [
                Icon(
                  selected
                      ? Icons.radio_button_checked
                      : Icons.radio_button_unchecked,
                  size: 20,
                  color: selected ? look.accent : look.muted,
                ),
                const SizedBox(width: .7 * rem),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      CssText(label, style: look.body),
                      if (subtitle != null)
                        CssText(subtitle!, style: look.help),
                    ],
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

/// "Install your own certificate": the certificate and its private key go TO
/// the bridge and nowhere else; both fields are emptied once it is installed.
class _CustomCertCard extends StatefulWidget {
  const _CustomCertCard({
    required this.channel,
    required this.onFlash,
    this.onSignIn,
  });
  final JsonChannel channel;
  final ValueChanged<Flash> onFlash;
  final VoidCallback? onSignIn;

  @override
  State<_CustomCertCard> createState() => _CustomCertCardState();
}

class _CustomCertCardState extends State<_CustomCertCard> {
  final _cert = TextEditingController(), _key = TextEditingController();
  bool _busy = false;

  @override
  void dispose() {
    _cert.dispose();
    _key.dispose();
    super.dispose();
  }

  Future<void> _install(WebLook look) async {
    setState(() => _busy = true);
    final model = SettingsModel(widget.channel, 'access');
    final r = await model.action('settings/access/custom', {
      'cert': _cert.text,
      'key': _key.text,
    });
    model.dispose();
    if (!mounted) return;
    setState(() => _busy = false);
    if (r.ok) {
      _cert.clear();
      _key.clear(); // the key stays in the page only until the bridge accepted it
      widget.onFlash(Flash(look.t('flash.cert_installed')));
    } else if (r.code == 'signed_out') {
      widget.onFlash(Flash(look.l('err.signed_out'), error: true));
    } else {
      widget.onFlash(Flash(saveRefusalText(look, r), error: true));
    }
  }

  Widget _area(
    WebLook look,
    String field,
    TextEditingController c,
    String key,
    String? help,
  ) => Padding(
    padding: const EdgeInsets.only(top: .9 * rem),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        CssText(look.t(field), style: look.body),
        const SizedBox(height: .3 * rem),
        Semantics(
          label: look.t(field),
          child: TextField(
            key: ValueKey(key),
            controller: c,
            minLines: 4,
            maxLines: 8,
            style: look.body,
            autocorrect: false,
            enableSuggestions: false,
            decoration: InputDecoration(
              isDense: true,
              filled: true,
              fillColor: look.raised,
              enabledBorder: OutlineInputBorder(
                borderRadius: BorderRadius.circular(8),
                borderSide: BorderSide(color: look.line),
              ),
              focusedBorder: OutlineInputBorder(
                borderRadius: BorderRadius.circular(8),
                borderSide: BorderSide(color: look.accent, width: 2),
              ),
            ),
          ),
        ),
        if (help != null) WebHelp(look.t(help)),
      ],
    ),
  );

  @override
  Widget build(BuildContext context) {
    final look = WebLook.of(context);
    return WebCard(
      title: look.t('access.custom'),
      children: [
        WebHelp(look.t('access.custom_help')),
        _area(
          look,
          'field.custom_cert_pem',
          _cert,
          'field-custom_cert_pem',
          null,
        ),
        _area(
          look,
          'field.custom_key_pem',
          _key,
          'field-custom_key_pem',
          'help.custom_key_pem',
        ),
        const SizedBox(height: 1.1 * rem),
        Align(
          alignment: AlignmentDirectional.centerStart,
          child: WebButton(
            key: const ValueKey('access-install'),
            kind: WebButtonKind.primary,
            label: look.t('access.custom_install'),
            onTap: _busy ? null : () => _install(look),
          ),
        ),
      ],
    );
  }
}
