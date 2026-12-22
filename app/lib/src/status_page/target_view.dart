/// "Playback target" and its sub-pages (Lyrion server and player, UPnP/DLNA
/// search and choice) in the settings look of the shared bridge UI: the same
/// [BridgeWebShell], back link, headline, cards and buttons as the Bluetooth
/// settings. One level back at a time: sub-page -> "Playback target" ->
/// settings. The logic is unchanged: looking, searching and saving never
/// switch the system; only "Use ..." does.
library;

import 'package:flutter/material.dart';

import '../target/target_api.dart';
import '../target/target_l10n.dart';
import '../target/target_text.dart';
import '../theming.dart';
import 'controls.dart';
import 'live_strings.dart';
import 'look.dart';
import 'settings_pages.dart' show WebRadio;
import 'shell.dart';
import 'status_page.dart';

Widget _head(WebLook look, String title) => Padding(
  padding: const EdgeInsets.only(bottom: rem),
  child: Semantics(
    header: true,
    child: CssText(
      title,
      style: look.body.copyWith(
        fontSize: 1.7 * rem,
        fontWeight: FontWeight.w700,
      ),
    ),
  ),
);

Widget _back(WebLook look, String label, VoidCallback onTap) => Padding(
  padding: const EdgeInsets.only(bottom: rem),
  child: Align(
    alignment: AlignmentDirectional.centerStart,
    child: TextLink(
      key: const ValueKey('settings-back'),
      label: '‹ $label',
      onTap: onTap,
    ),
  ),
);

InputDecoration _decoration(WebLook look) => InputDecoration(
  isDense: true,
  filled: true,
  fillColor: look.raised,
  errorStyle: look.help.copyWith(color: look.danger),
  enabledBorder: OutlineInputBorder(
    borderRadius: BorderRadius.circular(8),
    borderSide: BorderSide(color: look.line),
  ),
  focusedBorder: OutlineInputBorder(
    borderRadius: BorderRadius.circular(8),
    borderSide: BorderSide(color: look.accent, width: 2),
  ),
  errorBorder: OutlineInputBorder(
    borderRadius: BorderRadius.circular(8),
    borderSide: BorderSide(color: look.danger),
  ),
  focusedErrorBorder: OutlineInputBorder(
    borderRadius: BorderRadius.circular(8),
    borderSide: BorderSide(color: look.danger, width: 2),
  ),
);

Widget _gap([double h = .75]) => SizedBox(height: h * rem);

/// The page content inside the shell (the shell is the caller's).
class TargetView extends StatefulWidget {
  const TargetView({
    super.key,
    required this.api,
    required this.onFlash,
    required this.onBack,
    this.systemBack = false,
  });
  final TargetApi api;
  final ValueChanged<Flash> onFlash;

  /// Leaves "Playback target" for the settings.
  final VoidCallback onBack;

  /// The system's back gesture/button goes one level up first (Android).
  final bool systemBack;

  @override
  State<TargetView> createState() => _TargetViewState();
}

class _TargetViewState extends State<TargetView> {
  TargetOverview? _overview;
  TargetError? _error;
  bool _busy = false;
  System? _sub;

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

  void _flash(String text, {bool error = false}) =>
      widget.onFlash(Flash(text, error: error));

  Future<void> _use(System s) async {
    final t = T.of(context);
    setState(() => _busy = true);
    try {
      final o = await widget.api.activate(s);
      if (!mounted) return;
      setState(() => _overview = o);
      _flash(t('activated.${s.name}'));
    } on TargetError catch (e) {
      if (mounted) _flash(t.error(e), error: true);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  void _open(System s) => setState(() => _sub = s);

  void _closeSub() {
    setState(() => _sub = null);
    _load();
  }

  @override
  Widget build(BuildContext context) {
    final look = WebLook.of(context);
    final t = T.of(context);
    final o = _overview;
    final sub = _sub;
    final Widget content;
    if (sub != null && o != null) {
      content = Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          _back(look, t('title'), _closeSub),
          _head(look, t(sub == System.lyrion ? 'lyrion.title' : 'dlna.title')),
          if (sub == System.lyrion)
            LyrionTargetView(
              api: widget.api,
              overview: o,
              onFlash: widget.onFlash,
            )
          else
            DlnaTargetView(
              api: widget.api,
              overview: o,
              onFlash: widget.onFlash,
            ),
        ],
      );
    } else {
      final Widget body;
      if (_error != null && o == null) {
        body = WebCard(
          children: [
            CssText(
              t.error(_error!),
              key: const ValueKey('problem'),
              style: look.body,
            ),
            _gap(),
            Align(
              alignment: AlignmentDirectional.centerStart,
              child: WebButton(label: t('retry'), onTap: _load),
            ),
          ],
        );
      } else if (o == null) {
        body = WebHelp(look.l('loading'));
      } else {
        body = Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            for (final (i, s) in System.values.indexed) ...[
              if (i > 0) _gap(1),
              SystemCard(
                system: s,
                overview: o,
                busy: _busy,
                onChange: () => _open(s),
                onUse: () => _use(s),
              ),
            ],
          ],
        );
      }
      content = Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          _back(look, look.t('nav.settings'), widget.onBack),
          _head(look, t('title')),
          body,
        ],
      );
    }
    if (!widget.systemBack) return content;
    return PopScope(
      canPop: sub == null,
      onPopInvokedWithResult: (didPop, _) {
        if (!didPop) _closeSub();
      },
      child: content,
    );
  }
}

/// One compact card per system: active state, saved target once, and the
/// buttons "Use ..." (inactive and ready only) and "Change target".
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
    final look = WebLook.of(context);
    final t = T.of(context);
    final active = overview.active == system;
    final ready = overview.ready(system);
    return WebCard(
      key: ValueKey('card-${system.name}'),
      border: active ? look.accent : null,
      children: [
        Row(
          children: [
            Expanded(
              child: Semantics(
                header: true,
                child: CssText(t(system.name), style: look.h2),
              ),
            ),
            if (active)
              Container(
                padding: const EdgeInsets.symmetric(
                  horizontal: .65 * rem,
                  vertical: .15 * rem,
                ),
                decoration: BoxDecoration(
                  color: look.accent,
                  borderRadius: BorderRadius.circular(999),
                ),
                child: Text(
                  t('active'),
                  style: look.body.copyWith(
                    color: look.accentInk,
                    fontSize: .78 * rem,
                    fontWeight: FontWeight.w700,
                    height: 1.3,
                  ),
                ),
              ),
          ],
        ),
        _gap(.5),
        MergeSemantics(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                targetLabel(t, system, overview),
                key: ValueKey('label-${system.name}'),
                style: look.help,
              ),
              Text(
                targetText(t, system, overview),
                key: ValueKey('name-${system.name}'),
                style: look.body.copyWith(fontWeight: FontWeight.w700),
              ),
            ],
          ),
        ),
        if (needsReselect(system, overview))
          Padding(
            key: const ValueKey('reselect'),
            padding: const EdgeInsets.only(top: .5 * rem),
            child: CssText(
              t('reselect'),
              style: look.help.copyWith(color: look.danger),
            ),
          ),
        if (!active && !ready) WebHelp(t('not_ready.${system.name}')),
        _gap(.9),
        Wrap(
          spacing: .6 * rem,
          runSpacing: .6 * rem,
          children: [
            if (!active && ready)
              WebButton(
                kind: WebButtonKind.primary,
                label: t('use.${system.name}'),
                onTap: busy ? null : onUse,
              ),
            WebButton(label: t('change'), onTap: onChange),
          ],
        ),
      ],
    );
  }
}

// ------------------------------------------------------------------ Lyrion
class LyrionTargetView extends StatefulWidget {
  const LyrionTargetView({
    super.key,
    required this.api,
    required this.overview,
    required this.onFlash,
  });
  final TargetApi api;
  final TargetOverview overview;
  final ValueChanged<Flash> onFlash;

  @override
  State<LyrionTargetView> createState() => _LyrionTargetViewState();
}

class _LyrionTargetViewState extends State<LyrionTargetView> {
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

  void _flash(String text, {bool error = false}) =>
      widget.onFlash(Flash(text, error: error));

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
      _flash(savedMessage(t, System.lyrion, o));
      await _loadList();
    } on TargetError catch (e) {
      if (mounted) _flash(t.error(e), error: true);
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
      _flash(savedMessage(t, System.lyrion, o));
      await _loadList();
    } on TargetError catch (e) {
      if (mounted) _flash(t.error(e), error: true);
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  Widget _field(
    WebLook look, {
    required Key key,
    required String label,
    required TextEditingController controller,
    required String? Function(String?) validator,
    required TextInputType keyboard,
    bool url = false,
  }) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: [
      CssText(label, style: look.body),
      _gap(.3),
      Semantics(
        label: label,
        child: TextFormField(
          key: key,
          controller: controller,
          keyboardType: keyboard,
          autocorrect: false,
          enableSuggestions: !url,
          style: look.body,
          decoration: _decoration(look),
          validator: validator,
        ),
      ),
    ],
  );

  @override
  Widget build(BuildContext context) {
    final look = WebLook.of(context);
    final t = T.of(context);
    final list = _list;
    final unclear =
        list != null && _o.lyrionSaved && list.state != SavedState.match;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        WebCard(
          title: t('server'),
          children: [
            Form(
              key: _form,
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  _field(
                    look,
                    key: const ValueKey('host'),
                    label: t('server.host'),
                    controller: _host,
                    keyboard: TextInputType.url,
                    url: true,
                    validator: (v) =>
                        (v ?? '').trim().isEmpty ? t('err.bad_field') : null,
                  ),
                  _gap(.9),
                  _field(
                    look,
                    key: const ValueKey('port'),
                    label: t('server.port'),
                    controller: _port,
                    keyboard: TextInputType.number,
                    validator: (v) {
                      final n = int.tryParse((v ?? '').trim());
                      return n == null || n < 1 || n > 65535
                          ? t('server.bad_port')
                          : null;
                    },
                  ),
                ],
              ),
            ),
            _gap(1),
            Align(
              alignment: AlignmentDirectional.centerStart,
              child: WebButton(
                label: t('server.save'),
                onTap: _saving ? null : _saveServer,
              ),
            ),
          ],
        ),
        _gap(1),
        WebCard(
          title: t('choice'),
          children: [
            if (unclear)
              Container(
                key: const ValueKey('unclear'),
                margin: const EdgeInsets.only(bottom: .6 * rem),
                padding: const EdgeInsets.all(.8 * rem),
                decoration: BoxDecoration(
                  border: Border.all(color: look.warn),
                  borderRadius: BorderRadius.circular(10),
                ),
                child: CssText(t('reselect'), style: look.body),
              ),
            if (_loading)
              const Padding(
                padding: EdgeInsets.all(rem),
                child: Center(child: CircularProgressIndicator()),
              )
            else if (_listError != null) ...[
              CssText(
                t.error(_listError!),
                key: const ValueKey('list-error'),
                style: look.body,
              ),
              _gap(),
              Align(
                alignment: AlignmentDirectional.centerStart,
                child: WebButton(label: t('retry'), onTap: _loadList),
              ),
            ] else if (list == null)
              CssText(t('err.no_server'), style: look.body)
            else if (list.entries.isEmpty)
              CssText(t('no_targets'), style: look.body)
            else
              Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  for (final e in list.entries)
                    Padding(
                      padding: const EdgeInsets.only(bottom: .5 * rem),
                      child: WebRadio(
                        key: ValueKey('entry-${e.key}'),
                        label: e.name,
                        subtitle: [
                          e.isGroup ? t('group') : (e.model ?? t('player')),
                          e.connected ? t('online') : t('offline'),
                          if (e.saved) t('saved_mark'),
                        ].join(' · '),
                        selected: _choice == e.key,
                        onTap: () => setState(() => _choice = e.key),
                      ),
                    ),
                ],
              ),
            if (list != null && list.entries.isNotEmpty) ...[
              WebHelp(t('never_groups')),
              _gap(1),
              Align(
                alignment: AlignmentDirectional.centerStart,
                child: WebButton(
                  kind: WebButtonKind.primary,
                  label: t('save_target'),
                  onTap: _saving || _choice == null ? null : _saveTarget,
                ),
              ),
            ],
          ],
        ),
      ],
    );
  }
}

// ------------------------------------------------------------------ UPnP/DLNA
class DlnaTargetView extends StatefulWidget {
  const DlnaTargetView({
    super.key,
    required this.api,
    required this.overview,
    required this.onFlash,
  });
  final TargetApi api;
  final TargetOverview overview;
  final ValueChanged<Flash> onFlash;

  @override
  State<DlnaTargetView> createState() => _DlnaTargetViewState();
}

class _DlnaTargetViewState extends State<DlnaTargetView> {
  late TargetOverview _o = widget.overview;
  List<Renderer>? _found;
  bool _searching = false;
  bool _saving = false;
  String? _choice;

  void _flash(String text, {bool error = false}) =>
      widget.onFlash(Flash(text, error: error));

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
      if (mounted) _flash(t.error(e), error: true);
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
      _flash(savedMessage(t, System.dlna, o));
    } on TargetError catch (e) {
      if (mounted) _flash(t.error(e), error: true);
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final look = WebLook.of(context);
    final t = T.of(context);
    final found = _found;
    return WebCard(
      children: [
        CssText.rich(
          TextSpan(
            children: [
              TextSpan(text: '${t('target')}: '),
              TextSpan(
                text: targetText(t, System.dlna, _o),
                style: const TextStyle(fontWeight: FontWeight.w700),
              ),
            ],
          ),
          style: look.body,
        ),
        _gap(),
        Align(
          alignment: AlignmentDirectional.centerStart,
          child: WebButton(
            label: _searching ? t('searching') : t('search'),
            onTap: _searching ? null : _search,
          ),
        ),
        WebHelp(t('search.help')),
        if (found != null) ...[
          _gap(),
          if (found.isEmpty)
            CssText(t('found_none'), style: look.body)
          else ...[
            for (final r in found)
              Padding(
                padding: const EdgeInsets.only(bottom: .5 * rem),
                child: WebRadio(
                  key: ValueKey('renderer-${r.name}'),
                  label: r.name,
                  subtitle: [
                    r.model ?? t('device'),
                    if (r.saved) t('saved_mark'),
                  ].join(' · '),
                  selected: _choice == r.id,
                  onTap: () => setState(() => _choice = r.id),
                ),
              ),
            _gap(.5),
            Align(
              alignment: AlignmentDirectional.centerStart,
              child: WebButton(
                kind: WebButtonKind.primary,
                label: t('save_target'),
                onTap: _saving || _choice == null ? null : _save,
              ),
            ),
          ],
        ],
      ],
    );
  }
}

/// The direct entry of the Android app (System tab): the same shell, back link
/// and pages as in the settings of the bridge UI, on a route of its own. The
/// shell's navigation and the back link leave for the app; the system's back
/// goes one level at a time.
class TargetShellPage extends StatefulWidget {
  const TargetShellPage({
    super.key,
    required this.api,
    required this.deviceName,
    this.version = '',
  });
  final TargetApi api;
  final String deviceName;
  final String version;

  @override
  State<TargetShellPage> createState() => _TargetShellPageState();
}

class _TargetShellPageState extends State<TargetShellPage> {
  final _scroll = ScrollController();
  Flash? _flash;

  @override
  void dispose() {
    _scroll.dispose();
    super.dispose();
  }

  void _flashMessage(Flash f) {
    setState(() => _flash = f);
    if (_scroll.hasClients) _scroll.jumpTo(0);
  }

  void _leave() => Navigator.of(context).maybePop();

  @override
  Widget build(BuildContext context) {
    final lang = Localizations.localeOf(context).languageCode == 'en'
        ? 'en'
        : 'de';
    final look = WebLook(
      ThemeSpec.builtIn('spectrum'),
      Theme.of(context).brightness,
      lang: lang,
    );
    return Scaffold(
      body: SafeArea(
        child: WebLookScope(
          look: look,
          child: BridgeWebShell(
            active: '/settings',
            deviceName: widget.deviceName,
            version: widget.version,
            // the app has no other bridge pages here: any navigation leaves
            onNavigate: (r) {
              if (!r.startsWith('http')) _leave();
            },
            onLogout: null,
            flash: _flash,
            scrollController: _scroll,
            child: TargetView(
              api: widget.api,
              onFlash: _flashMessage,
              onBack: _leave,
              systemBack: true,
            ),
          ),
        ),
      ),
    );
  }
}
