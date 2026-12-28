# Working from an offline package

**Read this when** the course comes as an `.imscc` file, with no connection to Canvas.

## Offline mode (v1.7)

Tools read Canvas's copy, `canvas-copy/` (from `canvas_sync --pull` or `offline_import` of a
`.imscc`) and run identically online/offline. Offline, the `.imscc` is what goes back
to Canvas; `canvas-copy/` is the working folder. `imscc_record` patches your edits there back
into the sidecar `.imscc` faithfully (quiz questions / files / LTI preserved
byte-for-byte) for re-import via the Canvas UI.
