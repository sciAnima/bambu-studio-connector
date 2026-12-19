# Bambu Studio Settings

A local connector that lets Claude work with [Bambu Studio](https://bambulab.com/en/download/studio)
on your computer. Claude can look up Bambu Lab's own printer, process and filament presets, write
a user preset with the settings a part needs, and build a ready-to-print Bambu Studio project
(`.3mf`) with those settings selected. It can also change the settings of a project that is
open in Bambu Studio right now, so you can say "make the walls thicker" and see the result in Bambu Studio.

Everything runs on your computer. The connector has no network access and sends nothing anywhere.

## Requirements
- Bambu Studio 2.x, installed in its default folder (or set `BAMBU_STUDIO_EXE`).
- Windows 10/11 for live editing. On macOS and Linux every tool works except the ones that
  close and reopen Bambu Studio's window.
- Python 3.11 or newer and [uv](https://docs.astral.sh/uv/) when installed as a plugin.

## What you can ask
- "Which process presets are there for my Bambu Lab H2S 0.4 nozzle?"
- "Make a process preset named My Part from 0.20mm Standard with 3 walls and 20% gyroid, then build
  `C:\parts\bracket.stl` into a project and open it."
- "What is open in Bambu Studio? Change bracket to 5 walls and 25% infill."
- "Set filament 2 to 250 °C in the open project."

## How live editing works
Bambu Studio has no interface that lets other programs change settings while it is open. So a
live change goes like this:
1. The connector asks the project's Bambu Studio window to close, the same as clicking its X.
   If you have unsaved edits, Bambu Studio asks you to save or discard them. Save them if you want to keep them.
2. Once that window has closed, the connector changes the settings in the saved project file and
   keeps a backup copy next to it (`<name>.backup-<date>.3mf`).
3. It opens the project again.

If you cancel the close, nothing is changed. Only the window showing that project is touched. Bambu Studio
rebuilds each preset from its parent when it opens a project and keeps only the settings marked as
changed, so the connector marks every setting it changes (without that, Bambu Studio would
silently drop them).

## Tools
| Tool | What it does | Changes files? |
|---|---|---|
| `bambu_info` | where Bambu Studio, its profiles and your user presets are | no |
| `list_printers`, `list_presets`, `get_preset_values` | browse Bambu's system presets and their values | no |
| `list_recipes`, `show_recipe` | saved setting recipes for specific parts | no |
| `studio_status` | which projects Bambu Studio has open, and which have unsaved changes | no |
| `read_project_settings` | presets and changed settings stored in a project | no |
| `create_user_preset` | a process or filament preset from a base preset plus changed keys | writes a preset file |
| `apply_recipe`, `build_project` | models + presets + changes into a project `.3mf`, via Bambu Studio's command line | writes a project file |
| `update_project_settings` | change settings in a project, including an open one (see above) | changes the project, keeps a backup |
| `reload_project` | close and reopen a project's window | no |
| `open_in_bambu_studio` | open a file in Bambu Studio | no |

Installing a preset straight into Bambu Studio's preset folder is refused while Bambu Studio is
open, because Bambu Studio loads that folder at start-up and keeps its own copy while it runs. While it is open, import the
written preset file with **File > Import > Import Configs**.

## What the connector runs, reads and writes
- Runs `bambu-studio.exe` (or the macOS / Linux equivalent) to build projects and to open files.
- Reads Bambu's preset files in the Bambu Studio install folder and its data folder
  (`%APPDATA%\BambuStudio`), and only the `recent_projects` list from `BambuStudio.conf`.
- Writes presets and projects to `Documents\Bambu Connector\` unless you give another folder;
  installs presets into `%APPDATA%\BambuStudio\user\<id>\` only when asked and only with Bambu Studio closed.
- On Windows, lists Bambu Studio's window titles and sends a close request to the window of the
  project being changed.
- Makes no network connections.

## Configuration
| Variable | Use |
|---|---|
| `BAMBU_STUDIO_EXE` | full path to `bambu-studio.exe`, if it is not in the default folder |
| `BAMBU_STUDIO_DATA_DIR` | Bambu Studio's data folder, if not the default |
| `BAMBU_PROFILES_ROOT` | a folder of BBL profiles to use first |
| `BAMBU_RECIPES_DIR` | extra recipe folders (separated by `;` on Windows) |

## Privacy Policy
- **Collection:** the connector collects no personal data. It reads Bambu Studio's preset files,
  its recent-projects list and the model and project files you point it at, all on your computer.
- **Use and storage:** that data is used only to answer the request you made in Claude, and it
  stays in the files listed above on your computer.
- **Sharing:** the connector sends nothing to the developer or to anyone else, and makes no network
  connections. What Claude shows in a conversation (for example a preset's values) is handled by
  your Claude app under Anthropic's own privacy policy.
- **Retention:** the connector keeps nothing between runs other than the preset, project and backup
  files it writes, which you can delete at any time.
- **Contact:** open an issue at https://github.com/sciAnima/bambu-studio-connector/issues.

## License
MIT. Bambu Studio and Bambu Lab are trademarks of Bambu Lab; this project is not affiliated with
or endorsed by Bambu Lab.
