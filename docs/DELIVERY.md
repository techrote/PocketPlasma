# Offline evaluator and source custody

PocketPlasma's browser evaluator bundles Python 3.13.5 for Windows x64, the
pinned PlasmaTerm source, Pyodide 0.28.2, xterm 6.0.0 and addon-fit 0.11.0. It
runs without a board. The repository's separate ASCIIomium and physical device
acceptance gates still apply.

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
[Python 3.13.5 embeddable x64 ZIP](https://www.python.org/ftp/python/3.13.5/python-3.13.5-embed-amd64.zip).
The packager checks its pinned SHA256 and length before extraction.

```powershell
python -m tools.package_windows `
  --python-zip build/python-3.13.5-embed-amd64.zip `
  --assets build/assets `
  --source (git rev-parse HEAD) `
  --output build/PocketPlasma-Windows-x64.zip
python tools/verify_package.py build/PocketPlasma-Windows-x64.zip `
  --expected-source (git rev-parse HEAD)
```

Commit packaging tool changes before using `--source`: the tool refuses to label
uncommitted build helpers with an earlier commit. It exports the full requested
Git tree, invokes **that export's staging script**, and copies that source's
launcher. Untracked files and uncommitted renderer edits cannot enter the bundle
under the requested identity. The complete corresponding source, firmware,
tests, documentation and original licences are retained in `source/`.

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
runtime\python.exe verify_package.py . --expected-source FULL_COMMIT_SHA
```

`Launch.cmd --port 8001` changes the local web port. To use an existing compatible
ASCIIomium executable explicitly:

```powershell
Launch.cmd --asciiomium "C:\path\asciiomium_live.exe"
```

An external host is not silently downloaded or started. This option does not
prove CEF WebSerial support, interactive Windows Terminal behaviour or physical
hardware acceptance.

## Executed qualification versus manual gates

The existing bounded workflow now checks any relevant PR branch instead of
silently skipping branches other than the previous integration branch. Host
checks run on the exact PR head; the historical baseline is not rebuilt on each
update. Real offline Chromium and Windows package/startup checks depend on host
success. Firmware builds run when firmware/workflow changes or a manual workflow
run requests the full campaign. The unflashed firmware artifact records its
source and binary hashes.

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
