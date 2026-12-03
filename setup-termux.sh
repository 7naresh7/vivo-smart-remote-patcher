#!/usr/bin/env bash
# setup-termux.sh - one-time setup of the build environment inside Termux.
# Installs Java + Python via the Termux package manager and downloads the
# two build-tool jars into tools/.
set -e
cd "$(dirname "$0")"

echo "[*] Installing Termux packages (this needs network, ~200 MB) ..."
pkg update -y
# openjdk-17: runs apktool + uber-apk-signer
# python:    runs the patch scripts
# aapt2:     native ARM build of Android's resource compiler. REQUIRED on
#            Termux - apktool's bundled aapt2 is an x86_64 ELF that Android
#            cannot execute ("could not exec ... ELF: not found"), so the
#            patcher passes this native one to apktool via --aapt.
pkg install -y openjdk-17 python aapt2

echo "[*] Downloading build tools ..."
mkdir -p tools
if [ ! -f tools/apktool.jar ]; then
    curl -fL --progress-bar \
        -o tools/apktool.jar \
        https://github.com/iBotPeaches/Apktool/releases/download/v2.11.1/apktool_2.11.1.jar
else
    echo "    tools/apktool.jar already present"
fi
if [ ! -f tools/uber-apk-signer.jar ]; then
    curl -fL --progress-bar \
        -o tools/uber-apk-signer.jar \
        https://github.com/patrickfav/uber-apk-signer/releases/download/v1.3.0/uber-apk-signer-1.3.0.jar
else
    echo "    tools/uber-apk-signer.jar already present"
fi

echo "[*] Checking java ..."
java -version 2>&1 | head -n 1
command -v aapt2 >/dev/null 2>&1 && aapt2 version | head -n 1

echo ""
echo "[+] Setup complete."
echo "    If your APK lives in the phone storage, run once first:"
echo "        termux-setup-storage"
echo "    then patch with:"
echo "        ./patch.sh \"/sdcard/Download/Smart Remote.apk\""
