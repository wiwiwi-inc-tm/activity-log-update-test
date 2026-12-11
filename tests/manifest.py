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
prior = Path("prior/latest.json")
existing = json.loads(prior.read_text())["platforms"] if prior.is_file() else {}
manifest = {
    "version": "1.0.1",
    "platforms": existing | {
        target: {
            "signature": (builds / (name + ".sig")).read_text().strip(),
            "url": f"{endpoint}/{name}",
        }
        for target, name in targets.items()
        if (builds / (name + ".sig")).is_file()
    },
}
(builds / "latest.json").write_text(json.dumps(manifest, indent=2))
