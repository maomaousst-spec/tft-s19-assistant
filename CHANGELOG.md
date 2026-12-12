# Changelog / 更新日志

## v1.2.1 (2026-12-13)

- **全量阵容数据冲突与旧攻略清查**：修复规则串台导致的 6 处图文/出装冲突（`迅击鼓手·泽丽&蔚` 与 `海之歌·艾希&雷克顿` 误套用 `6护卫贾克斯` 前置条件、`主宰·格雷福斯&凯尔` 误套用 `爵士天使` 攻略、`五杀乐队·凯尔&莫德凯撒` 推荐出装仍留羊刀与文案矛盾、`合奏·娑娜&史密奇` 文案误提不在阵中的 `拉露恩`、近战核心在默认兜底文案里被写成「沉底安全角」），并清理 `comp_guides.py` 中 19.1a/b 过时旧文案与旧胜率数字。
- **真实大数据 + 职业站位与 4 阶段棋盘**：接入 TFTAcademy（54 套 S19 职业站位及 `炼狱偶像 / 砂槌 / 尤克里里` 衍生物格位）与 MetaTFT（48 个高分段大盘簇万场热力图 + 真实高出场 `前期(5级) / 6级 / 7级或8级` 过渡阵），右下角标注数据源与真实样本场次，并支持 jsDelivr CDN 热更。
- **右下角站位栏精简**：移除无用的右下角拖动提示，按节奏提供 `前期 → 6级 → 7级/8级 → 最终` 4 阶段切换（`解锁95` 仅在含 9 羁绊史密奇阵容显示）。
- **非主流与多路线分流**：修正热门榜 `非主流·奇亚娜&伊芙琳`（纯 4/5 非主流 + 3 真伤，无需 K/DA 转）与 `爵士天使·凯尔&梅尔` 命名与攻略；独立拆分 `15星K/DA·伊芙琳 [KDA转上限]` 至冷门榜；修复大榜误吞 `非主流·阿萝拉&梅尔` 与 `五杀乐队·凯尔&莫德凯撒` 的去重 Bug。
- **12 件核心成装/光明/神器补齐 21.9 万场实时胜率**：修复 PC 中文装备别名映射（`饮血剑 / 窃贼手套 / 灭世者的死亡之帽 / 巨人杀手 / 死亡之刃 / 死亡蔑视 / 棱彩版冕卫` 及对应光明装），并同步清理热更覆写后的重复替补装与旧必做标。
- **OCR 精确优先匹配修复**：修复 10 件光明装（如 `光明版无尽之刃 / 珠光护手 / 红霸符 / 狂徒`）与 69 个海克斯的模糊串台及描述误触；`Ctrl+5` 不再在未拿专属海克斯时误推英雄专属阵；修复悬浮评级牌宽度卡死在 `226px` 的问题。
- **安全与稳定性加固**：恢复官方接口 HTTPS 证书校验，外链统一走 `https://` 协议白名单，彻底移除 `pynput` 低级钩子残留；修复隐藏悬浮窗后后台仍扫屏、后台静默刷新与 OCR 并发竞态、图标缓存多线程锁及本地配置原子写入。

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
