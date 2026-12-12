# Protomass3D BambuStudio MCP

**Experimental · Windows x64 · Bambu Lab A2L**

Read the process settings in an open Bambu Studio project, change a value, and check what Studio actually accepted. The server uses Windows UI Automation and native window controls. It runs locally over MCP stdio and exposes three tools.

| Tool | What it does |
| --- | --- |
| `studio_live_read` | Reads the active preset, editable ranges, current values and a revision token. Briefly switches settings tabs. |
| `studio_live_update` | Applies numeric changes and reads them back. Set `save` to `true` in the same call to back up and overwrite the existing user preset. |
| `studio_live_slice` | Requests a local slice of the selected plate. Reports when Studio enables an output control or when the slice is already ready. |

The server has no print, send, upload or export command. It needs no printer credentials or Developer Mode. It returns project and preset names to your MCP client, so choose a client you trust.

## Compatibility

The current control map targets **Bambu Studio 02.09.02.65** in English at `C:\Program Files\Bambu Studio\bambu-studio.exe`. It checks the executable version and the layout of supported control groups. Other versions, locales and printer families are untested and may be rejected.

1. Open a single Studio window. Close any dialogs and keep the window restored or maximized.
2. In **Prepare → Global**, choose **Bambu Lab A2L**, **0.4 mm**, **Standard** flow.
3. Select a saved user process preset inherited directly from `0.20mm Standard @BBL A2L`. Use a unique name across local accounts and presets embedded in the project. Open the Quality, Strength or Speed tab.
4. Set the toolbar action to **Slice plate**. Check the selected model and plate yourself before slicing.

## Run on Windows

Use 64-bit Python 3.12, PowerShell and the .NET Framework 4.x C# compiler with Windows UI Automation assemblies. Run these commands from a writable checkout. The build compiles the included helper locally.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\build.ps1
.\.venv\Scripts\python.exe -m unittest -v test_live
```

For a client that accepts an `mcpServers` configuration, replace both example paths with the absolute paths to your checkout. Keep the Windows environment variables `APPDATA` and `LOCALAPPDATA` available to the server.

```json
{
  "mcpServers": {
    "protomass3d-bambustudio": {
      "command": "C:/Projects/protomass3d-bambustudio-mcp/.venv/Scripts/python.exe",
      "args": ["-I", "-u", "-X", "utf8", "C:/Projects/protomass3d-bambustudio-mcp/live.py"]
    }
  }
}
```

## Try it

Start with a test project. Ask your MCP client to read the active process, report the top surface speed and leave the preset unchanged. To test a temporary edit, use the exact `profile` and `revision` returned by the read call as arguments to `studio_live_update`.

```json
{
  "profile_name": "My A2L process",
  "revision": "<revision from studio_live_read>",
  "changes": { "top_surface_speed": 55 },
  "save": false
}
```

The example speed illustrates the API. Select values appropriate for your own material and part.

| Group | Numeric settings |
| --- | --- |
| Quality | `ironing_inset`, `ironing_spacing`, `ironing_flow`, `ironing_speed` |
| Strength | `wall_loops`, `top_shell_layers`, `top_shell_thickness`, `sparse_infill_density` |
| Speed | `top_surface_speed`, `outer_wall_speed`, `initial_layer_speed`, `initial_layer_infill_speed` |

Use the units and limits in the `editable` response. Pass percentages as numbers, for example `12` for 12%. Ironing type and pattern are read-only. Enable ironing in Studio to expose the numeric ironing controls.

## Saving and recovery

- With `save: false`, the current session changes. To persist an edit, start from a clean preset and pass `save: true` with the changes. The tool refuses to save over pending edits. Save or revert any pending changes in Studio first.
- Leave the mouse and keyboard idle during updates. The tool can stop after a partial edit. If an error occurs, inspect any open dialog, read the live values again and check the saved file before retrying.
- The server copies the existing preset to `backups/<sha256>.bak` before a persistent change. Keep these local files private. A successful save checks both the live controls and the saved preset.
- **Avoid duplicate names.** The save dialog locks the destination controls on the tested build. The tool checks the name and dialog layout but cannot independently read which destination is selected. If a project preset shares the name, a change could reach that preset before file verification reports an error. Use a disposable, uniquely named user preset for the first save.
- The revision tracks the exposed settings, modified flag, window identity and title, and preset file. It does not identify the model or plate. Review the result in Preview before using any sliced output.

## Validation and credits

Offline tests cover the MCP tool list, input validation, locking, interrupted changes, and a simulated save with a temporary preset file. Windows tests on the target build exercised live reads, reversible edits in all three tabs, a same-content save and local slicing. A changed preset save was tested with a simulated UI. Physical print quality was outside the test.

This independent project uses [BananaRama123/bambu-studio-mcp](https://github.com/BananaRama123/bambu-studio-mcp/tree/511b103b755006b6135b01a26d665fffccd4a342) for preset inheritance resolution. Its [MIT license](https://github.com/BananaRama123/bambu-studio-mcp/blob/511b103b755006b6135b01a26d665fffccd4a342/LICENSE) applies to that dependency. Protomass3D BambuStudio MCP is unaffiliated with Bambu Lab.
