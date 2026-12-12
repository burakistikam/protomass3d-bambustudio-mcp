"""Protomass3D BambuStudio MCP for Windows. Only a running Studio instance is targeted."""

import contextlib
import ctypes as ct
import hashlib
import json
import msvcrt
import os
import subprocess
import time
from decimal import Decimal
from pathlib import Path
from typing import Any

import win32api
import win32con as c
import win32gui as gui
import win32process

EXE = Path(r"C:\Program Files\Bambu Studio\bambu-studio.exe")
DIR = Path(os.environ["APPDATA"]) / "BambuStudio/user"


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def one(items, label):
    items = list(items)
    require(
        len(items) == 1, "Expected exactly one " + label + ", got " + str(len(items))
    )
    return items[0]


def windows(parent=0):
    out = []

    def collect(h, _):
        out.append(h)
        return True

    if parent:
        gui.EnumChildWindows(parent, collect, None)
    else:
        gui.EnumWindows(collect, None)
    return out


def pid(h):
    return win32process.GetWindowThreadProcessId(h)[1]


def is_studio(h):
    if not gui.IsWindowVisible(h) or not gui.GetWindowText(h).endswith(
        " - BambuStudio"
    ):
        return False
    proc = win32api.OpenProcess(0x1010, False, pid(h))
    try:
        return Path(win32process.GetModuleFileNameEx(proc, 0)) == EXE
    finally:
        proc.Close()


def target():
    h = one(filter(is_studio, windows()), "Bambu Studio window")
    require(
        gui.IsWindowEnabled(h) and not gui.IsIconic(h),
        "Restore Studio and close dialogs first",
    )
    return h


def children(h):
    return [w for w in windows(h) if gui.GetParent(w) == h]


text = gui.GetWindowText
cls = gui.GetClassName
visible = gui.IsWindowVisible


HERE = Path(__file__).resolve().parent
TABS = {
    "Quality": "Ironing",
    "Strength": "Top/bottom shells",
    "Speed": "Other layers speed",
    "Support": "Support",
    "Others": "Bed adhesion",
}


def shown(h, name, kind="wxWindowNR"):
    return [w for w in windows(h) if visible(w) and cls(w) == kind and text(w) == name]


def wait_for(fn, reason, seconds=3):
    until = time.monotonic() + seconds
    while True:
        result = fn()
        if result:
            return result
        require(time.monotonic() < until, reason)
        time.sleep(0.08)


def press(root, w):
    require(
        visible(w)
        and gui.IsWindowEnabled(w)
        and gui.IsChild(root, w)
        and pid(root) == pid(w),
        "Control unavailable",
    )
    _, _, width, height = gui.GetClientRect(w)
    require(width >= 6 and height >= 6, "Collapsed control")
    pt = win32api.MAKELONG(width // 2, height // 2)
    for m, flag in [(c.WM_LBUTTONDOWN, 1), (c.WM_LBUTTONUP, 0)]:
        gui.SendMessageTimeout(w, m, flag, pt, c.SMTO_ABORTIFHUNG, 1500)


def active(h):
    return one(
        [k for k, v in TABS.items() if shown(h, v)], "supported global settings page"
    )


def tab(h, key):
    require(target() == h, "Studio changed")
    if active(h) == key:
        return
    b = one(shown(h, key, "wxWindow"), key)
    require(
        [text(w) for w in children(gui.GetParent(b))] == list(TABS),
        "Select Global mode",
    )
    press(h, b)
    wait_for(lambda: shown(h, TABS[key]), "Page did not load: " + key)
    time.sleep(0.07)
    require(active(h) == key, "Unexpected tab")


def group(h, name):
    title = one(shown(h, name), name)
    siblings = children(gui.GetParent(title))
    panel = siblings[siblings.index(title) + 1]
    require(
        cls(panel) == "wxWindowNR" and not text(panel) and visible(panel),
        "Unexpected group",
    )
    return children(panel)


def values(h, commands):
    p = subprocess.run(
        [str(HERE / "Fields.exe"), str(h), *map(str, commands)],
        check=False,
        capture_output=True,
        timeout=7,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    out = p.stdout.decode("utf-8").splitlines()
    require(
        not p.returncode and len(out) == len(commands),
        "Windows UI Automation rejected field access: " + str(p.returncode),
    )
    return out


# Match wx sibling order, units and group width, never screen coordinates or ephemeral IDs.
# Version 02.09.02.65 English, global process tab, standard 0.4 mm.
SPECS = {
    "Quality": {
        "ironing_inset": ("Ironing", 7, 1, "mm", 0, 1, 2),
        "ironing_spacing": ("Ironing", 7, 2, "mm", 0.06, 0.4, 2),
        "ironing_flow": ("Ironing", 7, 3, "%", 1, 30, 1),
        "ironing_speed": ("Ironing", 7, 4, "mm/s", 10, 80, 0),
    },
    "Strength": {
        "wall_loops": ("Walls", 4, 3, "", 1, 10, 0),
        "top_shell_layers": ("Top/bottom shells", 14, 10, "", 1, 15, 0),
        "top_shell_thickness": ("Top/bottom shells", 14, 9, "mm", 0, 4, 2),
        "sparse_infill_density": ("Sparse infill", 26, 25, "%", 0, 80, 1),
    },
    "Speed": {
        "top_surface_speed": ("Other layers speed", 25, 17, "mm/s", 10, 150, 0),
        "outer_wall_speed": ("Other layers speed", 25, 24, "mm/s", 15, 200, 0),
        "initial_layer_speed": ("Initial layer speed", 2, 1, "mm/s", 10, 60, 0),
        "initial_layer_infill_speed": ("Initial layer speed", 2, 0, "mm/s", 10, 100, 0),
    },
}
KEYS = {k: v for fields in SPECS.values() for k, v in fields.items()}


def validate(patch):
    require(
        type(patch) == dict and 0 < len(patch) <= len(KEYS),
        "Supply a non-empty change set",
    )
    out = {}
    for k, v in patch.items():
        require(
            k in KEYS and type(v) in (float, int),
            "Unknown setting or non-numeric value: " + str(k)[:64],
        )
        low, high, places = KEYS[k][-3:]
        require(
            low <= v <= high and round(v, places) == v,
            f"{k} requires {low}..{high}, at most {places} decimal places",
        )
        out[k] = float(v)
    return out


def profile(h):
    require(h == target(), "Active window changed")
    labels = []
    for w in windows(h):
        if not visible(w) or cls(w) != "wxWindow" or not text(w):
            continue
        group_widgets = children(gui.GetParent(w))
        if [cls(v) for v in group_widgets] == ["wxWindow"] + ["Button"] * 5 + [
            "wxWindow"
        ] and w == group_widgets[0]:
            labels.append((text(w), group_widgets[1]))
    label, button = one(labels, "global user preset selector")
    return label.removeprefix("* "), label.startswith("* "), button


def binding(h):
    info = win32api.GetFileVersionInfo(str(EXE), "\\")
    require(
        (info["FileVersionMS"], info["FileVersionLS"]) == (131081, 131137),
        "Studio version changed. Revalidate control map",
    )
    name, dirty, _ = profile(h)
    require(
        len(shown(h, "Bambu Lab A2L", "wxWindow")) == 1
        and shown(h, "0.4", "wxWindow")
        and shown(h, "Standard", "wxWindow"),
        "Select A2L 0.4 Standard",
    )
    require(
        len(shown(h, "Quality", "wxWindow")) == 1 and len(shown(h, "Slice plate")) == 1,
        "Open Prepare, Global mode and Slice plate",
    )
    path = one(
        (p for p in DIR.glob("*/process/*.json") if p.stem == name),
        "matching user process file",
    )
    raw = path.read_bytes()
    doc = json.loads(raw)
    require(
        doc.get("from") == "User"
        and doc.get("name") == doc.get("print_settings_id") == name
        and doc.get("inherits") == "0.20mm Standard @BBL A2L",
        "Unsupported preset family",
    )
    return name, dirty, path, raw


def fields(h, page):
    groups = {}
    handles = {}
    extra = {}
    if page == "Quality":
        iron = group(h, "Ironing")
        require(len(iron) == 7, "Unsupported ironing group")
        extra["ironing_type"] = text(iron[-1])
        if visible(iron[5]):
            extra["ironing_pattern"] = text(iron[5])
        if not visible(iron[3]):
            return {}, extra
    for key, (name, n, index, unit, *_) in SPECS[page].items():
        if name not in groups:
            groups[name] = group(h, name)
        g = groups[name]
        require(
            len(g) == n and text(g[index]) == unit and cls(g[index]) == "wxWindow",
            "Control mapping changed: " + key,
        )
        handles[key] = one(
            [
                w
                for w in children(g[index])
                if cls(w) == "Edit" and visible(w) and gui.IsWindowEnabled(w)
            ],
            key,
        )
    return handles, extra


def scan(h):
    name, dirty, path, raw = binding(h)
    before = active(h)
    result = {}
    try:
        for page in SPECS:
            tab(h, page)
            handles, extra = fields(h, page)
            result.update(extra)
            if handles:
                result.update(zip(handles, map(float, values(h, handles.values()))))
    finally:
        if gui.IsWindowEnabled(h) and active(h) != before:
            tab(h, before)
    require(
        binding(h) == (name, dirty, path, raw),
        "Profile changed during scan. Inspect again",
    )
    digest = hashlib.sha256(raw).hexdigest()
    key = [h, pid(h), text(h), name, dirty, result, digest]
    token = hashlib.sha256(json.dumps(key, sort_keys=True).encode()).hexdigest()
    return {
        "profile": name,
        "modified": dirty,
        "settings": result,
        "revision": token,
        "disk_sha256": digest,
        "printer": "Bambu Lab A2L",
        "nozzle_mm": 0.4,
        "project": text(h),
    }


def edit(h, snapshot, patch, tick):
    name, _dirty, path, raw = binding(h)
    require(
        name == snapshot["profile"]
        and hashlib.sha256(raw).hexdigest() == snapshot["disk_sha256"],
        "Preset changed",
    )
    before = active(h)
    require(
        set(patch) <= snapshot["settings"].keys(),
        "An edited field is hidden. Enable ironing first if applicable.",
    )
    try:
        for page, spec in SPECS.items():
            keys = [
                k for k in spec if k in patch and patch[k] != snapshot["settings"][k]
            ]
            if not keys:
                continue
            tab(h, page)
            for k in keys:
                handles, _ = fields(h, page)
                w = handles[k]
                old = values(h, [w])[0]
                require(
                    input_tick() == tick
                    and path.read_bytes() == raw
                    and float(old) == snapshot["settings"][k]
                    and profile(h)[0] == name
                    and text(h).lstrip("* ") == snapshot["project"].lstrip("* "),
                    "Context changed during edit",
                )
                val = format(Decimal(str(patch[k])).normalize(), "f")
                got = values(h, [f"{w}={old}={val}"])[0]
                require(
                    input_tick() == tick and float(got) == patch[k],
                    "Edit rejected: " + k,
                )
    finally:
        if gui.IsWindowEnabled(h) and active(h) != before:
            tab(h, before)
    after = scan(h)
    require(
        after["settings"] == {**snapshot["settings"], **patch}
        and after["profile"] == name
        and after["disk_sha256"] == snapshot["disk_sha256"],
        "Live readback mismatch. no save attempted. Re-inspect the open profile.",
    )
    return after


def open_save(h, snap):
    name, dirty, button = profile(h)
    require(
        name == snap["profile"]
        and dirty == snap["modified"]
        and gui.IsWindowEnabled(button),
        "Preset selection changed",
    )
    gui.PostMessage(button, c.BM_CLICK, 0, 0)

    def find():
        matches = [
            w
            for w in windows()
            if visible(w)
            and pid(w) == pid(h)
            and text(w) == "Save preset"
            and gui.GetWindow(w, c.GW_OWNER) == h
            and not gui.IsWindowEnabled(h)
        ]
        return one(matches, "Save preset dialog") if matches else None

    dialog = wait_for(find, "Studio did not open a same-profile Save preset dialog")
    time.sleep(0.15)
    return dialog


def confirm_same(h, d, name, path, raw, tick):
    require(
        pid(d) == pid(h)
        and gui.GetWindow(d, c.GW_OWNER) == h
        and text(d) == "Save preset"
        and not gui.IsWindowEnabled(h)
        and shown(d, "Save Process as", "Static")
        and shown(d, "User Preset", "Static"),
        "Wrong save dialog",
    )
    editbox = one(
        [w for w in windows(d) if visible(w) and cls(w) == "Edit"], "preset name"
    )
    ok = one(shown(d, "OK", "wxWindow"), "OK button")
    require(
        values(d, [editbox]) == [name],
        "Preset name differs. Left dialog open.",
    )
    # This wx build uses disabled, custom-drawn radio controls for existing profiles.
    # Reject any dialog in which the destination can be changed.
    choices = [w for w in windows(d) if cls(w) == "Button" and visible(w)]
    require(
        len(choices) == 2
        and all(not gui.IsWindowEnabled(w) for w in choices)
        and shown(d, "Preset Inside Project", "Static")
        and gui.GetWindow(d, c.GW_OWNER) == h
        and not gui.IsWindowEnabled(h)
        and gui.IsWindowEnabled(d)
        and text(d) == "Save preset"
        and text(ok) == "OK"
        and pid(d) == pid(h)
        and path.read_bytes() == raw
        and input_tick() == tick,
        "Destination, input or file changed. Left dialog open.",
    )
    press(d, ok)
    wait_for(
        lambda: gui.IsWindowEnabled(h) and not gui.IsWindowVisible(d),
        "Studio has not confirmed save. Inspect the dialog",
    )


def backup(path, raw):
    require(path.read_bytes() == raw, "Preset file changed")
    folder = HERE / "backups"
    folder.mkdir(exist_ok=True)
    filename = folder / (hashlib.sha256(raw).hexdigest() + ".bak")
    if not filename.exists():
        with filename.open("xb") as f:
            f.write(raw)
    require(filename.read_bytes() == raw, "Backup mismatch")


def check_disk(path, old, snap, patch):
    from bambu_studio_mcp.profiles import ProfileCatalog

    current = json.loads(path.read_bytes())
    old = json.loads(old)
    changed = {k for k in set(current) | set(old) if old.get(k) != current.get(k)}
    require(
        changed <= set(patch),
        "Other keys changed during save. Inspect backup and Studio: "
        + ",".join(sorted(changed)),
    )
    values, _ = ProfileCatalog().resolve_profile("process", str(path))
    for key in patch:
        item = values[key]
        if isinstance(item, list):
            item = one(item, "extruder value")
        require(
            float(str(item).rstrip("%")) == snap["settings"][key],
            "Disk verification failed for " + key,
        )
    return sorted(changed)


@contextlib.contextmanager
def exclusive():
    # Cross-process lock also protects against two independent Codex sessions.
    with (HERE / "live.lock").open("a+b") as f:
        try:
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            raise RuntimeError("Another Studio operation is running")
        try:
            yield
        finally:
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)


def input_tick():
    stamp = (ct.c_uint32 * 2)(8, 0)
    require(
        ct.windll.user32.GetLastInputInfo(ct.byref(stamp)), "Cannot verify user input"
    )
    return stamp[1]


def checked(h, profile_name, revision):
    name = profile(h)[0]
    require(name == profile_name, "Wrong active preset")
    snapshot = scan(h)
    require(
        snapshot["profile"] == profile_name and snapshot["revision"] == revision,
        "Stale revision. Call studio_live_read again.",
    )
    return snapshot


def studio_live_read() -> dict[str, Any]:
    """Read active A2L 0.4 Standard user preset via Windows controls. English Studio 02.09.02.65, Global mode, 0.20 Standard base. Briefly switches settings tabs. No file writes to Studio. Returns revision and editable numeric values. Ironing type/pattern are read-only."""
    with exclusive():
        state = scan(target())
        state["editable"] = {
            k: {"min": v[-3], "max": v[-2], "decimals": v[-1], "unit": v[3]}
            for k, v in KEYS.items()
            if k in state["settings"]
        }
        return state


def studio_live_update(
    profile_name: str, revision: str, changes: dict[str, Any], save: bool = False
) -> dict[str, Any]:
    """Apply numeric fields from studio_live_read to that active profile and re-read. Use percent points (12 means 12%). save=true also saves the SAME preset after backup. Only start a saved change from a clean preset. Use save=true in the original call if persistence is requested. Never prints. Stop typing until complete. On any error re-read before retrying. Unsaved edits may remain."""
    patch = validate(changes)
    with exclusive():
        h = target()
        tick = input_tick()
        snap = checked(h, profile_name, revision)
        require(
            not save or not snap["modified"],
            "Existing unsaved edits. Will not commit them",
        )
        require(
            set(patch) <= snap["settings"].keys(),
            "Hidden setting. Enable ironing in Studio first",
        )
        patch = {k: v for k, v in patch.items() if v != snap["settings"][k]}
        if not patch:
            return {"state": snap, "status": "unchanged", "changed": []}
        name, dirty, path, raw = binding(h)
        require(
            name == profile_name
            and dirty == snap["modified"]
            and hashlib.sha256(raw).hexdigest() == snap["disk_sha256"],
            "Active profile changed",
        )
        if save:
            backup(path, raw)
        require(tick == input_tick(), "Input detected, retry when idle")
        after = edit(h, snap, patch, tick)
        if not save:
            return {
                "status": "applied_in_studio",
                "state": after,
                "changed": list(patch),
            }
        require(
            after["modified"] and input_tick() == tick and path.read_bytes() == raw,
            "Not saving. State changed during edit",
        )
        d = open_save(h, after)
        require(
            input_tick() == tick and path.read_bytes() == raw,
            "Input or disk changed. Check the open dialog.",
        )
        confirm_same(h, d, name, path, raw, tick)
        wait_for(
            lambda: path.read_bytes() != raw and not profile(h)[1],
            "Save not verified. Inspect Studio before retrying.",
            5,
        )
        final = scan(h)
        require(
            not final["modified"]
            and final["profile"] == name
            and final["settings"] == after["settings"],
            "Live verification failed after save",
        )
        keys = check_disk(path, raw, final, patch)
        return {
            "status": "saved_verified",
            "state": final,
            "changed": keys,
            "backup_sha256": snap["disk_sha256"],
        }


def slice_state(h):
    button = one(shown(h, "Slice plate"), "Slice plate")
    ready = any(
        gui.IsWindowEnabled(w)
        for label in (
            "Export plate sliced file",
            "Print plate",
            "Send",
            "Export G-code file",
        )
        for w in shown(h, label)
    )
    return button, bool(gui.IsWindowEnabled(button)), ready


def studio_live_slice(profile_name: str, revision: str) -> dict[str, Any]:
    """Only press the separate Slice plate control for the currently selected plate. Checks the active process revision, not model identity. Never press Print/Send/Export. Returns ready only after Studio enables its output control."""
    with exclusive():
        h = target()
        tick = input_tick()
        snap = checked(h, profile_name, revision)
        b, enabled, ready = slice_state(h)
        if not enabled:
            require(ready, "Slice plate disabled and output not ready")
            return {"status": "already_ready", "profile": profile_name}
        require(
            not ready
            and input_tick() == tick
            and text(b) == "Slice plate"
            and cls(b) == "wxWindowNR"
            and target() == h,
            "Unexpected controls or user input",
        )
        press(h, b)
        time.sleep(0.35)

        def done():
            require(
                h == target() and text(h) == snap["project"],
                "Context changed during slicing",
            )
            # Preview briefly rebuilds the page, so wait for its controls to return.
            if not shown(h, "Slice plate") or not shown(h, "Quality", "wxWindow"):
                return False
            _, enabled, ready = slice_state(h)
            return not enabled and ready

        wait_for(done, "Slice requested but Studio output not ready. Check Preview", 90)
        time.sleep(0.18)
        require(
            scan(h)["revision"] == revision, "Studio settings changed while slicing"
        )
        return {"status": "sliced_output_ready", "profile": profile_name}


def make_server():
    """Register only the three live process tools with the local stdio server."""
    from mcp.server.fastmcp import FastMCP

    server = FastMCP("Protomass3D BambuStudio MCP")
    for tool in (studio_live_read, studio_live_update, studio_live_slice):
        server.tool()(tool)
    return server


if __name__ == "__main__":
    make_server().run(transport="stdio")
