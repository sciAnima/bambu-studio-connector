# Submitting to the Claude directory

**Status (2026-12-19):** validation refuses the submission because the directory accepts local MCP
servers, and any scripts or programs, only from **Verified** organizations. Verified status confirms
that Anthropic knows the organization is a real company (a paid plan and a proven domain, requested from
the portal's Help and appeals menu), so it is out of reach for a personal account for now.
Until then the plugin is shared from this repository as its own marketplace (see the main README).
The steps below still apply if the account becomes Verified.

Checked against Anthropic's docs on 2026-12-19:
[Publish to the directory](https://claude.com/docs/directory/publish),
[plugin pre-submission checklist](https://claude.com/docs/plugins/pre-submission-checklist),
[platform support](https://claude.com/docs/plugins/platform-support).

## How a local connector is listed now
The directory no longer accepts local MCP servers packaged as desktop extensions (`.mcpb`). A local
server is listed inside a **plugin bundle**. This repository's plugin folder is `bambu-studio/`.

**Where it runs:** a plugin's local MCP server loads in **Cowork** (when the session runs on your
computer) and in **Claude Code**. The Claude Desktop **chat** ignores a plugin's local servers, so
chat users keep using the Claude Desktop config install from the main README.

## Ready in this repo
- `bambu-studio/.claude-plugin/plugin.json`: name `bambu-studio-settings`, displayName, version, author, MIT license
- `bambu-studio/.mcp.json`: starts `server.py` with `uv run --frozen ...` from the committed `uv.lock`
- `bambu-studio/pyproject.toml` with no `[build-system]` / `[tool]` sections; no `requirements.txt` anywhere in the repo
- `bambu-studio/README.md`: what it does, what it runs, reads and writes, and a Privacy Policy section
- Every tool has a title and read-only / destructive hints
- `claude plugin validate ./bambu-studio` passes
- Every file in the plugin folder is under 256 KiB; no binaries besides STL models

## Expected review outcome
A `uv run` server whose lock file pulls packages from PyPI (here the `mcp` SDK) is **held for a
human reviewer**, even with `--frozen`. Running PyPI packages is described as a feature for
organizations with Verified status, so a community submission may need extra review time, or be
asked to change. That is the main risk.

## Steps (done by the repository owner on a paid Claude plan)
1. Make the repository public (it may stay private while you validate, but must be public before the listing goes live).
2. Connect GitHub on claude.ai and go to https://claude.ai/directory/manage.
3. **Submit new > Plugin bundle**. Source: `sciAnima/bambu-studio-connector`. Open "Plugin in a subfolder or on another branch?" and set the path to `bambu-studio` (without it the whole repo is scanned and the 11 MB demo Benchy fails the 5 MiB file limit), branch `main`.
4. **Validate**, then fix anything marked Blocking.
5. Listing details come from `plugin.json` and the README.
6. Data handling: no personal data is collected and nothing is sent anywhere; the server makes no network connections.
7. Compliance: a contact email and four acknowledgements.
8. Choose push webhook or scheduled check, then **Submit for review**. Once approved, press **Publish**.

Raise `version` in `plugin.json` with every release.
