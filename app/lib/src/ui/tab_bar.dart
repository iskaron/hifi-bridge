/// The four equal tabs of the app and their bar. Labels are always shown and shrink to fit before they are cut, so the longest
/// ("Einstellungen") stays readable on a small phone and with large text.
library;

import 'package:flutter/material.dart';

import '../l10n.dart';

enum AppTab {
  overview(Icons.home_outlined, Icons.home, 'nav.overview'),
  devices(Icons.smartphone_outlined, Icons.smartphone, 'nav.devices'),
  settings(Icons.tune_outlined, Icons.tune, 'nav.settings'),
  system(Icons.memory_outlined, Icons.memory, 'nav.system');

  const AppTab(this.icon, this.selectedIcon, this.label);
  final IconData icon;
  final IconData selectedIcon;
  final String label;
}

class AppTabBar extends StatelessWidget {
  const AppTabBar({super.key, required this.selected, required this.onSelect});
  final int selected;
  final ValueChanged<int> onSelect;

  @override
  Widget build(BuildContext context) {
    final s = S.of(context);
    final theme = Theme.of(context);
    final colors = theme.colorScheme;
    return Material(
      color: colors.surfaceContainerLow,
      shape: Border(top: BorderSide(color: colors.outlineVariant)),
      child: SafeArea(
        top: false,
        child: Semantics(
          container: true,
          child: Row(
            children: [
              for (final tab in AppTab.values)
                Expanded(
                  child: Semantics(
                    button: true,
                    selected: tab.index == selected,
                    label: s(tab.label),
                    excludeSemantics: true,
                    onTap: () => onSelect(tab.index),
                    child: InkWell(
                      key: ValueKey('tab-${tab.name}'),
                      onTap: () => onSelect(tab.index),
                      child: ConstrainedBox(
                        constraints: const BoxConstraints(minHeight: 64),
                        child: Padding(
                          padding: const EdgeInsets.symmetric(
                            horizontal: 2,
                            vertical: 8,
                          ),
                          child: Column(
                            mainAxisSize: MainAxisSize.min,
                            mainAxisAlignment: MainAxisAlignment.center,
                            children: [
                              Container(
                                width: 56,
                                height: 28,
                                decoration: BoxDecoration(
                                  color: tab.index == selected
                                      ? colors.secondaryContainer
                                      : null,
                                  borderRadius: BorderRadius.circular(14),
                                ),
                                child: Icon(
                                  tab.index == selected
                                      ? tab.selectedIcon
                                      : tab.icon,
                                  size: 22,
                                  color: tab.index == selected
                                      ? colors.onSecondaryContainer
                                      : colors.onSurfaceVariant,
                                ),
                              ),
                              const SizedBox(height: 4),
                              FittedBox(
                                fit: BoxFit.scaleDown,
                                child: Text(
                                  s(tab.label),
                                  maxLines: 1,
                                  style: theme.textTheme.labelMedium?.copyWith(
                                    fontWeight: tab.index == selected
                                        ? FontWeight.w700
                                        : FontWeight.w500,
                                    color: tab.index == selected
                                        ? colors.onSurface
                                        : colors.onSurfaceVariant,
                                  ),
                                ),
                              ),
                            ],
                          ),
                        ),
                      ),
                    ),
                  ),
                ),
            ],
          ),
        ),
      ),
    );
  }
}
