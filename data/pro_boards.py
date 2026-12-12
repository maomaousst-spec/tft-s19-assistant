"""Real S19 Positioning & Multi-Level Board Pipeline backed by MetaTFT (100k+ games) & TFTAcademy (54 Pro Guides).

Zero hand-guessed hexes:
- Final Board Hexes: World-Champion TFTAcademy `boardIndex` (including S19 summon/pet hexes)
  fused with MetaTFT statistical per-champion hex heatmaps (`positioning.units`).
- Stage Progressions (前期 Lv5 / 6级 Lv6 / 7级-8级): Real MetaTFT high-sample `early_options` (Lv5/6/7)
  & `options` (Lv8) boards with real game counts & avg placements, placed via MetaTFT's real hex heatmap.
- Ships a compact `pro_boards_snapshot.json` (auto-syncable via jsDelivr CDN) so China & offline users
  get instant real pro/big-data positioning even without direct VPN access to MetaTFT/TFTAcademy.
"""
from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

import requests

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/132.0.0.0 Safari/537.36"
    )
}
TFTACADEMY_URL = "https://tftacademy.com/api/tierlist/comps"
METATFT_COMPS_URL = "https://api-hc.metatft.com/tft-comps-api/comps_data"
METATFT_DETAIL_URL = "https://api-hc.metatft.com/tft-comps-api/comp_details?comp={comp}&cluster_id={cid}"
SNAPSHOT_CDN_URLS = (
    "https://cdn.jsdelivr.net/gh/maomaousst-spec/tft-s19-assistant@main/pro_boards_snapshot.json",
    "https://raw.githubusercontent.com/maomaousst-spec/tft-s19-assistant/main/pro_boards_snapshot.json",
)

UNIT_API_ALIASES: Dict[str, str] = {
    "DA_SeraphineRisingStar19": "DA_Seraphine19_Indie",
    "DA_SeraphineSuperstar19": "DA_Seraphine19_Indie",
    "DA_18_Ezreal": "DA_Ezreal19",
    "DA_18_Sett": "DA_Sett19",
}
PET_API_ALIASES: Dict[str, str] = {
    "TFT19_Demonvision_InfernalIdol": "DA_Demonvision19_InfernalIdol",
    "TFT19_Maracas": "DA_OceanSong19_Maracas",
    "TFT19_Ukelele": "DA_OceanSong19_Ukelele",
}
_SEVEN_COST_APIS = {"DA_Rakan19", "DA_Smeech19", "DA_Sona19", "DA_BaronNashor19"}


def normalize_unit_api(api: str) -> str:
    return UNIT_API_ALIASES.get(api, api)


def normalize_pet_api(api: str) -> str:
    return PET_API_ALIASES.get(api, api)


def tftacademy_idx_to_rc(board_idx: int) -> Tuple[int, int]:
    """TFTAcademy boardIndex 0..27 -> 1-indexed (row 1..4 front-to-back, col 1..7 left-to-right)."""
    b = max(0, min(27, int(board_idx)))
    return (b // 7) + 1, (b % 7) + 1


def metatft_cell_to_rc(cell_str: str) -> Optional[Tuple[int, int]]:
    """MetaTFT cell_1..cell_28 (bottom-left=1, top-right=28) -> 1-indexed (row 1..4 front-to-back, col 1..7)."""
    if not cell_str or not cell_str.startswith("cell_"):
        return None
    try:
        num = int(cell_str.split("_", 1)[1])
    except ValueError:
        return None
    if not (1 <= num <= 28):
        return None
    idx0 = num - 1
    row = 4 - (idx0 // 7)
    col = (idx0 % 7) + 1
    return row, col


def _pick_best_stage_board(
    rows: List[Dict[str, Any]],
    min_count: int = 40,
    expected_len: int = 0,
    disallowed: Optional[Set[str]] = None,
) -> Optional[Dict[str, Any]]:
    """Select the genuinely mainstream, high-sample stage board from MetaTFT early_options / options."""
    if not rows:
        return None
    bad = disallowed or set()
    parsed = []
    for r in rows:
        cnt = int(r.get("count") or 0)
        avg = float(r.get("avg") or 5.5)
        raw_u = str(r.get("unit_list") or r.get("units_list") or "").strip()
        if not raw_u or cnt < 10:
            continue
        units: List[str] = []
        seen_u: Set[str] = set()
        for raw_id in raw_u.split("&"):
            uid = normalize_unit_api(raw_id.strip())
            if uid and uid not in seen_u:
                units.append(uid)
                seen_u.add(uid)
        if expected_len and len(units) != expected_len:
            continue
        if bad and any(u in bad for u in units):
            continue
        parsed.append((cnt, avg, units))
    if not parsed:
        return None

    # Enforce mainstream popularity floor (>= 25% of top-played board's sample count) so rare 50-game 7-cost high-rolls
    # never beat the real 5,000-game standard transition board!
    max_cnt = max(p[0] for p in parsed)
    pop_floor = max(min_count, int(max_cnt * 0.25))
    mainstream = [p for p in parsed if p[0] >= pop_floor] or [p for p in parsed if p[0] >= max(20, int(max_cnt * 0.15))] or parsed[:5]

    import math
    best = max(
        mainstream,
        key=lambda p: math.log10(max(10, p[0])) * 2.4 + (5.0 - p[1]) * 1.4,
    )
    return {"units": best[2], "count": best[0], "avg": round(best[1], 2)}


def fetch_pro_boards_snapshot(max_metatft_clusters: int = 38) -> Dict[str, Any]:
    """Fetch fresh Set 19 real pro boards (TFTAcademy) + statistical heatmaps & stage boards (MetaTFT)."""
    tz_cn = timezone(timedelta(hours=8))
    snap: Dict[str, Any] = {
        "schema_version": 1,
        "updated_at": datetime.now(tz_cn).strftime("%Y-%m-%d %H:%M"),
        "sources": ["TFTAcademy Set 19 Pro Guides", "MetaTFT Set 19 Statistical Positioning & Level Options"],
        "tftacademy": [],
        "metatft": [],
    }

    # 1. TFTAcademy 54 Set 19 Pro Guides
    try:
        r_ta = requests.get(TFTACADEMY_URL, headers=HEADERS, timeout=12)
        if r_ta.status_code == 200:
            for g in r_ta.json().get("guides") or []:
                final_units = []
                pets = []
                for u in g.get("finalComp") or []:
                    api = str(u.get("apiName") or "").strip()
                    bi = u.get("boardIndex")
                    if not api or bi is None:
                        continue
                    row, col = tftacademy_idx_to_rc(bi)
                    if api.startswith("DA_"):
                        final_units.append({"api": normalize_unit_api(api), "row": row, "col": col, "stars": int(u.get("stars") or 2)})
                    else:
                        pets.append({"api": normalize_pet_api(api), "row": row, "col": col})
                early_units = [
                    normalize_unit_api(str(u.get("apiName") or "").strip())
                    for u in (g.get("earlyComp") or [])
                    if str(u.get("apiName") or "").startswith("DA_")
                ]
                if len(final_units) >= 5:
                    snap["tftacademy"].append({
                        "title": str(g.get("title") or ""),
                        "tier": str(g.get("tier") or ""),
                        "style": str(g.get("style") or ""),
                        "early": early_units,
                        "final": final_units,
                        "pets": pets,
                    })
    except Exception:
        pass

    # 2. MetaTFT top S19 clusters (by game count) -> real per-unit hex heatmap + Lv5/Lv6/Lv7/Lv8 boards!
    try:
        r_mt = requests.get(METATFT_COMPS_URL, headers=HEADERS, timeout=12)
        if r_mt.status_code == 200:
            mt_data = r_mt.json()
            cluster_id = mt_data.get("cluster_id")
            cd_map = (mt_data.get("results") or {}).get("data", {}).get("cluster_details") or {}
            ranked_cids = sorted(
                cd_map.items(),
                key=lambda kv: int((kv[1].get("overall") or {}).get("count") or 0),
                reverse=True,
            )[:max_metatft_clusters]

            def _fetch_one(cid: str, meta: Dict[str, Any]) -> Optional[Dict[str, Any]]:
                try:
                    url = METATFT_DETAIL_URL.format(comp=cid, cid=cluster_id)
                    rd = requests.get(url, headers=HEADERS, timeout=12)
                    if rd.status_code != 200:
                        return None
                    res = rd.json().get("results") or {}
                    units_str = str(meta.get("units_string") or "")
                    core_units = [x.strip() for x in units_str.split(",") if x.strip().startswith("DA_")]
                    # Compact top-6 hex preferences per unit (from positioning.units, merging evolved aliases)
                    pos_units: Dict[str, List[List[int]]] = {}
                    for raw_uapi, uobj in ((res.get("positioning") or {}).get("units") or {}).items():
                        if not str(raw_uapi).startswith("DA_"):
                            continue
                        uapi = normalize_unit_api(str(raw_uapi))
                        cell_acc: Dict[Tuple[int, int], int] = {}
                        for prev in pos_units.get(uapi, []):
                            cell_acc[(prev[0], prev[1])] = cell_acc.get((prev[0], prev[1]), 0) + prev[2]
                        for p in (uobj.get("positions") or [])[:6]:
                            rc = metatft_cell_to_rc(str(p.get("cell") or ""))
                            cnt = int(p.get("count") or 0)
                            if rc and cnt > 0:
                                cell_acc[rc] = cell_acc.get(rc, 0) + cnt
                        if cell_acc:
                            pos_units[uapi] = [
                                [r, c, cnt]
                                for (r, c), cnt in sorted(cell_acc.items(), key=lambda kv: kv[1], reverse=True)[:6]
                            ]

                    early_opts = res.get("early_options") or {}
                    late_opts = res.get("options") or {}
                    disallowed_early = _SEVEN_COST_APIS - set(core_units)
                    stages: Dict[str, Any] = {}
                    b5 = _pick_best_stage_board(early_opts.get("5") or [], min_count=40, expected_len=5, disallowed=_SEVEN_COST_APIS)
                    if b5:
                        stages["lv5"] = b5
                    b6 = _pick_best_stage_board(early_opts.get("6") or [], min_count=40, expected_len=6, disallowed=_SEVEN_COST_APIS)
                    if b6:
                        stages["lv6"] = b6
                    b7 = _pick_best_stage_board(early_opts.get("7") or [], min_count=40, expected_len=7, disallowed=disallowed_early)
                    if not b7:
                        b7 = _pick_best_stage_board(late_opts.get("7") or [], min_count=20, expected_len=7, disallowed=disallowed_early)
                    if b7:
                        stages["lv7"] = b7
                    b8 = _pick_best_stage_board(late_opts.get("8") or [], min_count=40, expected_len=8, disallowed=disallowed_early)
                    if b8:
                        stages["lv8"] = b8

                    ov = meta.get("overall") or {}
                    return {
                        "cluster": str(cid),
                        "name_string": str(meta.get("name_string") or ""),
                        "levelling": str(meta.get("levelling") or ""),
                        "count": int(ov.get("count") or 0),
                        "avg": round(float(ov.get("avg") or 4.5), 2),
                        "units": core_units,
                        "pos": pos_units,
                        "stages": stages,
                    }
                except Exception:
                    return None

            with ThreadPoolExecutor(max_workers=8) as pool:
                futs = [pool.submit(_fetch_one, cid, meta) for cid, meta in ranked_cids]
                for fut in as_completed(futs):
                    row = fut.result()
                    if row:
                        snap["metatft"].append(row)
            snap["metatft"].sort(key=lambda x: x["count"], reverse=True)
    except Exception:
        pass

    return snap


def save_pro_boards_snapshot(base_dir: Path, snap: Dict[str, Any]) -> Path:
    out_path = base_dir / "pro_boards_snapshot.json"
    tmp = out_path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(snap, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    tmp.replace(out_path)
    return out_path


def load_pro_boards_snapshot(base_dir: Path) -> Dict[str, Any]:
    """Load bundled or cached pro_boards_snapshot.json cleanly."""
    candidates = [
        base_dir / "cache" / "pro_boards_snapshot.json",
        base_dir / "pro_boards_snapshot.json",
    ]
    best: Dict[str, Any] = {}
    best_ts = ""
    for p in candidates:
        if not p.exists():
            continue
        try:
            obj = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(obj, dict) and (obj.get("tftacademy") or obj.get("metatft")):
                ts = str(obj.get("updated_at") or "")
                if ts >= best_ts:
                    best = obj
                    best_ts = ts
        except Exception:
            continue
    return best


def refresh_pro_boards_snapshot_from_cdn(base_dir: Path) -> Optional[Dict[str, Any]]:
    """Lightweight hot-reload of pro_boards_snapshot.json from jsDelivr / GitHub main (works in China!)."""
    for url in SNAPSHOT_CDN_URLS:
        try:
            r = requests.get(url, headers=HEADERS, timeout=6)
            if r.status_code == 200:
                obj = r.json()
                if isinstance(obj, dict) and obj.get("schema_version") == 1 and obj.get("metatft"):
                    cache_p = base_dir / "cache" / "pro_boards_snapshot.json"
                    cache_p.parent.mkdir(parents=True, exist_ok=True)
                    tmp = cache_p.with_suffix(".json.tmp")
                    tmp.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
                    tmp.replace(cache_p)
                    return obj
        except Exception:
            continue
    return None
