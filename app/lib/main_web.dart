/// Web entry point of the shared Flutter UI (opt-in): served by the bridge
/// under /app/ (docs/FLUTTER_MIGRATION.md). The bridge's status, pairing,
/// diagnostics, system and playback-target pages with live data, through the
/// WebUI session (CSRF + Origin). The classic server-rendered pages stay: they
/// are the fallback and the home of every section not migrated yet.
///
///   flutter build web -t lib/main_web.dart --base-href /app/ --no-web-resources-cdn
library;

import 'package:flutter/material.dart';

import 'src/status_page/web_config_app.dart';
import 'src/target/web_channel.dart' as web;

void main() => runApp(
  WebConfigApp(
    start: web.startSession,
    navigate: web.navigate,
    replace: web.replace,
    logout: (channel) => web.logout((channel as web.WebChannel).csrf),
    channelFor: (csrf, lost) => web.WebChannel(csrf, onSessionLost: lost),
    theme: web.pageTheme(),
  ),
);
