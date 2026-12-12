"""Data-Driven S19 Hex Positioning & 4-Stage (Lv5 / Lv6 / Lv7-8 / Final) Engine.

NO hand-guessed positioning for mainstream comps!
Every comp's hex coordinates, S19 summon/pet positions, and multi-level boards come directly from:
1. TFTAcademy Set 19 Pro Guides (54 pro boards by Dishsoap/Frodan with exact `boardIndex` + S19 summon hexes)
2. MetaTFT Set 19 Statistical Data (48 clusters, 100,000+ real games per comp: per-unit `positioning` hex
   heatmaps + real high-sample `lv5 / lv6 / lv7 / lv8` transition boards with game counts & avg placements!)
3. Clean role-aware fallback ONLY for brand-new custom user comps absent from both datasets.
"""
from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from data.pro_boards import load_pro_boards_snapshot
from i18n import is_en
from models import CompMember, SeasonDataset, TeamComp

_PRO_SNAPSHOT_CACHE: Optional[Dict[str, Any]] = None
_BASE_DIR = Path(__file__).resolve().parent.parent

# Minimal role sets ONLY for fallback when a custom/brand-new comp has 0 matches in TFTAcademy & MetaTFT
_FLANK_ASSASSINS = {"奇亚娜", "伊芙琳", "派克", "阿卡丽", "凯南"}
_MELEE_CARRIES = {"贾克斯", "佛耶戈", "贝蕾亚", "永恩", "亚索", "蔚", "格雷福斯", "雷克顿", "瑟提"}
_SOLO_OR_MAIN_TANKS = {
    "内瑟斯", "锤石", "阿利斯塔", "可酷伯", "蒙多医生", "扎克", "约里克",
    "俄洛伊", "古拉加斯", "盖伦", "莫德凯撒", "布隆", "蕾欧娜", "塔里克", "安妮", "芮尔",
}
_FRAGILE_SPLASH_FRONT = {"奎桑提", "凯隐"}
_SAME_SIDE_FOCUS_CARRIES = {"薇恩", "格雷福斯", "崔斯特"}


def get_pro_boards_snapshot(force_reload: bool = False) -> Dict[str, Any]:
    global _PRO_SNAPSHOT_CACHE
    if force_reload or _PRO_SNAPSHOT_CACHE is None:
        _PRO_SNAPSHOT_CACHE = load_pro_boards_snapshot(_BASE_DIR)
    return _PRO_SNAPSHOT_CACHE or {}


def _parse_range(raw) -> int:
    try:
        return int(float(str(raw or 1).strip()))
    except Exception:
        return 1


def place_board_from_heatmap(
    members: List[CompMember],
    ds: SeasonDataset,
    exact_api_coords: Optional[Dict[str, Tuple[int, int]]] = None,
    mt_pos_heatmap: Optional[Dict[str, List[List[int]]]] = None,
    force_reposition: bool = True,
) -> int:
    """Place members onto 1-indexed (row 1..4, col 1..7) hexes using real TFTAcademy coords + MetaTFT heatmap.

    Returns number of members placed from real data (TFTAcademy or MetaTFT).
    """
    if not members:
        return 0
    if force_reposition:
        for m in members:
            m.row, m.col = None, None

    occupied: Set[Tuple[int, int]] = set()
    real_placed = 0

    # 1. Highest priority: exact TFTAcademy Pro boardIndex (when exact_api_coords supplied)
    if exact_api_coords:
        for m in members:
            pos = exact_api_coords.get(m.champion_api)
            if pos and pos not in occupied:
                m.row, m.col = pos
                occupied.add(pos)
                real_placed += 1

    # 2. Second priority: MetaTFT statistical per-unit hex heatmap (greedy highest-count unit first!)
    if mt_pos_heatmap:
        remaining = [m for m in members if m.row is None or m.col is None]
        # Units with the highest real placement sample concentration pick their signature hex first
        # (e.g., solo tank Thresh/Garen/Kobuko & corner carry Jhin/Ahri/Vayne get their top hex first!)
        def _top_cnt(m: CompMember) -> int:
            plist = mt_pos_heatmap.get(m.champion_api) or []
            return int(plist[0][2]) if plist else 0

        remaining.sort(key=_top_cnt, reverse=True)
        for m in remaining:
            plist = mt_pos_heatmap.get(m.champion_api) or []
            for entry in plist:
                rc = (int(entry[0]), int(entry[1]))
                if 1 <= rc[0] <= 4 and 1 <= rc[1] <= 7 and rc not in occupied:
                    m.row, m.col = rc
                    occupied.add(rc)
                    real_placed += 1
                    break

    # 3. Clean role-aware fallback ONLY for any unplaced unit (e.g. custom comp or rare flex splash)
    if any(m.row is None or m.col is None for m in members):
        place_board_tactically(members, ds, exact_coords=None, force_reposition=False)
    return real_placed


def place_board_tactically(
    members: List[CompMember],
    ds: SeasonDataset,
    exact_coords: Optional[Dict[str, Tuple[int, int]]] = None,
    force_reposition: bool = False,
) -> None:
    """Role-aware fallback placement (used ONLY when neither TFTAcademy nor MetaTFT has data for a unit)."""
    if not members:
        return
    if force_reposition:
        for m in members:
            m.row, m.col = None, None

    occupied: Set[Tuple[int, int]] = set()
    if exact_coords:
        for m in members:
            ch = ds.champions.get(m.champion_api)
            if not ch:
                continue
            pos = exact_coords.get(ch.display_name)
            if pos and pos not in occupied:
                m.row, m.col = pos
                occupied.add(pos)

    for m in members:
        if m.row is not None and m.col is not None:
            occupied.add((m.row, m.col))

    unplaced = [m for m in members if m.row is None or m.col is None]
    if not unplaced:
        return

    names_all = {
        ds.champions[m.champion_api].display_name
        for m in members
        if m.champion_api in ds.champions
    }
    same_side_ad = len(names_all & _SAME_SIDE_FOCUS_CARRIES) >= 2

    def _pick(slots: List[Tuple[int, int]]) -> Tuple[Optional[int], Optional[int]]:
        for s in slots:
            if s not in occupied:
                occupied.add(s)
                return s
        return (None, None)

    main_tanks, melee_carries, flankers, other_front, fragile_front, ranged_carries, ranged_support = (
        [], [], [], [], [], [], []
    )
    for m in unplaced:
        ch = ds.champions.get(m.champion_api)
        if not ch:
            other_front.append(m)
            continue
        nm = ch.display_name
        rng = _parse_range(ch.attack_range)
        if rng >= 3:
            (ranged_carries if (m.is_carry or len(m.items) >= 2) else ranged_support).append(m)
        else:
            if nm in _FRAGILE_SPLASH_FRONT and not (m.is_carry or len(m.items) >= 2):
                fragile_front.append(m)
            elif nm in _FLANK_ASSASSINS and (m.is_carry or len(m.items) >= 1 or nm in ("奇亚娜", "伊芙琳", "派克", "阿卡丽")):
                flankers.append(m)
            elif nm in _MELEE_CARRIES and (m.is_carry or len(m.items) >= 2):
                melee_carries.append(m)
            elif nm in _SOLO_OR_MAIN_TANKS or (len(m.items) >= 2 and not m.is_carry):
                main_tanks.append(m)
            else:
                other_front.append(m)

    for m in main_tanks:
        m.row, m.col = _pick([(1, 4), (1, 3), (1, 5), (1, 2), (1, 6), (2, 4), (2, 3), (2, 5)])
    for m in melee_carries:
        m.row, m.col = _pick([(2, 1), (1, 2), (1, 6), (2, 6), (1, 1), (1, 5), (1, 3)])
    for m in flankers:
        m.row, m.col = _pick([(1, 7), (2, 6), (1, 6), (1, 1), (2, 1), (2, 7)])
    for m in other_front:
        m.row, m.col = _pick([(1, 5), (1, 3), (1, 6), (1, 2), (2, 4), (2, 5), (2, 3), (1, 1), (1, 7), (2, 6), (2, 2)])
    for m in fragile_front:
        m.row, m.col = _pick([(2, 7), (2, 1), (1, 7), (2, 6), (2, 2), (3, 7), (3, 1)])
    rc_slots = [(4, 7), (4, 6), (4, 5), (3, 7), (4, 1), (4, 2)] if same_side_ad else [(4, 7), (4, 1), (4, 6), (4, 2), (4, 5), (4, 3)]
    for m in ranged_carries:
        m.row, m.col = _pick(rc_slots)
    for m in ranged_support:
        m.row, m.col = _pick([(4, 3), (4, 4), (4, 2), (4, 5), (4, 6), (4, 1), (3, 6), (3, 2), (3, 7), (3, 1)])
    all_slots = [(r, c) for r in (2, 3, 1, 4) for c in (4, 5, 3, 6, 2, 7, 1)]
    for m in unplaced:
        if m.row is None or m.col is None:
            m.row, m.col = _pick(all_slots)


def _match_pro_sources(
    comp: TeamComp, ds: SeasonDataset
) -> Tuple[Optional[Dict[str, Any]], Optional[Dict[str, Any]]]:
    """Match a comp cleanly to its best TFTAcademy Pro Guide & MetaTFT Cluster from pro_boards_snapshot.json."""
    snap = get_pro_boards_snapshot()
    if not snap:
        return None, None
    cset = {m.champion_api for m in comp.members if m.champion_api in ds.champions}
    ccarries = {m.champion_api for m in comp.members if (m.is_carry or m.items) and m.champion_api in ds.champions}
    if not cset:
        return None, None

    # 1. Best TFTAcademy Pro Guide
    best_ta = None
    best_ta_sc = 0.0
    for g in snap.get("tftacademy") or []:
        gset = {u["api"] for u in (g.get("final") or []) if u.get("api") in ds.champions}
        if not gset:
            continue
        inter = len(cset & gset)
        ov = inter / max(1, len(cset | gset))
        c_ov = len(ccarries & gset)
        sc = ov + c_ov * 0.14
        if inter >= 5 and ov >= 0.55 and c_ov >= 1 and sc > best_ta_sc:
            best_ta_sc = sc
            best_ta = g

    # 2. Best MetaTFT Cluster (100k+ game real heatmaps + Lv5/6/7/8 boards!)
    best_mt = None
    best_mt_sc = 0.0
    for cl in snap.get("metatft") or []:
        mset = {u for u in (cl.get("units") or []) if u in ds.champions}
        if not mset:
            continue
        inter = len(cset & mset)
        ov = inter / max(1, len(cset | mset))
        c_ov = len(ccarries & mset)
        sc = ov + c_ov * 0.14
        if inter >= 5 and ov >= 0.50 and c_ov >= 1 and sc > best_mt_sc:
            best_mt_sc = sc
            best_mt = cl

    return best_ta, best_mt


def apply_tactical_formation_to_comp(comp: TeamComp, ds: SeasonDataset) -> None:
    """Apply real TFTAcademy Pro boardIndex + MetaTFT statistical hex heatmap (+ S19 summon hexes!) to comp."""
    ta, mt = _match_pro_sources(comp, ds)
    ta_coords: Dict[str, Tuple[int, int]] = {}
    if ta:
        for u in ta.get("final") or []:
            ta_coords[u["api"]] = (int(u["row"]), int(u["col"]))
    mt_pos = (mt.get("pos") or {}) if mt else {}

    # Prefer MetaTFT 100k-game statistical hexes as secondary / primary, with TFTAcademy Pro boardIndex as primary when matched!
    place_board_from_heatmap(
        comp.members,
        ds,
        exact_api_coords=ta_coords or None,
        mt_pos_heatmap=mt_pos or None,
        force_reposition=True,
    )

    # Populate S19 summon/pet hexes (炼狱偶像 / 砂槌 / 尤克里里) directly from TFTAcademy pro boards!
    if ta and ta.get("pets") and not comp.board_pets:
        occ = {(m.row, m.col) for m in comp.members if m.row is not None and m.col is not None}
        pets: List[CompMember] = []
        for pt in ta["pets"]:
            papi = pt.get("api")
            rc = (int(pt["row"]), int(pt["col"]))
            if papi in ds.summons and rc not in occ:
                pets.append(CompMember(champion_api=papi, row=rc[0], col=rc[1]))
                occ.add(rc)
        if pets:
            comp.board_pets = pets

    # Also upgrade early_members using real MetaTFT Lv5 board (or TFTAcademy earlyComp) + real MetaTFT hex heatmap!
    if mt and (mt.get("stages") or {}).get("lv5"):
        existing = {m.champion_api: m for m in comp.members}
        lv5_units = [u for u in mt["stages"]["lv5"]["units"] if u in ds.champions]
        if len(lv5_units) >= 4:
            em = [
                CompMember(
                    champion_api=u,
                    items=list(existing[u].items[:2]) if u in existing else [],
                    is_carry=bool(existing[u].is_carry) if u in existing else False,
                )
                for u in lv5_units[:5]
            ]
            place_board_from_heatmap(em, ds, exact_api_coords=ta_coords or None, mt_pos_heatmap=mt_pos, force_reposition=True)
            comp.early_members = em
    elif comp.early_members:
        place_board_from_heatmap(comp.early_members, ds, exact_api_coords=ta_coords or None, mt_pos_heatmap=mt_pos, force_reposition=True)


def build_comp_stage_boards(ds: SeasonDataset, comp: TeamComp) -> Dict[str, Tuple[List[CompMember], str, str]]:
    """Build real data-backed 4-stage boards (前期 Lv5 / 6级 / 7级 or 8级 / 最终) from MetaTFT + TFTAcademy!

    Returns dict mapping stage_key -> (members, note, label).
    """
    existing = {m.champion_api: m for m in comp.members}
    ta, mt = _match_pro_sources(comp, ds)
    ta_coords = {u["api"]: (int(u["row"]), int(u["col"])) for u in (ta.get("final") or [])} if ta else {}
    mt_pos = (mt.get("pos") or {}) if mt else {}
    mt_stages = (mt.get("stages") or {}) if mt else {}
    final_set = {m.champion_api for m in comp.members if m.champion_api in ds.champions}

    def _mk_board(unit_apis: List[str], use_final_pro_coords: bool = False) -> List[CompMember]:
        mems = [
            CompMember(
                champion_api=u,
                items=list(existing[u].items[:3]) if u in existing else [],
                is_three_star=bool(existing[u].is_three_star) if u in existing else False,
                is_carry=bool(existing[u].is_carry) if u in existing else False,
            )
            for u in unit_apis
            if u in ds.champions
        ]
        # Stage boards use MetaTFT's real per-unit heatmap (avoiding Lv9 solo-tank row-3 shift when tank isn't on Lv5/6 board yet!)
        place_board_from_heatmap(
            mems,
            ds,
            exact_api_coords=(ta_coords if use_final_pro_coords else None),
            mt_pos_heatmap=mt_pos or None,
            force_reposition=True,
        )
        # Guard: if an early/mid board has 0 units in Row 1 (because its Lv8/9 solo tank like Thresh/Garen isn't fielded yet),
        # promote the highest-priority melee frontline unit(s) to Row 1!
        if mems and not any(m.row == 1 for m in mems):
            melee = [
                m for m in mems
                if _parse_range(ds.champions[m.champion_api].attack_range) <= 2
            ]
            melee.sort(key=lambda m: (len(m.items), ds.champions[m.champion_api].cost), reverse=True)
            occ = {(m.row, m.col) for m in mems}
            for target_m, slot in zip(melee[:2], [(1, 4), (1, 3), (1, 5)]):
                if slot not in occ:
                    occ.discard((target_m.row, target_m.col))
                    target_m.row, target_m.col = slot
                    occ.add(slot)
        return mems

    def _fmt_mt_tag(lv_cn: str, st_obj: Dict[str, Any], base_note: str) -> str:
        cnt = int(st_obj.get("count") or 0)
        avg = float(st_obj.get("avg") or 4.5)
        if is_en():
            hdr = f"📊 MetaTFT {lv_cn} ({cnt:,} games · Avg {avg:.2f})"
        else:
            hdr = f"📊 MetaTFT 真实大数据 {lv_cn}（{cnt:,}场 · 均排 {avg:.2f}）"
        return f"{hdr}\n{base_note}" if base_note else hdr

    stages: Dict[str, Tuple[List[CompMember], str, str]] = {}

    # 1. Early (Lv5 — real MetaTFT early_options['5'], fallback to TFTAcademy earlyComp / comp.early_members)
    if "lv5" in mt_stages:
        m5 = _mk_board(mt_stages["lv5"]["units"])
        if len(m5) >= 4:
            stages["early"] = (
                m5,
                _fmt_mt_tag("Lv5" if is_en() else "5级过渡", mt_stages["lv5"], comp.early_info),
                "Early" if is_en() else "前期",
            )
    if "early" not in stages and ta and ta.get("early"):
        m_ta = _mk_board(ta["early"])
        if len(m_ta) >= 4:
            hdr = "📊 TFTAcademy Pro Early" if is_en() else "📊 TFTAcademy 职业前期阵"
            stages["early"] = (m_ta, f"{hdr}\n{comp.early_info}" if comp.early_info else hdr, "Early" if is_en() else "前期")
    if "early" not in stages and comp.early_members:
        stages["early"] = (list(comp.early_members), comp.early_info, "Early" if is_en() else "前期")

    # 2. Lv6 (real MetaTFT early_options['6'] — exact 6-level D-roll / mid-game board!)
    if "lv6" in mt_stages:
        m6 = _mk_board(mt_stages["lv6"]["units"])
        if len(m6) >= 5:
            stages["lv6"] = (
                m6,
                _fmt_mt_tag("Lv6" if is_en() else "6级阵", mt_stages["lv6"], comp.d_time),
                "Lv6" if is_en() else "6级",
            )
    if "lv6" not in stages:
        # Fallback synthesis ONLY when no MetaTFT cluster matched (e.g. brand-new custom comp)
        core6 = [
            m.champion_api for m in comp.members
            if m.champion_api in ds.champions and ds.champions[m.champion_api].cost <= 4
            and not (ds.champions[m.champion_api].unlock_task and (ds.champions[m.champion_api].unlock_task.required_level or 0) >= 7)
        ]
        core6.sort(key=lambda a: (0 if ds.champions[a].cost <= 3 else 1, 0 if existing[a].is_carry else 1, ds.champions[a].cost))
        board6 = list(core6[:6])
        if len(board6) < 6:
            comp_tids: Counter = Counter()
            for m in comp.members:
                ch = ds.champions.get(m.champion_api)
                if ch:
                    for tid in ch.all_trait_ids:
                        comp_tids[tid] += 1
            cands = [c for c in ds.champions.values() if c.api_name not in board6 and c.cost <= 3 and not c.is_unlockable]
            cands.sort(key=lambda c: (sum(comp_tids[t] for t in c.all_trait_ids), c.cost), reverse=True)
            for c in cands:
                if len(board6) >= 6:
                    break
                board6.append(c.api_name)
        m6 = _mk_board(board6[:6])
        stages["lv6"] = (m6, comp.d_time or "6人口中期过渡阵", "Lv6" if is_en() else "6级")

    # 3. Mid (Lv7 for 8-unit reroll comps, Lv8 for 9-10 unit comps — strictly distinct from Final!)
    prefer_mid_key = "lv8" if len(final_set) >= 9 else "lv7"
    fallback_mid_key = "lv7" if prefer_mid_key == "lv8" else "lv8"
    for mk in (prefer_mid_key, fallback_mid_key):
        if mk in mt_stages:
            cand_u = [u for u in mt_stages[mk]["units"] if u in ds.champions]
            if len(cand_u) >= 6 and set(cand_u) != final_set:
                mm = _mk_board(cand_u, use_final_pro_coords=(mk in ("lv7", "lv8") and len(set(cand_u) & set(ta_coords)) >= 5))
                lbl = ("Lv8" if mk == "lv8" else "Lv7") if is_en() else ("8级" if mk == "lv8" else "7级")
                stages["mid"] = (mm, _fmt_mt_tag(lbl, mt_stages[mk], comp.d_time), lbl)
                break

    if "mid" not in stages and len(final_set) >= 8:
        target_sz = 8 if len(final_set) >= 9 else 7
        kept = [
            m.champion_api for m in comp.members
            if m.champion_api in ds.champions and ds.champions[m.champion_api].cost <= 5
            and not (ds.champions[m.champion_api].unlock_task and (ds.champions[m.champion_api].unlock_task.required_level or 0) >= 9)
        ][:target_sz]
        if len(kept) >= 6 and set(kept) != final_set:
            lbl = (f"Lv{target_sz}" if is_en() else f"{target_sz}级")
            stages["mid"] = (_mk_board(kept), comp.d_time or f"{target_sz}人口锁血过渡阵", lbl)

    return stages


def get_final_board_provenance(ds: SeasonDataset, comp: TeamComp) -> str:
    """Return concise transparent data-provenance badge for the Final board."""
    ta, mt = _match_pro_sources(comp, ds)
    parts = []
    if ta:
        parts.append(f"TFTAcademy「{ta['title']}」")
    if mt:
        cnt = int(mt.get("count") or 0)
        parts.append(f"MetaTFT {cnt:,}场热力图")
    if not parts:
        return ""
    return ("📊 Positioning: " if is_en() else "📊 站位数据源：") + " + ".join(parts)
