import 'package:flutter/material.dart';

/// The permanent demo notice, shown above every screen while the demo runs, with the way out.
class DemoBanner extends StatelessWidget {
  const DemoBanner({super.key, required this.german, required this.onExit});
  final bool german;
  final VoidCallback onExit;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    return Material(
      color: scheme.tertiaryContainer,
      child: SafeArea(
        bottom: false,
        child: Padding(
          padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 4),
          child: Row(
            children: [
              Icon(
                Icons.science_outlined,
                size: 18,
                color: scheme.onTertiaryContainer,
              ),
              const SizedBox(width: 8),
              Expanded(
                child: Text(
                  german
                      ? 'Demo-Modus: simulierte Bridge, nichts Echtes wird verbunden, gesendet oder gespeichert.'
                      : 'Demo mode: simulated bridge, nothing real is connected, sent or saved.',
                  key: const Key('demoBanner'),
                  style: TextStyle(
                    fontSize: 12,
                    color: scheme.onTertiaryContainer,
                    decoration: TextDecoration.none,
                  ),
                ),
              ),
              TextButton(
                key: const Key('exitDemo'),
                onPressed: onExit,
                child: Text(german ? 'Demo beenden' : 'Exit demo'),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
