"""Live S19 Meta Statistics Fetcher & Local Cache (Augments, Artifacts, Radiants & Unit Item Necessity).

Fetches openly served public S19 high-elo aggregate snapshots (zero auth required):
1. MaomiTFT S19 Master+ rolling snapshot (augments per-stage S/A/B/C/D tiers, avg_placement,
   top4_rate, win_rate, samples; plus all 31 Artifacts & 36 Radiants with live top_units holders).
2. MaomiTFT PC TFT S19 40,000-match per-unit item statistics (avg_rank, delta, necessity, play_rate)
   used to distinguish unreplaceable locked BIS items (like Kayle's Guinsoo) from flexible replacements.
"""
from __future__ import annotations

import json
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
MAOMI_TFT_S19_URL = "https://maomitft.com/data/s19/tft_s19_pbe_preview_generation.json"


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
    patch_label: str = ""
    record_count: int = 0
    pc_match_count: int = 0
    augments_by_name: Dict[str, LiveAugmentStat] = field(default_factory=dict)
    items_by_name: Dict[str, LiveItemStat] = field(default_factory=dict)
    unit_items: Dict[str, Dict[str, LiveUnitItemStat]] = field(default_factory=dict)
    meta_comp_rows: List[Dict[str, Any]] = field(default_factory=list)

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
    # Respect data-computed tier from live snapshot, promoting dominant S-tier outliers to SS
    t = best_raw_tier.upper().strip()
    if t == "S" and avg_p <= 3.72 and samples >= 250:
        return "SS"
    if t in ("SS", "S", "A", "B", "C", "D"):
        return t
    if avg_p <= 3.75 and samples >= 200:
        return "SS"
    if avg_p <= 4.05:
        return "S"
    if avg_p <= 4.32:
        return "A"
    if avg_p <= 4.58:
        return "B"
    return "C"


class LiveMetaStatsFetcher:
    """Downloads, parses, and caches live S19 augment / item / unit-item stats."""

    def __init__(self, base_dir: Path, cache_ttl_seconds: int = 7200) -> None:
        self.cache_dir = base_dir / "cache"
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.cache_file = self.cache_dir / "live_meta_stats.json"
        self.cache_ttl = cache_ttl_seconds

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
                            raw_t = str(ar.get("tier") or "")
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

        # 2. Fetch PC TFT S19 40,000-match per-unit item necessity & avg_rank
        try:
            rp = requests.get(MAOMI_TFT_S19_URL, headers=HEADERS, timeout=12)
            if rp.status_code == 200:
                pg = rp.json()
                src_meta = pg.get("source_meta") or {}
                out["pc_match_count"] = int(src_meta.get("sample_match_count") or 0)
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

        return out

    def _parse_payload(self, raw: Dict[str, Any]) -> LiveMetaStats:
        stats = LiveMetaStats(
            updated_at=str(raw.get("updated_at") or ""),
            patch_label=str(raw.get("patch_label") or ""),
            record_count=int(raw.get("record_count") or 0),
            pc_match_count=int(raw.get("pc_match_count") or 0),
        )
        for nm, v in (raw.get("augments") or {}).items():
            stats.augments_by_name[nm] = LiveAugmentStat(
                name=nm,
                tier=str(v.get("tier") or "B"),
                avg_placement=float(v.get("avg_placement") or 4.5),
                top4_rate=float(v.get("top4_rate") or 50.0),
                win_rate=float(v.get("win_rate") or 12.0),
                samples=int(v.get("samples") or 0),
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
        for uname, imap in (raw.get("unit_items") or {}).items():
            stats.unit_items[uname] = {
                iname: LiveUnitItemStat(
                    item_name=iname,
                    avg_rank=float(st.get("avg_rank") or 4.5),
                    delta=float(st.get("delta") or 0.0),
                    necessity=float(st.get("necessity") or 0.0),
                    play_rate=float(st.get("play_rate") or 0.0),
                )
                for iname, st in imap.items()
            }
        stats.meta_comp_rows = list(raw.get("meta_comp_rows") or [])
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
        if raw_tier == "Trap" or avg_rank >= 4.95:
            tier = "D"
        elif (avg_rank <= 4.32 and pick_pct >= 5.0) or (avg_rank <= 4.43 and pick_pct >= 7.5):
            tier = "SS"
        elif (avg_rank <= 4.45 and pick_pct >= 3.0) or (avg_rank <= 4.25 and pick_pct >= 2.0) or (avg_rank <= 3.65 and count >= 1500):
            tier = "S"
        elif avg_rank <= 4.58 and pick_pct >= 1.5:
            tier = "A"
        elif avg_rank <= 4.82:
            tier = "B"
        else:
            tier = tier_map.get(raw_tier, "C")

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

        # Inherit pro positioning, pets & early game from closest official curated comp when available
        matched_off = _find_matching_official_comp([a for a, _ in unit_apis], ds)
        off_by_api = {m.champion_api: m for m in matched_off.members} if matched_off else {}

        # Top 3-4 units with highest avg_items get items displayed (carries + main tank)
        item_holders = sorted(
            unit_apis,
            key=lambda x: (1 if x[1].get("is_mc") else 0, float(x[1].get("avg_items") or 0.0)),
            reverse=True,
        )
        holder_apis = {a for a, u in item_holders[:4] if float(u.get("avg_items") or 0.0) >= 1.1 or u.get("is_mc")}

        members: List[CompMember] = []
        for api, u in unit_apis[:10]:
            om = off_by_api.get(api)
            items_list: List[str] = []
            locked_list: List[str] = []
            backup_list: List[str] = []

            if api in holder_apis:
                umap = u.get("items") or {}
                if isinstance(umap, dict) and umap:
                    # Sort by real play_rate descending (excluding tiny-sample noise)
                    ranked_eq = sorted(
                        umap.items(),
                        key=lambda kv: (float(kv[1].get("play_rate") or 0.0), -float(kv[1].get("avg_rank") or 5.0)),
                        reverse=True,
                    )
                    resolved = []
                    for iname, st in ranked_eq:
                        eapi = eq_by_cn.get(iname, "")
                        if eapi and eapi in ds.equips and eapi not in resolved:
                            resolved.append((eapi, st))
                    items_list = [e for e, _ in resolved[:3]]
                    for e, st in resolved[:3]:
                        if float(st.get("play_rate") or 0.0) >= 0.65 or float(st.get("necessity") or 0.0) >= 0.28:
                            locked_list.append(e)
                    backup_list = [e for e, _ in resolved[3:6]]
                elif om and om.items:
                    items_list = list(om.items)
                    locked_list = list(om.locked_items)
                    backup_list = list(om.backup_items)

            if om and not locked_list and om.locked_items:
                locked_list = [x for x in om.locked_items if x in items_list]

            ch = ds.champions[api]
            is_3 = bool(u.get("needs_3star")) or (bool(om and om.is_three_star)) or (bool(u.get("is_mc")) and ch.cost <= 2)
            members.append(
                CompMember(
                    champion_api=api,
                    row=om.row if om else None,
                    col=om.col if om else None,
                    items=items_list[:3],
                    locked_items=locked_list[:2],
                    backup_items=backup_list[:3],
                    is_three_star=is_3,
                    is_carry=bool(u.get("is_mc")) or len(items_list) >= 2,
                )
            )

        _assign_auto_board_positions(members, ds)
        disp_name = str(row.get("display_name") or row.get("name") or f"S19体系{idx+1}").strip()
        trap_tag = " [慎玩陷阱]" if raw_tier == "Trap" else ""

        comp_obj = TeamComp(
            comp_id=f"meta40k_{idx}_{disp_name}",
            name=f"【大盘】{disp_name}{trap_tag}",
            source="胜率大盘",
            tier=tier,
            members=sort_comp_members(members, ds),
            early_members=list(matched_off.early_members) if matched_off else [],
            mid_members=list(matched_off.mid_members) if matched_off else [],
            board_pets=list(matched_off.board_pets) if matched_off else [],
            augments_recomm=list(matched_off.augments_recomm) if matched_off else [],
            augments_replace=list(matched_off.augments_replace) if matched_off else [],
            equipment_order=list(matched_off.equipment_order) if matched_off else [],
            location_info=matched_off.location_info if matched_off else "",
            early_info=matched_off.early_info if matched_off else "",
            d_time=matched_off.d_time if matched_off else "",
            avg_rank=avg_rank,
            top4_rate=top4,
            win_rate=win,
            pick_rate=pick_pct,
            sample_count=count,
            # Composite meta score: strong avg_rank + mainstream pick-rate weight (so proven 5-10% comps lead!)
            sort_score=(4.70 - avg_rank) * 22.0 + min(14.0, pick_pct * 1.45),
        )
        from data.comp_guides import enrich_comp_guidance
        enrich_comp_guidance(comp_obj, ds)
        comps.append(comp_obj)

    # Sort cleanly: SS -> S -> A -> B -> D (traps last), then composite (winrate + pick_rate) descending!
    comps.sort(key=lambda c: (tier_ord.get(c.tier, 4), -c.sort_score, c.avg_rank if c.avg_rank is not None else 9.0))
    return comps


def rank_official_comps_by_meta(official_comps: List[Any], meta_comps: List[Any]) -> List[Any]:
    """Order official curated comps using live 40k meta strength + pick rate, pushing hero-augment niches lower."""
    if not official_comps or not meta_comps:
        return list(official_comps)

    meta_sets = [
        (mc, {m.champion_api for m in mc.members}, {m.champion_api for m in mc.members if m.is_carry or m.items})
        for mc in meta_comps
    ]
    tier_ord = {"SS": 0, "S": 1, "A": 2, "B": 3, "C": 4, "D": 5}
    scored = []
    for idx, oc in enumerate(official_comps):
        is_hero_aug = "强化专属" in oc.name
        oset = {m.champion_api for m in oc.members}
        best_mc = None
        best_ov = 0.0
        for mc, mset, mcarries in meta_sets:
            if mcarries and not (oset & mcarries):
                continue
            ov = len(oset & mset) / max(1, len(oset | mset))
            if len(oset & mset) >= 4 and ov > best_ov:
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
            meta_rank_key = (1, tier_ord.get(oc.tier, 2), -oc.sort_score, idx)
        else:
            # Hero-augment comps (强化专属) stay cleanly at bottom of Official tab unless searched
            meta_rank_key = (2, tier_ord.get(oc.tier, 3), -oc.sort_score, idx)
        scored.append((meta_rank_key, oc))

    scored.sort(key=lambda x: x[0])
    return [oc for _, oc in scored]
