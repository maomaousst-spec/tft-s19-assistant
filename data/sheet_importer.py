"""Smart parser for weekly online TFT comp tables (Tencent Sheets / Excel) & bulk Team Planner codes.

Handles:
1. Tab-separated rows copied directly (Ctrl+C -> Ctrl+V) from Tencent Sheets / Excel:
   Columns like: 阵容名 | 前置 | 提上限 | (主C图) | (一图流图) | 02...TFTSet19 | 攻略链接 | 版本改动
   Plus tier divider rows such as 'S', 'S-', 'A+', 'A', 'B', 'T0', 'T1'.
2. Arbitrary multi-line text containing official '02...TFTSetXX' codes with names on the same/previous line.
3. Automatically enriches decoded champions with sensible 3-star flags, default hex positions,
   and best-matching carry item builds from the official S19 dataset so the bottom-left item panel
   and bottom-right hex board are immediately useful even when the sheet only provides text + code.
"""
from __future__ import annotations

import re
import time
from collections import Counter
from typing import Dict, List, Optional, Tuple

from data.official_fetcher import (
    _assign_auto_board_positions,
    decode_team_planner_code,
    sort_comp_members,
)
from models import CompMember, SeasonDataset, TeamComp

TEAM_CODE_RE = re.compile(r"(02[0-9a-fA-F]{30}TFTSet\d+[A-Za-z0-9_]*)")
URL_RE = re.compile(r"(https?://[^\s\t]+)")
TIER_HEADER_RE = re.compile(
    r"^(SS|S\+|S-|S|A\+|A-|A|B\+|B-|B|C|D|T0|T1|T2|T3|OP)(?:\b|[\s（(：:].*)?$",
    re.I,
)


def _normalize_tier(raw: str) -> str:
    t = raw.strip().upper()
    if t in ("SS", "S+", "T0", "OP"):
        return "SS"
    if t in ("S", "S-", "T1"):
        return "S"
    if t in ("A+", "A", "A-", "T2"):
        return "A"
    if t in ("B+", "B", "B-", "T3"):
        return "B"
    if t == "C":
        return "C"
    return "D"


def _find_matching_official_comp(
    champ_apis: List[str],
    ds: SeasonDataset,
    allow_hero_aug: bool = False,
) -> Optional[TeamComp]:
    """Find the closest official curated S19 comp (skipping hero-augment comps unless requested)."""
    target = set(champ_apis)
    if not target:
        return None
    best: Optional[TeamComp] = None
    best_score = 0.0
    for comp in ds.comps:
        if comp.source not in ("胜率大盘", "每日速报"):
            continue
        if not allow_hero_aug and "强化专属" in comp.name:
            continue
        cset = {m.champion_api for m in comp.members}
        if not cset:
            continue
        off_carries = {m.champion_api for m in comp.members if m.is_carry or m.items}
        if off_carries and not (target & off_carries):
            continue
        overlap = len(target & cset)
        jaccard = overlap / max(1, len(target | cset))
        recall = overlap / max(1, len(target))
        score = jaccard * 0.6 + recall * 0.4
        if overlap >= 5 and score >= 0.58 and score > best_score:
            best_score = score
            best = comp
    return best
def _build_carry_item_priors(ds: SeasonDataset) -> Dict[str, List[str]]:
    """Learn each champion's most common 3-item build from official S19 comps."""
    by_champ: Dict[str, Counter] = {}
    for comp in ds.comps:
        for m in comp.members:
            if not m.items:
                continue
            by_champ.setdefault(m.champion_api, Counter())
            for it in m.items[:3]:
                by_champ[m.champion_api][it] += 2 if comp.source in ("胜率大盘", "每日速报") else 1
    return {api: [eq for eq, _ in cnt.most_common(3)] for api, cnt in by_champ.items()}


def parse_sheet_or_codes(
    raw_text: str,
    ds: SeasonDataset,
    source_label: str = "表格导入",
    default_tier: str = "S",
) -> List[TeamComp]:
    """Parse pasted Tencent Sheet / TSV / plain-text lines into rich TeamComp objects."""
    priors = _build_carry_item_priors(ds)
    current_tier = _normalize_tier(default_tier)
    current_raw_tier = default_tier.strip().upper() or "S"
    comps: List[TeamComp] = []
    seen_codes: set[str] = set()
    prev_nonempty_label = ""

    lines = raw_text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    for idx, line in enumerate(lines):
        stripped = line.strip()
        if not stripped:
            continue

        cells = [c.strip() for c in line.split("\t")]
        first_cell = cells[0] if cells else stripped

        # Detect tier header row (no team code on this line)
        code_m = TEAM_CODE_RE.search(line)
        if not code_m:
            tm = TIER_HEADER_RE.match(first_cell)
            if tm:
                current_raw_tier = tm.group(1).upper()
                current_tier = _normalize_tier(current_raw_tier)
            elif len(first_cell) <= 28 and not first_cell.startswith("http"):
                prev_nonempty_label = first_cell
            continue

        code = code_m.group(1)
        if code in seen_codes:
            continue
        # Pass the whole line as hint_text so shared codes (like 0x449 Graves/Nasus) disambiguate accurately!
        champs = decode_team_planner_code(code, ds, hint_text=line + " " + prev_nonempty_label)
        if not champs:
            continue
        seen_codes.add(code)

        # Extract URL if present
        url_m = URL_RE.search(line)
        guide_url = url_m.group(1) if url_m else ""

        # Extract structured fields from TSV cells
        name = ""
        prereq = ""
        cap_note = ""
        patch_note = ""

        if len(cells) >= 2:
            # Find which column contains the code
            code_col = next((i for i, c in enumerate(cells) if code in c), -1)
            # Comp name is normally col 0 (or first meaningful non-code/non-url/non-tier text)
            if cells[0] and cells[0] != "/" and code not in cells[0] and not cells[0].startswith("http"):
                # Check if col 0 is itself a tier badge (e.g. "S-\t主宰4射VN\t...")
                tm0 = TIER_HEADER_RE.fullmatch(cells[0])
                if tm0 and len(cells) >= 3 and cells[1] and code not in cells[1]:
                    current_raw_tier = tm0.group(1).upper()
                    current_tier = _normalize_tier(current_raw_tier)
                    name = cells[1]
                    if len(cells) > 2 and cells[2] not in ("", "/") and code not in cells[2]:
                        prereq = cells[2]
                    if len(cells) > 3 and cells[3] not in ("", "/") and code not in cells[3]:
                        cap_note = cells[3]
                else:
                    name = cells[0]
                    if len(cells) > 1 and cells[1] not in ("", "/") and code not in cells[1] and not cells[1].startswith("http"):
                        prereq = cells[1]
                    if len(cells) > 2 and cells[2] not in ("", "/") and code not in cells[2] and not cells[2].startswith("http"):
                        cap_note = cells[2]

            # Any non-empty, non-url text after the code column -> patch/extra notes
            if code_col >= 0:
                extras = [
                    c for c in cells[code_col + 1 :]
                    if c and c != "/" and not c.startswith("http")
                ]
                if extras:
                    patch_note = "；".join(extras)
        else:
            # Plain single-line text like "主宰4射VN 0243f...TFTSet19"
            cleaned = TEAM_CODE_RE.sub("", URL_RE.sub("", stripped)).strip(" ：:|-")
            name = cleaned or prev_nonempty_label

        if not name:
            name = f"{champs[0].display_name}体系"

        # Try matching an official curated S19 comp for authentic pro positioning, items, 3-star targets & early board!
        matched_official = _find_matching_official_comp([c.api_name for c in champs], ds)
        official_by_api = (
            {m.champion_api: m for m in matched_official.members}
            if matched_official
            else {}
        )

        # Build members
        members: List[CompMember] = []
        if official_by_api:
            for ch in champs:
                om = official_by_api.get(ch.api_name)
                if om:
                    members.append(
                        CompMember(
                            champion_api=ch.api_name,
                            row=om.row,
                            col=om.col,
                            items=list(om.items),
                            locked_items=list(om.locked_items),
                            backup_items=list(om.backup_items),
                            is_three_star=om.is_three_star,
                            is_carry=om.is_carry,
                        )
                    )
                else:
                    members.append(CompMember(champion_api=ch.api_name))
            _assign_auto_board_positions(members, ds)
        else:
            carry_apis: set[str] = set()
            for ci, ch in enumerate(champs):
                if ci == 0 or ch.display_name in name:
                    carry_apis.add(ch.api_name)
            if not carry_apis and champs:
                carry_apis.add(champs[0].api_name)

            carry_list = sorted(
                carry_apis,
                key=lambda a: (0 if a == champs[0].api_name else 1, -ds.champions[a].cost),
            )[:2]
            carry_set = set(carry_list)

            for ch in champs:
                is_c = ch.api_name in carry_set
                items = priors.get(ch.api_name, [])[:3] if is_c else []
                is_3 = is_c and (ch.cost <= 3 or "赌" in name or "三星" in name)
                members.append(
                    CompMember(
                        champion_api=ch.api_name,
                        items=items,
                        is_three_star=is_3,
                        is_carry=is_c,
                    )
                )
            _assign_auto_board_positions(members, ds)

        opening_parts = []
        if current_raw_tier and current_raw_tier != current_tier:
            opening_parts.append(f"原表评级：{current_raw_tier}")
        if prereq:
            opening_parts.append(f"前置：{prereq}")
        if cap_note:
            opening_parts.append(f"提上限：{cap_note}")

        # Extract any S19 augment names mentioned anywhere in the pasted sheet row (e.g. prereq / cap / notes)
        parsed_augs: List[str] = []
        row_note_blob = f"{prereq} {cap_note} {patch_note}"
        if row_note_blob.strip() and ds.augments:
            seen_an = set()
            for a in sorted(ds.augments.values(), key=lambda x: len(x.name), reverse=True):
                if len(a.name) >= 3 and a.name not in seen_an and a.name in row_note_blob:
                    parsed_augs.append(a.api_name)
                    seen_an.add(a.name)
        merged_augs = list(parsed_augs)
        if matched_official:
            for ak in matched_official.augments_recomm:
                if ak not in merged_augs:
                    merged_augs.append(ak)

        comp_obj = TeamComp(
            comp_id=f"sheet_{int(time.time())}_{idx}_{code[2:8]}",
            name=name,
            source=source_label,
            tier=current_tier,
            members=sort_comp_members(members, ds),
            early_members=list(matched_official.early_members) if matched_official else [],
            mid_members=list(matched_official.mid_members) if matched_official else [],
            board_pets=list(matched_official.board_pets) if matched_official else [],
            augments_recomm=merged_augs,
            augments_replace=list(matched_official.augments_replace) if matched_official else [],
            opening_note="  |  ".join(opening_parts),
            early_info=matched_official.early_info if matched_official else "",
            d_time=matched_official.d_time if matched_official else "",
            equipment_info=matched_official.equipment_info if matched_official else "",
            equipment_order=list(matched_official.equipment_order) if matched_official else [],
            enemy_info=matched_official.enemy_info if matched_official else "",
            location_info=matched_official.location_info if matched_official else "",
            hero_task_info=matched_official.hero_task_info if matched_official else "",
            guide_url=guide_url,
            sort_score=800.0 - idx,
        )
        from data.comp_guides import enrich_comp_guidance
        enrich_comp_guidance(comp_obj, ds)
        comps.append(comp_obj)
        prev_nonempty_label = ""

    return comps
