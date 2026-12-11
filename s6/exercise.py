import csv
import ctypes
import datetime as dt
import hashlib
import http.server
import json
import os
import pathlib
import shutil
import signal
import subprocess as sp
import sys
import threading
import time
import urllib.parse
import urllib.request

N, NEXT = "1.83.0", "1.83.1"
BASE = "https://github.com/wiwiwi-inc-tm/activity-log-update-test/releases/download"
bundle = sys.argv[1]
test_export = (bundle == "appimage" and
               json.loads(pathlib.Path("s6/run").read_text()).get("exportGtk", False))
state = pathlib.Path(os.environ["S6_TEST_DIR"]).resolve()
cache_directory = state / "cache"
if bundle == "nsis":
    state = pathlib.Path(os.environ["APPDATA"]) / "activity-log"
    cache_directory = pathlib.Path(os.environ["LOCALAPPDATA"]) / "activity-log" / "cache"
    os.environ["S6_TEST_DIR"] = str(state)
evidence = pathlib.Path("out/evidence").resolve()
evidence.mkdir(parents=True, exist_ok=True)
state.mkdir(parents=True, exist_ok=True, mode=0o700)
events = state / "observations.jsonl"
paths = set()
processes = set()
tests = {}
server_requests = []

def record(test, status, **evidence):
    result = {"criterion": test, "status": status, **evidence}
    tests[test] = result
    print(json.dumps(result), flush=True)
    (globals()["evidence"] / "results.json").write_text(json.dumps(list(tests.values()), indent=2))

def check(test, boolean, **evidence):
    record(test, "pass" if boolean else "fail", **evidence)

def now():
    return dt.datetime.now(dt.timezone.utc)

def observe(action="snapshot"):
    control = state / "control"
    pending = control.with_suffix(".tmp")
    if control.exists():
        control.unlink()
    old = events.read_bytes().rfind(b"\n") + 1 if events.exists() else 0
    pending.write_text(action)
    pending.replace(control)
    until = time.monotonic() + 2.5
    while time.monotonic() < until:
        if events.exists():
            with events.open("rb") as stream:
                stream.seek(old)
                for line in stream:
                    try:
                        message = json.loads(line)
                    except ValueError:
                        continue
                    if (isinstance(message, dict)
                            and isinstance(message.get("observation"), dict)
                            and message["observation"].get("action") == action):
                        processes.add(message["pid"])
                        return message
        time.sleep(0.08)
    return {}

def wait_for(predicate, description, seconds=60):
    until = time.monotonic() + seconds
    while time.monotonic() < until:
        row = observe()
        if row and predicate(row):
            return row
        time.sleep(0.14)
    raise RuntimeError(f"Timed out waiting for {description}")

def values(row):
    return row.get("observation", {})

def status(row):
    return values(row).get("update", {}).get("state", {})

def runtime(row):
    return values(row).get("runtime", {})

def ready(row):
    return runtime(row).get("activity", {}).get("state", {}).get("kind") == "ready"

def version(row):
    return row.get("binaryVersion")

def section(name):
    result = observe(name)
    if values(result).get("error") or not result:
        raise RuntimeError(f"Could not open {name}: {values(result)}")

def launch(app, offline=False):
    env = dict(os.environ)
    if offline:
        for name in ("HTTPS_PROXY", "https_proxy"):
            env[name] = "http://127.0.0.1:1"
        for name in ("NO_PROXY", "no_proxy"):
            env[name] = "127.0.0.1"
    start = now()
    out = evidence / ("offline-stderr.log" if offline else "desktop-stderr.log")
    command = [str(app), f"--s6-dir={state}"]
    if bundle == "app" and os.getenv("S6_LAUNCH_SERVICES"):
        command = ["/usr/bin/open", "-n", "-W"]
        for name in ("HTTPS_PROXY", "https_proxy", "NO_PROXY", "no_proxy"):
            if name in env:
                command.extend(["--env", f"{name}={env[name]}"])
        command.extend([str(app.parents[2]), "--args", f"--s6-dir={state}"])
    with out.open("ab") as log:
        proc = sp.Popen(command, env=env, stdout=log, stderr=log)
    processes.add(proc.pid)
    return proc, start

def wait_dead(pid):
    until = time.monotonic() + 12
    while time.monotonic() < until:
        if os.name == "nt":
            kernel = ctypes.windll.kernel32
            handle = kernel.OpenProcess(0x100000, False, pid)
            if not handle:
                return True
            try:
                if kernel.WaitForSingleObject(handle, 0) == 0:
                    return True
            finally:
                kernel.CloseHandle(handle)
        else:
            try:
                waited = os.waitpid(pid, os.WNOHANG)
                if waited[0]:
                    return True
            except ChildProcessError:
                if sys.platform == "linux":
                    try:
                        stat = pathlib.Path(f"/proc/{pid}/stat").read_text()
                    except FileNotFoundError:
                        return True
                    if stat.rpartition(") ")[2].startswith("Z "):
                        return True
                try:
                    os.kill(pid, 0)
                except ProcessLookupError:
                    return True
        time.sleep(0.1)
    return False

def stop(pid):
    if os.name == "nt":
        sp.run(["taskkill", "/F", "/T", "/PID", str(pid)], capture_output=True)
    else:
        try:
            os.kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
    processes.discard(pid)

def dialog(text, pid):
    if bundle == "app":
        command = [os.environ["S6_MAC_DIALOG"], str(pid), text]
    elif bundle == "nsis":
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        user32.FindWindowW.restype = wintypes.HWND
        user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        until = time.monotonic() + 15
        while time.monotonic() < until:
            window = user32.FindWindowW(None, "Update Activity Log")
            if window:
                owner = wintypes.DWORD()
                user32.GetWindowThreadProcessId(window, ctypes.byref(owner))
                if owner.value == pid:
                    button = 1001 if text == "Not now" else 1000
                    if user32.PostMessageW(window, 1126, button, 0):
                        print(f"Native button {text} ({button}) activated in PID {pid}", flush=True)
                        return
            time.sleep(.15)
        raise RuntimeError(f"Could not click {text} in native Windows dialog")
    else:
        command = ["bash", "-c", 'source tests/x11-dialog.sh; dialog_action "$1"', "dialog", text]
        sp.run(command, check=True, timeout=20)
        return
    until = time.monotonic() + 45
    while time.monotonic() < until:
        if sp.run(command, timeout=5).returncode == 0:
            return
        time.sleep(.15)
    raise RuntimeError(f"Could not click {text} in native macOS dialog")

def native_install(pid, text):
    section("install")
    dialog(text, pid)

def files():
    paths = {"config.toml": state / "config.toml"}
    paths.update((f"cache/{path.name}", path) for path in sorted(cache_directory.glob("*.json")))
    return {name: hashlib.sha256(path.read_bytes()).hexdigest() for name, path in paths.items()}


def restrict_windows_fixture():
    identity = sp.check_output(["whoami", "/user", "/fo", "csv", "/nh"], text=True).strip()
    sid = next(csv.reader([identity]))[1]
    script = (
        "$sid = [System.Security.Principal.SecurityIdentifier]::new($env:S6_FIXTURE_SID); "
        "$acl = [System.Security.AccessControl.DirectorySecurity]::new(); "
        "$acl.SetSecurityDescriptorSddlForm(('O:{0}D:P(A;OICI;FA;;;{0})' -f $sid.Value)); "
        "$folder = [System.IO.DirectoryInfo]::new($env:S6_FIXTURE_FOLDER); "
        "[System.IO.FileSystemAclExtensions]::SetAccessControl($folder, $acl); "
        "$actual = [System.IO.FileSystemAclExtensions]::GetAccessControl($folder); "
        "$rules = @($actual.GetAccessRules($true,$true,"
        "[System.Security.Principal.SecurityIdentifier])); "
        "[pscustomobject]@{ownerIsUser=($actual.GetOwner("
        "[System.Security.Principal.SecurityIdentifier]) -eq $sid); "
        "protected=$actual.AreAccessRulesProtected; count=$rules.Count; "
        "onlyUser=(@($rules | Where-Object IdentityReference -ne $sid).Count -eq 0); "
        "volume=[System.IO.DriveInfo]::new([System.IO.Path]::GetPathRoot("
        "$env:S6_FIXTURE_FOLDER)).DriveFormat} | ConvertTo-Json -Compress"
    )
    for folder in (state, cache_directory.parent, cache_directory):
        output = sp.check_output(
            ["pwsh", "-NoProfile", "-NonInteractive", "-Command", script],
            env=dict(os.environ, S6_FIXTURE_SID=sid, S6_FIXTURE_FOLDER=str(folder)),
            text=True, timeout=15).strip()
        verified = json.loads(output)
        print(json.dumps({"fixtureFolder": folder.name, "acl": verified}), flush=True)
        assert verified["protected"] and verified["count"] == 1 and verified["onlyUser"]



def windows_environment(original=None):
    """Make the test-only observer directory available to the fresh shell-launched app."""
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment", 0,
                        winreg.KEY_QUERY_VALUE | winreg.KEY_SET_VALUE) as key:
        if original is None:
            try:
                previous = winreg.QueryValueEx(key, "S6_TEST_DIR")
            except FileNotFoundError:
                previous = ()
            winreg.SetValueEx(key, "S6_TEST_DIR", 0, winreg.REG_SZ, str(state))
        elif original:
            winreg.SetValueEx(key, "S6_TEST_DIR", 0, original[1], original[0])
        else:
            winreg.DeleteValue(key, "S6_TEST_DIR")
    from ctypes import wintypes
    notify = ctypes.windll.user32.SendMessageTimeoutW
    notify.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPCWSTR,
                       wintypes.UINT, wintypes.UINT, ctypes.POINTER(ctypes.c_size_t)]
    result = ctypes.c_size_t()
    notify(0xFFFF, 0x001A, 0, "Environment", 2, 1000, ctypes.byref(result))
    return previous if original is None else None


def windows_processes(app):
    """Read only processes running the disposable installation's executable."""
    command = (
        "Get-Process -Name activity-log-desktop -ErrorAction SilentlyContinue | "
        "Where-Object { $_.Path -eq $env:S6_INSTALLED_EXE } | "
        "ForEach-Object { [pscustomobject]@{ pid=$_.Id; "
        "version=$_.FileVersionInfo.ProductVersion } } | ConvertTo-Json -Compress"
    )
    result = sp.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", command],
                    env=dict(os.environ, S6_INSTALLED_EXE=str(app)), capture_output=True,
                    text=True, timeout=15, check=True).stdout.strip()
    data = json.loads(result) if result else []
    return data if isinstance(data, list) else [data]


def labels(row):
    providers = runtime(row)["providers"]["providers"]["providers"]
    return sorted((info["label"], info["status"]) for info in providers)

def asset_for():
    suffix = {"app": ".app.tar.gz", "appimage": ".AppImage", "deb": ".deb",
              "rpm": ".rpm", "nsis": "-setup.exe"}[bundle]
    filename = f"s6-{N}{suffix}"
    existing = os.getenv("S6_ASSET")
    if existing:
        return pathlib.Path(existing).resolve()
    out = state / filename
    with urllib.request.urlopen(f"{BASE}/v{N}/{filename}", timeout=60) as response:
        with out.open("wb") as target:
            shutil.copyfileobj(response, target)
    return out

def install_initial(asset):
    if bundle == "app":
        sp.run(["tar", "-xf", str(asset), "-C", str(state)], check=True)
        return state / "Activity Log S6.app/Contents/MacOS/activity-log-desktop"
    if bundle == "appimage":
        asset.chmod(0o700)
        os.environ["APPIMAGE_EXTRACT_AND_RUN"] = "1"
        return asset
    if bundle == "nsis":
        sp.run([str(asset), "/S"], check=True, timeout=60)
        return pathlib.Path(os.environ["LOCALAPPDATA"]) / "Activity Log S6/activity-log-desktop.exe"
    sudo = shutil.which("sudo")
    manager, mode = ("dpkg", "-i") if bundle == "deb" else ("rpm", "-U")
    sp.run([sudo, "-n", manager, mode, str(asset)], check=True, timeout=60)
    wrappers = state / "wrappers"
    wrappers.mkdir(exist_ok=True)
    os.environ.update(S6_REAL_SUDO=sudo, S6_PRIVILEGE_LOG=str(evidence / "privilege.log"),
                      S6_PRIVILEGE_DECISION=str(state / "decision"))
    for name in ("pkexec", "zenity", "kdialog", "sudo"):
        shutil.copyfile("s6/privilege.sh", wrappers / name)
        (wrappers / name).chmod(0o700)
    os.environ["PATH"] = str(wrappers) + os.pathsep + os.environ["PATH"]
    return pathlib.Path(shutil.which("activity-log-desktop"))

class MockJira(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        path = urllib.parse.urlsplit(self.path).path
        server_requests.append(path)
        if self.headers.get("Authorization") != "Bearer s6-fixture-token":
            self.send_error(401)
            return
        if path == "/rest/api/2/myself":
            payload = {"key": "S6-ACCOUNT", "name": "s6-fixture"}
        elif path == "/rest/api/2/search":
            issues = []
            if test_export:
                when = (now() - dt.timedelta(days=1)).isoformat()
                issues.append({"key": "S6-1", "fields": {
                    "summary": "S6 export fixture", "status": {"name": "Open"},
                    "issuetype": {"name": "Task"}, "created": when, "updated": when,
                }})
            payload = {"total": len(issues), "issues": issues}
        else:
            self.send_error(404)
            return
        data = json.dumps(payload).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *_):
        pass

def fixture(port):
    cache_directory.mkdir(parents=True, mode=0o700)
    if bundle == "nsis":
        restrict_windows_fixture()
    (state / "home").mkdir(mode=0o700)
    config = state / "config.toml"
    config.write_text(f'''[[jira]]
name = "s6-fixture"
label = "S6 Jira Fixture"
url = "http://127.0.0.1:{port}"
token = "s6-fixture-token"
''')
    config.chmod(0o600)
    os.environ.update(ACTIVITY_LOG_CONFIG=str(config), ACTIVITY_LOG_CACHE_DIR=str(cache_directory),
                      S6_TEST_HOME=str(state / "home"))

def exercise_export(pid):
    def x11(*args, capture=False, required=True):
        return sp.run(["xdotool", *map(str, args)], check=required, timeout=8,
                      text=True, capture_output=capture)
    windows = x11("search", "--onlyvisible", "--pid", pid, capture=True).stdout.split()
    window = max(windows, key=lambda identifier:
                 int(x11("getwindowgeometry", "--shell", identifier, capture=True)
                     .stdout.split("WIDTH=")[1].splitlines()[0]))
    geometry = x11("getwindowgeometry", "--shell", window, capture=True).stdout
    width = int(geometry.split("WIDTH=")[1].splitlines()[0])
    x11("windowactivate", "--sync", window)
    access = sp.run(["/usr/bin/python3", "s6/gtk-export-button.py"], timeout=14)
    if access.returncode:
        sp.run(["import", "-window", window, str(evidence / "activity-window.png")], timeout=8)
        for offset in (76, 80, 68):
            x11("mousemove", "--window", window, width - offset, 20)
            time.sleep(0.7)
            if "Export Markdown" in values(observe()).get("text", ""):
                break
        x11("click", 1)
    until = time.monotonic() + 8
    while time.monotonic() < until:
        result = x11("search", "--onlyvisible", "--name", "^Export activity log$",
                     capture=True, required=False)
        if result.returncode == 0:
            chooser = result.stdout.split()[0]
            break
        time.sleep(0.2)
    else:
        raise RuntimeError("The GTK export save dialog did not appear")
    sp.run(["import", "-window", chooser, str(evidence / "export-dialog.png")], timeout=8)
    x11("windowactivate", "--sync", chooser)
    output = evidence / "fixture.md"
    x11("key", "ctrl+l")
    x11("type", str(output.with_suffix("")))
    x11("key", "Return")
    until = time.monotonic() + 8
    while not output.is_file() and time.monotonic() < until:
        time.sleep(0.2)
    saved = output.is_file() and "S6 export fixture" in output.read_text()
    check("GTK export save dialog", saved, chooserShown=True, markdownSaved=saved)
    if not saved:
        x11("key", "Escape")
        raise RuntimeError("The export did not save its fixture row to the selected file")


def exercise():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), MockJira)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    prior_environment = None
    try:
        if bundle == "nsis":
            assert not (state / "config.toml").exists() and not cache_directory.exists()
            prior_environment = windows_environment()
        fixture(server.server_port)
        if test_export:
            sp.run(["sudo", "-n", "apt-get", "install", "-y", "python3-pyatspi"],
                   check=True, stdout=sp.DEVNULL, timeout=90)
            os.environ.pop("NO_AT_BRIDGE", None)
            sp.run(["dbus-update-activation-environment", "DISPLAY", "XAUTHORITY"],
                   check=True, timeout=10)
        config = state / "config.toml"
        plaintext_config = config.read_bytes()
        app = install_initial(asset_for())
        if not app.exists():
            raise RuntimeError(f"Installed executable not found: {app.name}")
        paths.add(app)
        bad_marker = state / "tamper"
        bad_marker.touch()
        initial, start = launch(app)
        offered = wait_for(lambda row: status(row).get("state") in ("available", "checkFailed"),
                           "first update check")
        updater = [entry for entry in values(offered).get("logs", []) if entry["scope"] == "updater"]
        timing = dt.datetime.fromisoformat(updater[-1]["timestamp"]) - start
        button = any(text.startswith("Update available:") for text in values(offered)["buttons"])
        check("availability <60s", status(offered).get("state") == "available" and
              0 <= timing.total_seconds() < 60,
              processStart=start.isoformat(), updater=updater[-1],
              seconds=timing.total_seconds(), sidebarIcon=button, update=status(offered))
        if status(offered).get("state") != "available":
            raise RuntimeError("No installable test release was offered")
        pid = offered["pid"]
        before = wait_for(ready, "initial collection")
        if test_export:
            exercise_export(pid)
            return
        if bundle == "app" and os.getenv("S6_PLAINTEXT_REPLAY"):
            replacement = config.with_suffix(".plain")
            replacement.write_bytes(plaintext_config)
            replacement.chmod(0o600)
            replacement.replace(config)
            time.sleep(3)
            before = wait_for(ready, "collection after restoring test-only plaintext")
        initial_hashes = files()
        (evidence / "before-hashes.json").write_text(json.dumps(initial_hashes, indent=2))
        section("settings")
        section("general")
        requests_before = (state / "requests.log").read_bytes()
        candidate_hash = hashlib.sha256(app.read_bytes()).hexdigest()
        native_install(pid, "Not now")
        cancelled = wait_for(lambda row: status(row).get("state") == "available", "cancelled consent")
        check("Not now", cancelled["pid"] == pid and initial_hashes == files() and
              (state / "requests.log").read_bytes() == requests_before and
              hashlib.sha256(app.read_bytes()).hexdigest() == candidate_hash,
              pid=pid, version=version(cancelled), state=status(cancelled))
        native_install(pid, "Update and restart")
        invalid = wait_for(lambda row: status(row).get("state") == "installFailed",
                           "signature refusal", 90)
        section("logs")
        logs = wait_for(lambda row: "signature" in values(row).get("text", "").lower() and
                        not values(row).get("general"), "signature refusal in Logs", 15)
        check("tamper refusal", invalid["pid"] == pid and logs["pid"] == pid and
              status(invalid).get("failure") == "badSignature" and
              "signature" in (values(invalid).get("general") or "").lower(),
              pid=pid, version=version(invalid), general=values(invalid).get("general"),
              updater=[entry for entry in values(logs)["logs"] if entry["scope"] == "updater"],
              logsPane=True, signedBinaryUnchanged=hashlib.sha256(app.read_bytes()).hexdigest() == candidate_hash)
        bad_marker.unlink()
        section("general")
        section("check")
        wait_for(lambda row: status(row).get("state") == "available", "clean update offer")
        if bundle in ("deb", "rpm"):
            (state / "decision").write_text("deny")
            native_install(pid, "Update and restart")
            denied = wait_for(lambda row: status(row).get("state") == "installFailed",
                              "package-manager refusal", 90)
            (state / "decision").write_text("approve")
            check("package refusal", denied["pid"] == pid and
                  status(denied).get("failure") == "packageManagerRefused",
                  state=status(denied), general=values(denied).get("general"))
        native_install(pid, "Update and restart")
        try:
            relaunched = wait_for(lambda row: version(row) == NEXT, "relaunched N+1",
                                  35 if bundle == "nsis" else 100)
            restarted_pid, restarted_version = relaunched["pid"], version(relaunched)
        except RuntimeError:
            if bundle != "nsis":
                raise
            native = [process for process in windows_processes(app) if process["pid"] != pid]
            print(json.dumps({"installerRelaunchedProcesses": native}), flush=True)
            updated = next((process for process in native
                            if str(process.get("version", "")).startswith(NEXT)), None)
            if updated is None:
                raise
            restarted_pid, restarted_version = updated["pid"], updated["version"]
            processes.add(restarted_pid)
            stop(restarted_pid)
            if not wait_dead(restarted_pid):
                raise RuntimeError("The NSIS-relaunched test process did not stop for the probe")
            launch(app)
        fresh_hashes = files()
        record("automatic relaunch", "pass" if restarted_pid != pid else "fail",
               previous=pid, restarted=restarted_pid, version=restarted_version,
               before=initial_hashes, after=fresh_hashes)
        restart = wait_for(lambda row: version(row) == NEXT and ready(row), "collection on N+1", 30)
        fresh_hashes = files()
        cache_hit = [entry for entry in values(restart)["logs"] if "served from cache" in entry["message"]]
        check("signed update and data", restart["pid"] != pid and labels(before) == labels(restart) and
              any(name.startswith("cache/") for name in initial_hashes) and
              initial_hashes == fresh_hashes and bool(cache_hit),
              before=initial_hashes, after=fresh_hashes, sources=labels(restart), cacheHit=cache_hit,
              firstPid=pid, newPid=restart["pid"], version=version(restart))
        if bundle in ("deb", "rpm"):
            privilege = (evidence / "privilege.log").read_text().splitlines()
            commands = [line.split()[0] for line in privilege]
            check("package fallback and success", commands == ["pkexec", "zenity", "kdialog", "terminal"] * 2,
                  commands=privilege, newPid=restart["pid"])
        stop(restart["pid"])
        if not wait_dead(restart["pid"]):
            raise RuntimeError("Updated app did not stop for offline replay")
        _, offline_start = launch(app, offline=True)
        offline = wait_for(lambda row: row["pid"] != restart["pid"] and
                           status(row).get("state") == "checkFailed" and ready(row),
                           "offline start")
        no_error = not any("update" in error.lower() or "github" in error.lower()
                           for error in values(offline)["viewErrors"] if error)
        section("settings")
        section("general")
        reason = wait_for(lambda row: values(row).get("general"), "General offline reason")
        check("offline", no_error and status(offline).get("failure") == "offline" and
              "couldn't reach GitHub" in values(reason)["general"],
              started=offline_start.isoformat(), general=values(reason)["general"],
              viewAlerts=values(offline)["viewErrors"], update=status(offline))
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)
        (evidence / "fixture-requests.json").write_text(json.dumps(server_requests))
        if events.exists():
            shutil.copyfile(events, evidence / events.name)
        for pid in processes.copy():
            stop(pid)
        if prior_environment is not None:
            windows_environment(prior_environment)

if __name__ == '__main__':
    try:
        exercise()
    except Exception as error:
        print(f"Harness stopped: {error}", file=sys.stderr, flush=True)
        for criterion in ("availability <60s", "Not now", "tamper refusal", "signed update and data",
                          "offline", *(("package refusal", "package fallback and success")
                                       if bundle in ("deb", "rpm") else ())):
            if criterion not in tests:
                record(criterion, "not run", blocker=str(error))
        raise
    if any(item["status"] != "pass" for item in tests.values()):
        sys.exit(1)
