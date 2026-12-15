"""100% Pure PC TFT S19 Live Meta Statistics Fetcher & Local Cache (Zero JCC / 金铲铲 data).

Fetches openly served public PC TFT S19 high-elo snapshots (zero auth required):
1. TFTAcademy S19 PC World-Champion Augment Tier Lists (Dishsoap & Frodan, per-stage 2-1 / 3-2 / 4-2 / All)
   + MetaTFT S19 PC Master+ 2-Day Rolling Item Stats (570k+ Master+ boards: Artifacts, Radiants, Emblems, Craftables)
   + MetaTFT S19 PC 1.8M-game Unit-Item Top Holders (auto-synced via live PC APIs or jsDelivr CDN `pc_meta_snapshot.json`).
2. MaomiTFT PC TFT S19 40,000-match live comps & per-unit item necessity statistics (19.1c/19.2 PC).
"""
from __future__ import annotations

import json
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import requests

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Accept": "application/json, */*",
}

MAOMI_TFT_S19_LIVE_URL = "https://api.maomitft.com/live/output/tft_s19_pbe_preview_generation.json"
MAOMI_TFT_S19_URL = "https://maomitft.com/data/s19/tft_s19_pbe_preview_generation.json"
HOTFIX_GUIDES_URLS = (
    "https://cdn.jsdelivr.net/gh/maomaousst-spec/tft-s19-assistant@main/meta_live_guides.json",
    "https://raw.githubusercontent.com/maomaousst-spec/tft-s19-assistant/main/meta_live_guides.json",
)

PC_CACHE_SCHEMA_VERSION = 3


@dataclass
class LiveAugmentStat:
    name: str
    tier: str                   # S / A / B / C / D (100% PC TFTAcademy World-Champ Tier)
    avg_placement: Optional[float] = None  # None for PC tierlist augments (Riot hides PC augment placements)
    top4_rate: Optional[float] = None
    win_rate: Optional[float] = None
    samples: int = 0
    stage_summary: str = ""     # e.g. "2-1:B  3-2:B  4-2:B"
    api_name: str = ""
    stage_tiers: Dict[str, str] = field(default_factory=dict)  # {"2-1": "S", "3-2": "A", "4-2": "B"}
    rank_in_tier: int = 999
    source: str = "TFTAcademy 端游评级"


@dataclass
class LiveItemHolderStat:
    unit_name: str
    samples: int
    avg_placement: float
    top4_rate: float = 0.0      # 0..100 (0 when source only reports count + avg_placement)
    unit_api: str = ""
    delta: Optional[float] = None  # True Item Delta = unit_with_item_avg - unit_base_avg (negative = strong synergy!)


@dataclass
class LiveItemStat:
    name: str
    category: str               # artifact | radiant | combined | emblem
    tier: str                   # SS / S / A / B / C
    avg_placement: float
    top4_rate: float            # 0..100
    win_rate: float             # 0..100
    samples: int
    pick_rate: float = 0.0      # 0..100 (% of PC Master+ boards carrying this item)
    bayes_avg: float = 4.50     # Empirical-Bayes shrinkage avg (prevents low-sample outliers from hitting SS)
    top_units: List[LiveItemHolderStat] = field(default_factory=list)
    api_name: str = ""
    pro_tier: str = ""          # Optional TFTAcademy PC Pro item tier (S/A/B/C)


@dataclass
class LiveUnitItemStat:
    item_name: str
    avg_rank: float
    delta: float
    necessity: float            # 0..1 (higher = strictly irreplaceable core item)
    play_rate: float            # 0..1


@dataclass
class LiveMetaStats:
    updated_at: str = ""
    pc_updated_at: str = ""
    patch_label: str = ""
    record_count: int = 0       # PC Master+ 2-day rolling boards (MetaTFT)
    pc_match_count: int = 0     # PC 40,000-match comp dataset (MaomiTFT PC)
    augments_by_name: Dict[str, LiveAugmentStat] = field(default_factory=dict)
    augments_by_api: Dict[str, LiveAugmentStat] = field(default_factory=dict)
    items_by_name: Dict[str, LiveItemStat] = field(default_factory=dict)
    items_by_api: Dict[str, LiveItemStat] = field(default_factory=dict)
    unit_items: Dict[str, Dict[str, LiveUnitItemStat]] = field(default_factory=dict)
    meta_comp_rows: List[Dict[str, Any]] = field(default_factory=list)
    hotfix_guides: Dict[str, Any] = field(default_factory=dict)
    _bound_ds_id: int = 0

    @property
    def is_populated(self) -> bool:
        return bool(self.augments_by_api or self.augments_by_name or self.items_by_api or self.items_by_name)

    @property
    def summary_badge(self) -> str:
        if not self.is_populated:
            return "本地规则估算（离线）"
        parts = []
        if self.patch_label:
            parts.append(f"PC端游 {self.patch_label}")
        if self.record_count:
            parts.append(f"{self.record_count:,}场PC大师+装备")
        if self.pc_match_count:
            parts.append(f"{self.pc_match_count:,}局PC阵容")
        if self.augments_by_api:
            parts.append("TFTAcademy端游海克斯")
        return " · ".join(parts) if parts else "PC端游实时数据"

    def bind_dataset(self, ds) -> None:
        """Bind PC API-keyed augments/items/holders to official PC Chinese names in `ds` (idempotent)."""
        if not ds:
            return
        ds_id = id(ds)
        if self._bound_ds_id == ds_id and self.augments_by_name and self.items_by_name:
            return

        # 1. Bind PC TFTAcademy augments (api_name -> official CN name; prefer base non-Plus variant for name map)
        sorted_ds_augs = sorted(
            ds.augments.values(),
            key=lambda x: (1 if ("Plus" in (x.api_name or "") or "Minus" in (x.api_name or "") or x.name.endswith("+")) else 0, len(x.api_name or "")),
        )
        for a in sorted_ds_augs:
            api = str(getattr(a, "api_name", "") or "").strip()
            if api and api in self.augments_by_api:
                st = self.augments_by_api[api]
                if not st.name or st.name == api:
                    st.name = a.name
                if a.name not in self.augments_by_name:
                    self.augments_by_name[a.name] = st
                base = a.name.rstrip("+").strip()
                if base and base not in self.augments_by_name:
                    self.augments_by_name[base] = st

        # 2. Bind PC MetaTFT items (api_name -> official CN equip name) + resolve holder unit_api -> CN display_name
        eq_by_api = {e.api_name: e for e in ds.equips.values()}
        eq_by_low = {e.api_name.lower().replace("_", ""): e for e in ds.equips.values()}
        for api, ist in self.items_by_api.items():
            # Resolve holder unit_api -> official PC Chinese display_name
            for hu in ist.top_units:
                if hu.unit_api and hu.unit_api in ds.champions:
                    hu.unit_name = ds.champions[hu.unit_api].display_name
                elif not hu.unit_name and hu.unit_api:
                    hu.unit_name = hu.unit_api
            eq = eq_by_api.get(api) or eq_by_low.get(api.lower().replace("_", ""))
            if eq:
                ist.name = eq.name
                self.items_by_name[eq.name] = ist
                # Also index exact ds equip api_name if underscore/casing differed (e.g. Radiant)
                if eq.api_name != api and eq.api_name not in self.items_by_api:
                    self.items_by_api[eq.api_name] = ist
        self._bound_ds_id = ds_id


def _bayes_item_avg(category: str, avg_p: float, samples: int) -> float:
    """Empirical Bayes shrinkage toward PC Master+ category mean so tiny-sample outliers don't hit SS."""
    priors = {
        "artifact": (250.0, 4.45),
        "radiant":  (120.0, 4.35),
        "emblem":   (250.0, 4.10),
        "combined": (1500.0, 4.28),
    }
    pn, pavg = priors.get(category, (300.0, 4.40))
    return round((samples * avg_p + pn * pavg) / max(1.0, samples + pn), 3)


def _compute_item_tier(category: str, avg_p: float, samples: int) -> str:
    if samples < 15:
        return "B" if avg_p <= 4.35 else "C"
    b = _bayes_item_avg(category, avg_p, samples)
    if category == "radiant":
        if b <= 4.00 and samples >= 180:
            return "SS"
        if b <= 4.20 and samples >= 120:
            return "S"
        if b <= 4.38:
            return "A"
        if b <= 4.58:
            return "B"
        return "C"
    if category == "emblem":
        if b <= 3.78 and samples >= 500:
            return "SS"
        if b <= 3.96 and samples >= 300:
            return "S"
        if b <= 4.14:
            return "A"
        if b <= 4.28:
            return "B"
        return "C"
    if category == "artifact":
        if b <= 3.92 and samples >= 450:
            return "SS"
        if b <= 4.22 and samples >= 320:
            return "S"
        if b <= 4.42:
            return "A"
        if b <= 4.62:
            return "B"
        return "C"
    # Combined / craftable items (MetaTFT PC Master+ 570k boards)
    if b <= 3.98 and samples >= 4000:
        return "SS"
    if b <= 4.15 and samples >= 2000:
        return "S"
    if b <= 4.30:
        return "A"
    if b <= 4.46:
        return "B"
    return "C"


def _format_stage_summary(stages: Dict[str, str]) -> str:
    order = ("2-1", "3-2", "4-2")
    bits = [f"{s}:{stages[s]}" for s in order if s in stages and stages[s]]
    return "  ".join(bits)


class LiveMetaStatsFetcher:
    """Downloads, parses, and caches live S19 augment / item / unit-item stats."""

    def __init__(self, base_dir: Path, cache_ttl_seconds: int = 1800) -> None:
        self.base_dir = base_dir
        self.cache_dir = base_dir / "cache"
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.cache_file = self.cache_dir / "live_meta_stats.json"
        self.cache_ttl = cache_ttl_seconds

    def _load_local_hotfix_guides(self) -> Dict[str, Any]:
        candidates = [self.base_dir / "meta_live_guides.json"]
        meipass = getattr(sys, "_MEIPASS", "")
        if meipass:
            candidates.append(Path(meipass) / "meta_live_guides.json")
        for p in candidates:
            try:
                if p.exists():
                    data = json.loads(p.read_text(encoding="utf-8"))
                    if isinstance(data, dict) and data.get("curated_guides"):
                        return data
            except Exception:
                continue
        return {}

    @staticmethod
    def _pick_newer_hotfix(a: Optional[Dict[str, Any]], b: Optional[Dict[str, Any]]) -> Dict[str, Any]:
        da = a if isinstance(a, dict) and a.get("curated_guides") else {}
        db = b if isinstance(b, dict) and b.get("curated_guides") else {}
        if not da:
            return db
        if not db:
            return da
        return da if str(da.get("updated_at") or "") >= str(db.get("updated_at") or "") else db

    def cache_age_seconds(self) -> float:
        if not self.cache_file.exists():
            return 1e9
        try:
            return max(0.0, time.time() - self.cache_file.stat().st_mtime)
        except Exception:
            return 1e9

    def load_cached_only(self) -> Optional[LiveMetaStats]:
        if not self.cache_file.exists():
            return None
        try:
            raw = json.loads(self.cache_file.read_text(encoding="utf-8"))
            # Reject legacy JCC cache files automatically so users upgrade cleanly to 100% PC data!
            if isinstance(raw, dict) and raw.get("cache_schema") == PC_CACHE_SCHEMA_VERSION and raw.get("pc_only"):
                parsed = self._parse_payload(raw)
                if parsed.is_populated:
                    return parsed
        except Exception:
            pass
        return None

    def load(self, force_refresh: bool = False) -> LiveMetaStats:
        if not force_refresh and self.cache_file.exists():
            age = time.time() - self.cache_file.stat().st_mtime
            if age < self.cache_ttl:
                cached = self.load_cached_only()
                if cached is not None and cached.is_populated:
                    return cached

        try:
            payload = self._fetch_online()
            if payload and (payload.get("pc_augments") or payload.get("pc_items") or payload.get("meta_comp_rows")):
                self.cache_file.write_text(
                    json.dumps(payload, ensure_ascii=False),
                    encoding="utf-8",
                )
                return self._parse_payload(payload)
        except Exception:
            pass

        cached = self.load_cached_only()
        if cached is not None:
            return cached
        # Offline fallback: load bundled pc_meta_snapshot.json + local hotfix guides (still 100% PC, zero JCC!)
        try:
            from data.pc_meta import load_local_pc_meta_snapshot
            snap = load_local_pc_meta_snapshot(self.base_dir)
            if snap:
                return self._parse_payload({
                    "cache_schema": PC_CACHE_SCHEMA_VERSION,
                    "pc_only": True,
                    "updated_at": str(snap.get("updated_at") or ""),
                    "patch_label": str(snap.get("patch_label") or "19.1c"),
                    "record_count": int(snap.get("pc_master_boards") or 0),
                    "pc_augments": snap.get("augments") or {},
                    "pc_items": snap.get("items") or {},
                    "hotfix_guides": self._load_local_hotfix_guides(),
                })
        except Exception:
            pass
        return LiveMetaStats()

    def _read_cache(self) -> LiveMetaStats:
        return self.load_cached_only() or LiveMetaStats()

    def _fetch_online(self) -> Dict[str, Any]:
        out: Dict[str, Any] = {
            "cache_schema": PC_CACHE_SCHEMA_VERSION,
            "pc_only": True,
            "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
            "patch_label": "",
            "record_count": 0,
            "pc_match_count": 0,
            "pc_augments": {},
            "pc_items": {},
            "unit_items": {},
            "meta_comp_rows": [],
        }

        # 1. Fetch 100% PURE PC TFT snapshot (TFTAcademy PC Augment/Item Tierlists + MetaTFT PC Master+ Items & 1.8M Holders)
        #    Direct PC APIs first -> automatic jsDelivr CDN / local `pc_meta_snapshot.json` fallback (zero JCC!)
        try:
            from data.pc_meta import fetch_pc_meta_snapshot_with_fallback
            pc_snap = fetch_pc_meta_snapshot_with_fallback(self.base_dir)
            if isinstance(pc_snap, dict):
                out["patch_label"] = str(pc_snap.get("patch_label") or "19.1c")
                out["record_count"] = int(pc_snap.get("pc_master_boards") or 0)
                out["pc_augments"] = dict(pc_snap.get("augments") or {})
                out["pc_items"] = dict(pc_snap.get("items") or {})
        except Exception:
            pass

        # 2. Fetch PC TFT S19 hourly live-rolling 40,000-match comps & per-unit item stats (fallback to static mirror)
        try:
            pg = None
            for pc_url in (MAOMI_TFT_S19_LIVE_URL, MAOMI_TFT_S19_URL):
                try:
                    rp = requests.get(pc_url, headers=HEADERS, timeout=12)
                    if rp.status_code == 200:
                        pg = rp.json()
                        break
                except Exception:
                    continue
            if isinstance(pg, dict):
                src_meta = pg.get("source_meta") or {}
                out["pc_match_count"] = int(src_meta.get("sample_match_count") or 0)
                pc_upd = str(src_meta.get("last_updated_at") or src_meta.get("window_end") or "")
                if pc_upd:
                    out["pc_updated_at"] = pc_upd[:16].replace("T", " ")
                pc_patch = str(src_meta.get("patch") or "")
                if pc_patch and pc_patch not in out["patch_label"]:
                    out["patch_label"] = f"{out['patch_label']}/{pc_patch}".strip("/")

                # Save all 40,000-match high-elo meta comp rows for 胜率大盘!
                out["meta_comp_rows"] = list(pg.get("rows") or [])

                # Aggregate unit -> item weighted by comp count
                acc: Dict[str, Dict[str, List[Tuple[float, float, float, float, float]]]] = {}
                for row in pg.get("rows") or []:
                    comp_cnt = max(1.0, float(row.get("count") or 100))
                    for u in row.get("units") or []:
                        uname = str(u.get("name") or "").strip()
                        if not uname:
                            continue
                        items_map = u.get("items") or {}
                        if not isinstance(items_map, dict):
                            continue
                        u_bucket = acc.setdefault(uname, {})
                        for iname, st in items_map.items():
                            if not isinstance(st, dict):
                                continue
                            u_bucket.setdefault(iname, []).append((
                                comp_cnt,
                                float(st.get("avg_rank") or 4.5),
                                float(st.get("delta") or 0.0),
                                float(st.get("necessity") or 0.0),
                                float(st.get("play_rate") or 0.0),
                            ))
                for uname, imap in acc.items():
                    out_u: Dict[str, Dict[str, float]] = {}
                    for iname, entries in imap.items():
                        wsum = sum(e[0] for e in entries)
                        out_u[iname] = {
                            "avg_rank": round(sum(e[0] * e[1] for e in entries) / wsum, 2),
                            "delta": round(sum(e[0] * e[2] for e in entries) / wsum, 2),
                            "necessity": round(max(e[3] for e in entries), 3),
                            "play_rate": round(sum(e[0] * e[4] for e in entries) / wsum, 3),
                        }
                    out["unit_items"][uname] = out_u
        except Exception:
            pass

        # 3. Fetch daily hot-reloadable Challenger/Bilibili meta guides JSON (zero-reinstall guide updates!)
        local_hf = self._load_local_hotfix_guides()
        remote_hf: Dict[str, Any] = {}
        for hf_url in HOTFIX_GUIDES_URLS:
            try:
                rh = requests.get(hf_url, headers=HEADERS, timeout=5)
                if rh.status_code == 200:
                    parsed_hf = rh.json()
                    if isinstance(parsed_hf, dict) and parsed_hf.get("curated_guides"):
                        remote_hf = parsed_hf
                        break
            except Exception:
                continue
        out["hotfix_guides"] = self._pick_newer_hotfix(remote_hf, local_hf)

        # 4. Also hot-sync real TFTAcademy + MetaTFT positioning snapshot via jsDelivr CDN (works in China!)
        try:
            from data.pro_boards import refresh_pro_boards_snapshot_from_cdn
            from data.formations import get_pro_boards_snapshot
            if refresh_pro_boards_snapshot_from_cdn(self.base_dir):
                get_pro_boards_snapshot(force_reload=True)
        except Exception:
            pass

        return out

    def _parse_payload(self, raw: Dict[str, Any]) -> LiveMetaStats:
        stats = LiveMetaStats(
            updated_at=str(raw.get("updated_at") or ""),
            pc_updated_at=str(raw.get("pc_updated_at") or ""),
            patch_label=str(raw.get("patch_label") or ""),
            record_count=int(raw.get("record_count") or 0),
            pc_match_count=int(raw.get("pc_match_count") or 0),
        )
        # 1. Pure PC TFTAcademy Augment Tier Lists (keyed by official Riot api_name!)
        for api, v in (raw.get("pc_augments") or {}).items():
            if not isinstance(v, dict):
                continue
            tier = str(v.get("tier") or "").upper().strip()
            if not tier:
                continue
            stages = {str(k): str(sv).upper().strip() for k, sv in (v.get("stages") or {}).items() if sv}
            st = LiveAugmentStat(
                name=str(v.get("name") or api),
                api_name=api,
                tier=tier,
                avg_placement=None,
                top4_rate=None,
                win_rate=None,
                samples=0,
                stage_summary=_format_stage_summary(stages),
                stage_tiers=stages,
                rank_in_tier=int(v.get("rank") if v.get("rank") is not None else 999),
                source="TFTAcademy 端游评级",
            )
            stats.augments_by_api[api] = st

        # 2. Pure PC MetaTFT Master+ Items (Artifacts / Radiants / Emblems / Craftables) + 1.8M PC Holders
        rec_tot = max(1, stats.record_count)
        for api, v in (raw.get("pc_items") or {}).items():
            if not isinstance(v, dict):
                continue
            holders = [
                LiveItemHolderStat(
                    unit_name=str(h.get("unit_name") or h.get("unit_api") or ""),
                    unit_api=str(h.get("unit_api") or ""),
                    samples=int(h.get("samples") or 0),
                    avg_placement=float(h.get("avg_placement") or 4.5),
                    top4_rate=float(h.get("top4_rate") or 0.0),
                    delta=(float(h["delta"]) if h.get("delta") is not None else None),
                )
                for h in (v.get("top_units") or [])
            ]
            cat = str(v.get("category") or "combined")
            avg_p = float(v.get("avg_placement") or 4.5)
            smp = int(v.get("samples") or 0)
            b_avg = _bayes_item_avg(cat, avg_p, smp)
            ist = LiveItemStat(
                name=str(v.get("name") or api),
                api_name=api,
                category=cat,
                tier=_compute_item_tier(cat, avg_p, smp),
                avg_placement=avg_p,
                top4_rate=float(v.get("top4_rate") or 50.0),
                win_rate=float(v.get("win_rate") or 12.0),
                samples=smp,
                pick_rate=round(smp / rec_tot * 100.0, 2),
                bayes_avg=b_avg,
                top_units=holders,
                pro_tier=str(v.get("pro_tier") or ""),
            )
            stats.items_by_api[api] = ist

        # 3. PC TFT 40,000-match per-unit item necessity (mirror minor CN localization aliases cleanly)
        pc_item_aliases = {
            "饮血剑": "汲取剑",
            "窃贼手套": "秘法手套",
            "灭世者的死亡之帽": "班克斯的魔法帽",
            "巨人杀手": "巨人捕手",
            "死亡之刃": "锐利之刃",
            "死亡蔑视": "死亡之蔑",
            "光明版饮血剑": "光明版汲取剑",
            "光明版窃贼手套": "光明版秘法手套",
            "光明版灭世者的死亡之帽": "光明版班克斯的魔法帽",
            "光明版巨人杀手": "光明版巨人捕手",
            "光明版死亡之刃": "光明版锐利之刃",
            "棱彩版冕卫": "光明版冕卫",
        }
        for uname, imap in (raw.get("unit_items") or {}).items():
            u_map = {
                iname: LiveUnitItemStat(
                    item_name=iname,
                    avg_rank=float(st.get("avg_rank") or 4.5),
                    delta=float(st.get("delta") or 0.0),
                    necessity=float(st.get("necessity") or 0.0),
                    play_rate=float(st.get("play_rate") or 0.0),
                )
                for iname, st in imap.items()
            }
            for pc_nm, live_nm in pc_item_aliases.items():
                if pc_nm not in u_map and live_nm in u_map:
                    src_u = u_map[live_nm]
                    u_map[pc_nm] = LiveUnitItemStat(
                        item_name=pc_nm,
                        avg_rank=src_u.avg_rank,
                        delta=src_u.delta,
                        necessity=src_u.necessity,
                        play_rate=src_u.play_rate,
                    )
            stats.unit_items[uname] = u_map
        stats.meta_comp_rows = list(raw.get("meta_comp_rows") or [])
        stats.hotfix_guides = self._pick_newer_hotfix(
            raw.get("hotfix_guides"),
            self._load_local_hotfix_guides(),
        )
        return stats


def build_40k_meta_comps(live: LiveMetaStats, ds) -> List[Any]:
    """Convert 40,000-match (319k boards) KR/EUW/NA/SG2 S19 high-elo rows into rich TeamComp objects."""
    if live and ds:
        live.bind_dataset(ds)
    from data.official_fetcher import _assign_auto_board_positions, sort_comp_members
    from data.sheet_importer import _find_matching_official_comp
    from models import CompMember, TeamComp

    if not live.meta_comp_rows:
        return []

    eq_by_cn = {eq.name: eq.api_name for eq in ds.equips.values() if eq.is_show}
    champ_by_cn = {ch.display_name: ch.api_name for ch in ds.champions.values()}

    tier_map = {"T0": "SS", "T1": "S", "T2": "A", "T3": "B", "Trap": "D"}
    tier_ord = {"SS": 0, "S": 1, "A": 2, "B": 3, "C": 4, "D": 5}
    total_meta_boards = max(1, sum(int(r.get("count") or 0) for r in live.meta_comp_rows))
    comps: List[TeamComp] = []

    for idx, row in enumerate(live.meta_comp_rows):
        count = int(row.get("count") or 0)
        if count < 200:
            continue
        avg_rank = float(row.get("avgRank") or 4.5)
        top4 = float(row.get("top4") or (float(row.get("top4Rate") or 0.5) * 100.0))
        win = float(row.get("top1Rate") or 0.0) * 100.0
        pick_pct = round(count / total_meta_boards * 100.0, 1)
        raw_tier = str(row.get("tier") or "T2")
        raw_units = row.get("units") or []
        seven_cost_survivors = {"洛", "娑娜", "纳什男爵"}
        has_7cost_anchor = any(
            str(u.get("name") or "").strip() in seven_cost_survivors and float(u.get("freq") or 0.0) >= 0.70
            for u in raw_units
        )
        is_survivor_subcluster = (pick_pct < 1.0 and (has_7cost_anchor or top4 >= 65.0)) or (
            has_7cost_anchor and pick_pct < 1.5
        )
        # Drop ultra-tiny (<0.5% pick & <1000 games) 7-cost survivorship micro-clusters (e.g. 663-game
        # 洛 89.8% top4 sub-slice of 安可猫咪金克丝) — they are pure late-game survivorship mirages!
        if is_survivor_subcluster and (pick_pct < 0.5 or count < 1000):
            continue
        # Composite meta tier balancing real winrate/avg AND pick-rate mainstream reliability!
        if raw_tier == "Trap" or avg_rank >= 4.90:
            tier = "D"
        elif is_survivor_subcluster:
            # Ultra-rare 7-cost survivorship sub-clusters (e.g. 0.2% 洛 89.8% top4 or 0.8% 娑娜 63% top4)
            # are end-state highroll snapshots, NOT real game-start winrates — cap tier & keep in Niche!
            tier = "A" if count >= 1500 else "B"
        elif (avg_rank <= 4.32 and pick_pct >= 5.0) or (avg_rank <= 4.43 and pick_pct >= 7.5):
            tier = "SS"
        elif (avg_rank <= 4.45 and pick_pct >= 3.0) or (avg_rank <= 4.25 and pick_pct >= 2.0):
            tier = "S"
        elif avg_rank <= 4.58 and pick_pct >= 1.5:
            tier = "A"
        elif avg_rank < 4.72:
            tier = "B"
        else:
            tier = "C"

        # Resolve units & trim low-frequency (<0.42) 10th-slot aggregate bloat (e.g. 8th 离子火花 拉克丝 0.35 on 7-Spark!)
        unit_apis: List[Tuple[str, Dict[str, Any]]] = []
        seen_u = set()
        for u in raw_units:
            api = str(u.get("api_name") or "").strip()
            if api not in ds.champions:
                unm = str(u.get("name") or "").strip()
                api = champ_by_cn.get(unm, "")
            if not api or api in seen_u or api not in ds.champions:
                continue
            seen_u.add(api)
            unit_apis.append((api, u))

        if len(unit_apis) < 5:
            continue

        # Sort by frequency (main carries first) and cap at realistic 9-unit final board when tail units are low-freq noise
        if len(unit_apis) >= 10:
            unit_apis.sort(
                key=lambda x: (1 if x[1].get("is_mc") else 0, float(x[1].get("freq") or 0.5)),
                reverse=True,
            )
            trimmed = [x for x in unit_apis if x[1].get("is_mc") or float(x[1].get("freq") or 1.0) >= 0.40]
            if len(trimmed) >= 8:
                unit_apis = trimmed[:9]
            else:
                unit_apis = unit_apis[:9]

        # NOTE: Never inherit stale Tencent 官方严选 text, augments, or fake 3-star carry flags!
        # Top 3-4 units with highest avg_items get items displayed (carries + main tank)
        item_holders = sorted(
            unit_apis,
            key=lambda x: (1 if x[1].get("is_mc") else 0, float(x[1].get("avg_items") or 0.0)),
            reverse=True,
        )
        holder_apis = {a for a, u in item_holders[:4] if float(u.get("avg_items") or 0.0) >= 1.1 or u.get("is_mc")}

        members: List[CompMember] = []
        for api, u in unit_apis[:10]:
            items_list: List[str] = []
            locked_list: List[str] = []
            backup_list: List[str] = []

            if api in holder_apis:
                umap = u.get("items") or {}
                if isinstance(umap, dict) and umap:
                    ranked_eq = sorted(
                        umap.items(),
                        key=lambda kv: (float(kv[1].get("play_rate") or 0.0), -float(kv[1].get("avg_rank") or 5.0)),
                        reverse=True,
                    )
                    resolved: List[Tuple[str, Dict[str, Any]]] = []
                    seen_eq: Set[str] = set()
                    for iname, st in ranked_eq:
                        eapi = eq_by_cn.get(iname, "")
                        if eapi and eapi in ds.equips and eapi not in seen_eq:
                            seen_eq.add(eapi)
                            resolved.append((eapi, st))
                    # Never put two non-stacking anti-heal burn items (e.g. 莫雷洛秘典 + 红霸符) in the same unit's primary 3!
                    burn_names = {"莫雷洛秘典", "红霸符", "日炎斗篷"}
                    prim_pairs: List[Tuple[str, Dict[str, Any]]] = []
                    extra_baks: List[str] = []
                    has_burn = False
                    for eapi, st in resolved:
                        enm = ds.equips[eapi].name
                        if len(prim_pairs) < 3:
                            if enm in burn_names:
                                if has_burn:
                                    extra_baks.append(eapi)
                                    continue
                                has_burn = True
                            prim_pairs.append((eapi, st))
                        else:
                            extra_baks.append(eapi)
                    items_list = [e for e, _ in prim_pairs]
                    for e, st in prim_pairs:
                        if float(st.get("play_rate") or 0.0) >= 0.65 or float(st.get("necessity") or 0.0) >= 0.28:
                            locked_list.append(e)
                    backup_list = [e for e in extra_baks if e not in items_list][:3]

            ch = ds.champions[api]
            # STRICT 3-star rule: ONLY 1/2/3-cost reroll units can EVER have 3★ (never 4-cost or 5-cost!)
            is_3 = (ch.cost <= 3) and (bool(u.get("needs_3star")) or (bool(u.get("is_mc")) and ch.cost <= 2))
            members.append(
                CompMember(
                    champion_api=api,
                    row=None,
                    col=None,
                    items=items_list[:3],
                    locked_items=locked_list[:2],
                    backup_items=backup_list[:3],
                    is_three_star=is_3,
                    is_carry=bool(u.get("is_mc")) or len(items_list) >= 2,
                )
            )

        _assign_auto_board_positions(members, ds)
        disp_name = str(row.get("display_name") or row.get("name") or f"S19体系{idx+1}").strip()
        trap_tag = " [慎玩陷阱]" if (raw_tier == "Trap" or avg_rank >= 4.90) else ""

        comp_obj = TeamComp(
            comp_id=f"meta40k_{idx}_{disp_name}",
            name=f"{disp_name}{trap_tag}",
            source="胜率大盘",
            tier=tier,
            members=sort_comp_members(members, ds),
            early_members=[],
            mid_members=[],
            board_pets=[],
            augments_recomm=[],
            augments_replace=[],
            equipment_order=[],
            location_info="",
            early_info="",
            d_time="",
            avg_rank=avg_rank,
            top4_rate=top4,
            win_rate=win,
            pick_rate=pick_pct,
            sample_count=count,
            # Composite meta score: prioritize real avg_rank + win rate while keeping mainstream pick-rate weight
            # Cap score for <1.0% 7-cost survivorship sub-clusters so they never outrank mainstream comps
            sort_score=(
                min(12.0, (4.70 - avg_rank) * 4.0)
                if is_survivor_subcluster
                else (4.70 - avg_rank) * 28.0 + (win - 12.0) * 0.25 + min(10.0, pick_pct * 1.15)
            ),
            is_niche_override=is_survivor_subcluster,
        )
        from data.comp_guides import enrich_comp_guidance
        enrich_comp_guidance(comp_obj, ds, live)
        comps.append(comp_obj)

    # Sort cleanly: SS -> S -> A -> B -> D (traps last), then composite (winrate + pick_rate) descending!
    comps.sort(key=lambda c: (tier_ord.get(c.tier, 4), -c.sort_score, c.avg_rank if c.avg_rank is not None else 9.0))
    return comps


def rank_official_comps_by_meta(official_comps: List[Any], meta_comps: List[Any]) -> List[Any]:
    """Order official curated comps using live 40k meta strength + pick rate, pushing hero-augment niches lower."""
    if not official_comps or not meta_comps:
        return list(official_comps)

    meta_sets = [
        (
            mc,
            {m.champion_api for m in mc.members},
            {m.champion_api for m in mc.members if m.is_carry},
            {m.champion_api for m in mc.members if m.is_carry or len(m.items) >= 2},
        )
        for mc in meta_comps
    ]
    tier_ord = {"SS": 0, "S": 1, "A": 2, "B": 3, "C": 4, "D": 5}
    scored = []
    for idx, oc in enumerate(official_comps):
        is_hero_aug = "强化专属" in oc.name
        oset = {m.champion_api for m in oc.members}
        ocarries = {m.champion_api for m in oc.members if m.is_carry} or {
            m.champion_api for m in oc.members if len(m.items) >= 2
        }
        best_mc = None
        best_ov = 0.0
        for mc, mset, m_primary_carries, m_all_carries in meta_sets:
            # STRICT carry agreement: BOTH comps' actual carries must overlap (prevents e.g. 心之钢EZ
            # with a 0-item splash Jhin from falsely stealing 古典乐·烬's SS winrate stats!)
            primary_hits = len(ocarries & m_primary_carries)
            if primary_hits == 0:
                continue
            inter = len(oset & mset)
            ov = inter / max(1, len(oset | mset))
            # Require strong board overlap (>=5 shared & Jaccard>=0.48), or exact dual primary-carry match with >=4 shared
            if ((inter >= 5 and ov >= 0.48) or (inter >= 4 and primary_hits >= 2)) and ov > best_ov:
                best_ov = ov
                best_mc = mc
        if best_mc is not None and not is_hero_aug:
            # Attach live meta reference stats & aligned tier so Official list badges match real win/pick stats
            if oc.avg_rank is None:
                oc.avg_rank = best_mc.avg_rank
                oc.top4_rate = best_mc.top4_rate
                oc.win_rate = best_mc.win_rate
                oc.pick_rate = best_mc.pick_rate
                oc.sample_count = best_mc.sample_count
            oc.tier = best_mc.tier
            meta_rank_key = (0, tier_ord.get(best_mc.tier, 3), -best_mc.sort_score, idx)
        elif not is_hero_aug:
            # Unplayed / niche official comps with zero match in Master+ 40k pool cannot claim SS/S/A!
            if oc.tier in ("SS", "S", "A"):
                oc.tier = "B"
            meta_rank_key = (1, tier_ord.get(oc.tier, 3), -oc.sort_score, idx)
        else:
            # Hero-augment comps (强化专属) stay cleanly at bottom of Official tab unless searched
            meta_rank_key = (2, tier_ord.get(oc.tier, 3), -oc.sort_score, idx)
        scored.append((meta_rank_key, oc))

    scored.sort(key=lambda x: x[0])
    return [oc for _, oc in scored]


# PC TFT CN Name Aliases (handles minor variant/OCR spelling differences in official PC augments)
PC_TO_LIVE_AUG_ALIASES: Dict[str, str] = {
    "爆点 I": "Drop",
    "爆点 II": "Drop II",
    "拼盘天梯": "羁绊天梯",
    "纹章树": "羁绊树",
    "纹章树+": "羁绊树+",
    "灵活摇摆": "灵活",
    "珠光莲花": "珠光莲花 I",
    "莲华绽放 I": "珠光莲花 I",
    "莲华绽放 II": "珠光莲花 II",
    "透体莲花 I": "珠光莲花 I",
    "透体莲花 II": "珠光莲花 II",
    "水莲花 I": "珠光莲花 I",
    "水莲花 II": "珠光莲花 II",
    "D个痛快": "D个痛快！",
    "嘀嘀街区": "DD街区",
    "嘀嘀街区加强版": "DD街区+",
    "声浪高涨，心跳合拍！": "声浪高涨，心跳合拍",
    "来个好伙计！": "来个好伙计",
}

# Real PC S19 augments present in TFTAcademy PC tier list but omitted from QQ hex.js:
# api_name -> (cn_name, rarity 1/2/3, zh_desc)
MISSING_PC_AUGMENTS_BY_API: Dict[str, Tuple[str, int, str]] = {
    "DA_JeweledLotus_I": ("珠光莲花 I", 2, "你的队伍获得暴击几率和【技能暴击】（技能可以造成暴击）。"),
    "DA_JeweledLotus_II": ("珠光莲花 II", 3, "你的队伍获得高额暴击几率、暴击伤害和【技能暴击】（技能可以造成暴击）。"),
    "DA_BigGrabBag": ("大百宝袋", 2, "获得多件随机基础装备与金币，快速成型关键核心装。"),
    "DA_PandorasItemsIIMinus": ("潘朵拉的装备 II", 2, "回合开始时备战席装备随机重铸，并额外获得基础装备。"),
    "DA_PandorasItemsIIPlusPlus": ("潘朵拉的装备 II++", 2, "回合开始时备战席装备随机重铸，并额外获得多件基础装备。"),
    "DA_Augment19_Manager_ManagementTrackPlus": ("晋升通道+", 2, "管理/经济类强化进阶版（4-2 可选）。"),
}


def lookup_live_augment_stat(aug, live_stats: Optional[LiveMetaStats]) -> Optional[LiveAugmentStat]:
    """100% Pure PC TFT augment lookup (exact official Riot api_name first, then CN name & aliases)."""
    if not live_stats or (not live_stats.augments_by_api and not live_stats.augments_by_name):
        return None
    import re as _re

    # 0. Exact official Riot PC api_name match (99.4% direct zero-drift hit rate!)
    api = str(getattr(aug, "api_name", "") or "").strip()
    if api and api in live_stats.augments_by_api:
        return live_stats.augments_by_api[api]

    amap = live_stats.augments_by_name
    raw = str(getattr(aug, "name", aug) or "").strip()
    if not raw:
        return None
    if raw in amap:
        return amap[raw]
    # 1. Explicit CN alias mapping
    aliased = PC_TO_LIVE_AUG_ALIASES.get(raw)
    if aliased and aliased in amap:
        return amap[aliased]
    no_plus = raw.rstrip("+").strip()
    if no_plus in amap:
        return amap[no_plus]
    aliased_np = PC_TO_LIVE_AUG_ALIASES.get(no_plus)
    if aliased_np and aliased_np in amap:
        return amap[aliased_np]
    # 2. Punctuation-normalized exact match
    norm_raw = _re.sub(r"[\s,，!！?？·•:：]+", "", raw)
    for k, v in amap.items():
        if _re.sub(r"[\s,，!！?？·•:：]+", "", k) == norm_raw:
            return v
    # 3. Roman numeral variations
    base = _re.sub(r"\s*(?:III|II|I|Ⅲ|Ⅱ|Ⅰ)$", "", no_plus).strip()
    if base in amap:
        return amap[base]
    tier = int(getattr(aug, "tier", 0) or 0)
    roman = {1: "I", 2: "II", 3: "III"}.get(tier, "")
    if roman:
        for cand in (f"{base} {roman}", f"{base}{roman}"):
            if cand in amap:
                return amap[cand]
    if not roman and f"{base} I" in amap:
        return amap[f"{base} I"]
    # 4. Single-character localization slip ("金鳞精萃" <-> "金鳞精粹")
    if len(base) >= 4:
        for k, v in amap.items():
            kb = _re.sub(r"\s*(?:III|II|I|\++)$", "", k).strip()
            if len(kb) == len(base):
                diffs = sum(1 for a_c, b_c in zip(base, kb) if a_c != b_c)
                if diffs == 1:
                    return v
    return None


def sync_missing_augments_from_live(ds, live_stats: Optional[LiveMetaStats]) -> int:
    """Bind PC Meta stats to `ds` and backfill real PC S19 augments omitted from QQ hex.js."""
    if not ds or not live_stats:
        return 0
    from models import Augment

    # First bind all PC API-keyed augments & items to official PC Chinese names
    live_stats.bind_dataset(ds)

    existing_apis = {a.api_name for a in ds.augments.values() if a.api_name}
    existing_names = {a.name for a in ds.augments.values() if a.name}
    added = 0
    for api, (cn_name, rarity, desc) in MISSING_PC_AUGMENTS_BY_API.items():
        if api in existing_apis or cn_name in existing_names:
            continue
        if api not in live_stats.augments_by_api:
            continue
        aug = Augment(
            hex_id=api,
            api_name=api,
            name=cn_name,
            tier=rarity,
            description=desc,
            image_url="",
        )
        ds.augments[api] = aug
        st = live_stats.augments_by_api[api]
        st.name = cn_name
        live_stats.augments_by_name[cn_name] = st
        existing_apis.add(api)
        existing_names.add(cn_name)
        added += 1
    return added


def classify_comp_bucket(comp) -> str:
    """Classify any canonical comp into one of 3 clean UI tabs: 'hot' | 'niche' | 'mine'."""
    if comp.source == "我的阵容":
        return "mine"
    if getattr(comp, "is_niche_override", False):
        return "niche"
    if "强化专属" in (comp.name or ""):
        return "niche"
    # Ultra-rare (<1.0%) survivorship-bias sub-clusters from live stats (e.g. 0.2% 7-cost 洛 at 89.8% top4)
    # MUST stay in niche even if a generic override set is_hot_override!
    if comp.source == "胜率大盘" and comp.pick_rate is not None and comp.pick_rate < 1.0:
        return "niche"
    if getattr(comp, "is_hot_override", False):
        return "hot"
    if comp.source in ("表格导入", "每日速报"):
        return "hot"
    # Unplayed comps without live 40k stats belong in niche, never hot!
    if comp.avg_rank is None:
        return "niche"
    # Keep 热门榜 strictly focused on verified SS/S/A playable climbing comps (avg <= 4.55,
    # or <= 4.62 for high-pick >=5% mainstream staples like 编舞师阿狸 so 8% pick staples don't hide in Niche)
    max_hot_avg = 4.62 if (comp.pick_rate is not None and comp.pick_rate >= 5.0) else 4.55
    if comp.avg_rank > max_hot_avg or comp.tier in ("B", "C", "D"):
        return "niche"
    # Low-pick (<1.5%) ultra-rare / survivorship-bias comps (e.g. Lv10 Sona at 0.8% pick) belong in niche, never top of Hot!
    if comp.pick_rate is not None and comp.pick_rate < 1.5:
        return "niche"
    return "hot"


def _apply_daily_hotfix_meta(canonical: List[Any], ds, live_stats: Optional[LiveMetaStats]) -> List[Any]:
    """Apply daily hotfix tier/item/demote corrections & inject brand-new 48h comps from meta_live_guides.json."""
    hf = getattr(live_stats, "hotfix_guides", None) if live_stats else None
    if not isinstance(hf, dict):
        return []

    from data.official_fetcher import _assign_auto_board_positions, sort_comp_members
    from models import CompMember, TeamComp

    eq_by_cn = {eq.name: eq.api_name for eq in ds.equips.values() if eq.is_show}
    champ_by_cn = {ch.display_name: ch.api_name for ch in ds.champions.values()}

    def _resolve_eq(nm: str) -> Optional[str]:
        if nm in eq_by_cn:
            return eq_by_cn[nm]
        for k, v in eq_by_cn.items():
            if nm in k or k in nm:
                return v
        return None

    # 1. Apply daily meta_overrides (tier calibration, sort bonus, BIS item overrides, niche demotion)
    overrides = hf.get("meta_overrides") or []
    _survivor_7costs = {"洛", "娑娜", "纳什男爵"}
    for comp in canonical:
        unames = {ds.champions[m.champion_api].display_name for m in comp.members if m.champion_api in ds.champions}
        is_rare_7cost_row = (
            comp.pick_rate is not None
            and comp.pick_rate < 1.0
            and bool(unames & _survivor_7costs)
        )
        for ov in overrides:
            req = ov.get("units") or []
            if not req or not all(u in unames for u in req):
                continue
            # Never let a mainstream override (e.g. ["金克丝", "悠米"]) hijack an ultra-rare (<1%)
            # 7-cost survivorship sub-cluster unless the override explicitly names that 7-cost unit!
            if is_rare_7cost_row and not (set(req) & _survivor_7costs):
                continue
            excl = ov.get("exclude_units") or []
            if any(eu in unames for eu in excl):
                continue
            if ov.get("display_name"):
                has_sheet_tag = " [表]" in (comp.name or "")
                comp.name = str(ov["display_name"]).strip() + (" [表]" if has_sheet_tag else "")
            if ov.get("tier"):
                comp.tier = str(ov["tier"]).upper()
            if ov.get("sort_bonus") is not None:
                comp.sort_score = float(comp.sort_score or 0.0) + float(ov["sort_bonus"])
            if ov.get("demote_to_niche"):
                comp.is_niche_override = True
            if ov.get("promote_to_hot") and not is_rare_7cost_row:
                comp.is_hot_override = True
            rep_units = ov.get("replace_units") or {}
            if isinstance(rep_units, dict) and rep_units:
                existing_apis = {m.champion_api for m in comp.members}
                changed_u = False
                for m in comp.members:
                    ch = ds.champions.get(m.champion_api)
                    if not ch or ch.display_name not in rep_units:
                        continue
                    dst_nm = str(rep_units[ch.display_name] or "").strip()
                    dst_api = champ_by_cn.get(dst_nm)
                    if dst_api and dst_api not in existing_apis:
                        existing_apis.discard(m.champion_api)
                        m.champion_api = dst_api
                        m.items = []
                        m.locked_items = []
                        m.backup_items = []
                        existing_apis.add(dst_api)
                        changed_u = True
                if changed_u:
                    comp.members = sort_comp_members(comp.members, ds)
                    _assign_auto_board_positions(comp.members, ds)
            item_ov = ov.get("item_overrides") or {}
            if isinstance(item_ov, dict) and item_ov:
                for m in comp.members:
                    ch = ds.champions.get(m.champion_api)
                    if not ch or ch.display_name not in item_ov:
                        continue
                    new_eqs = [e for e in (_resolve_eq(x) for x in item_ov[ch.display_name]) if e]
                    if new_eqs:
                        final_eqs = new_eqs[:3]
                        m.items = final_eqs
                        # Sync locked_items & purge duplicates from backup_items so badges/backups never contradict!
                        kept_locks = [x for x in (m.locked_items or []) if x in final_eqs]
                        m.locked_items = kept_locks or final_eqs[:1]
                        m.backup_items = [b for b in (m.backup_items or []) if b not in final_eqs]
                        m.is_carry = True
            bak_ov = ov.get("backup_overrides") or {}
            if isinstance(bak_ov, dict) and bak_ov:
                for m in comp.members:
                    ch = ds.champions.get(m.champion_api)
                    if not ch or ch.display_name not in bak_ov:
                        continue
                    new_baks = [e for e in (_resolve_eq(x) for x in bak_ov[ch.display_name]) if e and e not in (m.items or [])]
                    if new_baks:
                        m.backup_items = new_baks[:3]
            break

    # 2. Build daily_injected_comps (brand-new 48h hotfix comps not yet split out in 40k sliding stats!)
    canon_unit_sets = [
        {ds.champions[m.champion_api].display_name for m in c.members if m.champion_api in ds.champions}
        for c in canonical
    ]
    injected: List[TeamComp] = []
    for idx, raw_c in enumerate(hf.get("daily_injected_comps") or []):
        name = str(raw_c.get("name") or "").strip()
        if not name:
            continue
        skip_req = raw_c.get("skip_if_present_units") or []
        if skip_req and any(all(u in us for u in skip_req) for us in canon_unit_sets):
            continue
        members: List[CompMember] = []
        seen_u = set()
        for u_spec in raw_c.get("members") or []:
            uname = str(u_spec.get("name") or "").strip()
            explicit_api = str(u_spec.get("api") or "").strip()
            api = explicit_api if (explicit_api and explicit_api in ds.champions) else champ_by_cn.get(uname)
            if not api or api in seen_u:
                continue
            seen_u.add(api)
            ch = ds.champions[api]
            eqs = [e for e in (_resolve_eq(x) for x in (u_spec.get("items") or [])) if e]
            is_3 = bool(u_spec.get("three_star")) and ch.cost <= 3
            members.append(
                CompMember(
                    champion_api=api,
                    items=eqs[:3],
                    locked_items=eqs[:1] if u_spec.get("lock_first") and eqs else [],
                    is_three_star=is_3,
                    is_carry=bool(u_spec.get("carry")) or len(eqs) >= 2,
                )
            )
        if len(members) < 5:
            continue
        _assign_auto_board_positions(members, ds)
        tier = str(raw_c.get("tier") or "S").upper()
        avg_r = float(raw_c["avg_rank"]) if raw_c.get("avg_rank") is not None else None
        top4_r = float(raw_c["top4_rate"]) if raw_c.get("top4_rate") is not None else None
        win_r = float(raw_c["win_rate"]) if raw_c.get("win_rate") is not None else None
        samp_n = int(raw_c["sample_count"]) if raw_c.get("sample_count") is not None else None
        sort_sc = float(raw_c.get("sort_score") or 18.0)

        # Optional PC TFTAcademy signature-augment binding (e.g. 凯南专属「他是电 他是光」)
        sig_aug_nm = str(raw_c.get("signature_augment") or "").strip()
        if sig_aug_nm and live_stats:
            st = lookup_live_augment_stat(sig_aug_nm, live_stats)
            if st and st.tier:
                tier = st.tier
                if st.avg_placement is not None and st.samples > 0:
                    avg_r = st.avg_placement
                    top4_r = st.top4_rate
                    win_r = st.win_rate
                    samp_n = st.samples
                    sort_sc = (4.70 - st.avg_placement) * 28.0 + ((st.win_rate or 12.0) - 12.0) * 0.25
                else:
                    sort_sc = {"SS": 32.0, "S": 24.0, "A": 16.0, "B": 6.0, "C": -6.0, "D": -16.0}.get(st.tier, 8.0)

        # Resolve signature_augment + curated augments list into augments_recomm
        aug_by_nm = {a.name: a.api_name for a in ds.augments.values()}
        inj_augs: List[str] = []
        if sig_aug_nm and sig_aug_nm in aug_by_nm:
            inj_augs.append(aug_by_nm[sig_aug_nm])
        for anm in raw_c.get("augments") or []:
            api_a = aug_by_nm.get(str(anm).strip())
            if api_a and api_a not in inj_augs:
                inj_augs.append(api_a)

        injected.append(
            TeamComp(
                comp_id=f"daily_hotfix_{idx}_{name}",
                name=name,
                source="每日速报",
                tier=tier,
                members=sort_comp_members(members, ds),
                augments_recomm=inj_augs[:6],
                early_info=str(raw_c.get("early_info") or ""),
                d_time=str(raw_c.get("d_time") or ""),
                location_info=str(raw_c.get("location_info") or ""),
                opening_note=str(raw_c.get("opening_note") or ""),
                avg_rank=avg_r,
                top4_rate=top4_r,
                win_rate=win_r,
                pick_rate=float(raw_c["pick_rate"]) if raw_c.get("pick_rate") is not None else None,
                sample_count=samp_n,
                sort_score=sort_sc,
                is_niche_override=bool(raw_c.get("niche")),
                is_hot_override=bool(raw_c.get("hot")),
            )
        )
    return injected


def audit_hero_augment_comps(official_comps: List[Any], ds, live_stats: Optional[LiveMetaStats]) -> None:
    """Calibrate Hero-Augment comps (强化专属) using pure PC TFTAcademy augment tiers (zero JCC stats)."""
    if not live_stats or not live_stats.is_populated:
        return
    live_stats.bind_dataset(ds)
    import re as _re
    pc_tier_sort = {"SS": 32.0, "S": 24.0, "A": 14.0, "B": 4.0, "C": -8.0, "D": -18.0}
    for comp in official_comps:
        if "强化专属" not in (comp.name or ""):
            continue
        sig_aug = None
        for aid in comp.augments_recomm[:2]:
            a = ds.augments.get(aid)
            if a:
                st = lookup_live_augment_stat(a, live_stats)
                if st and st.tier:
                    sig_aug = (a.name, st)
                    break
        if sig_aug is None and comp.opening_note:
            for m_nm in _re.findall(r"符文\[([^\]]+)\]", comp.opening_note):
                st = lookup_live_augment_stat(m_nm, live_stats)
                if st and st.tier:
                    sig_aug = (m_nm, st)
                    break
        if sig_aug is None:
            continue
        aname, st = sig_aug
        comp.tier = st.tier
        comp.avg_rank = None
        comp.top4_rate = None
        comp.win_rate = None
        comp.sample_count = None
        comp.sort_score = pc_tier_sort.get(st.tier, 4.0)
        stg_part = f"（{st.stage_summary}）" if st.stage_summary else ""
        clean_nm = _re.sub(r"\s*\[(?:版本陷阱|慎玩陷阱|神级专属)\]$", "", comp.name).strip()
        if st.tier in ("C", "D"):
            comp.name = f"{clean_nm} [版本陷阱]"
            comp.opening_note = f"⚠️【端游评级偏弱】核心专属「{aname}」当前 PC 端游评级 {st.tier}{stg_part}，非天胡慎拿！"
        elif st.tier in ("SS", "S"):
            comp.name = clean_nm
            comp.opening_note = f"🔥【端游顶级专属】2-1 刷到「{aname}」直接冲！当前 PC 端游评级 {st.tier}{stg_part}！"
        else:
            comp.name = clean_nm
            comp.opening_note = f"核心专属「{aname}」当前 PC 端游评级 {st.tier}{stg_part}，装备对口无同行可玩。"


def _fuse_comp_metadata(dst, src, tag_sheet: bool = False) -> None:
    """Merge rich auxiliary fields from a duplicate official/sheet comp into the canonical comp."""
    if not dst.guide_url and src.guide_url:
        dst.guide_url = src.guide_url
    if not dst.early_members and src.early_members:
        dst.early_members = list(src.early_members)
    if not dst.mid_members and src.mid_members:
        dst.mid_members = list(src.mid_members)
    if not dst.board_pets and src.board_pets:
        dst.board_pets = list(src.board_pets)
    if not dst.equipment_order and src.equipment_order:
        dst.equipment_order = list(src.equipment_order)
    if not dst.augments_recomm and src.augments_recomm:
        dst.augments_recomm = list(src.augments_recomm)
    if not dst.augments_replace and src.augments_replace:
        dst.augments_replace = list(src.augments_replace)
    if tag_sheet:
        # Preserve user's imported weekly sheet note & mark cleanly without spawning a duplicate row
        if src.opening_note and len(src.opening_note.strip()) >= 8:
            dst.opening_note = src.opening_note.strip()
        if src.early_info and not dst.early_info:
            dst.early_info = src.early_info
        if src.d_time and not dst.d_time:
            dst.d_time = src.d_time
        if "[表]" not in dst.name:
            dst.name = f"{dst.name} [表]"


def merge_and_deduplicate_comps(
    meta_comps: List[Any],
    official_comps: List[Any],
    sheet_comps: List[Any],
    custom_comps: List[Any],
    ds,
    live_stats: Optional[LiveMetaStats],
) -> List[Any]:
    """Fuse Meta-40K + Official + Imported Sheet into ONE zero-duplicate canonical comp list!

    - Every Meta-40K comp keeps live hourly stats & absorbs matching Official / Sheet metadata.
    - All Hero-Augment comps (强化专属) are dynamically live-audited against real Master+ augment stats.
    - Unique Sheet comps & user Custom comps are always preserved cleanly.
    """
    import copy as _copy
    tier_ord = {"SS": 0, "S": 1, "A": 2, "B": 3, "C": 4, "D": 5}

    off_work = [_copy.deepcopy(c) for c in (official_comps or [])]
    audit_hero_augment_comps(off_work, ds, live_stats)

    canonical: List[Any] = list(meta_comps or [])
    canon_sigs: List[Tuple[set, set, set]] = []
    for c in canonical:
        uset = {m.champion_api for m in c.members if m.champion_api in ds.champions}
        p_carries = {m.champion_api for m in c.members if m.is_carry and m.champion_api in ds.champions}
        a_carries = {m.champion_api for m in c.members if (m.is_carry or m.items) and m.champion_api in ds.champions}
        canon_sigs.append((uset, p_carries or a_carries, a_carries or uset))

    def _find_canonical_match(cand) -> Optional[Any]:
        cset = {m.champion_api for m in cand.members if m.champion_api in ds.champions}
        cp = {m.champion_api for m in cand.members if m.is_carry and m.champion_api in ds.champions}
        ca = {m.champion_api for m in cand.members if (m.is_carry or m.items) and m.champion_api in ds.champions}
        c_carries = cp or ca
        best_c = None
        best_score = 0.0
        for dst, (uset, up, ua) in zip(canonical, canon_sigs):
            if "强化专属" in (dst.name or ""):
                continue
            inter = len(cset & uset)
            ov = inter / max(1, len(cset | uset))
            p_hit = len(c_carries & up)
            a_hit = len(ca & ua)
            # Duplicate archetype when: strong board overlap with carry match, OR exact dual-carry match
            is_match = (
                (inter >= 5 and ov >= 0.45 and (p_hit >= 1 or a_hit >= 2))
                or (inter >= 4 and ov >= 0.35 and (p_hit >= 2 or (p_hit >= 1 and a_hit >= 2)))
                or (ov >= 0.62 and a_hit >= 1)
            )
            if is_match and (ov + p_hit * 0.15) > best_score:
                best_score = ov + p_hit * 0.15
                best_c = dst
        return best_c

    # 1. Fuse imported weekly sheet comps into canonical entries (only keep genuinely new ones as separate rows!)
    unique_sheets: List[Any] = []
    for sc in (sheet_comps or []):
        sc_copy = _copy.deepcopy(sc)
        hit = _find_canonical_match(sc_copy)
        if hit is not None:
            _fuse_comp_metadata(hit, sc_copy, tag_sheet=True)
        else:
            unique_sheets.append(sc_copy)

    # 2. ZERO Tencent 官方严选 comps! Comps come purely from:
    #    40k Live Master+ PC stats + Daily UP主 Hotfix Feed + User Weekly Sheet + User Custom Comps.
    # 3. Apply daily hotfix overrides (tier calibration, BIS item overrides, promote/demote) & inject 48h new comps!
    daily_injected = _apply_daily_hotfix_meta(canonical, ds, live_stats)
    canonical_plus = canonical + daily_injected
    canonical_plus.sort(
        key=lambda c: (
            0 if classify_comp_bucket(c) == "hot" else 1,
            tier_ord.get(c.tier, 4),
            -float(c.sort_score or 0.0),
            c.avg_rank if c.avg_rank is not None else 4.35,
        )
    )

    # Final unified ordering: Custom comps -> Unique sheet comps -> Live+Daily-calibrated Meta comps
    merged = list(custom_comps or []) + unique_sheets + canonical_plus
    return merged
