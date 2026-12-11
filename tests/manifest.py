import json
from pathlib import Path

endpoint = "https://github.com/wiwiwi-inc-tm/activity-log-update-test/releases/download/v1.0.1"
builds = Path("out/1.0.1")
targets = {
    "app": "s0-1.0.1.app.tar.gz",
    "nsis": "s0-1.0.1-setup.exe",
    "appimage": "s0-1.0.1.AppImage",
    "deb": "s0-1.0.1.deb",
    "rpm": "s0-1.0.1.rpm",
}
manifest = {
    "version": "1.0.1",
    "platforms": {
        target: {
            "signature": (builds / (name + ".sig")).read_text().strip(),
            "url": f"{endpoint}/{name}",
        }
        for target, name in targets.items()
    },
}
(builds / "latest.json").write_text(json.dumps(manifest, indent=2))
