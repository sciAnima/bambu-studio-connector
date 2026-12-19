# Bambu Studio connector for Claude

Lets Claude read and change [Bambu Studio](https://bambulab.com/en/download/studio) print settings
on your own computer. Claude can browse Bambu Lab's printer, process and filament presets, write
user presets, and build ready-to-print projects. It can also change the settings of a project that
is open in Bambu Studio and reopen it so you see the change.

It is a local MCP server: it runs next to Bambu Studio, makes no network connections and sends
nothing anywhere. Full details, the tool list and the privacy policy are in
[`bambu-studio/README.md`](bambu-studio/README.md).

## Install

### Claude Desktop (Windows)
1. Install Python 3.11+ from python.org (tick "Add python.exe to PATH") and Bambu Studio 2.x.
2. Download or clone this repository, for example to `Documents\bambu-studio-connector`.
3. In that folder run:
   ```powershell
   powershell -ExecutionPolicy Bypass -File .\install.ps1
   ```
   It installs the `mcp` package, adds `bambu-studio` to Claude Desktop's config (keeping a backup)
   and runs the self-test.
4. Quit Claude Desktop fully (tray icon > Quit) and start it again. `bambu-studio` shows up under
   the tools button below the message box.

To register it by hand instead, merge `claude_desktop_config.example.json` into
`%APPDATA%\Claude\claude_desktop_config.json` with your own path.

### Claude Code and Cowork (plugin)
This repository is its own plugin marketplace. Install [uv](https://docs.astral.sh/uv/getting-started/installation/)
first (the plugin starts the server with it), then in Claude Code run:
```
/plugin marketplace add sciAnima/bambu-studio-connector
/plugin install bambu-studio-settings@bambu-studio-connector
```
In Cowork, add the same marketplace from the plugin settings. The plugin folder is
[`bambu-studio/`](bambu-studio).

## Try it
- "Use bambu-studio to list the process presets for Bambu Lab H2S 0.4 nozzle."
- "Apply the benchy_fine recipe for Bambu Lab H2S 0.4 nozzle on a Textured PEI Plate and open it."
- "What's open in Bambu Studio? Give that project 5 walls and 25% gyroid infill."

More prompts are in [`PROMPTS.md`](PROMPTS.md).

## Repository layout
| Path | What it is |
|---|---|
| `bambu-studio/` | the connector and plugin bundle: `bambu_connector/` (code), `recipes/`, `models/` |
| `examples/demo/` | demo recipe and model (3DBenchy, CC0), with credits |
| `run_server.py` | entry point for Claude Desktop's config |
| `install.ps1` | Windows installer for Claude Desktop |
| `selftest.py` | checks the connector against the Bambu Studio on this computer |
| `make_project.py` | builds a recipe's project and opens it, without Claude |
| `dev/mcp_call.py` | calls the tools from a terminal, for testing |

## Recipes
A recipe is a JSON file of settings for one part: which preset it starts from, what it changes,
and why. Put your own in `Documents\Bambu Connector\recipes\` (or a folder named in
`BAMBU_RECIPES_DIR`), with model paths relative to the folder that holds `recipes\`.

## Self-test
```powershell
py selftest.py "Bambu Lab H2S 0.4 nozzle"
```
It builds and slices the calibration-cube project through Bambu Studio's command line, checks that Bambu
Studio will keep every changed setting, and tests a live edit on a copy.

## License
MIT. Not affiliated with or endorsed by Bambu Lab.
