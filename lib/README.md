# Flutter app (Windows + Android)

Created in Stage 6 (UI) and Stage 7 (Android capture), with this layout:

```
lib/
  models/     Dart mirrors of ocr_service/domain/models.py
  services/   HTTP client for the local service
  providers/  provider status and consent state (UI side only, no SDK calls)
  screens/
  widgets/
  exports/
  utils/
```

No Flutter code is committed yet: the Flutter SDK was not available in the
build environment, and the spec forbids unverified dependencies.
