"""Official S19+ TFT data fetcher, normalizer, local cache, and Team Planner codec.

Uses 100% public, official Tencent / Riot static & ranked-summary feeds:
- versionconfig.json (auto-discovers active season, e.g. s19 / 16.24)
- chess.js / equip.js / race.js / job.js / hex.js
- ChampionTask_SXX.js (official unlockable champions & exact unlock conditions)
- tftchampions-teamplanner.json (official 3-hex Team Planner codes)
- lineup_detail_total.json (official curated meta comps with positioning & guides)
- mlol.qt.qq.com tft_lineup_group_list (official high-elo win-rate meta comps)
"""
from __future__ import annotations

import json
import re
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import requests
import urllib3

from models import (
    Augment,
    Champion,
    CompMember,
    Equip,
    SeasonDataset,
    TeamComp,
    Trait,
    UnlockTask,
)

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/132.0.0.0 Safari/537.36"
    )
}

VERSION_CONFIG_URL = "https://game.gtimg.cn/images/lol/tfth5lib/v1/versionconfig.json"
CHESS_ICON_BASE = "https://game.gtimg.cn/images/lol/act/img/tft/champions/"
MLOL_WINRATE_URL = "https://mlol.qt.qq.com/go/exploit/common_proxy_v2"

SCALE_REPLACES = {
    "%i:scaleAD%": "物理加成",
    "%i:scaleAP%": "法术加成",
    "%i:scaleAS%": "攻速",
    "%i:scaleHealth%": "生命值",
    "%i:scaleArmor%": "护甲",
    "%i:scaleMR%": "魔抗",
    "%i:scaleMana%": "法力值",
    "%i:scaleCrit%": "暴击率",
    "%i:scaleCritMult%": "暴击伤害",
    "%i:scaleDA%": "伤害增幅",
    "%i:scaleDR%": "伤害减免",
    "%i:scaleSV%": "全能吸血",
    "%i:scaleRange%": "攻击距离",
    "%i:star%": "★",
    "%i:3StarEnabled%": "★★★",
    "%i:scaleManaRegen%": "法力回复",
    "%i:scaleHPRegen%": "生命回复",
}


def clean_rich_text(text: str) -> str:
    if not text:
        return ""
    s = str(text)
    s = re.sub(r"<br\s*/?>", "\n", s, flags=re.I)
    s = re.sub(r"</row>\s*<row>", "\n", s, flags=re.I)
    s = re.sub(r"<[^>]+>", "", s)
    for k, v in SCALE_REPLACES.items():
        s = s.replace(k, v)
    s = re.sub(r"%i:[a-zA-Z0-9_]+%", "", s)
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip()


def _norm_key(api: str) -> str:
    """Normalize champion apiName to bridge minor naming differences like DA_19_Ahri vs DA_Ahri19."""
    return re.sub(r"[^a-z]", "", api.lower())


def _parse_int(val: Any, default: int = 0) -> int:
    try:
        return int(float(str(val).strip()))
    except Exception:
        return default


def _parse_float(val: Any) -> Optional[float]:
    try:
        return float(str(val).strip())
    except Exception:
        return None


def _parse_location(loc: str) -> Tuple[Optional[int], Optional[int]]:
    if not loc or "," not in str(loc):
        return (None, None)
    parts = str(loc).split(",")
    if len(parts) < 2:
        return (None, None)
    r, c = _parse_int(parts[0], -1), _parse_int(parts[1], -1)
    if 1 <= r <= 4 and 1 <= c <= 7:
        return (r, c)
    return (None, None)


def _avg_rank_to_tier(avg_rank: Optional[float]) -> str:
    if avg_rank is None:
        return "B"
    if avg_rank <= 3.3:
        return "SS"
    if avg_rank <= 3.85:
        return "S"
    if avg_rank <= 4.25:
        return "A"
    if avg_rank <= 4.6:
        return "B"
    if avg_rank <= 4.95:
        return "C"
    return "D"


def _quality_to_tier(quality: Any) -> str:
    q = str(quality or "").strip().upper()
    if q in {"SS", "S", "A", "B", "C", "D"}:
        return q
    if q in {"OP", "T0", "1"}:
        return "SS"
    if q in {"T1", "2"}:
        return "S"
    if q in {"T2", "3"}:
        return "A"
    return "B"


class OfficialDataFetcher:
    CACHE_TTL_SECONDS = 6 * 3600  # 6 hours

    def __init__(self, base_dir: Path) -> None:
        self.base_dir = base_dir
        self.cache_dir = base_dir / "cache"
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.raw_cache_path = self.cache_dir / "dataset_raw.json"

    def load_dataset(self, force_refresh: bool = False) -> SeasonDataset:
        raw: Optional[Dict[str, Any]] = None
        if not force_refresh and self.raw_cache_path.exists():
            try:
                cached = json.loads(self.raw_cache_path.read_text(encoding="utf-8"))
                fetched_ts = cached.get("_fetched_ts", 0)
                if time.time() - fetched_ts < self.CACHE_TTL_SECONDS:
                    raw = cached
            except Exception:
                raw = None

        if raw is None:
            try:
                raw = self._fetch_all_raw()
                raw["_fetched_ts"] = time.time()
                raw["_updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M")
                self.raw_cache_path.write_text(
                    json.dumps(raw, ensure_ascii=False), encoding="utf-8"
                )
            except Exception:
                # Fall back to stale cache if offline
                if self.raw_cache_path.exists():
                    raw = json.loads(self.raw_cache_path.read_text(encoding="utf-8"))
                else:
                    raise

        return self._build_dataset(raw)

    def _get_json(self, url: str, timeout: int = 12) -> Any:
        r = requests.get(url, headers=HEADERS, timeout=timeout, verify=False)
        r.raise_for_status()
        return r.json()

    def _fetch_all_raw(self) -> Dict[str, Any]:
        # 1. Discover latest main season via versionconfig.json
        season_cfg = {
            "idSeason": "s19",
            "stringName": "棱彩音乐盛典",
            "arrVersionLimit": ["16.24"],
            "urlChessData": "https://game.gtimg.cn/images/lol/act/img/tft/js/chess.js",
            "urlRaceData": "https://game.gtimg.cn/images/lol/act/img/tft/js/race.js",
            "urlJobData": "https://game.gtimg.cn/images/lol/act/img/tft/js/job.js",
            "urlEquipData": "https://game.gtimg.cn/images/lol/act/img/tft/js/equip.js",
            "urlBuffData": "https://game.gtimg.cn/images/lol/act/img/tft/js/hex.js",
            "urlHeroTaskData": "https://game.gtimg.cn/images/lol/act/img/tft/ChampionTask/ChampionTask_S19.js",
        }
        try:
            vcfg = self._get_json(VERSION_CONFIG_URL, timeout=10)
            if isinstance(vcfg, list):
                for entry in vcfg:
                    sid = str(entry.get("idSeason", ""))
                    if re.fullmatch(r"s\d+", sid, flags=re.I) and not entry.get("booleanPreVersion"):
                        season_cfg = entry
                        break
        except Exception:
            pass

        season_id = str(season_cfg.get("idSeason", "s19")).lower()
        season_num = re.sub(r"\D+", "", season_id) or "19"

        chess_raw = self._get_json(season_cfg["urlChessData"])
        equip_raw = self._get_json(season_cfg["urlEquipData"])
        race_raw = self._get_json(season_cfg["urlRaceData"])
        job_raw = self._get_json(season_cfg["urlJobData"])
        hex_raw = self._get_json(season_cfg["urlBuffData"])

        # Unlock tasks
        tasks_raw: List[Dict[str, Any]] = []
        task_url = season_cfg.get("urlHeroTaskData")
        if task_url:
            try:
                t = self._get_json(task_url, timeout=10)
                if isinstance(t, list):
                    tasks_raw = t
            except Exception:
                pass

        # Team planner codes
        tp_raw: Dict[str, Any] = {}
        try:
            tp_url = f"https://game.gtimg.cn/images/lol/act/img/tft/teamplanner/{season_id}/tftchampions-teamplanner.json"
            tp_raw = self._get_json(tp_url, timeout=10)
        except Exception:
            pass

        # Curated official lineups
        lineups_raw: List[Dict[str, Any]] = []
        try:
            lu_url = f"https://game.gtimg.cn/images/lol/act/tftzlkauto/json/lineupJson/{season_id}/6/lineup_detail_total.json"
            lu = self._get_json(lu_url, timeout=12)
            lineups_raw = lu.get("lineup_list", [])
        except Exception:
            pass

        # Ranked win-rate meta comps (mlol)
        mlol_raw: List[Dict[str, Any]] = []
        try:
            payload = {
                "req_group": [
                    {
                        "req_alias": "tft_lineup_group_list",
                        "is_return_source": 0,
                        "req_params": {
                            "queue_id": "1100",
                            "tier_part": "2",
                            "time_type": "d_grouping",
                            "version_id": "v3",
                        },
                    }
                ]
            }
            r = requests.post(
                MLOL_WINRATE_URL,
                headers=HEADERS,
                data=json.dumps(payload),
                timeout=12,
                verify=False,
            )
            if r.status_code == 200:
                j = r.json()
                mlol_raw = (
                    j.get("data", [{}])[0]
                    .get("data", {})
                    .get("main_traits_data", [])
                )
        except Exception:
            pass

        return {
            "season_id": season_id,
            "season_num": season_num,
            "season_name": season_cfg.get("stringName", f"S{season_num}"),
            "patch_version": chess_raw.get("version") or (season_cfg.get("arrVersionLimit") or [""])[0],
            "chess": chess_raw.get("data", []),
            "equip": equip_raw.get("data", []),
            "race": race_raw.get("data", []),
            "job": job_raw.get("data", []),
            "hex": hex_raw.get("data", {}),
            "tasks": tasks_raw,
            "teamplanner": tp_raw,
            "lineups": lineups_raw,
            "mlol": mlol_raw,
        }

    def _build_dataset(self, raw: Dict[str, Any]) -> SeasonDataset:
        season_id = raw.get("season_id", "s19")
        season_num = raw.get("season_num", "19")
        set_suffix = f"TFTSet{season_num}"
        ds = SeasonDataset(
            season_id=season_id,
            season_name=raw.get("season_name", f"S{season_num}"),
            patch_version=str(raw.get("patch_version", "")),
            set_code_suffix=set_suffix,
            updated_at=raw.get("_updated_at", ""),
        )

        # 1. Traits (races + jobs)
        for kind, key in (("race", "race"), ("job", "job")):
            color_field = "race_color_list" if kind == "race" else "job_color_list"
            id_field = "raceId" if kind == "race" else "jobId"
            for item in raw.get(key, []):
                api = str(item.get("characterid") or item.get(id_field) or "").strip()
                name = str(item.get("name") or "").strip()
                if not name:
                    continue
                levels: Dict[int, str] = {}
                raw_levels = item.get("level") or {}
                if isinstance(raw_levels, dict):
                    for k, v in raw_levels.items():
                        lv = _parse_int(k, 0)
                        if lv > 0:
                            levels[lv] = clean_rich_text(str(v))
                tier_colors: Dict[int, int] = {}
                color_str = str(item.get(color_field) or "")
                for pair in color_str.split(","):
                    if ":" in pair:
                        p0, p1 = pair.split(":", 1)
                        th, cl = _parse_int(p0, 0), _parse_int(p1, 0)
                        if th > 0:
                            tier_colors[th] = cl
                tr = Trait(
                    trait_id=str(item.get(id_field) or ""),
                    api_name=api,
                    name=name,
                    kind=kind,
                    introduce=clean_rich_text(item.get("introduce", "")),
                    image_url=str(item.get("imagePath") or ""),
                    levels=levels,
                    tier_colors=tier_colors,
                )
                if api:
                    ds.traits[api] = tr
                ds.traits_by_name[name] = tr

        # 2. Equips
        for item in raw.get("equip", []):
            api = str(item.get("englishName") or "").strip()
            eid = str(item.get("equipId") or "").strip()
            name = str(item.get("name") or "").strip()
            if not name:
                continue
            formula = [x.strip() for x in str(item.get("formula") or "").split(",") if x.strip()]
            is_show = str(item.get("isShow", "1")) != "0"
            trait_api_id = ""
            if item.get("jobId") and str(item.get("jobId")) != "0":
                trait_api_id = str(item.get("jobId"))
            elif item.get("raceId") and str(item.get("raceId")) != "0":
                trait_api_id = str(item.get("raceId"))
            is_emblem = (
                "纹章" in name
                or "转职" in name
                or "冠冕" in name
                or any("Spatula" in f or "FryingPan" in f for f in formula)
            )
            eq = Equip(
                equip_id=eid,
                api_name=api or eid,
                name=name,
                effect=clean_rich_text(item.get("effect", "")),
                item_type=str(item.get("type") or ""),
                formula=formula,
                image_url=str(item.get("imagePath") or ""),
                is_show=is_show,
                is_emblem=is_emblem,
                trait_api_id=trait_api_id,
            )
            ds.equips[eq.api_name] = eq
            if eid:
                ds.equips_by_id[eid] = eq

        # 3. Augments (hex.js)
        hex_data = raw.get("hex", {})
        hex_iter = hex_data.values() if isinstance(hex_data, dict) else (hex_data or [])
        for item in hex_iter:
            if not isinstance(item, dict):
                continue
            api = str(item.get("augments") or "").strip()
            hid = str(item.get("hexId") or item.get("id") or "").strip()
            name = str(item.get("name") or "").strip()
            if not name:
                continue
            aug = Augment(
                hex_id=hid,
                api_name=api or hid,
                name=name,
                tier=_parse_int(item.get("type"), 2),
                description=clean_rich_text(item.get("description", "")),
                image_url=str(item.get("imgUrl") or ""),
            )
            ds.augments[aug.api_name] = aug
            if hid:
                ds.augments[hid] = aug

        # 4. Unlock Tasks
        tasks_by_api: Dict[str, UnlockTask] = {}
        for t in raw.get("tasks", []):
            api = str(t.get("apiname") or "").strip()
            if not api:
                continue
            deps = t.get("dependencies") or {}
            tasks_by_api[api] = UnlockTask(
                apiname=api,
                name=str(t.get("Name") or ""),
                cost=_parse_int(t.get("Cost"), 0),
                desc=clean_rich_text(t.get("desc", "")),
                required_level=t.get("requiredLevel"),
                dep_traits=list(deps.get("traits") or []),
                dep_champions=list(deps.get("champions") or []),
            )

        # 5. Team Planner codes index
        tp_raw = raw.get("teamplanner") or {}
        tp_list: List[Dict[str, Any]] = []
        if isinstance(tp_raw, dict):
            if set_suffix in tp_raw:
                tp_list = tp_raw[set_suffix]
            elif tp_raw:
                tp_list = next(iter(tp_raw.values()))
        tp_by_exact: Dict[str, Dict[str, Any]] = {}
        tp_by_norm: Dict[str, List[Dict[str, Any]]] = {}
        for entry in tp_list:
            cid = str(entry.get("character_id") or "")
            if cid:
                tp_by_exact[cid] = entry
                tp_by_norm.setdefault(_norm_key(cid), []).append(entry)

        # 6. Champions (+ price=0 S19 summons/pets stored separately in ds.summons)
        for item in raw.get("chess", []):
            price = _parse_int(item.get("price"), 0)
            chess_id = str(item.get("chessId") or item.get("TFTID") or "").strip()
            api = str(item.get("hero_EN_name") or chess_id).strip()
            name = str(item.get("displayName") or item.get("title") or "").strip()
            if not name:
                continue
            fname = str(item.get("name") or "").strip()
            portrait_url = f"{CHESS_ICON_BASE}{fname}" if fname else str(item.get("originalImage") or "")
            if price <= 0:
                ds.summons[api] = Champion(
                    chess_id=chess_id,
                    api_name=api,
                    display_name=name,
                    cost=0,
                    races=["衍生物"],
                    jobs=[],
                    race_ids=[],
                    job_ids=[],
                    portrait_url=portrait_url,
                    skill_name=str(item.get("skillName") or name).strip(),
                    skill_desc=clean_rich_text(item.get("skillIntroduce") or item.get("skillDetail") or ""),
                )
                continue
            races = [x.strip() for x in str(item.get("races") or "").split(",") if x.strip()]
            jobs = [x.strip() for x in str(item.get("jobs") or "").split(",") if x.strip()]
            race_ids = [x.strip() for x in str(item.get("raceIds") or "").split(",") if x.strip()]
            job_ids = [x.strip() for x in str(item.get("jobIds") or "").split(",") if x.strip()]

            # Match Team Planner entry
            tp_entry = tp_by_exact.get(api)
            if tp_entry is None:
                cands = tp_by_norm.get(_norm_key(api), [])
                if len(cands) == 1:
                    tp_entry = cands[0]
                elif len(cands) > 1:
                    my_traits = set(races + jobs)
                    for c in cands:
                        ct = {tr.get("name", "") for tr in c.get("traits", [])}
                        if ct & my_traits:
                            tp_entry = c
                            break
                    if tp_entry is None:
                        tp_entry = cands[0]

            fname = str(item.get("name") or "").strip()
            portrait_url = f"{CHESS_ICON_BASE}{fname}" if fname else str(item.get("originalImage") or "")
            start_m = str(item.get("startMagic") or "0")
            max_m = str(item.get("magic") or "0")
            mana_str = f"{start_m}/{max_m}" if max_m and max_m != "0" else "无蓝条"

            champ = Champion(
                chess_id=chess_id,
                api_name=api,
                display_name=name,
                cost=price,
                races=races,
                jobs=jobs,
                race_ids=race_ids,
                job_ids=job_ids,
                portrait_url=portrait_url,
                skill_name=str(item.get("skillName") or "").strip(),
                skill_desc=clean_rich_text(item.get("skillIntroduce") or item.get("skillDetail") or ""),
                skill_image_url=str(item.get("skillImage") or ""),
                hp=str(item.get("lifeData") or item.get("life") or ""),
                mana=mana_str,
                armor=str(item.get("armor") or ""),
                mr=str(item.get("spellBlock") or ""),
                attack=str(item.get("attackData") or item.get("attack") or ""),
                attack_speed=str(item.get("attackSpeed") or ""),
                attack_range=str(item.get("attackRange") or ""),
                team_planner_code=(tp_entry.get("team_planner_code") if tp_entry else None),
                team_planner_id=(tp_entry.get("character_id", "") if tp_entry else ""),
                unlock_task=tasks_by_api.get(api),
            )
            ds.champions[api] = champ
            if chess_id:
                ds.champions_by_id[chess_id] = champ

        # 7. Parse Official Curated Comps (lineup_detail_total.json)
        curated_comps = self._parse_curated_lineups(raw.get("lineups", []), ds)
        # Note: Tencent mlol win-rate groups have heavy capped-board survivorship bias (e.g. avg_rank 1.00 / top4 100%).
        # Primary 胜率大盘 is now supplied by 40,000-match real high-elo full-game stats (data/live_stats.py).
        # Keep only realistic mlol entries as an offline fallback when live stats are unavailable.
        ds.comps = curated_comps
        return ds

    def _resolve_champion_api(self, raw_id: str, ds: SeasonDataset) -> Optional[str]:
        s = str(raw_id or "").strip()
        if not s:
            return None
        if s in ds.champions:
            return s
        if s in ds.champions_by_id:
            return ds.champions_by_id[s].api_name
        # normalized fallback
        nk = _norm_key(s)
        for api, ch in ds.champions.items():
            if _norm_key(api) == nk or _norm_key(ch.team_planner_id) == nk:
                return api
        return None

    def _resolve_equip_api(self, raw_id: str, ds: SeasonDataset) -> Optional[str]:
        s = str(raw_id or "").strip()
        if not s:
            return None
        if s in ds.equips:
            return s
        if s in ds.equips_by_id:
            return ds.equips_by_id[s].api_name
        return None

    def _parse_curated_lineups(
        self, lineups: List[Dict[str, Any]], ds: SeasonDataset
    ) -> List[TeamComp]:
        result: List[TeamComp] = []
        for idx, item in enumerate(lineups):
            try:
                det_str = str(item.get("detail") or "").replace("\r\n", "").replace("\n", "")
                det = json.loads(det_str, strict=False)
            except Exception:
                continue

            name = str(det.get("line_name") or "").strip()
            if not name:
                continue

            level3_set = {
                self._resolve_champion_api(x, ds)
                for x in str(det.get("level_3_heros") or "").split(",")
                if x.strip()
            }
            level3_set.discard(None)

            members: List[CompMember] = []
            board_pets: List[CompMember] = []
            seen_api: set[str] = set()
            for hl in det.get("hero_location") or []:
                if not isinstance(hl, dict):
                    continue
                if hl.get("chess_type") and hl.get("chess_type") != "hero":
                    pet_api = str(hl.get("chess_id") or hl.get("hero_id") or "").strip()
                    prow, pcol = _parse_location(hl.get("location", ""))
                    if pet_api and prow is not None and pcol is not None:
                        board_pets.append(CompMember(champion_api=pet_api, row=prow, col=pcol))
                    continue
                api = self._resolve_champion_api(hl.get("hero_id", ""), ds)
                if not api or api in seen_api:
                    continue
                seen_api.add(api)
                row, col = _parse_location(hl.get("location", ""))
                eq_list: List[str] = []
                for e in str(hl.get("equipment_id") or "").split(","):
                    eapi = self._resolve_equip_api(e, ds)
                    if eapi:
                        eq_list.append(eapi)
                locked_eq: List[str] = []
                backup_eq: List[str] = []
                eq_rep = hl.get("equipment_replace")
                if isinstance(eq_rep, dict):
                    for e in str(eq_rep.get("main") or "").split(","):
                        eapi = self._resolve_equip_api(e, ds)
                        if eapi and eapi not in locked_eq:
                            locked_eq.append(eapi)
                    for e in str(eq_rep.get("backup") or "").split(","):
                        eapi = self._resolve_equip_api(e, ds)
                        if eapi and eapi not in locked_eq and eapi not in backup_eq:
                            backup_eq.append(eapi)

                is_3 = (api in level3_set) or (_parse_int(hl.get("numStar"), 0) >= 3)
                is_carry = bool(hl.get("is_carry_hero")) or len(eq_list) >= 2
                members.append(
                    CompMember(
                        champion_api=api,
                        row=row,
                        col=col,
                        items=eq_list[:3],
                        locked_items=locked_eq[:3],
                        backup_items=backup_eq[:4],
                        is_three_star=is_3,
                        is_carry=is_carry,
                    )
                )

            if not members:
                continue

            # Early & Mid game members (前期 / 中期过渡)
            early_members: List[CompMember] = []
            for hl in det.get("y21_early_heros") or []:
                if not isinstance(hl, dict):
                    continue
                api = self._resolve_champion_api(hl.get("hero_id", ""), ds)
                if not api:
                    continue
                row, col = _parse_location(hl.get("location", ""))
                early_members.append(CompMember(champion_api=api, row=row, col=col))

            mid_members: List[CompMember] = []
            for hl in det.get("y21_metaphase_heros") or []:
                if not isinstance(hl, dict):
                    continue
                api = self._resolve_champion_api(hl.get("hero_id", ""), ds)
                if not api:
                    continue
                row, col = _parse_location(hl.get("location", ""))
                mid_members.append(CompMember(champion_api=api, row=row, col=col))

            # Augments
            hexbuff = det.get("hexbuff") or {}
            aug_recomm: List[str] = []
            aug_replace: List[str] = []
            if isinstance(hexbuff, dict):
                for a in str(hexbuff.get("recomm") or "").split(","):
                    a = a.strip()
                    if a in ds.augments:
                        aug_recomm.append(a)
                for a in str(hexbuff.get("replace") or "").split(","):
                    a = a.strip()
                    if a in ds.augments:
                        aug_replace.append(a)

            # Opening conditions readable summary
            pc = det.get("playable_conditions") or {}
            open_parts: List[str] = []
            if isinstance(pc, dict):
                for h_id in pc.get("heroids") or []:
                    c_api = self._resolve_champion_api(h_id, ds)
                    if c_api and c_api in ds.champions:
                        open_parts.append(ds.champions[c_api].display_name)
                for b_id in pc.get("buffids") or []:
                    if b_id in ds.augments:
                        open_parts.append(f"符文[{ds.augments[b_id].name}]")
                for e_id in pc.get("equipids") or []:
                    e_api = self._resolve_equip_api(e_id, ds)
                    if e_api and e_api in ds.equips:
                        open_parts.append(f"装备[{ds.equips[e_api].name}]")

            eq_order: List[str] = []
            for e in str(det.get("equipment_order") or "").split(","):
                eapi = self._resolve_equip_api(e, ds)
                if eapi and eapi not in eq_order:
                    eq_order.append(eapi)

            tier = _quality_to_tier(item.get("quality"))
            sort_id = _parse_int(item.get("sortID"), 1000 - idx)
            comp = TeamComp(
                comp_id=f"official_{item.get('id', idx)}",
                name=name,
                source="官方严选",
                tier=tier,
                members=sort_comp_members(members, ds),
                early_members=early_members,
                mid_members=mid_members,
                board_pets=board_pets,
                augments_recomm=aug_recomm,
                augments_replace=aug_replace,
                early_info=clean_rich_text(det.get("early_info", "")),
                d_time=clean_rich_text(det.get("d_time", "")),
                equipment_info=clean_rich_text(det.get("equipment_info", "")),
                equipment_order=eq_order,
                enemy_info=clean_rich_text(det.get("enemy_info", "")),
                location_info=clean_rich_text(det.get("location_info", "")),
                hero_task_info=clean_rich_text(det.get("hero_task_info", "")),
                opening_note=("推荐条件：" + " / ".join(open_parts)) if open_parts else "",
                sort_score=float(sort_id),
            )
            result.append(comp)

        result.sort(key=lambda c: c.sort_score, reverse=True)
        return result

    def _parse_mlol_lineups(
        self, mlol_list: List[Dict[str, Any]], ds: SeasonDataset
    ) -> List[TeamComp]:
        result: List[TeamComp] = []
        # Map trait_id -> Trait for readable titles
        trait_by_tid = {t.trait_id: t for t in ds.traits.values() if t.trait_id}

        for idx, group in enumerate(mlol_list):
            info_list = (group.get("info") or {}).get("list") or []
            if not info_list:
                continue
            entry = info_list[0]
            avg_rank = _parse_float(entry.get("avg_rank"))
            top4 = _parse_float(entry.get("top_4_rate"))
            top1 = _parse_float(entry.get("top_1_rate"))
            use_num = _parse_int(entry.get("use_num"), 0)

            core_ids = entry.get("core_chess") or []
            free_ids = entry.get("free_chess") or []
            assist_ids = set(entry.get("assist_chess") or [])
            main_c_equips = [
                e for e in (self._resolve_equip_api(x, ds) for x in (entry.get("main_c_chess_equip") or [])) if e
            ]
            assist_equips = [
                e for e in (self._resolve_equip_api(x, ds) for x in (entry.get("assist_chess_equip") or [])) if e
            ]

            raw_chess_ids = (core_ids + free_ids)[:10]
            members: List[CompMember] = []
            seen: set[str] = set()
            main_c_name = ""
            for ci, cid in enumerate(raw_chess_ids):
                api = self._resolve_champion_api(cid, ds)
                if not api or api in seen:
                    continue
                seen.add(api)
                ch = ds.champions[api]
                if ci == 0:
                    main_c_name = ch.display_name
                eqs: List[str] = []
                is_carry = False
                if ci == 0:
                    eqs = main_c_equips[:3]
                    is_carry = True
                elif cid in assist_ids:
                    eqs = assist_equips[:3]
                    is_carry = True
                # Low-cost main carries (1-3 cost) are 3-star targets
                is_3 = is_carry and ch.cost <= 3
                members.append(
                    CompMember(
                        champion_api=api,
                        items=eqs,
                        is_three_star=is_3,
                        is_carry=is_carry,
                    )
                )

            if not members:
                continue

            # Assign sensible default front/back positioning for visual hex grid
            _assign_auto_board_positions(members, ds)

            trait_tags: List[str] = []
            for mt in (entry.get("main_trait_list") or [])[:3]:
                tr = trait_by_tid.get(str(mt.get("trait_id", "")))
                if tr:
                    trait_tags.append(f"{mt.get('chess_num', '')}{tr.name}")
            trait_label = " ".join(trait_tags)
            title = f"【{main_c_name}】{trait_label}" if trait_label else f"【{main_c_name}】高胜率体系"

            comp = TeamComp(
                comp_id=f"mlol_{group.get('id', idx)}",
                name=title,
                source="胜率大盘",
                tier=_avg_rank_to_tier(avg_rank),
                members=sort_comp_members(members, ds),
                avg_rank=avg_rank,
                top4_rate=(top4 * 100.0 if top4 is not None else None),
                win_rate=(top1 * 100.0 if top1 is not None else None),
                sample_count=use_num,
                early_info=f"高分段对局大数据统计（样本 {use_num} 场）：平均排名 {avg_rank or '-'}，前四率 {(top4 or 0)*100:.1f}%，登顶率 {(top1 or 0)*100:.1f}%。",
                sort_score=-(avg_rank if avg_rank is not None else 9.0),
            )
            result.append(comp)

        # Keep meaningful sample sizes first, sorted by avg_rank ascending
        result.sort(key=lambda c: (c.avg_rank if c.avg_rank is not None else 9.0))
        return result


def sort_comp_members(members: List[CompMember], ds: SeasonDataset) -> List[CompMember]:
    """Sort comp members: 3-star carries -> carries with items -> high cost -> fillers -> temp."""
    def key(m: CompMember) -> Tuple[int, int, int, int, int]:
        ch = ds.champions.get(m.champion_api)
        cost = ch.cost if ch else 0
        return (
            1 if m.is_temp else 0,
            0 if m.is_three_star else 1,
            0 if m.is_carry else 1,
            -len(m.items),
            -cost,
        )

    return sorted(members, key=key)


def _assign_auto_board_positions(members: List[CompMember], ds: SeasonDataset) -> None:
    """Place members without explicit coordinates onto cohesive front/back hex slots without collisions."""
    front_slots = [(1, 4), (1, 5), (1, 3), (1, 6), (1, 2), (2, 5), (2, 4), (2, 3), (1, 7), (1, 1), (2, 6), (2, 2)]
    back_slots = [(4, 7), (4, 6), (4, 5), (3, 7), (3, 6), (4, 4), (4, 3), (4, 2), (4, 1), (3, 5)]
    occupied = {(m.row, m.col) for m in members if m.row is not None and m.col is not None}

    def pick_slot(slots):
        for slot in slots:
            if slot not in occupied:
                occupied.add(slot)
                return slot
        return (None, None)

    for m in members:
        if m.row is not None and m.col is not None:
            continue
        ch = ds.champions.get(m.champion_api)
        atk_range = _parse_int(ch.attack_range if ch else 1, 1)
        if atk_range <= 2:
            r, c = pick_slot(front_slots)
            if r is None:
                r, c = pick_slot(back_slots)
        else:
            r, c = pick_slot(back_slots)
            if r is None:
                r, c = pick_slot(front_slots)
        m.row, m.col = r, c


def compute_active_traits(
    champion_apis: List[str],
    ds: SeasonDataset,
    extra_trait_apis: Optional[List[str]] = None,
) -> List[Tuple[Trait, int, int, int, int]]:
    """Compute trait counts & active tier for a lineup.

    Returns sorted list of (Trait, count, active_threshold, next_threshold, color_level).
    """
    counts: Dict[str, int] = {}
    unique_champs = list(dict.fromkeys(champion_apis))
    for api in unique_champs:
        ch = ds.champions.get(api)
        if not ch:
            continue
        seen_t: set[str] = set()
        for tid in ch.all_trait_ids:
            if tid in ds.traits and tid not in seen_t:
                counts[tid] = counts.get(tid, 0) + 1
                seen_t.add(tid)
        # Fallback by Chinese name if race_ids empty
        if not seen_t:
            for tname in ch.all_traits:
                tr = ds.traits_by_name.get(tname)
                if tr and tr.api_name not in seen_t:
                    counts[tr.api_name] = counts.get(tr.api_name, 0) + 1
                    seen_t.add(tr.api_name)

    for extra_t in extra_trait_apis or []:
        if extra_t in ds.traits:
            counts[extra_t] = counts.get(extra_t, 0) + 1

    rows: List[Tuple[Trait, int, int, int, int]] = []
    for tid, cnt in counts.items():
        tr = ds.traits[tid]
        active, nxt, color = tr.active_tier(cnt)
        rows.append((tr, cnt, active, nxt, color))

    # Active traits first (highest color tier, then count), then inactive
    rows.sort(key=lambda r: (0 if r[2] > 0 else 1, -r[4], -r[1], r[0].name))
    return rows


def encode_team_planner_code(champion_apis: List[str], ds: SeasonDataset) -> str:
    """Encode up to 10 champions into Riot's native Team Planner clipboard string.

    Format: '02' + 10 * (3-char lowercase hex code, '000' padded) + 'TFTSet19'
    """
    hex_slots: List[str] = []
    for api in champion_apis:
        if len(hex_slots) >= 10:
            break
        ch = ds.champions.get(api)
        if ch and ch.team_planner_code is not None:
            hex_slots.append(f"{int(ch.team_planner_code):03x}")
    while len(hex_slots) < 10:
        hex_slots.append("000")
    return "02" + "".join(hex_slots) + ds.set_code_suffix


CHAMP_ALIASES = {
    "格雷福斯": ("男枪", "格雷福斯", "graves"),
    "莫德凯撒": ("铁男", "莫德凯撒", "morde"),
    "内瑟斯": ("狗头", "内瑟斯", "nasus"),
    "薇恩": ("vn", "薇恩", "vayne"),
    "崔斯特": ("卡牌", "崔斯特", "tf"),
    "凯尔": ("天使", "凯尔", "kayle"),
    "阿狸": ("狐狸", "阿狸", "ahri"),
    "萨勒芬妮": ("芬妮", "萨勒芬妮", "seraphine"),
    "弗拉基米尔": ("吸血鬼", "弗拉基米尔", "vlad"),
    "索拉卡": ("奶妈", "索拉卡"),
    "娑娜": ("琴女", "十七", "娑娜"),
}


def decode_team_planner_code(
    code: str,
    ds: SeasonDataset,
    hint_text: str = "",
) -> List[Champion]:
    """Decode a Riot Team Planner clipboard code into Champions, disambiguating shared codes."""
    s = code.strip()
    if not s.startswith("02") or len(s) < 32:
        return []
    hex_body = s[2:32]
    by_code: Dict[int, List[Champion]] = {}
    for ch in ds.champions.values():
        if ch.team_planner_code is not None:
            by_code.setdefault(int(ch.team_planner_code), []).append(ch)

    raw_slots: List[List[Champion]] = []
    for i in range(0, 30, 3):
        chunk = hex_body[i : i + 3].lower()
        if chunk == "000":
            continue
        try:
            val = int(chunk, 16)
        except ValueError:
            continue
        cands = by_code.get(val)
        if cands:
            raw_slots.append(cands)

    # First collect unambiguous champion traits for synergy scoring
    known_traits: Dict[str, int] = {}
    for cands in raw_slots:
        if len(cands) == 1:
            for t in cands[0].all_traits:
                known_traits[t] = known_traits.get(t, 0) + 1

    hint_low = (hint_text or "").lower()
    found: List[Champion] = []
    seen: set[str] = set()
    for cands in raw_slots:
        if len(cands) == 1:
            chosen = cands[0]
        else:
            def cand_score(ch: Champion) -> Tuple[int, int, int]:
                # 1. Explicit mention in comp name / hint (e.g. "男枪" -> 格雷福斯)
                name_hit = 0
                if ch.display_name.lower() in hint_low:
                    name_hit = 2
                else:
                    for alias in CHAMP_ALIASES.get(ch.display_name, ()):
                        if alias in hint_low:
                            name_hit = 2
                            break
                # 2. Trait synergy overlap with rest of the team
                synergy = sum(known_traits.get(t, 0) for t in ch.all_traits)
                # 3. Prefer higher cost slightly when tied
                return (name_hit, synergy, ch.cost)

            chosen = max(cands, key=cand_score)
        if chosen.api_name not in seen:
            found.append(chosen)
            seen.add(chosen.api_name)
    return found
