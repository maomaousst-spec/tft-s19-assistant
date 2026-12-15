"""Bottom-left (Items + Component Priority + Essential/Replaceable + Active Traits)
and Bottom-right (4x7 Hex Board) overlay windows — both smoothly draggable!
"""
from __future__ import annotations

import math
from collections import Counter
from typing import Dict, List, Optional, Sequence, Set, Tuple

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from data.image_cache import ImageCache
from data.live_stats import LiveMetaStats
from data.official_fetcher import _parse_int, compute_active_traits
from i18n import is_en, t
from models import Champion, CompMember, Equip, SeasonDataset, TeamComp
from ui.theme import TRAIT_TIER_COLORS, cost_color
from ui.widgets import ChampionTileWidget, ChampionTooltipCard, ItemIconWidget


# Item tactical role buckets for smart slot-matched replaceable suggestions
_ITEM_ROLE_KEYWORDS: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
    ("mana",    ("朔极", "蓝霸符", "适应性头盔", "纳什", "虚空之杖")),
    ("as",      ("鬼索", "羊刀", "海妖", "红霸符", "纳什", "巨人杀手")),
    ("ad",      ("无尽", "轻语", "死亡之刃", "强袭", "巨人杀手", "破防", "海妖")),
    ("ap",      ("珠光", "灭世者", "大天使", "莫雷洛", "虚空之杖", "强袭", "海克斯科技枪", "破防")),
    ("bruiser", ("饮血", "泰坦", "斯特拉克", "夜之锋刃", "正义之手", "水银", "汲取剑")),
    ("tank",    ("石像鬼", "狂徒", "振奋", "日炎", "巨龙之爪", "棘刺", "薄暮", "冕卫", "圣盾使", "坚定之心", "离子火花", "救赎")),
)

_DEFAULT_ROLE_FALLBACKS: Dict[str, Tuple[str, ...]] = {
    "mana":    ("DA_SpearOfShojin", "DA_BlueBuff", "DA_AdaptiveHelm", "DA_NashorsTooth"),
    "as":      ("DA_GuinsoosRageblade", "DA_RedBuff", "DA_KrakensFury", "DA_GiantSlayer", "DA_NashorsTooth"),
    "ad":      ("DA_InfinityEdge", "DA_LastWhisper", "DA_StrikersFlail", "DA_Deathblade", "DA_GiantSlayer"),
    "ap":      ("DA_JeweledGauntlet", "DA_RabadonsDeathcap", "DA_StrikersFlail", "DA_ArchangelsStaff", "DA_VoidStaff", "DA_HextechGunblade"),
    "bruiser": ("DA_Bloodthirster", "DA_SteraksGage", "DA_TitansResolve", "DA_HandOfJustice", "DA_EdgeOfNight", "DA_Quicksilver"),
    "tank":    ("DA_GargoyleStoneplate", "DA_WarmogsArmor", "DA_SpiritVisage", "DA_SunfireCape", "DA_DragonsClaw", "DA_BrambleVest", "DA_ProtectorsVow", "DA_Evenshroud", "DA_SteadfastHeart"),
}

_ROLE_ARTIFACT_FALLBACKS: Dict[str, Tuple[str, ...]] = {
    "as":       ("DA_Artifact_NavoriFlickerblade", "DA_Artifact_GamblersBlade", "DA_Artifact_WitsEnd", "DA_Artifact_Fishbones"),
    "ad":       ("DA_Artifact_Fishbones", "DA_Artifact_GoldCollector", "DA_Artifact_CappaJuice", "DA_Artifact_NavoriFlickerblade"),
    "mana":     ("DA_Artifact_Dawncore", "DA_Artifact_Manazane", "DA_Artifact_LichBane", "DA_Artifact_EternalPact"),
    "ap":       ("DA_Artifact_Dawncore", "DA_Artifact_Manazane", "DA_Artifact_LudensTempest", "DA_Artifact_ZhonyasParadox"),
    "ap_melee": ("DA_Artifact_LichBane", "DA_Artifact_ZhonyasParadox", "DA_Artifact_SeekersArmguard", "DA_Artifact_DeathsDefiance"),
    "bruiser":  ("DA_Artifact_DeathsDefiance", "DA_Artifact_TitanicHydra", "DA_Artifact_RapidFireCannon", "DA_Artifact_Mittens"),
    "tank":     ("DA_Artifact_AegisOfDawn", "DA_Artifact_LightshieldCrest", "DA_Artifact_MogulsMail", "DA_Artifact_AegisOfDusk"),
}

_TANK_ONLY_ARTIFACTS: Set[str] = {
    "飞升护符", "顽强不屈", "大亨之铠", "碎舰者", "光盾徽章", "黎明圣盾", "黄昏圣盾", "激发之匣", "探索者的护臂",
}
_SPECIAL_EXCLUDE_NAMES: Set[str] = {
    "天祈绘卷", "异兽绘卷", "光明版幸运装备宝箱", "幸运装备宝箱",
}


def _is_non_unique_trait(tr) -> bool:
    """True S19 non-unique trait check: excludes single-unit UniqueTraits (levels=[1]),
    while INCLUDING multi-tier traits whose first breakpoint is 1 (R&B [1,2] & 心之钢 [1,3,5,7])!"""
    if not tr or not tr.levels:
        return False
    if "UniqueTrait" in (tr.api_name or ""):
        return False
    return len(tr.levels) >= 2 or min(tr.levels.keys()) >= 2


def _non_unique_tids(ch: Champion, ds: SeasonDataset) -> List[str]:
    out: List[str] = []
    for tid in ch.all_trait_ids:
        tr = ds.traits.get(tid)
        if _is_non_unique_trait(tr):
            out.append(tid)
    return out


def _active_non_unique_traits(apis: List[str], ds: SeasonDataset) -> List[str]:
    cnt: Counter = Counter()
    for a in apis:
        ch = ds.champions.get(a)
        if ch:
            for tid in _non_unique_tids(ch, ds):
                cnt[tid] += 1
    out: List[str] = []
    for tid, c in cnt.items():
        tr = ds.traits.get(tid)
        if _is_non_unique_trait(tr) and c >= min(tr.levels.keys()):
            out.append(tr.label())
    return out


def _auto_place_members(apis: List[str], ds: SeasonDataset, existing_map: Dict[str, CompMember]) -> List[CompMember]:
    """Build CompMember list with clean 1-indexed 4x7 hex coordinates (row 1=front, row 4=back, col 1..7)."""
    front_slots = [(1, 4), (1, 3), (1, 5), (1, 2), (1, 6), (1, 1), (1, 7), (2, 4), (2, 3), (2, 5)]
    back_slots = [(4, 7), (4, 1), (4, 6), (4, 2), (4, 5), (4, 3), (4, 4), (3, 7), (3, 1), (3, 6)]
    used_pos: Set[Tuple[int, int]] = set()
    members: List[CompMember] = []
    for api in apis:
        ch = ds.champions.get(api)
        if not ch:
            continue
        ref = existing_map.get(api)
        pos: Optional[Tuple[int, int]] = None
        if ref and ref.row and ref.col and (ref.row, ref.col) not in used_pos:
            pos = (ref.row, ref.col)
        else:
            is_front = _parse_int(ch.attack_range, 1) <= 2
            pref = front_slots if is_front else back_slots
            for p in pref + front_slots + back_slots:
                if p not in used_pos:
                    pos = p
                    break
        if pos:
            used_pos.add(pos)
        members.append(
            CompMember(
                champion_api=api,
                row=(pos[0] if pos else None),
                col=(pos[1] if pos else None),
                items=list(ref.items) if ref else [],
                is_carry=bool(ref.is_carry) if ref else False,
                is_three_star=bool(ref.is_three_star) if ref else False,
            )
        )
    return members


_SMEECH_SOLVER_CACHE: Dict[Tuple[str, ...], Tuple[List[str], List[str]]] = {}


def _solve_smeech_9trait_board(ds: SeasonDataset, comp: TeamComp) -> Tuple[List[CompMember], List[str]]:
    """Guaranteed 9-unit board activating >=9 non-unique traits to unlock 7-cost Smeech at Lv9.

    Maximizes kept comp units (including main carries) while using ONLY cheap <=3c/4c non-unlockable
    fillers (NEVER suggests buying random non-comp 5-costs or foreign unlockables!).
    """
    from itertools import combinations

    existing_map = {m.champion_api: m for m in comp.members}
    comp_keepable = [
        m.champion_api
        for m in comp.members
        if m.champion_api in ds.champions
        and m.champion_api != "DA_Smeech19"
        and ds.champions[m.champion_api].cost <= 5
    ]
    comp_set = set(comp_keepable)
    carry_set = {
        m.champion_api
        for m in comp.members
        if (m.is_carry or m.items) and m.champion_api in comp_set
    }
    cache_key = (tuple(sorted(comp_keepable)), tuple(sorted(carry_set)))
    if cache_key in _SMEECH_SOLVER_CACHE:
        cached_b, cached_trs = _SMEECH_SOLVER_CACHE[cache_key]
        return _auto_place_members(cached_b, ds, existing_map), list(cached_trs)

    tid_min = {
        tid: min(tr.levels.keys())
        for tid, tr in ds.traits.items()
        if _is_non_unique_trait(tr)
    }
    champ_nu = {
        api: [tid for tid in ch.all_trait_ids if tid in tid_min]
        for api, ch in ds.champions.items()
    }

    def _active_trs(board: List[str]) -> List[str]:
        cnt: Counter = Counter()
        for a in board:
            for tid in champ_nu.get(a, ()):
                cnt[tid] += 1
        return [ds.traits[tid].label() for tid, c in cnt.items() if c >= tid_min[tid]]

    def _eval(board: List[str]) -> Tuple[int, int, int, int, int, int]:
        trs = _active_trs(board)
        n_act = len(trs)
        kept = sum(1 for a in board if a in comp_set)
        carries = sum(1 for a in board if a in carry_set)
        filler_cost = sum(ds.champions[a].cost for a in board if a not in comp_set)
        return (1 if n_act >= 9 else 0, min(n_act, 9), kept, carries, -filler_cost, n_act)

    # Cheap non-unlockable filler pool (<= 4 cost, ZERO random 5-costs, ZERO foreign unlockables!)
    # Note: 1-trait multi-tier units (like 1c Heartsteel 凯隐/瑟提) are included since R&B & 心之钢 activate at 1!
    fillers = [
        c.api_name
        for c in ds.champions.values()
        if c.api_name not in comp_set
        and c.api_name != "DA_Smeech19"
        and c.cost <= 4
        and not c.is_unlockable
        and len(champ_nu.get(c.api_name, ())) >= 1
    ]
    fillers.sort(key=lambda a: (ds.champions[a].cost, -len(champ_nu[a]), a))

    # FAST-PATH 1 (<1ms!): Keep ALL 8 units of the final comp without Smeech + add JUST 1 unit!
    # At Lv9, 3-cost (25%) & 4-cost (35%) shop odds are MUCH higher than 1-cost (10%), so prefer 3c > 4c > 2c > 1c
    # (e.g. 奎桑提 3c for Heartsteel, 赛娜 3c for Music Producer — never force rolling 1c 凯隐 at Lv9!)
    lv9_cost_rank = {3: 4, 4: 3, 2: 2, 1: 1}
    if len(comp_keepable) >= 8:
        base8 = comp_keepable[:8]
        best_1: Optional[Tuple[Tuple[int, ...], List[str], List[str]]] = None
        for f in fillers:
            cand = base8 + [f]
            trs = _active_trs(cand)
            if len(trs) >= 9:
                ch_f = ds.champions[f]
                key1 = (lv9_cost_rank.get(ch_f.cost, 0), len(trs), -len(champ_nu[f]))
                if best_1 is None or key1 > best_1[0]:
                    best_1 = (key1, cand, trs)
        if best_1 is not None:
            _SMEECH_SOLVER_CACHE[cache_key] = (list(best_1[1]), list(best_1[2]))
            return _auto_place_members(best_1[1], ds, existing_map), list(best_1[2])

    # Sort fillers for beam search: 3-trait cheap units & 1-unit non-unique traits (R&B/心之钢) first!
    def _filler_beam_prio(a: str) -> Tuple[int, int, int, str]:
        has_min1 = 1 if any(tid_min[t] == 1 for t in champ_nu[a]) else 0
        return (-has_min1, -len(champ_nu[a]), ds.champions[a].cost, a)

    fillers.sort(key=_filler_beam_prio)
    cheap_fillers = [a for a in fillers if ds.champions[a].cost <= 3][:26]
    pool = list(comp_keepable) + fillers[:36]

    def _beam_complete(seed: List[str], cand_pool: List[str], width: int = 12) -> List[List[str]]:
        beam = [list(seed)]
        while beam and len(beam[0]) < 9:
            nxt = []
            seen_b: Set[frozenset] = set()
            for b in beam:
                bset = set(b)
                cnt: Counter = Counter(tid for a in b for tid in champ_nu.get(a, ()))
                rem = 9 - len(b)
                scored = []
                for a in cand_pool:
                    if a in bset:
                        continue
                    tids = champ_nu.get(a, ())
                    ag = sum(1 for tid in tids if cnt[tid] + 1 == tid_min[tid])
                    po = sum(
                        1.0 if (cnt[tid] == 0 and tid_min[tid] == 2) else 0.45
                        for tid in tids
                        if cnt[tid] + 1 < tid_min[tid]
                    )
                    ws = sum(1 for tid in tids if cnt[tid] >= tid_min[tid])
                    in_c = 1 if a in comp_set else 0
                    sc = (
                        ag * 15.0
                        + (po * 3.1 if rem > 1 else 0.0)
                        - ws * 3.2
                        + len(tids) * 1.5
                        + in_c * 3.6
                        - ds.champions[a].cost * 0.28
                    )
                    scored.append((sc, a))
                scored.sort(reverse=True)
                for _, a in scored[:6]:
                    nb = b + [a]
                    sig = frozenset(nb)
                    if sig in seen_b:
                        continue
                    seen_b.add(sig)
                    nxt.append((_eval(nb), nb))
            nxt.sort(key=lambda x: x[0], reverse=True)
            beam = [nb for _, nb in nxt[:width]]
        return beam

    comp_sorted = sorted(
        comp_keepable,
        key=lambda a: (1 if a in carry_set else 0, len(champ_nu.get(a, ())), -ds.champions[a].cost),
        reverse=True,
    )
    comp_by_t = sorted(
        comp_keepable,
        key=lambda a: (len(champ_nu.get(a, ())), 1 if a in carry_set else 0, -ds.champions[a].cost),
        reverse=True,
    )

    seed_states: List[Tuple[str, ...]] = []
    seen_seeds: Set[frozenset] = set()

    def _add_seed(seq: Sequence[str]) -> None:
        fs = frozenset(seq)
        if fs not in seen_seeds:
            seen_seeds.add(fs)
            seed_states.append(tuple(seq))

    for k in range(min(len(comp_sorted), 7), 1, -1):
        _add_seed(comp_sorted[:k])
        _add_seed(comp_by_t[:k])
    top6 = comp_sorted[:6]
    for i in range(len(top6)):
        _add_seed(top6[:i] + top6[i + 1:])
    # Also test high-value 4-unit comp subsets (guarantees e.g. Classical Jhin keeps Jhin+Thresh+Galio+Lucian!)
    if len(comp_sorted) >= 5:
        for sub in combinations(comp_sorted[:7], 4):
            _add_seed(sub)
            if len(seed_states) >= 48:
                break
    _add_seed(())

    best_board: List[str] = []
    best_key: Tuple[int, ...] = (-1,)
    for seed in seed_states:
        for b in _beam_complete(list(seed), pool, width=10):
            k = _eval(b)
            if k > best_key:
                best_key = k
                best_board = list(b)

    # If still < 9 traits (rare), try wider cheap-filler beam from 4-unit comp subsets
    if not best_board or best_key[0] == 0:
        for sub in combinations(comp_sorted[:min(len(comp_sorted), 8)], min(4, len(comp_sorted))):
            for b in _beam_complete(list(sub), cheap_fillers or fillers[:24], width=14):
                k = _eval(b)
                if k > best_key:
                    best_key = k
                    best_board = list(b)
            if best_key[0] == 1:
                break

    # Final 1-swap polish to maximize kept comp units & minimize filler cost while keeping >= 9 traits
    if best_board:
        for _ in range(15):
            improved = False
            for i in range(len(best_board)):
                for a in pool:
                    if a in best_board:
                        continue
                    nb = best_board[:i] + [a] + best_board[i + 1:]
                    nk = _eval(nb)
                    if nk > best_key:
                        best_key = nk
                        best_board = nb
                        improved = True
                        break
                if improved:
                    break
            if not improved:
                break

    best_trs = _active_trs(best_board) if best_board else []
    if len(best_trs) < 9:
        # Guaranteed fallback (zero random 5-costs: 9 cheap 1-3c/4c units activating 9 non-unique traits)
        for tpl in (
            ["DA_Ziggs19", "DA_Annie19", "DA_Galio19", "DA_Jax19", "DA_Jhin19", "DA_Lucian19", "DA_Nasus19", "DA_Swain19", "DA_Ekko19"],
            ["DA_Ziggs19", "DA_Yunara19", "DA_Annie19", "DA_Lux19", "DA_Ekko19", "DA_Jhin19", "DA_Thresh19", "DA_Galio19", "DA_Lucian19"],
        ):
            valid = [a for a in tpl if a in ds.champions]
            if len(valid) == 9:
                trs_c = _active_trs(valid)
                if len(trs_c) >= 9:
                    best_board, best_trs = valid, trs_c
                    break

    _SMEECH_SOLVER_CACHE[cache_key] = (list(best_board), list(best_trs))
    return _auto_place_members(best_board, ds, existing_map), best_trs


def _build_unlock95_board(ds: SeasonDataset, comp: TeamComp) -> Tuple[List[CompMember], str]:
    """Return (unlock_members, unlock_hint) ONLY for true 9-trait Smeech Lv9 unlock comps."""
    apis = [m.champion_api for m in comp.members if m.champion_api in ds.champions]
    if "DA_Smeech19" in apis:
        members, trs = _solve_smeech_9trait_board(ds, comp)
        comp_set = set(apis)
        kept_n = sum(1 for m in members if m.champion_api in comp_set)
        added_names = [
            ds.champions[m.champion_api].display_name
            for m in members
            if m.champion_api not in comp_set and m.champion_api in ds.champions
        ]
        swap_n = len(added_names)
        if swap_n == 1:
            add_api = next(m.champion_api for m in members if m.champion_api not in comp_set and m.champion_api in ds.champions)
            add_u = ds.champions[add_api].display_name
            base_apis = [m.champion_api for m in members if m.champion_api in comp_set]
            base_trs = set(_active_non_unique_traits(base_apis, ds))
            new_trs = [tr_nm for tr_nm in trs if tr_nm not in base_trs]
            if len(base_trs) >= 9:
                if is_en():
                    hint = f"🔓 Unlock Smeech (Lv9): your 8 comp units ALREADY have {len(base_trs)} traits — add ANY 9th unit (e.g. {add_u}) to unlock!"
                else:
                    hint = f"🔓 解锁史密奇(9级)：最终阵去掉史密奇后 8 人已自带 {len(base_trs)} 羁绊，9 级任意多上 1 张弈子（如【{add_u}】）即可直接解锁！"
            else:
                flex_suffix = ""
                if len(new_trs) == 1:
                    need_tr_nm = new_trs[0]
                    need_tid = next((tid for tid, tr in ds.traits.items() if tr.label() == need_tr_nm or tr.name == need_tr_nm), "")
                    if need_tid:
                        alts = [
                            ch.display_name
                            for ch in sorted(ds.champions.values(), key=lambda c: ({3: 0, 4: 1, 2: 2, 5: 3, 1: 4}.get(c.cost, 5), c.display_name))
                            if need_tid in ch.all_trait_ids and ch.api_name != add_api and ch.api_name not in comp_set and ch.api_name != "DA_Smeech19" and not ch.is_unlockable
                        ][:3]
                        if alts:
                            flex_suffix = (
                                f" (or any {need_tr_nm}: {'/'.join(alts)})"
                                if is_en() else
                                f"（或任意{need_tr_nm}：{'/'.join(alts)}）"
                            )
                if is_en():
                    hint = (
                        f"🔓 Unlock Smeech (Lv9): drop Smeech + add ONLY [{add_u}]{flex_suffix} → "
                        f"{len(trs)} non-unique traits! Swap back to Smeech once unlocked."
                    )
                else:
                    hint = (
                        f"🔓 解锁史密奇(9级)：最终阵去掉史密奇 + 仅补 1 张【{add_u}】{flex_suffix}即开 {len(trs)} 羁绊！解完直接换回史密奇！"
                    )
        else:
            add_s = "/".join(added_names[:4])
            if is_en():
                hint = (
                    f"🔓 Unlock Smeech (Lv9): keeps {kept_n} comp units + {swap_n} cheap fillers ({add_s}) → "
                    f"{len(trs)} non-unique traits ({'/'.join(trs[:5])}…)."
                )
            else:
                hint = (
                    f"🔓 解锁史密奇(9级)：保留本阵 {kept_n} 人 + 仅补 {swap_n} 张低费卡（{add_s}）即开 {len(trs)} 个非单人羁绊"
                    f"（{'/'.join(trs[:5])}…）｜有三纹章魔像可直接少换 2~3 张！"
                )
        return members, hint
    return [], ""


def _build_lv8_board(ds: SeasonDataset, comp: TeamComp) -> Tuple[List[CompMember], str, bool]:
    """Return (members, note, is_lv8_label). Uses official mid_members or synthesizes Lv8 board for 95/unlock comps."""
    mid_note = comp.d_time or comp.early_info
    if comp.mid_members:
        is_lv8 = len(comp.mid_members) >= 7 or len(comp.members) >= 9
        return comp.mid_members, mid_note, is_lv8

    # Synthesize Lv8 / Mid board for any 8+ unit comp lacking mid_members (e.g. sheet 爵士VN95 or meta comps)
    apis = [m.champion_api for m in comp.members if m.champion_api in ds.champions]
    if len(apis) < 7:
        return [], "", False

    existing_map = {m.champion_api: m for m in comp.members}
    # Drop 7-cost & Lv9 unlockables first, keep carries & core 1-4 costs (and at most 1 non-locked 5-cost)
    kept: List[str] = []
    five_cnt = 0
    for m in comp.members:
        ch = ds.champions.get(m.champion_api)
        if not ch or ch.cost >= 7:
            continue
        if ch.unlock_task and (ch.unlock_task.required_level or 0) >= 9:
            continue
        if ch.cost == 5:
            if m.is_carry or m.items or five_cnt < 1:
                five_cnt += 1
                kept.append(ch.api_name)
        else:
            kept.append(ch.api_name)

    target_sz = 8 if len(apis) >= 8 else 7
    kept = kept[:target_sz]
    if len(kept) < target_sz:
        comp_tids: Counter = Counter()
        for a in kept:
            for tid in ds.champions[a].all_trait_ids:
                comp_tids[tid] += 1
        cands = [
            c for c in ds.champions.values()
            if c.api_name not in kept and c.cost <= 4 and not c.is_unlockable
        ]
        cands.sort(
            key=lambda c: (sum(comp_tids[tid] for tid in c.all_trait_ids), c.cost),
            reverse=True,
        )
        for c in cands:
            if len(kept) >= target_sz:
                break
            kept.append(c.api_name)

    note = mid_note or (
        "Lv8 transition board (stabilize before pushing Lv9 & unlocking 7-costs). Click Copy for Team Planner!"
        if is_en() else
        "8级稳血过渡阵（先凑齐核心羁绊稳血上9，再切「解锁95」或「最终」）。点「复制码」一键复制！"
    )
    return _auto_place_members(kept, ds, existing_map), note, (target_sz >= 8)


def _classify_item_role(eq: Equip) -> str:
    nm = eq.name
    for role, kws in _ITEM_ROLE_KEYWORDS:
        if any(k in nm for k in kws):
            return role
    eff = eq.effect
    if "护甲" in eff or "魔抗" in eff or "最大生命值" in eff:
        return "tank"
    if "法术强度" in eff:
        return "ap"
    if "攻击速度" in eff:
        return "as"
    return "ad"


class _DraggableMiniButton(QPushButton):
    """Collapsed corner pill: click to expand, drag (>6px) to reposition the parent window."""

    drag_moved = Signal(QPoint)     # new top-left global pos
    drag_finished = Signal(QPoint)  # final top-left global pos
    clicked_clean = Signal()

    def __init__(self, text: str, tooltip: str, parent: Optional[QWidget] = None) -> None:
        super().__init__(text, parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(26)
        self.setToolTip(tooltip + "（按住拖动可调整位置）")
        self._press_global: Optional[QPoint] = None
        self._win_origin: Optional[QPoint] = None
        self._was_dragged = False

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._press_global = event.globalPosition().toPoint()
            win = self.window()
            self._win_origin = win.frameGeometry().topLeft() if win else QPoint(0, 0)
            self._was_dragged = False
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._press_global is not None and (event.buttons() & Qt.MouseButton.LeftButton):
            delta = event.globalPosition().toPoint() - self._press_global
            if not self._was_dragged and delta.manhattanLength() > 6:
                self._was_dragged = True
            if self._was_dragged and self._win_origin is not None:
                self.drag_moved.emit(self._win_origin + delta)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._press_global is not None:
            was_drag = self._was_dragged
            self._press_global = None
            self._was_dragged = False
            if was_drag:
                win = self.window()
                if win:
                    self.drag_finished.emit(win.frameGeometry().topLeft())
            else:
                self.clicked_clean.emit()
            event.accept()
            return
        super().mouseReleaseEvent(event)


class _DraggableOverlayBase(QWidget):
    """Shared smooth window-drag & double-click reset mixin for BottomLeft and BottomRight."""

    position_dragged = Signal(QPoint)       # emitted on drag end
    reset_position_requested = Signal()     # emitted on double-click of card/header

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._drag_offset: Optional[QPoint] = None
        self._dragging = False

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            self._dragging = True
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._dragging and self._drag_offset is not None and (event.buttons() & Qt.MouseButton.LeftButton):
            target = event.globalPosition().toPoint() - self._drag_offset
            self.move(target)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._dragging:
            self._dragging = False
            self._drag_offset = None
            self.position_dragged.emit(self.frameGeometry().topLeft())
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.reset_position_requested.emit()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)


class BottomLeftWindow(_DraggableOverlayBase):
    """Bottom-left panel:
    - Component Grab Priority bar (抢装优先级)
    - Core Champion 3-Piece Builds with Locked Essential ('必') vs Slot-Aligned Replaceable ('可替')
    - Equip Search button, Collapse button & Live Active Traits
    - Freely draggable (double-click header to reset corner)
    """

    open_equip_search_requested = Signal()
    close_panel_requested = Signal()
    layout_changed = Signal()

    def __init__(self, img_cache: ImageCache, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.img_cache = img_cache
        self._collapsed = False
        self._item_priors: Optional[Dict[str, List[str]]] = None
        self._ui_scale = 1.0

        self.setWindowFlags(
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

        self.champ_tooltip = ChampionTooltipCard(self.img_cache)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.card = QFrame()
        self.card.setObjectName("PanelCard")
        outer.addWidget(self.card)

        self.main_row = QHBoxLayout(self.card)
        self.main_row.setContentsMargins(8, 7, 8, 7)
        self.main_row.setSpacing(10)

        # Left column: Component priority + Core item builds
        self.items_col_w = QWidget()
        self.items_col_w.setStyleSheet("background: transparent; border: none;")
        self.items_col = QVBoxLayout(self.items_col_w)
        self.items_col.setContentsMargins(0, 0, 0, 0)
        self.items_col.setSpacing(5)
        self.main_row.addWidget(self.items_col_w, 0, Qt.AlignmentFlag.AlignTop)

        # Vertical divider
        self.divider = QFrame()
        self.divider.setFixedWidth(1)
        self.divider.setStyleSheet("background: rgba(200, 170, 110, 85); border: none;")
        self.main_row.addWidget(self.divider)

        # Right column: Live active traits
        self.traits_col_w = QWidget()
        self.traits_col_w.setStyleSheet("background: transparent; border: none;")
        self.traits_col = QVBoxLayout(self.traits_col_w)
        self.traits_col.setContentsMargins(0, 0, 0, 0)
        self.traits_col.setSpacing(4)
        self.main_row.addWidget(self.traits_col_w, 0, Qt.AlignmentFlag.AlignTop)

        # Collapsed mini pill (clickable to expand, draggable to reposition)
        self.mini_btn = _DraggableMiniButton("装备 ▲", "点击展开核心装备与当前羁绊")
        self.mini_btn.setStyleSheet(
            "QPushButton { background: qlineargradient(y1:0,y2:1,stop:0 rgba(36,54,72,235),stop:1 rgba(14,22,31,240)); "
            "border: 1px solid #C8AA6E; border-radius: 13px; padding: 2px 10px; "
            "color: #FFE594; font-size: 11px; font-weight: 800; }"
            "QPushButton:hover { background: rgba(52,78,102,245); border-color: #FFF0B8; color: #FFFFFF; }"
        )
        self.mini_btn.clicked_clean.connect(lambda: self.set_collapsed(False))
        self.mini_btn.drag_moved.connect(self.move)
        self.mini_btn.drag_finished.connect(self.position_dragged.emit)
        self.mini_btn.setVisible(False)
        outer.addWidget(self.mini_btn, 0, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignBottom)

    def retranslate_ui(self) -> None:
        self.mini_btn.setText(t("mini_items"))

    def apply_scale(self, scale: float) -> None:
        self._ui_scale = max(0.70, min(1.30, float(scale)))

    def set_collapsed(self, collapsed: bool) -> None:
        self._collapsed = collapsed
        self.card.setVisible(not collapsed)
        self.mini_btn.setVisible(collapsed)
        if collapsed:
            self.champ_tooltip.hide()
        self.layout().activate()
        self.resize(self.sizeHint())
        self.adjustSize()
        self.layout_changed.emit()

    def _ensure_item_priors(self, ds: SeasonDataset) -> Dict[str, List[str]]:
        if self._item_priors is not None:
            return self._item_priors
        by_champ: Dict[str, Counter] = {}
        for comp in ds.comps:
            for m in comp.members:
                if not m.items:
                    continue
                by_champ.setdefault(m.champion_api, Counter())
                w = 2 if comp.source in ("胜率大盘", "每日速报") else 1
                for eq in m.items[:3]:
                    by_champ[m.champion_api][eq] += w
                for beq in m.backup_items[:3]:
                    by_champ[m.champion_api][beq] += 1
        self._item_priors = {
            api: [eq for eq, _ in cnt.most_common(6)]
            for api, cnt in by_champ.items()
        }
        return self._item_priors

    def _build_display_item_rows(
        self, ds: SeasonDataset, comp: TeamComp
    ) -> List[Tuple[CompMember, List[str]]]:
        """Return up to 3-4 champions with items, covering main carry + secondary carry + main tank."""
        rows: List[Tuple[CompMember, List[str]]] = []
        used: Set[str] = set()
        for m in comp.members:
            if m.items:
                rows.append((m, list(m.items[:3])))
                used.add(m.champion_api)

        if len(rows) >= 3:
            return rows[:4]

        priors = self._ensure_item_priors(ds)
        default_tank = [
            e for e in ("DA_GargoyleStoneplate", "DA_WarmogsArmor", "DA_SpiritVisage", "DA_SunfireCape")
            if e in ds.equips
        ][:3]

        # Prioritize filling a frontline main tank first if none among existing itemized units
        has_tank = any(
            _parse_int(ds.champions[m.champion_api].attack_range, 1) <= 2
            for m, _ in rows
            if m.champion_api in ds.champions
        )
        candidates = [m for m in comp.members if m.champion_api not in used and m.champion_api in ds.champions]
        if not has_tank:
            front_cands = [
                m for m in candidates
                if _parse_int(ds.champions[m.champion_api].attack_range, 1) <= 2
            ]
            front_cands.sort(
                key=lambda m: (
                    1 if m.champion_api in priors else 0,
                    ds.champions[m.champion_api].cost,
                ),
                reverse=True,
            )
            if front_cands:
                tm = front_cands[0]
                t_items = priors.get(tm.champion_api) or default_tank
                if t_items:
                    rows.append((tm, t_items[:3]))
                    used.add(tm.champion_api)

        # Fill remaining up to 3 core units using official per-champion priors (highest cost first)
        rest = [m for m in comp.members if m.champion_api not in used and m.champion_api in priors]
        rest.sort(key=lambda m: ds.champions[m.champion_api].cost if m.champion_api in ds.champions else 0, reverse=True)
        for rm in rest:
            if len(rows) >= 3:
                break
            rows.append((rm, priors[rm.champion_api][:3]))
            used.add(rm.champion_api)

        return rows[:4]

    def _compute_slot_plan(
        self,
        ds: SeasonDataset,
        ch: Champion,
        m: CompMember,
        eq_list: List[str],
        live_stats: Optional[LiveMetaStats],
    ) -> List[Tuple[str, bool, List[str]]]:
        """Return ordered [(main_equip_api, is_locked, [backup_api1, backup_api2])] for up to 3 slots.

        - Locked essential items (official `equipment_replace.main`, or live 40k-match PC S19
          necessity >= 0.28 / play_rate >= 0.72 such as Kayle/Vayne Guinsoo) appear FIRST,
          receive a gold '必' badge, and show NO replacements beneath them.
        - Flexible slots receive up to 2 role-matched / official-backup / live-data replacements!
        """
        unit_live = (live_stats.unit_items.get(ch.display_name, {}) if live_stats else {})
        eq_by_cn = {eq.name: eq.api_name for eq in ds.equips.values() if eq.item_type == "2" and eq.is_show}

        # 1. Identify strictly irreplaceable core items
        locked: Set[str] = set(m.locked_items)
        if not locked and eq_list:
            # Infer locked items from live 40,000-match PC S19 necessity & play_rate
            for eapi in eq_list:
                eq = ds.equips.get(eapi)
                if not eq:
                    continue
                st = unit_live.get(eq.name)
                if st and (st.necessity >= 0.28 or st.play_rate >= 0.72):
                    locked.add(eapi)
            # If still none & main carry has Guinsoo / Shojin / BlueBuff / IE as slot 0, lock slot 0!
            if not locked and m.is_carry and eq_list:
                first_eq = ds.equips.get(eq_list[0])
                if first_eq and any(k in first_eq.name for k in ("鬼索", "朔极", "蓝霸符", "无尽", "饮血")):
                    locked.add(eq_list[0])

        # Order main items so locked essential items come first (priority left -> right)
        ordered_main = sorted(
            [e for e in eq_list[:3] if e in ds.equips],
            key=lambda e: (0 if e in locked else 1, eq_list.index(e)),
        )
        main_set = set(ordered_main)

        # 2. Build candidate replacement pool (official backups + live 40k-match unit builds + dataset priors)
        pool: List[str] = []

        def _add_cand(api: str) -> None:
            if not api or api in main_set or api in pool or api not in ds.equips:
                return
            eq = ds.equips[api]
            if not eq.is_show or eq.is_emblem:
                return
            # Allow craftables (2) and artifacts (6) if explicitly listed in official backups
            if eq.item_type in ("2", "6"):
                pool.append(api)

        for b in m.backup_items:
            _add_cand(b)

        if unit_live:
            live_ranked = sorted(
                unit_live.values(),
                key=lambda s: (s.play_rate * 2.2 - (s.avg_rank - 4.0) * 0.35),
                reverse=True,
            )
            for st in live_ranked:
                if st.play_rate >= 0.10:
                    capi = eq_by_cn.get(st.item_name, "")
                    if capi and ds.equips[capi].item_type == "2":
                        _add_cand(capi)

        priors = self._ensure_item_priors(ds).get(ch.api_name, [])
        for p_api in priors:
            if p_api in ds.equips and ds.equips[p_api].item_type == "2":
                _add_cand(p_api)

        # 3. Assign up to 2 role-matched replacements ONLY to non-locked slots
        used_backups: Set[str] = set()
        plan: List[Tuple[str, bool, List[str]]] = []
        for eapi in ordered_main:
            is_lock = eapi in locked
            if is_lock:
                plan.append((eapi, True, []))
                continue
            slot_role = _classify_item_role(ds.equips[eapi])
            # Prefer candidates from pool matching this slot's role, then any remaining pool item, then role defaults
            same_role = [
                c for c in pool
                if c not in used_backups and _classify_item_role(ds.equips[c]) == slot_role
            ]
            other_pool = [c for c in pool if c not in used_backups and c not in same_role]
            role_defs = [
                c for c in _DEFAULT_ROLE_FALLBACKS.get(slot_role, ())
                if c in ds.equips and c not in main_set and c not in used_backups
            ]
            picks = (same_role + other_pool + role_defs)[:2]
            used_backups.update(picks)
            plan.append((eapi, False, picks))

        return plan

    def _compute_component_priority(
        self,
        ds: SeasonDataset,
        comp: TeamComp,
        display_rows: List[Tuple[CompMember, List[str]]],
    ) -> List[str]:
        """Return ordered top 5 base components (抢装优先级)."""
        ordered: List[str] = []
        if comp.equipment_order:
            for e in comp.equipment_order:
                if e in ds.equips and ds.equips[e].item_type == "1" and e not in ordered:
                    ordered.append(e)
        if len(ordered) >= 4:
            return ordered[:5]
        cnt: Counter = Counter()
        for idx, (m, eq_list) in enumerate(display_rows):
            base_w = 3.0 if idx == 0 else (2.0 if idx == 1 else 1.4)
            locked_set = set(m.locked_items)
            for eapi in eq_list[:3]:
                eq = ds.equips.get(eapi)
                if not eq or not eq.formula:
                    continue
                w = base_w * (1.4 if eapi in locked_set else 1.0)
                for fapi in eq.formula[:2]:
                    if fapi in ds.equips and ds.equips[fapi].item_type == "1":
                        cnt[fapi] += w
        for api, _ in cnt.most_common(6):
            if api not in ordered:
                ordered.append(api)
            if len(ordered) >= 5:
                break
        return ordered[:5]

    def _compute_special_recs(
        self,
        ds: SeasonDataset,
        ch: Champion,
        slot_plan: List[Tuple[str, bool, List[str]]],
        live_stats: Optional[LiveMetaStats],
    ) -> Tuple[List[Tuple[Equip, str]], List[Tuple[Equip, str]]]:
        """Return (artifacts[:2], radiants[:2]) with rich live stats tooltips for this champion."""
        eq_by_name = {e.name: e for e in ds.equips.values() if e.is_show}
        rad_by_base: Dict[str, Equip] = {}
        for e in ds.equips.values():
            if e.is_show and e.item_type == "3":
                clean_nm = e.name.replace("光明版", "").replace("棱彩版", "").replace("光明", "").replace("璀璨", "").strip()
                if clean_nm:
                    rad_by_base[clean_nm] = e

        # 1. Live Master+ Artifacts & Radiants where this champion is a verified top holder
        is_ranged = _parse_int(ch.attack_range, 1) >= 3
        art_hits: List[Tuple[float, Equip, str]] = []
        rad_hits: List[Tuple[float, Equip, str]] = []
        seen_art: Set[str] = set()
        seen_rad: Set[str] = set()
        if live_stats and live_stats.items_by_name:
            for nm, st in live_stats.items_by_name.items():
                eq = eq_by_name.get(nm)
                if not eq or st.category not in ("artifact", "radiant"):
                    continue
                if eq.name in _SPECIAL_EXCLUDE_NAMES or nm in _SPECIAL_EXCLUDE_NAMES:
                    continue
                # Never recommend pure tank/stall artifacts (e.g. 飞升护符) to squishy backline ranged carries!
                if st.category == "artifact" and is_ranged and eq.name in _TANK_ONLY_ARTIFACTS:
                    continue
                for hu in st.top_units:
                    if hu.unit_name == ch.display_name:
                        # Guard against noisy low-sample, weak-placement, or negative-synergy (delta > -0.10) outliers!
                        if hu.samples < 40 or hu.avg_placement > 4.40:
                            break
                        if hu.delta is not None and hu.delta > -0.10:
                            break
                        d_txt = f" · Δ{hu.delta:+.2f}" if hu.delta is not None else ""
                        hu_en = (
                            f"{ch.label()} Top4 {hu.top4_rate:.0f}% · Avg {hu.avg_placement:.2f}{d_txt} ({hu.samples:,} games)"
                            if hu.top4_rate > 0 else
                            f"{ch.label()} PC Avg {hu.avg_placement:.2f}{d_txt} ({hu.samples:,} games)"
                        )
                        hu_zh = (
                            f"{ch.display_name}佩戴：前四 {hu.top4_rate:.0f}% · 均排 {hu.avg_placement:.2f}{d_txt}（{hu.samples:,}场 PC）"
                            if hu.top4_rate > 0 else
                            f"{ch.display_name}佩戴：PC实测均排 {hu.avg_placement:.2f}{d_txt}（{hu.samples:,}场）"
                        )
                        tip = (
                            f"[{st.tier} {'Artifact' if st.category == 'artifact' else 'Radiant'}] {eq.label()}\n"
                            f"{hu_en}\n"
                            f"PC Master+ Top4 {st.top4_rate:.0f}% · Win {st.win_rate:.0f}% · Avg {st.avg_placement:.2f}\n{eq.effect}"
                            if is_en() else
                            f"【{st.tier}级{'神器' if st.category == 'artifact' else '光明'}】{eq.name}\n"
                            f"{hu_zh}\n"
                            f"PC大师+全英雄：前四 {st.top4_rate:.0f}% · 吃鸡 {st.win_rate:.0f}% · 均排 {st.avg_placement:.2f}\n{eq.effect}"
                        )
                        if st.category == "artifact" and eq.api_name not in seen_art:
                            art_hits.append((hu.avg_placement, eq, tip))
                            seen_art.add(eq.api_name)
                        elif st.category == "radiant" and eq.api_name not in seen_rad:
                            rad_hits.append((hu.avg_placement, eq, tip))
                            seen_rad.add(eq.api_name)
                        break

        art_hits.sort(key=lambda x: x[0])
        rad_hits.sort(key=lambda x: x[0])

        # 2. Infer champion's true tactical role from ALL 3 items + attack range (never let Shojin/Nashor turn Jax/Eve into mana mages!)
        role_votes: Counter = Counter()
        item_names_joined = ""
        for eapi, _, _ in slot_plan[:3]:
            if eapi in ds.equips:
                eq_obj = ds.equips[eapi]
                item_names_joined += " " + eq_obj.name
                role_votes[_classify_item_role(eq_obj)] += 1

        if not is_ranged:
            if (role_votes["ap"] >= 1 or "纳什" in item_names_joined) and role_votes["tank"] < 2:
                primary_role = "ap_melee"
            elif role_votes["bruiser"] >= 2:
                primary_role = "bruiser"
            elif role_votes["tank"] >= 2:
                primary_role = "tank"
            elif role_votes["bruiser"] >= 1:
                primary_role = "bruiser"
            else:
                primary_role = "tank"
        else:
            if role_votes["as"] >= 1 and (role_votes["ad"] >= 1 or "鬼索" in item_names_joined or "红霸符" in item_names_joined):
                primary_role = "as"
            elif role_votes["ad"] >= 2 or "无尽" in item_names_joined or "轻语" in item_names_joined:
                primary_role = "ad"
            elif role_votes["ap"] >= 2:
                primary_role = "ap"
            elif role_votes:
                primary_role = role_votes.most_common(1)[0][0]
            else:
                primary_role = "ad"
        if len(art_hits) < 3:
            for aapi in _ROLE_ARTIFACT_FALLBACKS.get(primary_role, ()):
                if len(art_hits) >= 3:
                    break
                eq = ds.equips.get(aapi)
                if not eq or not eq.is_show or eq.api_name in seen_art:
                    continue
                st = live_stats.items_by_name.get(eq.name) if live_stats else None
                st_line = (
                    (f"\nGlobal Top4 {st.top4_rate:.0f}% · Win {st.win_rate:.0f}% · Avg {st.avg_placement:.2f}" if is_en() else f"\n高分段：前四 {st.top4_rate:.0f}% · 吃鸡 {st.win_rate:.0f}% · 均排 {st.avg_placement:.2f}")
                    if st else ""
                )
                tip = f"{'[Artifact]' if is_en() else '【推荐神器】'}{eq.label()}{st_line}\n{eq.effect}"
                art_hits.append((st.avg_placement if st else 4.3, eq, tip))
                seen_art.add(eq.api_name)

        # 3. Fill remaining Radiant slots by upgrading this unit's own BIS core items to Radiant (up to 3)
        if len(rad_hits) < 3:
            for eapi, _, _ in slot_plan[:3]:
                if len(rad_hits) >= 3:
                    break
                base_eq = ds.equips.get(eapi)
                if not base_eq:
                    continue
                req = rad_by_base.get(base_eq.name) or ds.equips.get(f"{eapi}_Radiant")
                if not req or not req.is_show or req.api_name in seen_rad:
                    continue
                st = live_stats.items_by_name.get(req.name) if live_stats else None
                st_line = (
                    (f"\nGlobal Top4 {st.top4_rate:.0f}% · Win {st.win_rate:.0f}% · Avg {st.avg_placement:.2f}" if is_en() else f"\n高分段：前四 {st.top4_rate:.0f}% · 吃鸡 {st.win_rate:.0f}% · 均排 {st.avg_placement:.2f}")
                    if st else ""
                )
                tip = f"{'[Radiant BIS]' if is_en() else '【推荐光明】'}{req.label()}{st_line}\n{req.effect}"
                rad_hits.append((st.avg_placement if st else 3.9, req, tip))
                seen_rad.add(req.api_name)

        return [(e, tip) for _, e, tip in art_hits[:3]], [(e, tip) for _, e, tip in rad_hits[:3]]

    def _clear_layout(self, lay) -> None:
        while lay.count():
            it = lay.takeAt(0)
            w = it.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()
            elif it.layout():
                self._clear_layout(it.layout())

    def update_view(
        self,
        ds: SeasonDataset,
        comp: Optional[TeamComp],
        active_champ_apis: List[str],
        live_stats: Optional[LiveMetaStats] = None,
    ) -> None:
        self._clear_layout(self.items_col)
        self._clear_layout(self.traits_col)

        if not comp:
            return

        s = self._ui_scale
        s_tile = max(28, int(round(36 * s)))
        s_eq = max(22, int(round(27 * s)))
        s_comp = max(11, int(round(13 * s)))
        s_rep = max(14, int(round(17 * s)))

        # --- Left: Header (Draggable!) + Equip Search + Collapse + Close ---
        self.mini_btn.setText(t("mini_items"))
        hdr_row = QHBoxLayout()
        hdr_row.setContentsMargins(0, 0, 0, 0)
        hdr_row.setSpacing(5)
        hdr_eq = QLabel(t("bl_title"))
        hdr_eq.setCursor(Qt.CursorShape.SizeAllCursor)
        hdr_eq.setToolTip("Drag header to move; double-click to reset corner" if is_en() else "按住此处（或面板空白处）可自由拖动装备栏；双击标题栏恢复左下角默认位置")
        hdr_eq.setStyleSheet("color: #FFE082; font-size: 11px; font-weight: 700;")
        hdr_row.addWidget(hdr_eq)
        hdr_row.addStretch()

        btn_search_eq = QPushButton(t("search_eq"))
        btn_search_eq.setFixedHeight(20)
        btn_search_eq.setToolTip("Open S19 Item Encyclopedia" if is_en() else "打开 S19 装备速查（可搜装备名、散件或重伤/破甲/吸血等效果）")
        btn_search_eq.setStyleSheet(
            "QPushButton { background: rgba(28,44,60,225); border: 1px solid #8A6D35; border-radius: 3px; "
            "font-size: 10px; padding: 1px 6px; color: #FFE594; font-weight: 700; }"
            "QPushButton:hover { background: rgba(46,70,92,240); border-color: #F0D28C; color: #FFFFFF; }"
        )
        btn_search_eq.clicked.connect(self.open_equip_search_requested.emit)
        hdr_row.addWidget(btn_search_eq)

        btn_fold_bl = QPushButton(t("fold"))
        btn_fold_bl.setFixedHeight(20)
        btn_fold_bl.setToolTip("收起装备与羁绊栏到小按钮")
        btn_fold_bl.setStyleSheet(
            "QPushButton { background: rgba(24,38,52,220); border: 1px solid #594624; border-radius: 3px; "
            "font-size: 10px; padding: 1px 6px; color: #C8AA6E; font-weight: 600; }"
            "QPushButton:hover { background: rgba(42,64,84,240); border-color: #C8AA6E; color: #FFF6DC; }"
        )
        btn_fold_bl.clicked.connect(lambda: self.set_collapsed(True))
        hdr_row.addWidget(btn_fold_bl)

        btn_close_bl = QPushButton("×")
        btn_close_bl.setFixedSize(20, 20)
        btn_close_bl.setToolTip("关闭左下装备栏（按 F2 或在「设置」中可重新打开）")
        btn_close_bl.setStyleSheet(
            "QPushButton { background: rgba(78,24,28,210); border: 1px solid #A84444; border-radius: 3px; "
            "font-size: 12px; padding: 0; color: #FFC8C8; font-weight: 700; }"
            "QPushButton:hover { background: rgba(145,38,44,235); border-color: #FF7878; color: #FFFFFF; }"
        )
        btn_close_bl.clicked.connect(self.close_panel_requested.emit)
        hdr_row.addWidget(btn_close_bl)
        self.items_col.addLayout(hdr_row)

        display_rows = self._build_display_item_rows(ds, comp)
        extra_trait_apis: List[str] = []
        for _m, eq_list in display_rows:
            for eapi in eq_list:
                eq = ds.equips.get(eapi)
                if eq and eq.is_emblem and eq.trait_api_id:
                    extra_trait_apis.append(eq.trait_api_id)

        # --- Component Grab Priority Strip (抢装优先级) ---
        comp_order = self._compute_component_priority(ds, comp, display_rows)
        if comp_order:
            prio_bar = QFrame()
            prio_bar.setStyleSheet(
                "QFrame { background: rgba(16, 26, 36, 185); border: 1px solid rgba(138, 109, 53, 120); border-radius: 4px; }"
            )
            pl = QHBoxLayout(prio_bar)
            pl.setContentsMargins(6, 3, 6, 3)
            pl.setSpacing(4)
            plbl = QLabel(t("carousel_prio"))
            plbl.setToolTip("Carousel component priority" if is_en() else "选秀/野怪优先拿取散件顺序（从左到右优先级递减）")
            plbl.setStyleSheet("color: #E2C278; font-size: 10px; font-weight: 700; border: none; background: transparent;")
            pl.addWidget(plbl)
            s_p = max(14, int(round(17 * s)))
            for idx_c, capi in enumerate(comp_order):
                ceq = ds.equips.get(capi)
                if not ceq:
                    continue
                if idx_c > 0:
                    arr = QLabel("›")
                    arr.setStyleSheet("color: #7D8E9E; font-size: 11px; font-weight: 700; border: none; background: transparent;")
                    pl.addWidget(arr)
                pl.addWidget(
                    ItemIconWidget(
                        ceq.image_url,
                        self.img_cache,
                        s_p,
                        "#C8AA6E" if idx_c == 0 else "#6E5A36",
                        f"#{idx_c + 1} {ceq.label()}" if is_en() else f"第{idx_c + 1}优先散件：{ceq.name}\n{ceq.effect}",
                    )
                )
            pl.addStretch()
            hint_lock = QLabel(t("bis_hint"))
            hint_lock.setStyleSheet("color: #7E92A4; font-size: 9px; border: none; background: transparent;")
            pl.addWidget(hint_lock)
            self.items_col.addWidget(prio_bar)

        if not display_rows:
            empty = QLabel(t("no_items"))
            empty.setStyleSheet("color: #7D8E9E; font-size: 11px;")
            self.items_col.addWidget(empty)
        else:
            for m, eq_list in display_rows:
                ch = ds.champions.get(m.champion_api)
                if not ch:
                    continue
                slot_plan = self._compute_slot_plan(ds, ch, m, eq_list, live_stats)
                unit_live = (live_stats.unit_items.get(ch.display_name, {}) if live_stats else {})

                row_w = QWidget()
                rlay = QHBoxLayout(row_w)
                rlay.setContentsMargins(0, 1, 0, 1)
                rlay.setSpacing(6)

                tile = ChampionTileWidget(
                    ch,
                    self.img_cache,
                    size=s_tile,
                    is_three_star=m.is_three_star,
                    show_name=True,
                )
                tile.hovered.connect(
                    lambda api, pos, items=[x[0] for x in slot_plan]: self.champ_tooltip.show_champion(
                        ds.champions[api], pos, ds, rec_items=items, show_action_hint=False
                    )
                )
                tile.unhovered.connect(self.champ_tooltip.hide)
                rlay.addWidget(tile, 0, Qt.AlignmentFlag.AlignTop)

                # Fixed-width 3-slot craftable block so the Artifact/Radiant divider aligns cleanly across all rows!
                slot_w = max(34, s_rep * 2 + 4)
                craft_wrap = QWidget()
                craft_wrap.setFixedWidth(slot_w * 3 + 8)
                c_lay = QHBoxLayout(craft_wrap)
                c_lay.setContentsMargins(0, 0, 0, 0)
                c_lay.setSpacing(4)
                c_lay.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)

                for eapi, is_locked, backups in slot_plan[:3]:
                    eq = ds.equips.get(eapi)
                    if not eq:
                        continue
                    slot_box = QWidget()
                    slot_box.setFixedWidth(slot_w)
                    slot = QVBoxLayout(slot_box)
                    slot.setContentsMargins(0, 0, 0, 0)
                    slot.setSpacing(2)
                    slot.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter)

                    comp_names = [ds.equips[f].name for f in eq.formula if f in ds.equips]
                    formula_str = f"\n合成：{' + '.join(comp_names)}" if comp_names else ""
                    lock_str = "\n★ 核心必备装备（不建议替换）" if is_locked else "\n可按下方小图标灵活替换"
                    ust = unit_live.get(eq.name)
                    stat_str = (
                        f"\n4万局实战：均排 {ust.avg_rank:.2f} · 出场率 {ust.play_rate * 100:.0f}%"
                        if ust else ""
                    )
                    tip = f"{eq.name}{formula_str}{lock_str}{stat_str}\n{eq.effect}"
                    slot.addWidget(
                        ItemIconWidget(
                            eq.image_url,
                            self.img_cache,
                            s_eq,
                            "#FFE082" if is_locked else "#C8AA6E",
                            tip,
                            badge_text=(t("bis_badge") if is_locked else ""),
                        ),
                        0,
                        Qt.AlignmentFlag.AlignHCenter,
                    )

                    # Crafting components directly underneath main item
                    if eq.formula:
                        frow = QHBoxLayout()
                        frow.setContentsMargins(0, 0, 0, 0)
                        frow.setSpacing(2)
                        frow.setAlignment(Qt.AlignmentFlag.AlignCenter)
                        for fapi in eq.formula[:2]:
                            comp_eq = ds.equips.get(fapi)
                            if comp_eq:
                                frow.addWidget(
                                    ItemIconWidget(
                                        comp_eq.image_url,
                                        self.img_cache,
                                        s_comp,
                                        "#6E5A36",
                                        comp_eq.name,
                                    )
                                )
                        slot.addLayout(frow)

                    # Replaceable icons ONLY for non-locked slots! (Locked items like Kayle Guinsoo stay clean!)
                    if not is_locked and backups:
                        rrow = QHBoxLayout()
                        rrow.setContentsMargins(0, 1, 0, 0)
                        rrow.setSpacing(2)
                        rrow.setAlignment(Qt.AlignmentFlag.AlignCenter)
                        for bapi in backups[:2]:
                            beq = ds.equips.get(bapi)
                            if not beq:
                                continue
                            b_comps = [ds.equips[f].name for f in beq.formula if f in ds.equips]
                            b_f = f"\n合成：{' + '.join(b_comps)}" if b_comps else ""
                            bst = unit_live.get(beq.name)
                            b_st = (
                                f"\n实战：均排 {bst.avg_rank:.2f} · 出场 {bst.play_rate * 100:.0f}%"
                                if bst else ""
                            )
                            btip = f"【可替换「{eq.name}」】{beq.name}{b_f}{b_st}\n{beq.effect}"
                            rrow.addWidget(
                                ItemIconWidget(
                                    beq.image_url,
                                    self.img_cache,
                                    s_rep,
                                    "#5B86AD",
                                    btip,
                                )
                            )
                        slot.addLayout(rrow)

                    c_lay.addWidget(slot_box)
                rlay.addWidget(craft_wrap, 0, Qt.AlignmentFlag.AlignTop)

                # Clean aligned Artifact (神器) & Radiant (光明) rows: full 25px crisp icons, labeled pill on left (zero badge covering icon art!)
                art_recs, rad_recs = self._compute_special_recs(ds, ch, slot_plan, live_stats)
                if art_recs or rad_recs:
                    div = QFrame()
                    div.setFixedWidth(1)
                    div.setStyleSheet("background: rgba(200, 170, 110, 110); border: none;")
                    rlay.addWidget(div)

                    sp_col = QVBoxLayout()
                    sp_col.setContentsMargins(2, 0, 0, 0)
                    sp_col.setSpacing(4)
                    sp_col.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
                    s_sp = max(22, int(round(25 * s)))
                    if art_recs:
                        arow = QHBoxLayout()
                        arow.setContentsMargins(0, 0, 0, 0)
                        arow.setSpacing(4)
                        al = QLabel(t("art_badge"))
                        al.setFixedSize(28, s_sp)
                        al.setAlignment(Qt.AlignmentFlag.AlignCenter)
                        al.setStyleSheet(
                            "color: #FFD199; background: rgba(130, 74, 24, 175); border: 1px solid #E59845; "
                            "border-radius: 3px; font-size: 10px; font-weight: 800;"
                        )
                        arow.addWidget(al)
                        for aeq, atip in art_recs[:3]:
                            arow.addWidget(
                                ItemIconWidget(
                                    aeq.image_url,
                                    self.img_cache,
                                    s_sp,
                                    "#E59845",
                                    atip,
                                )
                            )
                        arow.addStretch()
                        sp_col.addLayout(arow)
                    if rad_recs:
                        r_row = QHBoxLayout()
                        r_row.setContentsMargins(0, 0, 0, 0)
                        r_row.setSpacing(4)
                        rl_lbl = QLabel(t("rad_badge"))
                        rl_lbl.setFixedSize(28, s_sp)
                        rl_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
                        rl_lbl.setStyleSheet(
                            "color: #D2FAFF; background: rgba(24, 92, 112, 175); border: 1px solid #7CEEFF; "
                            "border-radius: 3px; font-size: 10px; font-weight: 800;"
                        )
                        r_row.addWidget(rl_lbl)
                        for req, rtip in rad_recs[:3]:
                            r_row.addWidget(
                                ItemIconWidget(
                                    req.image_url,
                                    self.img_cache,
                                    s_sp,
                                    "#7CEEFF",
                                    rtip,
                                )
                            )
                        r_row.addStretch()
                        sp_col.addLayout(r_row)
                    rlay.addLayout(sp_col)

                rlay.addStretch()
                self.items_col.addWidget(row_w)

        # --- Bottom of items_col: Recommended Augments strip for the currently selected comp! ---
        aug_objs = []
        seen_aug_nm = set()
        aug_lookup = {}
        for a in ds.augments.values():
            aug_lookup[a.api_name] = a
            if a.hex_id:
                aug_lookup[a.hex_id] = a
        for ak in (comp.augments_recomm + comp.augments_replace):
            a = aug_lookup.get(ak)
            if a and a.name not in seen_aug_nm:
                aug_objs.append(a)
                seen_aug_nm.add(a.name)
            if len(aug_objs) >= 6:
                break

        if aug_objs:
            aug_bar = QFrame()
            aug_bar.setStyleSheet(
                "QFrame { background: rgba(16, 26, 36, 195); border: 1px solid rgba(138, 109, 53, 135); border-radius: 5px; }"
            )
            av = QVBoxLayout(aug_bar)
            av.setContentsMargins(6, 4, 6, 4)
            av.setSpacing(4)

            albl = QLabel("Recommended Augments (auto 🔥 on select):" if is_en() else "推荐海克斯（选牌出现自动亮🔥金标）")
            albl.setStyleSheet("color: #FFE082; font-size: 10px; font-weight: 700; border: none; background: transparent;")
            av.addWidget(albl)

            agrid = QGridLayout()
            agrid.setContentsMargins(0, 0, 0, 0)
            agrid.setHorizontalSpacing(5)
            agrid.setVerticalSpacing(4)

            from data.live_stats import lookup_live_augment_stat
            s_aug = max(18, int(round(20 * s)))
            for idx_a, a in enumerate(aug_objs[:6]):
                ast = lookup_live_augment_stat(a, live_stats) if live_stats else None
                tier_tag = ast.tier if (ast and ast.tier in ("SS", "S", "A")) else ""
                bd_col = "#FFD659" if tier_tag in ("SS", "S") else ("#C38FFF" if a.tier == 3 else "#4E6882")
                if ast and ast.avg_placement is not None and ast.samples >= 15:
                    st_txt = (
                        f"\nTop4 {ast.top4_rate:.0f}% · Win {ast.win_rate:.0f}% · Avg {ast.avg_placement:.2f} ({ast.samples:,})"
                        if is_en() else
                        f"\nPC实测：前四 {ast.top4_rate:.0f}% · 吃鸡 {ast.win_rate:.0f}% · 均排 {ast.avg_placement:.2f}（{ast.samples:,}场）"
                    )
                elif ast and ast.tier:
                    stg_p = f" · {ast.stage_summary}" if ast.stage_summary else ""
                    st_txt = (
                        f"\nPC TFTAcademy Tier: {ast.tier}{stg_p}"
                        if is_en() else
                        f"\nPC端游评级：{ast.tier}{stg_p}（TFTAcademy 世界冠军榜）"
                    )
                else:
                    st_txt = ""
                atip = f"🔥 {'[Comp BIS Augment] ' if is_en() else '【当前阵容推荐海克斯】'}{a.label()}{st_txt}\n{a.description}"

                chip = QFrame()
                chip.setToolTip(atip)
                chip.setStyleSheet(
                    f"QFrame {{ background: rgba(24, 38, 52, 225); border: 1px solid {bd_col}; border-radius: 4px; }}"
                )
                cl = QHBoxLayout(chip)
                cl.setContentsMargins(4, 2, 5, 2)
                cl.setSpacing(4)
                cl.addWidget(ItemIconWidget(a.image_url, self.img_cache, s_aug, bd_col, atip))
                if tier_tag in ("SS", "S"):
                    tl = QLabel(tier_tag)
                    tl.setStyleSheet(
                        f"color: {'#FF8080' if tier_tag == 'SS' else '#FFD659'}; font-size: 9px; font-weight: 900; "
                        "border: none; background: transparent;"
                    )
                    cl.addWidget(tl)
                short_nm = a.label()
                if len(short_nm) > 9 and not is_en():
                    short_nm = short_nm[:8] + "…"
                elif len(short_nm) > 15 and is_en():
                    short_nm = short_nm[:14] + "…"
                nl = QLabel(short_nm)
                nl.setStyleSheet(
                    "color: #F4EFE4; font-size: 10px; font-weight: 700; border: none; background: transparent;"
                )
                cl.addWidget(nl, 1)
                agrid.addWidget(chip, idx_a // 3, idx_a % 3)

            av.addLayout(agrid)
            self.items_col.addWidget(aug_bar)

        # --- Right: Live Active Traits ---
        hdr_tr = QLabel(t("active_traits"))
        hdr_tr.setStyleSheet("color: #C8AA6E; font-size: 11px; font-weight: 700;")
        self.traits_col.addWidget(hdr_tr)

        traits = compute_active_traits(active_champ_apis, ds, extra_trait_apis=extra_trait_apis)
        shown_traits = [tr_item for tr_item in traits if tr_item[2] > 0][:8]
        if len(shown_traits) < 5:
            for tr_item in traits:
                if tr_item[2] == 0 and tr_item not in shown_traits:
                    shown_traits.append(tr_item)
                if len(shown_traits) >= 6:
                    break

        for tr, cnt, active, nxt, color_lv in shown_traits:
            fg, bg, bd = TRAIT_TIER_COLORS.get(color_lv, TRAIT_TIER_COLORS[0])
            pill = QFrame()
            pill.setStyleSheet(
                f"QFrame {{ background: {bg}; border: 1px solid {bd}; border-radius: 4px; }}"
            )
            lvl_lines = "\n".join(f"• {txt}" for _, txt in sorted(tr.levels.items()))
            pill.setToolTip(f"{tr.name}（当前 {cnt}）\n{tr.introduce}\n{lvl_lines}".strip())

            play = QHBoxLayout(pill)
            play.setContentsMargins(5, 2, 6, 2)
            play.setSpacing(5)
            play.addWidget(ItemIconWidget(tr.image_url, self.img_cache, 16, "", rounded=False))
            cnt_lbl = QLabel(f"{cnt}")
            cnt_lbl.setStyleSheet(f"color: {fg}; font-weight: 800; font-size: 11px; border: none; background: transparent;")
            play.addWidget(cnt_lbl)
            name_lbl = QLabel(tr.label())
            name_lbl.setStyleSheet(
                f"color: {'#F5EFE2' if active > 0 else '#8C9AA8'}; font-size: 11px; "
                "font-weight: 600; border: none; background: transparent;"
            )
            play.addWidget(name_lbl)
            play.addStretch()
            self.traits_col.addWidget(pill)

        self.traits_col.addStretch()
        self.items_col.addStretch()
        self.items_col.activate()
        self.traits_col.activate()
        self.main_row.activate()
        if self.card.layout():
            self.card.layout().activate()
        if self.layout():
            self.layout().activate()
        self.card.adjustSize()
        self.resize(self.sizeHint())
        self.adjustSize()
        self.layout_changed.emit()
        QTimer.singleShot(0, self._emit_post_layout)

    def _emit_post_layout(self) -> None:
        self.card.adjustSize()
        self.adjustSize()
        self.layout_changed.emit()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        QTimer.singleShot(0, self._emit_post_layout)

    def hideEvent(self, event) -> None:
        self.champ_tooltip.hide()
        super().hideEvent(event)


class HexBoardWidget(QWidget):
    """True staggered 4-row x 7-column TFT hexagonal board renderer."""

    def __init__(self, img_cache: ImageCache, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.img_cache = img_cache
        self.ds: Optional[SeasonDataset] = None
        self.members_by_cell: Dict[Tuple[int, int], CompMember] = {}
        self.pets_by_cell: Dict[Tuple[int, int], CompMember] = {}
        self._hex_centers: Dict[Tuple[int, int], QPointF] = {}
        self._hex_radius = 20.5
        self._hovered_cell: Optional[Tuple[int, int]] = None
        self.champ_tooltip = ChampionTooltipCard(self.img_cache)

        self.setMouseTracking(True)
        self.setFixedSize(320, 152)
        self.img_cache.image_loaded.connect(lambda _u: self.update())

    def set_scale(self, scale: float) -> None:
        s = max(0.70, min(1.30, float(scale)))
        self._hex_radius = 20.5 * s
        w = int(round(320 * s))
        h = int(round(152 * s))
        self.setFixedSize(w, h)
        self.update()

    def set_board(
        self,
        ds: SeasonDataset,
        members: List[CompMember],
        pets: Optional[List[CompMember]] = None,
    ) -> None:
        self.ds = ds
        self.members_by_cell.clear()
        self.pets_by_cell.clear()
        for m in members:
            if m.row is not None and m.col is not None:
                self.members_by_cell[(m.row, m.col)] = m
        for pm in (pets or []):
            if pm.row is not None and pm.col is not None:
                if (pm.row, pm.col) not in self.members_by_cell:
                    self.pets_by_cell[(pm.row, pm.col)] = pm
        self.update()

    def _hex_polygon(self, cx: float, cy: float, r: float) -> QPolygonF:
        pts = []
        for i in range(6):
            angle = math.radians(60 * i - 30)  # pointy-top hexagon
            pts.append(QPointF(cx + r * math.cos(angle), cy + r * math.sin(angle)))
        return QPolygonF(pts)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

        r = self._hex_radius
        hex_w = math.sqrt(3) * r
        row_h = 1.50 * r
        gap = max(2.0, 3.0 * (r / 20.5))
        x0 = r + 2.5
        y0 = r + 1.5

        self._hex_centers.clear()

        for row in range(1, 5):
            stagger = (hex_w + gap) * 0.5 if (row % 2 == 0) else 0.0
            for col in range(1, 8):
                cx = x0 + (col - 1) * (hex_w + gap) + stagger
                cy = y0 + (row - 1) * (row_h + 2.0)
                self._hex_centers[(row, col)] = QPointF(cx, cy)

                poly = self._hex_polygon(cx, cy, r - 1.2)
                m = self.members_by_cell.get((row, col))
                pm_pet = self.pets_by_cell.get((row, col))
                is_pet_cell = (m is None and pm_pet is not None)
                active_m = m or pm_pet
                ch = None
                if active_m and self.ds:
                    ch = (
                        self.ds.summons.get(active_m.champion_api)
                        if is_pet_cell
                        else self.ds.champions.get(active_m.champion_api)
                    )

                if ch:
                    path = QPainterPath()
                    path.addPolygon(poly)
                    path.closeSubpath()
                    p.save()
                    p.setClipPath(path)
                    p.fillPath(path, QColor("#152B32" if is_pet_cell else "#182534"))
                    pm = self.img_cache.get_pixmap(ch.portrait_url, int(r * 2.2), int(r * 2.2))
                    if pm and not pm.isNull():
                        box = QRect(int(cx - r), int(cy - r), int(r * 2), int(r * 2))
                        p.drawPixmap(box, pm)
                    else:
                        p.setPen(QColor("#7FFFD4" if is_pet_cell else "#E8DEC8"))
                        p.setFont(QFont("Microsoft YaHei UI", 8, QFont.Weight.Bold))
                        p.drawText(
                            QRectF(cx - r, cy - r, r * 2, r * 2),
                            Qt.AlignmentFlag.AlignCenter,
                            ch.display_name[:2],
                        )
                    p.restore()

                    if is_pet_cell:
                        bd_col = "#FFE58F" if self._hovered_cell == (row, col) else "#4CE0D2"
                        p.setPen(QPen(QColor(bd_col), 2.2))
                        p.setBrush(Qt.BrushStyle.NoBrush)
                        p.drawPolygon(poly)
                        # Small cyan '衍' summon tag at bottom-center of hex
                        tag_rect = QRectF(cx - 11, cy + r * 0.25, 22, 12)
                        p.setPen(Qt.PenStyle.NoPen)
                        p.setBrush(QColor(18, 42, 48, 225))
                        p.drawRoundedRect(tag_rect, 3, 3)
                        p.setPen(QColor("#66FFEE"))
                        p.setFont(QFont("Microsoft YaHei UI", 7, QFont.Weight.Bold))
                        p.drawText(tag_rect, Qt.AlignmentFlag.AlignCenter, t("pet_tag"))
                    else:
                        bd_col = "#FFE58F" if self._hovered_cell == (row, col) else cost_color(ch.cost)
                        pen_w = 2.6 if (m and m.is_carry) else 1.8
                        p.setPen(QPen(QColor(bd_col), pen_w))
                        p.setBrush(Qt.BrushStyle.NoBrush)
                        p.drawPolygon(poly)

                        if m and m.is_three_star:
                            p.setFont(QFont("Segoe UI Symbol", 7, QFont.Weight.Bold))
                            p.setPen(QColor("#000000"))
                            p.drawText(
                                QRectF(cx - r + 1, cy - r + 2, r * 2, 13),
                                Qt.AlignmentFlag.AlignHCenter,
                                "★★★",
                            )
                            p.setPen(QColor("#FFD644"))
                            p.drawText(
                                QRectF(cx - r, cy - r + 1, r * 2, 13),
                                Qt.AlignmentFlag.AlignHCenter,
                                "★★★",
                            )
                else:
                    p.setPen(QPen(QColor(115, 135, 155, 110), 1.1))
                    p.setBrush(QColor(18, 28, 38, 175))
                    p.drawPolygon(poly)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.champ_tooltip.hide()
            event.ignore()
            return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            event.ignore()
            return
        super().mouseReleaseEvent(event)

    def mouseMoveEvent(self, event) -> None:
        # Let parent drag cleanly if left mouse button is held down!
        if event.buttons() & Qt.MouseButton.LeftButton:
            self.champ_tooltip.hide()
            event.ignore()
            return
        pt = event.position()
        hit: Optional[Tuple[int, int]] = None
        for cell, center in self._hex_centers.items():
            if math.hypot(pt.x() - center.x(), pt.y() - center.y()) <= self._hex_radius * 0.9:
                hit = cell
                break

        if hit != self._hovered_cell:
            self._hovered_cell = hit
            self.update()
            if hit and self.ds:
                if hit in self.members_by_cell:
                    m = self.members_by_cell[hit]
                    ch = self.ds.champions.get(m.champion_api)
                    if ch:
                        gp = self.mapToGlobal(QPoint(int(pt.x()) - 120, int(pt.y()) - 210))
                        self.champ_tooltip.show_champion(
                            ch, gp, self.ds, rec_items=m.items, show_action_hint=False
                        )
                        return
                elif hit in self.pets_by_cell:
                    pm_pet = self.pets_by_cell[hit]
                    pet = self.ds.summons.get(pm_pet.champion_api)
                    if pet:
                        gp = self.mapToGlobal(QPoint(int(pt.x()) - 120, int(pt.y()) - 180))
                        self.champ_tooltip.show_champion(
                            pet, gp, self.ds, rec_items=[], show_action_hint=False
                        )
                        return
            self.champ_tooltip.hide()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:
        self._hovered_cell = None
        self.champ_tooltip.hide()
        self.update()
        super().leaveEvent(event)


class BottomRightWindow(QWidget):
    """Bottom-right panel: 4x7 Tactical Hex Board with 4 stages (Early / Lv6 / Lv7-8 / Final + optional Unlock95)."""

    position_dragged = Signal(QPoint)          # kept for controller compatibility (bottom-right stays cleanly anchored)
    position_reset_requested = Signal()
    close_panel_requested = Signal()
    layout_changed = Signal()
    copy_stage_code_requested = Signal(list, str)  # (list[champion_api], stage_label)

    def __init__(self, img_cache: ImageCache, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.img_cache = img_cache
        self._ds: Optional[SeasonDataset] = None
        self._comp: Optional[TeamComp] = None
        self._mode = "final"
        self._collapsed = False
        self._unlock95_members: List[CompMember] = []
        self._unlock95_note: str = ""
        self._stage_boards: Dict[str, Tuple[List[CompMember], str, str]] = {}
        self._active_members: List[CompMember] = []

        self.setWindowFlags(
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        # Expanded full hex-board card
        self.full_card = QFrame()
        self.full_card.setObjectName("PanelCard")
        outer.addWidget(self.full_card)

        lay = QVBoxLayout(self.full_card)
        lay.setContentsMargins(8, 6, 8, 6)
        lay.setSpacing(4)

        # Row 1: Clean Title + Copy Stage Code + Fold + Close (no drag clutter!)
        hdr = QHBoxLayout()
        hdr.setSpacing(4)
        self.lbl_title = QLabel("推荐站位")
        self.lbl_title.setStyleSheet("color: #FFE082; font-size: 11px; font-weight: 700;")
        hdr.addWidget(self.lbl_title)
        hdr.addStretch()

        self.btn_copy_stage = QPushButton("复制码")
        self.btn_copy_stage.setFixedHeight(20)
        self.btn_copy_stage.setToolTip("一键复制当前所选阶段（前期 / 6级 / 7-8级 / 解锁95 / 最终）的小队规划器代码")
        self.btn_copy_stage.setStyleSheet(
            "QPushButton { background: rgba(24, 68, 76, 225); border: 1px solid #4FC3D9; border-radius: 3px; "
            "font-size: 10px; padding: 1px 6px; color: #A6F4FF; font-weight: 700; }"
            "QPushButton:hover { background: rgba(36, 98, 108, 240); border-color: #9CF6FF; color: #FFFFFF; }"
        )
        self.btn_copy_stage.clicked.connect(self._emit_copy_current_stage)
        hdr.addWidget(self.btn_copy_stage)

        self.btn_collapse = QPushButton("收起")
        self.btn_collapse.setFixedHeight(20)
        self.btn_collapse.setToolTip("收起站位图到右下角小按钮")
        self.btn_collapse.setStyleSheet("font-size: 10px; padding: 1px 6px; color: #C8AA6E;")
        self.btn_collapse.clicked.connect(lambda: self.set_collapsed(True))
        hdr.addWidget(self.btn_collapse)

        self.btn_close_br = QPushButton("×")
        self.btn_close_br.setFixedSize(20, 20)
        self.btn_close_br.setToolTip("关闭右下站位图（按 F2 或在「设置」中可重新打开）")
        self.btn_close_br.setStyleSheet(
            "QPushButton { background: rgba(78,24,28,210); border: 1px solid #A84444; border-radius: 3px; "
            "font-size: 12px; padding: 0; color: #FFC8C8; font-weight: 700; }"
            "QPushButton:hover { background: rgba(145,38,44,235); border-color: #FF7878; color: #FFFFFF; }"
        )
        self.btn_close_br.clicked.connect(self.close_panel_requested.emit)
        hdr.addWidget(self.btn_close_br)
        lay.addLayout(hdr)

        # Row 2: Chronological 4-Stage Tabs (前期 -> 6级 -> 7级/8级 -> [解锁95] -> 最终)
        stage_row = QHBoxLayout()
        stage_row.setSpacing(4)

        self.btn_early = QPushButton("前期")
        self.btn_early.setFixedHeight(21)
        self.btn_early.setToolTip("4~5 人口前期打工站位")
        self.btn_early.setStyleSheet("font-size: 10px; padding: 1px 7px;")
        self.btn_early.setProperty("active", "false")
        self.btn_early.clicked.connect(lambda: self._switch_mode("early"))
        stage_row.addWidget(self.btn_early)

        self.btn_lv6 = QPushButton("6级")
        self.btn_lv6.setFixedHeight(21)
        self.btn_lv6.setToolTip("6 人口 D 牌 / 中期关键过渡站位")
        self.btn_lv6.setStyleSheet("font-size: 10px; padding: 1px 7px;")
        self.btn_lv6.setProperty("active", "false")
        self.btn_lv6.clicked.connect(lambda: self._switch_mode("lv6"))
        stage_row.addWidget(self.btn_lv6)

        self.btn_mid = QPushButton("8级")
        self.btn_mid.setFixedHeight(21)
        self.btn_mid.setToolTip("7级 / 8级 锁血成型站位")
        self.btn_mid.setStyleSheet("font-size: 10px; padding: 1px 7px;")
        self.btn_mid.setProperty("active", "false")
        self.btn_mid.clicked.connect(lambda: self._switch_mode("mid"))
        stage_row.addWidget(self.btn_mid)

        self.btn_unlock95 = QPushButton("解锁95")
        self.btn_unlock95.setFixedHeight(21)
        self.btn_unlock95.setToolTip("9级 9羁绊解锁史密奇过渡阵，点上方「复制码」一键粘贴")
        self.btn_unlock95.setStyleSheet(
            "QPushButton { font-size: 10px; padding: 1px 6px; color: #FFE594; border-color: #B5924E; }"
            "QPushButton[active='true'] { background: rgba(145, 110, 34, 235); color: #FFFFFF; border-color: #FFF0B8; font-weight: 700; }"
        )
        self.btn_unlock95.setProperty("active", "false")
        self.btn_unlock95.setVisible(False)
        self.btn_unlock95.clicked.connect(lambda: self._switch_mode("unlock95"))
        stage_row.addWidget(self.btn_unlock95)

        self.btn_final = QPushButton("最终")
        self.btn_final.setFixedHeight(21)
        self.btn_final.setToolTip("最终大成站位（含 S19 衍生物位置）")
        self.btn_final.setStyleSheet("font-size: 10px; padding: 1px 7px;")
        self.btn_final.setProperty("active", "true")
        self.btn_final.clicked.connect(lambda: self._switch_mode("final"))
        stage_row.addWidget(self.btn_final)

        stage_row.addStretch()
        lay.addLayout(stage_row)

        self.board = HexBoardWidget(self.img_cache)
        lay.addWidget(self.board)

        self.lbl_tip = QLabel()
        self.lbl_tip.setWordWrap(True)
        self.lbl_tip.setFixedWidth(320)
        self.lbl_tip.setStyleSheet("color: #A9B9C8; font-size: 10px; padding-top: 2px;")
        lay.addWidget(self.lbl_tip)

        # Collapsed mini pill (fixed in bottom-right, click to expand)
        self.mini_btn = QPushButton("站位 ▲")
        self.mini_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.mini_btn.setFixedHeight(26)
        self.mini_btn.setToolTip("点击展开 4×7 推荐站位图")
        self.mini_btn.setStyleSheet(
            "QPushButton { background: qlineargradient(y1:0,y2:1,stop:0 rgba(36,54,72,235),stop:1 rgba(14,22,31,240)); "
            "border: 1px solid #C8AA6E; border-radius: 13px; padding: 2px 10px; "
            "color: #FFE594; font-size: 11px; font-weight: 800; }"
            "QPushButton:hover { background: rgba(52,78,102,245); border-color: #FFF0B8; color: #FFFFFF; }"
        )
        self.mini_btn.clicked.connect(lambda: self.set_collapsed(False))
        self.mini_btn.setVisible(False)
        outer.addWidget(self.mini_btn, 0, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignBottom)
        self.retranslate_ui()

    def _emit_copy_current_stage(self) -> None:
        if not self._active_members:
            return
        apis = [m.champion_api for m in self._active_members]
        mid_lbl = self._stage_boards["mid"][2] if "mid" in self._stage_boards else t("board_lv8")
        stage_names = {
            "final": t("board_final"),
            "unlock95": t("board_unlock95"),
            "mid": mid_lbl,
            "lv6": t("board_lv6"),
            "early": t("board_early"),
        }
        self.copy_stage_code_requested.emit(apis, stage_names.get(self._mode, t("board_final")))

    def retranslate_ui(self) -> None:
        self.lbl_title.setText(t("br_title"))
        self.btn_final.setText(t("board_final"))
        self.btn_unlock95.setText(t("board_unlock95"))
        self.btn_lv6.setText(t("board_lv6"))
        mid_lbl = self._stage_boards["mid"][2] if "mid" in self._stage_boards else t("board_lv8")
        self.btn_mid.setText(mid_lbl)
        self.btn_early.setText(t("board_early"))
        self.btn_copy_stage.setText(t("copy_stage_code"))
        self.btn_collapse.setText(t("fold"))
        self.mini_btn.setText(t("mini_board"))
        self.board.update()

    def apply_scale(self, scale: float) -> None:
        s = max(0.70, min(1.30, float(scale)))
        self.board.set_scale(s)
        self.lbl_tip.setFixedWidth(self.board.width())
        self._render()

    def set_collapsed(self, collapsed: bool) -> None:
        self._collapsed = collapsed
        self.full_card.setVisible(not collapsed)
        self.mini_btn.setVisible(collapsed)
        if collapsed:
            self.board.champ_tooltip.hide()
        self.layout().activate()
        self.resize(self.sizeHint())
        self.adjustSize()
        self.layout_changed.emit()

    def _switch_mode(self, mode: str) -> None:
        self._mode = mode
        for b, m in (
            (self.btn_early, "early"),
            (self.btn_lv6, "lv6"),
            (self.btn_mid, "mid"),
            (self.btn_unlock95, "unlock95"),
            (self.btn_final, "final"),
        ):
            b.setProperty("active", "true" if mode == m else "false")
            b.style().unpolish(b)
            b.style().polish(b)
        self._render()

    def update_view(self, ds: SeasonDataset, comp: Optional[TeamComp]) -> None:
        self._ds = ds
        self._comp = comp
        self._mode = "final"
        if comp:
            from data.formations import build_comp_stage_boards
            self._stage_boards = build_comp_stage_boards(ds, comp)
            self._unlock95_members, self._unlock95_note = _build_unlock95_board(ds, comp)
        else:
            self._stage_boards = {}
            self._unlock95_members, self._unlock95_note = [], ""

        self.btn_early.setVisible("early" in self._stage_boards)
        self.btn_lv6.setVisible("lv6" in self._stage_boards)
        if "mid" in self._stage_boards:
            self.btn_mid.setText(self._stage_boards["mid"][2])
            self.btn_mid.setVisible(True)
        else:
            self.btn_mid.setVisible(False)
        self.btn_unlock95.setVisible(bool(self._unlock95_members))
        self._switch_mode("final")

    def _render(self) -> None:
        if not self._ds or not self._comp:
            return
        if self._mode == "unlock95" and self._unlock95_members:
            members = self._unlock95_members
            note = self._unlock95_note
        elif self._mode in self._stage_boards:
            members, note, _ = self._stage_boards[self._mode]
        else:
            members = self._comp.members
            note = self._comp.location_info
            from data.formations import get_final_board_provenance
            prov = get_final_board_provenance(self._ds, self._comp)
            if prov:
                note = f"{prov}\n{note}" if note else prov
            if self._unlock95_members and self._unlock95_note:
                unlock_short = (
                    "Tip: Switch to [Unlock95] to view & copy the 9-trait Smeech unlock board!"
                    if is_en() else
                    "提示：本阵含9羁绊史密奇，可切上方「解锁95」查看并一键复制9羁绊小队码！"
                )
                note = f"{unlock_short}\n{note}" if note else unlock_short

        self._active_members = list(members)
        pets = self._comp.board_pets if self._mode == "final" else []
        self.board.set_board(self._ds, members, pets=pets)
        if note:
            clipped = note if len(note) <= 136 else note[:136] + "…"
            self.lbl_tip.setText(clipped)
            self.lbl_tip.setToolTip(note)
            self.lbl_tip.setStyleSheet(
                "color: #FFE594; font-size: 10px; font-weight: 600; padding-top: 2px;"
                if self._mode == "unlock95" else
                "color: #A9B9C8; font-size: 10px; padding-top: 2px;"
            )
            self.lbl_tip.setMinimumHeight(self.lbl_tip.heightForWidth(self.board.width()) + 4)
            self.lbl_tip.setVisible(True)
        else:
            self.lbl_tip.setMinimumHeight(0)
            self.lbl_tip.setVisible(False)
        self.layout().activate()
        self.resize(self.sizeHint())
        self.adjustSize()
        self.layout_changed.emit()

    def hideEvent(self, event) -> None:
        self.board.champ_tooltip.hide()
        super().hideEvent(event)
