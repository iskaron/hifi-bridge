import 'package:flutter/material.dart';

import '../l10n.dart';

/// Available before pairing, even when both the bridge and internet are offline.
class PrivacyPage extends StatelessWidget {
  const PrivacyPage({super.key});

  @override
  Widget build(BuildContext context) {
    final s = S.of(context);
    final language = s.german ? 'de' : 'en';
    final bundle = DefaultAssetBundle.of(context);
    return Scaffold(
      appBar: AppBar(title: Text(s('privacy'))),
      body: SafeArea(
        child: FutureBuilder<String>(
          future: bundle.loadString('legal/$language/privacy.md'),
          builder: (context, snapshot) {
            if (snapshot.hasError) {
              return Center(child: Text(s('privacy.failed')));
            }
            if (!snapshot.hasData) {
              return const Center(child: CircularProgressIndicator());
            }
            return _PolicyText(snapshot.requireData);
          },
        ),
      ),
    );
  }
}

class _PolicyText extends StatelessWidget {
  const _PolicyText(this.source);

  final String source;

  @override
  Widget build(BuildContext context) {
    final style = Theme.of(context).textTheme;
    // The title is in the app bar. The source shared with Pages uses only
    // level-two headings and paragraphs separated by blank lines.
    final blocks = source.trim().split(RegExp(r'\r?\n\r?\n'));
    return SingleChildScrollView(
      padding: const EdgeInsets.all(20),
      child: Center(
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 680),
          child: SelectionArea(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                for (final block in blocks)
                  if (!block.startsWith('# '))
                    Padding(
                      padding: const EdgeInsets.only(bottom: 16),
                      child: block.startsWith('## ')
                          ? Semantics(
                              header: true,
                              child: Text(
                                block.substring(3),
                                style: style.titleLarge,
                              ),
                            )
                          : Text(block, style: style.bodyLarge),
                    ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
