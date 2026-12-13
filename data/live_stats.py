"""Live S19 Meta Statistics Fetcher & Local Cache (Augments, Artifacts, Radiants & Unit Item Necessity).

Fetches openly served public S19 high-elo aggregate snapshots (zero auth required):
1. MaomiTFT S19 Master+ rolling snapshot (augments per-stage S/A/B/C/D tiers, avg_placement,
   top4_rate, win_rate, samples; plus all 31 Artifacts & 36 Radiants with live top_units holders).
2. MaomiTFT PC TFT S19 40,000-match per-unit item statistics (avg_rank, delta, necessity, play_rate)
   used to distinguish unreplaceable locked BIS items (like Kayle's Guinsoo) from flexible replacements.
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

MAOMI_JCC_CURRENT_URL = "https://api.maomitft.com/live/jcc/current.json"
MAOMI_JCC_BASE_URL = "https://api.maomitft.com/live/jcc/"
MAOMI_TFT_S19_LIVE_URL = "https://api.maomitft.com/live/output/tft_s19_pbe_preview_generation.json"
MAOMI_TFT_S19_URL = "https://maomitft.com/data/s19/tft_s19_pbe_preview_generation.json"
HOTFIX_GUIDES_URLS = (
    "https://cdn.jsdelivr.net/gh/maomaousst-spec/tft-s19-assistant@main/meta_live_guides.json",
    "https://raw.githubusercontent.com/maomaousst-spec/tft-s19-assistant/main/meta_live_guides.json",
)


@dataclass
class LiveAugmentStat:
    name: str
    tier: str                   # S / A / B / C / D (derived from live data)
    avg_placement: float
    top4_rate: float            # 0..100
    win_rate: float             # 0..100
    samples: int
    stage_summary: str = ""     # e.g. "2-1:S(3.49) 3-2:A(4.12)"


@dataclass
class LiveItemHolderStat:
    unit_name: str
    samples: int
    avg_placement: float
    top4_rate: float            # 0..100


@dataclass
class LiveItemStat:
    name: str
    category: str               # artifact | radiant | combined | emblem
    tier: str                   # SS / S / A / B / C
    avg_placement: float
    top4_rate: float            # 0..100
    win_rate: float             # 0..100
    samples: int
    pick_rate: float = 0.0      # 0..100 (% of high-elo boards carrying this item)
    bayes_avg: float = 4.50     # Empirical-Bayes shrinkage avg (prevents low-pick-rate outliers from hitting SS!)
    top_units: List[LiveItemHolderStat] = field(default_factory=list)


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
    record_count: int = 0
    pc_match_count: int = 0
    augments_by_name: Dict[str, LiveAugmentStat] = field(default_factory=dict)
    items_by_name: Dict[str, LiveItemStat] = field(default_factory=dict)
    unit_items: Dict[str, Dict[str, LiveUnitItemStat]] = field(default_factory=dict)
    meta_comp_rows: List[Dict[str, Any]] = field(default_factory=list)
    hotfix_guides: Dict[str, Any] = field(default_factory=dict)

    @property
    def is_populated(self) -> bool:
        return bool(self.augments_by_name or self.items_by_name)

    @property
    def summary_badge(self) -> str:
        if not self.is_populated:
            return "本地规则估算（离线）"
        parts = []
        if self.patch_label:
            parts.append(self.patch_label)
        if self.record_count:
            parts.append(f"{self.record_count:,}场高分段实时统计")
        if self.pc_match_count:
            parts.append(f"{self.pc_match_count:,}局PC出装统计")
        return " · ".join(parts) if parts else "实时大数据"


def _bayes_item_avg(category: str, avg_p: float, samples: int) -> float:
    """Empirical Bayes shrinkage toward category mean so rare 0.3% gimmick items don't outrank core BIS items."""
    priors = {
        "artifact": (350.0, 4.45),
        "radiant":  (150.0, 4.25),
        "emblem":   (250.0, 4.20),
        "combined": (1500.0, 4.25),
    }
    pn, pavg = priors.get(category, (300.0, 4.40))
    return round((samples * avg_p + pn * pavg) / max(1.0, samples + pn), 3)


def _compute_item_tier(category: str, avg_p: float, samples: int) -> str:
    if samples < 15:
        return "B" if avg_p <= 4.35 else "C"
    b = _bayes_item_avg(category, avg_p, samples)
    if category == "radiant":
        if b <= 3.62 and samples >= 180:
            return "SS"
        if b <= 3.92:
            return "S"
        if b <= 4.18:
            return "A"
        if b <= 4.40:
            return "B"
        return "C"
    if category == "emblem":
        if b <= 3.65 and samples >= 400:
            return "SS"
        if b <= 3.92:
            return "S"
        if b <= 4.18:
            return "A"
        if b <= 4.40:
            return "B"
        return "C"
    if category == "artifact":
        # Strict pick-volume gate for SS/S so 0.3% ultra-niche picks (e.g. Talisman n=188) stay honestly in A!
        if b <= 3.95 and samples >= 500:
            return "SS"
        if b <= 4.20 and samples >= 320:
            return "S"
        if b <= 4.38:
            return "A"
        if b <= 4.55:
            return "B"
        return "C"
    # Combined / craftable items
    if b <= 3.92 and samples >= 3500:
        return "SS"
    if b <= 4.10 and samples >= 2000:
        return "S"
    if b <= 4.26:
        return "A"
    if b <= 4.42:
        return "B"
    return "C"


def _compute_augment_tier(avg_p: float, best_raw_tier: str, samples: int) -> str:
    # Apply gentle Bayesian shrinkage (K=45, prior=4.45) so tiny-sample outliers (e.g. n=30) don't inflate to SS,
    # while real dominant low-sample S19 augments (e.g. 他是电 他是光 2.57 @ n=176) aren't stuck at Maomi's unrated 'B'!
    b = (avg_p * max(samples, 1) + 4.45 * 45.0) / (max(samples, 1) + 45.0)
    t = best_raw_tier.upper().strip()
    if t == "S" and b <= 3.75 and samples >= 120:
        return "SS"
    # Ignore Maomi's unrated placeholder 'B' when empirical Bayesian avg strongly contradicts it
    if t == "B" and samples >= 50 and (b <= 4.12 or b >= 4.88):
        t = ""
    if t in ("SS", "S", "A", "B", "C", "D"):
        return t
    if b <= 3.72 and samples >= 120:
        return "SS"
    if b <= 4.10:
        return "S"
    if b <= 4.34:
        return "A"
    if b <= 4.60:
        return "B"
    if b <= 4.88:
        return "C"
    return "D"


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
            if isinstance(raw, dict) and raw.get("augments"):
                return self._parse_payload(raw)
        except Exception:
            pass
        return None

    def load(self, force_refresh: bool = False) -> LiveMetaStats:
        if not force_refresh and self.cache_file.exists():
            age = time.time() - self.cache_file.stat().st_mtime
            if age < self.cache_ttl:
                cached = self._read_cache()
                if cached.is_populated:
                    return cached

        try:
            payload = self._fetch_online()
            if payload and (payload.get("augments") or payload.get("items")):
                self.cache_file.write_text(
                    json.dumps(payload, ensure_ascii=False),
                    encoding="utf-8",
                )
                return self._parse_payload(payload)
        except Exception:
            pass

        if self.cache_file.exists():
            return self._read_cache()
        return LiveMetaStats()

    def _read_cache(self) -> LiveMetaStats:
        try:
            raw = json.loads(self.cache_file.read_text(encoding="utf-8"))
            return self._parse_payload(raw)
        except Exception:
            return LiveMetaStats()

    def _fetch_online(self) -> Dict[str, Any]:
        out: Dict[str, Any] = {
            "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
            "patch_label": "",
            "record_count": 0,
            "pc_match_count": 0,
            "augments": {},
            "items": {},
            "unit_items": {},
            "meta_comp_rows": [],
        }

        # 1. Fetch live Master+ augment + artifact/radiant stats snapshot
        try:
            rc = requests.get(MAOMI_JCC_CURRENT_URL, headers=HEADERS, timeout=10)
            if rc.status_code == 200:
                cur = rc.json()
                stats_rel = cur.get("stats") or f"generations/{cur.get('generation')}/jcc_stats_snapshot.json"
                rs = requests.get(MAOMI_JCC_BASE_URL + stats_rel, headers=HEADERS, timeout=15)
                if rs.status_code == 200:
                    snap = rs.json()
                    out["patch_label"] = str(snap.get("patch_display") or snap.get("patch") or "S19")
                    out["record_count"] = int(snap.get("record_count") or 0)

                    # Aggregate per-stage augment rows by name
                    aug_groups: Dict[str, List[Dict[str, Any]]] = {}
                    for row in snap.get("augments") or []:
                        nm = str(row.get("name") or "").strip()
                        if not nm:
                            continue
                        aug_groups.setdefault(nm, []).append(row)

                    tier_rank = {"SS": 5, "S": 4, "A": 3, "B": 2, "C": 1, "D": 0}
                    for nm, rows in aug_groups.items():
                        all_rows = [x for x in rows if str(x.get("round") or "").lower() == "all"]
                        stage_rows = [x for x in rows if str(x.get("round") or "").lower() != "all"]

                        if all_rows:
                            ar = all_rows[0]
                            tot_n = int(ar.get("samples") or 0)
                            avg_p = float(ar.get("avg_placement") or 4.5)
                            top4 = float(ar.get("top4_rate") or 0.5) * 100.0
                            win = float(ar.get("win_rate") or 0.12) * 100.0
                            raw_t = str(ar.get("tier") or "") if ar.get("rated", True) is not False else ""
                        else:
                            src_rows = stage_rows or rows
                            tot_n = sum(int(x.get("samples") or 0) for x in src_rows)
                            if tot_n <= 0:
                                continue
                            avg_p = sum(float(x.get("avg_placement") or 4.5) * int(x.get("samples") or 0) for x in src_rows) / tot_n
                            top4 = sum(float(x.get("top4_rate") or 0.5) * int(x.get("samples") or 0) for x in src_rows) / tot_n * 100.0
                            win = sum(float(x.get("win_rate") or 0.12) * int(x.get("samples") or 0) for x in src_rows) / tot_n * 100.0
                            rated_rows = [x for x in src_rows if x.get("rated") and x.get("tier")]
                            best_row = max(rated_rows, key=lambda x: int(x.get("samples") or 0)) if rated_rows else max(src_rows, key=lambda x: int(x.get("samples") or 0))
                            raw_t = str(best_row.get("tier") or "")

                        if tot_n <= 0:
                            continue
                        tier = _compute_augment_tier(avg_p, raw_t, tot_n)

                        stage_bits = []
                        for sr in sorted(stage_rows, key=lambda x: str(x.get("round") or "")):
                            rn = str(sr.get("round") or "")
                            sn = int(sr.get("samples") or 0)
                            if rn and sn >= 20:
                                st = str(sr.get("tier") or _compute_augment_tier(float(sr.get("avg_placement") or 4.5), "", sn))
                                stage_bits.append(f"{rn}:{st}({float(sr.get('avg_placement') or 4.5):.2f})")

                        out["augments"][nm] = {
                            "tier": tier,
                            "avg_placement": round(avg_p, 2),
                            "top4_rate": round(top4, 1),
                            "win_rate": round(win, 1),
                            "samples": tot_n,
                            "stage_summary": " ".join(stage_bits[:3]),
                            "tier_ord": tier_rank.get(tier, 1),
                        }

                    # Extract items (artifacts, radiants, combined, emblems)
                    for it in (snap.get("entities") or {}).get("items") or []:
                        nm = str(it.get("name") or "").strip()
                        if not nm:
                            continue
                        cat = str(it.get("category") or "")
                        samples = int(it.get("samples") or 0)
                        avg_p = float(it.get("avg_placement") or 4.5)
                        top4 = float(it.get("top4_rate") or 0.5) * 100.0
                        win = float(it.get("win_rate") or 0.12) * 100.0
                        holders = []
                        for hu in (it.get("top_units") or [])[:8]:
                            un = str(hu.get("name") or "").strip()
                            if not un:
                                continue
                            holders.append({
                                "unit_name": un,
                                "samples": int(hu.get("samples") or 0),
                                "avg_placement": round(float(hu.get("avg_placement") or 4.5), 2),
                                "top4_rate": round(float(hu.get("top4_rate") or 0.5) * 100.0, 1),
                            })
                        out["items"][nm] = {
                            "category": cat,
                            "tier": _compute_item_tier(cat, avg_p, samples),
                            "avg_placement": round(avg_p, 2),
                            "top4_rate": round(top4, 1),
                            "win_rate": round(win, 1),
                            "samples": samples,
                            "top_units": holders,
                        }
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
        for nm, v in (raw.get("augments") or {}).items():
            avg_p_a = float(v.get("avg_placement") or 4.5)
            smp_a = int(v.get("samples") or 0)
            stats.augments_by_name[nm] = LiveAugmentStat(
                name=nm,
                tier=_compute_augment_tier(avg_p_a, str(v.get("tier") or ""), smp_a),
                avg_placement=avg_p_a,
                top4_rate=float(v.get("top4_rate") or 50.0),
                win_rate=float(v.get("win_rate") or 12.0),
                samples=smp_a,
                stage_summary=str(v.get("stage_summary") or ""),
            )
        rec_tot = max(1, stats.record_count)
        for nm, v in (raw.get("items") or {}).items():
            holders = [
                LiveItemHolderStat(
                    unit_name=str(h.get("unit_name") or ""),
                    samples=int(h.get("samples") or 0),
                    avg_placement=float(h.get("avg_placement") or 4.5),
                    top4_rate=float(h.get("top4_rate") or 50.0),
                )
                for h in (v.get("top_units") or [])
            ]
            cat = str(v.get("category") or "")
            avg_p = float(v.get("avg_placement") or 4.5)
            smp = int(v.get("samples") or 0)
            b_avg = _bayes_item_avg(cat, avg_p, smp)
            stats.items_by_name[nm] = LiveItemStat(
                name=nm,
                category=cat,
                tier=_compute_item_tier(cat, avg_p, smp),
                avg_placement=avg_p,
                top4_rate=float(v.get("top4_rate") or 50.0),
                win_rate=float(v.get("win_rate") or 12.0),
                samples=smp,
                pick_rate=round(smp / rec_tot * 100.0, 2),
                bayes_avg=b_avg,
                top_units=holders,
            )
        # Mirror JCC/Maomi item names to official PC TFT Chinese names so Equip Search & Artifact/Radiant OCR
        # never miss high-sample core items (饮血剑/窃贼手套/死亡之帽/巨人杀手/死亡之刃/死亡蔑视/棱彩版冕卫 等)!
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
        for pc_nm, live_nm in pc_item_aliases.items():
            if pc_nm not in stats.items_by_name and live_nm in stats.items_by_name:
                src_st = stats.items_by_name[live_nm]
                stats.items_by_name[pc_nm] = LiveItemStat(
                    name=pc_nm,
                    category=src_st.category,
                    tier=src_st.tier,
                    avg_placement=src_st.avg_placement,
                    top4_rate=src_st.top4_rate,
                    win_rate=src_st.win_rate,
                    samples=src_st.samples,
                    pick_rate=src_st.pick_rate,
                    bayes_avg=src_st.bayes_avg,
                    top_units=list(src_st.top_units),
                )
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
        # Composite meta tier balancing real winrate/avg AND pick-rate mainstream reliability!
        if raw_tier == "Trap" or avg_rank >= 4.90:
            tier = "D"
        elif (avg_rank <= 4.32 and pick_pct >= 5.0) or (avg_rank <= 4.43 and pick_pct >= 7.5):
            tier = "SS"
        elif (avg_rank <= 4.45 and pick_pct >= 3.0) or (avg_rank <= 4.25 and pick_pct >= 2.0) or (avg_rank <= 3.65 and count >= 1500):
            tier = "S"
        elif avg_rank <= 4.58 and pick_pct >= 1.5:
            tier = "A"
        elif avg_rank < 4.72:
            tier = "B"
        else:
            tier = "C"

        # Resolve units & trim low-frequency (<0.42) 10th-slot aggregate bloat (e.g. 8th 离子火花 拉克丝 0.35 on 7-Spark!)
        raw_units = row.get("units") or []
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
            sort_score=(4.70 - avg_rank) * 28.0 + (win - 12.0) * 0.25 + min(10.0, pick_pct * 1.15),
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


# PC TFT (QQ hex.js) <-> Live High-Elo Snapshot (JCC/Maomi) Augment Name Aliases
PC_TO_LIVE_AUG_ALIASES: Dict[str, str] = {
    "C位的觉悟": "核心位的觉悟",
    "Drop": "爆点 I",
    "Drop II": "爆点 II",
    "一二二三": "一，二，三",
    "窃贼帮派": "秘法帮派",
    "窃贼帮派 II": "秘法帮派 II",
    "窃贼帮派 II+": "秘法帮派 II+",
    "窃贼帮派 II++": "秘法帮派 II++",
    "金字塔计划，等级3": "金字塔骗局，等级3",
    "DD街区": "嘀嘀街区",
    "DD街区+": "嘀嘀街区加强版",
    "D个痛快！": "嘀个痛快！ I",
    "D个痛快": "嘀个痛快！ I",
    "8级D干的传说": "8级嘀干的传说",
    "作弊代码II": "作弊码 II",
    "作弊代码 II": "作弊码 II",
    "声浪高涨，心跳合拍": "声浪高涨，心跳合拍！",
    "来个好伙计": "来个好伙计！",
    "五杀炫彩巡回+": "棱彩巡演：五杀乐队+",
    "离子火花棱彩巡回+": "棱彩巡演：离子火花+",
    "灵活": "灵活摇摆",
    "羁绊天梯": "拼盘天梯",
    "羁绊树": "纹章树",
    "羁绊树+": "纹章树+",
    "珠光莲花": "珠光莲花 I",
    "莲华绽放 I": "珠光莲花 I",
    "莲华绽放 II": "珠光莲花 II",
    "透体莲花 I": "珠光莲花 I",
    "透体莲花 II": "珠光莲花 II",
    "水莲花 I": "珠光莲花 I",
    "水莲花 II": "珠光莲花 II",
}

# Real S19 augments omitted from QQ hex.js: name -> (tier 1/2/3, en_name, zh_desc)
MISSING_AUGMENT_METADATA: Dict[str, Tuple[int, str, str]] = {
    "珠光莲花 I": (2, "Jeweled Lotus I", "你的队伍获得暴击几率和【技能暴击】（技能可以造成暴击）。"),
    "珠光莲花 II": (3, "Jeweled Lotus II", "你的队伍获得高额暴击几率、暴击伤害和【技能暴击】（技能可以造成暴击）。"),
    "大百宝袋": (2, "Big Grab Bag", "获得多件随机基础装备与金币，快速成型关键装备。"),
    "蘑菇大礼包 II": (2, "Mushroom Bundle II", "获得免费刷新次数与额外资源（高分段样本偏弱，慎拿）。"),
    "潘朵拉的装备 II": (2, "Pandoras Items II", "回合开始时备战席装备随机重铸，并额外获得装备。"),
    "潘朵拉的装备 II++": (2, "Pandoras Items II++", "回合开始时备战席装备随机重铸，并额外获得多件装备。"),
    "交给运气": (2, "Leave It To Chance", "随机收益型强化符文。"),
    "获得28金币": (2, "Gain 28 Gold", "立刻获得28金币（纯经济起步）。"),
    "投资策略 I": (2, "Investment Strategy I", "按金币利息为弈子提供永久生命值与攻击加成。"),
}


def lookup_live_augment_stat(aug, live_stats: Optional[LiveMetaStats]) -> Optional[LiveAugmentStat]:
    """Unified PC <-> Live high-elo augment lookup used by OCR rating, comp guides, and Tier Board."""
    if not live_stats or not live_stats.augments_by_name:
        return None
    import re as _re
    amap = live_stats.augments_by_name
    raw = str(getattr(aug, "name", aug) or "").strip()
    if not raw:
        return None
    if raw in amap:
        return amap[raw]
    # 1. Explicit PC <-> Live alias mapping
    aliased = PC_TO_LIVE_AUG_ALIASES.get(raw)
    if aliased and aliased in amap:
        return amap[aliased]
    no_plus = raw.rstrip("+").strip()
    if no_plus in amap:
        return amap[no_plus]
    aliased_np = PC_TO_LIVE_AUG_ALIASES.get(no_plus)
    if aliased_np and aliased_np in amap:
        return amap[aliased_np]
    # 2. Punctuation-normalized exact match ("声浪高涨，心跳合拍" <-> "声浪高涨，心跳合拍！")
    norm_raw = _re.sub(r"[\s,，!！?？·•:：]+", "", raw)
    for k, v in amap.items():
        if _re.sub(r"[\s,，!！?？·•:：]+", "", k) == norm_raw:
            return v
    # 3. Roman numeral variations ("电火花" tier 2 -> "电火花 II", "剑之工匠 II" -> "剑之工匠")
    base = _re.sub(r"\s*(?:III|II|I|Ⅲ|Ⅱ|Ⅰ)$", "", no_plus).strip()
    if base in amap:
        return amap[base]
    tier = int(getattr(aug, "tier", 0) or 0)
    roman = {1: "I", 2: "II", 3: "III"}.get(tier, "")
    if roman:
        for cand in (f"{base} {roman}", f"{base}{roman}"):
            if cand in amap:
                return amap[cand]
    # Also check base + I if no Roman suffix exists on aug
    if not roman and f"{base} I" in amap:
        return amap[f"{base} I"]
    # 4. Single-character localization slip ("金鳞精萃" <-> "金鳞精粹", "8级D干的传说" <-> "8级嘀干的传说")
    if len(base) >= 4:
        for k, v in amap.items():
            kb = _re.sub(r"\s*(?:III|II|I|\++)$", "", k).strip()
            if len(kb) == len(base):
                diffs = sum(1 for a_c, b_c in zip(base, kb) if a_c != b_c)
                if diffs == 1:
                    return v
    return None


def sync_missing_augments_from_live(ds, live_stats: Optional[LiveMetaStats]) -> int:
    """Backfill real S19 augments missing from QQ hex.js (e.g. 珠光莲花 I / II, 大百宝袋) into ds.augments."""
    if not ds or not live_stats or not live_stats.augments_by_name:
        return 0
    from models import Augment
    import re as _re

    # Collect all live augment names already matched by an existing PC ds.augment (prevents duplicates!)
    covered_live: set = set()
    existing_names: set = set()
    for a in ds.augments.values():
        existing_names.add(a.name)
        st = lookup_live_augment_stat(a, live_stats)
        if st:
            covered_live.add(st.name)
    # Also mark all alias targets as covered if their PC counterpart already exists
    for pc_nm, lv_nm in PC_TO_LIVE_AUG_ALIASES.items():
        if pc_nm in existing_names:
            covered_live.add(lv_nm)

    added = 0
    for nm, st in live_stats.augments_by_name.items():
        if nm in existing_names or nm in covered_live:
            continue
        # Only backfill real active S19 augments with meaningful high-elo sample volume (or known meta entries)
        if st.samples < 80 and nm not in MISSING_AUGMENT_METADATA:
            continue
        meta = MISSING_AUGMENT_METADATA.get(nm)
        if meta:
            tier, en_name, desc = meta
        else:
            # Infer rarity tier cleanly from trailing Roman numeral / keywords
            if nm.endswith("III") or "棱彩" in nm or "之冕" in nm:
                tier = 3
            elif nm.endswith("II") or nm.endswith("II+") or nm.endswith("II++"):
                tier = 2
            elif nm.endswith("I"):
                tier = 1
            else:
                tier = 2
            en_name = ""
            desc = f"S19 实时高分段强化符文（{st.samples:,}场大师+实测 · 均排 {st.avg_placement:.2f} · 前四 {st.top4_rate:.1f}%）。"
        safe_key = (
            f"DA_{en_name.replace(' ', '')}"
            if en_name
            else "LIVE_AUG_" + _re.sub(r"[^0-9A-Za-z\u4e00-\u9fff]+", "_", nm).strip("_")
        )
        aug = Augment(
            hex_id=safe_key,
            api_name=safe_key,
            name=nm,
            tier=tier,
            description=desc,
            image_url="",
        )
        ds.augments[safe_key] = aug
        existing_names.add(nm)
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
    if getattr(comp, "is_hot_override", False):
        return "hot"
    if comp.source in ("表格导入", "每日速报"):
        return "hot"
    # Unplayed comps without live 40k stats belong in niche, never hot!
    if comp.avg_rank is None:
        return "niche"
    # Keep 热门榜 strictly focused on verified SS/S/A playable climbing comps (avg <= 4.55)
    if comp.avg_rank > 4.55 or comp.tier in ("B", "C", "D"):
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
    for comp in canonical:
        unames = {ds.champions[m.champion_api].display_name for m in comp.members if m.champion_api in ds.champions}
        for ov in overrides:
            req = ov.get("units") or []
            if not req or not all(u in unames for u in req):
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
            if ov.get("promote_to_hot"):
                comp.is_hot_override = True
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
    injected: List[TeamComp] = []
    for idx, raw_c in enumerate(hf.get("daily_injected_comps") or []):
        name = str(raw_c.get("name") or "").strip()
        if not name:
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

        # Optional live signature-augment binding (e.g. 凯南专属「他是电 他是光」 auto-updates live stats!)
        sig_aug_nm = str(raw_c.get("signature_augment") or "").strip()
        if sig_aug_nm and live_stats:
            st = lookup_live_augment_stat(sig_aug_nm, live_stats)
            if st:
                tier = st.tier
                avg_r = st.avg_placement
                top4_r = st.top4_rate
                win_r = st.win_rate
                samp_n = st.samples
                sort_sc = (4.70 - st.avg_placement) * 28.0 + (st.win_rate - 12.0) * 0.25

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
    """Dynamically calibrate every Hero-Augment comp (强化专属) using live Master+ augment stats!

    Replaces Tencent's stale hardcoded 'A' rating with real live SS/S/A/B/C/D + avg/top4/win/samples,
    so e.g. 凯南强化专属 (3.21 / 71.7%) rises to SS while 伊莉丝齿痕 (6.29 / 19.7%) is flagged D trap.
    """
    if not live_stats or not live_stats.is_populated:
        return
    import re as _re
    for comp in official_comps:
        if "强化专属" not in (comp.name or ""):
            continue
        sig_aug = None
        # 1. Check first recommended augment (always the signature hero/trait augment in official data)
        for aid in comp.augments_recomm[:2]:
            a = ds.augments.get(aid)
            if a:
                st = lookup_live_augment_stat(a, live_stats)
                if st:
                    sig_aug = (a.name, st)
                    break
        # 2. Fallback: extract first 符文[...] from opening_note
        if sig_aug is None and comp.opening_note:
            for m_nm in _re.findall(r"符文\[([^\]]+)\]", comp.opening_note):
                st = lookup_live_augment_stat(m_nm, live_stats)
                if st:
                    sig_aug = (m_nm, st)
                    break
        if sig_aug is None:
            continue
        aname, st = sig_aug
        comp.tier = st.tier
        comp.avg_rank = st.avg_placement
        comp.top4_rate = st.top4_rate
        comp.win_rate = st.win_rate
        comp.sample_count = st.samples
        comp.sort_score = (4.70 - st.avg_placement) * 28.0 + (st.win_rate - 12.0) * 0.25
        # Keep clean display name without piling duplicate tags
        clean_nm = _re.sub(r"\s*\[(?:版本陷阱|慎玩陷阱|神级专属)\]$", "", comp.name).strip()
        if st.avg_placement >= 4.95:
            comp.name = f"{clean_nm} [版本陷阱]"
            comp.opening_note = (
                f"⚠️【实时监测陷阱】核心专属「{aname}」当前均排 {st.avg_placement:.2f} · 前四仅 {st.top4_rate:.1f}%（{st.samples}场），版本偏弱慎拿！"
            )
        elif st.tier in ("SS", "S"):
            comp.name = clean_nm
            comp.opening_note = (
                f"🔥【实时监测神级专属】刷到「{aname}」直接拿！当前均排 {st.avg_placement:.2f} · 前四 {st.top4_rate:.1f}% · 吃鸡 {st.win_rate:.1f}%（{st.samples}场）！"
            )
        else:
            comp.name = clean_nm
            comp.opening_note = (
                f"核心专属「{aname}」当前实测均排 {st.avg_placement:.2f} · 前四 {st.top4_rate:.1f}%（{st.samples}场），装备对口无同行可偷分。"
            )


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
