/// "Wiedergabeziel" of the shared Flutter configuration (Android app and web
/// build, docs/FLUTTER_MIGRATION.md): one compact card per system, each with
/// its active state and its saved target once; "Change target" opens the
/// system's page; "Use …" only for the inactive system. Looking, searching and
/// saving never switch the system. Platform-free.
library;

import 'package:flutter/material.dart';

import 'target_api.dart';
import 'target_l10n.dart';

const _maxWidth = 640.0;

Widget _frame(Widget child) => Align(
  alignment: Alignment.topCenter,
  child: ConstrainedBox(
    constraints: const BoxConstraints(maxWidth: _maxWidth),
    child: SizedBox(width: double.infinity, child: child),
  ),
);

void _toast(BuildContext context, String text, {bool error = false}) {
  final messenger = ScaffoldMessenger.maybeOf(context);
  messenger?.hideCurrentSnackBar();
  messenger?.showSnackBar(
    SnackBar(
      content: Text(text),
      backgroundColor: error ? Theme.of(context).colorScheme.error : null,
    ),
  );
}

class TargetPage extends StatefulWidget {
  const TargetPage({super.key, required this.api, this.actions = const []});
  final TargetApi api;

  /// Extra app bar actions (the web build's link to the bridge page).
  final List<Widget> actions;

  @override
  State<TargetPage> createState() => _TargetPageState();
}

class _TargetPageState extends State<TargetPage> {
  TargetOverview? _overview;
  TargetError? _error;
  bool _busy = false;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final o = await widget.api.overview();
      if (mounted) {
        setState(() {
          _overview = o;
          _error = null;
        });
      }
    } on TargetError catch (e) {
      if (mounted) setState(() => _error = e);
    }
  }

  Future<void> _use(System s) async {
    final t = T.of(context);
    setState(() => _busy = true);
    try {
      final o = await widget.api.activate(s);
      if (!mounted) return;
      setState(() => _overview = o);
      _toast(context, t('activated.${s.name}'));
    } on TargetError catch (e) {
      if (mounted) _toast(context, t.error(e), error: true);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _open(System s) async {
    final o = _overview!;
    await Navigator.of(context).push(
      MaterialPageRoute<void>(
        builder: (_) => s == System.lyrion
            ? LyrionPage(api: widget.api, overview: o)
            : DlnaPage(api: widget.api, overview: o),
      ),
    );
    await _load();
  }

  @override
  Widget build(BuildContext context) {
    final t = T.of(context);
    final o = _overview;
    final Widget body;
    if (_error != null && o == null) {
      body = _Problem(text: t.error(_error!), onRetry: _load);
    } else if (o == null) {
      body = const Center(child: CircularProgressIndicator());
    } else {
      body = RefreshIndicator(
        onRefresh: _load,
        child: ListView(
          padding: const EdgeInsets.all(16),
          children: [
            for (final s in System.values)
              _frame(
                Padding(
                  padding: const EdgeInsets.only(bottom: 12),
                  child: SystemCard(
                    system: s,
                    overview: o,
                    busy: _busy,
                    onChange: () => _open(s),
                    onUse: () => _use(s),
                  ),
                ),
              ),
          ],
        ),
      );
    }
    return Scaffold(
      appBar: AppBar(title: Text(t('title')), actions: widget.actions),
      body: body,
    );
  }
}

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

class SystemCard extends StatelessWidget {
  const SystemCard({
    super.key,
    required this.system,
    required this.overview,
    required this.onChange,
    required this.onUse,
    this.busy = false,
  });
  final System system;
  final TargetOverview overview;
  final VoidCallback onChange;
  final VoidCallback onUse;
  final bool busy;

  @override
  Widget build(BuildContext context) {
    final t = T.of(context);
    final theme = Theme.of(context);
    final active = overview.active == system;
    final ready = overview.ready(system);
    return Card(
      semanticContainer:
          false, // own nodes per field/text/button (a merged card breaks screen readers)
      key: ValueKey('card-${system.name}'),
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(16),
        side: BorderSide(
          color: active
              ? theme.colorScheme.primary
              : theme.colorScheme.outlineVariant,
          width: active ? 2 : 1,
        ),
      ),
      child: Padding(
        padding: const EdgeInsets.fromLTRB(16, 14, 16, 12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Expanded(
                  child: Semantics(
                    header: true,
                    child: Text(
                      t(system.name),
                      style: theme.textTheme.titleMedium,
                    ),
                  ),
                ),
                if (active)
                  Container(
                    padding: const EdgeInsets.symmetric(
                      horizontal: 10,
                      vertical: 3,
                    ),
                    decoration: BoxDecoration(
                      color: theme.colorScheme.primary,
                      borderRadius: BorderRadius.circular(999),
                    ),
                    child: Text(
                      t('active'),
                      style: TextStyle(
                        color: theme.colorScheme.onPrimary,
                        fontSize: 12,
                        fontWeight: FontWeight.w700,
                      ),
                    ),
                  ),
              ],
            ),
            const SizedBox(height: 8),
            MergeSemantics(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    targetLabel(t, system, overview),
                    key: ValueKey('label-${system.name}'),
                    style: theme.textTheme.bodySmall?.copyWith(
                      color: theme.colorScheme.onSurfaceVariant,
                    ),
                  ),
                  Text(
                    targetText(t, system, overview),
                    key: ValueKey('name-${system.name}'),
                    style: const TextStyle(fontWeight: FontWeight.w700),
                  ),
                ],
              ),
            ),
            if (needsReselect(system, overview)) ...[
              const SizedBox(height: 6),
              Text(
                t('reselect'),
                key: const ValueKey('reselect'),
                style: theme.textTheme.bodySmall?.copyWith(
                  color: theme.colorScheme.error,
                ),
              ),
            ],
            if (!active && !ready) ...[
              const SizedBox(height: 6),
              Text(
                t('not_ready.${system.name}'),
                style: theme.textTheme.bodySmall?.copyWith(
                  color: theme.colorScheme.onSurfaceVariant,
                ),
              ),
            ],
            const SizedBox(height: 10),
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: [
                if (!active && ready)
                  FilledButton(
                    onPressed: busy ? null : onUse,
                    child: Text(t('use.${system.name}')),
                  ),
                OutlinedButton(onPressed: onChange, child: Text(t('change'))),
              ],
            ),
          ],
        ),
      ),
    );
  }
}

class _Problem extends StatelessWidget {
  const _Problem({required this.text, required this.onRetry});
  final String text;
  final VoidCallback onRetry;

  @override
  Widget build(BuildContext context) => ListView(
    padding: const EdgeInsets.all(24),
    children: [
      _frame(Text(text, key: const ValueKey('problem'))),
      const SizedBox(height: 12),
      _frame(
        Align(
          alignment: Alignment.centerLeft,
          child: OutlinedButton(
            onPressed: onRetry,
            child: Text(T.of(context)('retry')),
          ),
        ),
      ),
    ],
  );
}

String _savedMessage(T t, System s, TargetOverview o) =>
    o.active == s ? t('saved') : t('saved.inactive.${s.name}');

// ------------------------------------------------------------------ Lyrion
class LyrionPage extends StatefulWidget {
  const LyrionPage({super.key, required this.api, required this.overview});
  final TargetApi api;
  final TargetOverview overview;

  @override
  State<LyrionPage> createState() => _LyrionPageState();
}

class _LyrionPageState extends State<LyrionPage> {
  late TargetOverview _o = widget.overview;
  late final _host = TextEditingController(
    text: widget.overview.lyrionHost ?? '',
  );
  late final _port = TextEditingController(
    text: '${widget.overview.lyrionPort}',
  );
  final _form = GlobalKey<FormState>();
  LyrionList? _list;
  TargetError? _listError;
  bool _loading = false;
  bool _saving = false;
  String? _choice;

  @override
  void initState() {
    super.initState();
    if (_o.lyrionHost != null) _loadList();
  }

  @override
  void dispose() {
    _host.dispose();
    _port.dispose();
    super.dispose();
  }

  Future<void> _loadList() async {
    setState(() {
      _loading = true;
      _listError = null;
    });
    try {
      final list = await widget.api.lyrionTargets();
      if (!mounted) return;
      setState(() {
        _list = list;
        // preselected ONLY when the bridge confirms exactly this entry
        _choice = list.entries
            .where((e) => e.saved)
            .map((e) => e.key)
            .firstOrNull;
      });
    } on TargetError catch (e) {
      if (mounted) {
        setState(() {
          _list = null;
          _listError = e;
        });
      }
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  Future<void> _saveServer() async {
    if (!_form.currentState!.validate()) return;
    final t = T.of(context);
    setState(() => _saving = true);
    try {
      final o = await widget.api.saveServer(
        _host.text.trim(),
        int.parse(_port.text.trim()),
      );
      if (!mounted) return;
      setState(() => _o = o);
      _toast(context, _savedMessage(t, System.lyrion, o));
      await _loadList();
    } on TargetError catch (e) {
      if (mounted) _toast(context, t.error(e), error: true);
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  Future<void> _saveTarget() async {
    final t = T.of(context);
    final entry = _list?.entries.where((e) => e.key == _choice).firstOrNull;
    if (entry == null) return;
    setState(() => _saving = true);
    try {
      final o = await widget.api.saveLyrionTarget(entry);
      if (!mounted) return;
      setState(() => _o = o);
      _toast(context, _savedMessage(t, System.lyrion, o));
      await _loadList();
    } on TargetError catch (e) {
      if (mounted) _toast(context, t.error(e), error: true);
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final t = T.of(context);
    final theme = Theme.of(context);
    final list = _list;
    final unclear =
        list != null && _o.lyrionSaved && list.state != SavedState.match;
    return Scaffold(
      appBar: AppBar(title: Text(t('lyrion.title'))),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          _frame(
            Card(
              semanticContainer:
                  false, // own nodes per field/text/button (a merged card breaks screen readers)
              child: Padding(
                padding: const EdgeInsets.all(16),
                child: Form(
                  key: _form,
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      Text(t('server'), style: theme.textTheme.titleMedium),
                      const SizedBox(height: 12),
                      TextFormField(
                        key: const ValueKey('host'),
                        controller: _host,
                        decoration: InputDecoration(
                          labelText: t('server.host'),
                        ),
                        keyboardType: TextInputType.url,
                        autocorrect: false,
                        validator: (v) => (v ?? '').trim().isEmpty
                            ? t('err.bad_field')
                            : null,
                      ),
                      const SizedBox(height: 12),
                      TextFormField(
                        key: const ValueKey('port'),
                        controller: _port,
                        decoration: InputDecoration(
                          labelText: t('server.port'),
                        ),
                        keyboardType: TextInputType.number,
                        validator: (v) {
                          final n = int.tryParse((v ?? '').trim());
                          return n == null || n < 1 || n > 65535
                              ? t('server.bad_port')
                              : null;
                        },
                      ),
                      const SizedBox(height: 12),
                      OutlinedButton(
                        onPressed: _saving ? null : _saveServer,
                        child: Text(t('server.save')),
                      ),
                    ],
                  ),
                ),
              ),
            ),
          ),
          const SizedBox(height: 12),
          _frame(
            Card(
              semanticContainer:
                  false, // own nodes per field/text/button (a merged card breaks screen readers)
              child: Padding(
                padding: const EdgeInsets.all(16),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    Text(t('choice'), style: theme.textTheme.titleMedium),
                    const SizedBox(height: 8),
                    if (unclear)
                      Container(
                        key: const ValueKey('unclear'),
                        margin: const EdgeInsets.only(bottom: 8),
                        padding: const EdgeInsets.all(12),
                        decoration: BoxDecoration(
                          border: Border.all(color: theme.colorScheme.outline),
                          borderRadius: BorderRadius.circular(12),
                        ),
                        child: Text(t('reselect')),
                      ),
                    if (_loading)
                      const Padding(
                        padding: EdgeInsets.all(16),
                        child: Center(child: CircularProgressIndicator()),
                      )
                    else if (_listError != null) ...[
                      Text(
                        t.error(_listError!),
                        key: const ValueKey('list-error'),
                      ),
                      Align(
                        alignment: Alignment.centerLeft,
                        child: TextButton(
                          onPressed: _loadList,
                          child: Text(t('retry')),
                        ),
                      ),
                    ] else if (list == null)
                      Text(t('err.no_server'))
                    else if (list.entries.isEmpty)
                      Text(t('no_targets'))
                    else
                      RadioGroup<String>(
                        groupValue: _choice,
                        onChanged: (v) => setState(() => _choice = v),
                        child: Column(
                          children: [
                            for (final e in list.entries)
                              RadioListTile<String>(
                                key: ValueKey('entry-${e.key}'),
                                value: e.key,
                                contentPadding: EdgeInsets.zero,
                                title: Text(e.name),
                                subtitle: Text(
                                  [
                                    e.isGroup
                                        ? t('group')
                                        : (e.model ?? t('player')),
                                    e.connected ? t('online') : t('offline'),
                                    if (e.saved) t('saved_mark'),
                                  ].join(' · '),
                                ),
                              ),
                          ],
                        ),
                      ),
                    if (list != null && list.entries.isNotEmpty) ...[
                      const SizedBox(height: 4),
                      Text(
                        t('never_groups'),
                        style: theme.textTheme.bodySmall?.copyWith(
                          color: theme.colorScheme.onSurfaceVariant,
                        ),
                      ),
                      const SizedBox(height: 12),
                      FilledButton(
                        onPressed: _saving || _choice == null
                            ? null
                            : _saveTarget,
                        child: Text(t('save_target')),
                      ),
                    ],
                  ],
                ),
              ),
            ),
          ),
        ],
      ),
    );
  }
}

// ------------------------------------------------------------------ UPnP/DLNA
class DlnaPage extends StatefulWidget {
  const DlnaPage({super.key, required this.api, required this.overview});
  final TargetApi api;
  final TargetOverview overview;

  @override
  State<DlnaPage> createState() => _DlnaPageState();
}

class _DlnaPageState extends State<DlnaPage> {
  late TargetOverview _o = widget.overview;
  List<Renderer>? _found;
  bool _searching = false;
  bool _saving = false;
  String? _choice;

  Future<void> _search() async {
    final t = T.of(context);
    setState(() => _searching = true);
    try {
      final found = await widget.api.searchRenderers();
      if (!mounted) return;
      setState(() {
        _found = found;
        _choice = found.where((r) => r.saved).map((r) => r.id).firstOrNull;
      });
    } on TargetError catch (e) {
      if (mounted) _toast(context, t.error(e), error: true);
    } finally {
      if (mounted) setState(() => _searching = false);
    }
  }

  Future<void> _save() async {
    final t = T.of(context);
    final r = _found?.where((x) => x.id == _choice).firstOrNull;
    if (r == null) return;
    setState(() => _saving = true);
    try {
      final o = await widget.api.saveRenderer(r);
      if (!mounted) return;
      setState(() {
        _o = o;
        _found = [
          for (final x in _found!)
            Renderer(
              id: x.id,
              name: x.name,
              model: x.model,
              saved: x.id == r.id,
            ),
        ];
      });
      _toast(context, _savedMessage(t, System.dlna, o));
    } on TargetError catch (e) {
      if (mounted) _toast(context, t.error(e), error: true);
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final t = T.of(context);
    final theme = Theme.of(context);
    final found = _found;
    return Scaffold(
      appBar: AppBar(title: Text(t('dlna.title'))),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          _frame(
            Card(
              semanticContainer:
                  false, // own nodes per field/text/button (a merged card breaks screen readers)
              child: Padding(
                padding: const EdgeInsets.all(16),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    Text.rich(
                      TextSpan(
                        children: [
                          TextSpan(text: '${t('target')}: '),
                          TextSpan(
                            text: targetText(t, System.dlna, _o),
                            style: const TextStyle(fontWeight: FontWeight.w700),
                          ),
                        ],
                      ),
                    ),
                    const SizedBox(height: 12),
                    FilledButton.tonal(
                      onPressed: _searching ? null : _search,
                      child: Text(_searching ? t('searching') : t('search')),
                    ),
                    const SizedBox(height: 6),
                    Text(
                      t('search.help'),
                      style: theme.textTheme.bodySmall?.copyWith(
                        color: theme.colorScheme.onSurfaceVariant,
                      ),
                    ),
                    if (found != null) ...[
                      const SizedBox(height: 12),
                      if (found.isEmpty)
                        Text(t('found_none'))
                      else ...[
                        RadioGroup<String>(
                          groupValue: _choice,
                          onChanged: (v) => setState(() => _choice = v),
                          child: Column(
                            children: [
                              for (final r in found)
                                RadioListTile<String>(
                                  key: ValueKey('renderer-${r.name}'),
                                  value: r.id,
                                  contentPadding: EdgeInsets.zero,
                                  title: Text(r.name),
                                  subtitle: Text(
                                    [
                                      r.model ?? t('device'),
                                      if (r.saved) t('saved_mark'),
                                    ].join(' · '),
                                  ),
                                ),
                            ],
                          ),
                        ),
                        const SizedBox(height: 8),
                        FilledButton(
                          onPressed: _saving || _choice == null ? null : _save,
                          child: Text(t('save_target')),
                        ),
                      ],
                    ],
                  ],
                ),
              ),
            ),
          ),
        ],
      ),
    );
  }
}
