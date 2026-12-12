"""Offline tests. No Studio interaction or actual profile writes."""

import asyncio
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import live


class Tests(unittest.TestCase):
    def test_server_inventory(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        async def check():
            server = StdioServerParameters(
                command=sys.executable,
                args=["-I", "-u", "-X", "utf8", str(live.HERE / "live.py")],
                env={
                    "APPDATA": os.environ["APPDATA"],
                    "LOCALAPPDATA": os.environ["LOCALAPPDATA"],
                },
            )
            async with (
                stdio_client(server) as streams,
                ClientSession(*streams) as session,
            ):
                await session.initialize()
                tools = (await session.list_tools()).tools
                self.assertEqual(
                    {t.name for t in tools},
                    {"studio_live_read", "studio_live_update", "studio_live_slice"},
                )

        asyncio.run(check())

    def test_reject_bad_change(self):
        for x in (
            {},
            {"machine_start_gcode": 1},
            {"top_shell_layers": 1.2},
            {"ironing_flow": "13%"},
            {"wall_loops": True},
            {"top_surface_speed": float("nan")},
            {"top_surface_speed": 510},
        ):
            with self.assertRaises(ValueError):
                live.validate(x)

    def test_valid(self):
        self.assertEqual(
            live.validate({"top_surface_speed": 55, "ironing_spacing": 0.1}),
            {"top_surface_speed": 55, "ironing_spacing": 0.1},
        )

    def test_lock(self):
        with (
            tempfile.TemporaryDirectory() as td,
            patch.object(live, "HERE", Path(td)),
            live.exclusive(),
        ):
            with self.assertRaises(RuntimeError), live.exclusive():
                self.fail()

    def test_profile_save(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "process.json"
            old = b'{"name":"local","from":"User","top_surface_speed":["100"]}'
            new = json.loads(old)
            new["top_surface_speed"] = ["55"]
            p.write_bytes(old)
            snap = {
                "profile": "local",
                "modified": False,
                "disk_sha256": live.hashlib.sha256(old).hexdigest(),
                "settings": {"top_surface_speed": 100},
            }
            after = {**snap, "settings": {"top_surface_speed": 55}, "modified": True}
            final = {**after, "modified": False}
            with (
                patch.object(live, "target", lambda: 1),
                patch.multiple(
                    live,
                    HERE=p.parent,
                    checked=lambda *_: snap,
                    binding=lambda _: ("local", False, p, old),
                    edit=lambda *_: after,
                    input_tick=lambda: 9,
                    open_save=lambda *_: 2,
                    confirm_same=lambda *_: p.write_bytes(json.dumps(new).encode()),
                    profile=lambda *_: ("local", False, 1),
                    scan=lambda *_: final,
                ),
            ):
                r = live.studio_live_update(
                    "local", "rev", {"top_surface_speed": 55}, True
                )
                self.assertEqual(r["status"], "saved_verified")
                self.assertEqual(r["changed"], ["top_surface_speed"])
                self.assertEqual(
                    next((p.parent / "backups").glob("*.bak")).read_bytes(), old
                )
                new["wall_loops"] = "9"
                p.write_bytes(json.dumps(new).encode())
                with self.assertRaisesRegex(ValueError, "Other keys changed"):
                    live.check_disk(p, old, final, {"top_surface_speed": 55})

    def test_interrupted_edit(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "a"
            p.write_bytes(b"{}")
            snap = {
                "profile": "local",
                "modified": False,
                "disk_sha256": live.hashlib.sha256(b"{}").hexdigest(),
                "settings": {"top_surface_speed": 100},
            }
            ticks = iter([1, 1, 2])
            with (
                patch.object(live, "target", lambda: 1),
                patch.multiple(
                    live,
                    HERE=p.parent,
                    checked=lambda *_: snap,
                    binding=lambda _: ("local", False, p, b"{}"),
                    edit=lambda *_: {"modified": True},
                    input_tick=lambda: next(ticks),
                    open_save=lambda *_: self.fail(),
                ),
            ):
                with self.assertRaisesRegex(ValueError, "Not saving"):
                    live.studio_live_update(
                        "local", "rev", {"top_surface_speed": 55}, True
                    )


if __name__ == "__main__":
    unittest.main()
