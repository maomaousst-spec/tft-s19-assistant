"""Local JSON persistence for favorites, custom comps, and user preferences."""
from __future__ import annotations

import json
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Tuple

from models import CompMember, TeamComp


DEFAULT_SETTINGS: Dict[str, Any] = {
    "show_bottom_left": True,
    "show_bottom_right": True,
    "follow_game_window": True,
    "auto_detect_choices": True,
    "auto_copy_team_code": False,
    "language": "auto",       # "auto" | "zh" | "en"
    "opacity": 0.94,
    "ui_scale": 1.0,
    "ui_scale_mode": "auto",  # "auto" | "0.75" | "0.85" | "0.95" | "1.0" | "1.15" | "1.25"
    "tl_custom_scale": None,  # Optional user drag-resized scale for TopLeft (0.68..1.45)
    "riot_api_key": "",
    "riot_region": "kr",
    "sheet_url": "",
    "bl_custom_pos": None,    # Optional [rx, ry] normalized 0..1 custom position for BottomLeft
    "br_custom_pos": None,    # Optional [rx, ry] normalized 0..1 custom position for BottomRight
    "total_usage_seconds": 0,
    "last_sponsor_prompt_sec": 0,
    "sponsor_prompted": False,
    "guide_shown": False,
}


class LocalStorage:
    def __init__(self, base_dir: Path) -> None:
        self.base_dir = base_dir
        self.user_dir = base_dir / "userdata"
        self.user_dir.mkdir(parents=True, exist_ok=True)
        self.settings_path = self.user_dir / "settings.json"
        self.favorites_path = self.user_dir / "favorites.json"
        self.custom_comps_path = self.user_dir / "my_comps.json"
        self.sheet_comps_path = self.user_dir / "sheet_comps.json"

    def load_settings(self) -> Dict[str, Any]:
        data = dict(DEFAULT_SETTINGS)
        if self.settings_path.exists():
            try:
                loaded = json.loads(self.settings_path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    data.update(loaded)
            except Exception:
                pass
        return data

    def _atomic_write_json(self, path: Path, obj: Any) -> None:
        """Write JSON via temp file + atomic replace so sudden crash/kill can never corrupt user data."""
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(path)

    def save_settings(self, settings: Dict[str, Any]) -> None:
        self._atomic_write_json(self.settings_path, settings)

    def load_favorites(self) -> set[str]:
        if self.favorites_path.exists():
            try:
                raw = json.loads(self.favorites_path.read_text(encoding="utf-8"))
                if isinstance(raw, list):
                    return {str(x) for x in raw}
            except Exception:
                pass
        return set()

    def save_favorites(self, fav_ids: set[str]) -> None:
        self._atomic_write_json(self.favorites_path, sorted(fav_ids))

    def _parse_comp_items(self, raw_list: List[Dict[str, Any]], default_source: str) -> List[TeamComp]:
        result: List[TeamComp] = []
        for item in raw_list:
            members = [
                CompMember(
                    champion_api=m["champion_api"],
                    row=m.get("row"),
                    col=m.get("col"),
                    items=m.get("items", []),
                    locked_items=m.get("locked_items", []),
                    backup_items=m.get("backup_items", []),
                    is_three_star=bool(m.get("is_three_star", False)),
                    is_carry=bool(m.get("is_carry", False)),
                )
                for m in item.get("members", [])
            ]
            early_members = [
                CompMember(
                    champion_api=m["champion_api"],
                    row=m.get("row"),
                    col=m.get("col"),
                )
                for m in item.get("early_members", [])
            ]
            mid_members = [
                CompMember(
                    champion_api=m["champion_api"],
                    row=m.get("row"),
                    col=m.get("col"),
                )
                for m in item.get("mid_members", [])
            ]
            board_pets = [
                CompMember(
                    champion_api=m["champion_api"],
                    row=m.get("row"),
                    col=m.get("col"),
                )
                for m in item.get("board_pets", [])
            ]
            result.append(
                TeamComp(
                    comp_id=item["comp_id"],
                    name=item["name"],
                    source=item.get("source") or default_source,
                    tier=item.get("tier", "S"),
                    members=members,
                    early_members=early_members,
                    mid_members=mid_members,
                    board_pets=board_pets,
                    augments_recomm=item.get("augments_recomm", []),
                    augments_replace=item.get("augments_replace", []),
                    early_info=item.get("early_info", ""),
                    d_time=item.get("d_time", ""),
                    equipment_info=item.get("equipment_info", ""),
                    equipment_order=item.get("equipment_order", []),
                    enemy_info=item.get("enemy_info", ""),
                    location_info=item.get("location_info", ""),
                    hero_task_info=item.get("hero_task_info", ""),
                    opening_note=item.get("opening_note", ""),
                    guide_url=item.get("guide_url", ""),
                    sort_score=float(item.get("sort_score", 999.0)),
                )
            )
        return result

    def _serialize_comps(self, comps: List[TeamComp]) -> List[Dict[str, Any]]:
        payload = []
        for c in comps:
            payload.append(
                {
                    "comp_id": c.comp_id,
                    "name": c.name,
                    "source": c.source,
                    "tier": c.tier,
                    "early_info": c.early_info,
                    "d_time": c.d_time,
                    "equipment_info": c.equipment_info,
                    "equipment_order": c.equipment_order,
                    "enemy_info": c.enemy_info,
                    "location_info": c.location_info,
                    "hero_task_info": c.hero_task_info,
                    "opening_note": c.opening_note,
                    "guide_url": c.guide_url,
                    "augments_recomm": c.augments_recomm,
                    "augments_replace": c.augments_replace,
                    "sort_score": c.sort_score,
                    "early_members": [
                        {"champion_api": m.champion_api, "row": m.row, "col": m.col}
                        for m in c.early_members
                    ],
                    "mid_members": [
                        {"champion_api": m.champion_api, "row": m.row, "col": m.col}
                        for m in c.mid_members
                    ],
                    "board_pets": [
                        {"champion_api": m.champion_api, "row": m.row, "col": m.col}
                        for m in c.board_pets
                    ],
                    "members": [
                        {
                            "champion_api": m.champion_api,
                            "row": m.row,
                            "col": m.col,
                            "items": m.items,
                            "locked_items": m.locked_items,
                            "backup_items": m.backup_items,
                            "is_three_star": m.is_three_star,
                            "is_carry": m.is_carry,
                        }
                        for m in c.members
                        if not m.is_temp
                    ],
                }
            )
        return payload

    def load_custom_comps(self) -> List[TeamComp]:
        if not self.custom_comps_path.exists():
            return []
        try:
            raw = json.loads(self.custom_comps_path.read_text(encoding="utf-8"))
            if isinstance(raw, list):
                return self._parse_comp_items(raw, "我的阵容")
        except Exception:
            pass
        return []

    def save_custom_comps(self, comps: List[TeamComp]) -> None:
        self._atomic_write_json(self.custom_comps_path, self._serialize_comps(comps))

    def load_sheet_comps(self) -> List[TeamComp]:
        comps, _ = self.load_sheet_comps_with_status()
        return comps

    def load_sheet_comps_with_status(self) -> Tuple[List[TeamComp], str]:
        """Load imported sheet comps; automatically delete & notify if past expires_ts (default 7 days)."""
        if not self.sheet_comps_path.exists():
            return [], ""
        try:
            raw = json.loads(self.sheet_comps_path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                expires_ts = raw.get("expires_ts")
                if expires_ts and time.time() > float(expires_ts):
                    # Expired -> auto clear old weekly sheet comps!
                    try:
                        self.sheet_comps_path.unlink(missing_ok=True)
                    except Exception:
                        pass
                    exp_str = raw.get("expires_at", "")
                    return [], f"表格导入阵容已过有效期（{exp_str}），已自动清理，可点「导表」导入新一期"
                comps = self._parse_comp_items(raw.get("comps", []), "表格导入")
                exp_str = raw.get("expires_at", "")
                return comps, (f"有效期至 {exp_str}" if exp_str else "")
            if isinstance(raw, list):
                # Legacy format: treat as 7-day TTL from file mtime
                mtime = self.sheet_comps_path.stat().st_mtime
                if time.time() - mtime > 7 * 86400:
                    self.sheet_comps_path.unlink(missing_ok=True)
                    return [], "表格导入阵容已超过 7 天，已自动清理"
                return self._parse_comp_items(raw, "表格导入"), ""
        except Exception:
            pass
        return [], ""

    def save_sheet_comps(self, comps: List[TeamComp], ttl_days: int = 7) -> str:
        """Save sheet comps with automatic expiry timestamp (ttl_days <= 0 means never expire)."""
        now = datetime.now()
        expires_ts = None
        expires_at = ""
        if ttl_days and ttl_days > 0:
            exp_dt = now + timedelta(days=ttl_days)
            expires_ts = exp_dt.timestamp()
            expires_at = exp_dt.strftime("%Y-%m-%d %H:%M")
        envelope = {
            "imported_at": now.strftime("%Y-%m-%d %H:%M"),
            "ttl_days": ttl_days,
            "expires_at": expires_at,
            "expires_ts": expires_ts,
            "comps": self._serialize_comps(comps),
        }
        self._atomic_write_json(self.sheet_comps_path, envelope)
        return expires_at
