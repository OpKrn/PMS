#!/bin/sh
set -eu

PROJECT_ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/../.." && pwd)
APPDIR="$PROJECT_ROOT/AppDir"
OUTPUT="$PROJECT_ROOT/dist/PMS-x86_64.AppImage"
APPIMAGETOOL=${APPIMAGETOOL:-appimagetool}

mkdir -p "$APPDIR/usr/bin" "$APPDIR/usr/share/icons/hicolor/scalable/apps"
install -m 755 "$PROJECT_ROOT/dist/PMS" "$APPDIR/usr/bin/PMS"
install -m 755 "$PROJECT_ROOT/packaging/linux/AppRun" "$APPDIR/AppRun"
install -m 644 "$PROJECT_ROOT/packaging/linux/pms.desktop" "$APPDIR/PMS.desktop"
install -m 644 "$PROJECT_ROOT/packaging/linux/pms.svg" "$APPDIR/pms.svg"
install -m 644 "$PROJECT_ROOT/packaging/linux/pms.svg" "$APPDIR/.DirIcon"
install -m 644 "$PROJECT_ROOT/packaging/linux/pms.svg" \
  "$APPDIR/usr/share/icons/hicolor/scalable/apps/pms.svg"

ARCH=x86_64 "$APPIMAGETOOL" --no-appstream "$APPDIR" "$OUTPUT"
