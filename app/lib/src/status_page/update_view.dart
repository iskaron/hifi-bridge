/// "Software update" and "Backup and restore". Each action is the classic
/// page's own (bridge `api_update.py` → the same `OtaManager` methods) and asks
/// the same question first. Not here, by design: the bundle upload and the
/// backup import (large streamed forms; an import may replace the owner
/// password) - both stay on the classic pages, linked from here.
library;

import 'dart:async';

import 'package:flutter/material.dart';

import '../target/target_api.dart';
import 'controls.dart';
import '../target/manage_api.dart';
import 'details_model.dart';
import 'download.dart';
import 'files.dart';
import 'form_widgets.dart';
import 'live_strings.dart';
import 'look.dart';
import 'shell.dart';
import 'status_page.dart';

String _size(num? n) {
  final v = (n ?? 0).toInt();
  return v >= 1 << 20
      ? '${(v / (1 << 20)).toStringAsFixed(1)} MB'
      : '${v < 1024 ? 1 : (v / 1024).round()} KB';
}

String _when(Object? ts) {
  if (ts is! num || ts == 0) return '–';
  final d = DateTime.fromMillisecondsSinceEpoch((ts * 1000).round());
  String two(int n) => n.toString().padLeft(2, '0');
  return '${d.year}-${two(d.month)}-${two(d.day)} ${two(d.hour)}:${two(d.minute)}';
}

/// The text of a refused action: `upd.error.<code>` (+ detail) as classic.
String updateProblem(
  WebLook look,
  String code,
  Map<String, dynamic>? e, {
  String prefix = 'upd.error.',
}) {
  if (code == 'unmanaged') return look.t('upd.unmanaged');
  final reason = '${e?['reason'] ?? code}';
  final detail = '${e?['detail'] ?? ''}';
  if (code == 'update_error' || code == 'backup_error') {
    final key = '$prefix$reason';
    final text = look.t(key) == key
        ? look.t('${prefix}generic', {'code': reason})
        : look.t(key);
    return detail.isEmpty ? text : '$text ($detail)';
  }
  return reasonText(look, code);
}

class UpdateView extends StatefulWidget {
  const UpdateView({
    super.key,
    required this.channel,
    required this.onFlash,
    required this.onBack,
    required this.onOpenClassic,
    this.pollEvery = const Duration(seconds: 2),
  });
  final JsonChannel channel;
  final ValueChanged<Flash> onFlash;
  final VoidCallback onBack;
  final ValueChanged<String> onOpenClassic;
  final Duration pollEvery;

  @override
  State<UpdateView> createState() => _UpdateViewState();
}

class _UpdateViewState extends State<UpdateView> {
  late final _model = DetailsModel(widget.channel, 'update/status')..load();
  Timer? _timer;
  bool _busy = false;
  static const _active = {
    'downloading',
    'uploading',
    'verifying',
    'installing',
    'rebooting',
    'confirming',
  };

  @override
  void initState() {
    super.initState();
    _timer = Timer.periodic(widget.pollEvery, (_) {
      if (!_busy && _active.contains(_model.data?['phase'])) _model.load();
    });
  }

  @override
  void dispose() {
    _timer?.cancel();
    _model.dispose();
    super.dispose();
  }

  Future<void> _do(
    String path, {
    String? ask,
    Map<String, Object> askVars = const {},
    String? done,
  }) async {
    final look = WebLook.of(context);
    if (ask != null && !await askConfirm(context, look.t(ask, askVars))) return;
    setState(() => _busy = true);
    final r = await _model.post(path);
    if (!mounted) return;
    setState(() => _busy = false);
    if (r.body != null) {
      final s = r.body!['status'];
      widget.onFlash(
        Flash(
          s != null
              ? look.t('upd.check.$s', {
                  'version': '${r.body!['version'] ?? '–'}',
                  'current': '${_model.data?['version'] ?? ''}',
                })
              : look.t(done ?? 'upd.dismiss'),
        ),
      );
    } else {
      widget.onFlash(
        Flash(
          updateProblem(look, r.problem ?? 'bad_response', r.error),
          error: true,
        ),
      );
    }
    await _model.load();
  }

  @override
  Widget build(BuildContext context) {
    final look = WebLook.of(context);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        PageHead(title: look.t('upd.title'), onBack: widget.onBack),
        ListenableBuilder(
          listenable: _model,
          builder: (context, _) {
            final d = _model.data;
            if (d == null) {
              return CssText(
                _model.problem == null
                    ? look.l('loading')
                    : reasonText(look, _model.problem!),
                style: look.help,
              );
            }
            if (d['managed'] != true) {
              return WebCard(
                title: look.t('upd.software'),
                children: [
                  FactRow(look.t('upd.version'), '${d['version']}'),
                  CssText(look.t('upd.unmanaged'), style: look.help),
                ],
              );
            }
            final phase = '${d['phase']}';
            final idle = phase == 'idle' || phase == 'staged';
            return Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                if (d['bootenv_reset'] == true) ...[
                  WebCard(
                    title: look.t('upd.bootenv.title'),
                    children: [
                      CssText(
                        look.t('upd.bootenv.text', {
                          'version': '${d['version']}',
                        }),
                      ),
                    ],
                  ),
                  const SizedBox(height: rem),
                ],
                _statusCard(look, d, phase),
                const SizedBox(height: rem),
                _software(look, d),
                const SizedBox(height: rem),
                _check(look, d, phase),
                if (idle) ...[
                  const SizedBox(height: rem),
                  _uploadCard(look),
                  ..._rollback(look, d),
                ],
              ],
            );
          },
        ),
      ],
    );
  }

  Widget _statusCard(WebLook look, Map<String, dynamic> d, String phase) {
    final r = d['result'] as Map?;
    final e = d['error'] as Map?;
    final st = d['staged'] as Map?;
    final pr = (d['progress'] as Map?) ?? const {};
    final total = (pr['total'] as num?) ?? 0;
    final pct = total > 0
        ? (phase == 'installing'
              ? (pr['done'] as num).toInt()
              : (100 * (pr['done'] as num) / total).toInt())
        : 0;
    return WebCard(
      title: look.t('upd.status'),
      children: [
        Semantics(
          liveRegion: true,
          child: CssText(
            look.t('upd.phase.$phase'),
            style: look.body.copyWith(fontWeight: FontWeight.w700),
          ),
        ),
        if (const {'downloading', 'uploading', 'installing'}.contains(phase) &&
            total > 0) ...[
          const SizedBox(height: .5 * rem),
          Semantics(
            label: look.t('upd.progress'),
            value: '$pct %',
            child: LinearProgressIndicator(
              key: const ValueKey('upd-progress'),
              value: pct / 100,
            ),
          ),
          CssText(
            '$pct %${(pr['message'] ?? '').toString().isEmpty ? '' : ' · ${pr['message']}'}',
            style: look.help,
          ),
        ],
        if (r != null) ...[
          const SizedBox(height: .6 * rem),
          CssText(
            '${look.t('upd.result.${r['kind']}', {'from': '${r['from_version'] ?? '–'}', 'to': '${r['to_version'] ?? '–'}'})}'
            '${r['reason'] != null ? ' ${look.t('upd.reason.${r['reason']}')}' : ''}',
          ),
        ],
        if (e != null)
          Padding(
            padding: const EdgeInsets.only(top: .6 * rem),
            child: Semantics(
              liveRegion: true,
              child: CssText(
                updateProblem(look, 'update_error', {
                  'reason': e['code'],
                  'detail': e['detail'],
                }),
                style: look.body.copyWith(color: look.danger),
              ),
            ),
          ),
        if (d['restored'] is Map)
          CssText(
            look.t('upd.restored', {
              'version': '${(d['restored'] as Map)['version']}',
            }),
          ),
        if (phase == 'staged' && st != null) ...[
          const SizedBox(height: .6 * rem),
          CssText(
            look.t('upd.staged', {
              'version': '${st['version']}',
              'name': '${st['name'] ?? '–'}',
              'size': _size(st['size'] as num?),
            }),
          ),
          CssText(look.t('upd.staged.verified'), style: look.help),
        ],
        if (phase == 'installed' || phase == 'switching')
          Padding(
            padding: const EdgeInsets.only(top: .6 * rem),
            child: CssText(
              look.t('upd.reboot_needed.$phase', {
                'version': '${d['installing_to'] ?? '–'}',
              }),
              style: look.body.copyWith(fontWeight: FontWeight.w700),
            ),
          ),
        const SizedBox(height: .8 * rem),
        Wrap(
          spacing: .6 * rem,
          runSpacing: .5 * rem,
          children: [
            if (e != null || r != null)
              WebButton(
                key: const ValueKey('upd-dismiss'),
                label: look.t('upd.dismiss'),
                onTap: _busy ? null : () => _do('update/dismiss'),
              ),
            if (phase == 'staged' && st != null) ...[
              WebButton(
                key: const ValueKey('upd-install'),
                kind: WebButtonKind.primary,
                label: look.t('upd.install', {'version': '${st['version']}'}),
                onTap: _busy
                    ? null
                    : () => _do(
                        'update/install',
                        ask: 'upd.install.confirm',
                        askVars: {'version': '${st['version']}'},
                        done: 'upd.install.started',
                      ),
              ),
              WebButton(
                key: const ValueKey('upd-discard'),
                label: look.t('upd.discard'),
                onTap: _busy
                    ? null
                    : () => _do('update/discard', done: 'upd.discarded'),
              ),
            ],
            if (phase == 'installed' || phase == 'switching')
              WebButton(
                key: const ValueKey('upd-reboot'),
                kind: WebButtonKind.primary,
                label: look.t('upd.reboot'),
                onTap: _busy
                    ? null
                    : () => _do(
                        'update/reboot',
                        ask: 'upd.reboot.confirm',
                        done: 'upd.reboot.started',
                      ),
              ),
            if (phase == 'installed')
              WebButton(
                key: const ValueKey('upd-cancel'),
                label: look.t('upd.cancel'),
                onTap: _busy
                    ? null
                    : () => _do('update/cancel', done: 'upd.cancelled'),
              ),
            if (phase == 'downloading')
              WebButton(
                key: const ValueKey('upd-cancel-download'),
                label: look.t('upd.cancel_download'),
                onTap: _busy
                    ? null
                    : () => _do(
                        'update/cancel-download',
                        done: 'upd.download.cancelled',
                      ),
              ),
          ],
        ),
      ],
    );
  }

  Widget _software(WebLook look, Map<String, dynamic> d) {
    final slots = (d['slots'] as Map?) ?? const {};
    final tr = (d['trust'] as Map?) ?? const {};
    final mode = '${tr['mode'] ?? 'none'}';
    return WebCard(
      title: look.t('upd.software'),
      children: [
        FactRow(look.t('upd.version'), '${d['version']}'),
        if (slots['available'] == true)
          for (final s in (slots['list'] as List? ?? const []).whereType<Map>())
            FactRow(
              look.t('upd.slot.name', {'slot': '${s['bootname']}'}),
              [
                '${s['version'] ?? look.t('upd.slot.empty')} · ${look.t('upd.slot.${s['boot_status'] == 'good' || s['boot_status'] == 'bad' ? s['boot_status'] : 'unknown'}')}',
                if (s['booted'] == true) look.t('upd.slot.running'),
                if (s['primary'] == true) look.t('upd.slot.next'),
              ].join(' · '),
            )
        else
          FactRow(look.t('upd.slots'), look.t('upd.rauc_unavailable')),
        if (slots['busy'] == true)
          FactRow(look.t('upd.slots'), look.t('upd.rauc_busy')),
        FactRow(look.t('upd.trust'), look.t('upd.trust.$mode')),
        FactRow(
          look.t('upd.source'),
          tr['source'] != null ? '${tr['source']}' : look.t('upd.source.none'),
        ),
        for (final c
            in (tr['certificates'] as List? ?? const []).whereType<Map>())
          FactRow(
            look.t('upd.cert.${c['role']}'),
            '${c['subject']}  ${c['sha256']}',
          ),
        if (mode == 'own' || mode == 'official-and-own')
          CssText(look.t('upd.trust.note'), style: look.help),
      ],
    );
  }

  Widget _check(WebLook look, Map<String, dynamic> d, String phase) {
    if (d['check_available'] != true) {
      return WebCard(
        title: look.t('upd.check'),
        children: [
          CssText(
            look.t(
              (d['trust'] as Map?)?['mode'] == 'own'
                  ? 'upd.check.own_only'
                  : 'upd.check.unavailable',
            ),
            style: look.help,
          ),
        ],
      );
    }
    final c = d['check'] as Map?;
    final lt = (c?['latest'] as Map?) ?? const {};
    final busy = const {
      'downloading',
      'uploading',
      'verifying',
      'installing',
      'rebooting',
      'confirming',
    }.contains(phase);
    return WebCard(
      title: look.t('upd.check'),
      children: [
        CssText(look.t('upd.check.help'), style: look.help),
        if (c != null) ...[
          const SizedBox(height: .5 * rem),
          CssText(
            look.t('upd.check.${c['status']}', {
              'version': '${lt['version'] ?? '–'}',
              'current': '${d['version']}',
            }),
          ),
          CssText(
            look.t('upd.check.at', {'time': _when(c['checked_at'])}),
            style: look.help,
          ),
        ],
        const SizedBox(height: .8 * rem),
        Wrap(
          spacing: .6 * rem,
          runSpacing: .5 * rem,
          children: [
            if (!busy)
              WebButton(
                key: const ValueKey('upd-check'),
                label: look.t('upd.check.now'),
                onTap: _busy ? null : () => _do('update/check'),
              ),
            if (c?['status'] == 'update_available' && phase == 'idle')
              WebButton(
                key: const ValueKey('upd-download'),
                kind: WebButtonKind.primary,
                label: look.t(
                  d['download_paused'] == true ? 'upd.resume' : 'upd.download',
                  {
                    'version': '${lt['version']}',
                    'size': _size(lt['size'] as num?),
                  },
                ),
                onTap: _busy
                    ? null
                    : () =>
                          _do('update/download', done: 'upd.download.started'),
              ),
          ],
        ),
      ],
    );
  }

  /// The owner app with the management right and a file picker uploads itself; the web build (and anything else) keeps the classic page.
  bool get _canUpload {
    final c = widget.channel;
    return c is UploadChannel && c.canManage && filePlatform != null;
  }

  int? _sent;
  int _total = 0;

  Future<void> _upload(WebLook look) async {
    final files = filePlatform;
    if (files == null || _busy) return;
    PickedFile? file;
    try {
      file = await files.pick(maxBytes: 1 << 30);
    } on FileProblem catch (e) {
      widget.onFlash(Flash(look.l('file.error.${e.code}'), error: true));
      return;
    }
    if (file == null || !mounted) {
      if (file != null) await files.discard(file);
      return;
    }
    final picked = file;
    try {
      if (!await askConfirm(
        context,
        look.l('file.upload.confirm', {
          'name': picked.name,
          'size': _size(picked.size),
        }),
      )) {
        return;
      }
      if (!mounted) return;
      setState(() {
        _busy = true;
        _sent = 0;
        _total = picked.size;
      });
      final r = await _model.upload(
        'update/upload',
        files.open(picked),
        picked.size,
        fileName: picked.name,
        onProgress: (n) {
          if (mounted) setState(() => _sent = n);
        },
      );
      if (!mounted) return;
      setState(() {
        _busy = false;
        _sent = null;
      });
      widget.onFlash(
        r.body != null
            ? Flash(
                look.t('upd.uploaded', {
                  'version': '${r.body!['version'] ?? '–'}',
                }),
              )
            : Flash(
                r.problem == 'no_connection'
                    ? look.l('file.error.no_connection')
                    : updateProblem(look, r.problem ?? 'bad_response', r.error),
                error: true,
              ),
      );
      await _model.load();
    } finally {
      await files.discard(picked); // the private copy never outlives the action
    }
  }

  Widget _uploadCard(WebLook look) => WebCard(
    title: look.t('upd.upload'),
    children: [
      CssText(
        look.t('upd.upload.help', {'size': _size(1 << 30)}),
        style: look.help,
      ),
      const SizedBox(height: .6 * rem),
      if (_sent != null) ...[
        LinearProgressIndicator(
          key: const ValueKey('upd-upload-progress'),
          value: _total == 0 ? null : (_sent! / _total).clamp(0, 1).toDouble(),
        ),
        WebHelp(
          look.l('file.upload.progress', {
            'percent': _total == 0 ? 0 : (_sent! * 100 ~/ _total),
          }),
        ),
      ] else if (_canUpload)
        Align(
          alignment: AlignmentDirectional.centerStart,
          child: WebButton(
            key: const ValueKey('upd-upload'),
            label: look.l('file.upload.choose'),
            onTap: _busy ? null : () => _upload(look),
          ),
        )
      else if (!look.native) ...[
        Align(
          alignment: AlignmentDirectional.centerStart,
          child: WebButton(
            key: const ValueKey('upd-upload-classic'),
            label: look.t('upd.upload.button'),
            onTap: () => widget.onOpenClassic('/settings/update'),
          ),
        ),
        WebHelp(look.l('settings.classic')),
      ],
    ],
  );

  List<Widget> _rollback(WebLook look, Map<String, dynamic> d) {
    final o = d['other_slot'] as Map?;
    if (o == null) return const [];
    return [
      const SizedBox(height: rem),
      WebCard(
        title: look.t('upd.rollback'),
        children: [
          if (d['can_rollback'] == true) ...[
            CssText(
              look.t('upd.rollback.text', {
                'version': '${o['version']}',
                'slot': '${o['bootname']}',
              }),
            ),
            const SizedBox(height: .6 * rem),
            Align(
              alignment: AlignmentDirectional.centerStart,
              child: WebButton(
                key: const ValueKey('upd-rollback'),
                kind: WebButtonKind.danger,
                label: look.t('upd.rollback.button'),
                onTap: _busy
                    ? null
                    : () => _do(
                        'update/rollback',
                        ask: 'upd.rollback.confirm',
                        askVars: {'version': '${o['version']}'},
                        done: 'upd.rollback.selected',
                      ),
              ),
            ),
          ] else
            CssText(look.t('upd.rollback.none'), style: look.help),
        ],
      ),
    ];
  }
}

class BackupView extends StatefulWidget {
  const BackupView({
    super.key,
    required this.channel,
    required this.onFlash,
    required this.onBack,
    required this.onOpenClassic,
  });
  final JsonChannel channel;
  final ValueChanged<Flash> onFlash;
  final VoidCallback onBack;
  final ValueChanged<String> onOpenClassic;

  @override
  State<BackupView> createState() => _BackupViewState();
}

class _BackupViewState extends State<BackupView> {
  late final _model = DetailsModel(widget.channel, 'update/status')..load();
  final _phrase = TextEditingController(), _confirm = TextEditingController();
  final _importPhrase = TextEditingController();
  bool _secrets = false, _busy = false;

  /// The owner app with the management right and a file picker restores a backup itself; the web build keeps the classic page.
  bool get _canImport {
    final c = widget.channel;
    return c is UploadChannel && c.canManage && filePlatform != null;
  }

  static const _maxBackup = 256 * 1024;

  Future<void> _import(WebLook look) async {
    final files = filePlatform;
    if (files == null || _busy) return;
    PickedFile? file;
    try {
      file = await files.pick(
        maxBytes: _maxBackup,
        types: const [
          'application/json',
          'text/plain',
          'application/octet-stream',
        ],
      );
    } on FileProblem catch (e) {
      widget.onFlash(
        Flash(
          e.code == 'too_large'
              ? look.l('file.import.too_large')
              : look.l('file.error.${e.code}'),
          error: true,
        ),
      );
      return;
    }
    if (file == null) return;
    String text;
    try {
      text = await files.readText(file);
    } on FormatException {
      widget.onFlash(Flash(look.l('file.error.not_text'), error: true));
      return;
    } on Object {
      widget.onFlash(Flash(look.l('file.error.unreadable'), error: true));
      return;
    } finally {
      await files.discard(file); // the private copy is only needed to read it
    }
    if (!mounted) return;
    if (!await askConfirm(context, look.t('bak.import.confirm'))) return;
    if (!mounted) return;
    setState(() => _busy = true);
    final phrase = _importPhrase.text;
    final r = await _model.post('backup/import', {
      'content': text,
      if (phrase.isNotEmpty) 'passphrase': phrase,
    });
    _importPhrase.clear();
    if (!mounted) return;
    setState(() => _busy = false);
    final b = r.body;
    if (b == null) {
      widget.onFlash(
        Flash(
          r.problem == 'bad_body'
              ? look.l('file.import.too_large')
              : updateProblem(
                  look,
                  r.problem ?? 'bad_response',
                  r.error,
                  prefix: 'bak.error.',
                ),
          error: true,
        ),
      );
      return;
    }
    final skipped = b['skipped'] is List ? (b['skipped'] as List) : const [];
    final secrets = b['secrets'] is List ? (b['secrets'] as List) : const [];
    var msg = look.t('bak.restored', {'n': '${b['changed'] ?? 0}'});
    if (skipped.isNotEmpty) {
      msg += ' ${look.t('bak.skipped', {'keys': skipped.join(', ')})}';
    }
    msg +=
        ' ${look.t(secrets.isNotEmpty ? 'bak.secrets_restored' : 'bak.secrets_not_included')}';
    if (b['signed_out'] == true) msg += ' ${look.l('file.import.signed_out')}';
    widget.onFlash(Flash(msg));
    if (b['signed_out'] != true) await _model.load();
  }

  @override
  void dispose() {
    _model.dispose();
    _phrase.dispose();
    _confirm.dispose();
    _importPhrase.dispose();
    super.dispose();
  }

  Future<void> _export(WebLook look) async {
    setState(() => _busy = true);
    final r = await _model.post('backup/export', {
      'include_secrets': _secrets,
      'passphrase': _secrets ? _phrase.text : '',
      'confirm': _secrets ? _confirm.text : '',
    });
    if (!mounted) return;
    setState(() => _busy = false);
    if (r.body == null) {
      final code = r.problem ?? 'bad_response';
      widget.onFlash(
        Flash(
          code == 'passphrase_mismatch'
              ? look.t('bak.error.passphrase_mismatch')
              : updateProblem(look, code, r.error, prefix: 'bak.error.'),
          error: true,
        ),
      );
      return;
    }
    final saved = await saveFile(
      '${r.body!['filename']}',
      'application/json',
      '${r.body!['content']}',
    );
    _phrase.clear();
    _confirm.clear();
    if (!mounted) return;
    widget.onFlash(switch (saved) {
      SaveResult.saved => Flash(
        filePlatform == null
            ? look.t('bak.export.button')
            : look.l('file.saved'),
      ),
      SaveResult.cancelled => Flash(look.l('file.cancelled')),
      SaveResult.failed => Flash(
        look.l('err.generic', {'code': 'download'}),
        error: true,
      ),
    });
  }

  Future<void> _snapshot(WebLook look) async {
    if (!await askConfirm(context, look.t('bak.snapshot.confirm'))) return;
    setState(() => _busy = true);
    final r = await _model.post('backup/restore-snapshot');
    if (!mounted) return;
    setState(() => _busy = false);
    widget.onFlash(
      r.body != null
          ? Flash(look.t('bak.snapshot.started'))
          : Flash(
              updateProblem(look, r.problem ?? 'bad_response', r.error),
              error: true,
            ),
    );
    await _model.load();
  }

  @override
  Widget build(BuildContext context) {
    final look = WebLook.of(context);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        PageHead(title: look.t('bak.title'), onBack: widget.onBack),
        WebCard(
          title: look.t('bak.export'),
          children: [
            CssText(look.t('bak.export.help'), style: look.help),
            const SizedBox(height: .8 * rem),
            Align(
              alignment: AlignmentDirectional.centerStart,
              child: WebButton(
                key: const ValueKey('bak-secrets'),
                small: true,
                label: look.t('bak.include_secrets'),
                pressed: _secrets,
                onTap: () => setState(() => _secrets = !_secrets),
              ),
            ),
            WebHelp(
              look.t('bak.include_secrets.help', {
                'secrets': [
                  for (final k in const [
                    'admin_password_hash',
                    'stream_token',
                    'mqtt_password',
                  ])
                    look.t('bak.secret.$k'),
                ].join(', '),
              }),
            ),
            if (_secrets) ...[
              WebField(
                key: const ValueKey('field-bak-phrase'),
                label: look.t('bak.passphrase'),
                controller: _phrase,
                secret: true,
              ),
              WebField(
                key: const ValueKey('field-bak-confirm'),
                label: look.t('bak.passphrase_confirm'),
                controller: _confirm,
                secret: true,
              ),
            ],
            WebHelp(look.t('bak.never')),
            const SizedBox(height: .8 * rem),
            Align(
              alignment: AlignmentDirectional.centerStart,
              child: WebButton(
                key: const ValueKey('bak-export'),
                kind: WebButtonKind.primary,
                label: look.t('bak.export.button'),
                onTap: _busy ? null : () => _export(look),
              ),
            ),
          ],
        ),
        const SizedBox(height: rem),
        WebCard(
          title: look.t('bak.import'),
          children: [
            CssText(look.t('bak.import.help'), style: look.help),
            const SizedBox(height: .6 * rem),
            if (_canImport) ...[
              WebField(
                key: const ValueKey('field-bak-import-phrase'),
                label: look.t('bak.import.passphrase'),
                controller: _importPhrase,
                secret: true,
              ),
              const SizedBox(height: .8 * rem),
              Align(
                alignment: AlignmentDirectional.centerStart,
                child: WebButton(
                  key: const ValueKey('bak-import'),
                  label: look.l('file.import.choose'),
                  onTap: _busy ? null : () => _import(look),
                ),
              ),
            ] else if (!look.native) ...[
              Align(
                alignment: AlignmentDirectional.centerStart,
                child: WebButton(
                  key: const ValueKey('bak-import-classic'),
                  label: look.t('bak.import.button'),
                  onTap: () => widget.onOpenClassic('/settings/backup'),
                ),
              ),
              WebHelp(look.l('settings.classic')),
            ],
          ],
        ),
        ListenableBuilder(
          listenable: _model,
          builder: (context, _) {
            final d = _model.data;
            if (d == null || d['managed'] != true) return const SizedBox();
            final s = d['snapshot'] as Map?;
            final idle = d['phase'] == 'idle' || d['phase'] == 'staged';
            final e = d['error'] as Map?;
            return Padding(
              padding: const EdgeInsets.only(top: rem),
              child: WebCard(
                title: look.t('bak.snapshot'),
                children: [
                  CssText(look.t('bak.snapshot.help'), style: look.help),
                  const SizedBox(height: .6 * rem),
                  if (e?['code'] == 'restore_failed')
                    CssText(
                      updateProblem(look, 'update_error', {
                        'reason': 'restore_failed',
                        'detail': e?['detail'],
                      }),
                      style: look.body.copyWith(color: look.danger),
                    ),
                  if (d['restore_requested'] == true)
                    CssText(look.t('bak.snapshot.requested'))
                  else if (s != null && idle) ...[
                    CssText(
                      look.t('bak.snapshot.text', {
                        'version': '${s['version']}',
                        'time': _when(s['created']),
                      }),
                    ),
                    const SizedBox(height: .6 * rem),
                    Align(
                      alignment: AlignmentDirectional.centerStart,
                      child: WebButton(
                        key: const ValueKey('bak-snapshot'),
                        kind: WebButtonKind.danger,
                        label: look.t('bak.snapshot.button'),
                        onTap: _busy ? null : () => _snapshot(look),
                      ),
                    ),
                  ] else
                    CssText(look.t('bak.snapshot.none'), style: look.help),
                ],
              ),
            );
          },
        ),
      ],
    );
  }
}
