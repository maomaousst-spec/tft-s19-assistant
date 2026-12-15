"""Large (~72% screen) Deduplicated S19 Comp & Augment Tier Board Dashboard.

Inspired by community one-sheet guides (一图流 / 腾讯文档总览):
- Tab 1: Deduplicated S19 Comp Tier List with entry preconditions (前置条件), concise guides (简明教学),
         champion portrait strip, live Top4%/Win%/Avg/Pick% stats, and a dedicated Sleeper & Hero-Augment tab.
- Tab 2: Spacious deduplicated S19 Augment Tier List with tier/rarity filters and live Master+ stats.
"""
from __future__ import annotations

import re
from typing import Dict, List, Optional, Set, Tuple

from PySide6.QtCore import QPoint, QRect, Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from data.comp_guides import build_live_sleeper_spotlights, get_comp_precondition
from data.image_cache import ImageCache
from data.live_stats import LiveMetaStats, classify_comp_bucket, lookup_live_augment_stat
from i18n import is_en
from models import Augment, SeasonDataset, TeamComp
from ui.theme import TIER_COLORS
from ui.widgets import ChampionTileWidget, ItemIconWidget


def _clean_display_name(name: str) -> str:
    s = re.sub(r"^【(?:大盘|表格|个人|自建)】\s*", "", name or "").strip()
    return s or name


def deduplicate_comps_for_board(
    all_comps: List[TeamComp],
    ds: SeasonDataset,
) -> Tuple[List[TeamComp], List[TeamComp]]:
    """Split unified deduplicated comps into (mainstream_hot_comps, niche_and_hero_aug_comps).

    Preserves 1-to-1 consistency with TopLeftOverlay's 热门榜 / 冷门专属 tabs and guarantees zero duplicates.
    """
    tier_ord = {"SS": 0, "S": 1, "A": 2, "B": 3, "C": 4, "D": 5}
    niche_pool: List[TeamComp] = []
    hot_pool: List[TeamComp] = []

    for c in all_comps:
        b = classify_comp_bucket(c)
        if b == "niche":
            niche_pool.append(c)
        else:
            hot_pool.append(c)

    def _rank_key(c: TeamComp) -> Tuple[int, int, float, int]:
        has_stats = 0 if (c.avg_rank is not None or c.source == "每日速报") else 1
        src_prio = {"胜率大盘": 0, "每日速报": 1, "表格导入": 2, "我的阵容": 3}.get(c.source, 4)
        sc = float(c.sort_score or 0.0)
        if c.source == "官方严选" and c.avg_rank is not None:
            sc = (
                (4.70 - c.avg_rank) * 28.0
                + ((c.win_rate or 12.0) - 12.0) * 0.25
                + min(10.0, (c.pick_rate or 0.0) * 1.15)
            )
        return (has_stats, tier_ord.get(c.tier, 4), -round(sc, 2), src_prio)

    hot_pool.sort(key=_rank_key)
    niche_pool.sort(
        key=lambda c: (
            0 if (c.avg_rank is not None or c.source == "每日速报") else 1,
            tier_ord.get(c.tier, 4),
            c.avg_rank if c.avg_rank is not None else (5.0 - float(c.sort_score or 0.0) * 0.05),
        )
    )

    def _dedup_list(items: List[TeamComp]) -> List[TeamComp]:
        kept: List[TeamComp] = []
        kept_sigs: List[Tuple[Set[str], Set[str]]] = []
        for c in items:
            # Canonical 40k clusters, daily hotfix comps & hero-augment comps are already deduplicated
            # by merge_and_deduplicate_comps — never drop distinct archetypes (e.g. 非主流·阿萝拉&梅尔 vs 爵士天使·凯尔&梅尔)!
            if "强化专属" in c.name or c.source in ("胜率大盘", "每日速报"):
                kept.append(c)
                uset = {m.champion_api for m in c.members if m.champion_api in ds.champions}
                carries = {m.champion_api for m in c.members if (m.is_carry or m.items) and m.champion_api in ds.champions}
                kept_sigs.append((uset, carries or set(list(uset)[:3])))
                continue
            uset = {m.champion_api for m in c.members if m.champion_api in ds.champions}
            carries = {m.champion_api for m in c.members if (m.is_carry or m.items) and m.champion_api in ds.champions}
            if not carries:
                carries = set(list(uset)[:3])
            is_dup = False
            for ku, kc in kept_sigs:
                inter = len(uset & ku)
                union = max(1, len(uset | ku))
                carry_overlap = bool(carries & kc)
                if (inter >= 6 and carry_overlap) or (inter / union >= 0.72 and carry_overlap):
                    is_dup = True
                    break
            if not is_dup:
                kept.append(c)
                kept_sigs.append((uset, carries))
        return kept

    return _dedup_list(hot_pool), _dedup_list(niche_pool)


class TierBoardDialog(QWidget):
    """Large (~72% screen) interactive S19 Comp + Augment Tier Board."""

    comp_selected = Signal(str)     # comp_id
    copy_code_requested = Signal(str)  # comp_id

    def __init__(
        self,
        ds: SeasonDataset,
        all_comps: List[TeamComp],
        img_cache: ImageCache,
        live_stats: Optional[LiveMetaStats] = None,
        anchor_rect: Optional[QRect] = None,
        initial_tab: int = 0,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.ds = ds
        self.all_comps = list(all_comps)
        self.img_cache = img_cache
        self.live_stats = live_stats or LiveMetaStats()
        self._drag_offset: Optional[QPoint] = None
        self._comp_mode = "main"  # "main" | "sleeper" | "all"
        self._aug_tier_filter = "全部"
        self._aug_rarity_filter = 0  # 0=all, 1=silver, 2=gold, 3=prismatic
        self._aug_stage_filter = "全部"  # "全部" | "2-1" | "3-2" | "4-2"

        self.main_comps, self.hero_comps = deduplicate_comps_for_board(self.all_comps, self.ds)
        self.live_spotlights = build_live_sleeper_spotlights(self.ds, self.live_stats, self.all_comps)

        self.setWindowFlags(
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

        # Size comfortably to ~74% width x ~78% height of game/screen area
        r = anchor_rect or QRect(0, 0, 1920, 1080)
        w = max(860, min(1480, int(r.width() * 0.74)))
        h = max(560, min(980, int(r.height() * 0.78)))
        self.resize(w, h)
        self.move(
            r.left() + max(16, (r.width() - w) // 2),
            r.top() + max(16, (r.height() - h) // 2),
        )

        self._build_ui()
        self.tabs.setCurrentIndex(initial_tab)
        self._rebuild_comp_board()
        self._rebuild_aug_board()

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        card = QFrame()
        card.setObjectName("PanelCard")
        card.setStyleSheet(
            "QFrame#PanelCard { background: rgba(11, 18, 28, 246); border: 1.5px solid #C8AA6E; border-radius: 10px; }"
        )
        lay = QVBoxLayout(card)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(10)

        # --- Top Draggable Header ---
        hdr = QHBoxLayout()
        title_txt = (
            f"🏆 TFT {self.ds.season_id.upper()} Meta Tier Board — Deduplicated Comps & Augments"
            if is_en()
            else f"🏆 云顶 {self.ds.season_id.upper()} 全阵容一图流 & 海克斯大榜（已自动去重）"
        )
        title = QLabel(title_txt)
        title.setCursor(Qt.CursorShape.SizeAllCursor)
        title.setStyleSheet("color: #FFE58F; font-size: 16px; font-weight: 800; border: none; background: transparent;")
        hdr.addWidget(title)

        upd_tag = self.live_stats.pc_updated_at or self.live_stats.updated_at or ""
        meta_lbl = QLabel(
            f"100% PC TFT Meta ({upd_tag}) · {len(self.main_comps)} Unique Comps"
            if is_en()
            else f"纯PC端游数据{(' · 更新于 ' + upd_tag) if upd_tag else ''} · {len(self.main_comps)} 套主流 + {len(self.live_spotlights)} 条速报"
        )
        meta_lbl.setStyleSheet("color: #8CA6BE; font-size: 11px; border: none; background: transparent;")
        hdr.addWidget(meta_lbl)
        hdr.addStretch()

        hint = QLabel("Esc 关闭" if not is_en() else "Press Esc to close")
        hint.setStyleSheet("color: #6E8296; font-size: 11px; border: none; background: transparent;")
        hdr.addWidget(hint)

        btn_close = QPushButton("×")
        btn_close.setFixedSize(28, 28)
        btn_close.setStyleSheet(
            "QPushButton { background: rgba(96,26,30,220); border: 1px solid #C65050; border-radius: 5px; "
            "color: #FFD6D6; font-size: 16px; font-weight: 800; }"
            "QPushButton:hover { background: rgba(165,42,48,245); color: #FFFFFF; }"
        )
        btn_close.clicked.connect(self.close)
        hdr.addWidget(btn_close)
        lay.addLayout(hdr)

        # --- Live Daily Pro Meta / Hotfix Banner (hot-reloaded from meta_live_guides.json) ---
        hf = getattr(self.live_stats, "hotfix_guides", None) or {}
        banner_txt = str(hf.get("summary_banner") or "").strip() if isinstance(hf, dict) else ""
        if banner_txt:
            b_frame = QFrame()
            b_frame.setStyleSheet(
                "QFrame { background: rgba(58, 38, 16, 225); border: 1px solid #E2A948; border-radius: 6px; }"
            )
            bh = QHBoxLayout(b_frame)
            bh.setContentsMargins(10, 6, 10, 6)
            bh.setSpacing(8)
            blbl = QLabel(banner_txt)
            blbl.setWordWrap(True)
            blbl.setStyleSheet("color: #FFF0C4; font-size: 12px; font-weight: 700; border: none; background: transparent;")
            bh.addWidget(blbl, 1)
            btn_go_pro = QPushButton("高手速报 / 避坑 →" if not is_en() else "Pro Meta →")
            btn_go_pro.setFixedHeight(24)
            btn_go_pro.setStyleSheet(
                "QPushButton { background: rgba(145, 76, 24, 235); border: 1px solid #FFBD66; border-radius: 4px; "
                "color: #FFF8E6; font-size: 11px; font-weight: 800; padding: 0 9px; }"
                "QPushButton:hover { background: rgba(182, 96, 30, 245); }"
            )
            btn_go_pro.clicked.connect(lambda: (self.tabs.setCurrentIndex(0), self._set_comp_mode("sleeper")))
            bh.addWidget(btn_go_pro)
            lay.addWidget(b_frame)

        # --- Main Tabs ---
        self.tabs = QTabWidget()
        self.tabs.setStyleSheet(
            "QTabWidget::pane { border: 1px solid #394C5F; border-radius: 6px; background: rgba(13, 21, 32, 220); }"
            "QTabBar::tab { background: rgba(20, 32, 46, 220); color: #B4C4D4; padding: 7px 18px; "
            "border: 1px solid #324456; border-bottom: none; border-top-left-radius: 6px; border-top-right-radius: 6px; "
            "font-size: 13px; font-weight: 700; margin-right: 4px; }"
            "QTabBar::tab:selected { background: rgba(34, 54, 74, 245); color: #FFE58F; border-color: #C8AA6E; }"
        )

        # === Tab 1: Deduplicated Comp Tier List ===
        tab_comp = QWidget()
        tc_lay = QVBoxLayout(tab_comp)
        tc_lay.setContentsMargins(10, 10, 10, 10)
        tc_lay.setSpacing(8)

        cbar = QHBoxLayout()
        cbar.setSpacing(6)
        self.comp_search = QLineEdit()
        self.comp_search.setPlaceholderText(
            "Search comp / unit / trait / condition (e.g. Vayne, Viego, Nasus)..."
            if is_en()
            else "搜索阵容 / 棋子 / 羁绊 / 前置条件（如 五杀、佛耶戈、狗头、凯南、离子火花）..."
        )
        self.comp_search.setFixedHeight(30)
        self.comp_search.textChanged.connect(self._rebuild_comp_board)
        cbar.addWidget(self.comp_search, 1)

        self._mode_btns: Dict[str, QPushButton] = {}
        mode_items = [
            ("main", "🏆 主流热门榜" if not is_en() else "🏆 Meta Comps"),
            ("sleeper", "🔥 高手速报 && 冷门专属" if not is_en() else "🔥 Pro Meta && Sleepers"),
            ("all", "📋 全部去重" if not is_en() else "📋 All Unique"),
        ]
        for mk, ml in mode_items:
            b = QPushButton(ml)
            b.setFixedHeight(30)
            b.setProperty("active", "true" if mk == "main" else "false")
            b.setStyleSheet(
                "QPushButton { background: rgba(22,36,50,225); border: 1px solid #4A5E73; border-radius: 5px; "
                "color: #D4DEE8; font-size: 12px; font-weight: 700; padding: 0 12px; }"
                "QPushButton[active='true'] { background: rgba(78,60,24,235); border-color: #E8C56E; color: #FFF2C2; }"
                "QPushButton:hover { border-color: #C8AA6E; }"
            )
            b.clicked.connect(lambda _=False, m=mk: self._set_comp_mode(m))
            cbar.addWidget(b)
            self._mode_btns[mk] = b
        tc_lay.addLayout(cbar)

        self.comp_scroll = QScrollArea()
        self.comp_scroll.setWidgetResizable(True)
        self.comp_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.comp_scroll.viewport().setStyleSheet("background: transparent;")
        self.comp_container = QWidget()
        self.comp_container.setStyleSheet("background: transparent;")
        self.comp_list_lay = QVBoxLayout(self.comp_container)
        self.comp_list_lay.setContentsMargins(2, 2, 6, 4)
        self.comp_list_lay.setSpacing(8)
        self.comp_scroll.setWidget(self.comp_container)
        tc_lay.addWidget(self.comp_scroll, 1)

        self.tabs.addTab(tab_comp, "🏆 全阵容一图流排行（去重）" if not is_en() else "🏆 Comp Tier List")

        # === Tab 2: Spacious Deduplicated Augment Tier List ===
        tab_aug = QWidget()
        ta_lay = QVBoxLayout(tab_aug)
        ta_lay.setContentsMargins(10, 10, 10, 10)
        ta_lay.setSpacing(8)

        abar = QHBoxLayout()
        abar.setSpacing(5)
        self.aug_search = QLineEdit()
        self.aug_search.setPlaceholderText(
            "Search Augment name or effect..."
            if is_en()
            else "搜索海克斯名称或效果（如 凯南、夜空、莲花、五杀、经济、D牌）..."
        )
        self.aug_search.setFixedHeight(30)
        self.aug_search.textChanged.connect(self._rebuild_aug_board)
        abar.addWidget(self.aug_search, 1)

        self._aug_tier_btns: Dict[str, QPushButton] = {}
        for tkey in ("全部", "S", "A", "B", "C", "D"):
            b = QPushButton("All" if (is_en() and tkey == "全部") else tkey)
            b.setFixedHeight(28)
            b.setProperty("active", "true" if tkey == "全部" else "false")
            b.setStyleSheet(
                "QPushButton { background: rgba(22,36,50,225); border: 1px solid #4A5E73; border-radius: 4px; "
                "color: #D4DEE8; font-size: 11px; font-weight: 700; padding: 0 9px; }"
                "QPushButton[active='true'] { background: rgba(78,60,24,235); border-color: #E8C56E; color: #FFF2C2; }"
            )
            b.clicked.connect(lambda _=False, tk=tkey: self._set_aug_tier(tk))
            abar.addWidget(b)
            self._aug_tier_btns[tkey] = b

        self._aug_stage_btns: Dict[str, QPushButton] = {}
        for skey, slbl in (("全部", "全阶段"), ("2-1", "2-1"), ("3-2", "3-2"), ("4-2", "4-2")):
            b = QPushButton("All" if (is_en() and skey == "全部") else slbl)
            b.setFixedHeight(28)
            b.setProperty("active", "true" if skey == "全部" else "false")
            b.setStyleSheet(
                "QPushButton { background: rgba(22,34,46,225); border: 1px solid #455B6E; border-radius: 4px; "
                "color: #BFE6D4; font-size: 11px; font-weight: 700; padding: 0 8px; }"
                "QPushButton[active='true'] { background: rgba(28,74,56,235); border-color: #52E09B; color: #ECFFF5; }"
            )
            b.clicked.connect(lambda _=False, sv=skey: self._set_aug_stage(sv))
            abar.addWidget(b)
            self._aug_stage_btns[skey] = b

        self._aug_rar_btns: Dict[int, QPushButton] = {}
        for rk, rl in ((0, "全阶"), (1, "白银"), (2, "黄金"), (3, "棱彩")):
            b = QPushButton(rl)
            b.setFixedHeight(28)
            b.setProperty("active", "true" if rk == 0 else "false")
            b.setStyleSheet(
                "QPushButton { background: rgba(20,30,44,225); border: 1px solid #45586C; border-radius: 4px; "
                "color: #C2D4E6; font-size: 11px; font-weight: 700; padding: 0 8px; }"
                "QPushButton[active='true'] { background: rgba(40,68,94,235); border-color: #7CC8FF; color: #FFFFFF; }"
            )
            b.clicked.connect(lambda _=False, r_v=rk: self._set_aug_rarity(r_v))
            abar.addWidget(b)
            self._aug_rar_btns[rk] = b
        ta_lay.addLayout(abar)

        self.aug_scroll = QScrollArea()
        self.aug_scroll.setWidgetResizable(True)
        self.aug_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.aug_scroll.viewport().setStyleSheet("background: transparent;")
        self.aug_container = QWidget()
        self.aug_container.setStyleSheet("background: transparent;")
        self.aug_list_lay = QVBoxLayout(self.aug_container)
        self.aug_list_lay.setContentsMargins(2, 2, 6, 4)
        self.aug_list_lay.setSpacing(6)
        self.aug_scroll.setWidget(self.aug_container)
        ta_lay.addWidget(self.aug_scroll, 1)

        self.tabs.addTab(tab_aug, "✨ 全海克斯排行大榜（去重）" if not is_en() else "✨ Augment Tier List")

        lay.addWidget(self.tabs, 1)
        outer.addWidget(card)

    def _clear_lay(self, layout: QVBoxLayout) -> None:
        while layout.count():
            it = layout.takeAt(0)
            w = it.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()

    def _set_comp_mode(self, mode: str) -> None:
        self._comp_mode = mode
        for mk, b in self._mode_btns.items():
            b.setProperty("active", "true" if mk == mode else "false")
            b.style().unpolish(b)
            b.style().polish(b)
        self._rebuild_comp_board()

    def _set_aug_tier(self, tk: str) -> None:
        self._aug_tier_filter = tk
        for k, b in self._aug_tier_btns.items():
            b.setProperty("active", "true" if k == tk else "false")
            b.style().unpolish(b)
            b.style().polish(b)
        self._rebuild_aug_board()

    def _set_aug_rarity(self, rk: int) -> None:
        self._aug_rarity_filter = rk
        for k, b in self._aug_rar_btns.items():
            b.setProperty("active", "true" if k == rk else "false")
            b.style().unpolish(b)
            b.style().polish(b)
        self._rebuild_aug_board()

    def _set_aug_stage(self, sv: str) -> None:
        self._aug_stage_filter = sv
        for k, b in self._aug_stage_btns.items():
            b.setProperty("active", "true" if k == sv else "false")
            b.style().unpolish(b)
            b.style().polish(b)
        self._rebuild_aug_board()

    def _find_comp_by_hint(self, hint: str) -> Optional[TeamComp]:
        if not hint:
            return None
        for c in self.all_comps:
            if hint in c.name:
                return c
        # Fallback: match member champion display name (e.g. 莎弥拉 / 贾克斯 / 娑娜)
        for c in self.main_comps + self.all_comps:
            for m in c.members:
                ch = self.ds.champions.get(m.champion_api)
                if ch and (hint == ch.display_name or hint in ch.display_name):
                    return c
        return None

    def _make_spotlight_card(self, sp: Dict[str, str]) -> QFrame:
        tag_str = str(sp.get("tag") or "")
        is_warn = "避坑" in tag_str or "⚠" in tag_str
        box = QFrame()
        if is_warn:
            box.setStyleSheet(
                "QFrame { background: rgba(54, 20, 24, 232); border: 1px solid #E06C60; border-radius: 7px; }"
            )
        else:
            box.setStyleSheet(
                "QFrame { background: rgba(34, 28, 18, 228); border: 1px solid #D9A84E; border-radius: 7px; }"
            )
        v = QVBoxLayout(box)
        v.setContentsMargins(12, 9, 12, 9)
        v.setSpacing(5)

        top = QHBoxLayout()
        tag = QLabel(tag_str)
        if is_warn:
            tag.setStyleSheet(
                "background: rgba(168, 38, 42, 240); border: 1px solid #FF8A80; border-radius: 4px; "
                "color: #FFF0F0; font-size: 11px; font-weight: 800; padding: 2px 7px;"
            )
        else:
            tag.setStyleSheet(
                "background: rgba(155, 62, 22, 235); border: 1px solid #FF9A4D; border-radius: 4px; "
                "color: #FFF2D6; font-size: 11px; font-weight: 800; padding: 2px 7px;"
            )
        top.addWidget(tag)

        ttl = QLabel(sp["title"])
        ttl.setStyleSheet("color: #FFE58F; font-size: 14px; font-weight: 800; border: none; background: transparent;")
        top.addWidget(ttl)

        st = QLabel(sp["stats"])
        st.setStyleSheet("color: #88E5FF; font-size: 12px; font-weight: 700; border: none; background: transparent;")
        top.addWidget(st)
        top.addStretch()

        matched = self._find_comp_by_hint(sp.get("search_comp", ""))
        if matched is not None:
            btn_use = QPushButton("▶ 选用关联阵容" if not is_en() else "▶ Select Comp")
            btn_use.setFixedHeight(25)
            btn_use.setStyleSheet(
                "QPushButton { background: rgba(38, 76, 56, 235); border: 1px solid #6EDB9B; border-radius: 4px; "
                "color: #E8FFF0; font-size: 11px; font-weight: 700; padding: 0 10px; }"
                "QPushButton:hover { background: rgba(54, 110, 80, 245); }"
            )
            cid = matched.comp_id
            btn_use.clicked.connect(lambda _=False, c_id=cid: self._select_and_close(c_id))
            top.addWidget(btn_use)
        v.addLayout(top)

        pre = QLabel(f"🎯 前置条件：{sp['precondition']}")
        pre.setWordWrap(True)
        pre.setStyleSheet("color: #FFD584; font-size: 12px; font-weight: 700; border: none; background: transparent;")
        v.addWidget(pre)

        gd = QLabel(f"📖 简明玩法：{sp['guide']}")
        gd.setWordWrap(True)
        gd.setStyleSheet("color: #DCE6F0; font-size: 12px; border: none; background: transparent;")
        v.addWidget(gd)
        return box

    def _make_comp_card(self, rank_idx: int, comp: TeamComp) -> QFrame:
        fg, bg = TIER_COLORS.get(comp.tier, ("#D0D7DE", "#24303B"))
        bd = fg
        card = QFrame()
        card.setStyleSheet(
            "QFrame { background: rgba(18, 29, 42, 232); border: 1px solid #354A60; border-radius: 7px; }"
            "QFrame:hover { border-color: #C8AA6E; background: rgba(24, 38, 54, 242); }"
        )
        v = QVBoxLayout(card)
        v.setContentsMargins(12, 9, 12, 9)
        v.setSpacing(6)

        # Row 1: Rank + Tier + Name + Live Stats + Action Buttons
        r1 = QHBoxLayout()
        r1.setSpacing(8)

        rk = QLabel(f"#{rank_idx}")
        rk.setFixedWidth(28)
        rk.setStyleSheet("color: #8EA4B8; font-size: 12px; font-weight: 800; border: none; background: transparent;")
        r1.addWidget(rk)

        tb = QLabel(comp.tier)
        tb.setFixedSize(34, 22)
        tb.setAlignment(Qt.AlignmentFlag.AlignCenter)
        tb.setStyleSheet(
            f"background: {bg}; color: {fg}; border: 1px solid {bd}; border-radius: 4px; font-size: 12px; font-weight: 900;"
        )
        r1.addWidget(tb)

        nm = QLabel(_clean_display_name(comp.name))
        nm.setStyleSheet("color: #FFF6E0; font-size: 14px; font-weight: 800; border: none; background: transparent;")
        r1.addWidget(nm)

        if comp.avg_rank is not None:
            t4 = f"{comp.top4_rate:.1f}%" if comp.top4_rate is not None else "-"
            wr = f"{comp.win_rate:.1f}%" if comp.win_rate is not None else "-"
            pr = f" · 出场 {comp.pick_rate:.1f}%" if comp.pick_rate is not None else ""
            st_lbl = QLabel(f"前四 {t4} · 吃鸡 {wr} · 均排 {comp.avg_rank:.2f}{pr}")
            st_lbl.setStyleSheet("color: #82DBFF; font-size: 12px; font-weight: 700; border: none; background: transparent;")
            r1.addWidget(st_lbl)

        r1.addStretch()

        btn_code = QPushButton("📋 小队码" if not is_en() else "📋 Copy Code")
        btn_code.setFixedHeight(26)
        btn_code.setStyleSheet(
            "QPushButton { background: rgba(26, 44, 62, 230); border: 1px solid #6A8FB0; border-radius: 4px; "
            "color: #DDF0FF; font-size: 11px; font-weight: 700; padding: 0 9px; }"
            "QPushButton:hover { background: rgba(40, 68, 94, 245); border-color: #9DD2FF; }"
        )
        btn_code.clicked.connect(lambda _=False, cid=comp.comp_id: self.copy_code_requested.emit(cid))
        r1.addWidget(btn_code)

        btn_use = QPushButton("▶ 选用阵容" if not is_en() else "▶ Select")
        btn_use.setFixedHeight(26)
        btn_use.setStyleSheet(
            "QPushButton { background: rgba(42, 86, 58, 235); border: 1px solid #72E09B; border-radius: 4px; "
            "color: #EEFFF4; font-size: 11px; font-weight: 800; padding: 0 11px; }"
            "QPushButton:hover { background: rgba(58, 118, 80, 245); }"
        )
        btn_use.clicked.connect(lambda _=False, cid=comp.comp_id: self._select_and_close(cid))
        r1.addWidget(btn_use)
        v.addLayout(r1)

        # Row 2: Full Champion Strip + Main Carry Core Items
        r2 = QHBoxLayout()
        r2.setSpacing(4)
        for m in comp.members[:10]:
            ch = self.ds.champions.get(m.champion_api)
            if not ch:
                continue
            r2.addWidget(
                ChampionTileWidget(
                    ch,
                    self.img_cache,
                    size=38,
                    is_three_star=m.is_three_star,
                    is_carry=m.is_carry,
                    show_name=True,
                )
            )
        # Main carry BIS items preview
        carries_with_items = [m for m in comp.members if m.items][:2]
        if carries_with_items:
            sep = QFrame()
            sep.setFrameShape(QFrame.Shape.VLine)
            sep.setStyleSheet("color: #3D5268;")
            r2.addWidget(sep)
            for cm in carries_with_items:
                ch = self.ds.champions.get(cm.champion_api)
                if not ch:
                    continue
                col_i = QVBoxLayout()
                col_i.setSpacing(2)
                cl = QLabel(f"{ch.display_name} 核心装")
                cl.setStyleSheet("color: #C8AA6E; font-size: 10px; font-weight: 700; border: none; background: transparent;")
                col_i.addWidget(cl)
                irow = QHBoxLayout()
                irow.setSpacing(3)
                for eapi in cm.items[:3]:
                    eq = self.ds.equips.get(eapi)
                    if eq:
                        irow.addWidget(ItemIconWidget(eq.image_url, self.img_cache, 24, "#C8AA6E", f"{eq.name}\n{eq.effect}"))
                col_i.addLayout(irow)
                r2.addLayout(col_i)
        r2.addStretch()
        v.addLayout(r2)

        # Row 3: Concrete Entry Precondition (前置条件)
        pre_txt = get_comp_precondition(comp, self.ds, self.live_stats)
        pre_lbl = QLabel(f"🎯 前置条件：{pre_txt}")
        pre_lbl.setWordWrap(True)
        pre_lbl.setStyleSheet(
            "color: #FFD782; background: rgba(62, 46, 18, 130); border: 1px solid rgba(200, 170, 110, 90); "
            "border-radius: 4px; padding: 4px 8px; font-size: 12px; font-weight: 700;"
        )
        v.addWidget(pre_lbl)

        # Row 4: Concise Operation Guide (简明教学)
        guide_parts = []
        if comp.early_info:
            guide_parts.append(f"前期：{comp.early_info.strip()}")
        if comp.d_time:
            guide_parts.append(f"节奏：{comp.d_time.strip()}")
        if guide_parts:
            gd_lbl = QLabel("📖 " + "  |  ".join(guide_parts))
            gd_lbl.setWordWrap(True)
            gd_lbl.setStyleSheet("color: #D2DFEC; font-size: 11.5px; border: none; background: transparent;")
            v.addWidget(gd_lbl)

        return card

    def _rebuild_comp_board(self) -> None:
        self._clear_lay(self.comp_list_lay)
        kws = [k.strip().lower() for k in self.comp_search.text().split() if k.strip()]

        # Show Sleeper Spotlights prominently in "sleeper" mode (or matching search in "all")
        if self._comp_mode in ("sleeper", "all"):
            sec_sp = QLabel("🔥 版本冷门强势 & 神器战神 & 高胜率专属强化（实测大数据精选）")
            sec_sp.setStyleSheet("color: #FFAE66; font-size: 13px; font-weight: 800; border: none; background: transparent;")
            matched_sp = [
                sp for sp in self.live_spotlights
                if not kws or all(kw in f"{sp['title']} {sp['precondition']} {sp['guide']} {sp['stats']}".lower() for kw in kws)
            ]
            if matched_sp:
                self.comp_list_lay.addWidget(sec_sp)
                for sp in matched_sp:
                    self.comp_list_lay.addWidget(self._make_spotlight_card(sp))

        if self._comp_mode == "main":
            pool = self.main_comps
        elif self._comp_mode == "sleeper":
            pool = self.hero_comps
        else:
            pool = self.main_comps + self.hero_comps

        shown = 0
        for comp in pool:
            if kws:
                pre_txt = get_comp_precondition(comp, self.ds, self.live_stats)
                hay_parts = [comp.name.lower(), pre_txt.lower(), comp.early_info.lower(), comp.d_time.lower()]
                for m in comp.members:
                    ch = self.ds.champions.get(m.champion_api)
                    if ch:
                        hay_parts.append(ch.display_name.lower())
                        hay_parts.append(ch.en_name.lower())
                        hay_parts.extend(tr.lower() for tr in ch.all_traits)
                hay = " ".join(hay_parts)
                from data.comp_guides import matches_comp_keywords
                if not matches_comp_keywords(hay, kws):
                    continue
            shown += 1
            self.comp_list_lay.addWidget(self._make_comp_card(shown, comp))

        if shown == 0 and self.comp_list_lay.count() == 0:
            empty = QLabel("没有匹配的阵容，换个关键词试试。")
            empty.setStyleSheet("color: #8EA4B8; font-size: 13px; padding: 20px;")
            self.comp_list_lay.addWidget(empty)
        self.comp_list_lay.addStretch()

    def _rebuild_aug_board(self) -> None:
        self._clear_lay(self.aug_list_lay)
        kws = [k.strip().lower() for k in self.aug_search.text().split() if k.strip()]

        # Deduplicate augments by normalized name (stripping trailing "+" duplicates)
        seen_base: Set[str] = set()
        rows: List[Tuple[int, int, str, Augment, object]] = []
        tier_ord = {"SS": 0, "S": 1, "A": 2, "B": 3, "C": 4, "D": 5}
        stg_filter = self._aug_stage_filter

        # Prefer base (non-Plus/Minus) variants first when deduplicating same-name PC augments
        sorted_augs = sorted(
            self.ds.augments.values(),
            key=lambda x: (1 if (x.name.endswith("+") or "Plus" in (x.api_name or "") or "Minus" in (x.api_name or "")) else 0, len(x.api_name or ""), len(x.name)),
        )
        for a in sorted_augs:
            base = a.name.rstrip("+").strip()
            if base in seen_base:
                continue
            if self._aug_rarity_filter and a.tier != self._aug_rarity_filter:
                continue
            st = lookup_live_augment_stat(a, self.live_stats)
            if not st or not st.tier:
                continue
            stage_tiers = getattr(st, "stage_tiers", None) or {}
            if stg_filter != "全部":
                if stg_filter not in stage_tiers:
                    continue
                disp_tier = stage_tiers[stg_filter]
            else:
                disp_tier = st.tier
            if self._aug_tier_filter != "全部" and disp_tier != self._aug_tier_filter:
                continue
            if kws:
                hay = f"{a.name} {a.en_name} {a.description} {disp_tier} {st.stage_summary}".lower()
                if not all(kw in hay for kw in kws):
                    continue
            seen_base.add(base)
            rank_in_t = int(getattr(st, "rank_in_tier", 999))
            rows.append((tier_ord.get(disp_tier, 5), rank_in_t, disp_tier, a, st))

        rows.sort(key=lambda x: (x[0], x[1], x[3].name))

        # Tactical condition warnings surfaced directly on the Augment Tier Board
        _warn_notes = {
            "金蛋": "⚠️【4-2强延时0战力】仅 70+ 血稳锁血顺风局敢拿，残血极易未孵化速八！",
            "冲进舞池": "⚠️【限 6护卫/舞者等前排主C】仅前 2 排吃双攻加成，后排C吃不到（19.2 还将由 3%→2.5%/秒）！",
            "高塔": "💡【端游过渡前排】白银假人+4秒5%真伤，端游后期快节奏易秒融，非缺前排不建议高优拿。",
            "Drop": "⚠️【12秒延迟爆发·吃前排】需硬前排拖满 12 秒才吃满回血+真伤，脆皮阵慎拿！",
            "Drop II": "⚠️【12秒延迟爆发·吃前排】需硬前排拖满 12 秒才吃满回血+真伤，脆皮阵慎拿！",
            "男爵幻域": "⚠️【8秒持久战·配硬前排】送1件随机坦装，8秒后每秒全队+4%双攻；配6护卫/爵士95/牛头阿萝拉强！",
            "飞升": "⚠️【12秒持久战】前排能拖过 12 秒才吃满增伤，脆皮爆发阵慎拿！",
            "武者之心，灭而后生": "⚠️【需连输3场·看血量】仅高血量(60+血)敢吃连败时拿！",
            "后期专家": "⚠️【延时经济】9级才给27金，前期全程白板，仅稳上9局可拿。",
            "不侦察，不变阵": "⚠️【锁棋盘】上场不可出售/下场，仅2-1天胡赌阵骨架时强！",
        }

        rarity_labels = {1: ("白银", "#C8D4E0"), 2: ("黄金", "#FFD666"), 3: ("棱彩", "#D89EFF")}
        for idx_r, (_, _, disp_tier, aug, st) in enumerate(rows[:200], 1):
            fg, bg = TIER_COLORS.get(disp_tier, ("#D0D7DE", "#24303B"))
            bd = fg
            card = QFrame()
            card.setStyleSheet(
                "QFrame { background: rgba(18, 29, 42, 228); border: 1px solid #30455A; border-radius: 6px; }"
                "QFrame:hover { border-color: #C8AA6E; }"
            )
            h = QHBoxLayout(card)
            h.setContentsMargins(10, 6, 10, 6)
            h.setSpacing(10)

            rk = QLabel(f"#{idx_r}")
            rk.setFixedWidth(32)
            rk.setStyleSheet("color: #7D94A8; font-size: 11px; font-weight: 800; border: none; background: transparent;")
            h.addWidget(rk)

            tb = QLabel(disp_tier)
            tb.setFixedSize(32, 22)
            tb.setAlignment(Qt.AlignmentFlag.AlignCenter)
            tb.setStyleSheet(
                f"background: {bg}; color: {fg}; border: 1px solid {bd}; border-radius: 4px; font-size: 12px; font-weight: 900;"
            )
            h.addWidget(tb)

            h.addWidget(ItemIconWidget(aug.image_url, self.img_cache, 30, bd, aug.description))

            info = QVBoxLayout()
            info.setSpacing(2)
            top_l = QHBoxLayout()
            top_l.setSpacing(8)
            nl = QLabel(aug.label())
            nl.setStyleSheet("color: #FFF5DE; font-size: 13px; font-weight: 800; border: none; background: transparent;")
            top_l.addWidget(nl)

            r_txt, r_col = rarity_labels.get(aug.tier, ("海克斯", "#B0C4D8"))
            rl = QLabel(r_txt)
            rl.setStyleSheet(f"color: {r_col}; font-size: 10px; font-weight: 700; border: none; background: transparent;")
            top_l.addWidget(rl)

            if st.avg_placement is not None and st.samples > 0:
                stat_txt = (
                    f"前四 {st.top4_rate:.1f}% · 吃鸡 {st.win_rate:.1f}% · 均排 {st.avg_placement:.2f} · {st.samples:,}场"
                    + (f" · {st.stage_summary}" if st.stage_summary else "")
                )
            else:
                stg_txt = st.stage_summary or f"综合:{disp_tier}"
                stat_txt = (
                    f"PC Tierlist (TFTAcademy): {stg_txt}"
                    if is_en() else
                    f"PC端游分阶段：{stg_txt} · TFTAcademy 世界冠军榜"
                )
            stat_l = QLabel(stat_txt)
            stat_l.setStyleSheet("color: #82DBFF; font-size: 11.5px; font-weight: 700; border: none; background: transparent;")
            top_l.addWidget(stat_l)
            top_l.addStretch()
            info.addLayout(top_l)

            warn_txt = _warn_notes.get(aug.name) or _warn_notes.get(aug.name.rstrip("+").strip())
            if warn_txt:
                wl = QLabel(warn_txt)
                wl.setWordWrap(True)
                wl.setStyleSheet("color: #FFAD66; font-size: 11px; font-weight: 700; border: none; background: transparent;")
                info.addWidget(wl)

            desc = QLabel(aug.description.replace("\n", " "))
            desc.setWordWrap(True)
            desc.setStyleSheet("color: #BCCAD8; font-size: 11px; border: none; background: transparent;")
            info.addWidget(desc)

            h.addLayout(info, 1)
            self.aug_list_lay.addWidget(card)

        self.aug_list_lay.addStretch()

    def _select_and_close(self, comp_id: str) -> None:
        self.comp_selected.emit(comp_id)
        self.close()

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.close()
            return
        super().keyPressEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and event.position().y() <= 48:
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._drag_offset is not None and (event.buttons() & Qt.MouseButton.LeftButton):
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        self._drag_offset = None
        super().mouseReleaseEvent(event)
