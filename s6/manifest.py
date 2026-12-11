import base64
import json
import shutil
import sys
from pathlib import Path

output = Path(sys.argv[1])
key = Path(__file__).with_name("test.pub").read_text().strip()
raw_key = base64.b64decode(base64.b64decode(key).splitlines()[1])
key_id = f"{int.from_bytes(raw_key[2:10], 'little'):016X}"
version = "1.83.1"
builds = output / version
source = "https://github.com/wiwiwi-inc-tm/activity-log-update-test/releases/download"
targets = {
    "darwin-aarch64-app": "app.tar.gz",
    "linux-x86_64-appimage": "AppImage",
    "linux-x86_64-deb": "deb",
    "linux-x86_64-rpm": "rpm",
    "windows-x86_64-nsis": "exe",
}

def existing(filename):
    if len(sys.argv) < 3:
        return {}
    previous = Path(sys.argv[2]) / filename
    data = json.loads(previous.read_text())
    assert data["version"] == version
    return data["platforms"]


good = existing("latest.json")
bad = existing("latest-bad.json")
for target, extension in targets.items():
    suffix = f".{extension}" if extension != "exe" else "-setup.exe"
    asset = builds / f"s6-{version}{suffix}"
    if not asset.exists():
        continue
    corrupted = builds / f"bad-{asset.name}"
    shutil.copyfile(asset, corrupted)
    with corrupted.open("r+b") as stream:
        stream.seek(asset.stat().st_size // 2)
        original = stream.read(1)
        stream.seek(-1, 1)
        stream.write(bytes([original[0] ^ 1]))
    signature = asset.with_name(asset.name + ".sig").read_text().strip()
    for platform, result in [(asset, good), (corrupted, bad)]:
        result[f"{target}-{key_id}"] = {
            "signature": signature,
            "url": f"{source}/v{version}/{platform.name}",
        }
if not good:
    sys.exit("No signed release targets")
for filename, platforms in [("latest.json", good), ("latest-bad.json", bad)]:
    (builds / filename).write_text(json.dumps({"version": version, "platforms": platforms}))
print("Published targets:", ", ".join(good))
