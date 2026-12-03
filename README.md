# vivo Smart Remote - Termux Patcher

Patch the vivo **Smart Remote** (`com.vivo.vhome`) APK so it runs on
**non-vivo phones (MIUI / HyperOS and other stock Android ROMs)**.

Everything runs on-device in **Termux** - no PC, no root required.

## Why the original crashes on non-vivo phones

Two independent root causes, both fixed by this patcher:

| # | Crash | Cause | Fix |
|---|-------|-------|-----|
| 1 | `NoClassDefFoundError: android.util.FtFeature` (in `utils.c.b` <- `IRDeviceManageActivity`) - app died at the first dialog click | The app hard-links 3 vivo framework classes that only exist in vivo's ROM (`android.util.FtFeature`, `android.os.FtBuild`, `android.util.FtDeviceInfo`) plus 2 vivo UI classes (`vivo.app.themeicon.SystemFilletListener`, `com.vivo.framework.themeicon.ThemeIconManager`) | 5 compatibility stub classes are added and all smali references are redirected to them |
| 2 | `NoSuchFieldError: windowConfiguration` (in `utils.e.d` <- `RemoteDeviceTypeSelectActivity.onCreate`) - the **"add remote" screen crashed, so the main screen always showed "no remote controls"** | The app's split-screen helper reads the hidden API field `Configuration.windowConfiguration`, which MIUI/HyperOS blocks | `ScreenUtils.d()` / `g()` are replaced with constant results (`-1` = not docked, `false` = not multi-window) |

The remote-control functionality itself uses the **standard Android IR API**
(`ConsumerIrManager.transmit`) plus the Kookong code database bundled inside
the APK, so controlling devices works on any phone with an IR blaster
(including Xiaomi/MI phones).

Vivo-only cosmetics (system rounded-corner fillet, vivo ROM version checks,
split-screen responsive layout) are disabled - the app behaves like on a
plain full-screen phone.

The patch deliberately preserves the original `IRDeviceManageActivity` first-launch logic. An earlier experimental patch forced `utils.a.t()` to `false`; testing against the user-supplied working patched APK showed that this modification caused the **Add Remote** button to disappear. Do not force this condition or rewrite the onboarding branch.

## Project layout

```
vivo-smart-remote-patcher/
├── setup-termux.sh            # one-time environment setup (pkg + tool jars)
├── patch.sh                   # entry point: ./patch.sh <input.apk>
├── tools/                     # apktool.jar + uber-apk-signer.jar (downloaded)
├── out/                       # final patched APK lands here
├── build/                     # transient build dir (auto-created/cleaned)
└── scripts/
    ├── patch_apk.py           # orchestrator (decompile -> patch -> build -> sign -> verify)
    ├── apply_patch.py         # the smali patcher itself
    ├── verify_apk.py          # post-build assertion of every patch
    ├── scan_missing.py        # diagnostic: find classes that would need stubs
    └── stubs/                 # the 5 compat stub classes (verified signatures)
        ├── com/vivo/vhome/compat/{FtFeatureCompat,FtBuildCompat,FtDeviceInfoCompat}.smali
        ├── vivo/app/themeicon/SystemFilletListener.smali
        └── com/vivo/framework/themeicon/ThemeIconManager.smali
```

## Setup (once)

Install Termux from F-Droid or GitHub (the Play Store build is outdated and
does not support `pkg`), then:

```bash
termux-setup-storage            # allow access to /sdcard, accept the dialog
pkg update -y
```

Either run the bundled script:

```bash
cd ~/path/to/vivo-smart-remote-patcher
./setup-termux.sh
```

or do it manually:

```bash
pkg install -y openjdk-17 python aapt2
mkdir -p tools
curl -fL -o tools/apktool.jar \
  https://github.com/iBotPeaches/Apktool/releases/download/v2.11.1/apktool_2.11.1.jar
curl -fL -o tools/uber-apk-signer.jar \
  https://github.com/patrickfav/uber-apk-signer/releases/download/v1.3.0/uber-apk-signer-1.3.0.jar
```

`aapt2` matters on Termux: apktool ships aapt2 as x86_64/macosx/windows ELF
binaries only, which Android cannot execute on an ARM phone (the rebuild
fails with `could not exec ... ELF: not found`). The patcher detects the
native Termux `aapt2` on PATH and passes it to apktool via `--aapt`, so
this package is required.

## Patch the APK

```bash
cd ~/path/to/vivo-smart-remote-patcher
./patch.sh "/sdcard/Download/Smart Remote.apk"
```

Takes a few minutes on a phone (decompile + rebuild). Output:

```
out/Smart-Remote-patched-signed.apk
```

The script verifies its own output and prints `VERIFY PASS` when every
patch is confirmed inside the final APK.

Install it:

- **First install:** uninstall the original vivo app (or any previously
  installed patched copy signed differently), then install
  `out/Smart-Remote-patched-signed.apk`.
- **Later updates:** builds made with this project all share the same
  signature (uber-apk-signer's built-in debug key), so they install over
  each other without uninstalling.
- Android will warn "unknown apps / unsigned" - that is the debug
  signature, normal for self-patched APKs.

## What exactly gets patched

| Change | File(s) | Effect |
|--------|---------|--------|
| Add stub: `isFeatureSupport()` -> false, `getFeatureAttribute()` -> default | `com.vivo.vhome.compat.FtFeatureCompat` (redirected from `android.util.FtFeature`) | vivo feature probes report "not supported" (correct on non-vivo) |
| Add stub: `getRomVersion()` -> 0.0, `isOverSeas()` -> false | `com.vivo.vhome.compat.FtBuildCompat` (from `android.os.FtBuild`) | ROM detection falls back to domestic non-vivo path |
| Add stub: `getDeviceType()` -> "phone" | `com.vivo.vhome.compat.FtDeviceInfoCompat` (from `android.util.FtDeviceInfo`) | phone layout instead of tablet/PC responsive layout |
| Add stub class with no-op `onSystemFilletChanged(II)V` | `vivo.app.themeicon.SystemFilletListener` | app subclasses keep working; no callbacks are ever fired |
| Add stub singleton returning 0 / false | `com.vivo.framework.themeicon.ThemeIconManager` | fillet/icon theming disabled safely |
| Rewrite `Landroid/util/FtFeature;`, `Landroid/os/FtBuild;`, `Landroid/util/FtDeviceInfo;` descriptors across all smali dirs | all `smali*/**.smali` | references resolve to the stubs instead of crashing the classloader. String constants (e.g. `"android.os.FtBuild"` used with `Class.forName`) are intentionally left alone - those paths are reflection-based and fail gracefully |
| Replace `d(Context)` / `g(Activity)` bodies | `com.vivo.vhome.utils.e` (ScreenUtils) | no hidden-API access; returns "full-screen, single window", the correct values on a phone |
| Bypass native APK signature check | `lib/arm64-v8a/libkksdk.so`, `lib/armeabi-v7a/libkksdk.so` | Kookong SDK init succeeds under the debug keystore signature so `IRDeviceManageActivity` enables the Add Remote button |
| Preserve first-launch logic | `com.vivo.vhome.ir.ui.IRDeviceManageActivity` | leaves the original conditional untouched; forcing `utils.a.t()` to false hid the Add Remote button in the tested build |

Untouched on purpose: everything IR-related (`a6.b` Kookong engine init,
`a6.c` `ConsumerIrManager.transmit`), the bundled code database, all UI
resources, and the signature check code (it logs but does not block).

## Diagnosing future crashes

If the app crashes again on your ROM with `NoClassDefFoundError` /
`NoSuchMethodError`, grab `adb logcat` (or a crash log) and check whether
the missing class appears in the scan:

```bash
# after a failed run, keep the decompiled tree:
python3 scripts/patch_apk.py <apk> --keep-work
python3 scripts/scan_missing.py build/work
```

If the class from the logcat is listed, add a stub smali for it under
`scripts/stubs/` (copy the class name into its package path) plus a redirect
entry in `apply_patch.py`, and re-run `patch.sh`.

## Troubleshooting

- **`pkg` / storage errors** - use the F-Droid Termux build; run
  `termux-setup-storage` before touching `/sdcard`.
- **Rebuild fails with `could not exec ... ELF: not found`** - apktool tried
  to run its bundled x86_64 aapt2 on your ARM phone. Fix: `pkg install aapt2`
  and re-run `patch.sh` (it auto-detects the native binary and passes
  `--aapt` to apktool). If you keep aapt2 somewhere unusual, point the
  script at it with `AAPT2_BIN=/path/to/aapt2 ./patch.sh "<apk>"`.
- **Build killed midway (Android 12+)** - Android's "phantom process killer"
  can kill long-running processes in the background. Prevent it: run
  `termux-wake-lock` before patching, keep the screen on / Termux in
  foreground, and disable battery optimisation for Termux.
- **Out of memory / java dies** - run with a heap limit:
  `JAVA_OPTS="-Xmx1g" ./patch.sh "<apk>"`.
- **`apktool` decompile/build errors** - re-run; apktool on-device
  occasionally hiccups on resource decoding, a second run usually succeeds.
- **Add Remote button is missing** - confirm the APK was built with this updated project. The patcher must preserve the original `IRDeviceManageActivity` first-launch branch (do not force `utils.a.t()` to false) AND bypass the native signature check in `libkksdk.so` so `KookongSDK.init` succeeds under the debug signature.
- **App installs but "no remote controls"** - make sure you installed the
  build produced by THIS project (check `out/`), not a mix of old patched
  APKs; the ScreenUtils patch is what fixes the empty list.

## Signature note

 uber-apk-signer signs with its built-in **debug keystore** (CN=Android
 Debug, valid until 2044). This is not the vivo signature; the patched APK
 cannot be installed over the original vivo app and Play Protect may flag
 self-signed APKs. The patcher does not change the app's own code logic
 beyond the table above.

## Native signature-bypass & stub update (2026-12-03)

Comparing the project output against the working `SmartRemote-vivo-patched-v2`
reference revealed two issues:
1. `lib/arm64-v8a/libkksdk.so` in the working APK patches the native APK
   signature comparison (`cmp w0, #0x0` -> `cmp w0, w0`) so `KookongSDK.init`
   succeeds after re-signing. Without this, `La6/b;->c` stays `-1` and
   `IRDeviceManageActivity` hides the Add Remote button (`VFabButton`).
   `apply_patch.py` and `verify_apk.py` now patch and verify both `arm64-v8a`
   and `armeabi-v7a` `libkksdk.so`.
2. `scripts/stubs/vivo/app/themeicon/SystemFilletListener.smali` lacked the
   no-op `onSystemFilletChanged(II)V` method expected by `VThemeIconUtils$1`
   and `verify_apk.py`. It is now included in the stub.
