"""S19 Tactical Hex Positioning & 4-Stage (Early / Lv6 / Lv7-8 / Final) Board Engine.

Provides:
1. Tactically grounded role-aware hex placement (solo tanks, melee carries beside main tank,
   assassin flankers, split-corner AP carries vs single-side AD focus-fire, fragile low-cost
   frontliners kept away from melee carries).
2. Hand-tuned S19 Challenger / one-sheet formations & 4-stage progressions (前期 -> 6级 -> 7/8级 -> 最终)
   for mainstream S19 meta comps, with concise tactical rationale on every stage.
"""
from __future__ import annotations

from collections import Counter
from typing import Dict, List, Optional, Set, Tuple

from i18n import is_en
from models import CompMember, SeasonDataset, TeamComp

# Role sets for S19 tactical placement when no hand-tuned override applies
_FLANK_ASSASSINS = {"奇亚娜", "伊芙琳", "派克", "阿卡丽", "凯南"}
_MELEE_CARRIES = {"贾克斯", "佛耶戈", "贝蕾亚", "永恩", "亚索", "蔚", "格雷福斯", "雷克顿", "瑟提"}
_SOLO_OR_MAIN_TANKS = {
    "内瑟斯", "锤石", "阿利斯塔", "可酷伯", "蒙多医生", "扎克", "约里克",
    "俄洛伊", "古拉加斯", "盖伦", "莫德凯撒", "布隆", "蕾欧娜", "塔里克", "安妮", "芮尔",
}
_FRAGILE_SPLASH_FRONT = {"奎桑提", "凯隐"}
_SAME_SIDE_FOCUS_CARRIES = {"薇恩", "格雷福斯", "崔斯特"}


def _parse_range(raw) -> int:
    try:
        return int(float(str(raw or 1).strip()))
    except Exception:
        return 1


def place_board_tactically(
    members: List[CompMember],
    ds: SeasonDataset,
    exact_coords: Optional[Dict[str, Tuple[int, int]]] = None,
    force_reposition: bool = False,
) -> None:
    """Assign tactically sound 1-indexed (row 1..4, col 1..7) hex coordinates without collisions."""
    if not members:
        return

    if force_reposition:
        for m in members:
            m.row, m.col = None, None

    occupied: Set[Tuple[int, int]] = set()
    # 1. Apply hand-tuned exact coordinates first (highest authority!)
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

    # Sort unplaced by tactical priority: main tank -> melee carry -> flank -> ranged carry -> other front -> ranged support
    main_tanks: List[CompMember] = []
    melee_carries: List[CompMember] = []
    flankers: List[CompMember] = []
    other_front: List[CompMember] = []
    fragile_front: List[CompMember] = []
    ranged_carries: List[CompMember] = []
    ranged_support: List[CompMember] = []

    for m in unplaced:
        ch = ds.champions.get(m.champion_api)
        if not ch:
            other_front.append(m)
            continue
        nm = ch.display_name
        rng = _parse_range(ch.attack_range)
        if rng >= 3:
            if m.is_carry or len(m.items) >= 2:
                ranged_carries.append(m)
            else:
                ranged_support.append(m)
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

    # Place main tanks first in center/front absorb slots
    main_tanks.sort(key=lambda m: (len(m.items), ds.champions[m.champion_api].cost if m.champion_api in ds.champions else 0), reverse=True)
    tank_slots = [(1, 4), (1, 3), (1, 5), (1, 2), (1, 6), (2, 4), (2, 3), (2, 5)]
    for m in main_tanks:
        m.row, m.col = _pick(tank_slots)

    # Melee carries go semi-edge beside main tank (NOT center 1,4 where whole enemy team focuses them)
    melee_carry_slots = [(1, 2), (1, 6), (1, 1), (2, 5), (2, 2), (1, 5), (1, 3)]
    for m in melee_carries:
        m.row, m.col = _pick(melee_carry_slots)

    # Flankers/assassins go outer flank slots to dive enemy backline corners
    flank_slots = [(1, 7), (2, 6), (1, 6), (1, 1), (2, 1), (2, 7)]
    for m in flankers:
        m.row, m.col = _pick(flank_slots)

    # Remaining frontliners fill row 1/2
    front_fill = [(1, 5), (1, 3), (1, 6), (1, 2), (2, 4), (2, 5), (2, 3), (1, 1), (1, 7), (2, 6), (2, 2)]
    for m in other_front:
        m.row, m.col = _pick(front_fill)

    # Fragile splash frontliners stay far away from melee carries (row 2 or far edge)
    fragile_slots = [(2, 7), (2, 1), (1, 7), (2, 6), (2, 2), (3, 7), (3, 1)]
    for m in fragile_front:
        m.row, m.col = _pick(fragile_slots)

    # Ranged carries: split corners (4,7) & (4,1) against AOE, unless single-side AD door-opening comp!
    ranged_carries.sort(key=lambda m: (m.is_carry, len(m.items), ds.champions[m.champion_api].cost if m.champion_api in ds.champions else 0), reverse=True)
    if same_side_ad:
        rc_slots = [(4, 7), (4, 6), (4, 5), (3, 7), (4, 1), (4, 2)]
    else:
        rc_slots = [(4, 7), (4, 1), (4, 6), (4, 2), (4, 5), (4, 3)]
    for m in ranged_carries:
        m.row, m.col = _pick(rc_slots)

    # Ranged supports fill middle/opposite backline
    rs_slots = [(4, 3), (4, 4), (4, 2), (4, 5), (4, 6), (4, 1), (3, 6), (3, 2), (3, 7), (3, 1)]
    for m in ranged_support:
        m.row, m.col = _pick(rs_slots)

    # Any extreme overflow fallback
    all_slots = [(r, c) for r in (2, 3, 1, 4) for c in (4, 5, 3, 6, 2, 7, 1)]
    for m in unplaced:
        if m.row is None or m.col is None:
            m.row, m.col = _pick(all_slots)


# ======================================================================================
# Curated S19 Tactical Formations & 4-Stage Progressions (前期 -> 6级 -> 7/8级 -> 最终)
# Coords are 1-indexed (row 1=frontline .. row 4=backline, col 1=left .. col 7=right).
# ======================================================================================
S19_FORMATIONS: List[Dict] = [
    # 1. 6护卫贾克斯 + 萨勒芬妮 (Lv6 Reroll!)
    {
        "units": ["贾克斯", "萨勒芬妮"],
        "early": {
            "units": [("内瑟斯", 1, 2), ("贾克斯", 1, 1), ("莉莉娅", 1, 4), ("凯南", 1, 6), ("萨勒芬妮", 4, 7)],
            "note": "前期(5人口)：2-3选秀前D4下解锁萨勒芬妮！狗头(1,2)贴武器(1,1)先吃伤，芬妮(4,7)安全沉底。",
        },
        "lv6": {
            "units": [("贾克斯", 1, 1), ("内瑟斯", 1, 2), ("莉莉娅", 1, 4), ("蕾欧娜", 1, 6), ("凯南", 2, 3), ("萨勒芬妮", 4, 7)],
            "note": "6级慢D三星阵：开4护卫+芬妮慢D三星贾克斯/芬妮+狗头/莉莉娅/凯南（若上奎桑提放最远端1,7，绝不贴武器！）。",
        },
        "mid": {
            "label": "7级",
            "units": [("贾克斯", 1, 1), ("内瑟斯", 1, 2), ("莉莉娅", 1, 4), ("凯南", 1, 5), ("蕾欧娜", 1, 6), ("奎桑提", 2, 7), ("萨勒芬妮", 4, 7)],
            "note": "7级6护卫质变：狗头紧贴武器同侧吸收第一波锁头，奎桑提太脆丢异侧二排(2,7)绝不站武器旁防暴毙！",
        },
        "final_coords": {
            "贾克斯": (1, 1), "内瑟斯": (1, 2), "蔚": (1, 3), "莉莉娅": (1, 5),
            "蕾欧娜": (1, 6), "凯南": (2, 3), "奎桑提": (2, 7), "萨勒芬妮": (4, 7),
        },
    },
    # 2. 爵士天使·凯尔&梅尔
    {
        "units": ["凯尔", "梅尔"],
        "exclude_units": ["莫德凯撒"],
        "early": {
            "units": [("奥拉夫", 1, 4), ("洛克", 1, 3), ("加里奥", 1, 5), ("斯维因", 2, 4), ("艾希", 4, 7)],
            "note": "前期(5人口)：1阶段给海之歌2装秒解艾希开2迅击连胜打工，红霸符/攻速装直接合给艾希保血。",
        },
        "lv6": {
            "units": [("约里克", 1, 4), ("奥拉夫", 1, 3), ("洛克", 1, 5), ("斯维因", 1, 6), ("巴德", 4, 2), ("艾希", 4, 7)],
            "note": "6级稳血阵：3五杀+迅击+爵士过渡，稳健攒钱冲7级解锁凯尔。",
        },
        "mid": {
            "label": "8级",
            "units": [("约里克", 1, 4), ("洛克", 1, 3), ("奥拉夫", 1, 5), ("斯维因", 1, 6), ("加里奥", 1, 2), ("巴德", 4, 2), ("梅尔", 4, 1), ("凯尔", 4, 7)],
            "note": "8级锁血阵：约里克中路主坦，凯尔(4,7)与梅尔(4,1)分站左右底角防AOE（装备少时可下梅尔换吉格斯开4迅击）。",
        },
        "final_coords": {
            "约里克": (1, 4), "洛克": (1, 3), "奥拉夫": (1, 5), "斯维因": (1, 6),
            "加里奥": (1, 2), "史密奇": (2, 6), "巴德": (4, 3), "梅尔": (4, 1), "凯尔": (4, 7),
        },
    },
    # 3. 非主流·奇亚娜&伊芙琳 (纯4/5非主流+3真伤，无需K/DA!)
    {
        "units": ["奇亚娜", "伊芙琳"],
        "exclude_units": ["卡莎", "妮蔻"],
        "early": {
            "units": [("古拉加斯", 1, 4), ("艾克", 1, 3), ("凯南", 1, 5), ("奇亚娜", 1, 6), ("莎弥拉", 4, 7)],
            "note": "前期(5人口)：3不同非主流（或真伤）秒解伊芙琳，完全不需要K/DA！大剑先给奇亚娜打工连胜。",
        },
        "lv6": {
            "units": [("古拉加斯", 1, 4), ("艾克", 1, 3), ("奎桑提", 1, 2), ("凯南", 2, 4), ("奇亚娜", 1, 6), ("伊芙琳", 2, 6)],
            "note": "6级慢D阵：3真伤+2非主流+2护卫+2主宰，酒桶/艾克顶前，奇亚娜(1,6)+伊芙琳(2,6)同侧斜切敌方底角主C！",
        },
        "mid": {
            "label": "7级",
            "units": [("古拉加斯", 1, 4), ("艾克", 1, 3), ("奎桑提", 1, 2), ("凯南", 2, 4), ("格雷福斯", 2, 5), ("奇亚娜", 1, 6), ("伊芙琳", 2, 6)],
            "note": "7级慢D三星伊芙琳：开3非主流+3真伤+2主宰+2护卫，奇亚娜+寡妇同侧斜切后排，上8补阿萝拉开4非主流、上9补派克开5非主流！",
        },
        "final_coords": {
            "古拉加斯": (1, 4), "艾克": (1, 3), "奎桑提": (1, 2), "凯南": (2, 4),
            "格雷福斯": (2, 5), "奇亚娜": (1, 6), "伊芙琳": (2, 6), "派克": (1, 7), "阿萝拉": (4, 1),
        },
    },
    # 4. 15星K/DA·伊芙琳 [KDA转上限]
    {
        "units": ["伊芙琳", "奇亚娜", "卡莎"],
        "early": {
            "units": [("古拉加斯", 1, 4), ("莉莉娅", 1, 3), ("妮蔻", 1, 5), ("奇亚娜", 1, 6), ("阿狸", 4, 7)],
            "note": "前期(5人口)：有K/DA转职/巨星能量时挂3 K/DA偷跑解伊芙琳，转职给奇亚娜。",
        },
        "lv6": {
            "units": [("艾克", 1, 2), ("妮蔻", 1, 3), ("莉莉娅", 1, 5), ("古拉加斯", 1, 6), ("伊芙琳", 2, 6), ("奇亚娜", 1, 7)],
            "note": "6级慢D三星：酒桶(1,6)+寡妇(2,6)+奇亚娜(1,7)同侧竖排站位，开局直接斜飞偷敌方底角！",
        },
        "mid": {
            "label": "7级",
            "units": [("艾克", 1, 2), ("妮蔻", 1, 3), ("莉莉娅", 1, 5), ("古拉加斯", 1, 6), ("伊芙琳", 2, 6), ("奇亚娜", 1, 7), ("卡莎", 4, 1)],
            "note": "7级凑15星K/DA：上2★卡莎(4,1)替代低星挂件触发15星K/DA质变，慢追三星寡妇/奇亚娜/酒桶。",
        },
        "final_coords": {
            "阿卡丽": (1, 1), "妮蔻": (1, 3), "莉莉娅": (1, 4), "艾克": (1, 5),
            "古拉加斯": (1, 6), "伊芙琳": (2, 6), "奇亚娜": (1, 7), "卡莎": (4, 1),
        },
    },
    # 5. 非主流·阿萝拉&梅尔 (兔兔牛牛)
    {
        "units": ["阿萝拉", "梅尔"],
        "early": {
            "units": [("加里奥", 1, 4), ("洛克", 1, 3), ("斯维因", 1, 5), ("巴德", 4, 2), ("萨勒芬妮", 4, 7)],
            "note": "前期(5人口)：摇滚恶魔/法师带青龙刀法爆连胜保血；3-7野怪给后排戴锁子甲装顺手解阿利斯塔。",
        },
        "lv6": {
            "units": [("阿利斯塔", 1, 4), ("洛克", 1, 3), ("加里奥", 1, 5), ("斯维因", 2, 3), ("巴德", 4, 2), ("阿萝拉", 4, 7)],
            "note": "6级过渡：牛头单顶第一排正中(1,4)吃满聚怪控制，稳血存钱7级卡85金解派克。",
        },
        "mid": {
            "label": "7级",
            "units": [("阿利斯塔", 1, 4), ("洛克", 1, 2), ("加里奥", 1, 6), ("斯维因", 2, 3), ("巴德", 4, 4), ("梅尔", 4, 1), ("阿萝拉", 4, 7)],
            "note": "7级存85金解派克：阿萝拉(4,7)与梅尔(4,1)左右底角分站防吃同一套AOE。",
        },
        "final_coords": {
            "阿利斯塔": (1, 4), "洛克": (1, 2), "加里奥": (1, 6), "斯维因": (2, 3),
            "派克": (1, 7), "巴德": (4, 4), "梅尔": (4, 1), "阿萝拉": (4, 7),
        },
    },
    # 6. 主宰·薇恩&格雷福斯 (单侧开门集火)
    {
        "units": ["薇恩", "格雷福斯"],
        "early": {
            "units": [("奥拉夫", 1, 4), ("塔里克", 1, 5), ("约里克", 1, 3), ("纳尔", 4, 6), ("薇恩", 4, 7)],
            "note": "前期(5人口)：羊刀优先合给薇恩/打工射手，前排挂主宰保血，攒5星级摇滚/花射解薇恩。",
        },
        "lv6": {
            "units": [("约里克", 1, 4), ("奥拉夫", 1, 3), ("塔里克", 1, 5), ("格雷福斯", 2, 6), ("纳尔", 4, 6), ("薇恩", 4, 7)],
            "note": "6级过渡：主宰前排顶前，男枪+薇恩+纳尔全站右侧单边集火撕开缺口，7级解扎克。",
        },
        "mid": {
            "label": "8级",
            "units": [("约里克", 1, 4), ("奥拉夫", 1, 3), ("扎克", 1, 5), ("塔里克", 1, 6), ("格雷福斯", 2, 6), ("纳尔", 4, 5), ("崔斯特", 4, 6), ("薇恩", 4, 7)],
            "note": "8级单侧开门阵：扎克(1,5)主坦抗伤，薇恩(4,7)+卡牌(4,6)+男枪(2,6)同侧集火秒杀一侧前排！",
        },
        "final_coords": {
            "奥拉夫": (1, 3), "约里克": (1, 4), "扎克": (1, 5), "塔里克": (1, 6),
            "派克": (1, 7), "格雷福斯": (2, 6), "纳尔": (4, 5), "崔斯特": (4, 6), "薇恩": (4, 7),
        },
    },
    # 7. 古典乐·烬&弗拉基米尔
    {
        "units": ["烬", "弗拉基米尔"],
        "early": {
            "units": [("内瑟斯", 1, 4), ("加里奥", 1, 3), ("奎桑提", 1, 5), ("卢锡安", 4, 6), ("烬", 4, 7)],
            "note": "前期(5人口)：2古典开局早叠沉醉，狗头顶第一排，无尽/轻语先给烬或打工物理C保血。",
        },
        "lv6": {
            "units": [("内瑟斯", 1, 4), ("加里奥", 1, 3), ("奎桑提", 1, 5), ("弗拉基米尔", 2, 4), ("卢锡安", 4, 5), ("烬", 4, 7)],
            "note": "6级过渡：4古典叠275秒沉醉解锤石，8级仅放1人前两排可顺手解吸血鬼。",
        },
        "mid": {
            "label": "8级",
            "units": [("锤石", 1, 4), ("内瑟斯", 1, 5), ("加里奥", 1, 3), ("奎桑提", 1, 6), ("弗拉基米尔", 2, 5), ("梅尔", 4, 1), ("卢锡安", 4, 3), ("烬", 4, 7)],
            "note": "8级锁血阵：锤石+狗头第一排顶伤，吸血鬼二排护阵，烬(4,7)与梅尔(4,1)分站左右底角拉满穿透。",
        },
        "final_coords": {
            "加里奥": (1, 3), "锤石": (1, 4), "内瑟斯": (1, 5), "奎桑提": (1, 6),
            "弗拉基米尔": (2, 5), "史密奇": (2, 6), "梅尔": (4, 1), "卢锡安": (4, 3), "烬": (4, 7),
        },
    },
    # 8. 高能流行·萨勒芬妮&吉格斯 (Lv6 Reroll!)
    {
        "units": ["萨勒芬妮", "吉格斯"],
        "early": {
            "units": [("可酷伯", 1, 4), ("盖伦", 2, 3), ("璐璐", 4, 2), ("吉格斯", 4, 1), ("萨勒芬妮", 4, 7)],
            "note": "前期(5人口)：2-3前D4下解芬妮、2★炸弹戴1装解可酷伯！可酷伯(1,4)单顶正中聚怪。",
        },
        "lv6": {
            "units": [("可酷伯", 1, 4), ("盖伦", 2, 3), ("崔丝塔娜", 4, 3), ("璐璐", 4, 2), ("吉格斯", 4, 1), ("萨勒芬妮", 4, 7)],
            "note": "6级慢D三星阵：可酷伯单顶(1,4)聚怪，吉格斯(4,1)与萨勒芬妮(4,7)分站左右底角防AOE，慢D三星吉格斯/可酷伯/芬妮！",
        },
        "mid": {
            "label": "7级",
            "units": [("可酷伯", 1, 4), ("盖伦", 2, 3), ("斯维因", 2, 5), ("崔丝塔娜", 4, 3), ("璐璐", 4, 2), ("吉格斯", 4, 1), ("萨勒芬妮", 4, 7)],
            "note": "7级稳血：二排补盖伦+斯维因防前排融化，攒900热度解锁提莫开5高能流行。",
        },
        "final_coords": {
            "可酷伯": (1, 4), "盖伦": (2, 3), "斯维因": (2, 5), "提莫": (4, 5),
            "崔丝塔娜": (4, 3), "璐璐": (4, 2), "吉格斯": (4, 1), "萨勒芬妮": (4, 7),
        },
    },
    # 9. 编舞师·阿狸&拉露恩
    {
        "units": ["阿狸", "拉露恩"],
        "early": {
            "units": [("蕾欧娜", 1, 4), ("奎桑提", 1, 3), ("佛耶戈", 1, 5), ("永恩", 1, 6), ("玛尔扎哈", 4, 7)],
            "note": "前期(5人口)：心之钢/天才打工，4阶段没出2★盖伦前务必先用2★永恩带法装过渡！",
        },
        "lv6": {
            "units": [("蕾欧娜", 1, 4), ("奎桑提", 1, 3), ("盖伦", 1, 5), ("永恩", 1, 6), ("玛尔扎哈", 4, 2), ("阿狸", 4, 7)],
            "note": "6级过渡：准备4个不同心之钢/天才弈子在7级解锁拉露恩，盖伦站阿狸同侧先吃伤。",
        },
        "mid": {
            "label": "8级",
            "units": [("奎桑提", 1, 2), ("蕾欧娜", 1, 3), ("盖伦", 1, 5), ("永恩", 1, 6), ("佛耶戈", 2, 6), ("玛尔扎哈", 4, 3), ("拉露恩", 4, 1), ("阿狸", 4, 7)],
            "note": "8级锁血阵：必须D出2★盖伦(板甲+血手)顶阿狸同侧(1,5)，拉露恩(4,1)与阿狸(4,7)左右底角分散。",
        },
        "final_coords": {
            "奎桑提": (1, 2), "蕾欧娜": (1, 3), "蒙多医生": (1, 4), "盖伦": (1, 5),
            "永恩": (1, 6), "佛耶戈": (2, 6), "玛尔扎哈": (4, 3), "拉露恩": (4, 1), "阿狸": (4, 7),
        },
    },
    # 10. 5真伤B面挂机琴女 [19.1c黑科技]
    {
        "units": ["娑娜", "亚索"],
        "early": {
            "units": [("蕾欧娜", 1, 4), ("艾克", 1, 3), ("凯南", 1, 5), ("洛", 2, 4), ("亚索", 1, 6)],
            "note": "前期(5人口)：拿经济海克斯保血（3-7留70+血）；3-1/3-2挂两波3合奏并3-2解锁亚索。",
        },
        "lv6": {
            "units": [("蕾欧娜", 1, 4), ("艾克", 1, 3), ("凯南", 1, 5), ("亚索", 1, 6), ("赛娜", 4, 7), ("洛", 2, 4)],
            "note": "6级(3-3起)：开5真伤直接挂B面！每回合(含野怪)+2血+2经验白嫖最小巨人。",
        },
        "mid": {
            "label": "8级",
            "units": [("蕾欧娜", 1, 4), ("艾克", 1, 3), ("凯南", 1, 5), ("亚索", 1, 6), ("阿卡丽", 1, 7), ("洛", 2, 4), ("拉露恩", 4, 1), ("赛娜", 4, 7)],
            "note": "8级挂机解琴女：4-1拉8同时挂5真伤B面+3合奏挂机5波，4-7野怪解琴女，5-1拉10【务必翻回A面收菜！】。",
        },
        "final_coords": {
            "蕾欧娜": (1, 2), "艾克": (1, 3), "蒙多医生": (1, 4), "凯南": (1, 5),
            "亚索": (1, 6), "阿卡丽": (1, 7), "洛": (2, 3), "史密奇": (2, 6), "拉露恩": (4, 1), "娑娜": (4, 7),
        },
    },
    # 11. 合奏·娑娜&史密奇
    {
        "units": ["娑娜", "史密奇"],
        "exclude_units": ["亚索"],
        "early": {
            "units": [("蕾欧娜", 1, 4), ("芮尔", 1, 3), ("奎桑提", 1, 5), ("加里奥", 1, 2), ("梅尔", 4, 7)],
            "note": "前期(5人口)：2阶段尽早挂3合奏+护卫保血，羊刀无尽蓝buff先给打工后排连胜。",
        },
        "lv6": {
            "units": [("蕾欧娜", 1, 4), ("芮尔", 1, 3), ("加里奥", 1, 5), ("斯维因", 1, 6), ("奎桑提", 2, 3), ("梅尔", 4, 7)],
            "note": "6级连胜过渡：稳血攒经济速冲8/9人口，切「解锁95」看9羁绊解史密奇。",
        },
        "mid": {
            "label": "8级",
            "units": [("蒙多医生", 1, 4), ("蕾欧娜", 1, 3), ("芮尔", 1, 5), ("加里奥", 1, 2), ("斯维因", 1, 6), ("奎桑提", 2, 3), ("梅尔", 4, 1), ("娑娜", 4, 7)],
            "note": "8级过渡阵：蒙多主坦单顶，琴女(4,7)站经纪格吃满攻速，9级补史密奇。",
        },
        "final_coords": {
            "加里奥": (1, 2), "蕾欧娜": (1, 3), "蒙多医生": (1, 4), "芮尔": (1, 5),
            "斯维因": (1, 6), "奎桑提": (2, 3), "史密奇": (2, 6), "梅尔": (4, 1), "娑娜": (4, 7),
        },
    },
    # 12. 冰甲俄洛伊·莎弥拉 (Lv6 Reroll!)
    {
        "units": ["俄洛伊", "莎弥拉"],
        "early": {
            "units": [("俄洛伊", 1, 4), ("布隆", 1, 3), ("奥拉夫", 1, 5), ("德莱文", 4, 1), ("莎弥拉", 4, 7)],
            "note": "前期(5人口)：俄洛伊首选冰甲(圣盾使的誓约，别先合狂徒！)顶正中(1,4)快速放技印钞，非主流/花射2装解莎弥拉。",
        },
        "lv6": {
            "units": [("俄洛伊", 1, 4), ("布隆", 1, 3), ("奥拉夫", 1, 5), ("薇恩", 4, 2), ("德莱文", 4, 1), ("莎弥拉", 4, 7)],
            "note": "6级慢D三星阵：冰甲俄洛伊(1,4)第一排吃满伤害印钞，莎弥拉(4,7)与德莱文(4,1)分站左右底角安全输出！",
        },
        "mid": {
            "label": "7级",
            "units": [("俄洛伊", 1, 4), ("布隆", 1, 3), ("奥拉夫", 1, 5), ("崔斯特", 4, 6), ("薇恩", 4, 2), ("德莱文", 4, 1), ("莎弥拉", 4, 7)],
            "note": "7级开高花射：三星俄洛伊+莎弥拉成型后拉人口补卡牌，8级补派克。",
        },
        "final_coords": {
            "布隆": (1, 3), "俄洛伊": (1, 4), "奥拉夫": (1, 5), "派克": (1, 7),
            "德莱文": (4, 1), "薇恩": (4, 2), "崔斯特": (4, 6), "莎弥拉": (4, 7),
        },
    },
    # 13. 迅击鼓手·泽丽&蔚
    {
        "units": ["泽丽", "蔚"],
        "early": {
            "units": [("蕾欧娜", 1, 4), ("贾克斯", 1, 3), ("加里奥", 1, 5), ("巴德", 4, 2), ("艾希", 4, 7)],
            "note": "前期(5人口)：迅击+护卫打工连胜保血，青龙刀/无尽先给艾希或打工射手，经济海克斯/顶流明星开局冲9。",
        },
        "lv6": {
            "units": [("蕾欧娜", 1, 4), ("贾克斯", 1, 3), ("加里奥", 1, 5), ("努努和威朗普", 1, 2), ("巴德", 4, 2), ("艾希", 4, 7)],
            "note": "6级保血速拉：稳住连胜血量不乱D，4阶段直冲8-9级找2★泽丽+蔚+蒙多。",
        },
        "mid": {
            "label": "8级",
            "units": [("努努和威朗普", 1, 2), ("蕾欧娜", 1, 3), ("蒙多医生", 1, 4), ("蔚", 1, 5), ("加里奥", 1, 6), ("贾克斯", 2, 6), ("巴德", 4, 2), ("泽丽", 4, 7)],
            "note": "8级过渡锁血：蒙多(1,4)+蔚(1,5)前排抗伤破甲，泽丽(4,7)安全底角输出，9级补芮尔/史密奇。",
        },
        "final_coords": {
            "芮尔": (1, 1), "努努和威朗普": (1, 2), "蕾欧娜": (1, 3), "蒙多医生": (1, 4),
            "蔚": (1, 5), "加里奥": (1, 6), "贾克斯": (2, 6), "巴德": (4, 2), "泽丽": (4, 7),
        },
    },
    # 14. 海之歌·艾希&璐璐 (Lv6 Reroll!)
    {
        "units": ["艾希", "璐璐"],
        "early": {
            "units": [("安妮", 1, 4), ("塔里克", 1, 3), ("吉格斯", 4, 2), ("璐璐", 4, 1), ("艾希", 4, 7)],
            "note": "前期(5人口)：任意海之歌2装秒解艾希、高能放技10次解璐璐，安妮(1,4)顶前排。",
        },
        "lv6": {
            "units": [("塔里克", 1, 3), ("安妮", 1, 4), ("扎克", 1, 5), ("吉格斯", 4, 2), ("璐璐", 4, 1), ("艾希", 4, 7)],
            "note": "6级慢D三星阵：安妮(1,4)带板甲冕卫单顶，艾希(4,7)与璐璐(4,1)分站左右底角吃海之歌格子！",
        },
        "mid": {
            "label": "7级",
            "units": [("约里克", 1, 2), ("塔里克", 1, 3), ("安妮", 1, 4), ("扎克", 1, 5), ("吉格斯", 4, 2), ("璐璐", 4, 1), ("艾希", 4, 7)],
            "note": "7级开4主宰：补约里克大幅拉升前排坦度，8级补辛德拉开4海之歌。",
        },
        "final_coords": {
            "约里克": (1, 2), "塔里克": (1, 3), "安妮": (1, 4), "扎克": (1, 5),
            "吉格斯": (4, 2), "璐璐": (4, 1), "辛德拉": (4, 6), "艾希": (4, 7),
        },
    },
    # 15. 凯南强化专属·他是电他是光 (Lv6 Reroll!)
    {
        "units": ["凯南", "内瑟斯", "贾克斯"],
        "name_contains": "强化专属",
        "early": {
            "units": [("内瑟斯", 1, 4), ("贾克斯", 1, 2), ("莉莉娅", 1, 5), ("艾克", 1, 6), ("凯南", 1, 7)],
            "note": "前期(5人口)：2-1拿「他是电 他是光」直接法爆/正义/夜刃合给凯南，站边翼(1,7)侧切收割叠永久真伤！",
        },
        "lv6": {
            "units": [("贾克斯", 1, 2), ("蕾欧娜", 1, 3), ("内瑟斯", 1, 4), ("莉莉娅", 1, 5), ("艾克", 1, 6), ("凯南", 1, 7)],
            "note": "6级慢D三星凯南：4护卫+艾克正面吃火力，凯南(1,7)外翼进场不断击杀叠满真伤！",
        },
        "mid": {
            "label": "7级",
            "units": [("蔚", 1, 1), ("贾克斯", 1, 2), ("蕾欧娜", 1, 3), ("内瑟斯", 1, 4), ("莉莉娅", 1, 5), ("艾克", 1, 6), ("凯南", 1, 7)],
            "note": "7级开6护卫/高坦度：三星凯南出山后速拉人口补蔚+亚索开3真伤。",
        },
        "final_coords": {
            "蔚": (1, 1), "贾克斯": (1, 2), "蕾欧娜": (1, 3), "内瑟斯": (1, 4),
            "艾克": (1, 6), "凯南": (1, 7), "亚索": (2, 7), "萨勒芬妮": (4, 1),
        },
    },
    # 16. 五杀乐队·凯尔&莫德凯撒 (7五杀铁男)
    {
        "units": ["凯尔", "莫德凯撒"],
        "early": {
            "units": [("奥拉夫", 1, 4), ("约里克", 1, 3), ("洛克", 1, 5), ("纳尔", 4, 6), ("艾希", 4, 7)],
            "note": "前期(5人口)：有五杀转职才走高五杀铁男！前期给海之歌2装解艾希连胜，红霸符优先合。",
        },
        "lv6": {
            "units": [("约里克", 1, 4), ("奥拉夫", 1, 3), ("洛克", 1, 5), ("佛耶戈", 1, 6), ("斯维因", 2, 4), ("纳尔", 4, 7)],
            "note": "6级过渡：5五杀稳血保经济，7级解锁凯尔，8级解锁莫德凯撒。",
        },
        "mid": {
            "label": "8级",
            "units": [("奥拉夫", 1, 2), ("约里克", 1, 3), ("莫德凯撒", 1, 4), ("洛克", 1, 5), ("佛耶戈", 1, 6), ("斯维因", 2, 4), ("卡尔萨斯", 4, 1), ("凯尔", 4, 7)],
            "note": "8级成型：莫德凯撒(1,4)单顶主坦，凯尔(4,7)与死歌(4,1)分站左右底角拉满AOE与圣剑落点。",
        },
        "final_coords": {
            "奥拉夫": (1, 2), "约里克": (1, 3), "莫德凯撒": (1, 4), "洛克": (1, 5),
            "佛耶戈": (1, 6), "斯维因": (2, 4), "卡尔萨斯": (4, 1), "纳尔": (4, 5), "凯尔": (4, 7),
        },
    },
]


def _find_curated_formation(comp: TeamComp, ds: SeasonDataset) -> Optional[Dict]:
    unames = {
        ds.champions[m.champion_api].display_name
        for m in comp.members
        if m.champion_api in ds.champions
    }
    for f in S19_FORMATIONS:
        req = f.get("units") or []
        if not req or not all(u in unames for u in req):
            continue
        excl = f.get("exclude_units") or []
        if any(eu in unames for eu in excl):
            continue
        nc = f.get("name_contains")
        if nc and nc not in (comp.name or ""):
            continue
        return f
    return None


def _build_members_from_spec(
    spec_units: List[Tuple[str, int, int]],
    comp: TeamComp,
    ds: SeasonDataset,
) -> List[CompMember]:
    champ_by_cn = {ch.display_name: ch.api_name for ch in ds.champions.values()}
    existing = {m.champion_api: m for m in comp.members}
    out: List[CompMember] = []
    seen: Set[str] = set()
    for nm, r, c in spec_units:
        api = champ_by_cn.get(nm)
        if not api or api in seen:
            continue
        seen.add(api)
        ex = existing.get(api)
        out.append(
            CompMember(
                champion_api=api,
                row=r,
                col=c,
                items=list(ex.items[:3]) if ex else [],
                is_three_star=bool(ex.is_three_star) if ex else False,
                is_carry=bool(ex.is_carry) if ex else False,
            )
        )
    return out


def apply_tactical_formation_to_comp(comp: TeamComp, ds: SeasonDataset) -> None:
    """Apply curated tactical hex coordinates (or role-aware tactical fallback) to comp.members & early_members."""
    f = _find_curated_formation(comp, ds)
    if f:
        place_board_tactically(comp.members, ds, exact_coords=f.get("final_coords"), force_reposition=True)
        early_spec = f.get("early")
        if early_spec and early_spec.get("units"):
            built_early = _build_members_from_spec(early_spec["units"], comp, ds)
            if len(built_early) >= 4:
                comp.early_members = built_early
    else:
        place_board_tactically(comp.members, ds, exact_coords=None, force_reposition=True)
        if comp.early_members:
            place_board_tactically(comp.early_members, ds, exact_coords=None, force_reposition=True)


def build_comp_stage_boards(ds: SeasonDataset, comp: TeamComp) -> Dict[str, Tuple[List[CompMember], str, str]]:
    """Build 4 clean, distinct, tactically positioned stage boards for any comp:
    - 'early': 4-5 unit early board (前期)
    - 'lv6':   6-unit Lv6 D-roll / mid transition board (6级)
    - 'mid':   7-unit (for 8-unit reroll comps) or 8-unit (for 9-10 unit comps) board (7级 / 8级)
    Returns dict mapping stage_key -> (members, note, label).
    """
    existing = {m.champion_api: m for m in comp.members}
    f = _find_curated_formation(comp, ds)
    stages: Dict[str, Tuple[List[CompMember], str, str]] = {}

    # 1. Early (5 units)
    if f and f.get("early"):
        em = _build_members_from_spec(f["early"]["units"], comp, ds)
        if em:
            stages["early"] = (em, str(f["early"].get("note") or comp.early_info), "Early" if is_en() else "前期")
    if "early" not in stages and comp.early_members:
        stages["early"] = (list(comp.early_members), comp.early_info, "Early" if is_en() else "前期")

    # 2. Lv6 (6 units — ALWAYS distinct for Lv6 reroll & mid-game!)
    if f and f.get("lv6"):
        m6 = _build_members_from_spec(f["lv6"]["units"], comp, ds)
        if m6:
            stages["lv6"] = (m6, str(f["lv6"].get("note") or comp.d_time), "Lv6" if is_en() else "6级")
    if "lv6" not in stages:
        # Synthesize tactical 6-unit board (prioritize 1-3 cost core + carries, zero 5/7 costs)
        core6 = [
            m.champion_api for m in comp.members
            if m.champion_api in ds.champions and ds.champions[m.champion_api].cost <= 4
            and not (ds.champions[m.champion_api].unlock_task and (ds.champions[m.champion_api].unlock_task.required_level or 0) >= 7)
        ]
        # Prefer 1-3 cost units first for Lv6, then 4-cost carries
        core6.sort(key=lambda a: (0 if ds.champions[a].cost <= 3 else 1, 0 if existing[a].is_carry else 1, ds.champions[a].cost))
        board6 = list(core6[:6])
        if len(board6) < 6:
            comp_tids: Counter = Counter()
            for m in comp.members:
                ch = ds.champions.get(m.champion_api)
                if ch:
                    for tid in ch.all_trait_ids:
                        comp_tids[tid] += 1
            cands = [
                c for c in ds.champions.values()
                if c.api_name not in board6 and c.cost <= 3 and not c.is_unlockable
            ]
            cands.sort(key=lambda c: (sum(comp_tids[t] for t in c.all_trait_ids), c.cost), reverse=True)
            for c in cands:
                if len(board6) >= 6:
                    break
                board6.append(c.api_name)
        m6 = [
            CompMember(
                champion_api=a,
                items=list(existing[a].items[:3]) if a in existing else [],
                is_three_star=bool(existing[a].is_three_star) if a in existing else False,
                is_carry=bool(existing[a].is_carry) if a in existing else False,
            )
            for a in board6[:6]
        ]
        place_board_tactically(m6, ds, force_reposition=True)
        note6 = comp.d_time or ("Lv6 mid-game transition board." if is_en() else "6人口中期过渡 / 赌狗慢D节奏阵，点「复制码」一键粘贴小队。")
        stages["lv6"] = (m6, note6, "Lv6" if is_en() else "6级")

    # 3. Mid (7级 for 8-unit comps so it NEVER duplicates Final; 8级 for 9-10 unit comps!)
    if f and f.get("mid"):
        mm = _build_members_from_spec(f["mid"]["units"], comp, ds)
        if mm:
            lbl_cn = str(f["mid"].get("label") or "8级")
            lbl = ("Lv7" if lbl_cn == "7级" else "Lv8") if is_en() else lbl_cn
            stages["mid"] = (mm, str(f["mid"].get("note") or comp.d_time), lbl)
    if "mid" not in stages:
        apis = [m.champion_api for m in comp.members if m.champion_api in ds.champions]
        if len(apis) >= 8:
            # Strict progression: if final has 8 units -> mid is 7级 (7 units); if final has >=9 units -> mid is 8级 (8 units)
            target_sz = 8 if len(apis) >= 9 else 7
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
            kept = kept[:target_sz]
            if len(kept) < target_sz:
                comp_tids = Counter()
                for a in kept:
                    for tid in ds.champions[a].all_trait_ids:
                        comp_tids[tid] += 1
                cands = [c for c in ds.champions.values() if c.api_name not in kept and c.cost <= 4 and not c.is_unlockable]
                cands.sort(key=lambda c: (sum(comp_tids[t] for t in c.all_trait_ids), c.cost), reverse=True)
                for c in cands:
                    if len(kept) >= target_sz:
                        break
                    kept.append(c.api_name)
            mm = [
                CompMember(
                    champion_api=a,
                    items=list(existing[a].items[:3]) if a in existing else [],
                    is_three_star=bool(existing[a].is_three_star) if a in existing else False,
                    is_carry=bool(existing[a].is_carry) if a in existing else False,
                )
                for a in kept[:target_sz]
            ]
            place_board_tactically(mm, ds, force_reposition=True)
            lbl = (f"Lv{target_sz}" if is_en() else f"{target_sz}级")
            note_m = comp.d_time or (
                f"Lv{target_sz} stabilization board before final cap." if is_en()
                else f"{target_sz}人口锁血过渡阵（先凑齐核心羁绊稳血，再拉人口补最终大成）。"
            )
            stages["mid"] = (mm, note_m, lbl)

    return stages
