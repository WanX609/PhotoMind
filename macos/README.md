# PhotoMind for macOS · Preview 3

[Download for Apple silicon or Intel](https://github.com/WanX609/PhotoMind/releases/tag/v0.19.0-mac.3) · [中文手册](../docs/MANUAL.md#mac-预览版) · [English manual](../docs/MANUAL.en.md#mac-preview)

The native window is built with SwiftUI for macOS 15 and later. It opens a single project and talks to a persistent local instance of the drawing engine over standard input and output. The included CLI also works with the app closed. The two entry points share the document format. A concurrent change on disk blocks the stale save and offers a copy.

The app includes English, Simplified Chinese, Japanese and Korean. Choose PhotoMind in **System Settings → General → Language & Region → Applications** to override the system language, then reopen it. This leaves project names and CLI output unchanged.

The app is ad hoc signed. It has no Developer ID signature or Apple notarization. Gatekeeper may block a download. See [Apple’s guidance](https://support.apple.com/102445). Check the SHA-256 list attached to the release. If the app cannot be used on your Mac, build from a reviewed checkout or install the CLI wheel in a separate virtual environment.

Recent source builds also [receive layered PSD and ORA edits](../docs/LAYERED_EDITING.md#desktop). Open the file separately to create a new master, or use **Receive changes…** in an existing project to preserve compatible strokes. The Preview 3 download predates this feature.

## Build and test

Use a clean checkout at the [preview tag](https://github.com/WanX609/PhotoMind/tree/v0.19.0-mac.3) on a Mac matching the target architecture. Install Xcode command line tools, Rust with Cargo and CPython 3.12. The build writes to the repository’s `dist` directory. Use a fresh checkout for each build.

```sh
python3.12 -m venv .venv
source .venv/bin/activate
export MACOSX_DEPLOYMENT_TARGET=15.0 IMPASTO_LIVE=0
python -m pip install maturin==1.10.2 pyinstaller==6.17.0 numpy==2.3.5 Pillow==12.0.0
cargo fetch --locked
python scripts/native_notices.py python/impasto/_licenses
maturin build --locked --release -i python -o dist/wheels
python -m pip install --no-deps dist/wheels/*.whl
python macos/package.py
folder="$(mktemp -d)"
ditto -x -k dist/PhotoMind-macOS-*.zip "$folder/Test Folder"
app="$folder/Test Folder/PhotoMind.app"
codesign --verify --deep --strict "$app"
python macos/check.py "$app"
"$app/Contents/Resources/bin/photomind" --version
```

[The macOS workflow](https://github.com/WanX609/PhotoMind/actions/workflows/macos.yml) checks window launch in four languages, opening a sample, drawing, undo and redo, exports, a conflicting save and creation of a separate copy. These checks do not simulate the quarantine policy on a particular user's Mac. The preview is a single-window editor. Live following, replay controls, Windows plugin management and in-app updates are outside its current scope.
