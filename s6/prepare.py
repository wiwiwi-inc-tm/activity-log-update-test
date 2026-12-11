import json
import re
import shutil
import sys
from pathlib import Path

here = Path(__file__).parent.resolve()
app = Path(sys.argv[1])
key = Path(sys.argv[2]).read_text().strip()
version = sys.argv[3]
config_path = app / "desktop/tauri.conf.json"
config = json.loads(config_path.read_text())
config["productName"] = "Activity Log S6"
config["identifier"] = "com.activitylog.s6"
config["app"]["windows"][0]["title"] = "Activity Log S6"
config["plugins"]["deep-link"]["desktop"]["schemes"] = ["activity-log-s6"]
config["plugins"]["updater"]["pubkey"] = key
config_path.write_text(json.dumps(config, indent=2) + "\n")

def change(relative, old, new):
    path = app / relative
    source = path.read_text()
    if new not in source:
        assert old in source, relative
        path.write_text(source.replace(old, new, 1))

cargo = app / "Cargo.toml"
cargo.write_text(re.sub(r'^version = "[^"]+"$', f'version = "{version}"', cargo.read_text(), count=1, flags=re.M))

change("core/src/update/mod.rs", 'pub const REPOSITORY: &str = "wiwiwi-inc-tm/activity-log";', 'pub const REPOSITORY: &str = "wiwiwi-inc-tm/activity-log-update-test";')
change("core/src/update/mod.rs", '''    Url::parse(&format!(
        "https://github.com/{REPOSITORY}/releases/latest/download/latest.json"
    ))''', '''    let directory = std::env::var_os("S6_TEST_DIR").map(std::path::PathBuf::from);
    let name = match directory {
        Some(directory) => {
            use std::io::Write;
            if let Ok(mut requests) = std::fs::OpenOptions::new()
                .append(true).create(true).open(directory.join("requests.log"))
            {
                let _ = writeln!(requests, "{}", chrono::Utc::now().to_rfc3339());
            }
            if directory.join("tamper").is_file() { "latest-bad.json" }
            else { "latest.json" }
        }
        None => "latest.json",
    };
    Url::parse(&format!(
        "https://github.com/{REPOSITORY}/releases/latest/download/{name}"
    ))''')
change("core/src/platform/dirs.rs", '    env_path("HOME")', '    env_path("S6_TEST_HOME").or_else(|| env_path("HOME"))')
change("desktop/src/lib.rs", 'mod updater;', 'mod updater;\nmod s6_probe;')
change("desktop/src/lib.rs", '            crate::updater::get_update_state,', '            crate::s6_probe::s6_observe,\n            crate::updater::get_update_state,')
change("desktop/src/lib.rs", '            crate::updater::start(app.handle());', '            crate::updater::start(app.handle());\n            crate::s6_probe::start(app.handle());')
for extension in ("rs", "js"):
    shutil.copyfile(here / f"probe.{extension}", app / f"desktop/src/s6_probe.{extension}")
