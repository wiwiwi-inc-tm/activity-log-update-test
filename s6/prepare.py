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
    ))''', '''    let name = match s6_dir() {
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

change("core/src/update/mod.rs", "pub fn manifest_url() -> Url {", """pub fn s6_dir() -> Option<std::path::PathBuf> {
    std::env::args_os().skip(1).find_map(|arg| {
        arg.to_str()?.strip_prefix("--s6-dir=").map(std::path::PathBuf::from)
    }).or_else(|| std::env::var_os("S6_TEST_DIR").map(std::path::PathBuf::from))
}

pub fn manifest_url() -> Url {""")
change("core/src/platform/dirs.rs", "    env::var_os(name)", """    if let Some(directory) = crate::update::s6_dir() {
        match name {
            "ACTIVITY_LOG_CONFIG" => return Some(directory.join("config.toml")),
            "ACTIVITY_LOG_CACHE_DIR" => return Some(directory.join("cache")),
            "S6_TEST_HOME" => return Some(directory.join("home")),
            _ => {}
        }
    }
    env::var_os(name)""")
change("core/src/profile/mod.rs", '"activity-log",', '"activity-log-s6",')
change("core/src/profile/mod.rs", '"activity-log-dev",', '"activity-log-s6-dev",')
change("core/src/platform/secret_store/macos.rs",
       'const SERVICE: &str = "Activity Log";', 'const SERVICE: &str = "Activity Log S6";')
