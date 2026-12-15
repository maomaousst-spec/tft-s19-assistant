# TFT S19 Overlay Assistant

[简体中文](./README_CN.md) | [Download (.exe)](https://github.com/maomaousst-spec/tft-s19-assistant/releases/latest) | [Changelog](./CHANGELOG.md)

An open-source, read-only desktop guide window for Teamfight Tactics Set 19 that floats over fullscreen or windowed games so you can pick Augments, items, and boards without alt-tabbing.

When an Augment screen opens, it detects the current stage (`2-1 / 3-2 / 4-2`) and floats **pure PC TFT World-Champion stage-specific tier ratings** (TFTAcademy), top-pick highlights, and trap warnings above each card in ~0.3-0.6s (100% PC TFT only, respecting Riot's PC augment winrate policy). When an Artifact, Radiant, or Emblem Anvil opens, it floats **PC Master+ live Top4%, Win%, Avg Place, and True-Delta best holders** directly above each card. The bottom corners show core items (plus top Artifacts and Radiants per unit), live traits, Lv8 transitions, and 9-trait Lv9 Smeech unlock boards with one-click Team Planner copy.

It works strictly through offline screen OCR (RapidOCR) and standard Windows topmost windows: no memory reading, no DLL injection, no kernel drivers, no input automation, no Riot API key, and no Overwolf. Supports English and Chinese (auto-detected or switched live in Settings).

<p align="center">
  <img src="./docs/images/english_topleft.png" width="49%" alt="Top-left hub with 40k PC match meta stats" />
  <img src="./docs/images/english_core_items.png" width="49%" alt="Core items with Artifacts and Radiants" />
</p>

## What it does

- Auto Augment and Anvil ratings: detects 3-choice Augment screens (with `2-1 / 3-2 / 4-2` stage awareness for pure PC TFTAcademy tier pills + trap alerts) and bottom 4-choice Artifact/Radiant/Emblem Anvils (with PC Master+ Top4%, Win%, Avg Place, and True-Delta best holders) in ~0.3-0.6s as click-through badges.
- Core items, Artifacts, and Radiants: shows carousel component priority, locked BIS items (`B`), slot-matched replacements, plus top Artifacts (`A`) and Radiant items (`R`) per unit next to live active traits. Searchable item and emblem rankings include Top4%, Win%, and Avg Place for Crafted items, Emblems, Artifacts, and Radiants.
- Multi-stage boards and 95 unlock helper: 4x7 hex board with `Final`, `Unlock95`, `Lv8`/`Mid`, and `Early` views, including S19 summon positions. For 7-cost Smeech 95 comps, builds a 9-unit board activating 9 non-unique traits. Click `Copy` in the board header to copy the official Team Planner code for the active stage.
- Full deduplicated Tier Board & auto-updating meta: click `Full Tier Board` in the top-left footer to open a 3/4-screen Meta Comp and Augment board with live hourly rolling stats, daily hot-reloaded patch notes/guides (no reinstall needed), entry preconditions, sleeper/hero-augment highlights, and one-click comp selection.
- Compact, draggable, and resizable: click `S19 ▲` to collapse the left menu clear of the in-game trait sidebar, resize the top-left hub freely with `− / +` or its `◢` corner grip, and drag the bottom panels anywhere (double-click headers to snap back). Scales for 720p, 1080p, 2K, and 4K.

<p align="center">
  <img src="./docs/images/unlock95_board.png" width="60%" alt="Lv9 Smeech 9-trait unlock board" />
</p>

## Download

Grab the latest build from [GitHub Releases](https://github.com/maomaousst-spec/tft-s19-assistant/releases/latest):

- `TFT-S19-Assistant-Setup-v1.2.0.exe`: Windows installer (creates a Desktop shortcut).
- `TFT-S19-Assistant-Portable-v1.2.0-win64.zip`: Extract and run `TFT_S19_Assistant.exe`.

The binary requests Administrator elevation (UAC) so Windows allows the read-only overlay to stay above DX12 fullscreen mode.

## Hotkeys

Registered through standard Windows `RegisterHotKey` (no low-level keyboard hook):

| Key | Action |
| :--- | :--- |
| `Ctrl+5` or `F3` | Scan screen (traits, shop, augments, anvils) and suggest comps |
| `F4` | Copy current comp Team Planner code (`Ctrl+V` in-game) |
| `Home` or `F1` | Hide or restore all overlay panels |
| `F2` | Toggle bottom items and positioning panels |
| `Alt+Up` / `Alt+Down` | Switch previous or next comp |

## Run from source

Windows 10/11 with Python 3.10+:

```powershell
git clone https://github.com/maomaousst-spec/tft-s19-assistant.git
cd tft-s19-assistant
pip install -r requirements.txt
python main.py
```

Use `run_admin.bat` if you play in fullscreen mode.

## Feedback & License

Bugs or suggestions: `maomaousst@gmail.com` or [GitHub Issues](https://github.com/maomaousst-spec/tft-s19-assistant/issues).

Released under the [MIT License](./LICENSE). Not affiliated with Riot Games or Tencent.
