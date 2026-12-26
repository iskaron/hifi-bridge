import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';

import 'src/demo/demo_banner.dart';
import 'src/demo/demo_mode.dart';
import 'src/demo/demo_services.dart';
import 'src/discovery.dart';
import 'src/status_page/files.dart' show demoFiles;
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

  /// The demo (lib/src/demo): its own in-memory services and preferences. The real ones are not touched while it runs, and it is gone
  /// when the app restarts.
  Services? _demo;
  Preferences _demoPreferences = const Preferences();

  Future<void> _enterDemo() async {
    final demo = await createDemoServices();
    if (!mounted) return;
    DemoMode.active = true;
    demoFiles = const DemoFiles();
    setState(() {
      _demo = demo;
      _demoPreferences = _preferences;
    });
  }

  @override
  void dispose() {
    DemoMode.active = false;
    demoFiles = null;
    super.dispose();
  }

  final _navigator = GlobalKey<NavigatorState>();

  /// From any sub-page or dialog straight to the real home screen: everything above the home route is closed first.
  void _exitDemo() {
    _navigator.currentState?.popUntil((route) => route.isFirst);
    DemoMode.active = false;
    demoFiles = null;
    setState(() => _demo = null);
  }

  void _setDemoPreferences(Preferences p) =>
      setState(() => _demoPreferences = p);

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
    final demo = _demo;
    final preferences = demo == null ? _preferences : _demoPreferences;
    final language = preferences.language;
    final spec = ThemeSpec.resolve(preferences.family, preferences.custom);
    return MaterialApp(
      navigatorKey: _navigator,
      title: 'Hi-Fi Bridge',
      debugShowCheckedModeBanner: false,
      theme: appTheme(Brightness.light, spec),
      darkTheme: appTheme(Brightness.dark, spec),
      themeMode: switch (preferences.theme) {
        'light' => ThemeMode.light,
        'dark' => ThemeMode.dark,
        _ => ThemeMode.system,
      },
      locale: language == 'system' ? null : Locale(language),
      // English is first: it is the fallback for other phone languages.
      supportedLocales: const [Locale('en'), Locale('de')],
      localizationsDelegates: GlobalMaterialLocalizations.delegates,
      builder: (context, child) => demo == null
          ? child!
          : Column(
              children: [
                DemoBanner(
                  german:
                      (Localizations.maybeLocaleOf(context) ??
                              WidgetsBinding
                                  .instance
                                  .platformDispatcher
                                  .locales
                                  .first)
                          .languageCode ==
                      'de',
                  onExit: _exitDemo,
                ),
                Expanded(child: child!),
              ],
            ),
      home: HomeScreen(
        key: ObjectKey(demo ?? widget.services),
        services: demo ?? widget.services,
        preferences: preferences,
        onPreferences: demo == null ? _setPreferences : _setDemoPreferences,
        onDemo: demo == null ? _enterDemo : null,
      ),
    );
  }
}
