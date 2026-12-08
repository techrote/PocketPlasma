# Offline evaluator and source custody

PocketPlasma's browser evaluator bundles Python 3.14.10 for Windows x64, the
pinned PlasmaTerm source, Pyodide 0.28.2, xterm 6.0.0 and addon-fit 0.11.0. It
runs without a board. The repository's separate ASCIIomium and physical device
acceptance gates still apply.

The Python pin was reviewed on 2026-12-08 against the official
[Python 3.14.10 release](https://www.python.org/downloads/release/python-31410/),
a maintained bugfix release with current Windows binaries. The ZIP must match
its published SHA256, and the Windows gate executes that exact embedded
interpreter before checking the bridge imports and local HTTP startup.

## Build and launch locally

```powershell
python tools/local_assets.py --output build/assets
python tools/prepare.py --assets build/assets
python tools/launch.py
```

The first command checks the versioned URLs, byte lengths and SHA256 values in
`tools/assets.lock.json`. Already matching files are reused without network
access. A downloaded file must match the committed lock before it replaces a
cached file. Changing a cache's own MANIFEST.json cannot authorize other bytes.
To check a cache while offline, use `--verify` with the same `--output` path.

Staging preserves the previous complete site until all new sources and assets
have been validated and copied. A failed first stage leaves no half-built
unmarked destination; fixing the cause and rerunning the command is sufficient.
The donor files in `vendor/plasmaterm` remain unchanged.

The launcher binds only `127.0.0.1`. If port 8000 is occupied, choose
`python tools/launch.py --port 8001`. Start a separately requested serial bridge
with the matching `--web-port 8001`. The browser simulator and offline renderer
do not need that bridge. The server rejects foreign Host headers, directory
listings, hidden paths and symlinks pointing outside the staged site.

## Build a Windows ZIP

Obtain the official
[Python 3.14.10 embeddable x64 ZIP](https://www.python.org/ftp/python/3.14.10/python-3.14.10-embed-amd64.zip).
The packager checks its pinned SHA256 and length before extraction.

```powershell
python -m tools.package_windows `
  --python-zip build/python-3.14.10-embed-amd64.zip `
  --assets build/assets `
  --source (git rev-parse HEAD) `
  --output build/PocketPlasma-Windows-x64.zip
python tools/verify_package.py build/PocketPlasma-Windows-x64.zip `
  --expected-source (git rev-parse HEAD)
```

To include the offline native serial fallback, acquire the locked universal
wheels at build time and add the explicit packaging input:

```powershell
python tools/bridge_deps.py --output build/bridge-wheels
python -m tools.package_windows `
  --python-zip build/python-3.14.10-embed-amd64.zip `
  --assets build/assets --bridge-wheels build/bridge-wheels `
  --source (git rev-parse HEAD) --output build/PocketPlasma-Windows-x64.zip
```

CI includes these dependencies in both evaluator variants. `tools/bridge.lock.json`
pins PySerial 3.5 and websockets 15.0.1 to the original PyPI universal wheels,
totalling 260,328 bytes. The wheels remain intact; websockets carries its BSD
notice inside the wheel. PySerial's wheel has SPDX identifiers, so its complete
original BSD notice is also retained as `docs/licenses/pyserial-3.5-LICENSE.txt`,
locked to the release's source commit and exact bytes. Embedded Python imports
the wheels directly from fixed relative paths. No pip,
system Python, native extension, user site packages or runtime network access is
needed. The package's original embedded `python314._pth` gains only these two
wheel paths, and `import site` remains disabled. `--verify` checks an existing
wheel cache without making network requests.

Commit packaging tool changes before using `--source`: the tool refuses to label
uncommitted build helpers with an earlier commit. It reads the full requested
Git tree as literal blobs, invokes **that export's staging script**, and copies that source's
launcher. Untracked files and uncommitted renderer edits cannot enter the bundle
under the requested identity. The complete corresponding source, firmware,
tests, documentation and original licences are retained in `source/`.
The staging subprocess runs with isolated Python imports and no `site` startup,
so `PYTHONPATH`, user packages and `sitecustomize` cannot inject working-tree or
environment code into that export.
`BUILD.json` records the stager's Python version and isolation flags separately
from the bundled runtime. Git is still resolved through the build host's
inherited PATH; this is import isolation, not a hermetic build environment.

Literal blob export matters on Windows: ordinary `git archive` can apply
`core.autocrlf`, changing documentation and build files to CRLF despite the
recorded source commit. The packager verifies each exported blob's Git identity
and ignores archive substitution/exclusion attributes, retaining all source
files. Host regressions exercise an explicit `core.autocrlf=true` repository.
For an independent comparison against a checked-out repository, add
`--source-repo .` to the verification command. This checks the packaged source
inventory and each actual Git blob identity, and catches rewritten newlines
even if the ordinary outer manifest was regenerated. Windows CI performs this
comparison before publishing either evaluator. The extracted package's default
`Verify.cmd` continues to work without Git installed.

The Windows startup gate invokes the generated `000PLAY.bat` from an extracted
path containing spaces and an unrelated working directory. It checks that the
actual loopback server serves the expected source and Studio HTML, then stops
only the process tree it launched. This check uses `--no-open`; the separate
native campaign below executes CEF.

`BUILD.json` names the PocketPlasma commit/tree and Python runtime hash.
`MANIFEST.json` records all packaged file sizes and hashes. ZIP entry order,
permissions and timestamps are fixed; equivalent inputs under the same
Python/zlib implementation produce equivalent archive bytes. This is not a
claim of reproducing third-party compiled binaries from their source.

The `.zip.sha256` sidecar authenticates the outer ZIP against a trusted build
record. Checksums within an archive detect corruption and unintended changes;
they are not a signature or independent authority if the archive and all its
records have been replaced together.

## Run and verify an extracted evaluator

Extract the entire ZIP, then run `000PLAY.bat` or `Launch.cmd`. Both show a useful
error and keep the window open if launch fails. Use `Verify.cmd` to check the
complete extracted inventory. For an independent command-line check:

```powershell
.\runtime\python.exe verify_package.py . --expected-source FULL_COMMIT_SHA
```

`.\Launch.cmd --port 8001` changes the local web port. To use an existing compatible
ASCIIomium executable explicitly:

```powershell
.\Launch.cmd --asciiomium "C:\path\asciiomium_live.exe"
```

The external host remains an explicit launch choice. CEF WebSerial support,
interactive Windows Terminal behaviour and physical hardware acceptance have
separate gates.

Packages built with the bridge wheels provide `Bridge.cmd`. Run it separately
only when the native fallback is wanted, naming the actual USB CDC port:

```powershell
.\Bridge.cmd --port COM5
```

For `.\Launch.cmd --port 8001`, use `.\Bridge.cmd --port COM5 --web-port 8001` so the
bridge permits that exact loopback origin. Then select **Local bridge** in the
app. The bridge never chooses or opens a serial port automatically. Closing its
window or pressing Ctrl+C stops it. Embedded-runtime imports and CLI startup
are checked on Windows; the real loopback/serial fixture uses a POSIX
pseudo-terminal, so neither establishes physical COM enumeration or USB
operation on a board.

## Executed qualification versus manual gates

The existing bounded workflow now checks any relevant PR branch instead of
silently skipping branches other than the previous integration branch. Host
checks run on the exact PR head; the historical baseline is not rebuilt on each
update. Real offline Chromium and Windows package/startup checks depend on host
success. Firmware builds run when firmware/workflow changes or a manual workflow
run requests the full campaign. The unflashed firmware artifact records its
source and binary hashes.

Firmware packaging also retains the solver's original `dependencies.lock`,
the generated `sdkconfig`, and a namespaced `notices/` directory. Its index
records original SDK-root notices, notices found in SDK components selected by
the app/bootloader build descriptions, and resolved managed components. Original
bytes and paths are retained, with every copied file and the index hashed in
`SOURCE.json`. This is a record of available input notices and collection scope;
it does not assign a new license to the project or infer one for every linked
object.

For a self-contained real browser run, install Playwright 1.52.0 and its Chromium
runtime, then run:

```powershell
python tests/browser_smoke.py --site build/site --offline `
  --output build/browser-result.json --screenshot build/browser.png
```

The test owns its loopback server and chooses an available port. It exercises the
real Pyodide worker and xterm buffer, simulator recentering, all listed
compositions, live matrix sampling and saved composition recovery. `--offline`
blocks and fails on every nonlocal request. The JSON records the actual browser
version and sampled results. These are browser/host checks; physical axes,
USB permissions, CEF's chooser, LED mapping and thermals remain manual gates.

## Optional complete ASCIIomium evaluator

The optional complete ZIP includes the unchanged ASCIIomium Windows donor pinned
by `tools/asciiomium.lock.json`. Its source is
`935d90461b8c9a2f2edc04391d54a0656690f593`, tree
`82d9cbfd80d4bb4e20f87d35f43bf13437abcd02`, from
[successful donor run 47475268418](https://github.com/techrote/ASCIIomium/actions/runs/47475268418)
and artifact `15914267632`. The lock records the outer Actions artifact digest,
inner ZIP digest, exact source/tree, and independent manifest/provenance/verifier
hashes. Every original donor file and notice is retained, including all locales.

```powershell
python tools/asciiomium.py --output build/asciiomium-runtime
python tools/bridge_deps.py --output build/bridge-wheels
python -m tools.package_windows `
  --python-zip build/python-3.14.10-embed-amd64.zip `
  --assets build/assets --asciiomium build/asciiomium-runtime `
  --bridge-wheels build/bridge-wheels `
  --source (git rev-parse HEAD) `
  --output build/PocketPlasma-ASCIIomium-Windows-x64.zip
```

Acquisition uses GitHub Actions read access supplied as `GH_TOKEN`, or accepts a
previously downloaded matching inner ZIP/Actions artifact through `--archive`.
The token is sent only to GitHub's API, never forwarded to the signed storage
redirect. Existing verified caches require no network. If an artifact has
expired or access is unavailable, retain/use a previously authenticated ZIP;
the tool does not substitute a newer donor or weaken hash checks.

The standard `000PLAY.bat` / `Launch.cmd` still opens the ordinary browser.
`Launch-ASCIIomium.cmd` explicitly selects the included terminal host. For manual
comparisons, pass `--colors 256`, `--colors 1024` or `--colors true`, and `--fps 10`,
`--fps 15` or `--fps 20`. `--cef-fps` controls the separate CEF source cap. The
explicit `--stage` option opens the plasma presentation view, which makes better
use of a terminal's limited character grid. Use **Exit stage** or Escape to
return to the controls without resetting the donor's window or point size.
For example, from PowerShell: `.\Launch-ASCIIomium.cmd --stage`. The ordinary
browser launcher also accepts `--stage`; its default still opens the studio.
If the native command overlay is open, Escape first closes that overlay.

The host uses a PocketPlasma profile under `%LOCALAPPDATA%`, away from the package and
other ASCIIomium profiles. To explicitly enable PNG, motion, preset or diagnostic exports,
pass `--downloads "C:\path\PocketPlasma-exports"`; without this opt-in the donor
retains its default download-denial policy. The pinned host's
[download allocator](https://github.com/techrote/ASCIIomium/blob/935d90461b8c9a2f2edc04391d54a0656690f593/src/browser/profile_session.cpp)
creates a fresh `download-…` subdirectory for each accepted export and uses the
fixed filename `download.bin`. It does not use the page's suggested filename or
intentionally reuse a previous download directory. Its
[download and dialog handlers](https://github.com/techrote/ASCIIomium/blob/935d90461b8c9a2f2edc04391d54a0656690f593/src/browser/osr_client.cpp)
limit active downloads to four, report the completed path, and warn when an
interrupted file may remain. Check that completion/path, then rename completed
JSON exports to `.json` or a PNG capture to `.png` for use in other applications.
A page export status cannot confirm the host's download decision.

The same pinned handler explicitly cancels local file pickers. **Import preset**
and **Replay file** therefore use the ordinary browser; native sessions retain
their own saved presets, in-memory Record/Play take, and opt-in exports. This is
an inspected donor policy, not a newly executed Windows download/import test.
The actual CEF USB chooser remains a separate acceptance question.

**Ctrl+Alt+Q** closes the native host and its local server.
Ctrl+C is forwarded to the page in native interactive mode; it remains the
server-stop shortcut for an ordinary-browser launch in its separate server window.
HTTP request logging is quiet unless `--verbose` is requested, so server logs do
not overwrite the terminal picture.

The launcher owns a created native process through watcher startup as well as
the serving loop. A watcher-start failure or interrupt still reaps that child
before closing the server. The [startup ownership regression](evidence/launcher-003-startup-ownership.json)
records injected failure cases separately from the actual fake-host process
checks and Windows CEF qualification.

`ASCIIOMIUM.json` and `BUILD.json` identify the donor separately from the
PocketPlasma source. The integrated verifier checks the donor's exact inventory
and locked manifest in addition to the outer package manifest. It rejects a
missing donor file even if someone regenerates the ordinary outer checksums.
Large CEF files are hashed and compressed as streams.

This remains the donor's unsigned development candidate with its existing
sandbox-disabled direct executable posture. Upstream currently supplies no
project-owned licence grant; PocketPlasma does not invent one. Original CEF and
Chromium notices are retained. No upstream repository is modified.

The Windows package job runs a bounded three-case native CEF/VT campaign against
the complete extracted package: 256 colours / 10 FPS / 80×30, 1024 / 15 / 120×40,
and true colour / 20 / 160×50. Each uses the unchanged app in a same-origin,
full-viewport observation fixture, genuine Pyodide/xterm frames, programmatic
simulator tilt, composition changes and recentering. Reports retain actual CEF
paints from the normal studio in the first/third cases and the explicitly
requested Stage view in the middle case, checking the visible exit control.
Reports retain serialized terminal
frames, timing, SVG/VT snapshots and cleanup. These
are measured runtime paths; `--no-terminal` deliberately does not claim console
writes, physical Windows Terminal interaction, USB, a device picker or hardware
acceptance. The basic browser evaluator is uploaded before this optional native
campaign, so a native failure cannot discard that independently qualified ZIP.
