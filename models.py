"""Core data models for the S19+ TFT Overlay Assistant."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional

from i18n import api_to_en_name, is_en


@dataclass
class UnlockTask:
    apiname: str
    name: str
    cost: int
    desc: str
    required_level: Optional[int] = None
    dep_traits: List[str] = field(default_factory=list)
    dep_champions: List[str] = field(default_factory=list)


@dataclass
class Champion:
    chess_id: str          # e.g. "100572"
    api_name: str          # e.g. "DA_19_Ahri" (chess.js hero_EN_name)
    display_name: str      # e.g. "阿狸"
    cost: int              # 1..7
    races: List[str]       # Chinese trait names
    jobs: List[str]        # Chinese class names
    race_ids: List[str]    # e.g. ["DA_KDA19"]
    job_ids: List[str]     # e.g. ["DA_Choreographer19"]
    portrait_url: str      # Square portrait URL
    skill_name: str = ""
    skill_desc: str = ""
    skill_image_url: str = ""
    hp: str = ""
    mana: str = ""
    armor: str = ""
    mr: str = ""
    attack: str = ""
    attack_speed: str = ""
    attack_range: str = ""
    team_planner_code: Optional[int] = None  # Integer code from tftchampions-teamplanner.json
    team_planner_id: str = ""                # character_id from teamplanner json
    unlock_task: Optional[UnlockTask] = None

    @property
    def all_traits(self) -> List[str]:
        return [t for t in self.races + self.jobs if t]

    @property
    def all_trait_ids(self) -> List[str]:
        return [t for t in self.race_ids + self.job_ids if t]

    @property
    def is_unlockable(self) -> bool:
        return self.unlock_task is not None

    @property
    def en_name(self) -> str:
        return api_to_en_name(self.api_name, self.display_name)

    def label(self) -> str:
        return self.en_name if is_en() else self.display_name


@dataclass
class Equip:
    equip_id: str
    api_name: str          # englishName e.g. "DA_GuinsoosRageblade"
    name: str
    effect: str
    item_type: str         # "1" base, "2" craftable/emblem, etc.
    formula: List[str]     # list of component api_names
    image_url: str
    is_show: bool = True
    is_emblem: bool = False
    trait_api_id: str = ""

    @property
    def en_name(self) -> str:
        return api_to_en_name(self.api_name, self.name)

    def label(self) -> str:
        return self.en_name if is_en() else self.name


@dataclass
class Trait:
    trait_id: str
    api_name: str          # characterid e.g. "DA_Arcanist19"
    name: str
    kind: str              # "race" or "job"
    introduce: str
    image_url: str
    levels: Dict[int, str] = field(default_factory=dict)
    tier_colors: Dict[int, int] = field(default_factory=dict)  # threshold -> color_level (1..5)

    @property
    def en_name(self) -> str:
        return api_to_en_name(self.api_name, self.name)

    def label(self) -> str:
        return self.en_name if is_en() else self.name

    def active_tier(self, count: int) -> tuple[int, int, int]:
        """Return (active_threshold, next_threshold, color_level)."""
        thresholds = sorted(self.levels.keys())
        if not thresholds:
            return (0, 0, 0)
        active = 0
        nxt = thresholds[0]
        for th in thresholds:
            if count >= th:
                active = th
            else:
                nxt = th
                break
        else:
            nxt = thresholds[-1]
        color = self.tier_colors.get(active, 1 if active > 0 else 0)
        return (active, nxt, color)


@dataclass
class Augment:
    hex_id: str
    api_name: str
    name: str
    tier: int              # 1 silver, 2 gold, 3 prismatic
    description: str
    image_url: str

    @property
    def en_name(self) -> str:
        return api_to_en_name(self.api_name, self.name)

    def label(self) -> str:
        return self.en_name if is_en() else self.name


@dataclass
class CompMember:
    champion_api: str      # matches Champion.api_name
    row: Optional[int] = None   # 1..4 (1 is front row, 4 is back row)
    col: Optional[int] = None   # 1..7
    items: List[str] = field(default_factory=list)         # Equip.api_name list
    locked_items: List[str] = field(default_factory=list)  # Essential / non-replaceable BIS items
    backup_items: List[str] = field(default_factory=list)
    is_three_star: bool = False
    is_carry: bool = False
    is_temp: bool = False


@dataclass
class TeamComp:
    comp_id: str
    name: str
    source: str            # "官方严选" | "胜率大盘" | "我的阵容"
    tier: str              # "SS" | "S" | "A" | "B" | "C" | "D"
    members: List[CompMember] = field(default_factory=list)
    early_members: List[CompMember] = field(default_factory=list)
    mid_members: List[CompMember] = field(default_factory=list)
    board_pets: List[CompMember] = field(default_factory=list)  # S19 summons/pets on board (e.g. 炼狱偶像/邦戈鼓)
    augments_recomm: List[str] = field(default_factory=list)   # Augment.api_name
    augments_replace: List[str] = field(default_factory=list)
    early_info: str = ""
    d_time: str = ""
    equipment_info: str = ""
    equipment_order: List[str] = field(default_factory=list)  # Component grab priority (Equip.api_name)
    enemy_info: str = ""
    location_info: str = ""
    hero_task_info: str = ""
    opening_note: str = ""
    guide_url: str = ""
    # Ranked stats (optional, populated for big-data / Riot API comps)
    avg_rank: Optional[float] = None
    top4_rate: Optional[float] = None     # 0..100
    win_rate: Optional[float] = None      # 0..100
    sample_count: Optional[int] = None
    pick_rate: Optional[float] = None     # 0..100 (% of lobby boards / matches)
    sort_score: float = 0.0
    tags: List[str] = field(default_factory=list)
    is_niche_override: bool = False
    is_hot_override: bool = False


@dataclass
class SeasonDataset:
    season_id: str         # e.g. "s19"
    season_name: str       # e.g. "棱彩音乐盛典"
    patch_version: str     # e.g. "16.24"
    set_code_suffix: str   # e.g. "TFTSet19"
    updated_at: str
    champions: Dict[str, Champion] = field(default_factory=dict)          # keyed by api_name
    champions_by_id: Dict[str, Champion] = field(default_factory=dict)    # keyed by chess_id
    summons: Dict[str, Champion] = field(default_factory=dict)            # price=0 summons/pets (炼狱偶像/乐器等)
    equips: Dict[str, Equip] = field(default_factory=dict)                # keyed by api_name
    equips_by_id: Dict[str, Equip] = field(default_factory=dict)          # keyed by equip_id
    traits: Dict[str, Trait] = field(default_factory=dict)                # keyed by api_name
    traits_by_name: Dict[str, Trait] = field(default_factory=dict)        # keyed by Chinese name
    augments: Dict[str, Augment] = field(default_factory=dict)            # keyed by api_name
    comps: List[TeamComp] = field(default_factory=list)
