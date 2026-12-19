import 'package:flutter/material.dart';

import '../l10n.dart';
import '../model.dart';
import '../services.dart';
import '../store.dart';
import '../theming.dart';
import 'brand.dart';

ThemeData appTheme(Brightness brightness, [ThemeSpec? spec]) {
  final theme = spec ?? ThemeSpec.builtIn('spectrum');
  Color t(String name) => theme.token(brightness, name);
  final scheme =
      ColorScheme.fromSeed(
        seedColor: t('accent'),
        brightness: brightness,
      ).copyWith(
        primary: t('accent'),
        onPrimary: t('accent-ink'),
        primaryContainer: t('accent-soft'),
        onPrimaryContainer: t('ink'),
        secondaryContainer: t('accent-soft'),
        onSecondaryContainer: t('ink'),
        surface: t('bg'),
        onSurface: t('ink'),
        onSurfaceVariant: t('muted'),
        surfaceContainerLow: t('surface'),
        surfaceContainer: t('surface'),
        surfaceContainerHigh: t('surface'),
        surfaceContainerHighest: t('raised'),
        outlineVariant: t('line'),
        error: t('danger'),
      );
  final base = ThemeData(colorScheme: scheme);
  TextStyle? serif(TextStyle? style) =>
      theme.serifHeadings ? style?.copyWith(fontFamily: 'serif') : style;
  final text = base.textTheme;
  return base.copyWith(
    textTheme: text.copyWith(
      displayMedium: serif(text.displayMedium),
      headlineSmall: serif(text.headlineSmall),
      titleLarge: serif(text.titleLarge),
      titleMedium: serif(text.titleMedium),
    ),
    scaffoldBackgroundColor: scheme.surface,
    cardTheme: CardThemeData(
      elevation: 0,
      color: scheme.surfaceContainerHigh,
      margin: EdgeInsets.zero,
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(24)),
    ),
    inputDecorationTheme: const InputDecorationTheme(
      border: OutlineInputBorder(
        borderRadius: BorderRadius.all(Radius.circular(16)),
      ),
    ),
    extensions: [
      Brand(
        gradient: theme.gradient,
        tile: theme.tile,
        rule: !theme.serifHeadings,
      ),
    ],
  );
}

String clockTime(BuildContext context, DateTime at) =>
    MaterialLocalizations.of(context).formatTimeOfDay(
      TimeOfDay.fromDateTime(at),
      alwaysUse24HourFormat: MediaQuery.of(context).alwaysUse24HourFormat,
    );

/// A titled card.
class Section extends StatelessWidget {
  const Section({super.key, this.title, this.icon, required this.child});
  final String? title;
  final IconData? icon;
  final Widget child;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(20),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            if (title != null) ...[
              Row(
                children: [
                  if (icon != null) ...[
                    Icon(icon, color: theme.colorScheme.primary),
                    const SizedBox(width: 12),
                  ],
                  Expanded(
                    child: Semantics(
                      header: true,
                      child: Text(title!, style: theme.textTheme.titleMedium),
                    ),
                  ),
                ],
              ),
              const SizedBox(height: 12),
            ],
            child,
          ],
        ),
      ),
    );
  }
}

/// One scrolling column on phones, two on wide screens; content stays readable.
class CardColumns extends StatelessWidget {
  const CardColumns({
    super.key,
    this.top = const [],
    required this.cards,
    this.onRefresh,
  });
  final List<Widget> top;
  final List<Widget> cards;
  final Future<void> Function()? onRefresh;

  @override
  Widget build(BuildContext context) {
    final list = LayoutBuilder(
      builder: (context, box) {
        final two = box.maxWidth >= 720 && cards.length > 1;
        Widget column(Iterable<Widget> items) => Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            for (final w in items)
              Padding(padding: const EdgeInsets.only(bottom: 12), child: w),
          ],
        );
        return ListView(
          physics: const AlwaysScrollableScrollPhysics(),
          padding: const EdgeInsets.fromLTRB(16, 8, 16, 32),
          children: [
            Center(
              child: ConstrainedBox(
                constraints: const BoxConstraints(maxWidth: 1100),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    column(top),
                    if (two)
                      Row(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Expanded(child: column(_every(0))),
                          const SizedBox(width: 12),
                          Expanded(child: column(_every(1))),
                        ],
                      )
                    else
                      column(cards),
                  ],
                ),
              ),
            ),
          ],
        );
      },
    );
    return onRefresh == null
        ? list
        : RefreshIndicator(onRefresh: onRefresh!, child: list);
  }

  Iterable<Widget> _every(int offset) => [
    for (var i = offset; i < cards.length; i += 2) cards[i],
  ];
}

Future<bool> confirm(
  BuildContext context,
  String question,
  String action,
) async {
  final s = S.of(context);
  return await showDialog<bool>(
        context: context,
        builder: (context) => AlertDialog(
          content: Text(question),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(context, false),
              child: Text(s('cancel')),
            ),
            FilledButton(
              onPressed: () => Navigator.pop(context, true),
              child: Text(action),
            ),
          ],
        ),
      ) ??
      false;
}

/// The explicit certificate warning. Returns true only when the owner accepts.
Future<bool> confirmTrust(
  BuildContext context,
  String address,
  TrustPin pin,
) async {
  final s = S.of(context);
  final accepted = await showDialog<bool>(
    context: context,
    barrierDismissible: false,
    builder: (context) => AlertDialog(
      icon: const Icon(Icons.gpp_maybe_outlined),
      title: Text(s('trust.title')),
      scrollable: true,
      content: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(s('trust.warning', {'address': address})),
          const SizedBox(height: 12),
          Text(s('trust.${pin.kind.name}')),
          const SizedBox(height: 12),
          const Text('SHA-256'),
          SelectableText(
            pin.sha256,
            style: const TextStyle(fontFamily: 'monospace'),
          ),
        ],
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.pop(context, false),
          child: Text(s('cancel')),
        ),
        FilledButton(
          onPressed: () => Navigator.pop(context, true),
          child: Text(s('trust.accept')),
        ),
      ],
    ),
  );
  return accepted ?? false;
}

/// The durable warning for tokens that the bridge did not confirm as revoked.
/// It stays on screen, over a removed bridge too, until the owner dismisses it;
/// a failed dismissal says so and keeps the warning. [only] limits it to one
/// bridge.
class RevocationBanner extends StatefulWidget {
  const RevocationBanner({super.key, required this.services, this.only});
  final Services services;
  final String? only;

  @override
  State<RevocationBanner> createState() => _RevocationBannerState();
}

class _RevocationBannerState extends State<RevocationBanner> {
  Map<String, String> _pending = {};
  final _failed = <String>{};
  final _dismissing = <String>{};
  int _loads = 0;

  BridgeStore get _store => widget.services.store;

  @override
  void initState() {
    super.initState();
    _store.revocationChanges.addListener(_load);
    _load();
  }

  @override
  void dispose() {
    _store.revocationChanges.removeListener(_load);
    super.dispose();
  }

  Future<void> _load() async {
    final load = ++_loads;
    Map<String, String> pending;
    try {
      pending = await _store.pendingRevocations(await _store.bridges());
    } on Object {
      pending = await _store.pendingRevocations(const []);
    }
    // Only the newest answer counts.
    if (!mounted || load != _loads) return;
    setState(() => _pending = pending);
  }

  Future<void> _dismiss(String id) async {
    if (!_dismissing.add(id)) return;
    setState(() => _failed.remove(id));
    try {
      await _store.acknowledgeRevocation(id);
    } on Object {
      // The note is still stored: the warning stays and says why.
      if (mounted) setState(() => _failed.add(id));
    }
    _dismissing.remove(id);
    await _load();
  }

  @override
  Widget build(BuildContext context) {
    final s = S.of(context);
    final colors = Theme.of(context).colorScheme;
    final ids = [
      for (final id in _pending.keys)
        if (widget.only == null || widget.only == id) id,
    ];
    if (ids.isEmpty) return const SizedBox.shrink();
    return ConstrainedBox(
      constraints: BoxConstraints(
        maxHeight: MediaQuery.sizeOf(context).height * 0.4,
      ),
      child: SingleChildScrollView(
        child: Column(
          children: [
            for (final id in ids)
              Semantics(
                liveRegion: true,
                child: Card(
                  key: Key('revocation:$id'),
                  color: colors.errorContainer,
                  child: ListTile(
                    leading: const Icon(Icons.warning_amber_outlined),
                    title: Text(
                      s('revoke.title', {
                        'name': _pending[id]!.isEmpty ? id : _pending[id]!,
                      }),
                    ),
                    subtitle: Text(
                      _failed.contains(id)
                          ? '${s('revoke.ackFailed')}\n${s('signout.unconfirmed')}'
                          : s('signout.unconfirmed'),
                    ),
                    isThreeLine: true,
                    trailing: TextButton(
                      key: Key('ackRevocation:$id'),
                      onPressed: _dismissing.contains(id)
                          ? null
                          : () => _dismiss(id),
                      child: Text(s('revoke.dismiss')),
                    ),
                  ),
                ),
              ),
          ],
        ),
      ),
    );
  }
}
