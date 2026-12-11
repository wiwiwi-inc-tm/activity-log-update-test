#!/usr/bin/env bash
set -euo pipefail

root=$PWD
app=$1
bundles=$2
key=$3
public=$4
export APPIMAGE_EXTRACT_AND_RUN=1
cd "$app"
for version in 1.83.0 1.83.1; do
  python3 "$root/s6/prepare.py" . "$public" "$version"
  pnpm desktop:build --bundles "$bundles" --no-sign
  out="$root/out/$version"
  mkdir -p "$out"
  dir=target/release/bundle
  if [[ ",$bundles," == *,app,* ]]; then
    tar -czf "$out/s6-$version.app.tar.gz" -C "$dir/macos" "Activity Log S6.app"
  fi
  for bundle in nsis appimage deb rpm; do
    if [[ ",$bundles," != *,"$bundle",* ]]; then continue; fi
    case "$bundle" in
      nsis) cp "$dir/nsis/"*"_${version}_"*-setup.exe "$out/s6-$version-setup.exe";;
      appimage) cp "$dir/appimage/"*"_${version}_"*.AppImage "$out/s6-$version.AppImage";;
      deb) cp "$dir/deb/"*"_${version}_"*.deb "$out/s6-$version.deb";;
      rpm) cp "$dir/rpm/"*"-${version}-"*.rpm "$out/s6-$version.rpm";;
    esac
  done
  for asset in "$out/"*; do
    if [[ "$asset" == *.sig ]]; then continue; fi
    cargo tauri signer sign --private-key-path "$key" --app-version "$version" "$asset" > /dev/null
  done
done
