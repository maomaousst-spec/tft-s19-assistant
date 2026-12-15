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
        "前期给任意海之歌2装秒解艾希开2迅击连胜打工，红霸符优先合（4阶段没重伤打不动前排）；仅在有「五杀乐队纹章」时再冲高五杀铁男。",
        "7级上4个不同五杀/迅击弈子解锁凯尔，同时凑9总星级五杀解锁莫德凯撒；8级D2星凯尔+铁男稳血，上9补高费五杀/摇滚恶魔。",
        "主坦莫德凯撒/约里克前排抗伤，凯尔与卡尔萨斯分站左右底角安全输出，确保凯尔读满4秒圣剑落点。",
    ),
    (
        ("凯尔", "史密奇"),
        "前期给海之歌2装秒解艾希开2迅击连胜打工（2★羊刀芸阿娜>艾希>吉格斯）；凯尔首选红霸符+虚空杖+强袭者/科技枪，不刚需羊刀。",
        "7级上4个不同五杀/迅击解锁凯尔；8级D2星凯尔和约里克稳血（装备少可下梅尔挂吉格斯开4迅击），上9切「解锁95」9羁绊解史密奇。",
        "约里克单顶第一排吸收火力，洛克/斯维因二排保护，凯尔与梅尔分站底排避开AOE，奥拉夫放对角挡钩/吃控。",
    ),
    (
        ("萨勒芬妮", "吉格斯"),
        "2阶段选秀前刷新4次解锁萨勒芬妮，2星吉格斯带1件装备解可酷伯；前期挂高能流行打连胜或吃利息。",
        "5-6级卡50金慢D三星吉格斯/可酷伯/萨勒芬妮，高能流行放技10次解璐璐、5杀解小炮、900热度解提莫。",
        "可酷伯单顶第一排聚怪，盖伦/斯维因二排防融化，吉格斯、萨勒芬妮、崔丝塔娜底排分散防AOE。",
    ),
    (
        ("奇亚娜", "伊芙琳"),
        "【无需K/DA转】非主流自带技能暴击，凑3个不同非主流（或真伤）即可解锁伊芙琳，完全不绑定K/DA！",
        "6-7级慢D三星奇亚娜/伊芙琳/古拉加斯，8级开4非主流+3真伤+2主宰+2护卫，9级补派克开5非主流；低费不胡也可速8/9转男枪+阿萝拉。",
        "古拉加斯与奇亚娜顶前排同侧切入，伊芙琳站同侧三排跟进偷底角，阿萝拉与男枪沉底输出，艾克站异侧底角牵制。",
    ),
    (
        ("贾克斯", "萨勒芬妮"),
        "2-3选秀前必D4下解锁萨勒芬妮（彻底不带烈娜塔），前期开局抢大剑/水滴，战士装给贾克斯、鬼书虚空杖给萨勒芬妮。",
        "6级卡50利息慢D三星贾克斯/萨勒芬妮 + 狗头/莉莉娅/凯南，7级开6护卫质变，8级优先补1张蔚（2电子舞曲AOE质变）。",
        "内瑟斯(1,2)顶前排先吃第一波伤害，贾克斯站其身后二排(2,1)防开局被集火，奎桑提远离武器防暴毙，萨勒芬妮沉底安全输出。",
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
        "孙悟空、李青与蒙多/蕾欧娜前排承伤聚怪，霞站底角吃经纪人增伤，迦娜站敌方主C同侧吹风控制。",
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


def enrich_comp_guidance(comp: TeamComp, ds: SeasonDataset, live_stats=None) -> None:
    """Populate clean, gameplay-only early_info, d_time, location_info, and early_members in-place.

    Priority:
    1. Live hot-reloaded daily Challenger guides (meta_live_guides.json) — always overrides stale static text.
    2. Built-in CURATED_S19_GUIDES fallback.
    3. Dynamic unit/unlock fallback.
    """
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

    # 2a. Check live hot-reloaded daily meta guides FIRST (overrides stale patch text seamlessly!)
    hf = getattr(live_stats, "hotfix_guides", None) if live_stats else None
    hotfix_matched: Optional[Tuple[str, str, str]] = None
    if isinstance(hf, dict):
        for entry in hf.get("curated_guides") or []:
            req = entry.get("units") or []
            excl = entry.get("exclude_units") or []
            if req and all(u in unit_names for u in req) and not any(eu in unit_names for eu in excl):
                hotfix_matched = (
                    str(entry.get("early_info") or ""),
                    str(entry.get("d_time") or ""),
                    str(entry.get("location_info") or ""),
                )
                break

    if hotfix_matched:
        g_early, g_mid, g_loc = hotfix_matched
        # Preserve user's own imported sheet & daily_injected_comps custom text when already filled
        keep_own = comp.source in ("表格导入", "每日速报")
        if not keep_own or not comp.early_info:
            comp.early_info = g_early or comp.early_info
        if not keep_own or not comp.d_time:
            comp.d_time = g_mid or comp.d_time
        if not keep_own or not comp.location_info:
            comp.location_info = g_loc or comp.location_info
    else:
        # 2b. Match built-in curated S19 archetype guide
        matched_guide: Optional[Tuple[str, str, str]] = None
        for req_units, g_early, g_mid, g_loc in CURATED_S19_GUIDES:
            if all(u in unit_names for u in req_units):
                matched_guide = (g_early, g_mid, g_loc)
                break

        if matched_guide:
            g_early, g_mid, g_loc = matched_guide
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
                ranged_carries = [c for c in carries if _parse_int(c.attack_range, 1) >= 3]
                melee_carries = [c for c in carries if _parse_int(c.attack_range, 1) <= 2]
                if ranged_carries and melee_carries:
                    rc_s = "、".join(c.display_name for c in ranged_carries[:2])
                    mc_s = "、".join(c.display_name for c in melee_carries[:2])
                    comp.location_info = f"前排 {tank_s} 顶第一排先吃伤，近战核心 {mc_s} 侧翼/二排跟进输出，远程主C {rc_s} 沉底安全角避开集火。"
                elif ranged_carries:
                    rc_s = "、".join(c.display_name for c in ranged_carries[:2])
                    comp.location_info = f"前排 {tank_s} 顶第一排吸收火力，核心输出 {rc_s} 沉底安全角落避开敌方集火。"
                else:
                    comp.location_info = f"前排 {tank_s} 先吃第一波伤害，近战核心 {carry_s} 站侧翼或二排切入收割。"

    # 3. Ensure every comp has an early_members board & apply S19 tactical hex formations!
    if not comp.early_members:
        comp.early_members = _synthesize_early_members(comp, ds)
    from data.formations import apply_tactical_formation_to_comp
    apply_tactical_formation_to_comp(comp, ds)


def _lookup_live_aug(aug, live_stats):
    from data.live_stats import lookup_live_augment_stat
    return lookup_live_augment_stat(aug, live_stats)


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

    # Helper to strip trailing + / Roman numerals (I/II/III) so "珠光莲花 I" and "珠光莲花 II" don't duplicate
    import re as _re
    def _norm_aug_base(name: str) -> str:
        s = _re.sub(r"[\s\+]+$", "", name or "")
        s = _re.sub(r"[，,]\s*等级\d+$", "", s)
        s = _re.sub(r"\s*(?:III|II|I|3|2|1)$", "", s).strip()
        return s

    comp_unit_names = {
        ds.champions[m.champion_api].display_name
        for m in comp.members
        if m.champion_api in ds.champions
    }
    is_hero_aug_comp = "强化专属" in comp.name

    # 1. Keep valid existing signature / injected / sheet recommended augments first
    picked: List[str] = []
    picked_names = set()
    for raw_k in list(comp.augments_recomm):
        a = aug_by_key.get(raw_k)
        if not a:
            continue
        if "你最强大的那个【" in (a.description or "") and not is_hero_aug_comp:
            continue
        base_nm = _norm_aug_base(a.name)
        if base_nm not in picked_names:
            picked.append(a.api_name)
            picked_names.add(base_nm)

    # 2. Seed comp-specific pro recommended augments from live hotfix curated_guides (e.g. 羁绊天梯 for Kayle, 刷新.exe for Pop)
    if len(picked) >= 6:
        comp.augments_recomm = picked[:6]
        return
    aug_by_name = {a.name: a for a in unique_augs}
    hf = getattr(live_stats, "hotfix_guides", None) if live_stats else None
    if isinstance(hf, dict) and not (comp.source == "每日速报" and picked):
        for entry in hf.get("curated_guides") or []:
            req = entry.get("units") or []
            excl = entry.get("exclude_units") or []
            if req and all(u in comp_unit_names for u in req) and not any(eu in comp_unit_names for eu in excl):
                for anm in entry.get("augments") or []:
                    a = aug_by_name.get(str(anm).strip())
                    if not a:
                        continue
                    base_nm = _norm_aug_base(a.name)
                    if base_nm not in picked_names:
                        picked.append(a.api_name)
                        picked_names.add(base_nm)
                break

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
    ad_kws = ("大剑", "攻速", "攻击力", "反曲之弓", "物理", "暴击")
    ap_kws = ("大棒", "法杖", "法力", "女神之泪", "法术强度", "技能暴击", "魔杖")
    combat_kws = ("装备", "锻造器", "神器", "光明", "护盾", "治疗", "全能吸血", "增伤")

    # Detect comp's primary damage profile (AD vs AP) from main carry items
    carry_item_names = " ".join(
        ds.equips[e].name for m in comp.members if (m.is_carry or m.items) for e in m.items[:3] if e in ds.equips
    )
    is_ap_comp = sum(1 for k in ("珠光", "虚空", "莫雷洛", "蓝霸符", "灭世者", "纳什", "大天使") if k in carry_item_names) >= 2
    is_ad_comp = sum(1 for k in ("无尽", "轻语", "海妖", "鬼索", "饮血", "泰坦", "斯特拉克", "死亡之刃") if k in carry_item_names) >= 2

    all_trait_names = {tr.name for tr in ds.traits.values() if tr.name and len(tr.name) >= 2}
    comp_active_traits = {tn for tn, cnt in trait_cnt.items() if cnt >= 2}

    scored: List[Tuple[float, str, str]] = []
    for a in unique_augs:
        base_nm = _norm_aug_base(a.name)
        if base_nm in picked_names:
            continue
        desc = a.description or ""
        # Block Hero-Exclusive Augments from leaking into unrelated comps!
        if "你最强大的那个【" in desc:
            if not is_hero_aug_comp:
                continue
            m_hero = _re.search(r"你最强大的那个【([^】]+)】", desc)
            if m_hero and m_hero.group(1) not in comp_unit_names:
                continue
        # Block Trait-Locked Augments (e.g. 千刀万剐【迅击鼓手】 / 刷新.exe【高能流行】) from leaking into unrelated comps!
        bracket_traits = {m.group(1) for m in _re.finditer(r"【([^】]+)】", desc) if m.group(1) in all_trait_names}
        for tn in all_trait_names:
            if tn in a.name:
                bracket_traits.add(tn)
        if bracket_traits and not (bracket_traits & comp_active_traits):
            continue
        st = _lookup_live_aug(a, live_stats)
        # Skip D/C-tier trap augments — INCLUDING weak trait emblems/crests (e.g. 非主流之环 5.97, K/DA之环 6.01, 海之歌之环 5.39)!
        if st and st.samples >= 30 and st.avg_placement >= (4.65 if bracket_traits else 4.55):
            continue
        # Do not let unverified (no-stat) generic emblems crowd out proven S/A augments
        if st is None and bracket_traits and any(k in a.name for k in ("之环", "之冕", "之魂", "棱彩巡演")):
            continue

        text = f"{a.name} {desc}"
        sc = 0.0
        # 1. Strongest signal: trait emblem / trait-specific augment matching comp's core traits!
        trait_hit = False
        for rank_i, tn in enumerate(top_traits):
            if len(tn) >= 2 and (f"【{tn}】" in text or tn in a.name):
                if trait_cnt[tn] < 3 and not any(k in a.name for k in ("之环", "之冕", "之魂", "纹章")):
                    continue
                sc += 48.0 - rank_i * 5.0
                if any(k in a.name for k in ("之环", "之冕", "之魂", "纹章")):
                    sc += 6.0
                trait_hit = True
                break

        # 2. Archetype + Damage Profile fit (Reroll / Fast95 / AD / AP)
        if not trait_hit:
            if is_reroll and any(k in text for k in reroll_kws):
                sc += 28.0
            elif is_fast95 and any(k in text for k in fast95_kws):
                sc += 28.0
            elif is_ap_comp and any(k in text for k in ap_kws):
                sc += 24.0
            elif is_ad_comp and any(k in text for k in ad_kws):
                sc += 24.0
            elif any(k in text for k in combat_kws):
                sc += 12.0

        if sc <= 0:
            continue

        # 3. Bounded live performance tie-breaker (clamped ±7 so global SS augments never overwrite every comp's identity!)
        if st and st.samples >= 20:
            sc += max(-7.0, min(7.0, (4.45 - st.avg_placement) * 9.0))
        else:
            sc -= 3.0

        scored.append((sc, a.api_name, base_nm))

    scored.sort(key=lambda x: x[0], reverse=True)
    for _, api, base_nm in scored:
        if len(picked) >= 6:
            break
        if base_nm not in picked_names:
            picked.append(api)
            picked_names.add(base_nm)

    comp.augments_recomm = picked[:6]


# Curated S19 entry preconditions (前置条件) & sleeper/niche strong plays for the big Tier Board!
_PRECONDITION_RULES: List[Tuple[Tuple[str, ...], str]] = [
    (("凯南强化专属",), "必拿凯南专属海克斯「他是电 他是光」（高分段 SS 级，前四率 68.5% / 吃鸡 28.4%！），配法爆/正义/夜刃冷门暴打全员。"),
    (("鳄鱼强化专属",), "拿到雷克顿英雄专属「救生员值班中」+ 物理战士装（饮血/血手/正义/无尽）且开局海之歌来牌顺再玩。"),
    (("瑟提强化专属",), "拿到瑟提英雄专属「爆梗重拳」+ 泰坦/饮血/血手再冲，适合冷门偷分。"),
    (("奥拉夫强化专属",), "拿到奥拉夫英雄专属「狂斧渐强音」+ 物理攻速装（羊刀/无尽/轻语）再玩，无专属不强玩。"),
    (("安妮强化专属",), "拿到安妮专属「举高点，提伯斯！我看不到舞台」+ 青龙刀/法爆/肉装再玩，必须尽早开 7 离子吃经济。"),
    (("伊莉丝强化专属",), "拿到伊莉丝专属「齿痕」+ 法爆/正义，3-1 四人口赌出三星蜘蛛再转 7 离子。"),
    (("莉莉娅强化专属",), "拿到莉莉娅专属「我又蹦又唱」+ 法强续航装再玩，冷门趣味体系。"),
    (("非主流强化专属",), "拿到非主流相关专属/纹章且前期连胜血量高再冲 5 非主流。"),
    (("爵士乐强化专属",), "拿到爵士乐专属/经济海克斯且中后期能平稳上 9 解锁史密奇再玩。"),
    (("五杀", "凯尔"), "强烈建议有「五杀乐队纹章」（金铲铲+锁子甲）或开局羊刀 + 早期高血量/来牌多再冲 7 五杀，没转职容易 8 级卡人口。"),
    (("舞者", "佛耶戈"), "开局直接发佛耶戈/2星舞者走连胜 + 物理近战装（饮血/泰坦/血手/正义）合适再玩，无装备硬玩易断连胜。"),
    (("古典乐", "烬"), "装备偏物理攻速（无尽/轻语/羊刀）或前期古典乐来牌顺即可硬玩；若拿到「大天使+泰坦 / 探索者护臂 / 飞升护符」可养 3★ 狗头（内瑟斯）当副C战神（前四 59%~67%）！"),
    (("主宰·薇恩", "花射薇恩"), "开局反曲弓/大剑多（羊刀必备）+ 前期嫖到 VN/派克，且场内同行 <= 1 家时优先冲，烂分极稳。"),
    (("高能流行", "萨勒芬妮", "吉格斯"), "开局发2★吉格斯带1装早解可酷伯 + 有D牌/战力海克斯再赌，注意6护卫武器同行抢芬妮。"),
    (("编舞师·阿狸", "盖伦阿狸", "阿狸&拉露恩"), "法装开局（法爆/青龙刀/纳什）+ 2-1/3阶段能凑 4 个不同心之钢或天才弈子解锁拉露恩时首选，8级必须2★盖伦才稳。"),
    (("护卫", "贾克斯"), "🔥【19.1c首推T0赌阵】彻底不带烈娜塔改带萨勒芬妮！开局武器/芬妮/D牌或战力海克斯直接冲；2-3前必D4下解芬妮；8级优先补蔚>吸血鬼。"),
    (("九五琴女", "合奏·娑娜"), "💎【极限定冷门上限 · 出场仅0.8%】常规局基本玩不出来！必须早期3合奏 + 大经济海克斯 + 前期连胜高血量速上9/10级再转，低血量严禁硬追。"),
    (("爵士金克丝", "PDD金克丝", "金克丝&悠米"), "前期装备够早（凑齐 3 件装尽快 7 级解锁金克丝）+ 血量经济健康能上 9 解锁史密奇时强度极高。"),
    (("离子火花",), "强烈建议拿到 S 级专属海克斯「夜空正被点亮」（前四 63.3%）或离子火花转职，且早期有金克丝/安妮装备再开 7 离子；无专属时容易烂分。"),
    (("奇亚娜", "伊芙琳"), "开局发非主流/真伤牌或物理+法系装即可直接走纯4/5非主流，完全无需K/DA转职。"),
    (("天才", "大龙", "玛尔扎哈"), "法装开局（蓝霸符/鬼书/法爆）+ 中期凑齐 5 天才解锁纳什男爵，适合前期稳血运营局。"),
    (("海之歌·塔莉垭", "海之歌·艾希"), "前期海之歌来牌顺 + 装备对口时再玩；低费赌阵需D牌海克斯，运营阵各费用站海之歌格解锁塔莉垭。"),
    (("德莱文", "卡莎"), "开局物理暴击/攻速装多（无尽/羊刀/轻语）+ 德莱文/卡莎/俄洛伊（首选冰甲）来牌顺时可玩。"),
    (("泽丽", "迅击", "爵士95"), "大后期九五阵容：需要经济/经验海克斯或高连胜血量速 8/9，开局「顶流明星」送泽丽或三纹章魔像时首选。"),
    (("心之钢", "厄斐琉斯"), "开局直接来 3 心之钢吃层数收菜，或拿到心之钢转职冲 7 心之钢时再玩，纯赌运营收菜节奏。"),
    (("国风", "霞"), "需要经济海克斯或前期国风/经纪人胡牌，且物理攻速装（无尽/轻语/羊刀）合适再上 9 成型。"),
    (("凯特琳", "KDA妮蔻", "妮蔻"), "⚠️【强依赖D牌海克斯】妮蔻/凯特琳低费赌狗必须拿到 D 牌海克斯（DD街区/棱彩门票/D个痛快）+ 开局牌极多再考虑，无D牌海克斯严禁硬玩。"),
    (("亚索",), "前期发亚索/真实伤害连胜 + 近战物理装（饮血/无尽/夜刃）合适时玩，当前版本偏冷门。"),
    (("摇滚恶魔",), "前期摇滚恶魔牌顺且尽早叠起炼狱偶像层数时再玩，没同行可赌三星。"),
]


def get_comp_precondition(comp: TeamComp, ds: SeasonDataset, live_stats: Optional[LiveMetaStats] = None) -> str:
    """Return concrete S19 entry precondition (前置条件) for any comp, preferring live hotfix rules."""
    if comp.source in ("表格导入", "每日速报") and comp.opening_note and len(comp.opening_note.strip()) >= 8 and not any(
        b in comp.opening_note for b in ("基于外服", "来源：表格导入")
    ):
        return comp.opening_note.strip()
    nm = comp.name
    unit_names = {
        ds.champions[m.champion_api].display_name
        for m in comp.members
        if m.champion_api in ds.champions
    }
    hay = nm + " " + " ".join(unit_names)
    # 1. Check live hot-reloaded daily preconditions first (carries latest hotfix buffs & pitfall warnings!)
    hf = getattr(live_stats, "hotfix_guides", None) if live_stats else None
    if isinstance(hf, dict) and "强化专属" not in nm:
        for rule in hf.get("preconditions") or []:
            note = str(rule.get("note") or "").strip()
            if not note:
                continue
            excl = rule.get("exclude_units") or []
            if any(eu in unit_names for eu in excl):
                continue
            req_all = rule.get("require_all") or []
            if req_all:
                if all(k in hay for k in req_all):
                    return note
                continue
            kws = rule.get("keywords") or []
            if kws and (any(k in nm for k in kws) or (len(kws) >= 2 and all(k in hay for k in kws[:2]))):
                return note
    if comp.opening_note and len(comp.opening_note.strip()) >= 8 and not any(
        b in comp.opening_note for b in ("基于外服", "来源：表格导入")
    ):
        return comp.opening_note.strip()
    for kws, note in _PRECONDITION_RULES:
        if any(k in nm for k in kws) or (len(kws) >= 2 and all(k in hay for k in kws[:2])):
            return note
    # Smart fallback from carry cost & items
    carries = [ds.champions[m.champion_api].display_name for m in comp.members if (m.is_carry or m.items) and m.champion_api in ds.champions]
    c_str = "/".join(carries[:2]) if carries else "主C"
    return f"前期装备契合 {c_str} 且体系牌来得顺、无多余同行时优先选择。"


# Highlighted Sleeper / Niche Strong S19 Plays (冷门强势 / 专属强化 / 神器神装组合)
SLEEPER_SPOTLIGHTS: List[Dict[str, str]] = [
    {
        "tag": "SS 专属",
        "title": "凯南英雄专属 ·「他是电 他是光」",
        "stats": "实测均排 3.22 · 前四 71.6% · 吃鸡 31.7%",
        "precondition": "2-1 刷到海克斯「他是电 他是光」无脑拿！凯南变身真伤刺客，每击杀永久加真伤。",
        "guide": "核心装备：珠光护手 + 正义之手 + 夜之锋刃/饮血；6人口慢D三星凯南，搭 6护卫 / 3真实伤害，冷门统治级吃鸡。",
        "search_comp": "凯南强化专属",
    },
    {
        "tag": "神器战神",
        "title": "狗头（内瑟斯）· 大天使/泰坦/探索者护臂/飞升护符",
        "stats": "大天使前四 59.0%(4558场) · 探索者护臂 66.7% · 飞升护符 65.7%",
        "precondition": "玩古典乐/主宰时前期狗头来牌多，或开局锻造器拿到「探索者的护臂 / 飞升护符 / 光明大天使」直接养狗头！",
        "guide": "核心装备：大天使之杖 + 泰坦的坚决 + 狂徒/探索者护臂/飞升护符；单顶前排越打越肉还能一敲秒后排，极度克制爆发不足的阵容。",
        "search_comp": "古典乐",
    },
    {
        "tag": "S 羁绊专属",
        "title": "7 离子火花 ·「夜空正被点亮」专属体系",
        "stats": "专属海克斯均排 3.83 · 前四 63.3% · 吃鸡 15.2%",
        "precondition": "刷到海克斯「夜空正被点亮」（每3秒按离子数量百分比炸高血敌军）或有离子火花转职再冲 7 离子，没专属慎硬玩！",
        "guide": "9人口精确 7 离子（格温/金克丝/希瓦娜/阿萝拉/提伯斯/安妮/伊莉丝）+ 厄运小姐(2制作人) + 蕾欧娜(2护卫)，尽早凑3件装解锁金克丝与250应援解锁格温。",
        "search_comp": "离子火花",
    },
    {
        "tag": "极限定冷门",
        "title": "九五琴女·娑娜 & 史密奇（出场仅 0.8%，极难成型）",
        "stats": "大成均排 3.26 · 前四 66.3% · 吃鸡 43.9% · 出场仅 0.8%",
        "precondition": "⚠️常规局基本玩不出来！必须开局 3合奏 + 大经济海克斯 + 连胜高血量能稳上 9/10 级再转，低血量千万别硬追！",
        "guide": "8级稳血存钱上 9 切「解锁95」解锁史密奇，琴女站经纪格带羊刀+无尽+蓝buff，梅尔补鬼书+虚空杖，成型几乎无天敌。",
        "search_comp": "九五琴女",
    },
    {
        "tag": "首推赌阵",
        "title": "6护卫贾克斯 + 萨勒芬妮（已淘汰旧版烈娜塔）",
        "stats": "均排 4.18 · 前四 54.8% · 吃鸡 21.2% · 出场 7.4%",
        "precondition": "开局武器/芬妮/大剑水滴多直接冲！2-3前D4下解芬妮，8级优先补1张蔚（开2电子舞曲质变）。",
        "guide": "6护卫超高双抗，武器青龙刀+泰坦+饮血，芬妮鬼书+虚空杖+青龙刀铺满重伤法穿，狗头振奋+冕卫+狂徒（少做石像鬼）。",
        "search_comp": "贾克斯",
    },
    {
        "tag": "上限变阵",
        "title": "15星K/DA·伊芙琳（有 K/DA 转职时）",
        "stats": "15星K/DA 均排 3.45 · 3★寡妇锁决赛圈",
        "precondition": "仅在拿到 K/DA 转职 / 巨星能量时切入；没 K/DA 转直接玩热门榜「非主流·奇亚娜&伊芙琳」纯 4/5 非主流！",
        "guide": "6-7级慢D三星寡妇/奇亚娜/酒桶，K/DA转给3★奇亚娜，大剑全给奇亚娜、寡妇不要青龙刀（纳什/法爆/帽子）。",
        "search_comp": "15星K/DA",
    },
]


def build_live_sleeper_spotlights(
    ds: SeasonDataset,
    live_stats: Optional[LiveMetaStats],
    all_comps: List[TeamComp],
) -> List[Dict[str, str]]:
    """Dynamically compute Sleeper / Hero-Augment / Artifact-Carry spotlights + daily Pro Hotfix Highlights!"""
    out: List[Dict[str, str]] = []
    # 0. Prepend daily hot-reloaded Challenger / Bilibili Pro Spotlights & Pitfall Warnings!
    hf = getattr(live_stats, "hotfix_guides", None) if live_stats else None
    if isinstance(hf, dict):
        for sp in hf.get("pro_spotlights") or []:
            if isinstance(sp, dict) and sp.get("title"):
                out.append({
                    "tag": str(sp.get("tag") or "🔥 高手速报"),
                    "title": str(sp.get("title") or ""),
                    "stats": str(sp.get("stats") or ""),
                    "precondition": str(sp.get("precondition") or ""),
                    "guide": str(sp.get("guide") or ""),
                    "search_comp": str(sp.get("search_comp") or ""),
                })

    if not live_stats or not live_stats.is_populated:
        return out or list(SLEEPER_SPOTLIGHTS)


    import re as _re

    # 1. Top Live Hero-Exclusive Augments (auto-adapts whenever a hotfix buffs/nerfs a hero augment!)
    hero_hits: List[Tuple[float, str, str, object]] = []
    seen_hero_nm: Set[str] = set()
    for a in ds.augments.values():
        desc = a.description or ""
        if "你最强大的那个【" not in desc:
            continue
        base = a.name.rstrip("+").strip()
        if base in seen_hero_nm:
            continue
        st = live_stats.augments_by_name.get(a.name) or live_stats.augments_by_name.get(base)
        if not st or st.samples < 30:
            continue
        m_h = _re.search(r"你最强大的那个【([^】]+)】", desc)
        hero_nm = m_h.group(1) if m_h else ""
        seen_hero_nm.add(base)
        hero_hits.append((st.avg_placement, hero_nm, a.name, st))

    hero_hits.sort(key=lambda x: x[0])
    for avg_p, hero_nm, aug_nm, st in hero_hits[:2]:
        if avg_p <= 4.35:
            out.append({
                "tag": f"{st.tier} 英雄专属",
                "title": f"{hero_nm}英雄专属 ·「{aug_nm}」",
                "stats": f"实时均排 {st.avg_placement:.2f} · 前四 {st.top4_rate:.1f}% · 吃鸡 {st.win_rate:.1f}%（{st.samples:,}场）",
                "precondition": f"2-1 刷到「{aug_nm}」且装备对口直接拿！当前版本高分段冷门强势英雄专属。",
                "guide": f"围绕三星{hero_nm}配核心输出/续航装（点右侧「选用关联阵容」查看完整出装与站位）。",
                "search_comp": f"{hero_nm}强化专属" if any(f"{hero_nm}强化专属" in c.name for c in all_comps) else hero_nm,
            })

    # 2. Live Low-Pick High-Winrate Sleeper / Capstone Comps from hourly rolling PC meta
    # Strict quality gate: avg_rank <= 4.30 (prevents contested 4.39 comps like 高能流行 from showing as dark horses!)
    existing_sp_hints = {str(s.get("search_comp") or "") for s in out if s.get("search_comp")}
    meta_comps = [c for c in all_comps if c.source == "胜率大盘" and c.avg_rank is not None and c.pick_rate is not None]
    sleepers = [
        c for c in meta_comps
        if (c.pick_rate or 99.0) <= 5.5
        and (c.avg_rank or 9.0) <= 4.30
        and (c.win_rate or 0.0) >= 12.0
        and ((c.win_rate or 0.0) >= 13.0 or (c.top4_rate or 0.0) >= 54.0)
        and not any(h and h in c.name for h in existing_sp_hints)
    ]
    sleepers.sort(key=lambda c: (c.avg_rank or 9.0, -(c.win_rate or 0.0)))
    for sc in sleepers[:2]:
        clean_nm = _re.sub(r"^【大盘】\s*", "", sc.name).strip()
        is_cap = (sc.pick_rate or 0.0) <= 2.2 and (sc.win_rate or 0.0) >= 24.0
        out.append({
            "tag": "大成天花板" if is_cap else "冷门高胜黑马",
            "title": f"{clean_nm}（出场仅 {sc.pick_rate:.1f}%）",
            "stats": f"实时均排 {sc.avg_rank:.2f} · 前四 {sc.top4_rate:.1f}% · 吃鸡 {sc.win_rate:.1f}%（{sc.sample_count or 0:,}场）",
            "precondition": get_comp_precondition(sc, ds, live_stats),
            "guide": f"前期：{sc.early_info or '连胜保血过渡'}  |  节奏：{sc.d_time or '稳血上人口成型'}",
            "search_comp": clean_nm.split("·")[0],
        })

    # 3. Live Top Artifact / Tank-Carry God Combo (dynamically checks Nasus + overall top live Artifact holder!)
    nasus_bits = []
    for iname in ("探索者的护臂", "飞升护符", "光明版大天使之杖", "大天使之杖", "泰坦的坚决"):
        ist = live_stats.items_by_name.get(iname)
        if not ist:
            continue
        for h in ist.top_units:
            if h.unit_name == "内瑟斯" and h.samples >= 40 and h.avg_placement <= 4.25:
                nasus_bits.append((h.avg_placement, iname, h.top4_rate, h.samples))
                break
    if nasus_bits:
        nasus_bits.sort(key=lambda x: x[0])
        top_n = nasus_bits[:3]
        stat_str = " · ".join(f"{nm} 前四 {t4:.1f}%({smp}场)" for _, nm, t4, smp in top_n)
        out.append({
            "tag": "神器战神",
            "title": "狗头（内瑟斯）· 神器/大天使战神玩法",
            "stats": stat_str,
            "precondition": "古典乐/主宰前期狗头来牌多，或锻造器开出「探索者的护臂 / 飞升护符 / 光明大天使」直接养狗头！",
            "guide": "出装大天使+泰坦+神器/狂徒，单顶前排越打越肉一敲秒后排，极克慢热阵容。",
            "search_comp": "古典乐",
        })

    # Also find the #1 non-Nasus Artifact-Champion combo in current live data!
    best_art_combo: Optional[Tuple[float, str, str, float, int]] = None
    for iname, ist in live_stats.items_by_name.items():
        if ist.category != "artifact" or ist.samples < 250:
            continue
        for h in ist.top_units[:3]:
            if h.unit_name == "内瑟斯" or h.samples < 80:
                continue
            if best_art_combo is None or h.avg_placement < best_art_combo[0]:
                best_art_combo = (h.avg_placement, h.unit_name, iname, h.top4_rate, h.samples)
    if best_art_combo and best_art_combo[0] <= 4.10:
        avg_h, uname, iname, t4_h, smp_h = best_art_combo
        out.append({
            "tag": "实时神器天配",
            "title": f"{uname} +「{iname}」",
            "stats": f"实测持装均排 {avg_h:.2f} · 前四 {t4_h:.1f}%（{smp_h:,}场大师+样本）",
            "precondition": f"神器锻造器刷到「{iname}」时，当前版本给【{uname}】契合度断层领先！",
            "guide": f"可优先围绕 {uname} 所在体系转阵（点击右侧按钮直接切到包含 {uname} 的高胜率阵容）。",
            "search_comp": uname,
        })

    # 4. Top Live Trait-Exclusive Power Augment (e.g. 夜空正被点亮 / 棱彩巡演 / 刷新.exe)
    all_trait_names = {tr.name for tr in ds.traits.values() if tr.name and len(tr.name) >= 2}
    trait_augs: List[Tuple[float, str, str, str, object]] = []
    seen_ta: Set[str] = set()
    for a in ds.augments.values():
        desc = a.description or ""
        if "你最强大的那个【" in desc:
            continue
        base = a.name.rstrip("+").strip()
        if base in seen_ta:
            continue
        st = live_stats.augments_by_name.get(a.name) or live_stats.augments_by_name.get(base)
        if not st or st.samples < 150 or st.tier not in ("SS", "S"):
            continue
        matched_tr = next((tn for tn in all_trait_names if f"【{tn}】" in desc or tn in a.name), "")
        if not matched_tr:
            continue
        seen_ta.add(base)
        trait_augs.append((st.avg_placement, matched_tr, a.name, desc, st))
    trait_augs.sort(key=lambda x: x[0])
    for avg_p, tname, aname, desc, st in trait_augs[:1]:
        out.append({
            "tag": f"{st.tier} 羁绊专属",
            "title": f"{tname}专属海克斯 ·「{aname}」",
            "stats": f"实时均排 {st.avg_placement:.2f} · 前四 {st.top4_rate:.1f}% · 吃鸡 {st.win_rate:.1f}%（{st.samples:,}场）",
            "precondition": f"刷到「{aname}」直接考虑转【{tname}】体系，当前版本实测最强羁绊专属海克斯之一。",
            "guide": desc.replace("\n", " ")[:120],
            "search_comp": tname,
        })

    # 5. Live Hero-Augment Trap Audit: surface ALL D/C-tier hero augs dynamically so players never get baited!
    weak_notes = []
    for avg_p, hero_nm, aug_nm, st in sorted(hero_hits, key=lambda x: -x[0]):
        if avg_p >= 4.55:
            weak_notes.append(f"{hero_nm}「{aug_nm}」均排{avg_p:.2f}/前四{st.top4_rate:.0f}%({st.tier})")
    if weak_notes:
        out.append({
            "tag": "⚠️ 冷门专属避坑监控",
            "title": f"当前 {len(weak_notes)} 个英雄专属实测偏弱（实时自动校准）",
            "stats": " · ".join(weak_notes[:4]),
            "precondition": "以上专属强化当前高分段均值全在 4.6~6.3（D/C 级），严禁裸拿！若后续热补丁加强，每小时实时同步会自动把它们升到顶部「SS/S 英雄专属」。",
            "guide": "完整清单见下方「冷门/专属」列表（已按实时大师+数据自动标级：凯南 SS 3.21 居首，伊莉丝/奥拉夫/鳄鱼/安妮/莉莉娅均已降级标红）。",
            "search_comp": "凯南强化专属",
        })

    return out or list(SLEEPER_SPOTLIGHTS)


# Common Chinese TFT S19 nicknames -> official champion names so searching "猫咪" / "牛头" / "龙女" always matches!
CHAMPION_NICKNAME_ALIASES: Dict[str, str] = {
    "猫咪": "悠米",
    "猫": "悠米",
    "龙女": "希瓦娜",
    "牛头": "阿利斯塔",
    "牛": "阿利斯塔",
    "狗头": "内瑟斯",
    "武器": "贾克斯",
    "琴女": "娑娜",
    "寡妇": "伊芙琳",
    "男枪": "格雷福斯",
    "吸血鬼": "弗拉基米尔",
    "兔兔": "阿萝拉",
    "兔子": "阿萝拉",
    "vn": "薇恩",
    "ez": "伊泽瑞尔",
    "炸弹人": "吉格斯",
    "炸弹": "吉格斯",
    "铁男": "莫德凯撒",
    "芬妮": "萨勒芬妮",
    "天使": "凯尔",
    "酒桶": "古拉加斯",
    "卡牌": "崔斯特",
    "死歌": "卡尔萨斯",
    "盲僧": "李青",
    "猴子": "孙悟空",
    "女枪": "厄运小姐",
    "小炮": "崔丝塔娜",
    "狐狸": "阿狸",
    "寒冰": "艾希",
    "露露": "璐璐",
    "木木": "阿木木",
    "大龙": "纳什男爵",
    "男爵": "纳什男爵",
    "蜘蛛": "伊莉丝",
    "俄洛伊": "俄洛伊",
    "章鱼妈": "俄洛伊",
}


def matches_comp_keywords(haystack: str, raw_keywords: List[str]) -> bool:
    """Match search keywords against a lowercased comp haystack with CN champion nickname fallback."""
    if not raw_keywords:
        return True
    for kw in raw_keywords:
        if kw in haystack:
            continue
        # Try exact alias lookup first, then substring nickname replacement (e.g. "猫咪金克丝" -> "悠米" & "金克丝")
        mapped = CHAMPION_NICKNAME_ALIASES.get(kw)
        if mapped and mapped.lower() in haystack:
            continue
        replaced = kw
        hit_any_alias = False
        for nick, official in CHAMPION_NICKNAME_ALIASES.items():
            if len(nick) >= 2 and nick in replaced:
                replaced = replaced.replace(nick, f" {official.lower()} ")
                hit_any_alias = True
        if hit_any_alias:
            parts = [p for p in replaced.split() if p]
            if parts and all(p in haystack for p in parts):
                continue
        return False
    return True


