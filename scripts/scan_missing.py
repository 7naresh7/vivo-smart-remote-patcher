#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
scan_missing.py - diagnostic: list every class referenced by the decompiled
smali that is neither packaged in the APK nor part of the standard Android
framework. Use this when the patched app crashes with NoClassDefFoundError:
if the class named in the logcat shows up here, it needs a stub (add it to
scripts/stubs/ and re-run patch.sh).

Usage:
  python3 scan_missing.py <apktool-work-dir>          (e.g. build/work)
"""

import os
import re
import sys

# stub classes shipped in scripts/stubs (relative to this script)
STUB_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "stubs")

# prefixes that the Android framework always provides
FRAMEWORK_PREFIXES = (
    "java/", "javax/", "android/", "dalvik/", "junit/",
    "org/apache/", "org/json/", "org/w3c/", "org/xml/", "org/xmlpull/",
)

DESCRIPTOR_RE = re.compile(r"L[0-9A-Za-z_$][0-9A-Za-z_$/-]*;")


def smali_dirs(work):
    return [os.path.join(work, n) for n in sorted(os.listdir(work))
            if n.startswith("smali") and os.path.isdir(os.path.join(work, n))]


def defined_classes(work):
    """Class names derived from smali file paths inside each smali* dir."""
    classes = set()
    for sd in smali_dirs(work):
        for root, _dirs, files in os.walk(sd):
            for fn in files:
                if fn.endswith(".smali"):
                    rel = os.path.relpath(os.path.join(root, fn), sd).replace("\\", "/")
                    classes.add(rel[:-6])  # strip .smali
    return classes


def stub_classes():
    """Class names covered by shipped stubs (walk scripts/stubs directly)."""
    classes = set()
    for root, _dirs, files in os.walk(STUB_DIR):
        for fn in files:
            if fn.endswith(".smali"):
                rel = os.path.relpath(os.path.join(root, fn), STUB_DIR).replace("\\", "/")
                classes.add(rel[:-6])
    return classes


def main():
    if len(sys.argv) != 2:
        print("usage: python3 scan_missing.py <apktool-work-dir>")
        return 2
    work = sys.argv[1]
    if not os.path.isdir(work):
        print("ERROR: work dir not found: %s" % work)
        return 2

    defined = defined_classes(work)
    if not defined:
        print("ERROR: no smali classes found under %s (not an apktool work dir?)" % work)
        return 2

    # classes already covered by shipped stubs (e.g. the two themeicon ones)
    stubbed = stub_classes()

    # collect referenced class descriptors, skipping const-string lines
    # (string constants like "LBACK;" inside "CALLBACK" would be false hits)
    missing = {}
    refs = 0
    for sd in smali_dirs(work):
        for root, _dirs, files in os.walk(sd):
            for fn in files:
                if not fn.endswith(".smali"):
                    continue
                path = os.path.join(root, fn)
                rel = os.path.relpath(path, work).replace("\\", "/")
                with open(path, "r", encoding="utf-8", errors="surrogateescape") as fh:
                    for line in fh:
                        stripped = line.strip()
                        # skip comments, string constants, and annotation
                        # signature values (generic signatures split across
                        # lines like "TE;>.Abstract" / "LinkedIterator;")
                        if (stripped.startswith("const-string")
                                or stripped.startswith("#")
                                or stripped.startswith('"')):
                            continue
                        for m in DESCRIPTOR_RE.finditer(line):
                            cls = m.group(0)[1:-1]
                            refs += 1
                            if cls in defined:
                                continue
                            if cls.startswith(FRAMEWORK_PREFIXES):
                                continue
                            missing.setdefault(cls, rel)

    stubbed_hits = sorted(c for c in list(missing) if c in stubbed)
    for c in stubbed_hits:
        del missing[c]

    print("referenced class descriptors: %d" % refs)
    print("classes already covered by shipped stubs: %d" % len(stubbed_hits))
    for c in stubbed_hits:
        print("  [stub] %s" % c)
    if not missing:
        print("no other missing classes - all referenced classes are packaged,")
        print("framework classes, or covered by stubs")
        return 0

    by_pkg = {}
    for cls, f in sorted(missing.items()):
        pkg = cls.rsplit("/", 1)[0] if "/" in cls else cls
        by_pkg.setdefault(pkg, []).append((cls, f))

    print("classes referenced but NOT packaged (framework excluded), by package:")
    for pkg in sorted(by_pkg):
        print("  %s  (%d classes)" % (pkg, len(by_pkg[pkg])))
    print("")
    print("NOTE: androidx/kotlin/com.google groups are normally bundled inside the")
    print("APK as their own smali files; if they appear here the app only carries")
    print("part of them and usually never touches the rest (compile-time-only or")
    print("reflection-protected). Short obfuscated groups (a0, a1, ...) matter")
    print("most: a class from those that shows up in a runtime")
    print("NoClassDefFoundError needs a stub in scripts/stubs/.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
