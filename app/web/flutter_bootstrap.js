{{flutter_js}}
{{flutter_build_config}}

// Web build of the shared configuration, served by the bridge under /app/ (no internet access there):
// CanvasKit from this build, the engine's default font from fallback-fonts/ (see fallback-fonts/README.md), no service worker
// (a cached old configuration page must never be shown).
_flutter.loader.load({
  config: {
    canvasKitBaseUrl: "canvaskit/",
    fontFallbackBaseUrl: "fallback-fonts/",
  },
});
