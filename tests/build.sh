#!/usr/bin/env bash
set -euo pipefail

bundles=$1
release_key=$2
export CARGO_TARGET_DIR="$PWD/src-tauri/target"
for version in 1.0.0 1.0.1; do
  python - "$version" <<'PY'
import re, sys
from pathlib import Path
for name in ["Cargo.toml", "tauri.conf.json"]:
    path = Path("src-tauri") / name
    path.write_text(re.sub(r'1\.0\.[01]', sys.argv[1], path.read_text(), count=1))
PY
  rm -rf "$CARGO_TARGET_DIR/release/bundle"
  cargo tauri build --bundles "$bundles" --no-sign --verbose
  mkdir -p "out/$version"
  out="$PWD/out/$version"
  (
    cd "$CARGO_TARGET_DIR/release/bundle"
    for folder in macos nsis appimage deb rpm; do
      if [[ ! -d "$folder" ]]; then continue; fi
      case "$folder" in
        macos)
          tar -czf "$out/s0-$version.app.tar.gz" -C macos "Activity Log Update Test.app"
          file="$out/s0-$version.app.tar.gz"
          ;;
        nsis)
          cp nsis/*-setup.exe "$out/s0-$version-setup.exe"
          file="$out/s0-$version-setup.exe"
          ;;
        appimage)
          cp appimage/*.AppImage "$out/s0-$version.AppImage"
          file="$out/s0-$version.AppImage"
          ;;
        deb|rpm)
          cp "$folder"/*."$folder" "$out/s0-$version.$folder"
          file="$out/s0-$version.$folder"
          ;;
      esac
      cargo tauri signer sign --private-key-path "$release_key" --app-version "$version" "$file"
    done
  )
done
