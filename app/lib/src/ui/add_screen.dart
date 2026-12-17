import 'dart:async';

import 'package:flutter/material.dart';

import '../discovery.dart';
import '../l10n.dart';
import '../model.dart';
import '../services.dart';
import '../store.dart';
import 'common.dart';

/// Pops the id of the added bridge.
class AddScreen extends StatefulWidget {
  const AddScreen({super.key, required this.services});
  final Services services;

  @override
  State<AddScreen> createState() => _AddScreenState();
}

class _AddScreenState extends State<AddScreen> {
  final _address = TextEditingController();
  StreamSubscription<List<FoundBridge>>? _subscription;
  List<FoundBridge> _found = const [];
  bool _discoveryFailed = false;
  bool _busy = false;
  String? _error;

  @override
  void initState() {
    super.initState();
    _subscription = widget.services.discovery.watch().listen(
      (list) => setState(() => _found = list),
      onError: (Object _) => setState(() => _discoveryFailed = true),
    );
  }

  @override
  void dispose() {
    _subscription?.cancel();
    _address.dispose();
    super.dispose();
  }

  Future<void> _add(String host, int port, String? name) async {
    if (_busy) return;
    final s = S.of(context);
    setState(() {
      _busy = true;
      _error = null;
    });
    String? error;
    try {
      final pin = await widget.services.gateway.probe(host, port);
      if (!mounted) return;
      if (pin.kind != PinKind.system &&
          !await confirmTrust(context, '$host:$port', pin)) {
        return;
      }
      final store = widget.services.store;
      final known = await store.bridges();
      if (known.any(
        (b) => pin.kind == PinKind.system
            ? b.host == host && b.port == port
            : b.pin.sameAs(pin),
      )) {
        error = s('add.duplicate');
      } else {
        final bridge = Bridge(
          id: DateTime.now().microsecondsSinceEpoch.toString(),
          name: _shortName(name) ?? host,
          host: host,
          port: port,
          pin: pin,
        );
        await store.save(bridge);
        await widget.services.widgets.publish(store);
        if (mounted) Navigator.of(context).pop(bridge.id);
      }
    } catch (_) {
      error = s('add.noConnection', {'address': '$host:$port'});
    } finally {
      if (mounted) {
        setState(() {
          _busy = false;
          _error = error;
        });
      }
    }
  }

  /// "Hi-Fi Bridge (Kitchen)" becomes "Kitchen".
  String? _shortName(String? name) =>
      name == null ? null : RegExp(r'\((.+)\)').firstMatch(name)?[1] ?? name;

  void _addManual() {
    final a = Address.parse(_address.text);
    if (a == null) {
      setState(() => _error = S.of(context)('add.badAddress'));
      return;
    }
    _add(a.host, a.port, null);
  }

  @override
  Widget build(BuildContext context) {
    final s = S.of(context);
    final theme = Theme.of(context);
    return Scaffold(
      appBar: AppBar(title: Text(s('bridge.add'))),
      body: SafeArea(
        child: CardColumns(
          top: [
            if (_busy) const LinearProgressIndicator(),
            if (_error != null)
              Semantics(
                liveRegion: true,
                child: Text(
                  _error!,
                  style: TextStyle(color: theme.colorScheme.error),
                ),
              ),
          ],
          cards: [
            Section(
              title: s('add.found'),
              icon: Icons.wifi_find,
              child: Column(
                children: [
                  if (_found.isEmpty)
                    Text(
                      s(_discoveryFailed ? 'add.noDiscovery' : 'add.searching'),
                    ),
                  for (final f in _found)
                    ListTile(
                      contentPadding: EdgeInsets.zero,
                      leading: const Icon(Icons.speaker),
                      title: Text(f.name),
                      subtitle: Text('${f.host}:${f.port}'),
                      trailing: const Icon(Icons.chevron_right),
                      onTap: () => _add(f.host, f.port, f.name),
                    ),
                ],
              ),
            ),
            Section(
              title: s('add.manual'),
              icon: Icons.keyboard,
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  TextField(
                    key: const Key('address'),
                    controller: _address,
                    keyboardType: TextInputType.url,
                    autocorrect: false,
                    decoration: InputDecoration(
                      labelText: s('add.address'),
                      hintText: '192.168.1.20',
                    ),
                    onSubmitted: (_) => _addManual(),
                  ),
                  const SizedBox(height: 12),
                  FilledButton(
                    onPressed: _busy ? null : _addManual,
                    child: Text(s('add.connect')),
                  ),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}

/// Name, address and proxy sign-in of one bridge. Pops 'removed' or 'saved'.
class BridgeSettingsScreen extends StatefulWidget {
  const BridgeSettingsScreen({
    super.key,
    required this.services,
    required this.bridge,
  });
  final Services services;
  final Bridge bridge;

  @override
  State<BridgeSettingsScreen> createState() => _BridgeSettingsScreenState();
}

class _BridgeSettingsScreenState extends State<BridgeSettingsScreen> {
  late final _name = TextEditingController(text: widget.bridge.name);
  late final _address = TextEditingController(
    text:
        '${widget.bridge.host.contains(':') ? '[${widget.bridge.host}]' : widget.bridge.host}:${widget.bridge.port}',
  );
  final _user = TextEditingController();
  final _password = TextEditingController();
  String? _error;
  bool _busy = false;
  bool _storedProxy = false;

  @override
  void initState() {
    super.initState();
    // The stored password is never put into the field: an empty field keeps
    // it for this address only.
    widget.services.store.proxy(widget.bridge.id).then((p) {
      if (p == null || !mounted) return;
      _user.text = p.user;
      setState(() => _storedProxy = true);
    });
  }

  @override
  void dispose() {
    for (final c in [_name, _address, _user, _password]) {
      c.dispose();
    }
    super.dispose();
  }

  Future<void> _save() async {
    final a = Address.parse(_address.text);
    if (a == null) {
      setState(() => _error = S.of(context)('add.badAddress'));
      return;
    }
    final store = widget.services.store;
    final name = _name.text.trim();
    // The pin stays: nothing is sent unless the new address proves it.
    await store.save(
      widget.bridge.copyWith(
        name: name.isEmpty ? a.host : name,
        host: a.host,
        port: a.port,
      ),
    );
    // Saving another address dropped the stored login: only a password entered
    // now goes there.
    final kept = await store.proxy(widget.bridge.id);
    final password = _password.text.isEmpty ? kept?.password : _password.text;
    await store.setProxy(
      widget.bridge.id,
      _user.text.isEmpty || password == null
          ? null
          : ProxyLogin(_user.text, password),
    );
    await widget.services.widgets.publish(store);
    if (mounted) Navigator.of(context).pop('saved');
  }

  Future<void> _remove() async {
    final s = S.of(context);
    if (!await confirm(
      context,
      s('edit.removeAsk', {'name': widget.bridge.name}),
      s('edit.remove'),
    )) {
      return;
    }
    setState(() => _busy = true);
    final confirmed = await widget.services.gateway.signOut(widget.bridge);
    await widget.services.store.remove(widget.bridge.id);
    await widget.services.widgets.publish(widget.services.store);
    if (mounted) {
      Navigator.of(context).pop(confirmed ? 'removed' : 'unconfirmed');
    }
  }

  @override
  Widget build(BuildContext context) {
    final s = S.of(context);
    final colors = Theme.of(context).colorScheme;
    return Scaffold(
      appBar: AppBar(title: Text(s('bridge.settings'))),
      body: SafeArea(
        child: CardColumns(
          top: [
            if (_busy) const LinearProgressIndicator(),
            if (_error != null)
              Text(_error!, style: TextStyle(color: colors.error)),
          ],
          cards: [
            Section(
              child: Column(
                children: [
                  TextField(
                    controller: _name,
                    decoration: InputDecoration(labelText: s('edit.name')),
                  ),
                  const SizedBox(height: 12),
                  TextField(
                    controller: _address,
                    autocorrect: false,
                    keyboardType: TextInputType.url,
                    decoration: InputDecoration(labelText: s('edit.address')),
                  ),
                ],
              ),
            ),
            Section(
              title: s('edit.proxy'),
              icon: Icons.vpn_lock,
              child: Column(
                children: [
                  Text(s('edit.proxyHelp')),
                  const SizedBox(height: 12),
                  TextField(
                    key: const Key('proxyUser'),
                    controller: _user,
                    autocorrect: false,
                    decoration: InputDecoration(labelText: s('edit.user')),
                  ),
                  const SizedBox(height: 12),
                  TextField(
                    key: const Key('proxyPassword'),
                    controller: _password,
                    obscureText: true,
                    autocorrect: false,
                    enableSuggestions: false,
                    decoration: InputDecoration(
                      labelText: s('edit.proxyPassword'),
                      helperText: _storedProxy ? s('edit.proxyKeep') : null,
                      helperMaxLines: 4,
                    ),
                  ),
                ],
              ),
            ),
            FilledButton(
              key: const Key('saveBridge'),
              onPressed: _busy ? null : _save,
              child: Text(s('save')),
            ),
            OutlinedButton.icon(
              onPressed: _busy ? null : _remove,
              icon: const Icon(Icons.delete_outline),
              label: Text(s('edit.remove')),
            ),
          ],
        ),
      ),
    );
  }
}
