"""100% Pure PC TFT Set 19 Meta Pipeline (Zero JCC / 金铲铲 data).

Sources (all public, zero auth required):
1. TFTAcademy Set 19 PC Augment Tier Lists (Dishsoap & Frodan, per-stage 2-1 / 3-2 / 4-2 / All).
2. TFTAcademy Set 19 PC Item Tier Lists (Artifacts / Radiants / Craftables / Emblems).
3. MetaTFT Set 19 PC Master+ 2-Day Rolling Item Stats (580k+ Master+ boards: avg, top4, win, samples).
4. MetaTFT Set 19 PC Unit-Item Stats (1.8M+ games: per-item top champion holders by Empirical-Bayes avg).

Ships a compact `pc_meta_snapshot.json` (auto-syncable via jsDelivr CDN) so China & offline users
always get fresh 100% PC TFT data without needing direct VPN access to TFTAcademy / MetaTFT.
"""
from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import requests

from data.pro_boards import normalize_unit_api

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/132.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, */*",
}

TFTACADEMY_AUGMENTS_URL = "https://tftacademy.com/api/tierlist/augments"
TFTACADEMY_ITEMS_URL = "https://tftacademy.com/api/tierlist/items"
METATFT_PC_ITEMS_URL = (
    "https://api-hc.metatft.com/tft-stat-api/items"
    "?queue=1100&patch=current&days=2&rank=CHALLENGER,GRANDMASTER,MASTER"
)
METATFT_PC_UNITS_URL = (
    "https://api-hc.metatft.com/tft-stat-api/units"
    "?queue=1100&patch=current&days=2&rank=CHALLENGER,GRANDMASTER,MASTER"
)
METATFT_PC_UNIT_ITEMS_URL = "https://api-hc.metatft.com/tft-comps-api/unit_items"
_SEVEN_COST_APIS = {"DA_Rakan19", "DA_Smeech19", "DA_Sona19", "DA_BaronNashor19"}

PC_SNAPSHOT_CDN_URLS = (
    "https://cdn.jsdelivr.net/gh/maomaousst-spec/tft-s19-assistant@main/pc_meta_snapshot.json",
    "https://raw.githubusercontent.com/maomaousst-spec/tft-s19-assistant/main/pc_meta_snapshot.json",
)

_TIER_ORD = {"SS": 0, "S": 1, "A": 2, "B": 3, "C": 4, "D": 5}


def _classify_item_api(api: str) -> str:
    low = api.lower()
    if "artifact" in low:
        return "artifact"
    if "radiant" in low:
        return "radiant"
    if "emblem" in low:
        return "emblem"
    return "combined"


def fetch_pc_meta_snapshot(timeout_sec: int = 12) -> Optional[Dict[str, Any]]:
    """Fetch fresh 100% PC TFT Set 19 augments (TFTAcademy) & items/holders (MetaTFT + TFTAcademy)."""
    tz_cn = timezone(timedelta(hours=8))
    now_str = datetime.now(tz_cn).strftime("%Y-%m-%d %H:%M")

    augments_out: Dict[str, Dict[str, Any]] = {}
    items_pro_tiers: Dict[str, str] = {}
    items_out: Dict[str, Dict[str, Any]] = {}
    patch_label = "19.1c"
    pc_master_boards = 0
    unit_items_games = 0

    # 1. TFTAcademy PC Augment Tier Lists (2-1 / 3-2 / 4-2 / All across Silver/Gold/Prismatic)
    try:
        r_aug = requests.get(TFTACADEMY_AUGMENTS_URL, headers=HEADERS, timeout=timeout_sec)
        if r_aug.status_code == 200:
            raw_lists = r_aug.json().get("augments_tierlists") or []
            # Keep only the newest entry per (augmenttier, stage)
            latest_map: Dict[Tuple[int, str], Dict[str, Any]] = {}
            for tl in raw_lists:
                rar = int(tl.get("augmenttier") or 0)
                stg = str(tl.get("stage") or "").strip()
                if not rar or not stg:
                    continue
                key = (rar, stg)
                prev = latest_map.get(key)
                if prev is None or str(tl.get("updated") or "") >= str(prev.get("updated") or ""):
                    latest_map[key] = tl

            for (rar, stg), tl in latest_map.items():
                tiers_dict = tl.get("tier") or {}
                for tname, apis in tiers_dict.items():
                    t_clean = str(tname or "").upper().strip()
                    if t_clean not in _TIER_ORD:
                        continue
                    for idx, api in enumerate(apis or []):
                        api_s = str(api or "").strip()
                        if not api_s:
                            continue
                        rec = augments_out.setdefault(
                            api_s,
                            {"rarity": rar, "tier": "", "stages": {}, "rank": 999},
                        )
                        if not rec["rarity"]:
                            rec["rarity"] = rar
                        if stg.lower() == "all":
                            rec["tier"] = t_clean
                            rec["rank"] = idx
                        else:
                            rec["stages"][stg] = t_clean
                            if rec["rank"] == 999:
                                rec["rank"] = idx

            # Fill overall tier from best stage tier if 'All' omitted it
            for api_s, rec in augments_out.items():
                if not rec["tier"] and rec["stages"]:
                    rec["tier"] = min(
                        rec["stages"].values(),
                        key=lambda x: _TIER_ORD.get(x, 4),
                    )
    except Exception:
        pass

    # 2. TFTAcademy PC Item Tier Lists (latest snapshot per type: ornns/radiants/craftables/emblems)
    try:
        r_it = requests.get(TFTACADEMY_ITEMS_URL, headers=HEADERS, timeout=timeout_sec)
        if r_it.status_code == 200:
            raw_it_lists = r_it.json().get("items_tierlists") or []
            latest_it: Dict[str, Dict[str, Any]] = {}
            for tl in raw_it_lists:
                tp = str(tl.get("type") or "").strip()
                if not tp:
                    continue
                prev = latest_it.get(tp)
                if prev is None or str(tl.get("updated") or "") >= str(prev.get("updated") or ""):
                    latest_it[tp] = tl
            for tl in latest_it.values():
                for tname, apis in (tl.get("tier") or {}).items():
                    t_clean = str(tname or "").upper().strip()
                    if t_clean not in _TIER_ORD:
                        continue
                    for api in apis or []:
                        api_s = str(api or "").strip()
                        if api_s:
                            items_pro_tiers[api_s] = t_clean
    except Exception:
        pass

    # 3a. MetaTFT PC Master+ Unit Baselines (needed for True Item Delta so 7-costs like 洛/史密奇/娑娜 don't hijack holders!)
    unit_base_avg: Dict[str, float] = {}
    try:
        r_u = requests.get(METATFT_PC_UNITS_URL, headers=HEADERS, timeout=timeout_sec)
        if r_u.status_code == 200:
            acc_u: Dict[str, List[float]] = {}
            for row in r_u.json().get("results") or []:
                ua = normalize_unit_api(str(row.get("unit") or "").strip())
                pl = row.get("places") or []
                if not ua or len(pl) < 8:
                    continue
                n = sum(int(pl[i] or 0) for i in range(8))
                if n <= 0:
                    continue
                tot_p = sum((i + 1) * int(pl[i] or 0) for i in range(8))
                a_pair = acc_u.setdefault(ua, [0.0, 0.0])
                a_pair[0] += n
                a_pair[1] += tot_p
            for ua, (n_tot, p_tot) in acc_u.items():
                if n_tot > 0:
                    unit_base_avg[ua] = p_tot / n_tot
    except Exception:
        pass

    # 3b. MetaTFT PC Unit-Item Stats (1.8M+ PC games -> True-Delta ranked per-item best champion holders!)
    holders_by_item: Dict[str, List[Dict[str, Any]]] = {}
    try:
        import math as _math
        r_ui = requests.get(METATFT_PC_UNIT_ITEMS_URL, headers=HEADERS, timeout=timeout_sec + 4)
        if r_ui.status_code == 200:
            ui_rows = r_ui.json().get("results") or []
            if ui_rows and not ui_rows[0].get("itemName") and not ui_rows[0].get("unit"):
                unit_items_games = int(ui_rows[0].get("count") or 0)
            grouped: Dict[str, List[Tuple[str, int, float]]] = defaultdict(list)
            for row in ui_rows:
                u_raw = str(row.get("unit") or "").strip()
                it_raw = str(row.get("itemName") or "").strip()
                if not u_raw or not it_raw:
                    continue
                cnt = int(row.get("count") or 0)
                plc = float(row.get("place") or 0.0)
                if cnt < 30 or plc <= 0:
                    continue
                u_api = normalize_unit_api(u_raw)
                grouped[it_raw].append((u_api, cnt, plc / cnt))

            for it_api, entries in grouped.items():
                # Merge duplicate normalized unit_apis (e.g. Seraphine RisingStar + Indie)
                merged_u: Dict[str, List[float]] = {}
                for u_api, cnt, avg_p in entries:
                    acc = merged_u.setdefault(u_api, [0.0, 0.0])
                    acc[0] += cnt
                    acc[1] += avg_p * cnt
                flat = [(u_api, int(c), p / c) for u_api, (c, p) in merged_u.items() if c >= 30]
                if not flat:
                    continue
                max_c = max(x[1] for x in flat)
                min_c = max(40, int(max_c * 0.06))
                viable = [x for x in flat if x[1] >= min_c] or flat
                # Rank by True Item Delta (item_on_unit_avg - unit_base_avg) with Empirical-Bayes shrinkage
                # + mainstream log-volume bonus + 7-cost survivorship penalty!
                scored_h: List[Tuple[float, str, int, float, float]] = []
                for u_api, cnt, avg_p in viable:
                    base_avg = unit_base_avg.get(u_api, 4.45)
                    raw_delta = avg_p - base_avg
                    shrunk_delta = (raw_delta * cnt) / (cnt + 150.0)
                    vol_bonus = _math.log10(max(10, cnt)) * 0.22
                    seven_pen = 0.28 if u_api in _SEVEN_COST_APIS else 0.0
                    rank_sc = shrunk_delta - vol_bonus + seven_pen + (avg_p - 4.30) * 0.18
                    scored_h.append((rank_sc, u_api, cnt, avg_p, raw_delta))
                scored_h.sort(key=lambda x: x[0])
                holders_by_item[it_api] = [
                    {
                        "unit_api": u_api,
                        "samples": cnt,
                        "avg_placement": round(avg_p, 2),
                        "delta": round(raw_delta, 2),
                    }
                    for _, u_api, cnt, avg_p, raw_delta in scored_h[:8]
                ]
    except Exception:
        pass

    # 4. MetaTFT PC Master+ 2-Day Rolling Item Stats (580k+ Master+ boards)
    try:
        r_mi = requests.get(METATFT_PC_ITEMS_URL, headers=HEADERS, timeout=timeout_sec)
        if r_mi.status_code == 200:
            mj = r_mi.json()
            rp = mj.get("resolved_patch") or {}
            if isinstance(rp, dict) and rp.get("patch"):
                patch_label = f"{rp.get('patch')}{rp.get('b_patch_version') or ''}".strip()
            games_arr = mj.get("games") or []
            total_matches = sum(int(g.get("count") or 0) for g in games_arr if isinstance(g, dict))
            pc_master_boards = total_matches * 8

            for row in mj.get("results") or []:
                it_api = str(row.get("itemName") or "").strip()
                if not it_api or "CHANGEME" in it_api:
                    continue
                pl = row.get("places") or []
                if len(pl) < 8:
                    continue
                n = sum(int(pl[i] or 0) for i in range(8))
                if n <= 0:
                    continue
                avg_p = sum((i + 1) * int(pl[i] or 0) for i in range(8)) / n
                top4 = sum(int(pl[i] or 0) for i in range(4)) / n * 100.0
                win = int(pl[0] or 0) / n * 100.0
                cat = _classify_item_api(it_api)
                items_out[it_api] = {
                    "category": cat,
                    "pro_tier": items_pro_tiers.get(it_api, ""),
                    "avg_placement": round(avg_p, 2),
                    "top4_rate": round(top4, 1),
                    "win_rate": round(win, 1),
                    "samples": n,
                    "top_units": holders_by_item.get(it_api, []),
                }
    except Exception:
        pass

    if not augments_out and not items_out:
        return None

    return {
        "schema_version": 1,
        "updated_at": now_str,
        "patch_label": patch_label,
        "pc_master_boards": pc_master_boards,
        "unit_items_games": unit_items_games,
        "sources": [
            "TFTAcademy S19 端游海克斯与装备分阶段评级 (Dishsoap & Frodan)",
            "MetaTFT S19 PC大师+ 2日实时神器/光明/纹章/成装统计",
            "MetaTFT S19 PC 180万+局持装弈子统计",
        ],
        "augments": augments_out,
        "items": items_out,
    }


def load_local_pc_meta_snapshot(base_dir: Path) -> Optional[Dict[str, Any]]:
    import sys
    candidates = [
        base_dir / "cache" / "pc_meta_snapshot.json",
        base_dir / "pc_meta_snapshot.json",
    ]
    meipass = getattr(sys, "_MEIPASS", "")
    if meipass:
        candidates.append(Path(meipass) / "pc_meta_snapshot.json")

    best: Optional[Dict[str, Any]] = None
    best_ts = ""
    for p in candidates:
        try:
            if not p.exists():
                continue
            d = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(d, dict) and (d.get("augments") or d.get("items")):
                ts = str(d.get("updated_at") or "")
                if best is None or ts >= best_ts:
                    best = d
                    best_ts = ts
        except Exception:
            continue
    return best


def fetch_pc_meta_snapshot_with_fallback(base_dir: Path) -> Optional[Dict[str, Any]]:
    """Fetch 100% pure PC snapshot: try live TFTAcademy+MetaTFT, then jsDelivr CDN, then local bundle."""
    local_snap = load_local_pc_meta_snapshot(base_dir)
    live_snap = fetch_pc_meta_snapshot(timeout_sec=8)
    if live_snap and live_snap.get("augments") and live_snap.get("items"):
        try:
            cache_p = base_dir / "cache" / "pc_meta_snapshot.json"
            cache_p.parent.mkdir(parents=True, exist_ok=True)
            cache_p.write_text(json.dumps(live_snap, ensure_ascii=False), encoding="utf-8")
        except Exception:
            pass
        return live_snap

    # Fallback: jsDelivr CDN / GitHub Raw (works reliably in mainland China without VPN!)
    cdn_snap: Optional[Dict[str, Any]] = None
    for url in PC_SNAPSHOT_CDN_URLS:
        try:
            r = requests.get(url, headers=HEADERS, timeout=6)
            if r.status_code == 200:
                d = r.json()
                if isinstance(d, dict) and (d.get("augments") or d.get("items")):
                    cdn_snap = d
                    break
        except Exception:
            continue

    # Merge any partial live result with the newest of CDN / local
    base_snap = cdn_snap
    if local_snap and (
        base_snap is None
        or str(local_snap.get("updated_at") or "") > str(base_snap.get("updated_at") or "")
    ):
        base_snap = local_snap

    if live_snap and base_snap:
        merged = dict(base_snap)
        if live_snap.get("augments"):
            merged["augments"] = live_snap["augments"]
        if live_snap.get("items"):
            merged["items"] = live_snap["items"]
            merged["pc_master_boards"] = live_snap.get("pc_master_boards") or merged.get("pc_master_boards", 0)
            merged["patch_label"] = live_snap.get("patch_label") or merged.get("patch_label", "")
        merged["updated_at"] = live_snap.get("updated_at") or merged.get("updated_at", "")
        base_snap = merged
    elif live_snap:
        base_snap = live_snap

    if base_snap:
        try:
            cache_p = base_dir / "cache" / "pc_meta_snapshot.json"
            cache_p.parent.mkdir(parents=True, exist_ok=True)
            cache_p.write_text(json.dumps(base_snap, ensure_ascii=False), encoding="utf-8")
        except Exception:
            pass
    return base_snap
