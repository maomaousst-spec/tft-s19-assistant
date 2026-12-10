"""Actionable S19 early/mid/unlock/positioning guidance & early-board synthesizer for all hot comps.

Ensures players NEVER see data-provenance boilerplate (like '基于外服...') in the positioning box,
and gives every hot S19 comp concrete early-game holders, mid-game D-timing + unlock steps,
and late-game positioning tips.
"""
from __future__ import annotations

from collections import Counter
from typing import Dict, List, Optional, Tuple

from data.official_fetcher import _assign_auto_board_positions, _parse_int
from models import CompMember, SeasonDataset, TeamComp


# Curated S19 pro tactical tips keyed by (required_unit_names_tuple -> (early_info, d_time, location_info))
# Checked in order; first match whose required units are all present in comp.members applies!
CURATED_S19_GUIDES: List[Tuple[Tuple[str, ...], str, str, str]] = [
    (
        ("娑娜", "梅尔"),
        "前期用 K/DA、法师或高能流行高战力连胜保血，梅尔/法系装先给低费法核打工，经济优先拉人口。",
        "8级用2星4费前排+高羁绊稳血存钱；上9先开9羁绊解锁史密奇，凑合奏刷15次灵光一闪解娑娜，连胜4/连败3解洛。",
        "前排蕾欧娜/盖伦/蒙多顶第一排吃伤害，梅尔与娑娜沉底分站两角防集火，史密奇视对面C位对位切入。",
    ),
    (
        ("阿狸", "拉露恩"),
        "前期用 K/DA 拼天才或离子火花开局，法爆/蓝霸符先给低费法师打工，手里留心之钢和天才低费牌。",
        "7级优先上4个不同【心之钢】或【天才】弈子解锁拉露恩；8级D出2星阿狸+2星盖伦/蕾欧娜锁血；上9优先补奈德丽（开4编舞师），没来可补蒙多医生/洛/厄斐琉斯。",
        "阿狸站经纪人增伤格，盖伦（或2星蕾欧娜）站阿狸同侧第一排单顶吃伤，拉露恩与其余后排沉底分散。",
    ),
    (
        ("阿狸", "史密奇"),
        "前期 K/DA 拼法师或离子火花过渡，蓝霸符/法爆先给低费法核打工，中期补艾克和斯维因凑羁绊稳血。",
        "8级D2星阿狸与前排4费稳血上9；9级解锁史密奇可点上方「解锁95」复制9羁绊阵，解完后换回最终阵。",
        "前排肉坦放前两排，盖伦或蕾欧娜谁先2星站阿狸同侧做主T，阿狸吃经纪格沉底输出。",
    ),
    (
        ("烬", "弗拉基米尔"),
        "前期用古典乐拼护卫/主宰打工，无尽/轻语先给低费物理C，优先攒经济拉人口同时让古典乐叠沉醉解锤石。",
        "7-8级让古典乐叠满275秒沉醉解锤石，8级仅放1名弈子在前两排解弗拉基米尔；9级切「解锁95」9羁绊解史密奇。",
        "锤石（或主坦）单顶第一排，狗头与吸血鬼放第二排保护，主C烬站对面主C对角线拉满穿透伤害。",
    ),
    (
        ("莫德凯撒", "凯尔"),
        "前期羊刀给低费攻速牌（纳尔/吉格斯）配主宰五杀连胜过渡，尽量追低费五杀星级为莫德凯撒铺路。",
        "7级上4个不同五杀/迅击弈子解锁凯尔，同时凑9总星级五杀解锁莫德凯撒；8级D2星凯尔+主坦，上9优先补派克（摇滚恶魔）或蔚（主宰）/史密奇。",
        "主坦莫德凯撒/约里克对位敌方主C第一排吃伤，凯尔沉底安全角落拉满羊刀攻速，防敌方刺客/控场。",
    ),
    (
        ("凯尔", "史密奇"),
        "前期羊刀给纳尔或吉格斯配主宰/五杀过渡，3阶段补摇滚恶魔稳血，保留爵士与迅击低费牌。",
        "7级上4个不同五杀/迅击解锁凯尔；8级D2星凯尔和前排锁血上9，9级切「解锁95」9羁绊解锁史密奇。",
        "前排主宰/约里克顶前排抗伤，凯尔站角落安全输出，根据对面主C位置左右互换对位。",
    ),
    (
        ("萨勒芬妮", "吉格斯"),
        "2阶段选秀前刷新4次解锁萨勒芬妮，2星吉格斯带1件装备解可酷伯；前期挂高能流行打连胜或吃利息。",
        "5-6级卡50金慢D三星吉格斯/可酷伯/萨勒芬妮，高能流行放技10次解璐璐、5杀解小炮、900热度解提莫。",
        "可酷伯单顶第一排聚怪，前排可分担第二排防融化，吉格斯与萨勒芬妮等后排分散沉底防AOE。",
    ),
    (
        ("奇亚娜", "伊芙琳"),
        "前期用 K/DA 或真实伤害打工，战士/刺客装先给低费前排，3个不同 K/DA 或非主流上场解锁伊芙琳。",
        "6-7级慢D或速7D出2星伊芙琳/奇亚娜稳血，优先补齐高非主流/KDA羁绊，成型后追三或上8/9补派克（高非主流）/KDA阿卡丽/蒙多医生。",
        "前排顶第一排拉扯仇恨，奇亚娜、伊芙琳和男枪站两侧伺机切入敌方后排主C。",
    ),
    (
        ("贾克斯", "萨勒芬妮"),
        "2阶段选秀前刷新4次解锁萨勒芬妮，前期护卫拼电子舞曲/法师过渡，战士装给贾克斯、法装给萨勒芬妮。",
        "6-7级卡利息慢D三星贾克斯与萨勒芬妮，前排补6护卫硬度和功能装（日炎/离子），3星后上8/9补蔚（电子舞曲）与蒙多医生/芮尔。",
        "护卫全员第一排横向一字排开，贾克斯站侧翼避开敌方爆发集火、顺势切入，萨勒芬妮沉底角落输出。",
    ),
    (
        ("薇恩", "格雷福斯"),
        "前期羊刀/穿甲先给低费射手配主宰打工，凑5星级摇滚恶魔/花式射手解锁薇恩，7级凑7个海之歌/主宰解扎克。",
        "7级优先解锁薇恩与扎克，8级D2星薇恩+扎克+男枪稳血；卡85金解锁派克，上9优先补崔斯特（开高花射）与派克。",
        "采用单侧开门集火：薇恩、男枪、崔斯特同侧集火快速破开一侧前排，扎克与主宰顶前排抗伤。",
    ),
    (
        ("薇恩", "史密奇"),
        "前期用主宰/摇滚恶魔/花射打工，羊刀优先合给打工射手，留摇滚恶魔与爵士牌，经济稳健拉人口。",
        "7级凑5星级摇滚/花射解薇恩、卡85金解派克；8级仅1人站前两排解吸血鬼；9级切「解锁95」9羁绊解史密奇。",
        "前排主宰/吸血鬼吸收火力，薇恩沉底安全角落吃满射程输出，派克与控制单位对位敌方主C。",
    ),
    (
        ("薇恩", "派克"),
        "前期主宰拼摇滚恶魔连胜保血，羊刀/轻语先给低费射手，留1-2费摇滚恶魔与花式射手冲星级。",
        "7级凑5星级摇滚恶魔/花射解锁薇恩，经济好时留85金币解锁派克；8级搜2星薇恩+前排锁血，稳住后上9。",
        "前排摇滚恶魔/主宰一字抗伤，薇恩沉底拉满输出，派克放侧翼切入敌方后排脆皮。",
    ),
    (
        ("佛耶戈", "贝蕾亚"),
        "前期用五杀/舞者打工，饮血/泰坦/血手先给低费战士，凑6星级真实伤害或舞者提前解锁亚索。",
        "7级解锁亚索后补高舞者，8级D出2星佛耶戈+2星前排盖伦/主坦锁血；上9优先补奈德丽（开4编舞师）或史密奇（舞者）/蔚。",
        "佛耶戈与贝蕾亚沉底第三或第四排防开局暴毙，带薄暮/破甲的盖伦与双C同侧同步切入。",
    ),
    (
        ("玛尔扎哈", "拉露恩"),
        "前期胡天才或玛尔扎哈且大棒多直接进，前排给肉装尽量保血，手里留天才/心之钢牌准备解拉露恩。",
        "7级上4个不同心之钢/天才解锁拉露恩并开5天才；7级慢D三星玛尔扎哈（带法强装打满6万伤可解纳什男爵）。",
        "主坦布隆第一排单顶聚怪打控制，玛尔扎哈占经纪人增伤格（无格沉底），后排避开战士直冲。",
    ),
    (
        ("艾希", "璐璐"),
        "前期给1名海之歌弈子2件装备解锁艾希，激活高能流行放技10次解锁璐璐；前期吃连胜或稳血攒钱。",
        "6级卡50金慢D三星艾希与璐璐，7级凑7个不同海之歌/主宰解锁扎克当主坦，三星后拉人口补高羁绊。",
        "扎克与前排顶第一排吸收伤害，艾希与璐璐分站底角，利用海之歌格子给核心弈子吃攻速/法强加成。",
    ),
    (
        ("金克丝", "梅尔"),
        "前期离子火花拼法师/制作人过渡，尽快给离子火花或制作人弈子凑满3件装备提前解锁金克丝。",
        "7级解锁金克丝后稳血上8，8级D2星金克丝+前排主坦；上9切「解锁95」9羁绊解锁史密奇拉满上限。",
        "前排主宰/希瓦娜顶前排吃伤，金克丝与梅尔沉底分站两角防止被同一套AOE秒杀。",
    ),
    (
        ("德莱文", "卡莎"),
        "前期用 K/DA 拼花式射手过渡，物理装先给德莱文打工，前排用护卫/主宰顶住，保血上人口。",
        "7级凑5星级摇滚/花射解锁薇恩（如需补射），7-8级搜出2星卡莎+3星德莱文/2星前排稳血成型。",
        "前排护卫/主宰顶第一排，卡莎与德莱文站 K/DA 增伤格并分置底排两侧防集火。",
    ),
    (
        ("泽丽", "蔚"),
        "前期推荐羊刀配迅击鼓手（芸阿娜/吉格斯）打工连胜；注意后期泽丽优先无尽+青龙刀，羊刀后期可拆或给副C。",
        "8级用8人口过渡阵（点上方「8级」）稳血上9，9级D2星泽丽+蔚+5费；含史密奇时切「解锁95」9羁绊解锁。",
        "蔚与主宰前排顶第一排抗伤，泽丽沉底角落避开敌方刺客与控制，优先站位拉满技能覆盖面。",
    ),
    (
        ("塔莉垭", "格雷福斯"),
        "前期用海之歌拼主宰连胜过渡，物理/法装分给低费打工卡，尽早凑齐海之歌格子开局站位。",
        "7级凑7个海之歌/主宰解扎克、卡85金解派克；每个费用各放1人进海之歌格开战即可解锁塔莉垭。",
        "扎克与主宰第一排抗伤，男枪同侧破前排，塔莉垭沉底吃海之歌格打满AOE爆发。",
    ),
    (
        ("厄斐琉斯", "拉露恩"),
        "前期2星凯隐或低费战力带装备挂3心之钢+防御羁绊吃层数收菜，注意控血不要掉太惨。",
        "7级上4个不同心之钢/天才解锁拉露恩；8级搜2星拉露恩或2星永恩立刻解锁厄斐琉斯，上9补奈德丽/蒙多医生/史密奇拉满上限。",
        "前排蕾欧娜/主坦顶第一排抗伤，厄斐琉斯站经纪人增伤格沉底输出，拉露恩同侧配合破前排。",
    ),
    (
        ("金克丝", "格温"),
        "前期开离子火花吃粉丝应援，尽早给1个离子火花/制作人弈子凑满3件装解锁金克丝，2星安妮带1装解提伯斯。",
        "保持高离子火花快速叠满250次粉丝应援解锁格温；8级D2星金克丝+格温+前排锁血，上9补努努和威朗普（主唱）或蔚/蒙多医生。",
        "提伯斯与主宰顶第一排抗伤，格温放第一/二排侧翼切入，金克丝沉底安全角收割启动。",
    ),
    (
        ("霞", "迦娜"),
        "前期用伊泽瑞尔带霞的物理装备过渡，尽量走连胜保血，上场霞后累计玩家伤害解猴子/李青、赚25利息解迦娜。",
        "4-2拉8，血量健康直接冲9；霞在场打满2.5万伤解孙悟空、赚25利息解迦娜、40玩家伤解李青，9-10级大成。",
        "孙悟空第一排单顶聚怪，霞站底角吃经纪人增伤，迦娜站敌方主C同侧开局直接吹风控制。",
    ),
    (
        ("萨勒芬妮", "妮蔻"),
        "2阶段选秀前刷新4次解锁萨勒芬妮，前期高 K/DA 拼护卫连胜，3个 K/DA 或非主流上场解伊芙琳。",
        "7-8级凑12星级总和 K/DA 解锁阿卡丽（K/DA），8级D2星阿狸/阿卡丽/蕾欧娜与三星低费锁血。",
        "护卫前排顶前吃伤害，萨勒芬妮与后排吃满 K/DA 格子站位，阿卡丽对位敌方后排主C切入。",
    ),
    (
        ("赛娜", "亚索"),
        "前期真实伤害拼护卫打工，战士装先给低费前排，凑6星级真实伤害/舞者解锁亚索并持续攒珠光贵气。",
        "7级解锁亚索后开5真伤稳血，累计赚取320珠光贵气解锁真实伤害阿卡丽；8级D核心2星锁血。",
        "前排护卫/艾克吸收第一波伤害，亚索与阿卡丽从侧翼切入，赛娜沉底角落提供输出与攻速增益。",
    ),
    (
        ("格雷福斯", "阿萝拉"),
        "前期给非主流/古典乐/花射弈子2件装解莎弥拉，上3个不同非主流/KDA解伊芙琳，男枪带战士/穿透装连胜。",
        "7级凑7个海之歌/主宰解扎克，经济好卡85金解派克；8级搜2星阿萝拉+扎克+男枪锁血，上9优先补派克（高非主流）或崔斯特/蒙多医生。",
        "扎克顶第一排聚怪抗伤，男枪站前二排同侧突进，阿萝拉沉底对角打满技能伤害。",
    ),
    (
        ("卡尔萨斯", "萨勒芬妮"),
        "2阶段选秀前刷新4次解萨勒芬妮，前期主宰拼法师打工，青龙刀/法爆先给低费法核过渡。",
        "7级凑7个海之歌/主宰解锁扎克当主坦；8级D2星卡尔萨斯+扎克+主宰前排锁血，上9优先补蔚（6主宰）或弗拉基米尔（法师）/莫德凯撒。",
        "6主宰前排一字排开拉满坦度，卡尔萨斯与萨勒芬妮沉底角落安全读条放技能收割。",
    ),
]


def _is_boilerplate(text: str) -> bool:
    s = str(text or "").strip()
    if not s:
        return True
    return s.startswith(("基于外服", "来源：表格导入", "由 ", "来自 "))


def _build_unlock_summary(comp: TeamComp, ds: SeasonDataset) -> str:
    """Summarize key Lv7-9 unlock requirements for unlockable 4/5/7-cost champions in this comp."""
    parts: List[str] = []
    for m in comp.members:
        ch = ds.champions.get(m.champion_api)
        if not ch or not ch.is_unlockable or not ch.unlock_task:
            continue
        if ch.cost >= 4:
            lv = f"({ch.unlock_task.required_level}级)" if ch.unlock_task.required_level else ""
            parts.append(f"解锁{ch.display_name}{lv}：{ch.unlock_task.desc}")
    return "；".join(parts[:2])


def _synthesize_early_members(comp: TeamComp, ds: SeasonDataset) -> List[CompMember]:
    """Synthesize a clean 5-unit early-game board (1-3 cost) when official early_members is missing."""
    existing = {m.champion_api: m for m in comp.members}
    low = [
        m.champion_api for m in comp.members
        if m.champion_api in ds.champions
        and ds.champions[m.champion_api].cost <= 3
        and not ds.champions[m.champion_api].is_unlockable
    ]
    board = list(low[:5])
    if len(board) < 5:
        comp_tids: Counter = Counter()
        for m in comp.members:
            ch = ds.champions.get(m.champion_api)
            if ch:
                for tid in ch.all_trait_ids:
                    comp_tids[tid] += 1
        cands = [
            c for c in ds.champions.values()
            if c.api_name not in board and c.cost <= 2 and not c.is_unlockable
        ]
        cands.sort(
            key=lambda c: (sum(comp_tids[t] for t in c.all_trait_ids), -c.cost),
            reverse=True,
        )
        for c in cands:
            if len(board) >= 5:
                break
            board.append(c.api_name)
    members = [
        CompMember(
            champion_api=a,
            items=list(existing[a].items[:2]) if a in existing else [],
        )
        for a in board[:5]
    ]
    _assign_auto_board_positions(members, ds)
    return members


def enrich_comp_guidance(comp: TeamComp, ds: SeasonDataset) -> None:
    """Populate clean, gameplay-only early_info, d_time, location_info, and early_members in-place."""
    unit_names = {
        ds.champions[m.champion_api].display_name
        for m in comp.members
        if m.champion_api in ds.champions
    }

    # 1. Strip any data-provenance boilerplate immediately
    if _is_boilerplate(comp.early_info):
        comp.early_info = ""
    if _is_boilerplate(comp.d_time):
        comp.d_time = ""
    if _is_boilerplate(comp.location_info):
        comp.location_info = ""

    # 2. Match curated S19 archetype guide (fills missing or overrides mismatched hero-aug text)
    matched_guide: Optional[Tuple[str, str, str]] = None
    for req_units, g_early, g_mid, g_loc in CURATED_S19_GUIDES:
        if all(u in unit_names for u in req_units):
            matched_guide = (g_early, g_mid, g_loc)
            break

    if matched_guide:
        g_early, g_mid, g_loc = matched_guide
        # For meta_40k & sheet comps (or missing fields on official comps), use curated clean S19 guide!
        if comp.source != "官方严选" or not comp.early_info:
            comp.early_info = g_early
        if comp.source != "官方严选" or not comp.d_time:
            comp.d_time = g_mid
        if not comp.location_info or (comp.source != "官方严选" and "阿狸" in comp.location_info and "阿狸" not in unit_names):
            comp.location_info = g_loc
    else:
        # Generic gameplay-focused fallback synthesized from actual units, carries & unlockables
        carries = [
            ds.champions[m.champion_api]
            for m in comp.members
            if m.champion_api in ds.champions and (m.is_carry or m.items)
        ]
        if not carries:
            carries = [ds.champions[m.champion_api] for m in comp.members[:2] if m.champion_api in ds.champions]
        front = [
            ds.champions[m.champion_api]
            for m in comp.members
            if m.champion_api in ds.champions and _parse_int(ds.champions[m.champion_api].attack_range, 1) <= 2
        ]
        carry_s = "、".join(c.display_name for c in carries[:2]) or "主C"
        tank_s = front[0].display_name if front else "主坦"

        # Primary trait name
        t_cnt: Counter = Counter()
        for m in comp.members:
            ch = ds.champions.get(m.champion_api)
            if ch:
                for tname in ch.all_traits:
                    t_cnt[tname] += 1
        top_traits = "/".join(tn for tn, _ in t_cnt.most_common(2)) or "核心羁绊"
        unlock_s = _build_unlock_summary(comp, ds)

        if not comp.early_info:
            comp.early_info = f"前期用 {top_traits} 低费牌打工保血，核心输出装先给打工卡过渡，稳健攒经济拉人口。"
        if not comp.d_time:
            max_cost = max((c.cost for c in carries), default=4)
            if max_cost <= 2:
                base_mid = f"5-6级卡50利息慢D三星 {carry_s}，3星后拉人口补齐 {top_traits}。"
            elif max_cost == 3:
                base_mid = f"7级卡利息慢D三星 {carry_s} 与前排，成型后上8补高费羁绊。"
            else:
                # Pick exact trait-matched S19 5-cost options for Level 9!
                comp_tids = {tid for m in comp.members if m.champion_api in ds.champions for tid in ds.champions[m.champion_api].all_trait_ids}
                c5 = [
                    ch for ch in ds.champions.values()
                    if ch.cost == 5 and ch.display_name not in unit_names
                ]
                c5.sort(key=lambda ch: len(set(ch.all_trait_ids) & comp_tids), reverse=True)
                lv9_picks = "/".join(ch.display_name for ch in c5[:2]) or "蒙多医生/蔚"
                base_mid = f"4-2拉8级搜2星 {carry_s} 与前排 {tank_s} 锁血，上9优先补 {lv9_picks} 拉满上限。"
            comp.d_time = f"{unlock_s}；{base_mid}" if unlock_s else base_mid
        if not comp.location_info:
            comp.location_info = f"前排 {tank_s} 顶第一排吸收火力，核心输出 {carry_s} 沉底安全角落避开敌方集火。"

    # 3. Ensure every comp has an early_members board so the 「前期」 tab is always available!
    if not comp.early_members:
        comp.early_members = _synthesize_early_members(comp, ds)


def _lookup_live_aug(aug, live_stats):
    if not live_stats or not live_stats.augments_by_name:
        return None
    amap = live_stats.augments_by_name
    raw = aug.name.strip()
    if raw in amap:
        return amap[raw]
    base = raw.rstrip("+").strip()
    if base in amap:
        return amap[base]
    for suf in (" I", " II", " III", "I", "II", "III"):
        if base.endswith(suf):
            b2 = base[: -len(suf)].strip()
            if b2 in amap:
                return amap[b2]
    roman = {1: "I", 2: "II", 3: "III"}.get(aug.tier, "")
    if roman:
        for cand in (f"{base} {roman}", f"{base}{roman}"):
            if cand in amap:
                return amap[cand]
    return None


def enrich_comp_augments(comp: TeamComp, ds: SeasonDataset, live_stats=None) -> None:
    """Ensure every comp (official, meta_40k, imported sheet, custom) has 5-6 high-synergy S19 augments."""
    if not ds.augments:
        return
    aug_by_key: Dict[str, object] = {}
    unique_augs = []
    seen_names = set()
    for a in ds.augments.values():
        aug_by_key[a.api_name] = a
        if a.hex_id:
            aug_by_key[a.hex_id] = a
        if a.name not in seen_names:
            seen_names.add(a.name)
            unique_augs.append(a)

    # Keep valid existing official / sheet recommended augments first (deduplicating "+" variants)
    picked: List[str] = []
    picked_names = set()
    for raw_k in list(comp.augments_recomm):
        a = aug_by_key.get(raw_k)
        base_nm = a.name.rstrip("+").strip() if a else ""
        if a and base_nm not in picked_names:
            picked.append(a.api_name)
            picked_names.add(base_nm)

    if len(picked) >= 6:
        comp.augments_recomm = picked[:6]
        return

    # Determine comp's active traits & archetype (reroll vs fast95 vs lv8 carry)
    trait_cnt: Counter = Counter()
    carry_costs: List[int] = []
    has_7cost = False
    for m in comp.members:
        ch = ds.champions.get(m.champion_api)
        if not ch:
            continue
        if ch.cost >= 7:
            has_7cost = True
        if m.is_carry or m.items or m.is_three_star:
            carry_costs.append(ch.cost)
        for tn in ch.all_traits:
            trait_cnt[tn] += 1

    top_traits = [tn for tn, cnt in trait_cnt.most_common(4) if cnt >= 2]
    is_reroll = any(m.is_three_star and ds.champions.get(m.champion_api) and ds.champions[m.champion_api].cost <= 2 for m in comp.members)
    is_fast95 = has_7cost or len(comp.members) >= 9 or (carry_costs and max(carry_costs) >= 5)

    reroll_kws = ("刷新", "D牌", "门票", "街区", "复制器", "福袋", "1费", "2费", "3星", "三星", "免费")
    fast95_kws = ("经验", "升级", "金币", "利息", "贷款", "人口", "5费", "连胜", "等级")
    combat_kws = ("装备", "锻造器", "神器", "光明", "暴击", "法术强度", "攻击力", "攻速", "护盾", "治疗", "全能吸血", "增伤")

    scored: List[Tuple[float, str, str]] = []
    for a in unique_augs:
        base_nm = a.name.rstrip("+").strip()
        if base_nm in picked_names:
            continue
        st = _lookup_live_aug(a, live_stats)
        # Skip weak/trap augments when live stats exist
        if st and st.samples >= 30 and st.avg_placement >= 4.55:
            continue

        text = f"{a.name} {a.description}"
        sc = 0.0
        # 1. Strongest signal: trait emblem / trait-specific augment matching comp's core traits!
        trait_hit = False
        for rank_i, tn in enumerate(top_traits):
            if len(tn) >= 2 and (f"【{tn}】" in text or tn in a.name):
                sc += 26.0 - rank_i * 4.0
                if any(k in a.name for k in ("之徽", "之冕", "之魂", "纹章")):
                    sc += 6.0
                trait_hit = True
                break

        # 2. Archetype fit (Reroll / Fast 95 / Standard Combat+Items)
        if not trait_hit:
            if is_reroll and any(k in text for k in reroll_kws):
                sc += 14.0
            elif is_fast95 and any(k in text for k in fast95_kws):
                sc += 15.0
            elif any(k in text for k in combat_kws):
                sc += 10.0

        if sc <= 0:
            continue

        # 3. Real live Master+ performance weighting (SS/S high-winrate augments float to the top!)
        if st and st.samples >= 20:
            sc += (4.55 - st.avg_placement) * 18.0
            if st.tier == "SS":
                sc += 8.0
            elif st.tier == "S":
                sc += 4.0
        else:
            # Penalize unrated augments so data-backed picks come first
            sc -= 5.0

        scored.append((sc, a.api_name, base_nm))

    scored.sort(key=lambda x: x[0], reverse=True)
    for _, api, base_nm in scored:
        if len(picked) >= 6:
            break
        if base_nm not in picked_names:
            picked.append(api)
            picked_names.add(base_nm)

    comp.augments_recomm = picked[:6]

