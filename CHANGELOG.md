# Changelog / 更新日志

## v1.2.0 (2026-12-13)

- Switched to hourly live-rolling PC TFT high-elo stats with instant cache startup, silent 60-minute background auto-refresh, and automatic GitHub Release update notification.
- Added zero-reinstall daily meta hot-reload (`meta_live_guides.json` via jsDelivr CDN + GitHub Raw) for post-hotfix tier calibration, BIS item overrides, newly emerged comps, pitfall warnings, and a live banner on the Tier Board.
- Removed stale Tencent curated comp lineups completely across the Top-Left hub, Tier Board, Item Search, and Emblem Chart; merged all sources into a unified, zero-duplicate 3-tab list (`热门榜 / 冷门专属 / 我的`) and fixed false 3-star badges on 4-cost and 5-cost carries.
- Added live per-comp recommended augments and automatic backfill for augments missing from `hex.js` (including `珠光莲花 I / II` and 20+ localized aliases), plus strict Roman-numeral (`I / II / III`) OCR disambiguation.
- Upgraded `Ctrl+5` screen scan to read the right-side Champion Inspector panel and top Encounter banner (e.g. `顶流明星`).
- Simplified the usage reminder dialog bottom bar to a single `下次再说` button.

## v1.1.0 (2026-12-11)

- Fixed false-positive floating Augment/Artifact badges via triple guard: strict horizontal multi-card alignment validation (rejects personal left / enemy right vertical Augment drawers and tooltips), automatic pause while any popup dialog is open, and real-time black-out masking of our own overlay panels before OCR.
- Upgraded Bottom-Left Recommended Augments from icon-only squares to legible 2x3 icon + tier + name chips, and filtered out unrelated trait-locked or hero-exclusive augments across all comps (0 leaks verified across 64 comps).
- Fixed Bottom-Left initial startup vertical offset (`sizeHint` post-layout reflow + safe bottom clearance so it never opens clipped at the bottom edge).
- Added a large (~74% screen) deduplicated Comp & Augment Tier Board (`🏆 阵容/海克斯大榜`) with entry preconditions (`前置条件`), concise guides, a dedicated Sleeper & Hero-Augment tab (Kennen SS hero aug, Nasus Archangel/Titan/Artifact tank-carry, 7-Spark `夜空正被点亮`, Sona+Mel cap, Guard Jax/Renata, Renekton/Sett), and one-click comp selection / Team Planner code copy.
- Fixed 7-Ionic Spark (`离子火花·金克丝&格温`) aggregate 10-unit bloat down to the exact 9-unit / 7-Spark board.
- Added free live scaling (`− / 100% / +` buttons and draggable bottom-right `◢` resize grip) for the Top-Left hub, persisted in settings.

## v1.0.0 (2026-12-11)

- Read-only Windows overlay supporting S19 fullscreen and windowed clients (`WS_EX_TOPMOST | WS_EX_NOACTIVATE`), with no memory reading, DLL injection, or input automation.
- Auto Augment and Artifact/Radiant Anvil overlay via single-pass offline RapidOCR (~0.3-0.6s latency), showing Top4%, Win%, Avg Place, and best holders directly above each card.
- `Ctrl+5` / `F3` full-screen OCR for active traits and shop units with live comp recommendations.
- 40,000-match (319,665 boards) S19 high-elo meta comp stats and 57,000+ high-elo augment/item records with no Riot API key required.
- Bottom-left core items panel with carousel component priority, locked BIS indicators (`必` / `B`), slot-aligned alternatives, per-unit Artifact (`神` / `A`) and Radiant (`光` / `R`) recommendations, and a per-comp Recommended Augments bar (auto-tagged with `🔥` during Augment selection).
- Live Master+ rankings (Top4%, Win%, Avg Place, best holders) across Augments, Artifacts, Radiants, Emblems, and Crafted items in both Tier List and Item Search.
- Curated early, mid-game/unlock, and late-game positioning guides across all hot S19 comps (plus automatic early/Lv8 board synthesis).
- Bottom-right 4x7 hex board with `Final`, `Unlock95` (9-non-unique-trait Smeech unlock solver), `Lv8`/`Mid`, and `Early` tabs, S19 summon positions, and one-click stage Team Planner code copy.
- Global `F4` Team Planner code copy hotkey and optional auto-copy on comp switch.
- Collapsible left nav (`S19 ▲`), draggable bottom corners, and 720p/1080p/2K/4K auto-scaling.
- Bilingual UI and OCR (Chinese / English), in-app Changelog viewer, and Feedback dialog (`maomaousst@gmail.com`).
