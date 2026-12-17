import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';

import 'src/discovery.dart';
import 'src/gateway.dart';
import 'src/services.dart';
import 'src/store.dart';
import 'src/theming.dart';
import 'src/ui/common.dart';
import 'src/ui/home_screen.dart';
import 'src/widget_sync.dart';

void main() {
  final store = BridgeStore(const SecureKeyValueStore());
  runApp(
    HifiBridgeApp(
      services: Services(
        store: store,
        discovery: NsdDiscovery(),
        gateway: HttpsGateway(store),
        widgets: const ChannelWidgetSync(),
      ),
    ),
  );
}

class HifiBridgeApp extends StatefulWidget {
  const HifiBridgeApp({super.key, required this.services});

  final Services services;

  @override
  State<HifiBridgeApp> createState() => _HifiBridgeAppState();
}

class _HifiBridgeAppState extends State<HifiBridgeApp> {
  Preferences _preferences = const Preferences();

  @override
  void initState() {
    super.initState();
    widget.services.store.preferences().then((p) {
      if (!mounted) return;
      setState(() => _preferences = p);
      _themeWidgets(p);
    }, onError: (Object _) {});
  }

  void _setPreferences(Preferences p) {
    setState(() => _preferences = p);
    widget.services.store.setPreferences(p);
    _themeWidgets(p);
  }

  void _themeWidgets(Preferences p) => widget.services.widgets.theme(
    ThemeSpec.resolve(p.family, p.custom).widgetPalette(p.theme),
  );

  @override
  Widget build(BuildContext context) {
    final language = _preferences.language;
    final spec = ThemeSpec.resolve(_preferences.family, _preferences.custom);
    return MaterialApp(
      title: 'Hi-Fi Bridge',
      debugShowCheckedModeBanner: false,
      theme: appTheme(Brightness.light, spec),
      darkTheme: appTheme(Brightness.dark, spec),
      themeMode: switch (_preferences.theme) {
        'light' => ThemeMode.light,
        'dark' => ThemeMode.dark,
        _ => ThemeMode.system,
      },
      locale: language == 'system' ? null : Locale(language),
      // English is first: it is the fallback for other phone languages.
      supportedLocales: const [Locale('en'), Locale('de')],
      localizationsDelegates: GlobalMaterialLocalizations.delegates,
      home: HomeScreen(
        services: widget.services,
        preferences: _preferences,
        onPreferences: _setPreferences,
      ),
    );
  }
}
