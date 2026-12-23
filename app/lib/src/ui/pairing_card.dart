/// Pairing window and the number-comparison request of a phone: one implementation for the Overview and the Phones tab. The window is
/// opened or closed directly; the answer shown is what the bridge reports afterwards, not what was tapped.
library;

import 'package:flutter/material.dart';

import '../controller.dart';
import '../l10n.dart';
import '../status.dart';
import 'common.dart';

class PairingCard extends StatefulWidget {
  const PairingCard({super.key, required this.controller});
  final BridgeController controller;

  @override
  State<PairingCard> createState() => _PairingCardState();
}

class _PairingCardState extends State<PairingCard> {
  /// The last outcome, as the bridge reported it after the action; null before any.
  String? _result;
  bool _resultIsError = false;

  BridgeController get c => widget.controller;

  Future<void> _toggle() async {
    final wanted = !c.status!.pairing.open;
    final s = S.of(context);
    setState(() => _result = null);
    await c.setPairing(wanted);
    if (!mounted) return;
    final now = c.status?.pairing;
    final error = c.actionError;
    setState(() {
      if (error != null) {
        _resultIsError = true;
        _result = s.error(error);
      } else if (now == null || now.open != wanted) {
        // The bridge answered, but did not do it (or the picture is gone): say what it reports, with its reason if it has one.
        _resultIsError = true;
        _result = now?.refusal == null
            ? s(wanted ? 'pairing.notOpened' : 'pairing.notClosed')
            : s.bridge('refused', now!.refusal!);
      } else {
        _resultIsError = false;
        _result = s(wanted ? 'pairing.nowOpen' : 'pairing.nowClosed');
      }
    });
  }

  @override
  Widget build(BuildContext context) {
    final s = S.of(context);
    final colors = Theme.of(context).colorScheme;
    final status = c.status!;
    final pairing = status.pairing;
    final busy = c.busy.contains('pairing');
    final enabled = c.controlsEnabled && !busy;
    return Section(
      title: s('pairing.title'),
      icon: Icons.bluetooth_searching,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Semantics(
            liveRegion: true,
            child: Text(
              pairing.open
                  ? s('pairing.open', {
                      'name': status.name ?? '',
                      's': pairing.remainingS,
                    })
                  : s('pairing.closed'),
            ),
          ),
          if (pairing.open) ...[
            const SizedBox(height: 8),
            const LinearProgressIndicator(),
          ],
          const SizedBox(height: 12),
          FilledButton.icon(
            key: const Key('pairingButton'),
            onPressed: enabled ? _toggle : null,
            icon: busy
                ? const SizedBox.square(
                    dimension: 18,
                    child: CircularProgressIndicator(strokeWidth: 2),
                  )
                : Icon(pairing.open ? Icons.close : Icons.add),
            label: Text(s(pairing.open ? 'pairing.stop' : 'pairing.start')),
          ),
          if (_result != null)
            Padding(
              padding: const EdgeInsets.only(top: 8),
              child: Semantics(
                liveRegion: true,
                child: Text(
                  _result!,
                  key: const Key('pairingResult'),
                  style: TextStyle(
                    color: _resultIsError ? colors.error : colors.primary,
                  ),
                ),
              ),
            ),
        ],
      ),
    );
  }
}

/// A phone asks to pair: the owner compares the numbers and allows or denies.
class PairingRequestCard extends StatelessWidget {
  const PairingRequestCard({
    super.key,
    required this.controller,
    required this.request,
  });
  final BridgeController controller;
  final PairingRequest request;

  @override
  Widget build(BuildContext context) {
    final s = S.of(context);
    final theme = Theme.of(context);
    final can =
        controller.controlsEnabled && !controller.busy.contains('confirm');
    final r = request;
    return Semantics(
      liveRegion: true,
      child: Card(
        color: theme.colorScheme.tertiaryContainer,
        child: Padding(
          padding: const EdgeInsets.all(20),
          child: Column(
            children: [
              Text(
                s('pairing.request', {'device': r.name}),
                textAlign: TextAlign.center,
              ),
              Padding(
                padding: const EdgeInsets.symmetric(vertical: 16),
                child: Text(
                  r.code,
                  style: theme.textTheme.displayMedium?.copyWith(
                    letterSpacing: 4,
                  ),
                ),
              ),
              Wrap(
                spacing: 12,
                runSpacing: 8,
                alignment: WrapAlignment.center,
                children: [
                  FilledButton(
                    onPressed: can
                        ? () => controller.confirmPairing(r.id, true)
                        : null,
                    child: Text(s('pairing.allow')),
                  ),
                  OutlinedButton(
                    onPressed: can
                        ? () => controller.confirmPairing(r.id, false)
                        : null,
                    child: Text(s('pairing.deny')),
                  ),
                ],
              ),
            ],
          ),
        ),
      ),
    );
  }
}
