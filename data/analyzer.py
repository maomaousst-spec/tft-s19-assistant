"""S19 Augment Tier Engine, Artifact/Radiant Holder Recommender, and Ctrl+5 OCR Screen Analyzer.

100% read-only screen capture + offline Chinese OCR (RapidOCR) using normalized screen ratios
so it works seamlessly across 720p, 1080p, 2K (1440p), and 4K (2160p) resolutions.
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

import numpy as np

from data.live_stats import LiveMetaStats, lookup_live_augment_stat
from data.official_fetcher import _parse_int
from models import Augment, Champion, Equip, SeasonDataset, TeamComp, Trait


@dataclass
class AugmentAnalysis:
    augment: Augment
    tier: str                      # SS / S / A / B / C / D
    category: str                  # 经济/D牌 | 战力 | 装备/神器 | 羁绊/转职 | 英雄专属 | 棱彩任务
    summary: str
    current_comp_fit: str = ""     # e.g. "🔥 适配当前阵容，强烈推荐！"
    is_comp_bis: bool = False      # True when directly recommended for / high-synergy with selected comp
    matching_comps: List[TeamComp] = field(default_factory=list)
    score: float = 0.0
    avg_placement: Optional[float] = None
    top4_rate: Optional[float] = None
    win_rate: Optional[float] = None
    samples: int = 0
    stage_summary: str = ""
    data_source: str = "官方推荐估算"
    screen_anchor_norm: Optional[Tuple[float, float]] = None  # (cx_norm, top_y_norm) on full game screen


@dataclass
class SpecialItemAnalysis:
    equip: Equip
    kind: str                      # "神器" | "光明"
    tier: str                      # SS / S / A / B / C
    note: str
    best_holders: List[Champion] = field(default_factory=list)
    current_comp_holders: List[Champion] = field(default_factory=list)
    matching_comps: List[TeamComp] = field(default_factory=list)
    score: float = 0.0
    avg_placement: Optional[float] = None
    top4_rate: Optional[float] = None
    win_rate: Optional[float] = None
    samples: int = 0
    holder_stats: Dict[str, str] = field(default_factory=dict)  # champ_api -> "均排3.72 · 255场"
    data_source: str = "版本强度评估"
    screen_anchor_norm: Optional[Tuple[float, float]] = None  # (cx_norm, top_y_norm) on full game screen


@dataclass
class CompRecommendation:
    comp: TeamComp
    score: float
    reasons: List[str] = field(default_factory=list)


@dataclass
class ScreenAnalysisResult:
    detected_augments: List[AugmentAnalysis] = field(default_factory=list)
    detected_items: List[SpecialItemAnalysis] = field(default_factory=list)
    detected_traits: List[Trait] = field(default_factory=list)
    detected_champions: List[Champion] = field(default_factory=list)
    inspected_champion: Optional[Champion] = None  # Right-side inspected unit (e.g. 顶流明星 5-cost Zeri)
    detected_encounter: str = ""                   # Top encounter banner (e.g. 顶流明星)
    detected_stage: str = ""                       # Top stage indicator ("2-1" | "3-2" | "4-2")
    recommended_comps: List[CompRecommendation] = field(default_factory=list)
    raw_texts: List[str] = field(default_factory=list)
    error: str = ""


# Curated S19 Artifact meta metadata: api_name -> (tier, role_profile, tactical_note)
# role_profile: "as_carry" | "ad_carry" | "ap_caster" | "ap_dot" | "bruiser" | "tank" | "hp_tank" | "cc_tank" | "econ_as" | "flex"
ARTIFACT_PROFILES: Dict[str, Tuple[str, str, str]] = {
    "DA_Artifact_NavoriFlickerblade": ("SS", "as_carry", "无限叠攻速+双攻，攻速后排版本T0神装"),
    "DA_Artifact_Dawncore":           ("SS", "ap_caster", "蓝条越放越短，高频法核质变神器"),
    "DA_Artifact_Manazane":           ("SS", "ap_caster", "首次放技回110蓝，大招法核连续启动"),
    "DA_Artifact_WitsEnd":            ("SS", "as_carry", "高频魔法附伤+全能法吸，攻速C/近战C极强"),
    "DA_Artifact_Fishbones":          ("S",  "ad_carry", "+2射程随机点杀后排，射手/近战变远程神装"),
    "DA_Artifact_RapidFireCannon":    ("S",  "bruiser",  "+1射程且击杀继续加距离，近战战士质变"),
    "DA_Artifact_BlightingJewel":     ("S",  "ap_dot",   "持续法伤减魔抗并回蓝，毒伤/DOT法核专属级"),
    "DA_Artifact_DeathsDefiance":     ("S",  "bruiser",  "50%伤害延缓结算，近战战士防暴毙神装"),
    "DA_Artifact_ZhonyasParadox":     ("S",  "ap_caster", "40%血3秒金身无敌，前排法核/单核防切极强"),
    "DA_Artifact_LightshieldCrest":   ("S",  "tank",     "双抗转全队高频护盾，高双抗主坦团战神装"),
    "DA_Artifact_AegisOfDawn":        ("S",  "tank",     "偷护甲+按护甲回血，护卫/主宰主坦极硬"),
    "DA_Artifact_AegisOfDusk":        ("S",  "tank",     "偷魔抗+按魔抗打伤，搭黎明圣盾触发翻倍"),
    "DA_Artifact_SilvermereDawn":     ("S",  "bruiser",  "免控+普攻眩晕0.8秒，低攻速高爆发战士强配"),
    "DA_Artifact_GamblersBlade":      ("S",  "as_carry", "30金满攻速+普攻打钱，前期连胜滚经济极强"),
    "DA_Artifact_GoldCollector":      ("S",  "ad_carry", "12%斩杀+概率掉金币，前期打工/物理C收割"),
    "DA_Artifact_MogulsMail":         ("S",  "hp_tank",  "挨打叠双抗血量+持续产金，前期单顶肉核神装"),
    "DA_Artifact_HellfireHatchet":    ("S",  "bruiser",  "生命值转物伤+残血高攻速，血量战士强装"),
    "DA_Artifact_TitanicHydra":       ("S",  "bruiser",  "血量+攻击转溅射AOE，重装战士清场利器"),
    "DA_Artifact_Hullcrusher":        ("A",  "hp_tank",  "单顶+500血与双攻，单前排坦克/战士前期极强"),
    "DA_Artifact_LudensTempest":      ("A",  "ap_caster", "击杀溢出伤害炸双目标，高爆发法核收割强"),
    "DA_Artifact_LichBane":           ("A",  "ap_caster", "低蓝条放技强化普攻，高频施法英雄适配"),
    "DA_Artifact_SeekersArmguard":    ("A",  "bruiser",  "参与击杀无限叠双抗法强，法系战士越打越肉"),
    "DA_Artifact_InfinityForce":      ("A",  "bruiser",  "全属性均衡加成，战士/全能C万金油"),
    "DA_Artifact_Mittens":            ("A",  "bruiser",  "免疫重伤灼烧+移速攻速，近战突进C怕重伤必拿"),
    "DA_Artifact_StatikkShiv":        ("A",  "as_carry", "每3次普攻电6人，攻速法系/前期连胜神器"),
    "DA_Item_Artifact_TalismanOfAscension": ("A", "hp_tank", "22秒后血量翻倍+120%增伤，极肉拖加时阵容强"),
    "DA_Artifact_ForbiddenIdol":      ("A",  "tank",     "40%护盾转永久最大生命，自带高护盾坦克神装"),
    "DA_Artifact_HorizonFocus":       ("A",  "cc_tank",  "眩晕目标劈30%最大生命雷电，强控前排专属"),
    "DA_Artifact_EternalPact":        ("A",  "ap_caster", "绑定最高血前排，前排放技回蓝/阵亡加40法强"),
    "DA_Artifact_CappaJuice":         ("A",  "ad_carry", "击杀叠帽子加双攻，前期早来滚雪球收益高"),
    "DA_Artifact_TheIndomitable":     ("B",  "hp_tank",  "免控+15%血量并将目标拉近，防位移主坦功能装"),
    "DA_Artifact_VoidGauntlet":       ("B",  "hp_tank",  "阵亡释放储存血量核爆，前排高血量坦克可用"),
}

# High-value universal S19 augment keywords for baseline tier estimation
SS_AUG_KEYWORDS = (
    "高级贷款", "升级咯", "闪若金鳞", "生日礼物", "棱彩门票", "耐心学习",
    "纷乱头脑", "清晰头脑", "新人入队", "投资", "大买特买", "天涯若比邻",
    "便携锻炉", "活体锻炉", "潘朵拉的装备", "悬枪济世", "四费增援",
)
S_AUG_KEYWORDS = (
    "英雄福袋", "摇钱树", "上进心", "扩展包", "D个痛快", "物尽其用",
    "天生二星", "团队建设", "治疗法球", "飞升", "源计划", "激昂墓志铭",
    "珠光莲花", "潘朵拉的备战席", "利滚利", "对冲基金", "棱彩巡演",
    "之冕", "之徽", "转职", "光明重构器", "光明圣物", "成吨", "剑之工匠", "法杖",
)


class S19RatingEngine:
    """Computes S19 ratings, categories, and best holders driven by live Master+ stats + official comps."""

    def __init__(
        self,
        ds: SeasonDataset,
        all_comps: Sequence[TeamComp],
        live_stats: Optional[LiveMetaStats] = None,
    ) -> None:
        self.ds = ds
        self.all_comps = list(all_comps)
        self.live_stats: LiveMetaStats = live_stats or LiveMetaStats()
        if self.ds and self.live_stats:
            self.live_stats.bind_dataset(self.ds)
        self._aug_recomm_counts: Counter = Counter()
        self._aug_replace_counts: Counter = Counter()
        self._aug_to_comps: Dict[str, List[TeamComp]] = {}
        self._base_item_holders: Dict[str, Counter] = {}
        self._base_item_comp_hits: Counter = Counter()
        self._base_item_to_comps: Dict[str, List[TeamComp]] = {}
        self._champ_item_archetypes: Dict[str, Set[str]] = {}
        self._champ_by_cn: Dict[str, Champion] = {}
        self._build_indices()

    def update_comps(self, all_comps: Sequence[TeamComp]) -> None:
        self.all_comps = list(all_comps)
        self._build_indices()

    def update_live_stats(self, live_stats: LiveMetaStats) -> None:
        self.live_stats = live_stats or LiveMetaStats()

    def _find_champion_by_cn(self, name: str) -> Optional[Champion]:
        raw = str(name or "").strip()
        if not raw:
            return None
        if raw in self._champ_by_cn:
            return self._champ_by_cn[raw]
        base = re.split(r"[·•(（\s]", raw)[0]
        if base in self._champ_by_cn:
            return self._champ_by_cn[base]
        for cn, ch in self._champ_by_cn.items():
            if base and (cn.startswith(base) or base.startswith(cn)):
                return ch
        return None

    def _build_indices(self) -> None:
        self._aug_recomm_counts.clear()
        self._aug_replace_counts.clear()
        self._aug_to_comps.clear()
        self._base_item_holders.clear()
        self._base_item_comp_hits.clear()
        self._base_item_to_comps.clear()
        self._champ_item_archetypes.clear()
        self._champ_by_cn.clear()
        for ch in self.ds.champions.values():
            self._champ_by_cn[ch.display_name] = ch
            short = re.split(r"[·•(（\s]", ch.display_name)[0]
            if short and short not in self._champ_by_cn:
                self._champ_by_cn[short] = ch

        tier_weight = {"SS": 3, "S": 2, "A": 1.5, "B": 1, "C": 0.7, "D": 0.5}

        for comp in self.all_comps:
            w = tier_weight.get(comp.tier, 1.0)
            if comp.source == "官方严选":
                w *= 1.5
            for aid in comp.augments_recomm:
                self._aug_recomm_counts[aid] += 1
                self._aug_to_comps.setdefault(aid, []).append(comp)
            for aid in comp.augments_replace:
                self._aug_replace_counts[aid] += 1
                if comp not in self._aug_to_comps.get(aid, []):
                    self._aug_to_comps.setdefault(aid, []).append(comp)

            seen_eq_in_comp: Set[str] = set()
            for m in comp.members:
                for eapi in m.items + m.backup_items:
                    self._base_item_holders.setdefault(eapi, Counter())[m.champion_api] += w
                    if eapi not in seen_eq_in_comp:
                        self._base_item_comp_hits[eapi] += w
                        self._base_item_to_comps.setdefault(eapi, []).append(comp)
                        seen_eq_in_comp.add(eapi)

        # Classify every champion's natural role archetype from S19 stats + item builds
        for api, ch in self.ds.champions.items():
            tags: Set[str] = set()
            rng = _parse_int(ch.attack_range, 1)
            skill = f"{ch.skill_name} {ch.skill_desc}"
            top_eqs = [
                self.ds.equips[e].name
                for e, _ in self._base_item_holders_for_champ(api).most_common(5)
                if e in self.ds.equips
            ]
            eq_txt = " ".join(top_eqs)

            if rng >= 3:
                if any(k in eq_txt for k in ("鬼索", "无尽", "轻语", "海妖", "死亡之刃", "巨人杀手")):
                    tags.add("as_carry")
                    tags.add("ad_carry")
                if any(k in eq_txt for k in ("朔极", "蓝霸符", "珠光", "大天使", "莫雷洛", "虚空之杖", "灭世者")):
                    tags.add("ap_caster")
                if any(k in skill for k in ("持续", "每秒", "灼烧", "感染", "毒", "弹跳")):
                    tags.add("ap_dot")
                if not tags:
                    tags.add("ad_carry" if "物理伤害" in skill else "ap_caster")
            else:
                if any(k in eq_txt for k in ("饮血", "泰坦", "斯特拉克", "正义", "夜之锋刃", "无尽")):
                    tags.add("bruiser")
                if any(k in eq_txt for k in ("石像鬼", "狂徒", "振奋", "日炎", "巨龙之爪", "棘刺", "薄暮", "冕卫")):
                    tags.add("tank")
                    tags.add("hp_tank")
                if any(k in skill for k in ("眩晕", "击飞", "嘲讽", "控制")):
                    tags.add("cc_tank")
                if any(k in skill for k in ("护盾", "治疗", "回复", "最大生命")):
                    tags.add("hp_tank")
                    tags.add("tank")
                if not tags:
                    tags.add("tank" if _parse_int(ch.armor, 30) >= 45 else "bruiser")
            self._champ_item_archetypes[api] = tags

    def _base_item_holders_for_champ(self, champ_api: str) -> Counter:
        c = Counter()
        for eapi, holder_cnt in self._base_item_holders.items():
            if champ_api in holder_cnt:
                c[eapi] += holder_cnt[champ_api]
        return c

    def _classify_augment(self, aug: Augment) -> str:
        text = f"{aug.name} {aug.description}"
        if "棱彩巡演" in aug.name or "棱彩" in aug.name and "任务" in text:
            return "棱彩任务"
        if "专属" in aug.name or "的技能" in text or "获得1个【" in text and "最强大的那个" in text:
            return "英雄专属"
        if any(k in aug.name for k in ("之徽", "之冕", "之魂", "纹章", "转职")) or "纹章" in text:
            return "羁绊/转职"
        if any(k in text for k in ("金币", "刷新", "经验值", "升级", "利息", "商店", "回合", "连胜", "连败")):
            return "经济/D牌"
        if any(k in text for k in ("神器", "光明", "锻造器", "成装", "基础装备", "散件", "窃贼手套", "装备")):
            return "装备/神器"
        return "战力"

    def _lookup_live_augment(self, aug: Augment):
        return lookup_live_augment_stat(aug, self.live_stats)

    def rate_augment(
        self,
        aug: Augment,
        current_comp: Optional[TeamComp] = None,
        stage: str = "",
    ) -> AugmentAnalysis:
        cat = self._classify_augment(aug)
        rec = self._aug_recomm_counts.get(aug.api_name, 0) + self._aug_recomm_counts.get(aug.hex_id, 0)
        rep = self._aug_replace_counts.get(aug.api_name, 0) + self._aug_replace_counts.get(aug.hex_id, 0)

        # Look up real-time high-elo live stats first (data-driven S/A/B/C/D rating!)
        live = self._lookup_live_augment(aug)

        # Find comps directly recommending this augment OR sharing any trait mentioned in its name/desc
        mentioned_traits: List[Trait] = []
        aug_text = f"{aug.name} {aug.description}"
        for tr in self.ds.traits.values():
            if len(tr.name) >= 2 and (f"【{tr.name}】" in aug_text or tr.name in aug.name):
                mentioned_traits.append(tr)

        matched: List[TeamComp] = list(
            self._aug_to_comps.get(aug.api_name, []) or self._aug_to_comps.get(aug.hex_id, [])
        )
        seen_ids = {c.comp_id for c in matched}
        if mentioned_traits:
            t_ids = {t.api_name for t in mentioned_traits}
            for comp in self.all_comps:
                if comp.comp_id in seen_ids:
                    continue
                cnt = sum(
                    1 for m in comp.members
                    if m.champion_api in self.ds.champions
                    and (set(self.ds.champions[m.champion_api].all_trait_ids) & t_ids)
                )
                if cnt >= 2:
                    matched.append(comp)
                    seen_ids.add(comp.comp_id)

        # Fit against current selected comp
        fit_note = ""
        fit_bonus = 0.0
        is_comp_bis = False
        if current_comp:
            if aug.api_name in current_comp.augments_recomm or aug.hex_id in current_comp.augments_recomm:
                fit_note = f"🔥 适配当前阵容，建议优先拿！"
                fit_bonus = 18.0
                is_comp_bis = True
            elif aug.api_name in current_comp.augments_replace or aug.hex_id in current_comp.augments_replace:
                fit_note = "✓ 当前阵容备选推荐"
                fit_bonus = 8.0
            elif mentioned_traits:
                cur_tids = set()
                for m in current_comp.members:
                    ch = self.ds.champions.get(m.champion_api)
                    if ch:
                        cur_tids.update(ch.all_trait_ids)
                hits = [t.name for t in mentioned_traits if t.api_name in cur_tids]
                if hits:
                    fit_note = f"🔥 精准契合当前阵容【{'/'.join(hits[:2])}】"
                    fit_bonus = 12.0
                    if (
                        live is None
                        or (live.avg_placement is not None and live.avg_placement <= 4.35)
                        or (live.avg_placement is None and live.tier in ("SS", "S", "A"))
                    ):
                        is_comp_bis = True

        if live is not None and live.tier:
            stage_tiers = getattr(live, "stage_tiers", None) or {}
            use_stage = stage if (stage and stage in stage_tiers) else ""
            tier = stage_tiers[use_stage] if use_stage else live.tier
            if live.avg_placement is not None and live.samples >= 15:
                tier_base = {"SS": 92.0, "S": 82.0, "A": 70.0, "B": 58.0, "C": 46.0, "D": 35.0}.get(tier, 55.0)
                perf_adj = (4.50 - live.avg_placement) * 18.0
                score = tier_base + perf_adj * 0.45 + fit_bonus
                avg_p = live.avg_placement
                top4 = live.top4_rate
                win = live.win_rate
                samples = live.samples
                data_src = live.source or "PC端游数据"
            else:
                # 100% Pure PC TFTAcademy World-Champion Tier List (Dishsoap & Frodan, stage-aware 2-1/3-2/4-2!)
                tier_base = {"SS": 92.0, "S": 84.0, "A": 72.0, "B": 58.0, "C": 44.0, "D": 32.0}.get(tier, 56.0)
                rank_bonus = max(0.0, 5.0 - min(40, int(getattr(live, "rank_in_tier", 999))) * 0.12)
                score = tier_base + rank_bonus + fit_bonus
                avg_p = None
                top4 = None
                win = None
                samples = 0
                data_src = live.source or "TFTAcademy 端游评级"
            if use_stage:
                stage_s = f"当前{use_stage}:{tier}" + (f" · ({live.stage_summary})" if live.stage_summary else "")
            else:
                stage_s = live.stage_summary
        else:
            # Cap unrated fallback score cleanly when an augment is absent from PC tierlist
            score = 46.0 + min(18.0, rec * 8.0 + rep * 3.5) + fit_bonus * 0.6
            if aug.tier == 3:
                score += 3.0
            if any(k in aug.name for k in SS_AUG_KEYWORDS):
                score += 10.0
            elif any(k in aug.name for k in S_AUG_KEYWORDS):
                score += 6.0
            if cat in ("经济/D牌", "装备/神器"):
                score += 3.0
            score = min(74.0, score)
            if score >= 68:
                tier = "S"
            elif score >= 56:
                tier = "A"
            elif score >= 48:
                tier = "B"
            else:
                tier = "C"
            avg_p = None
            top4 = None
            win = None
            samples = 0
            stage_s = ""
            data_src = "端游规则估算"

        # Tactical condition warnings for delayed / comp-locked / stall-dependent augments!
        # PC TFTAcademy already gives honest tiers (金蛋 C / 高塔 B / 冲进舞池 B / Drop A / 男爵幻域 A),
        # and these warnings make the exact pick condition unmistakable during fast in-game choices.
        _tier_ord_bias = {"SS": 0, "S": 1, "A": 2, "B": 3, "C": 4, "D": 5}
        _condition_rules = {
            "金蛋": ("C", 12.0, "⚠️【4-2强延时0战力】仅 70+ 血稳锁血顺风局敢拿，残血极易未孵化速八！"),
            "武者之心，灭而后生": ("A", 8.0, "⚠️【需连输3场·看血量】连输 3 场才收满 5 费+散件，仅高血量(60+血)敢吃连败时拿！"),
            "后期专家": ("B", 8.0, "⚠️【延时经济】9 级才给 27 金，前面全程白板！仅高血连胜稳上 9 局可拿。"),
            "不侦察，不变阵": ("A", 6.0, "⚠️【锁棋盘】上场后不可出售/下场，仅 2-1 已天胡成套赌阵骨架时强！"),
            "冲进舞池": ("A", 4.0, "⚠️【限 6护卫/舞者/编舞铁男等前排主C】仅前 2 排吃双攻加成，后排C吃不到（19.2 国服 3%→2.5% 暂未实装）！"),
            "高塔": ("B", 4.0, "💡【端游过渡前排】白银假人+4秒5%真伤，端游后期快节奏易秒融，非缺前排不建议高优拿。"),
            "Drop": ("A", 2.0, "⚠️【12秒延迟爆发·吃前排】需硬前排拖满 12 秒才吃满回血+真伤，脆皮速攻阵慎拿！"),
            "Drop II": ("A", 2.0, "⚠️【12秒延迟爆发·吃前排】需硬前排拖满 12 秒才吃满回血+真伤，脆皮速攻阵慎拿！"),
            "男爵幻域": ("A", 2.0, "⚠️【8秒持久战·配硬前排】送1件随机坦装，8秒后每秒全队+4%双攻；配6护卫/爵士95/牛头阿萝拉/古典乐强！"),
            "飞升": ("A", 2.0, "⚠️【12秒持久战】前排能拖过 12 秒才吃满增伤，脆皮爆发阵慎拿！"),
            "棱彩巡演：离子火花": ("A", 6.0, "⚠️【端游19.2需2★签名！】签名格必须站 2★ 离子棋子才计数，前期尽早放低费 2★ 占位并稳开 7 离子撑满 10 回合！"),
            "离子火花棱彩巡回+": ("A", 6.0, "⚠️【端游19.2需2★签名！】签名格必须站 2★ 离子棋子才计数，前期尽早放低费 2★ 占位并稳开 7 离子撑满 10 回合！"),
            "棱彩巡演：五杀乐队": ("B", 6.0, "⚠️【高门槛任务】需稳开 7 五杀并冲 10 级完成任务，无五杀转或低血量慎拿！"),
            "声浪高涨，心跳合拍": ("S", 0.0, "⚠️【2-1 绝对别拿！】2-1 阶段几乎白板，务必等 3-2 / 4-2 凑出 5/7 离子火花后再拿！"),
            "非主流之冕": ("S", 0.0, "🔥【19.2 国服正向 Bug】国服目前直接发 2★ 奇亚娜（原应发 2 张 1★），拿到直接天胡冲非主流！"),
            "化痛苦为激情": ("S", 0.0, "💡【19.2 利息细节】备战阶段发钱，当回合吃不到这笔钱的利息，规划卡息别算差 1 块！"),
        }
        bias_hit = _condition_rules.get(aug.name) or _condition_rules.get(aug.name.rstrip("+").strip())
        if bias_hit:
            cap_tier, pen_score, warn_msg = bias_hit
            if _tier_ord_bias.get(tier, 3) < _tier_ord_bias[cap_tier]:
                tier = cap_tier
            score = max(36.0, score - pen_score)
            fit_note = f"{warn_msg} | {fit_note}" if fit_note else warn_msg

        desc_short = aug.description.replace("\n", " ")
        if len(desc_short) > 64:
            desc_short = desc_short[:64] + "…"

        return AugmentAnalysis(
            augment=aug,
            tier=tier,
            category=cat,
            summary=desc_short,
            current_comp_fit=fit_note,
            is_comp_bis=is_comp_bis,
            matching_comps=matched[:4],
            score=score,
            avg_placement=avg_p,
            top4_rate=top4,
            win_rate=win,
            samples=samples,
            stage_summary=stage_s,
            data_source=data_src,
        )

    def _find_base_equip_for_radiant(self, radiant: Equip) -> Optional[Equip]:
        clean_name = re.sub(r"^(?:光明版|棱彩版|光明|璀璨)", "", radiant.name).strip()
        for eq in self.ds.equips.values():
            if eq.item_type == "2" and eq.name == clean_name:
                return eq
        clean_api = re.sub(r"_?Radiant$", "", radiant.api_name, flags=re.I)
        if clean_api in self.ds.equips:
            return self.ds.equips[clean_api]
        return None

    def rate_special_item(
        self,
        eq: Equip,
        current_comp: Optional[TeamComp] = None,
    ) -> SpecialItemAnalysis:
        is_emblem = (eq.item_type == "5") or eq.is_emblem
        is_radiant = (not is_emblem) and ((eq.item_type == "3") or ("光明" in eq.name) or ("Radiant" in eq.api_name))
        kind = "纹章" if is_emblem else ("光明" if is_radiant else "神器")

        best_holders: List[Champion] = []
        holder_stats: Dict[str, str] = {}
        matching_comps: List[TeamComp] = []
        score = 60.0
        avg_p: Optional[float] = None
        top4: Optional[float] = None
        win: Optional[float] = None
        samples = 0
        data_src = "版本强度评估"

        # 1. Check 100% pure PC MetaTFT Master+ live stats for this Artifact / Radiant / Emblem!
        live = (
            self.live_stats.items_by_api.get(eq.api_name)
            or self.live_stats.items_by_name.get(eq.name)
        )
        if live is None and is_radiant:
            alt = eq.name.replace("光明版", "光明") if "光明版" in eq.name else eq.name.replace("光明", "光明版", 1)
            live = self.live_stats.items_by_name.get(alt)
        if live is None and is_emblem:
            alt_em = eq.name.replace("音乐", "")
            live = self.live_stats.items_by_name.get(alt_em)

        if is_emblem:
            tier = "A"
            score = 60.0
            note = eq.effect.replace("\n", " ")[:54] if eq.effect else "提供对应羁绊加成，可高开羁绊或凑九五羁绊数"
            if eq.trait_api_id:
                for comp in self.all_comps:
                    cnt = sum(
                        1 for m in comp.members
                        if m.champion_api in self.ds.champions
                        and eq.trait_api_id in self.ds.champions[m.champion_api].all_trait_ids
                    )
                    if cnt >= 2:
                        matching_comps.append(comp)
                    if len(matching_comps) >= 4:
                        break
        elif is_radiant:
            base = self._find_base_equip_for_radiant(eq)
            if base:
                hits = self._base_item_comp_hits.get(base.api_name, 0.0)
                score = 52.0 + min(38.0, hits * 1.4)
                holder_cnt = self._base_item_holders.get(base.api_name, Counter())
                for capi, _ in holder_cnt.most_common(6):
                    if capi in self.ds.champions:
                        best_holders.append(self.ds.champions[capi])
                matching_comps = self._base_item_to_comps.get(base.api_name, [])[:4]
                tier = "SS" if score >= 76 else ("S" if score >= 65 else ("A" if score >= 56 else "B"))
                note = f"「{base.name}」的超级光明升级版，适合刚需该装的核心弈子"
            else:
                tier = "A"
                note = "光明装备，基础属性与特效大幅强化"
        else:
            # Artifact (type == 6)
            prof = ARTIFACT_PROFILES.get(eq.api_name)
            if prof:
                tier, role, note = prof
                score = {"SS": 86.0, "S": 74.0, "A": 62.0, "B": 50.0}.get(tier, 60.0)
            else:
                tier, role, note = ("A", "bruiser", eq.effect[:45])
                score = 60.0

            # Archetype-based fallback holders
            scored_champs: List[Tuple[float, Champion]] = []
            for api, ch in self.ds.champions.items():
                tags = self._champ_item_archetypes.get(api, set())
                fit = 0.0
                if role in tags:
                    fit += 10.0
                elif role == "ap_dot" and "ap_caster" in tags:
                    fit += 6.0
                elif role == "as_carry" and "ad_carry" in tags:
                    fit += 6.0
                elif role in ("hp_tank", "cc_tank") and "tank" in tags:
                    fit += 6.0
                if fit > 0:
                    freq = sum(self._base_item_holders_for_champ(api).values())
                    scored_champs.append((fit + ch.cost * 1.6 + min(8.0, freq * 0.4), ch))
            scored_champs.sort(key=lambda x: x[0], reverse=True)
            best_holders = [ch for _, ch in scored_champs[:6]]

        # Override tier, score, and top holders with REAL PC Master+ Bayesian-adjusted MetaTFT data!
        if live is not None and live.samples >= 15:
            tier = live.tier
            avg_p = live.avg_placement
            top4 = live.top4_rate
            win = live.win_rate
            samples = live.samples
            data_src = "PC大师+实时数据"
            tier_base = {"SS": 92.0, "S": 80.0, "A": 68.0, "B": 56.0, "C": 44.0}.get(tier, 60.0)
            score = tier_base + (4.45 - live.bayes_avg) * 16.0
            if not is_emblem and not is_radiant and live.samples < 300:
                note = f"【小众特化·PC大师+仅{live.samples}场，仅特定前排/体系适用】" + note

            live_champs: List[Champion] = []
            seen_apis: Set[str] = set()
            for hu in live.top_units:
                ch = (
                    self.ds.champions.get(hu.unit_api)
                    if getattr(hu, "unit_api", "")
                    else None
                ) or self._find_champion_by_cn(hu.unit_name)
                if ch and ch.api_name not in seen_apis:
                    live_champs.append(ch)
                    seen_apis.add(ch.api_name)
                    d_txt = f" · Δ{hu.delta:+.2f}" if getattr(hu, "delta", None) is not None else ""
                    if hu.top4_rate and hu.top4_rate > 0:
                        holder_stats[ch.api_name] = f"带此装均排 {hu.avg_placement:.2f}{d_txt} · 前四 {hu.top4_rate:.0f}%（{hu.samples:,}场 PC）"
                    else:
                        holder_stats[ch.api_name] = f"PC实测持装均排 {hu.avg_placement:.2f}{d_txt}（{hu.samples:,}场）"
            # Pad with fallback holders if fewer than 5 live units
            for ch in best_holders:
                if ch.api_name not in seen_apis:
                    live_champs.append(ch)
                    seen_apis.add(ch.api_name)
                if len(live_champs) >= 6:
                    break
            if live_champs:
                best_holders = live_champs

        if not matching_comps and best_holders:
            top_apis = {c.api_name for c in best_holders[:5]}
            for comp in self.all_comps:
                if any(m.champion_api in top_apis and (m.is_carry or m.items) for m in comp.members):
                    matching_comps.append(comp)
                if len(matching_comps) >= 4:
                    break

        # Highlight best holders IN THE USER'S CURRENT COMP
        cur_holders: List[Champion] = []
        if current_comp:
            best_set = {c.api_name for c in best_holders[:6]}
            for m in current_comp.members:
                ch = self.ds.champions.get(m.champion_api)
                if not ch:
                    continue
                if m.champion_api in best_set:
                    cur_holders.append(ch)
            if not cur_holders and not is_radiant:
                role = ARTIFACT_PROFILES.get(eq.api_name, ("A", "bruiser", ""))[1]
                for m in current_comp.members:
                    ch = self.ds.champions.get(m.champion_api)
                    if ch and role in self._champ_item_archetypes.get(ch.api_name, set()):
                        cur_holders.append(ch)
            cur_holders = cur_holders[:3]

        return SpecialItemAnalysis(
            equip=eq,
            kind=kind,
            tier=tier,
            note=note,
            best_holders=best_holders[:5],
            current_comp_holders=cur_holders,
            matching_comps=matching_comps[:4],
            score=score,
            avg_placement=avg_p,
            top4_rate=top4,
            win_rate=win,
            samples=samples,
            holder_stats=holder_stats,
            data_source=data_src,
        )

    def recommend_comps(
        self,
        augments: Sequence[AugmentAnalysis],
        items: Sequence[SpecialItemAnalysis],
        traits: Sequence[Trait],
        champions: Sequence[Champion],
        inspected_champion: Optional[Champion] = None,
        detected_encounter: str = "",
    ) -> List[CompRecommendation]:
        """Rank all loaded S19 comps based on screen-detected traits, champions, augments, items, encounter & inspected unit.

        Uses real live meta strength (Hot vs Niche + live avg_rank) plus semantic augment synergy
        (granted Shimmerscale/Ornn artifacts -> live top holders, trait emblems, reroll vs Fast-8/9 econ,
        AD/AP combat profile), weighted by each offered augment's live tier so C/D traps never hijack SS/S offers!
        """
        from data.live_stats import classify_comp_bucket

        trait_ids = {t.api_name for t in traits}
        trait_names = {t.api_name: t.name for t in traits}
        champ_apis = {c.api_name for c in champions}
        champ_names = {c.api_name: c.display_name for c in champions}
        inspected_api = inspected_champion.api_name if inspected_champion else ""
        inspected_tids = set(inspected_champion.all_trait_ids) if inspected_champion else set()

        aug_by_id: Dict[str, AugmentAnalysis] = {}
        aug_by_base_name: Dict[str, AugmentAnalysis] = {}
        for a in augments:
            aug_by_id[a.augment.api_name] = a
            if a.augment.hex_id:
                aug_by_id[a.augment.hex_id] = a
            base_nm = a.augment.name.rstrip("+").strip()
            if base_nm:
                aug_by_base_name[base_nm] = a

        # Quality weight per offered augment: SS/S offers drive direction; C/D traps never hijack recommendations!
        def _aug_quality_weight(aa: AugmentAnalysis) -> float:
            if aa.avg_placement is not None and (aa.samples or 0) >= 30:
                if aa.avg_placement <= 3.75:
                    return 1.45
                if aa.avg_placement <= 4.18:
                    return 1.20
                if aa.avg_placement <= 4.40:
                    return 1.00
                if aa.avg_placement <= 4.58:
                    return 0.72
                return 0.15
            return {"SS": 1.40, "S": 1.18, "A": 1.00, "B": 0.75, "C": 0.25, "D": 0.12}.get(aa.tier, 0.85)

        # Build live artifact-holder index from BOTH anvil items AND artifact-granting augments (e.g. 金鳞精萃 / 闪若金鳞!)
        item_holder_apis: Dict[str, List[str]] = {}
        detected_item_names: Set[str] = set()
        for it in items:
            detected_item_names.add(it.equip.name)
            for h in it.best_holders:
                item_holder_apis.setdefault(h.api_name, []).append(it.equip.name)

        # Semantic augment signals extracted across ALL offered augments (covers all 344 S19 augments!)
        all_trait_names = {tr.name for tr in self.ds.traits.values() if tr.name and len(tr.name) >= 2}
        shimmer_art_pool = ("投机者之刃", "大亨之铠", "金币收集者", "御金师之杖")
        granted_art_holders: Dict[str, List[Tuple[str, str, float, int]]] = {}  # champ_api -> [(art_name, aug_name, weight, max_slots)]
        granted_craft_items: Dict[str, Tuple[str, float]] = {}  # craft_item_name -> (aug_name, weight), e.g. 圣盾使的誓约 <- 承诺之护
        aug_trait_signals: Dict[str, Tuple[str, float]] = {}  # trait_name -> (aug_name, weight)
        best_reroll_sig: Tuple[float, str] = (0.0, "")
        best_econ_sig: Tuple[float, str] = (0.0, "")
        best_ad_sig: Tuple[float, str] = (0.0, "")
        best_ap_sig: Tuple[float, str] = (0.0, "")
        best_art_forge_sig: Tuple[float, str] = (0.0, "")
        best_melee_sig: Tuple[float, str] = (0.0, "")
        best_stall_sig: Tuple[float, str] = (0.0, "")
        aug_trait_is_emblem: Dict[str, bool] = {}

        reroll_kws = ("刷新", "D牌", "门票", "街区", "复制器", "福袋", "双排", "不侦察", "1费", "2费", "3星", "三星")
        econ_kws = ("经验", "升级", "金币", "利息", "贷款", "人口", "连胜", "金鳞", "金蛋", "赌约", "资本利得", "财宝", "战利品")
        ad_kws = ("大剑", "反曲之弓", "攻速", "攻击力", "物理", "暴击")
        ap_kws = ("大棒", "法杖", "法力", "女神之泪", "法术强度", "技能暴击", "珠光莲花")
        _melee_only_augs = ("冲进舞池",)
        _stall_only_augs = ("男爵幻域", "Drop", "Drop II", "飞升", "部分飞升")

        for aa in augments:
            w = _aug_quality_weight(aa)
            anm = aa.augment.name
            desc = aa.augment.description or ""
            full_txt = f"{anm} {desc}"

            # 1) Artifact & Craftable-Item Upgrade augments (e.g. 金鳞精萃 -> 投机者+大亨; 承诺之护 -> 圣盾使的誓约; 炽天使之拥 -> 大天使之杖!)
            granted_arts: List[str] = []
            is_tank_item_aug = False
            max_art_slots = 1
            if any(k in anm for k in ("闪若金鳞", "金鳞精萃")) or "生成金币的神器" in desc:
                if "投机者之刃" in desc or "大亨之铠" in desc:
                    for art_nm in shimmer_art_pool:
                        if art_nm in desc:
                            granted_arts.append(art_nm)
                    max_art_slots = min(2, len(granted_arts))
                else:
                    granted_arts.extend(shimmer_art_pool)
                    max_art_slots = 1
            else:
                for b_nm in re.findall(r"【([^】]+)】", desc):
                    if not self.live_stats or b_nm not in self.live_stats.items_by_name:
                        continue
                    cat = self.live_stats.items_by_name[b_nm].category
                    if cat == "artifact":
                        granted_arts.append(b_nm)
                    elif cat == "combined" and any(k in desc for k in ("为其携带者", "额外提供", "额外获得")):
                        granted_craft_items[b_nm] = (anm, w)
                        if b_nm in ("圣盾使的誓约", "坚定之心", "石像鬼石板甲", "狂徒铠甲", "日炎斗篷", "振奋盔甲"):
                            is_tank_item_aug = True
            if granted_arts and self.live_stats and w >= 0.50:
                for art_nm in dict.fromkeys(granted_arts):
                    ist = self.live_stats.items_by_name.get(art_nm)
                    if not ist:
                        continue
                    for hu in ist.top_units[:5]:
                        if hu.samples >= 120 and hu.avg_placement <= 4.25 and (hu.delta is None or hu.delta <= -0.10):
                            ch = (self.ds.champions.get(hu.unit_api) if getattr(hu, "unit_api", "") else None) or self._find_champion_by_cn(hu.unit_name)
                            if ch:
                                granted_art_holders.setdefault(ch.api_name, []).append((art_nm, anm, w, max_art_slots))

            # 2) Trait / Emblem augment signals (only non-trap augments!)
            if w >= 0.50:
                is_emb_aug = any(k in anm for k in ("之冕", "之环", "之徽", "之魂", "纹章")) or "纹章" in desc
                b_tr = {m.group(1) for m in re.finditer(r"【([^】]+)】", desc) if m.group(1) in all_trait_names}
                for tn in all_trait_names:
                    if tn in anm:
                        b_tr.add(tn)
                for tn in b_tr:
                    prev = aug_trait_signals.get(tn)
                    if not prev or w > prev[1]:
                        aug_trait_signals[tn] = (anm, w)
                        aug_trait_is_emblem[tn] = is_emb_aug

            # 3) Archetype signals (Reroll / Econ Fast-8-9 / Melee-Frontline / Stall / AD / AP / Artifact Forge)
            if w >= 0.50:
                is_melee_aug = anm in _melee_only_augs or "前2排" in desc
                is_stall_aug = anm in _stall_only_augs
                if is_melee_aug and w > best_melee_sig[0]:
                    best_melee_sig = (w, anm)
                if is_stall_aug and w > best_stall_sig[0]:
                    best_stall_sig = (w, anm)
                if any(k in full_txt for k in reroll_kws) and w > best_reroll_sig[0]:
                    best_reroll_sig = (w, anm)
                if any(k in full_txt for k in econ_kws) and w > best_econ_sig[0]:
                    best_econ_sig = (w, anm)
                if not is_melee_aug and not is_stall_aug and any(k in full_txt for k in ad_kws) and w > best_ad_sig[0]:
                    best_ad_sig = (w, anm)
                if not is_tank_item_aug and not is_melee_aug and not is_stall_aug and any(k in full_txt for k in ap_kws) and w > best_ap_sig[0]:
                    best_ap_sig = (w, anm)
                if any(k in full_txt for k in ("神器锻造器", "便携锻炉", "活体锻炉", "随机神器")) and w > best_art_forge_sig[0]:
                    best_art_forge_sig = (w, anm)

        tier_bonus = {"SS": 22.0, "S": 16.0, "A": 10.0, "B": 1.0, "C": -6.0, "D": -16.0}
        recs: List[CompRecommendation] = []

        for comp in self.all_comps:
            cname = comp.name or ""
            is_hero_aug = "强化专属" in cname
            is_trait_excl = "[需专属]" in cname
            is_emblem_gated = any(tag in cname for tag in ("[需五杀转]", "[KDA转上限]"))
            is_artifact_gated = "[需神器" in cname
            bucket = classify_comp_bucket(comp)

            score = tier_bonus.get(comp.tier, 0.0)
            if comp.avg_rank is not None:
                raw_avg_bonus = (4.50 - comp.avg_rank) * 18.0
                # Never let ultra-rare niche survivorship-bias avg_rank (e.g. Lv10 Sona 3.37 at 0.9% pick) beat Hot meta kings!
                if bucket == "niche":
                    raw_avg_bonus = min(0.0, raw_avg_bonus)
                score += max(-12.0, min(14.0, raw_avg_bonus))
            reasons: List[str] = []
            sig_unlocked = False

            # Precompute comp profile (traits, carries, damage profile, reroll vs fast8/9)
            comp_apis = {m.champion_api for m in comp.members if m.champion_api in self.ds.champions}
            comp_trait_by_name: Counter = Counter()
            carry_apis: Set[str] = set()
            is_reroll = False
            max_carry_cost = 0
            carry_item_names = ""
            for m in comp.members:
                ch = self.ds.champions.get(m.champion_api)
                if not ch:
                    continue
                for tn in ch.all_traits:
                    comp_trait_by_name[tn] += 1
                if m.is_carry or m.items:
                    carry_apis.add(m.champion_api)
                    max_carry_cost = max(max_carry_cost, ch.cost)
                    for e in m.items[:3]:
                        if e in self.ds.equips:
                            carry_item_names += " " + self.ds.equips[e].name
                if m.is_three_star and ch.cost <= 3:
                    is_reroll = True
            is_fast89 = (not is_reroll) and (max_carry_cost >= 4 or len(comp_apis) >= 9)
            is_ap_comp = sum(1 for k in ("珠光", "虚空", "莫雷洛", "蓝霸符", "灭世者", "纳什", "大天使") if k in carry_item_names) >= 2
            is_ad_comp = sum(1 for k in ("无尽", "轻语", "海妖", "鬼索", "饮血", "泰坦", "斯特拉克", "死亡之刃") if k in carry_item_names) >= 2
            melee_carries = sum(
                1 for capi in carry_apis
                if capi in self.ds.champions and _parse_int(self.ds.champions[capi].attack_range, 1) <= 2
            )
            is_melee_carry_comp = (
                comp_trait_by_name.get("护卫", 0) >= 6
                or comp_trait_by_name.get("舞者", 0) >= 4
                or (carry_apis and melee_carries >= max(1, len(carry_apis) - 1) and "牛头" not in cname and "阿萝拉" not in cname)
            )
            is_stall_frontline_comp = (
                comp_trait_by_name.get("护卫", 0) >= 4
                or comp_trait_by_name.get("主宰", 0) >= 4
                or comp_trait_by_name.get("古典乐", 0) >= 4
                or comp_trait_by_name.get("爵士乐", 0) >= 3
                or ("阿利斯塔" in {self.ds.champions[a].display_name for a in comp_apis})
            )

            # 0. Inspected core champion (e.g. right-clicked 顶流明星 5-cost Zeri on bench!) -> top priority!
            if inspected_api:
                if inspected_api in comp_apis:
                    score += 48.0
                    reasons.append(f"🌟 锁定核心:{inspected_champion.display_name}")
                    sig_unlocked = True
                elif inspected_tids:
                    shared_cnt = sum(
                        1 for m in comp.members
                        if self.ds.champions.get(m.champion_api)
                        and (set(self.ds.champions[m.champion_api].all_trait_ids) & inspected_tids)
                    )
                    if shared_cnt >= 2:
                        score += 20.0 + shared_cnt * 3.0
                        reasons.append(f"适配核心:{inspected_champion.display_name}羁绊")

            # 1. Augment match (strict gating for Hero/Trait-exclusive + semantic synergy for ALL 344 augments!)
            matched_recomm_augs: List[AugmentAnalysis] = []
            for x in comp.augments_recomm:
                aa = aug_by_id.get(x)
                if aa is None and x in self.ds.augments:
                    aa = aug_by_base_name.get(self.ds.augments[x].name.rstrip("+").strip())
                if aa is not None and aa not in matched_recomm_augs:
                    matched_recomm_augs.append(aa)

            if is_hero_aug:
                sig_id = comp.augments_recomm[0] if comp.augments_recomm else ""
                sig_aa = aug_by_id.get(sig_id)
                if not sig_aa:
                    continue
                score += 68.0
                reasons.append(f"🔥专属海克斯:{sig_aa.augment.name}")
                sig_unlocked = True
            elif is_trait_excl:
                # Require actual signature augment (slot 0, or Spark prismatic/night-sky exclusives) — never trigger on generic slot 2!
                sig_pool = [
                    x for idx_s, x in enumerate(comp.augments_recomm[:3])
                    if idx_s == 0 or (x in self.ds.augments and any(k in self.ds.augments[x].name for k in ("夜空", "棱彩巡演", "棱彩巡回")))
                ]
                sig_hits = [aug_by_id[x] for x in sig_pool if x in aug_by_id]
                if not sig_hits:
                    continue
                score += 62.0
                reasons.append(f"✨专属强化:{'/'.join(dict.fromkeys(h.augment.name for h in sig_hits))}")
                sig_unlocked = True
            else:
                counted_aug_names: Set[str] = set()
                # 1a-0. Craftable-Item Upgrade Augment match (e.g. 承诺之护 -> 阿利斯塔/俄洛伊 圣盾使的誓约; 炽天使之拥 -> 狗头/璐璐 大天使!)
                if granted_craft_items:
                    for craft_nm, (aug_nm, w) in granted_craft_items.items():
                        if w < 0.50:
                            continue
                        best_u = ""
                        best_sc = 0.0
                        for m in comp.members:
                            ch = self.ds.champions.get(m.champion_api)
                            if not ch:
                                continue
                            in_bis = any(e in self.ds.equips and self.ds.equips[e].name == craft_nm for e in m.items[:3])
                            u_pr = 0.0
                            if self.live_stats:
                                ust = self.live_stats.unit_items.get(ch.display_name, {}).get(craft_nm)
                                if ust:
                                    u_pr = ust.play_rate
                            if in_bis or u_pr >= 0.45:
                                sc_u = (28.0 if in_bis else 18.0) + min(14.0, u_pr * 18.0)
                                if sc_u > best_sc:
                                    best_sc = sc_u
                                    best_u = ch.display_name
                        if best_u:
                            score += best_sc * w
                            short_it = "冰甲" if craft_nm == "圣盾使的誓约" else craft_nm[:3]
                            reasons.append(f"🛡️{short_it}天配:{best_u}({aug_nm})")
                            counted_aug_names.add(aug_nm.rstrip("+").strip())
                            if is_artifact_gated and craft_nm == "大天使之杖":
                                sig_unlocked = True
                            break
                # 1a. Granted-artifact live top-holder match (e.g. 金鳞精萃 -> 凯尔投机者 + 约里克大亨!)
                if granted_art_holders:
                    art_matches: List[Tuple[str, str, str, float, int]] = []
                    seen_art_pair: Set[str] = set()
                    seen_unit_pair: Set[str] = set()
                    for m in comp.members:
                        if m.champion_api not in granted_art_holders:
                            continue
                        ch = self.ds.champions[m.champion_api]
                        for art_nm, aug_nm, w, max_slots in granted_art_holders[m.champion_api]:
                            if art_nm in seen_art_pair or ch.display_name in seen_unit_pair:
                                continue
                            if m.champion_api in carry_apis or ch.cost >= 4 or m.is_three_star:
                                seen_art_pair.add(art_nm)
                                seen_unit_pair.add(ch.display_name)
                                art_matches.append((ch.display_name, art_nm, aug_nm, w, max_slots))
                    if art_matches:
                        w_max = max(x[3] for x in art_matches)
                        eff_slots = min(max(x[4] for x in art_matches), len(art_matches))
                        score += (20.0 + eff_slots * 12.0) * w_max
                        _art_short = {"投机者之刃": "投机者", "大亨之铠": "大亨铠", "金币收集者": "收集者", "御金师之杖": "御金杖"}
                        pair_txt = "+".join(f"{u}({_art_short.get(art, art[:3])})" for u, art, _, _, _ in art_matches[:eff_slots])
                        reasons.append(f"💰神器天配:{pair_txt}")
                        for _, _, aug_nm, _, _ in art_matches:
                            counted_aug_names.add(aug_nm.rstrip("+").strip())

                # 1b. Trait-specific / Emblem augment match (Emblems also unlock >=2-unit Hot cores like 非主流·阿萝拉&梅尔!)
                for tn, (aug_nm, w) in aug_trait_signals.items():
                    t_cnt = comp_trait_by_name.get(tn, 0)
                    is_emb_s = aug_trait_is_emblem.get(tn, False)
                    if t_cnt >= 3 or (is_emb_s and t_cnt >= 2 and bucket == "hot"):
                        score += (24.0 if t_cnt >= 3 else 17.0) * w
                        reasons.append(f"✨羁绊符文:{aug_nm}")
                        counted_aug_names.add(aug_nm.rstrip("+").strip())
                        if is_emblem_gated and ((tn == "五杀乐队" and "[需五杀转]" in cname) or (tn == "K/DA" and "[KDA转上限]" in cname)):
                            sig_unlocked = True
                            score += 28.0 * w
                            reasons.append(f"🔥转职解锁上限:{aug_nm}")
                        break

                # 1c. Exact recommended-augment bonus (never double-count augments already scored by 1a/1b!)
                if matched_recomm_augs:
                    good_hits = [
                        aa for aa in matched_recomm_augs
                        if _aug_quality_weight(aa) >= 0.50 and aa.augment.name.rstrip("+").strip() not in counted_aug_names
                    ]
                    if good_hits:
                        score += sum(12.0 * _aug_quality_weight(aa) for aa in good_hits[:2])
                        reasons.append("优先符文:" + "/".join(dict.fromkeys(aa.augment.name for aa in good_hits[:2])))

                # 1d. Semantic archetype fit (Melee-Frontline / Stall / Reroll / Fast-8-9 Econ / AD / AP / Artifact Forge)
                if best_melee_sig[0] >= 0.60 and is_melee_carry_comp:
                    score += 18.0 * best_melee_sig[0]
                    reasons.append(f"⚔️前排主C绝配:{best_melee_sig[1]}")
                if best_stall_sig[0] >= 0.70 and is_stall_frontline_comp:
                    score += 11.0 * best_stall_sig[0]
                    if not any("符文" in r or "契合" in r for r in reasons):
                        reasons.append(f"🛡️硬前排持久战:{best_stall_sig[1]}")
                if best_reroll_sig[0] >= 0.70 and is_reroll:
                    score += 13.0 * best_reroll_sig[0]
                    if not any("符文" in r for r in reasons):
                        reasons.append(f"🎲赌阵契合:{best_reroll_sig[1]}")
                if best_econ_sig[0] >= 0.70 and is_fast89:
                    score += 12.0 * best_econ_sig[0]
                    if not any("符文" in r or "神器天配" in r for r in reasons):
                        reasons.append(f"💰运营契合:{best_econ_sig[1]}")
                if best_ap_sig[0] >= 0.70 and is_ap_comp:
                    score += 9.0 * best_ap_sig[0]
                    if not any("符文" in r or "契合" in r for r in reasons):
                        reasons.append(f"法系契合:{best_ap_sig[1]}")
                elif best_ad_sig[0] >= 0.70 and is_ad_comp:
                    score += 9.0 * best_ad_sig[0]
                    if not any("符文" in r or "契合" in r for r in reasons):
                        reasons.append(f"物理契合:{best_ad_sig[1]}")
                if best_art_forge_sig[0] >= 0.70 and is_artifact_gated:
                    score += 16.0
                    reasons.append(f"⚒️锻炉可冲:{best_art_forge_sig[1]}")
                    sig_unlocked = True

            # 2. Trait synergy match (reward BOTH breadth of distinct active traits AND depth!)
            if trait_ids:
                comp_trait_counts: Counter = Counter()
                for m in comp.members:
                    ch = self.ds.champions.get(m.champion_api)
                    if ch:
                        for tid in ch.all_trait_ids:
                            if tid in trait_ids:
                                comp_trait_counts[tid] += 1
                if comp_trait_counts:
                    matched_t = []
                    distinct_active = sum(1 for _, c in comp_trait_counts.items() if c >= 2)
                    enc_mult = 1.35 if detected_encounter == "三纹章魔像" else 1.0
                    score += distinct_active * 12.0 * enc_mult
                    for tid, cnt in comp_trait_counts.most_common(4):
                        score += min(cnt, 5) * 4.0 * enc_mult
                        matched_t.append(f"{trait_names[tid]}({cnt})")
                    reasons.append("羁绊:" + "+".join(matched_t[:3]))

            # 2b. Opening Encounter special strategy boost (e.g. 三纹章魔像 -> Jazz95 Smeech + vertical emblem spikes!)
            if detected_encounter == "三纹章魔像":
                if "DA_Smeech19" in comp_apis and comp.tier in ("SS", "S", "A") and "[慎玩陷阱]" not in cname:
                    score += 22.0
                    reasons.append("🎲三纹章极易9羁绊解史密奇")
                elif any(k in cname for k in ("五杀乐队", "7五杀", "15星K/DA", "离子火花·金克丝&格温", "6护卫·贾克斯", "5非主流")):
                    score += 12.0
                    reasons.append("🎲三纹章高羁绊质变")

            # 3. Champion match (shop / board champions!)
            if champ_apis:
                hit_c = []
                for m in comp.members:
                    if m.champion_api in champ_apis:
                        ch = self.ds.champions.get(m.champion_api)
                        w = 10.0 if (m.is_carry or m.is_three_star) else 4.5
                        if ch and ch.cost >= 4:
                            w += 5.0
                        score += w
                        hit_c.append(champ_names[m.champion_api])
                if hit_c:
                    reasons.append("来牌:" + "/".join(hit_c[:3]))

            # 4. Special item (Artifact / Radiant / Emblem Anvil) holder & gated-comp unlock match
            if item_holder_apis or detected_item_names:
                hit_it = []
                for m in comp.members:
                    if m.champion_api in item_holder_apis and (m.is_carry or m.items):
                        score += 18.0
                        hit_it.append(f"{self.ds.champions[m.champion_api].display_name}配{item_holder_apis[m.champion_api][0]}")
                if hit_it:
                    reasons.append("装备:" + hit_it[0])
                if is_artifact_gated and "狗头" in cname:
                    dog_arts = [k for k in ("探索者的护臂", "飞升护符", "光明版大天使之杖") if k in detected_item_names]
                    if dog_arts:
                        sig_unlocked = True
                        score += 36.0
                        reasons.append(f"🛡️神器解锁战神狗头:{dog_arts[0]}")
                if is_emblem_gated:
                    if "[需五杀转]" in cname and any("五杀" in x and "纹章" in x for x in detected_item_names):
                        sig_unlocked = True
                        score += 38.0
                        reasons.append("🔥纹章解锁7五杀铁男")
                    elif "[KDA转上限]" in cname and any("K/DA" in x and "纹章" in x for x in detected_item_names):
                        sig_unlocked = True
                        score += 38.0
                        reasons.append("🔥纹章解锁15星K/DA")

            if reasons:
                if comp.source == "表格导入":
                    score += 3.0
                # Keep niche / gated / trap comps strictly below Hot meta kings unless truly unlocked!
                if bucket == "niche" and not sig_unlocked:
                    score -= 22.0
                if (is_emblem_gated or is_artifact_gated) and not sig_unlocked:
                    score -= 14.0
                if "[慎玩陷阱]" in cname or "[版本陷阱]" in cname:
                    score -= 36.0
                recs.append(CompRecommendation(comp=comp, score=score, reasons=reasons))

        recs.sort(key=lambda r: r.score, reverse=True)
        return recs[:25]


def _clean_ocr_text(s: str, keep_plus: bool = False) -> str:
    txt = str(s or "").strip()
    # Normalize Unicode Roman numerals so 珠光莲花Ⅱ / Drop Ⅱ match cleanly
    txt = (
        txt.replace("Ⅲ", "iii").replace("ⅲ", "iii")
        .replace("Ⅱ", "ii").replace("ⅱ", "ii")
        .replace("Ⅰ", "i").replace("ⅰ", "i")
    )
    # Normalize whitespace-separated ASCII Roman slips BEFORE stripping spaces (e.g. "Drop 11" / "Drop ll" / "Drop 2" -> "Drop ii")
    txt = re.sub(r"(?<=[A-Za-z])\s+(?:111|lll|3)$", "iii", txt)
    txt = re.sub(r"(?<=[A-Za-z])\s+(?:11|ll|2)$", "ii", txt)
    txt = re.sub(r"(?<=[A-Za-z])\s+(?:1|l|丨)$", "i", txt)
    if keep_plus:
        txt = re.sub(r"[\s·•【】\[\]()（）:：\-—_/\\|,.，。!！?？]+", "", txt).lower()
    else:
        txt = re.sub(r"[\s·•【】\[\]()（）:：\-—_+/\\|,.，。!！?？]+", "", txt).lower()
    # Normalize common RapidOCR slips on trailing Roman numerals after CJK (e.g. 珠光莲花11 -> 珠光莲花ii, 珠光莲花1 -> 珠光莲花i)
    txt = re.sub(r"(?<=[\u4e00-\u9fff])(?:111|lll)$", "iii", txt)
    txt = re.sub(r"(?<=[\u4e00-\u9fff])(?:11|ll|2)$", "ii", txt)
    txt = re.sub(r"(?<=[\u4e00-\u9fff])(?:1|l|丨)$", "i", txt)
    return txt


def _is_cjk(s: str) -> bool:
    return any("\u4e00" <= ch <= "\u9fff" for ch in s)


def _roman_suffix(s: str) -> str:
    # Match Roman tier suffixes after CJK or space-stripped English/ASCII words (e.g. 珠光莲花ii, dropii, jeweledlotusii)
    m = re.search(r"(?<=[\u4e00-\u9fff])(iii|ii|i)$", s)
    if m:
        return m.group(1)
    m2 = re.search(r"(?<=[a-z])(iii|ii)$", s)
    if m2:
        return m2.group(1)
    return ""


def _strip_radiant_prefix(s: str) -> str:
    return re.sub(r"^(?:光明版|棱彩版|光明|璀璨|radiant)", "", s)


def _looks_like_description_sentence(raw_text: str) -> bool:
    """Reject multi-clause augment/item description prose before fuzzy matching (exact matches run first!)."""
    s = str(raw_text or "").strip()
    if any(p in s for p in ("。", "战斗开始", "每回合", "立刻获得", "获得1个", "在此之后", "当你", "你的弈子", "友军")):
        return True
    if _is_cjk(s):
        return len(s) >= 18
    return len(s) >= 34


def _fuzzy_match_score(ocr_clean: str, target_clean: str) -> float:
    """Return match confidence in [0.0, 1.0] (0.0 = no match), with strict Roman/digit/prefix guards."""
    if not ocr_clean or not target_clean:
        return 0.0
    if ocr_clean == target_clean:
        return 1.0

    # Never let different Roman tiers cross-match (e.g. 珠光莲花i != 珠光莲花ii, drop != dropii)
    o_rom = _roman_suffix(ocr_clean)
    t_rom = _roman_suffix(target_clean)
    if o_rom != t_rom and (o_rom or t_rom):
        # Allow bare CJK without Roman suffix ONLY to match tier I (e.g. OCR missed trailing 'I' on 珠光莲花 I)
        if not (o_rom == "" and t_rom == "i" and ocr_clean == target_clean[:-1]):
            return 0.0

    # Never let different embedded digits cross-match (e.g. 获得21金币 != 获得28金币, 等级2 != 等级3)
    o_nums = re.findall(r"\d+", ocr_clean)
    t_nums = re.findall(r"\d+", target_clean)
    if (o_nums or t_nums) and o_nums != t_nums:
        return 0.0

    # Strip shared Radiant prefix ("光明版"/"棱彩版") before fuzzy comparison so Radiant items never collide on prefix!
    o_core = _strip_radiant_prefix(ocr_clean)
    t_core = _strip_radiant_prefix(target_clean)
    if (o_core != ocr_clean) != (t_core != target_clean):
        # One has Radiant prefix and the other does not -> never cross-match
        return 0.0
    if o_core and t_core:
        ocr_cmp, tgt_cmp = o_core, t_core
    else:
        ocr_cmp, tgt_cmp = ocr_clean, target_clean

    if ocr_cmp == tgt_cmp:
        return 0.99

    n_t = len(tgt_cmp)
    n_o = len(ocr_cmp)

    # Substring match ONLY when length difference is small (blocks short names matching inside long descriptions!)
    if tgt_cmp in ocr_cmp and n_t >= 2 and (n_o - n_t) <= 3:
        return 0.92 - (n_o - n_t) * 0.03

    if _is_cjk(tgt_cmp):
        tc = Counter(tgt_cmp)
        oc = Counter(ocr_cmp)
        common = sum((tc & oc).values())
        # Strict 1-char OCR slip tolerance for >= 4 char Chinese names (e.g. 黄昏圣质 -> 黄昏圣盾)
        if n_t >= 4 and abs(n_o - n_t) <= 1 and common >= n_t - 1:
            # Guard 4-char template pairs where the single differing char is the ONLY distinguishing keyword
            # (e.g. 杖之工匠 vs 剑之工匠 vs 带之工匠, 红霸符 vs 蓝霸符 -> exact match already handled above;
            #  fuzzy still returns lower score 0.80 so any exact match always wins!)
            return 0.80 + (common / max(n_t, n_o)) * 0.08
        # 1-2 char OCR slip on >= 5 char Chinese names with matching first-2 AND last-1 chars (AFTER Radiant prefix strip!)
        if n_t >= 5 and n_o >= 4 and abs(n_o - n_t) <= 2:
            if ocr_cmp[:2] == tgt_cmp[:2] and ocr_cmp[-1] == tgt_cmp[-1] and common >= n_t - 2:
                return 0.76 + (common / max(n_t, n_o)) * 0.08
        if n_t >= 4 and n_o >= n_t - 1 and abs(n_o - n_t) <= 2:
            ratio = common / max(n_t, n_o)
            if ratio >= 0.82:
                return 0.72 + ratio * 0.08
        return 0.0

    # English / ASCII: strict sequence similarity
    if n_t >= 5 and abs(n_o - n_t) <= 3:
        from difflib import SequenceMatcher
        ratio = SequenceMatcher(None, ocr_cmp, tgt_cmp).ratio()
        if ratio >= 0.86:
            return ratio * 0.90
    return 0.0


def _fuzzy_match_name(ocr_clean: str, target_clean: str) -> bool:
    return _fuzzy_match_score(ocr_clean, target_clean) >= 0.75


# Wide, safe normalized screen bands for Augment (mid) & Anvil (bottom) detection across 720p..4K
AUG_STRIP_NORM: Tuple[float, float, float, float] = (0.12, 0.30, 0.88, 0.60)
ANVIL_STRIP_NORM: Tuple[float, float, float, float] = (0.16, 0.78, 0.84, 0.98)
_FAST_MAX_SIDE = 960


class ScreenOCRAnalyzer:
    """Fast, rock-solid offline RapidOCR engine for Augment/Anvil auto-detection & Ctrl+5 analysis."""

    def __init__(self) -> None:
        import threading
        self._ocr = None
        self._init_error: str = ""
        self._ocr_lock = threading.Lock()
        self._tables_ds_key: Tuple[int, int] = (0, 0)
        self._aug_exact: Dict[str, Augment] = {}
        self._aug_pairs: List[Tuple[Augment, str]] = []
        self._aug_variants_by_name: Dict[str, List[Augment]] = {}
        self._eq_exact: Dict[str, Equip] = {}
        self._eq_pairs: List[Tuple[Equip, str]] = []
        self._trait_pairs: List[Tuple[Trait, str]] = []
        self._champ_pairs: List[Tuple[Champion, str]] = []

    def _ensure_ocr(self):
        if self._ocr is not None or self._init_error:
            return self._ocr
        with self._ocr_lock:
            if self._ocr is not None or self._init_error:
                return self._ocr
            try:
                from rapidocr_onnxruntime import RapidOCR
                # det_limit_type="max" avoids RapidOCR's default min=736 12x upscaling trap while
                # keeping full true aspect ratio & crisp detection across 720p / 1080p / 2K / 4K!
                self._ocr = RapidOCR(
                    use_angle_cls=False,
                    det_limit_type="max",
                    det_limit_side_len=_FAST_MAX_SIDE,
                    intra_op_num_threads=4,
                    inter_op_num_threads=1,
                )
            except Exception as exc:
                self._init_error = f"OCR 初始化失败：{exc}"
        return self._ocr

    def warmup(self) -> None:
        """Background startup warmup so the very first Augment/Anvil pops up immediately."""
        ocr = self._ensure_ocr()
        if ocr is None:
            return
        try:
            dummy = np.zeros((224, 960, 3), dtype=np.uint8)
            with self._ocr_lock:
                ocr(dummy, use_cls=False)
        except Exception:
            pass

    def _ensure_match_tables(self, ds: SeasonDataset) -> None:
        ds_key = (id(ds), len(ds.augments))
        if self._tables_ds_key == ds_key and self._aug_pairs:
            return
        # Sort base (non-Plus/Minus) variants first so same-name PC augments like 盲盒 (2-1 S / 3-2 A / 4-2 B)
        # default to the base 2-1 variant instead of being overwritten by DA_BlindBoxPlusPlus!
        ordered_augs = sorted(
            ds.augments.values(),
            key=lambda x: (
                1 if ("Plus" in (x.api_name or "") or "Minus" in (x.api_name or "") or x.name.endswith("+")) else 0,
                len(x.api_name or ""),
            ),
        )
        unique_augs: Dict[str, Augment] = {}
        variants_by_name: Dict[str, List[Augment]] = {}
        for a in ordered_augs:
            variants_by_name.setdefault(a.name, [])
            if all(v.api_name != a.api_name for v in variants_by_name[a.name]):
                variants_by_name[a.name].append(a)
            if a.name not in unique_augs:
                unique_augs[a.name] = a
        self._aug_variants_by_name = variants_by_name
        aug_pairs: List[Tuple[Augment, str]] = []
        # Also include alternate localized / OCR-safe aliases for tricky S19 augments (e.g. 珠光莲花 I/II, 爆点, 拼盘天梯)
        extra_ocr_aliases: Dict[str, Tuple[str, ...]] = {
            "珠光莲花 I": ("珠光莲花", "莲华绽放i", "透体莲花i", "水莲花i"),
            "珠光莲花 II": ("莲华绽放ii", "透体莲花ii", "水莲花ii"),
            "Drop": ("爆点i", "爆点"),
            "Drop II": ("爆点ii",),
            "羁绊天梯": ("拼盘天梯",),
            "羁绊树": ("纹章树",),
            "DD街区": ("嘀嘀街区",),
        }
        aug_exact: Dict[str, Augment] = {}
        for a in unique_augs.values():
            cn_plus = _clean_ocr_text(a.name, keep_plus=True)
            cn = _clean_ocr_text(a.name)
            if len(cn_plus) >= 2:
                aug_exact[cn_plus] = a
            if len(cn) >= 2:
                # Prefer base non-'+' variant for bare key when both exist (e.g. 闪若金鳞 vs 闪若金鳞+)
                if cn not in aug_exact or (not a.name.endswith("+") and aug_exact[cn].name.endswith("+")):
                    aug_exact[cn] = a
                aug_pairs.append((a, cn))
            for al in extra_ocr_aliases.get(a.name, ()):
                acl = _clean_ocr_text(al)
                if len(acl) >= 2 and acl != cn:
                    aug_exact.setdefault(acl, a)
                    aug_pairs.append((a, acl))
            en_plus = _clean_ocr_text(a.en_name, keep_plus=True)
            en = _clean_ocr_text(a.en_name)
            if len(en_plus) >= 4:
                aug_exact[en_plus] = a
            if len(en) >= 4 and en != cn:
                if en not in aug_exact or (not a.name.endswith("+") and aug_exact[en].name.endswith("+")):
                    aug_exact[en] = a
                aug_pairs.append((a, en))
        aug_pairs.sort(key=lambda x: len(x[1]), reverse=True)

        special_equips = [
            e for e in ds.equips.values()
            if e.is_show and (e.item_type in ("3", "5", "6") or e.is_emblem) and "宝箱" not in e.name
        ]
        eq_exact: Dict[str, Equip] = {}
        eq_pairs: List[Tuple[Equip, str]] = []
        for e in special_equips:
            cn = _clean_ocr_text(e.name)
            if len(cn) >= 2:
                eq_exact[cn] = e
                eq_pairs.append((e, cn))
            en = _clean_ocr_text(e.en_name)
            if len(en) >= 4 and en != cn:
                eq_exact[en] = e
                eq_pairs.append((e, en))
        eq_pairs.sort(key=lambda x: len(x[1]), reverse=True)

        trait_pairs: List[Tuple[Trait, str]] = []
        for tr in ds.traits.values():
            cn = _clean_ocr_text(tr.name)
            if len(cn) >= 2:
                trait_pairs.append((tr, cn))
            en = _clean_ocr_text(tr.en_name)
            if len(en) >= 3 and en != cn:
                trait_pairs.append((tr, en))
        trait_pairs.sort(key=lambda x: len(x[1]), reverse=True)

        champ_pairs: List[Tuple[Champion, str]] = []
        for ch in ds.champions.values():
            cn = _clean_ocr_text(ch.display_name)
            if len(cn) >= 1:
                champ_pairs.append((ch, cn))
            en = _clean_ocr_text(ch.en_name)
            if len(en) >= 3 and en != cn:
                champ_pairs.append((ch, en))
        champ_pairs.sort(key=lambda x: len(x[1]), reverse=True)

        self._aug_exact = aug_exact
        self._aug_pairs = aug_pairs
        self._eq_exact = eq_exact
        self._eq_pairs = eq_pairs
        self._trait_pairs = trait_pairs
        self._champ_pairs = champ_pairs
        self._tables_ds_key = ds_key

    def _ocr_crop(
        self,
        img_rgb: np.ndarray,
        box_norm: Tuple[float, float, float, float],
        max_width: int = 800,
    ) -> List[Tuple[str, float, float]]:
        """Run OCR on normalized (x0, y0, x1, y1) crop; returns (text, full_cx_norm, full_top_y_norm)."""
        ocr = self._ensure_ocr()
        if ocr is None:
            return []
        h, w = img_rgb.shape[:2]
        x0 = max(0, int(w * box_norm[0]))
        y0 = max(0, int(h * box_norm[1]))
        x1 = min(w, int(w * box_norm[2]))
        y1 = min(h, int(h * box_norm[3]))
        if x1 - x0 < 20 or y1 - y0 < 20:
            return []
        crop = img_rgb[y0:y1, x0:x1]
        ch, cw = crop.shape[:2]
        if cw > max_width:
            scale = float(max_width) / cw
            from PIL import Image
            pil = Image.fromarray(crop).resize((int(cw * scale), int(ch * scale)), Image.Resampling.BILINEAR)
            crop = np.array(pil)
        with self._ocr_lock:
            res, _ = ocr(crop, use_cls=False)
        out: List[Tuple[str, float, float]] = []
        bw = box_norm[2] - box_norm[0]
        bh = box_norm[3] - box_norm[1]
        if res:
            for item in res:
                pts, txt, conf = item[0], str(item[1]), float(item[2])
                if conf >= 0.45 and txt.strip():
                    local_cx = sum(p[0] for p in pts) / 4.0 / max(1, crop.shape[1])
                    local_top_y = min(p[1] for p in pts) / max(1, crop.shape[0])
                    full_cx = box_norm[0] + local_cx * bw
                    full_ty = box_norm[1] + local_top_y * bh
                    out.append((txt.strip(), full_cx, full_ty))
        return out

    def _match_best_augment(self, raw_text: str) -> Optional[Augment]:
        ct_plus = _clean_ocr_text(raw_text, keep_plus=True)
        if len(ct_plus) < 2:
            return None
        # Pass 1: O(1) exact match FIRST (handles names with commas/colons like 战时补给：反曲之弓 / 不侦察，不变阵 & long EN names!)
        if ct_plus in self._aug_exact:
            return self._aug_exact[ct_plus]
        ct = _clean_ocr_text(raw_text)
        if ct in self._aug_exact:
            return self._aug_exact[ct]
        # Reject description prose BEFORE fuzzy fallback
        if _looks_like_description_sentence(raw_text):
            return None
        # Pass 2: Best-score fuzzy match across all candidates (never blindly accept first list hit!)
        best_aug: Optional[Augment] = None
        best_sc = 0.0
        for aug, target in self._aug_pairs:
            sc = _fuzzy_match_score(ct, target)
            if sc > best_sc:
                best_sc = sc
                best_aug = aug
        return best_aug if best_sc >= 0.76 else None

    def _match_best_equip(self, raw_text: str) -> Optional[Equip]:
        ct = _clean_ocr_text(raw_text)
        if len(ct) < 2:
            return None
        # Pass 1: O(1) exact match FIRST
        if ct in self._eq_exact:
            return self._eq_exact[ct]
        if _looks_like_description_sentence(raw_text):
            return None
        # Pass 2: Best-score fuzzy match (with Radiant prefix stripping so 光明版无尽之刃 never hits 光明版死亡之刃!)
        best_eq: Optional[Equip] = None
        best_sc = 0.0
        for eq, target in self._eq_pairs:
            sc = _fuzzy_match_score(ct, target)
            if sc > best_sc:
                best_sc = sc
                best_eq = eq
        return best_eq if best_sc >= 0.76 else None

    @staticmethod
    def _detect_stage_from_hits(top_hits: List[Tuple[str, float, float]]) -> str:
        """Extract current Augment stage ('2-1' | '3-2' | '4-2') from top-center HUD OCR hits."""
        for txt, _, _ in top_hits:
            m = re.search(r"(?<!\d)([234])\s*[-—–]\s*([12])(?!\d)", str(txt or ""))
            if m:
                stg = f"{m.group(1)}-{m.group(2)}"
                if stg in ("2-1", "3-2", "4-2"):
                    return stg
        return ""

    def _resolve_stage_variant(self, aug: Augment, stage: str, rating_engine: S19RatingEngine) -> Augment:
        """When multiple PC variants share one CN name (e.g. 盲盒 2-1/3-2/4-2), pick the exact variant for `stage`."""
        if not stage:
            return aug
        variants = self._aug_variants_by_name.get(aug.name) or []
        if len(variants) <= 1:
            return aug
        live = getattr(rating_engine, "live_stats", None)
        if not live:
            return aug
        for cand in variants:
            st = live.augments_by_api.get(cand.api_name)
            if st and stage in (getattr(st, "stage_tiers", None) or {}):
                return cand
        return aug

    def _match_augments_and_items(
        self,
        center_hits: List[Tuple[str, float, float]],
        extra_item_hits: List[Tuple[str, float, float]],
        ds: SeasonDataset,
        rating_engine: S19RatingEngine,
        current_comp: Optional[TeamComp],
        stage: str = "",
    ) -> Tuple[List[AugmentAnalysis], List[SpecialItemAnalysis]]:
        self._ensure_match_tables(ds)
        matched_augs: List[Tuple[float, float, Augment]] = []
        seen_aug_names: Set[str] = set()
        for txt, cx, ty in center_hits:
            aug = self._match_best_augment(txt)
            if aug and aug.name not in seen_aug_names:
                aug = self._resolve_stage_variant(aug, stage, rating_engine)
                matched_augs.append((cx, ty, aug))
                seen_aug_names.add(aug.name)
        matched_augs.sort(key=lambda x: x[0])
        det_augs: List[AugmentAnalysis] = []
        for cx, ty, aug in matched_augs[:4]:
            an = rating_engine.rate_augment(aug, current_comp, stage=stage)
            an.screen_anchor_norm = (cx, ty)
            det_augs.append(an)

        matched_items: List[Tuple[float, float, Equip]] = []
        seen_eq: Set[str] = set()
        for txt, cx, ty in center_hits + extra_item_hits:
            eq = self._match_best_equip(txt)
            if eq and eq.api_name not in seen_eq:
                matched_items.append((cx, ty, eq))
                seen_eq.add(eq.api_name)
        matched_items.sort(key=lambda x: x[0])
        det_items: List[SpecialItemAnalysis] = []
        for cx, ty, eq in matched_items[:5]:
            it = rating_engine.rate_special_item(eq, current_comp)
            it.screen_anchor_norm = (cx, ty)
            det_items.append(it)
        return det_augs, det_items

    @staticmethod
    def _filter_horizontal_choice_row(
        items: List[Any],
        x_min: float,
        x_max: float,
        y_min: float,
        y_max: float,
        max_y_spread: float,
        min_x_gap: float,
        center_span_lo: float,
        center_span_hi: float,
        max_cards: int,
    ) -> List[Any]:
        """Keep ONLY horizontally aligned choice-modal cards (rejects left/right vertical Augment drawers & tooltips)."""
        cands = []
        for it in items:
            anc = getattr(it, "screen_anchor_norm", None)
            if not anc:
                continue
            cx, ty = float(anc[0]), float(anc[1])
            if x_min <= cx <= x_max and y_min <= ty <= y_max:
                cands.append((cx, ty, it))
        if len(cands) < 2:
            return []

        best_cluster: List[Tuple[float, float, Any]] = []
        for _, ref_y, _ in cands:
            row = [c for c in cands if abs(c[1] - ref_y) <= max_y_spread]
            row.sort(key=lambda c: c[0])
            # Deduplicate horizontally close hits (must occupy distinct choice card columns!)
            dedup: List[Tuple[float, float, Any]] = []
            for c in row:
                if not dedup or (c[0] - dedup[-1][0]) >= min_x_gap:
                    dedup.append(c)
            if len(dedup) < 2:
                continue
            # Must span near the horizontal center of the screen (blocks left-only & right-only side drawers!)
            if dedup[0][0] > center_span_lo or dedup[-1][0] < center_span_hi:
                continue
            if len(dedup) > len(best_cluster):
                best_cluster = dedup
        return [c[2] for c in best_cluster[:max_cards]]

    def detect_choices_fast(
        self,
        full_img_rgb: np.ndarray,
        ds: SeasonDataset,
        rating_engine: S19RatingEngine,
        current_comp: Optional[TeamComp] = None,
    ) -> ScreenAnalysisResult:
        """Fast, strict-geometry auto-detector for Augment (mid 3-card row) & Anvil (bottom 4-card row).

        Enforces horizontal card-row alignment & centered span so vertical left/right Augment drawers,
        hover tooltips, and our own overlay text NEVER trigger false floating badges.
        """
        res = ScreenAnalysisResult()
        if self._ensure_ocr() is None:
            return res

        # Pass 1: Wide safe Augment band (0.12..0.88, 0.30..0.60) preserving true aspect ratio!
        aug_hits = self._ocr_crop(full_img_rgb, AUG_STRIP_NORM, max_width=960)
        det_augs, _ = self._match_augments_and_items(aug_hits, [], ds, rating_engine, current_comp)
        valid_augs = self._filter_horizontal_choice_row(
            det_augs,
            x_min=0.16,
            x_max=0.84,
            y_min=0.35,
            y_max=0.60,
            max_y_spread=0.055,
            min_x_gap=0.135,
            center_span_lo=0.56,
            center_span_hi=0.44,
            max_cards=3,
        )
        if len(valid_augs) >= 2:
            # Lightweight top-bar stage crop (only runs when Augment cards are on screen!) -> exact 2-1/3-2/4-2 PC tier!
            stage_hits = self._ocr_crop(full_img_rgb, (0.34, 0.00, 0.66, 0.09), max_width=420)
            det_stage = self._detect_stage_from_hits(stage_hits)
            if det_stage:
                res.detected_stage = det_stage
                rerated = []
                for an in valid_augs:
                    st_aug = self._resolve_stage_variant(an.augment, det_stage, rating_engine)
                    na = rating_engine.rate_augment(st_aug, current_comp, stage=det_stage)
                    na.screen_anchor_norm = an.screen_anchor_norm
                    rerated.append(na)
                valid_augs = rerated
            res.detected_augments = valid_augs
            return res

        # Pass 2: Bottom 4-choice Artifact/Radiant Anvil bar ONLY (never mid-screen tooltips or far bottom-left!)
        anvil_hits = self._ocr_crop(full_img_rgb, ANVIL_STRIP_NORM, max_width=1024)
        _, det_items = self._match_augments_and_items([], anvil_hits, ds, rating_engine, current_comp)
        valid_items = self._filter_horizontal_choice_row(
            det_items,
            x_min=0.22,
            x_max=0.78,
            y_min=0.78,
            y_max=0.97,
            max_y_spread=0.055,
            min_x_gap=0.09,
            center_span_lo=0.58,
            center_span_hi=0.42,
            max_cards=4,
        )
        if len(valid_items) >= 2:
            res.detected_items = valid_items
        return res

    def analyze_image(
        self,
        img_rgb: np.ndarray,
        ds: SeasonDataset,
        rating_engine: S19RatingEngine,
        current_comp: Optional[TeamComp] = None,
    ) -> ScreenAnalysisResult:
        res = ScreenAnalysisResult()
        if self._ensure_ocr() is None:
            res.error = self._init_error or "离线 OCR 引擎不可用"
            return res
        self._ensure_match_tables(ds)

        # Full safe center band (works on every resolution & every Augment/Anvil layout!)
        center_hits = self._ocr_crop(img_rgb, (0.12, 0.24, 0.88, 0.78), max_width=960)
        trait_hits = self._ocr_crop(img_rgb, (0.00, 0.14, 0.20, 0.78), max_width=440)
        shop_hits = self._ocr_crop(img_rgb, (0.16, 0.78, 0.84, 0.99), max_width=960)
        # Right-side Champion Inspector panel (e.g. right-clicking 顶流明星 5-cost Zeri on bench!)
        inspect_hits = self._ocr_crop(img_rgb, (0.83, 0.15, 1.00, 0.62), max_width=420)
        # Top encounter / portal banner + stage badge (e.g. 2-1 / 3-2 / 4-2 / 顶流明星 / 三纹章魔像)
        top_hits = self._ocr_crop(img_rgb, (0.26, 0.00, 0.78, 0.19), max_width=560)
        det_stage = self._detect_stage_from_hits(top_hits)
        res.detected_stage = det_stage

        res.raw_texts = [t for t, _, _ in center_hits + trait_hits + shop_hits + inspect_hits + top_hits]
        raw_augs, raw_items = self._match_augments_and_items(
            center_hits, shop_hits, ds, rating_engine, current_comp, stage=det_stage
        )
        # Apply same strict horizontal choice-row filter so side drawers & stray tooltips never hijack Ctrl+5!
        res.detected_augments = self._filter_horizontal_choice_row(
            raw_augs,
            x_min=0.16,
            x_max=0.84,
            y_min=0.30,
            y_max=0.65,
            max_y_spread=0.06,
            min_x_gap=0.135,
            center_span_lo=0.56,
            center_span_hi=0.44,
            max_cards=3,
        )
        res.detected_items = self._filter_horizontal_choice_row(
            raw_items,
            x_min=0.20,
            x_max=0.80,
            y_min=0.30,
            y_max=0.98,
            max_y_spread=0.06,
            min_x_gap=0.09,
            center_span_lo=0.58,
            center_span_hi=0.42,
            max_cards=4,
        )

        # Detect opening encounter banner (顶流明星 / 三纹章魔像 / 漫游训练师 / 神器锻造器 / 棱彩局)
        top_joined = " ".join(t for t, _, _ in top_hits)
        top_low = top_joined.lower()
        if "顶流明星" in top_joined or ("5费弈子" in top_joined and "4-6" in top_joined):
            res.detected_encounter = "顶流明星"
        elif any(k in top_joined for k in ("三纹章", "3个纹章", "魔像", "漫游训练", "训练师魔像", "纹章嘉年华")) or any(
            k in top_low for k in ("trainer golem", "wandering trainer", "3 emblem")
        ):
            res.detected_encounter = "三纹章魔像"
        elif any(k in top_joined for k in ("神器锻造", "奥恩锻造")) or "artifact anvil" in top_low:
            res.detected_encounter = "神器锻造器"
        elif any(k in top_joined for k in ("棱彩派对", "棱彩终局", "棱彩序幕")) or "prismatic" in top_low:
            res.detected_encounter = "棱彩局"

        # 3. Match Active Traits on Left Sidebar + Inspected Champion Panel (CN + EN)
        seen_tr: Set[str] = set()
        for txt, _, _ in trait_hits + inspect_hits:
            ct = _clean_ocr_text(txt)
            for tr, target in self._trait_pairs:
                if tr.api_name in seen_tr:
                    continue
                if target in ct:
                    res.detected_traits.append(tr)
                    seen_tr.add(tr.api_name)
                    break

        # 4a. Match Inspected Champion on Right Panel (highest priority core unit!)
        seen_ch: Set[str] = set()
        for txt, _, _ in inspect_hits:
            ct = _clean_ocr_text(txt)
            if len(ct) < 1:
                continue
            for ch, target in self._champ_pairs:
                if (len(target) == 1 and ct == target) or (len(target) >= 2 and (ct == target or target in ct)):
                    res.inspected_champion = ch
                    res.detected_champions.append(ch)
                    seen_ch.add(ch.api_name)
                    break
            if res.inspected_champion is not None:
                break

        # 4b. Match Champions in Shop (CN + EN)
        for txt, _, _ in shop_hits:
            ct = _clean_ocr_text(txt)
            if len(ct) < 1:
                continue
            for ch, target in self._champ_pairs:
                if ch.api_name in seen_ch:
                    continue
                if (len(target) == 1 and ct == target) or (len(target) >= 2 and target in ct):
                    res.detected_champions.append(ch)
                    seen_ch.add(ch.api_name)
                    break

        # 5. Compute recommended comps from EVERYTHING detected!
        res.recommended_comps = rating_engine.recommend_comps(
            res.detected_augments,
            res.detected_items,
            res.detected_traits,
            res.detected_champions,
            inspected_champion=res.inspected_champion,
            detected_encounter=res.detected_encounter,
        )
        return res
