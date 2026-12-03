#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
patch_apk.py - one-shot orchestrator for patching the vivo "Smart Remote"
APK so it runs on non-vivo phones (MIUI / HyperOS etc.).

Pipeline:
  1. apktool: decompile APK -> smali        (build/work)
  2. apply_patch.py: stubs + redirects + hidden-API fix
  3. apktool: rebuild smali -> APK          (build/patched-unsigned.apk)
  4. uber-apk-signer: zipalign + v1/v2/v3 debug-sign
  5. verify_apk.py: re-decompile final APK and assert every patch is present
  6. copy result to out/<name>-patched-signed.apk

Usage:
  python3 patch_apk.py "/sdcard/Download/Smart Remote.apk"
  python3 patch_apk.py input.apk --no-verify --keep-work

Tool jars are expected at tools/apktool.jar and tools/uber-apk-signer.jar
(run setup-termux.sh first). Override with env: APKTOOL_JAR / SIGNER_JAR /
JAVA_OPTS (e.g. JAVA_OPTS="-Xmx1g").

aapt2 handling: apktool's bundled aapt2 binaries are x86_64/macosx/windows
ELF images that cannot execute on ARM devices (Termux) - the rebuild would
die with "could not exec ... ELF: not found". The script therefore passes
apktool's --aapt option pointing at a system aapt2 when one is available:
  - explicit override via env AAPT2_BIN=/path/to/aapt2
  - otherwise the aapt2 found on PATH (Termux: pkg install aapt2)
  - otherwise the bundled binary is used (x86_64 / mac / windows hosts)
"""

import argparse
import os
import re
import shutil
import subprocess
import sys

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_DIR = os.path.dirname(SCRIPT_DIR)

APKTOOL_JAR = os.environ.get("APKTOOL_JAR") or os.path.join(PROJECT_DIR, "tools", "apktool.jar")
SIGNER_JAR = os.environ.get("SIGNER_JAR") or os.path.join(PROJECT_DIR, "tools", "uber-apk-signer.jar")

BUILD_DIR = os.path.join(PROJECT_DIR, "build")
OUT_DIR = os.path.join(PROJECT_DIR, "out")

sys.path.insert(0, SCRIPT_DIR)
import apply_patch  # noqa: E402


def run(cmd, cwd=PROJECT_DIR):
    print("  $ %s" % " ".join('"%s"' % c if " " in c else c for c in cmd))
    java_opts = os.environ.get("JAVA_OPTS", "")
    if cmd[0] == "java" and java_opts:
        cmd = cmd[:1] + java_opts.split() + cmd[1:]
    proc = subprocess.run(cmd, cwd=cwd)
    if proc.returncode != 0:
        raise RuntimeError("command failed (exit %d): %s" % (proc.returncode, cmd[0]))


def sanitize(name):
    name = os.path.splitext(os.path.basename(name))[0]
    return re.sub(r"[^A-Za-z0-9._-]+", "-", name).strip("-") or "apk"


def resolve_system_aapt2():
    """Locate a usable aapt2 outside apktool.

    Needed on ARM/Termux where apktool's bundled prebuilt binaries
    (prebuilt/linux/aapt2 - an x86_64 ELF) cannot be executed by the
    Android kernel; passing --aapt <path> makes apktool use the Termux
    native aapt2 instead of extracting its own.
    """
    override = os.environ.get("AAPT2_BIN")
    if override:
        if os.path.isfile(override):
            return os.path.abspath(override)
        print("  WARNING: AAPT2_BIN=%s does not exist - ignoring" % override)
    return shutil.which("aapt2")


def main():
    ap = argparse.ArgumentParser(description="Patch vivo Smart Remote APK for non-vivo phones")
    ap.add_argument("apk", help="path to the original vivo Smart Remote APK")
    ap.add_argument("--no-verify", action="store_true", help="skip post-build verification")
    ap.add_argument("--keep-work", action="store_true", help="keep the decompiled build/work dir")
    args = ap.parse_args()

    src = os.path.abspath(args.apk)
    if not os.path.isfile(src):
        print("ERROR: input APK not found: %s" % src)
        return 2
    for jar, hint in ((APKTOOL_JAR, "tools/apktool.jar"), (SIGNER_JAR, "tools/uber-apk-signer.jar")):
        if not os.path.isfile(jar):
            print("ERROR: %s missing - run setup-termux.sh first (or set env override)" % hint)
            return 2

    stem = sanitize(src)
    os.makedirs(BUILD_DIR, exist_ok=True)
    os.makedirs(OUT_DIR, exist_ok=True)
    work = os.path.join(BUILD_DIR, "work")
    unsigned = os.path.join(BUILD_DIR, "patched-unsigned.apk")
    signed_dir = os.path.join(BUILD_DIR, "signed")

    shutil.rmtree(work, ignore_errors=True)
    shutil.rmtree(signed_dir, ignore_errors=True)
    if os.path.exists(unsigned):
        os.remove(unsigned)

    print("=== [1/5] decompile: apktool d ===")
    run(["java", "-jar", APKTOOL_JAR, "d", "--no-res", "-f", "-o", work, src])

    print("=== [2/5] apply smali patches ===")
    summary = apply_patch.patch_workdir(work)

    print("=== [3/5] rebuild: apktool b ===")
    build_cmd = ["java", "-jar", APKTOOL_JAR, "b"]
    aapt2 = resolve_system_aapt2()
    if aapt2:
        print("  system aapt2 detected: %s" % aapt2)
        print("  -> apktool --aapt will use it (bundled binaries are x86-only and")
        print("     cannot run on ARM devices such as Termux)")
        build_cmd += ["--aapt", aapt2]
    else:
        print("  no system aapt2 found - using apktool's bundled binary")
    build_cmd += [work, "-o", unsigned]
    run(build_cmd)

    print("=== [4/5] zipalign + debug-sign: uber-apk-signer ===")
    run(["java", "-jar", SIGNER_JAR, "-a", unsigned, "--allowResign", "--out", signed_dir])

    signed_candidates = [f for f in os.listdir(signed_dir) if f.endswith(".apk")]
    if not signed_candidates:
        raise RuntimeError("uber-apk-signer produced no APK in %s" % signed_dir)
    signed = os.path.join(signed_dir, sorted(signed_candidates)[0])

    final = os.path.join(OUT_DIR, "%s-patched-signed.apk" % stem)
    shutil.copyfile(signed, final)

    print("=== [5/5] verify final APK ===")
    if args.no_verify:
        print("  skipped (--no-verify)")
        ok = True
    else:
        import verify_apk
        ok = verify_apk.verify(final, build_dir=BUILD_DIR)

    if not args.keep_work:
        shutil.rmtree(work, ignore_errors=True)

    print("")
    print("PATCH SUMMARY")
    print("  input APK          : %s" % src)
    print("  output APK         : %s" % final)
    print("  stub classes       : %d installed" % len(summary["stubs"]))
    print("  redirected refs    : %d" % sum(summary["redirects"].values()))
    print("  hidden-API fix     : %s" % ("applied" if summary["hidden_api"]["applied"] else "skipped!"))
    print("  Kookong sig bypass : %s" % (summary["kksdk_sig"]["reason"] if summary["kksdk_sig"]["files"] else "skipped!"))
    print("  verification       : %s" % ("PASS" if ok else "FAIL"))
    print("")
    print("INSTALL (on the phone):")
    print("  - first time: uninstall the original vivo app, then install this APK")
    print("  - updates from previously patched builds install over without uninstall")
    print("  ( uber-apk-signer signs with its fixed built-in debug key, so all")
    print("    builds made with this project share the same signature )")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
