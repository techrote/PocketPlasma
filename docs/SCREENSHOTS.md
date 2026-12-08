# Studio and Stage screenshots

These are direct browser screenshots of the running PocketPlasma application. The colour field is produced by the genuine Python/Pyodide, ANSI and regular DOM xterm pipeline, with simulated motion and local runtime assets. The images illustrate the interface; they are not physical board, terminal-host or performance evidence.

## Studio workspace

The fitted desktop workspace keeps the field beside composition and motion controls. The donor toolbar still exposes Keybed, Modulation, LUT, point size, background and frame-rate settings. Recording, presets, matrix setup and diagnostics continue in the scrollable Studio panel.

![Live Vortex garden field beside PocketPlasma Studio controls](images/studio-desktop.png)

## Stage view

Stage expands the field and collapses Studio into a small header with a visible **Exit stage** button. The **+** button reopens the controls. The donor toolbar remains available at the top.

![PocketPlasma Stage view with an explicit Exit stage button and collapsed controls](images/studio-stage.png)

## Capture provenance

Both PNGs came directly from Chromium headless screenshots on **8 December 2026**, without image generation, compositing or retouching. The [capture record](images/capture.json) contains the timestamps, source manifest and image SHA-256 digests.

| Setting | Desktop Studio | Stage |
|---|---|---|
| Browser viewport | 1440 × 960 CSS pixels | 1440 × 960 CSS pixels |
| Device pixel ratio | 1 | 1 |
| Composition | Vortex garden | Vortex garden |
| Motion source | Manual simulator | Manual simulator |
| Roll / pitch / twist rate | 18° / −12° / 75°/s | 18° / −12° / 75°/s |
| Field scale | 1.15× | 1.15× |
| Observed point size | 24 | 25 after Stage fitting |
| Capture time (UTC) | 03:25:53 | 03:25:54 |

The browser was Chromium **151.0.7922.34**, using the regular DOM renderer. No external requests or page errors were observed during this brief screenshot session. Animation continues between images, so their field phases differ.

The clean local capture checkout was `65f38c38243a7ea29041f11b91be78a1cd7d1cfc`, with committed tree `26a18299ad2dd8e1cb74a7e1293ea89abed67d83`. The unchanged PlasmaTerm donor was `dfad2ddbdaa62438194a771ad4086ed1c2cfbff0`. These identifiers describe the capture source; later documentation and qualification commits can have different identifiers.

For operation, see [Studio](STUDIO.md) and [Quickstart](QUICKSTART.md). For executed tests and outstanding physical gates, see [Acceptance](ACCEPTANCE.md).
