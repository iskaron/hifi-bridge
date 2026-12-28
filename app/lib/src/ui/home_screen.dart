import '../demo/demo_mode.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../controller.dart';
import '../l10n.dart';
import '../model.dart';
import '../services.dart';
import '../store.dart';
import '../theming.dart';
import 'brand.dart';
import 'add_screen.dart';
import 'bridge_actions.dart';
import 'bridge_session.dart';
import 'bridge_view.dart';
import 'common.dart';
import 'privacy_page.dart';
import 'tab_bar.dart';

class HomeScreen extends StatefulWidget {
  const HomeScreen({
    super.key,
    required this.services,
    required this.preferences,
    required this.onPreferences,
    this.onDemo,
  });

  /// Starts the in-memory demo (null inside the demo itself).
  final VoidCallback? onDemo;
  final Services services;
  final Preferences preferences;
  final ValueChanged<Preferences> onPreferences;

  @override
  State<HomeScreen> createState() => _HomeScreenState();
}

class _HomeScreenState extends State<HomeScreen> with WidgetsBindingObserver {
  List<Bridge>? _bridges;
  BridgeController? _controller;
  BridgeSession? _session;
  int _page = 0;
  bool _failed = false;
  bool _foreground = true;

  /// Another screen covers this one: no refresh behind it.
  bool _covered = false;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _load();
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    _session?.dispose();
    _controller?.dispose();
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    _foreground = state == AppLifecycleState.resumed;
    _resumeOrPause();
  }

  /// The shared pages of the selected bridge (settings, diagnostics, target); null while it has no channel for them.
  BridgeSession? _sessionOf() {
    final controller = _controller;
    final channel = controller?.liveChannel;
    if (controller == null || channel == null) return _session;
    if (_session?.channel != channel) {
      _session?.dispose();
      _session = BridgeSession.of(controller)?..foreground = _foreground;
    }
    return _session;
  }

  void _resumeOrPause() {
    _session?.foreground = _foreground;
    if (_foreground && !_covered) {
      _controller?.start();
    } else {
      _controller?.pause();
    }
  }

  Future<void> _load([String? select]) async {
    final services = widget.services;
    try {
      final list = await services.store.bridges();
      // Also for bridges that are not opened now.
      for (final b in list) {
        await services.store.retireLegacySession(b.id);
      }
      final wanted = select ?? await services.store.selected();
      final bridge =
          list.where((b) => b.id == wanted).firstOrNull ?? list.firstOrNull;
      if (!mounted) return;
      _session?.dispose();
      _session = null;
      _controller?.dispose();
      _controller = bridge == null
          ? null
          : BridgeController(
              bridge: bridge,
              gateway: services.gateway,
              store: services.store,
              widgets: services.widgets,
              now: services.now,
            );
      setState(() => _bridges = list);
      if (bridge != null) {
        await services.store.select(bridge.id);
        _setPage(_page);
        _resumeOrPause();
      }
      await services.widgets.publish(services.store);
    } catch (_) {
      if (mounted) setState(() => _failed = true);
    }
  }

  void _setPage(int page) {
    setState(() => _page = page);
    _controller
      ?..wantsDevices = page == AppTab.devices.index
      ..wantsSystem = page == AppTab.system.index
      ..refresh();
  }

  Future<T?> _open<T>(Widget screen) async {
    _covered = true;
    _resumeOrPause();
    final result = await Navigator.of(
      context,
    ).push<T>(MaterialPageRoute<T>(builder: (_) => screen));
    _covered = false;
    // the tab below picks the refresh up again; the page left may have changed what it shows
    if (mounted) _resumeOrPause();
    return result;
  }

  Future<void> _add() async {
    final id = await _open<String>(AddScreen(services: widget.services));
    if (mounted) await _load(id);
  }

  Future<void> _bridgeSettings() async {
    final s = S.of(context);
    final messenger = ScaffoldMessenger.of(context);
    final result = await _open<String>(
      BridgeSettingsScreen(
        services: widget.services,
        bridge: _controller!.bridge,
      ),
    );
    if (!mounted) return;
    if (result == 'unconfirmed') {
      messenger.showSnackBar(SnackBar(content: Text(s('signout.unconfirmed'))));
    }
    await _load();
  }

  Future<void> _removeBridge() async {
    final controller = _controller;
    if (controller == null) return;
    final s = S.of(context);
    final messenger = ScaffoldMessenger.of(context);
    final bridge = controller.bridge;
    if (!await confirm(
      context,
      s('edit.removeAsk', {'name': bridge.name}),
      s('edit.remove'),
    )) {
      return;
    }
    if (!mounted) return;
    try {
      final confirmed = await removeBridge(widget.services, bridge);
      if (!confirmed) {
        messenger.showSnackBar(
          SnackBar(content: Text(s('signout.unconfirmed'))),
        );
      }
    } catch (_) {
      messenger.showSnackBar(SnackBar(content: Text(s('edit.saveFailed'))));
    }
    // What is stored now is what is shown: the next bridge, or none.
    if (mounted) await _load();
  }

  Future<void> _signOut() async {
    final s = S.of(context);
    final messenger = ScaffoldMessenger.of(context);
    if (!await _controller!.signOut()) {
      messenger.showSnackBar(SnackBar(content: Text(s('signout.unconfirmed'))));
    }
  }

  void _chooseBridge() {
    final s = S.of(context);
    showModalBottomSheet<void>(
      context: context,
      showDragHandle: true,
      builder: (sheet) => SafeArea(
        child: ListView(
          shrinkWrap: true,
          children: [
            for (final b in _bridges!)
              ListTile(
                leading: const Icon(Icons.speaker),
                title: Text(b.name),
                subtitle: Text('${b.host}:${b.port}'),
                selected: b.id == _controller?.bridge.id,
                trailing: b.id == _controller?.bridge.id
                    ? const Icon(Icons.check)
                    : null,
                onTap: () {
                  Navigator.pop(sheet);
                  _load(b.id);
                },
              ),
            ListTile(
              leading: const Icon(Icons.add),
              title: Text(s('bridge.add')),
              onTap: () {
                Navigator.pop(sheet);
                _add();
              },
            ),
          ],
        ),
      ),
    );
  }

  void _appSettings() {
    showDialog<void>(
      context: context,
      builder: (_) => _AppSettings(
        preferences: widget.preferences,
        onChanged: widget.onPreferences,
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final s = S.of(context);
    final controller = _controller;
    final wide = MediaQuery.sizeOf(context).width >= 840;
    final destinations = [
      for (final tab in AppTab.values)
        (tab.icon, tab.selectedIcon, s(tab.label)),
    ];
    final title = controller == null
        ? Text(s('app'))
        : TextButton(
            key: const Key('bridgeSelector'),
            onPressed: _chooseBridge,
            child: Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                Flexible(
                  child: Text(
                    controller.bridge.name,
                    overflow: TextOverflow.ellipsis,
                    semanticsLabel:
                        '${s('bridge.select')}: ${controller.bridge.name}',
                    style: Theme.of(context).textTheme.titleLarge,
                  ),
                ),
                const Icon(Icons.expand_more),
              ],
            ),
          );
    Widget body;
    if (_failed) {
      body = Center(child: Text(s('storage.error')));
    } else if (_bridges == null) {
      body = const Center(child: CircularProgressIndicator());
    } else if (controller == null) {
      body = CardColumns(
        cards: [
          Section(
            title: s('empty.title'),
            icon: Icons.speaker,
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Text(s('empty.text')),
                const SizedBox(height: 16),
                FilledButton.icon(
                  onPressed: DemoMode.active ? null : _add,
                  icon: const Icon(Icons.add),
                  label: Text(s('bridge.add')),
                ),
                if (widget.onDemo != null) ...[
                  const SizedBox(height: 16),
                  Text(s('demo.try.text')),
                  const SizedBox(height: 8),
                  OutlinedButton.icon(
                    key: const Key('tryDemo'),
                    onPressed: widget.onDemo,
                    icon: const Icon(Icons.play_circle_outline),
                    label: Text(s('demo.try')),
                  ),
                ],
              ],
            ),
          ),
        ],
      );
    } else {
      body = BridgeView(
        key: ObjectKey(controller),
        controller: controller,
        page: _page,
        sessionOf: _sessionOf,
        open: _open,
      );
    }
    final brand = Theme.of(context).extension<Brand>()!;
    final appBar = AppBar(
      leading: const Center(child: BrandMark()),
      titleSpacing: 0,
      bottom: brand.rule
          ? PreferredSize(
              preferredSize: const Size.fromHeight(2),
              child: DecoratedBox(
                decoration: BoxDecoration(
                  gradient: LinearGradient(colors: brand.gradient),
                ),
                child: const SizedBox(height: 2, width: double.infinity),
              ),
            )
          : null,
      title: title,
      actions: [
        if (controller != null)
          IconButton(
            onPressed: controller.refresh,
            tooltip: s('refresh'),
            icon: const Icon(Icons.refresh),
          ),
        PopupMenuButton<String>(
          key: const Key('menu'),
          onSelected: (v) => switch (v) {
            'bridge' => _bridgeSettings(),
            'add' => _add(),
            'demo' => widget.onDemo?.call(),
            'remove' => _removeBridge(),
            'signout' => _signOut(),
            'privacy' => _open<void>(const PrivacyPage()),
            _ => _appSettings(),
          },
          itemBuilder: (_) => [
            // Not in the demo: these edit addresses, proxy passwords and sign-in of real bridges.
            if (controller != null && !DemoMode.active)
              PopupMenuItem(value: 'bridge', child: Text(s('bridge.settings'))),
            if (_bridges != null && !DemoMode.active)
              PopupMenuItem(value: 'add', child: Text(s('bridge.add'))),
            if (controller != null && !DemoMode.active) ...[
              PopupMenuItem(value: 'remove', child: Text(s('edit.remove'))),
              if (controller.signedIn)
                PopupMenuItem(value: 'signout', child: Text(s('signout'))),
            ],
            if (widget.onDemo != null)
              PopupMenuItem(value: 'demo', child: Text(s('demo.try'))),
            PopupMenuItem(value: 'app', child: Text(s('settings.title'))),
            PopupMenuItem(value: 'privacy', child: Text(s('privacy'))),
          ],
        ),
      ],
    );
    final navigation = controller != null;
    return Scaffold(
      appBar: appBar,
      body: SafeArea(
        child: Column(
          children: [
            RevocationBanner(services: widget.services),
            Expanded(child: _content(navigation, wide, destinations, body)),
          ],
        ),
      ),
      bottomNavigationBar: _bottom(navigation, wide),
    );
  }

  Widget _content(
    bool navigation,
    bool wide,
    List<(IconData, IconData, String)> destinations,
    Widget body,
  ) {
    return navigation && wide
        ? Row(
            children: [
              NavigationRail(
                selectedIndex: _page,
                onDestinationSelected: _setPage,
                labelType: NavigationRailLabelType.all,
                destinations: [
                  for (final d in destinations)
                    NavigationRailDestination(
                      icon: Icon(d.$1),
                      selectedIcon: Icon(d.$2),
                      label: Text(d.$3),
                    ),
                ],
              ),
              Expanded(child: body),
            ],
          )
        : body;
  }

  Widget? _bottom(bool navigation, bool wide) {
    return navigation && !wide
        ? AppTabBar(selected: _page, onSelect: _setPage)
        : null;
  }
}

class _AppSettings extends StatefulWidget {
  const _AppSettings({required this.preferences, required this.onChanged});
  final Preferences preferences;
  final ValueChanged<Preferences> onChanged;

  @override
  State<_AppSettings> createState() => _AppSettingsState();
}

class _AppSettingsState extends State<_AppSettings> {
  late Preferences _p = widget.preferences;

  void _set(Preferences p) {
    setState(() => _p = p);
    widget.onChanged(p);
  }

  Future<void> _import() async {
    final file = await showDialog<String>(
      context: context,
      builder: (_) => const _ImportTheme(),
    );
    if (file != null && mounted) _set(_p.imported(file));
  }

  Future<void> _export() async {
    final s = S.of(context);
    final file = ThemeSpec.resolve(_p.family, _p.custom).export();
    await showDialog<void>(
      context: context,
      builder: (context) => AlertDialog(
        title: Text(s('settings.export')),
        scrollable: true,
        content: SelectableText(file, key: const Key('themeFile')),
        actions: [
          TextButton(
            onPressed: DemoMode.active
                ? null // the demo never writes to the phone's clipboard
                : () => Clipboard.setData(ClipboardData(text: file)),
            child: Text(s('settings.copy')),
          ),
          TextButton(
            onPressed: () => Navigator.pop(context),
            child: Text(MaterialLocalizations.of(context).okButtonLabel),
          ),
        ],
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final s = S.of(context);
    Widget choice(
      String label,
      String value,
      Map<String, String> options,
      ValueChanged<String> onChanged,
    ) => Padding(
      padding: const EdgeInsets.only(bottom: 16),
      child: DropdownButtonFormField<String>(
        key: ValueKey('$label $value'),
        initialValue: value,
        isExpanded: true,
        decoration: InputDecoration(labelText: label),
        items: [
          for (final o in options.entries)
            DropdownMenuItem(value: o.key, child: Text(o.value)),
        ],
        onChanged: (v) => onChanged(v!),
      ),
    );
    return AlertDialog(
      title: Text(s('settings.title')),
      scrollable: true,
      content: Column(
        children: [
          choice(s('settings.family'), _p.family, {
            'spectrum': 'Spectrum',
            'classic': s('settings.classic'),
            if (_p.custom != null)
              'custom': ThemeSpec.resolve('custom', _p.custom).name,
          }, (v) => _set(_p.copyWith(family: v))),
          choice(s('settings.theme'), _p.theme, {
            'system': s('settings.system'),
            'light': s('settings.light'),
            'dark': s('settings.dark'),
          }, (v) => _set(_p.copyWith(theme: v))),
          choice(
            s('settings.language'),
            _p.language,
            {'system': s('settings.system'), 'de': 'Deutsch', 'en': 'English'},
            (v) => _set(_p.copyWith(language: v)),
          ),
          Wrap(
            spacing: 8,
            children: [
              TextButton(
                key: const Key('themeImport'),
                onPressed: _import,
                child: Text(s('settings.import')),
              ),
              TextButton(
                key: const Key('themeExport'),
                onPressed: _export,
                child: Text(s('settings.export')),
              ),
              TextButton(
                key: const Key('themeReset'),
                onPressed: () => _set(_p.resetTheme()),
                child: Text(s('settings.reset')),
              ),
            ],
          ),
          Text(s('settings.widgets')),
        ],
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.pop(context),
          child: Text(MaterialLocalizations.of(context).okButtonLabel),
        ),
      ],
    );
  }
}

/// Pasted theme text; it is only returned if it passes every check.
class _ImportTheme extends StatefulWidget {
  const _ImportTheme();

  @override
  State<_ImportTheme> createState() => _ImportThemeState();
}

class _ImportThemeState extends State<_ImportTheme> {
  final _text = TextEditingController();
  ThemeProblem? _problem;

  @override
  void dispose() {
    _text.dispose();
    super.dispose();
  }

  void _apply() {
    try {
      ThemeSpec.parse(_text.text);
      Navigator.pop(context, _text.text);
    } on ThemeRejected catch (e) {
      setState(() => _problem = e.problem);
    }
  }

  @override
  Widget build(BuildContext context) {
    final s = S.of(context);
    final problem = _problem;
    return AlertDialog(
      title: Text(s('settings.import')),
      scrollable: true,
      content: TextField(
        key: const Key('themeText'),
        controller: _text,
        minLines: 4,
        maxLines: 8,
        autocorrect: false,
        enableSuggestions: false,
        decoration: InputDecoration(
          labelText: s('settings.paste'),
          errorText: problem == null ? null : s('theme.${problem.name}'),
          errorMaxLines: 3,
        ),
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.pop(context),
          child: Text(MaterialLocalizations.of(context).cancelButtonLabel),
        ),
        TextButton(
          key: const Key('themeApply'),
          onPressed: _apply,
          child: Text(s('settings.apply')),
        ),
      ],
    );
  }
}
