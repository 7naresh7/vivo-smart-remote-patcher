#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
verify_apk.py - assert that a patched Smart Remote APK really contains all
patches. Re-decompiles the APK with apktool (--no-res, faster) into a temp
dir and checks:

  A. no direct access to hidden API  Landroid/content/res/Configuration;->windowConfiguration
  B. no references left to the three hidden vivo framework classes
     (Landroid/util/FtFeature; / Landroid/os/FtBuild; / Landroid/util/FtDeviceInfo;)
  C. the 5 compat stub classes are packaged
  D. ScreenUtils methods d()/g() contain the patched constant bodies
  E. original IRDeviceManageActivity onboarding branch is preserved
  F. SystemFilletListener.onSystemFilletChanged(II)V stub present
  G. IR path intact (ConsumerIrManager;->transmit + Kookong engine)
  H. Kookong native signature bypass present in libkksdk.so

Exit code 0 = PASS, 1 = FAIL. Usable standalone:
  python3 verify_apk.py /path/to/patched.apk
"""

import os
import re
import shutil
import subprocess
import sys

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_DIR = os.path.dirname(SCRIPT_DIR)
APKTOOL_JAR = os.environ.get("APKTOOL_JAR") or os.path.join(PROJECT_DIR, "tools", "apktool.jar")

sys.path.insert(0, SCRIPT_DIR)
from apply_patch import KKSDK_SIG_PATCHES  # noqa: E402

HIDDEN_FIELD = "Landroid/content/res/Configuration;->windowConfiguration"
FORBIDDEN_DESCRIPTORS = [
    "Landroid/util/FtFeature;",
    "Landroid/os/FtBuild;",
    "Landroid/util/FtDeviceInfo;",
]
STUB_CLASSES = [
    "com/vivo/vhome/compat/FtFeatureCompat.smali",
    "com/vivo/vhome/compat/FtBuildCompat.smali",
    "com/vivo/vhome/compat/FtDeviceInfoCompat.smali",
    "vivo/app/themeicon/SystemFilletListener.smali",
    "com/vivo/framework/themeicon/ThemeIconManager.smali",
]


def decompile(apk, out_dir):
    shutil.rmtree(out_dir, ignore_errors=True)
    subprocess.run(["java", "-jar", APKTOOL_JAR, "d", "-f", "--no-res", "-o", out_dir, apk],
                   check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return out_dir


def smali_files(out_dir):
    for root, _dirs, files in os.walk(out_dir):
        for fn in files:
            if fn.endswith(".smali"):
                yield os.path.join(root, fn)


def find_e_smali(out_dir):
    for path in smali_files(out_dir):
        if path.replace("\\", "/").endswith("com/vivo/vhome/utils/e.smali"):
            return path
    return None


def verify(apk, build_dir=None):
    out_dir = os.path.join(build_dir or os.path.join(PROJECT_DIR, "build"), "verify")
    print("  decompiling %s for verification ..." % os.path.basename(apk))
    decompile(apk, out_dir)

    failures = []

    # A+B: forbidden descriptor scan
    counts = {d: 0 for d in [HIDDEN_FIELD] + FORBIDDEN_DESCRIPTORS}
    transmit = 0
    for path in smali_files(out_dir):
        with open(path, "r", encoding="utf-8", errors="surrogateescape") as fh:
            text = fh.read()
        for d in counts:
            counts[d] += text.count(d)
        transmit += text.count("ConsumerIrManager;->transmit")

    if counts[HIDDEN_FIELD]:
        failures.append("A: hidden API windowConfiguration still accessed (%d x)" % counts[HIDDEN_FIELD])
    else:
        print("  [PASS] A: no direct windowConfiguration access")
    for d in FORBIDDEN_DESCRIPTORS:
        if counts[d]:
            failures.append("B: unredirected reference to %s (%d x)" % (d, counts[d]))
    if not any("B:" in f for f in failures):
        print("  [PASS] B: all hidden vivo framework refs redirected")

    # C: stub classes packaged
    missing = [s for s in STUB_CLASSES if not os.path.isfile(os.path.join(out_dir, "smali", s))]
    if missing:
        failures.append("C: stub classes missing: %s" % ", ".join(missing))
    else:
        print("  [PASS] C: all 5 stub classes packaged")

    # D: patched ScreenUtils bodies
    e_path = find_e_smali(out_dir)
    if e_path is None:
        failures.append("D: com/vivo/vhome/utils/e.smali not found")
    else:
        with open(e_path, "r", encoding="utf-8") as fh:
            text = fh.read()
        d_ok = re.search(r"\.method public static d\(Landroid/content/Context;\)I\s*\.locals 1\s*const/4 v0, -0x1", text)
        g_ok = re.search(r"\.method public static g\(Landroid/app/Activity;\)Z\s*\.locals 1\s*const/4 v0, 0x0", text)
        if d_ok and g_ok:
            print("  [PASS] D: ScreenUtils d()/g() contain patched bodies")
        else:
            failures.append("D: ScreenUtils d()/g() do not look patched")

    # E: preserve the original first-launch branch. Do not force the result of
    # utils.a.t() to false: the user's working APK confirms that doing so
    # suppresses the normal Add Remote UI on their device.
    manage_path = os.path.join(out_dir, "smali", "com/vivo/vhome/ir/ui/IRDeviceManageActivity.smali")
    if not os.path.isfile(manage_path):
        failures.append("E: IRDeviceManageActivity not found")
    else:
        with open(manage_path, "r", encoding="utf-8") as fh:
            manage_text = fh.read()
        call_pos = manage_text.find("invoke-static {}, Lcom/vivo/vhome/utils/a;->t()Z")
        snippet = manage_text[call_pos:call_pos + 240] if call_pos >= 0 else ""
        branch_ok = (
            "move-result p1" in snippet
            and "if-eqz p1, :cond_a" in snippet
            and "# PATCHED: skip Vivo-only first-run instructions" not in snippet
            and "const/4 p1, 0x0" not in snippet
        )
        if branch_ok:
            print("  [PASS] E: original first-launch logic preserved")
        else:
            failures.append("E: first-launch logic was modified or not found")

    # F: match the working reference's theme-icon callback contract.
    listener_path = os.path.join(out_dir, "smali", "vivo/app/themeicon/SystemFilletListener.smali")
    if os.path.isfile(listener_path):
        with open(listener_path, "r", encoding="utf-8") as fh:
            listener_text = fh.read()
        if re.search(r"\.method public onSystemFilletChanged\(II\)V", listener_text):
            print("  [PASS] F: SystemFilletListener callback stub present")
        else:
            failures.append("F: SystemFilletListener.onSystemFilletChanged(II)V missing")
    else:
        failures.append("F: SystemFilletListener stub missing")

    # G: IR path intact
    if transmit >= 1:
        print("  [PASS] G: ConsumerIrManager transmit path present (%d refs)" % transmit)
    else:
        failures.append("G: ConsumerIrManager;->transmit missing - IR broken!")

    # H: native Kookong signature bypass present in libkksdk.so
    checked_libs = []
    for rel, orig_bytes, patched_bytes in KKSDK_SIG_PATCHES:
        lib_path = os.path.join(out_dir, rel)
        if not os.path.isfile(lib_path):
            continue
        with open(lib_path, "rb") as fh:
            data = fh.read()
        if patched_bytes in data and orig_bytes not in data:
            checked_libs.append(rel)
        else:
            failures.append("H: %s native signature check is not bypassed" % rel)
    if not checked_libs and not any("H:" in f for f in failures):
        failures.append("H: no libkksdk.so found in APK")
    elif not any("H:" in f for f in failures):
        print("  [PASS] H: Kookong native signature bypass present (%s)" % ", ".join(checked_libs))

    shutil.rmtree(out_dir, ignore_errors=True)

    if failures:
        print("  VERIFY FAIL:")
        for f in failures:
            print("    - %s" % f)
        return False
    print("  VERIFY PASS: all patches present in final APK")
    return True


def main():
    if len(sys.argv) != 2:
        print("usage: python3 verify_apk.py <patched.apk>")
        return 2
    return 0 if verify(os.path.abspath(sys.argv[1])) else 1


if __name__ == "__main__":
    sys.exit(main())
