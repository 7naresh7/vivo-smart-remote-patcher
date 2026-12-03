#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
apply_patch.py - the actual smali patcher for the vivo "Smart Remote" APK.

Run AFTER apktool has decompiled an APK into a work directory. It performs
three operations:

1. INSTALL STUBS
   Copies 5 pre-verified compatibility stub classes into the primary smali/
   dir. They replace vivo-framework-only classes that do not exist on other
   ROMs (MIUI / HyperOS / stock Android) and caused NoClassDefFoundError:

     android.util.FtFeature                        -> com.vivo.vhome.compat.FtFeatureCompat
     android.os.FtBuild                            -> com.vivo.vhome.compat.FtBuildCompat
     android.util.FtDeviceInfo                     -> com.vivo.vhome.compat.FtDeviceInfoCompat
     vivo.app.themeicon.SystemFilletListener       -> local stub (same FQCN)
     com.vivo.framework.themeicon.ThemeIconManager -> local stub (same FQCN)

2. REDIRECT REFERENCES
   Rewrites every smali type descriptor that points at the three hidden
   framework classes so it points at the stub instead. Only *type
   descriptors* (L...; form) are touched - string constants such as
   "android.os.FtBuild" used for Class.forName device probing are left
   alone (those paths are reflection-based and fail gracefully).

3. FIX HIDDEN-API CRASH  (the "no remote controls" bug)
   com.vivo.vhome.utils.e (ScreenUtils) directly reads the hidden field
   Configuration.windowConfiguration (and calls WindowConfiguration methods),
   which MIUI/HyperOS blocks -> NoSuchFieldError inside
   RemoteDeviceTypeSelectActivity.onCreate, so the "add remote control"
   screen never appears. Both methods are replaced with safe constants:

     e.d(Context)I  "getCurrentDockedSide" -> -1  (not docked / full screen)
     e.g(Activity)Z "isMultiWindowMode"    -> false

    Callers only use these values to tune split-screen/tablet layout, so on a
    phone running full screen the new values are exactly what a real device
    would report.

 4. BYPASS KOOKONG NATIVE SIGNATURE CHECK (the missing "Add Remote" button)
    libkksdk.so verifies the APK signing certificate via JNI
    (PackageManager.getPackageInfo -> MessageDigest -> strcmp) inside
    StreamHelper.init / CodeHelper.init / IrDevice.init / StreamHelper2.init.
    Re-signing with the debug keystore causes KookongSDK.init() to fail,
    leaving La6/b;->c = -1, so IRDeviceManageActivity hides the Add Remote
    VFabButton and shows a blank unsupported screen. Patching the native
    comparison instruction to always match restores KookongSDK initialization.

The patch is idempotent: running it twice on the same work directory is
harmless.
"""

import os
import re
import shutil
import sys

# --------------------------------------------------------------------------
# Patch data
# --------------------------------------------------------------------------

# old descriptor -> stub descriptor (plain string replace; both are unique
# smali type descriptors and can never appear inside string constants)
REDIRECTS = {
    "Landroid/util/FtFeature;": "Lcom/vivo/vhome/compat/FtFeatureCompat;",
    "Landroid/os/FtBuild;": "Lcom/vivo/vhome/compat/FtBuildCompat;",
    "Landroid/util/FtDeviceInfo;": "Lcom/vivo/vhome/compat/FtDeviceInfoCompat;",
}

# stub files shipped next to this script, copied verbatim into <work>/smali/
STUB_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "stubs")

# ScreenUtils class that touches the hidden windowConfiguration field
HIDDEN_API_TARGET = "com/vivo/vhome/utils/e.smali"
IR_MANAGE_TARGET = "com/vivo/vhome/ir/ui/IRDeviceManageActivity.smali"

# replacement bodies (formatting must stay valid smali)
NEW_METHOD_D = """.method public static d(Landroid/content/Context;)I
    .locals 1

    # PATCHED (termux patcher): original body read the hidden API
    # Configuration.windowConfiguration, which is blocked on MIUI/HyperOS.
    # Return "not docked" (-1) = normal full-screen phone behaviour.
    const/4 v0, -0x1

    return v0
.end method"""

NEW_METHOD_G = """.method public static g(Landroid/app/Activity;)Z
    .locals 1

    # PATCHED (termux patcher): original body read the hidden API
    # Configuration.windowConfiguration, which is blocked on MIUI/HyperOS.
    # Return false = not in multi-window mode.
    const/4 v0, 0x0

    return v0
.end method"""

METHOD_D_PAT = re.compile(
    r"\.method public static d\(Landroid/content/Context;\)I.*?\.end method", re.S)
METHOD_G_PAT = re.compile(
    r"\.method public static g\(Landroid/app/Activity;\)Z.*?\.end method", re.S)

HIDDEN_FIELD = "Landroid/content/res/Configuration;->windowConfiguration"

# Native Kookong SDK signature-check bypasses: (rel_path, orig_bytes, patched_bytes)
# arm64-v8a:  cmp w0, #0x0 (1f 00 00 71) -> cmp w0, w0 (1f 00 00 6b)
# armeabi-v7a: it eq (08 bf) -> nop (00 bf) before moveq.w r11, #0x1
KKSDK_SIG_PATCHES = [
    (
        "lib/arm64-v8a/libkksdk.so",
        bytes.fromhex("f94f40b91f000071e0031aaa39179f1a"),
        bytes.fromhex("f94f40b91f00006be0031aaa39179f1a"),
    ),
    (
        "lib/armeabi-v7a/libkksdk.so",
        bytes.fromhex("b9f1000f08bf4ff0010b0898bbf1010f"),
        bytes.fromhex("b9f1000f00bf4ff0010b0898bbf1010f"),
    ),
]

# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------


def find_smali_dirs(work):
    """apktool emits smali/, smali_classes2/, ... - return the ones that exist."""
    dirs = []
    for name in sorted(os.listdir(work)):
        p = os.path.join(work, name)
        if os.path.isdir(p) and name.startswith("smali"):
            dirs.append(p)
    return dirs


def install_stubs(work):
    """Copy every stub smali into the primary smali/ dir (dex #1)."""
    primary = os.path.join(work, "smali")
    if not os.path.isdir(primary):
        raise RuntimeError("no smali/ directory in work dir - not an apktool output?")

    installed = []
    for root, _dirs, files in os.walk(STUB_DIR):
        for fn in sorted(files):
            if not fn.endswith(".smali"):
                continue
            src = os.path.join(root, fn)
            rel = os.path.relpath(src, STUB_DIR)
            dst = os.path.join(primary, rel)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copyfile(src, dst)
            installed.append(rel)
    return installed


def redirect_references(work):
    """Rewrite hidden-class type descriptors across every smali dir."""
    counts = {old: 0 for old in REDIRECTS}
    files_changed = 0
    for sd in find_smali_dirs(work):
        for root, _dirs, files in os.walk(sd):
            for fn in files:
                if not fn.endswith(".smali"):
                    continue
                path = os.path.join(root, fn)
                with open(path, "r", encoding="utf-8", errors="surrogateescape") as fh:
                    text = fh.read()
                orig = text
                for old, new in REDIRECTS.items():
                    n = text.count(old)
                    if n:
                        counts[old] += n
                        text = text.replace(old, new)
                if text != orig:
                    with open(path, "w", encoding="utf-8", errors="surrogateescape") as fh:
                        fh.write(text)
                    files_changed += 1
    return counts, files_changed


def fix_hidden_api(work):
    """Replace ScreenUtils methods d()/g() with hidden-API-free stubs."""
    target = None
    for sd in find_smali_dirs(work):
        cand = os.path.join(sd, HIDDEN_API_TARGET)
        if os.path.isfile(cand):
            target = cand
            break

    if target is None:
        print("  [WARN] %s not found - hidden-API fix skipped" % HIDDEN_API_TARGET)
        return {"applied": False, "reason": "file not found"}

    with open(target, "r", encoding="utf-8") as fh:
        text = fh.read()

    already = HIDDEN_FIELD not in text
    text2, nd = METHOD_D_PAT.subn(lambda _m: NEW_METHOD_D, text, count=1)
    text2, ng = METHOD_G_PAT.subn(lambda _m: NEW_METHOD_G, text2, count=1)

    if nd != 1 or ng != 1:
        if already:
            print("  [INFO] e.smali methods d()/g() not in original form (already patched?)")
            return {"applied": False, "reason": "already patched"}
        raise RuntimeError(
            "could not locate ScreenUtils methods d()/g() by signature - "
            "APK version differs? Aborting rather than shipping a broken patch.")

    if HIDDEN_FIELD in text2:
        raise RuntimeError("hidden windowConfiguration access still present after patch")

    with open(target, "w", encoding="utf-8") as fh:
        fh.write(text2)
    return {"applied": True, "file": os.path.relpath(target, work)}




def _patch_single_kksdk(path, orig_bytes, patched_bytes):
    """Patch one libkksdk.so binary idempotently; returns 'patched' or 'already_patched'."""
    with open(path, "rb") as fh:
        data = fh.read()

    orig_count = data.count(orig_bytes)
    patched_count = data.count(patched_bytes)

    if orig_count == 1 and patched_count == 0:
        with open(path, "wb") as fh:
            fh.write(data.replace(orig_bytes, patched_bytes, 1))
        return "patched"
    if orig_count == 0 and patched_count == 1:
        return "already_patched"
    raise RuntimeError(
        "unexpected signature-check byte pattern in %s "
        "(orig=%d, patched=%d) - APK version differs?" % (path, orig_count, patched_count)
    )


def fix_kksdk_signature(work):
    """Bypass Kookong native APK signature verification in bundled libkksdk.so."""
    patched = []
    already = []
    missing = []
    for rel, orig_bytes, patched_bytes in KKSDK_SIG_PATCHES:
        target = os.path.join(work, rel)
        if not os.path.isfile(target):
            missing.append(rel)
            continue
        status = _patch_single_kksdk(target, orig_bytes, patched_bytes)
        if status == "patched":
            patched.append(rel)
        else:
            already.append(rel)

    if not patched and not already:
        print("  [WARN] no libkksdk.so found - native signature bypass skipped")
        return {"applied": False, "reason": "file not found", "files": []}

    return {
        "applied": bool(patched),
        "reason": "already patched" if not patched else "patched",
        "files": patched or already,
    }


# --------------------------------------------------------------------------
# entry point
# --------------------------------------------------------------------------


def patch_workdir(work):
    """Apply the full patch set to a decompiled APK. Returns a summary dict."""
    if not os.path.isdir(work):
        raise RuntimeError("work dir does not exist: %s" % work)

    print("[1/4] installing compat stub classes ...")
    installed = install_stubs(work)
    for rel in installed:
        print("      + %s" % rel)

    print("[2/4] redirecting references to hidden vivo framework classes ...")
    counts, files_changed = redirect_references(work)
    for old, n in counts.items():
        print("      %6d x  %s" % (n, old))
    print("      (%d smali files modified)" % files_changed)

    print("[3/4] fixing hidden API crash (Configuration.windowConfiguration) ...")
    res = fix_hidden_api(work)
    print("      %s" % ("patched %s (methods d & g)" % res["file"] if res["applied"]
                         else "skipped: %s" % res["reason"]))

    print("[4/4] bypassing Kookong native signature check (libkksdk.so) ...")
    sig_res = fix_kksdk_signature(work)
    print("      %s" % ("%s (%s)" % (sig_res["reason"], ", ".join(sig_res["files"]))
                         if sig_res["files"] else "skipped: %s" % sig_res["reason"]))

    return {
        "stubs": installed,
        "redirects": counts,
        "files_changed": files_changed,
        "hidden_api": res,
        "kksdk_sig": sig_res,
    }


def main():
    if len(sys.argv) != 2:
        print("usage: python3 apply_patch.py <apktool-work-dir>")
        return 2
    summary = patch_workdir(sys.argv[1])
    print("done. summary: stubs=%d redirects=%d files_changed=%d hidden_api=%s kksdk_sig=%s"
          % (len(summary["stubs"]), sum(summary["redirects"].values()),
             summary["files_changed"], summary["hidden_api"]["applied"],
             summary["kksdk_sig"]["applied"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
