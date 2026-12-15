"""Interactive dialogs: TempChampionDialog, EmblemChartDialog, CustomCompDialog, SettingsDialog."""
from __future__ import annotations

import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSlider,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from data.image_cache import ImageCache
from data.live_stats import LiveItemStat, LiveMetaStats
from data.official_fetcher import decode_team_planner_code, sort_comp_members
from data.safe_url import safe_open_url
from data.sheet_importer import parse_sheet_or_codes
from i18n import is_en, t
from models import Champion, CompMember, Equip, SeasonDataset, TeamComp
from ui.theme import TIER_COLORS
from ui.widgets import ChampionTileWidget, ChampionTooltipCard, ItemIconWidget


def _lookup_live_item(live_stats: Optional[LiveMetaStats], eq: Equip) -> Optional[LiveItemStat]:
    if not live_stats or (not live_stats.items_by_api and not live_stats.items_by_name):
        return None
    if eq.api_name and eq.api_name in live_stats.items_by_api:
        return live_stats.items_by_api[eq.api_name]
    st = live_stats.items_by_name.get(eq.name)
    if st is not None:
        return st
    if eq.item_type == "3" or "光明" in eq.name:
        alt = eq.name.replace("光明版", "光明") if "光明版" in eq.name else eq.name.replace("光明", "光明版", 1)
        st = live_stats.items_by_name.get(alt)
        if st is not None:
            return st
    if eq.item_type == "5" or eq.is_emblem:
        st = live_stats.items_by_name.get(eq.name.replace("音乐", ""))
        if st is not None:
            return st
    return None


def _make_small_tier_badge(tier: str) -> QLabel:
    fg, bg = TIER_COLORS.get(tier, ("#D0D7DE", "#1E252D"))
    lbl = QLabel(tier)
    lbl.setFixedSize(24, 18)
    lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
    lbl.setStyleSheet(
        f"background: {bg}; color: {fg}; border: 1px solid {fg}; "
        "border-radius: 3px; font-weight: 800; font-size: 10px;"
    )
    return lbl


class TempChampionDialog(QDialog):
    """Right-click modal picker to add/remove temporary champions for the current match."""

    temp_changed = Signal(list)  # list of temp champion api_names

    def __init__(
        self,
        ds: SeasonDataset,
        img_cache: ImageCache,
        temp_apis: List[str],
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.ds = ds
        self.img_cache = img_cache
        self.selected_temp: List[str] = list(temp_apis)
        self._cost_filter = 0       # 0 = all, 1..5, 99 = unlockables only
        self.champ_tooltip = ChampionTooltipCard(self.img_cache)

        self.setWindowTitle("临时成员 — 点击添加或取消（切换阵容自动重置）")
        self.setWindowFlags(
            Qt.WindowType.Tool
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowCloseButtonHint
        )
        self.resize(620, 470)

        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(8)

        # Top filter row
        top = QHBoxLayout()
        top.setSpacing(5)
        self._filter_btns: Dict[int, QPushButton] = {}
        for code, lbl in (
            (0, "全部"),
            (1, "1费"),
            (2, "2费"),
            (3, "3费"),
            (4, "4费"),
            (5, "5费+"),
            (99, "🔒仅解锁"),
        ):
            b = QPushButton(lbl)
            b.setFixedHeight(26)
            b.setProperty("active", "true" if code == 0 else "false")
            b.clicked.connect(lambda _=False, c=code: self._set_cost(c))
            top.addWidget(b)
            self._filter_btns[code] = b

        top.addStretch()
        btn_clear = QPushButton("清空临时")
        btn_clear.setFixedHeight(26)
        btn_clear.clicked.connect(self._clear_all)
        top.addWidget(btn_clear)
        root.addLayout(top)

        # Search bar
        self.search = QLineEdit()
        self.search.setPlaceholderText("搜索英雄名或羁绊（如：扎克 / 泽丽 / K/DA / 迅击）")
        self.search.textChanged.connect(self._rebuild_grid)
        root.addWidget(self.search)

        # Scrollable champion grid
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.viewport().setStyleSheet("background: transparent;")
        self.grid_wrap = QWidget()
        self.grid_wrap.setObjectName("ScrollContent")
        self.grid = QGridLayout(self.grid_wrap)
        self.grid.setContentsMargins(4, 4, 4, 4)
        self.grid.setSpacing(6)
        scroll.setWidget(self.grid_wrap)
        root.addWidget(scroll, 1)

        self.lbl_status = QLabel()
        self.lbl_status.setStyleSheet("color: #9DD6FF; font-size: 11px;")
        root.addWidget(self.lbl_status)

        self._rebuild_grid()

    def _set_cost(self, c: int) -> None:
        self._cost_filter = c
        for k, b in self._filter_btns.items():
            b.setProperty("active", "true" if k == c else "false")
            b.style().unpolish(b)
            b.style().polish(b)
        self._rebuild_grid()

    def _clear_all(self) -> None:
        self.selected_temp.clear()
        self.temp_changed.emit(list(self.selected_temp))
        self._rebuild_grid()

    def _toggle_champ(self, api: str) -> None:
        if api in self.selected_temp:
            self.selected_temp.remove(api)
        else:
            self.selected_temp.append(api)
        self.temp_changed.emit(list(self.selected_temp))
        self._rebuild_grid()

    def _rebuild_grid(self) -> None:
        while self.grid.count():
            it = self.grid.takeAt(0)
            w = it.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()

        kw = self.search.text().strip().lower()
        champs = sorted(
            self.ds.champions.values(),
            key=lambda c: (c.cost, 0 if c.is_unlockable else 1, c.display_name),
        )
        filtered: List[Champion] = []
        for ch in champs:
            if self._cost_filter == 99 and not ch.is_unlockable:
                continue
            elif 1 <= self._cost_filter <= 4 and ch.cost != self._cost_filter:
                continue
            elif self._cost_filter == 5 and ch.cost < 5:
                continue
            if kw:
                hay = f"{ch.display_name} {' '.join(ch.all_traits)}".lower()
                if kw not in hay:
                    continue
            filtered.append(ch)

        cols = 9
        for idx, ch in enumerate(filtered):
            is_sel = ch.api_name in self.selected_temp
            tile = ChampionTileWidget(
                ch,
                self.img_cache,
                size=56,
                is_temp=is_sel,
                selected=is_sel,
                show_name=True,
            )
            tile.left_clicked.connect(self._toggle_champ)
            tile.hovered.connect(
                lambda api, pos: self.champ_tooltip.show_champion(
                    self.ds.champions[api], pos, self.ds, show_action_hint=False
                )
            )
            tile.unhovered.connect(self.champ_tooltip.hide)
            self.grid.addWidget(tile, idx // cols, idx % cols)

        names = [
            self.ds.champions[a].display_name
            for a in self.selected_temp
            if a in self.ds.champions
        ]
        self.lbl_status.setText(
            f"已添加临时成员（{len(names)}）：{'、'.join(names)}" if names else "当前未添加临时成员（点击上方任意弈子即可添加）"
        )

    def closeEvent(self, event) -> None:
        self.champ_tooltip.hide()
        super().closeEvent(event)


class EmblemChartDialog(QDialog):
    """Visual crafting reference for all S19 Spatula & Frying Pan emblems and crowns."""

    def __init__(
        self,
        ds: SeasonDataset,
        img_cache: ImageCache,
        live_stats: Optional[LiveMetaStats] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.ds = ds
        self.img_cache = img_cache
        self.live_stats = live_stats

        self.setWindowTitle(
            f"{ds.season_id.upper()} Emblem Recipes & Live Rankings"
            if is_en() else
            f"{ds.season_id.upper()} 转职合成表与纹章实时排名（金铲铲 / 金锅锅）"
        )
        self.setWindowFlags(
            Qt.WindowType.Tool
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowCloseButtonHint
        )
        self.resize(780, 540)

        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(8)

        # Compact S19 3-Emblem / Trainer Golem Encounter Quick Strategy Banner
        golem_box = QFrame()
        golem_box.setStyleSheet(
            "QFrame { background: rgba(28, 39, 54, 235); border: 1px solid #C8AA6E; border-radius: 5px; }"
        )
        gl = QVBoxLayout(golem_box)
        gl.setContentsMargins(9, 6, 9, 6)
        gl.setSpacing(2)
        g_title = QLabel(
            "🎲 3-Emblem / Trainer Golem Portal Guide"
            if is_en() else
            "🎲 三纹章 / 训练师魔像城邦速查指南（开局直接照抄）"
        )
        g_title.setStyleSheet("color: #F5D68E; font-weight: 800; font-size: 12px; border: none; background: transparent;")
        g_body = QLabel(
            "① Best Default Cap: Jazz 95 / Smeech (Golem's 3 emblems count toward 9 active traits → near-free Lv9 Smeech unlock!). "
            "② High-Cap Spikes: Pentakill→7-Pentakill Kayle/Morde · K/DA→15★ K/DA Eve · Spark→7-Spark Jinx/Gwen · Guardian→6-Guard Jax · "
            "SS Splash Emblems (Avg 3.46–3.61): Dancer/Headliner/Choreo/Swift/Mage/Juggernaut. "
            "③ Trap: Never force all 3 emblems if 1 is junk — build around 1–2 core emblems and use the 3rd to unlock Smeech!"
            if is_en() else
            "① 首选通用天花板：爵士95解史密奇（魔像自带 3 个纹章直接计入 9 羁绊，9 级少换 2~3 张卡白嫖史密奇 + 吃满爵士血量增伤！首推爵士天使 / 古典烬）\n"
            "② 质变高羁绊纹章：五杀转→7五杀凯尔铁男 ｜ K/DA转→15星K/DA伊芙琳 ｜ 离子转→7离子金克丝格温 ｜ 护卫转→6护卫贾克斯 ｜ SS泛用纹章（均排3.46~3.61）：舞者/主唱/编舞/制作人/迅击/法师/主宰\n"
            "③ 避坑提醒：千万别硬把魔像 3 个垃圾纹章全塞进一套阵拼成四不像！只围绕 1~2 个高胜核心纹章搭主干，第 3 个留着 9 级凑 9 羁绊解锁史密奇即可！"
        )
        g_body.setWordWrap(True)
        g_body.setStyleSheet("color: #D7E6F5; font-size: 11px; border: none; background: transparent;")
        gl.addWidget(g_title)
        gl.addWidget(g_body)
        root.addWidget(golem_box)

        self.search = QLineEdit()
        self.search.setPlaceholderText(
            "Search emblems, traits, or components..."
            if is_en() else
            "搜索转职名称、羁绊或散件（如：金铲铲 / 金锅锅 / 法师 / 护卫）"
        )
        self.search.textChanged.connect(self._rebuild)
        root.addWidget(self.search)

        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll.viewport().setStyleSheet("background: transparent;")
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.wrap = QWidget()
        self.wrap.setObjectName("ScrollContent")
        self.grid = QGridLayout(self.wrap)
        self.grid.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        self.grid.setContentsMargins(2, 2, 4, 2)
        self.grid.setSpacing(6)
        self._scroll.setWidget(self.wrap)
        root.addWidget(self._scroll, 1)

        self._rebuild()

    def _emblem_fit_comps(self, eq: Equip) -> List[str]:
        """Return top 2-3 S19 comp names that actually play this emblem's trait."""
        if not eq.trait_api_id:
            return []
        hits: List[Tuple[int, str]] = []
        seen: Set[str] = set()
        for c in self.ds.comps:
            if "[慎玩陷阱]" in (c.name or "") or "[版本陷阱]" in (c.name or ""):
                continue
            cnt = sum(
                1 for m in c.members
                if m.champion_api in self.ds.champions
                and eq.trait_api_id in self.ds.champions[m.champion_api].all_trait_ids
            )
            if cnt >= 2:
                short_nm = c.name.split("[")[0].strip()[:12]
                if short_nm and short_nm not in seen:
                    hits.append((cnt, short_nm))
                    seen.add(short_nm)
        hits.sort(key=lambda x: x[0], reverse=True)
        return [nm for _, nm in hits[:3]]

    def _rebuild(self) -> None:
        while self.grid.count():
            it = self.grid.takeAt(0)
            w = it.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()

        kw = self.search.text().strip().lower()
        emblems = [
            e for e in self.ds.equips.values() if e.is_show and (e.is_emblem or e.item_type == "5")
        ]
        # Sort by Bayesian-adjusted high-elo strength (balancing winrate + pick rate), crowns at end
        def sort_key(e):
            st = _lookup_live_item(self.live_stats, e)
            is_crown = 1 if "冠冕" in e.name else 0
            return (is_crown, st.bayes_avg if (st and st.samples >= 15) else 9.9, e.name)

        emblems.sort(key=sort_key)

        shown = []
        for em in emblems:
            comp_objs = [self.ds.equips[f] for f in em.formula if f in self.ds.equips]
            fit_comps = self._emblem_fit_comps(em)
            hay = f"{em.name} {em.en_name} {em.effect} {' '.join(fit_comps)} {' '.join(c.name for c in comp_objs)}".lower()
            if kw and kw not in hay:
                continue
            shown.append((em, comp_objs, _lookup_live_item(self.live_stats, em), fit_comps))

        cols = 2
        for idx, (em, comp_objs, st, fit_comps) in enumerate(shown):
            card = QFrame()
            card.setFixedWidth(366)
            card.setStyleSheet(
                "QFrame { background: rgba(18, 29, 41, 225); border: 1px solid #594624; border-radius: 5px; }"
            )
            cl = QHBoxLayout(card)
            cl.setContentsMargins(8, 6, 8, 6)
            cl.setSpacing(5)

            if comp_objs:
                for ci, comp_eq in enumerate(comp_objs[:2]):
                    cl.addWidget(ItemIconWidget(comp_eq.image_url, self.img_cache, 22, "#6B5630", comp_eq.label()))
                    if ci == 0 and len(comp_objs) > 1:
                        plus = QLabel("+")
                        plus.setStyleSheet("color: #C8AA6E; font-weight: 700; border: none; background: transparent;")
                        cl.addWidget(plus)
                eq_sign = QLabel("=")
                eq_sign.setStyleSheet("color: #C8AA6E; font-weight: 700; border: none; background: transparent;")
                cl.addWidget(eq_sign)

            cl.addWidget(ItemIconWidget(em.image_url, self.img_cache, 28, "#E2C278", em.effect))

            txt_col = QVBoxLayout()
            txt_col.setSpacing(2)
            top_r = QHBoxLayout()
            top_r.setSpacing(4)
            if st and st.samples >= 15:
                top_r.addWidget(_make_small_tier_badge(st.tier))
            nm = QLabel(em.label())
            nm.setStyleSheet("color: #FFF4D2; font-weight: 700; font-size: 12px; border: none; background: transparent;")
            top_r.addWidget(nm, 1)
            txt_col.addLayout(top_r)

            if st and st.samples >= 15:
                st_txt = (
                    f"Top4 {st.top4_rate:.0f}% · Win {st.win_rate:.0f}% · Avg {st.avg_placement:.2f} · Pick {st.pick_rate:.1f}%"
                    if is_en() else
                    f"前四 {st.top4_rate:.0f}% · 吃鸡 {st.win_rate:.0f}% · 均排 {st.avg_placement:.2f} · 出场 {st.pick_rate:.1f}%"
                )
                stl = QLabel(st_txt)
                stl.setStyleSheet("color: #7AD7FF; font-size: 10px; font-weight: 600; border: none; background: transparent;")
                txt_col.addWidget(stl)

            if fit_comps:
                fc_lbl = QLabel(("Comps: " if is_en() else "适配阵容：") + " / ".join(fit_comps))
                fc_lbl.setStyleSheet("color: #7FFFC0; font-size: 10px; font-weight: 700; border: none; background: transparent;")
                txt_col.addWidget(fc_lbl)

            eff = em.effect.replace("\n", " ")
            if len(eff) > 44:
                eff = eff[:44] + "…"
            sub = QLabel(eff)
            sub.setWordWrap(True)
            sub.setToolTip(em.effect)
            sub.setStyleSheet("color: #9FB2C4; font-size: 10px; border: none; background: transparent;")
            txt_col.addWidget(sub)
            cl.addLayout(txt_col, 1)

            self.grid.addWidget(card, idx // cols, idx % cols)
        self.grid.activate()
        self.wrap.adjustSize()
        self._scroll.verticalScrollBar().setValue(0)


class EquipSearchDialog(QDialog):
    """Searchable S19 equipment encyclopedia with live Master+ tier rankings for Combined, Emblems, Artifacts & Radiants."""

    def __init__(
        self,
        ds: SeasonDataset,
        img_cache: ImageCache,
        live_stats: Optional[LiveMetaStats] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.ds = ds
        self.img_cache = img_cache
        self.live_stats = live_stats
        self._cat = "成装"

        self.setWindowTitle(
            f"{ds.season_id.upper()} Item Encyclopedia & Live Rankings"
            if is_en() else
            f"{ds.season_id.upper()} 装备速查与实时排名（含纹章 / 神器 / 光明装备）"
        )
        self.setWindowFlags(
            Qt.WindowType.Tool
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowCloseButtonHint
        )
        self.resize(800, 560)

        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(8)

        # Category pills
        cat_row = QHBoxLayout()
        cat_row.setSpacing(5)
        self._cat_btns: Dict[str, QPushButton] = {}
        cat_labels = {
            "全部": "All" if is_en() else "全部",
            "成装": "Crafted" if is_en() else "成装",
            "散件": "Base" if is_en() else "散件",
            "纹章": "Emblems" if is_en() else "纹章",
            "神器": "Artifacts" if is_en() else "神器",
            "光明": "Radiants" if is_en() else "光明",
        }
        for cat in ("全部", "成装", "散件", "纹章", "神器", "光明"):
            b = QPushButton(cat_labels[cat])
            b.setFixedHeight(25)
            b.setProperty("active", "true" if cat == self._cat else "false")
            b.clicked.connect(lambda _=False, c=cat: self._set_cat(c))
            cat_row.addWidget(b)
            self._cat_btns[cat] = b
        cat_row.addStretch()
        self.lbl_cnt = QLabel("")
        self.lbl_cnt.setStyleSheet("color: #8EA1B2; font-size: 11px;")
        cat_row.addWidget(self.lbl_cnt)
        root.addLayout(cat_row)

        self.search = QLineEdit()
        self.search.setPlaceholderText(
            "Search items, emblems, radiants, components or effects..."
            if is_en() else
            "搜索装备名、纹章、光明装、散件或效果（如：羊刀 / 主唱纹章 / 光明无尽 / 重伤）"
        )
        self.search.textChanged.connect(self._rebuild)
        root.addWidget(self.search)

        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll.viewport().setStyleSheet("background: transparent;")
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.wrap = QWidget()
        self.wrap.setObjectName("ScrollContent")
        self.grid = QGridLayout(self.wrap)
        self.grid.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        self.grid.setContentsMargins(2, 2, 4, 2)
        self.grid.setSpacing(6)
        self._scroll.setWidget(self.wrap)
        root.addWidget(self._scroll, 1)

        self._rebuild()

    def _set_cat(self, cat: str) -> None:
        self._cat = cat
        for k, b in self._cat_btns.items():
            b.setProperty("active", "true" if k == cat else "false")
            b.style().unpolish(b)
            b.style().polish(b)
        self._rebuild()

    def _classify(self, eq) -> str:
        if eq.item_type == "1":
            return "散件"
        if eq.item_type == "3" or "光明" in eq.name or "棱彩版" in eq.name or "Radiant" in eq.api_name:
            return "光明"
        if eq.item_type == "6":
            return "神器"
        if eq.item_type == "5" or eq.is_emblem:
            return "纹章"
        if eq.item_type == "2" and eq.formula:
            return "成装"
        # Special trait/quest/consumable items (type 4/9 such as 天祈绘卷 / 英雄复制器) NEVER leak into 神器!
        return "其他"

    def _fit_comps_for_equip(self, eq: Equip, cat: str, st: Optional[LiveItemStat]) -> List[str]:
        hits: List[Tuple[int, str]] = []
        seen: Set[str] = set()
        if cat == "纹章" and eq.trait_api_id:
            for c in self.ds.comps:
                cnt = sum(
                    1 for m in c.members
                    if m.champion_api in self.ds.champions
                    and eq.trait_api_id in self.ds.champions[m.champion_api].all_trait_ids
                )
                if cnt >= 2:
                    sn = c.name.split("】")[0].replace("【", "") if "】" in c.name else c.name[:10]
                    if sn and sn not in seen:
                        hits.append((cnt, sn))
                        seen.add(sn)
        elif st and st.top_units:
            top_names = {u.unit_name for u in st.top_units[:3]}
            for c in self.ds.comps:
                cnt = sum(
                    1 for m in c.members
                    if m.champion_api in self.ds.champions
                    and self.ds.champions[m.champion_api].display_name in top_names
                )
                if cnt >= 1:
                    sn = c.name.split("】")[0].replace("【", "") if "】" in c.name else c.name[:10]
                    if sn and sn not in seen:
                        hits.append((cnt, sn))
                        seen.add(sn)
        hits.sort(key=lambda x: x[0], reverse=True)
        return [nm for _, nm in hits[:2]]

    def _rebuild(self) -> None:
        while self.grid.count():
            it = self.grid.takeAt(0)
            w = it.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()

        kws = [k.strip().lower() for k in self.search.text().split() if k.strip()]
        aliases = {
            "羊刀": "鬼索",
            "青龙刀": "朔极",
            "无尽": "无尽之刃",
            "轻语": "最后的轻语",
            "饮血": "饮血剑",
            "血手": "斯特拉克",
            "法爆": "珠光护手",
            "帽子": "灭世者",
            "科技枪": "海克斯科技枪刃",
            "板甲": "石像鬼",
            "狂徒": "狂徒铠甲",
            "龙牙": "巨龙之爪",
            "反甲": "棘刺背心",
            "日炎": "日炎斗篷",
            "鬼书": "莫雷洛",
            "电刀": "斯塔缇克",
            "正义": "正义之手",
            "夜刃": "夜之锋刃",
            "水银": "水银",
            "泰坦": "泰坦的坚决",
            "大剑": "暴风大剑",
            "攻速": "反曲之弓",
            "眼泪": "女神之泪",
            "大棒": "无用大棒",
            "腰带": "巨人腰带",
            "魔抗": "负极斗篷",
        }
        expanded_kws = [aliases.get(k, k) for k in kws]

        items = [e for e in self.ds.equips.values() if e.is_show]
        shown = []
        for eq in items:
            cat = self._classify(eq)
            # Exclude consumable/quest/mechanism items ("其他") unless user explicitly searches by name!
            if cat == "其他" and not expanded_kws:
                continue
            if self._cat != "全部" and cat != self._cat:
                continue
            comp_objs = [self.ds.equips[f] for f in eq.formula if f in self.ds.equips]
            # Base components ("散件") and special items ("其他") are NEVER ranked!
            st = None if cat in ("散件", "其他") else _lookup_live_item(self.live_stats, eq)
            fit_comps = self._fit_comps_for_equip(eq, cat, st) if cat in ("纹章", "光明", "神器") else []
            holders_txt = " ".join(h.unit_name for h in (st.top_units if st else []))
            hay = f"{eq.name} {eq.en_name} {eq.effect} {cat} {holders_txt} {' '.join(fit_comps)} {' '.join(c.name for c in comp_objs)}".lower()
            if expanded_kws and not all(k in hay for k in expanded_kws):
                continue
            shown.append((eq, comp_objs, cat, st, fit_comps))

        # Sort by Bayesian-adjusted strength (balances winrate + pick rate, preventing rare gimmicks from jumping to #1!)
        order = {"成装": 0, "纹章": 1, "神器": 2, "光明": 3, "散件": 4, "其他": 5}
        if self._cat == "全部":
            shown.sort(key=lambda x: (order.get(x[2], 9), x[3].bayes_avg if (x[3] and x[3].samples >= 15) else 9.9, x[0].name))
        elif self._cat == "散件":
            shown.sort(key=lambda x: x[0].name)
        else:
            shown.sort(key=lambda x: (x[3].bayes_avg if (x[3] and x[3].samples >= 15) else 9.9, x[0].name))

        if self._cat == "散件":
            self.lbl_cnt.setText(f"{len(shown)} base components" if is_en() else f"{len(shown)} 件基础散件（散件不参与排名）")
        else:
            self.lbl_cnt.setText(
                f"{len(shown)} items (ranked by Avg + Pick%)" if is_en() else f"{len(shown)} 件装备（综合均排与出场率排名，需结合阵容选择）"
            )

        cols = 2
        for idx, (eq, comp_objs, cat, st, fit_comps) in enumerate(shown[:140]):
            card = QFrame()
            card.setFixedWidth(374)
            card.setStyleSheet(
                "QFrame { background: rgba(18, 29, 41, 225); border: 1px solid #594624; border-radius: 5px; }"
            )
            cl = QHBoxLayout(card)
            cl.setContentsMargins(8, 6, 8, 6)
            cl.setSpacing(6)

            cl.addWidget(ItemIconWidget(eq.image_url, self.img_cache, 34, "#E2C278", eq.effect))

            mid = QVBoxLayout()
            mid.setSpacing(2)
            top_l = QHBoxLayout()
            top_l.setSpacing(4)
            if st and st.samples >= 15 and cat not in ("散件", "其他"):
                if self._cat != "全部":
                    rank_lbl = QLabel(f"#{idx + 1}")
                    rank_lbl.setStyleSheet("color: #C8AA6E; font-weight: 800; font-size: 10px; border: none; background: transparent;")
                    top_l.addWidget(rank_lbl)
                top_l.addWidget(_make_small_tier_badge(st.tier))
            nm = QLabel(eq.label())
            nm.setStyleSheet("color: #FFF4D2; font-weight: 700; font-size: 12px; border: none; background: transparent;")
            top_l.addWidget(nm)

            if comp_objs:
                for ci, ce in enumerate(comp_objs[:2]):
                    top_l.addWidget(ItemIconWidget(ce.image_url, self.img_cache, 16, "#6B5630", ce.label()))
                    if ci == 0 and len(comp_objs) > 1:
                        pl = QLabel("+")
                        pl.setStyleSheet("color: #C8AA6E; font-size: 10px; border: none; background: transparent;")
                        top_l.addWidget(pl)
            top_l.addStretch()
            mid.addLayout(top_l)

            if st and st.samples >= 15 and cat not in ("散件", "其他"):
                niche_tag = " [小众]" if (cat == "神器" and st.samples < 300) else ""
                st_line = (
                    f"PC Top4 {st.top4_rate:.0f}% · Win {st.win_rate:.0f}% · Avg {st.avg_placement:.2f} · {st.samples:,}{niche_tag}"
                    if is_en() else
                    f"PC大师+ 前四 {st.top4_rate:.0f}% · 吃鸡 {st.win_rate:.0f}% · 均排 {st.avg_placement:.2f} · {st.samples:,}场{niche_tag}"
                )
                stl = QLabel(st_line)
                stl.setWordWrap(True)
                stl.setStyleSheet("color: #7AD7FF; font-size: 10px; font-weight: 600; border: none; background: transparent;")
                mid.addWidget(stl)

                # Clear context line: Emblems emphasize Fit Comps first + who holds it; Crafted/Artifacts/Radiants show top holders + comps!
                ctx_parts = []
                if cat == "纹章" and fit_comps:
                    ctx_parts.append(("Comps: " if is_en() else "适配阵容：") + "/".join(fit_comps))
                if st.top_units:
                    top_u = "/".join(u.unit_name for u in st.top_units[:3])
                    ctx_parts.append(("Holders: " if is_en() else ("给谁带：" if cat == "纹章" else "常用英雄：")) + top_u)
                if cat in ("光明", "神器") and fit_comps:
                    ctx_parts.append(("Comps: " if is_en() else "体系：") + "/".join(fit_comps))
                if ctx_parts:
                    clbl = QLabel(" · ".join(ctx_parts))
                    clbl.setWordWrap(True)
                    clbl.setStyleSheet("color: #7FFFC0; font-size: 10px; font-weight: 600; border: none; background: transparent;")
                    mid.addWidget(clbl)

            eff = eq.effect.replace("\n", " ")
            if len(eff) > 56:
                eff = eff[:56] + "…"
            sub = QLabel(eff)
            sub.setWordWrap(True)
            sub.setToolTip(eq.effect)
            sub.setStyleSheet("color: #9FB2C4; font-size: 10px; border: none; background: transparent;")
            mid.addWidget(sub)
            cl.addLayout(mid, 1)

            self.grid.addWidget(card, idx // cols, idx % cols)
        self.grid.activate()
        self.wrap.adjustSize()
        self._scroll.verticalScrollBar().setValue(0)


class CustomCompDialog(QDialog):
    """Create a custom comp by pasting an official Team Planner code OR picking champions."""

    comp_created = Signal(object)  # emits TeamComp

    def __init__(
        self,
        ds: SeasonDataset,
        img_cache: ImageCache,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.ds = ds
        self.img_cache = img_cache
        self.picked_apis: List[str] = []
        self.three_star_apis: Set[str] = set()

        self.setWindowTitle("新建 / 导入自定义阵容")
        self.setWindowFlags(
            Qt.WindowType.Tool
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowCloseButtonHint
        )
        self.resize(620, 560)

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 10)
        root.setSpacing(8)

        # Row 1: Title + Tier
        r1 = QHBoxLayout()
        self.in_name = QLineEdit()
        self.in_name.setPlaceholderText("阵容名称（例如：我的独家高胜率 95）")
        r1.addWidget(self.in_name, 1)

        self.cb_tier = QComboBox()
        self.cb_tier.addItems(["SS", "S", "A", "B", "C"])
        self.cb_tier.setCurrentText("S")
        r1.addWidget(QLabel("梯队:"))
        r1.addWidget(self.cb_tier)
        root.addLayout(r1)

        # Row 2: Official Team Code import
        r2 = QHBoxLayout()
        self.in_code = QLineEdit()
        self.in_code.setPlaceholderText(f"粘贴官方小队代码（如 02...{ds.set_code_suffix}）一键解析导入")
        r2.addWidget(self.in_code, 1)
        btn_parse = QPushButton("解析小队码")
        btn_parse.clicked.connect(self._parse_code)
        r2.addWidget(btn_parse)
        root.addLayout(r2)

        # Picked preview label
        self.lbl_picked = QLabel("已选弈子（0/10，左键加减，右键切换追三★★★）：")
        self.lbl_picked.setStyleSheet("color: #C8AA6E; font-size: 11px; font-weight: 700;")
        root.addWidget(self.lbl_picked)

        self.search = QLineEdit()
        self.search.setPlaceholderText("筛选弈子（英雄名或羁绊）")
        self.search.textChanged.connect(self._rebuild_picker)
        root.addWidget(self.search)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.viewport().setStyleSheet("background: transparent;")
        self.grid_wrap = QWidget()
        self.grid_wrap.setObjectName("ScrollContent")
        self.grid = QGridLayout(self.grid_wrap)
        self.grid.setSpacing(5)
        scroll.setWidget(self.grid_wrap)
        root.addWidget(scroll, 1)

        self.in_notes = QTextEdit()
        self.in_notes.setFixedHeight(64)
        self.in_notes.setPlaceholderText("可选备注：过渡思路 / D牌节奏 / 装备与站位提醒...")
        root.addWidget(self.in_notes)

        btns = QHBoxLayout()
        btns.addStretch()
        btn_cancel = QPushButton("取消")
        btn_cancel.clicked.connect(self.reject)
        btn_save = QPushButton("保存到我的阵容")
        btn_save.setProperty("active", "true")
        btn_save.clicked.connect(self._save)
        btns.addWidget(btn_cancel)
        btns.addWidget(btn_save)
        root.addLayout(btns)

        self._rebuild_picker()

    def _parse_code(self) -> None:
        champs = decode_team_planner_code(self.in_code.text(), self.ds)
        if not champs:
            self.lbl_picked.setText("未能识别小队代码，请确认是当前赛季的 02...TFTSet19 格式")
            return
        self.picked_apis = [c.api_name for c in champs[:10]]
        if not self.in_name.text().strip():
            self.in_name.setText(f"自定义【{champs[0].display_name}】阵容")
        self._rebuild_picker()

    def _toggle_pick(self, api: str) -> None:
        if api in self.picked_apis:
            self.picked_apis.remove(api)
            self.three_star_apis.discard(api)
        elif len(self.picked_apis) < 10:
            self.picked_apis.append(api)
        self._rebuild_picker()

    def _toggle_3star(self, api: str) -> None:
        if api not in self.picked_apis:
            if len(self.picked_apis) >= 10:
                return
            self.picked_apis.append(api)
        if api in self.three_star_apis:
            self.three_star_apis.remove(api)
        else:
            self.three_star_apis.add(api)
        self._rebuild_picker()

    def _rebuild_picker(self) -> None:
        while self.grid.count():
            it = self.grid.takeAt(0)
            w = it.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()

        kw = self.search.text().strip().lower()
        champs = sorted(self.ds.champions.values(), key=lambda c: (c.cost, c.display_name))
        filtered = [
            c for c in champs
            if not kw or kw in f"{c.display_name} {' '.join(c.all_traits)}".lower()
        ]
        cols = 9
        for i, ch in enumerate(filtered):
            picked = ch.api_name in self.picked_apis
            tile = ChampionTileWidget(
                ch,
                self.img_cache,
                size=52,
                is_three_star=(ch.api_name in self.three_star_apis),
                selected=picked,
                show_name=True,
            )
            tile.left_clicked.connect(self._toggle_pick)
            tile.right_clicked.connect(self._toggle_3star)
            self.grid.addWidget(tile, i // cols, i % cols)

        names = [self.ds.champions[a].display_name for a in self.picked_apis if a in self.ds.champions]
        self.lbl_picked.setText(
            f"已选弈子（{len(names)}/10，左键增删，右键标追三★★★）：{'、'.join(names)}"
        )

    def _save(self) -> None:
        if not self.picked_apis:
            self.lbl_picked.setText("请至少选择 1 名弈子，或粘贴官方小队代码解析")
            return
        name = self.in_name.text().strip() or f"自定义阵容 {time.strftime('%m%d-%H%M')}"
        members = [
            CompMember(
                champion_api=api,
                is_three_star=(api in self.three_star_apis),
                is_carry=(api in self.three_star_apis),
            )
            for api in self.picked_apis
        ]
        comp = TeamComp(
            comp_id=f"custom_{int(time.time() * 1000)}",
            name=name,
            source="我的阵容",
            tier=self.cb_tier.currentText(),
            members=sort_comp_members(members, self.ds),
            early_info=self.in_notes.toPlainText().strip(),
            sort_score=999.0,
        )
        self.comp_created.emit(comp)
        self.accept()


class BatchImportDialog(QDialog):
    """Paste rows copied from weekly online spreadsheets (Tencent Sheets / Google Sheets / Excel) or bulk Team Planner codes."""

    comps_imported = Signal(list, bool, int)  # list[TeamComp], replace_existing, ttl_days

    def __init__(
        self,
        ds: SeasonDataset,
        sheet_url: str = "",
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.ds = ds
        self.sheet_url = sheet_url.strip()
        self._preview_comps: List[TeamComp] = []

        self.setWindowTitle("批量导入腾讯表格 / 小队码（支持每周一键覆盖更新）")
        self.setWindowFlags(
            Qt.WindowType.Tool
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowCloseButtonHint
        )
        self.resize(620, 480)

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 10)
        root.setSpacing(8)

        guide = QLabel(
            "使用方法（支持每周一键覆盖同步）：\n"
            "1. 打开你的在线云顶表格（腾讯文档/Excel），鼠标框选阵容区域（含梯队行和阵容码列），按 Ctrl+C 复制；\n"
            "2. 粘贴到下方输入框（也支持直接粘贴多行 02...TFTSet19 官方小队码），点击「解析并导入」。"
        )
        guide.setWordWrap(True)
        guide.setStyleSheet("color: #D8E2EC; font-size: 11px;")
        root.addWidget(guide)

        opt_row = QHBoxLayout()
        self.chk_replace = QCheckBox("覆盖原有「表格导入」阵容")
        self.chk_replace.setChecked(True)
        opt_row.addWidget(self.chk_replace)

        opt_row.addWidget(QLabel("自动过期:"))
        self.cb_ttl = QComboBox()
        self.cb_ttl.addItem("7 天后自动清理（推荐）", 7)
        self.cb_ttl.addItem("3 天后自动清理", 3)
        self.cb_ttl.addItem("14 天后自动清理", 14)
        self.cb_ttl.addItem("永不过期", 0)
        opt_row.addWidget(self.cb_ttl)
        opt_row.addStretch()

        if self.sheet_url:
            btn_open_sheet = QPushButton("打开本周表格")
            btn_open_sheet.setToolTip(self.sheet_url)
            btn_open_sheet.clicked.connect(lambda: safe_open_url(self.sheet_url))
            opt_row.addWidget(btn_open_sheet)

        btn_paste = QPushButton("从剪贴板粘贴")
        btn_paste.clicked.connect(self._paste_clipboard)
        opt_row.addWidget(btn_paste)
        root.addLayout(opt_row)

        self.in_text = QTextEdit()
        self.in_text.setPlaceholderText(
            "直接在此处 Ctrl+V 粘贴从腾讯文档复制的表格行...\n"
            "示例：\n"
            "S-\n"
            "主宰4射VN\t/\t/\t\t\t0243f4374203fa4474023f6442435000TFTSet19\thttps://mp.weixin.qq.com/s/..."
        )
        self.in_text.textChanged.connect(self._live_preview)
        root.addWidget(self.in_text, 1)

        self.lbl_preview = QLabel("等待粘贴内容...")
        self.lbl_preview.setWordWrap(True)
        self.lbl_preview.setStyleSheet("color: #79D2FF; font-size: 11px;")
        root.addWidget(self.lbl_preview)

        btns = QHBoxLayout()
        btns.addStretch()
        btn_cancel = QPushButton("取消")
        btn_cancel.clicked.connect(self.reject)
        self.btn_import = QPushButton("解析并导入")
        self.btn_import.setProperty("active", "true")
        self.btn_import.clicked.connect(self._do_import)
        btns.addWidget(btn_cancel)
        btns.addWidget(self.btn_import)
        root.addLayout(btns)

    def _paste_clipboard(self) -> None:
        from PySide6.QtWidgets import QApplication
        txt = QApplication.clipboard().text()
        if txt:
            self.in_text.setPlainText(txt)

    def _live_preview(self) -> None:
        txt = self.in_text.toPlainText()
        if not txt.strip():
            self._preview_comps = []
            self.lbl_preview.setText("等待粘贴内容...")
            return
        self._preview_comps = parse_sheet_or_codes(txt, self.ds, source_label="表格导入")
        if self._preview_comps:
            names = "、".join(c.name for c in self._preview_comps[:8])
            more = f" 等共 {len(self._preview_comps)} 套" if len(self._preview_comps) > 8 else f"（共 {len(self._preview_comps)} 套）"
            self.lbl_preview.setStyleSheet("color: #52E09B; font-size: 11px;")
            self.lbl_preview.setText(f"已识别 {len(self._preview_comps)} 套有效阵容：{names}{more}")
        else:
            self.lbl_preview.setStyleSheet("color: #FFB86C; font-size: 11px;")
            self.lbl_preview.setText("暂未识别到 02...TFTSet19 小队代码（注意：金铲铲的 #... 阵容码需切换到云榜复制云顶码）")

    def _do_import(self) -> None:
        if not self._preview_comps:
            self._live_preview()
        if not self._preview_comps:
            return
        ttl_days = int(self.cb_ttl.currentData() or 0)
        self.comps_imported.emit(self._preview_comps, self.chk_replace.isChecked(), ttl_days)
        self.accept()


class SettingsDialog(QDialog):
    """Settings, Language, S19 Data Refresh, Weekly Sheet URL, Changelog, Feedback & Hotkey Guide."""

    settings_saved = Signal(dict)
    refresh_data_requested = Signal()
    pull_riot_stats_requested = Signal(str, str)  # deprecated stub kept for compatibility
    open_batch_import_requested = Signal()
    reset_positions_requested = Signal()
    open_guide_requested = Signal()
    open_sponsor_requested = Signal()
    quit_requested = Signal()

    def __init__(
        self,
        settings: Dict[str, Any],
        ds: SeasonDataset,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.settings = dict(settings)
        self.ds = ds
        en = is_en()

        self.setWindowTitle(t("settings_title"))
        self.setWindowFlags(
            Qt.WindowType.Tool
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowCloseButtonHint
        )
        self.resize(620, 515)

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(9)

        # Data status card
        info = QFrame()
        info.setStyleSheet("QFrame { background: rgba(20, 32, 44, 210); border: 1px solid #594624; border-radius: 5px; }")
        il = QHBoxLayout(info)
        il.setContentsMargins(10, 8, 10, 8)
        ver_txt = (
            f"Season: {ds.season_id.upper()} (Patch {ds.patch_version})\n"
            f"{len(ds.champions)} Champs · {len(ds.comps)} Comps · Updated {ds.updated_at or 'just now'}"
            if en else
            f"当前赛季：{ds.season_id.upper()} {ds.season_name}（版本 {ds.patch_version}）\n"
            f"弈子 {len(ds.champions)} · 阵容 {len(ds.comps)} · 更新时间 {ds.updated_at or '刚刚'}"
        )
        lbl_ver = QLabel(ver_txt)
        lbl_ver.setStyleSheet("color: #EAE1CE; border: none; background: transparent;")
        il.addWidget(lbl_ver, 1)
        btn_ref = QPushButton(t("refresh_data"))
        btn_ref.clicked.connect(self.refresh_data_requested.emit)
        il.addWidget(btn_ref)
        root.addWidget(info)

        # Display & convenience toggles
        self.chk_bl = QCheckBox(t("chk_bl"))
        self.chk_bl.setChecked(bool(self.settings.get("show_bottom_left", True)))
        self.chk_br = QCheckBox(t("chk_br"))
        self.chk_br.setChecked(bool(self.settings.get("show_bottom_right", True)))
        self.chk_follow = QCheckBox(t("chk_follow"))
        self.chk_follow.setChecked(bool(self.settings.get("follow_game_window", True)))
        self.chk_auto_choice = QCheckBox(t("chk_auto_choice"))
        self.chk_auto_choice.setChecked(bool(self.settings.get("auto_detect_choices", True)))
        self.chk_auto_copy = QCheckBox(t("chk_auto_copy"))
        self.chk_auto_copy.setChecked(bool(self.settings.get("auto_copy_team_code", False)))
        root.addWidget(self.chk_bl)
        root.addWidget(self.chk_br)
        root.addWidget(self.chk_follow)
        root.addWidget(self.chk_auto_choice)
        root.addWidget(self.chk_auto_copy)

        # Opacity + Resolution Scale + Language rows
        op_row = QHBoxLayout()
        op_row.addWidget(QLabel(t("opacity")))
        self.slider_op = QSlider(Qt.Orientation.Horizontal)
        self.slider_op.setRange(60, 100)
        self.slider_op.setValue(int(float(self.settings.get("opacity", 0.94)) * 100))
        self.lbl_op = QLabel(f"{self.slider_op.value()}%")
        self.slider_op.valueChanged.connect(lambda v: self.lbl_op.setText(f"{v}%"))
        op_row.addWidget(self.slider_op, 1)
        op_row.addWidget(self.lbl_op)

        op_row.addSpacing(10)
        op_row.addWidget(QLabel(t("ui_scale")))
        self.cb_scale = QComboBox()
        scale_opts = (
            [
                ("Auto (720p/1080p/2K/4K)", "auto"),
                ("75% (720p Compact)", "0.75"),
                ("85% (1080p Compact)", "0.85"),
                ("95% (1080p Standard)", "0.95"),
                ("100% (2K/4K Standard)", "1.0"),
                ("115% (Large)", "1.15"),
                ("125% (Extra Large)", "1.25"),
            ]
            if en else
            [
                ("自动适配 (720p/1080p/2K/4K)", "auto"),
                ("75%（720p 小屏）", "0.75"),
                ("85%（1080p 紧凑）", "0.85"),
                ("95%（1080p 标准）", "0.95"),
                ("100%（2K/4K 标准）", "1.0"),
                ("115%（大字）", "1.15"),
                ("125%（超大字）", "1.25"),
            ]
        )
        cur_sm = str(self.settings.get("ui_scale_mode", "auto"))
        for lbl, val in scale_opts:
            self.cb_scale.addItem(lbl, val)
            if val == cur_sm:
                self.cb_scale.setCurrentIndex(self.cb_scale.count() - 1)
        op_row.addWidget(self.cb_scale)
        root.addLayout(op_row)

        lang_row = QHBoxLayout()
        lang_row.addWidget(QLabel(t("language")))
        self.cb_lang = QComboBox()
        lang_opts = [
            (t("lang_auto"), "auto"),
            ("简体中文 (Chinese)", "zh"),
            ("English", "en"),
        ]
        cur_lang = str(self.settings.get("language", "auto"))
        for lbl, val in lang_opts:
            self.cb_lang.addItem(lbl, val)
            if val == cur_lang:
                self.cb_lang.setCurrentIndex(self.cb_lang.count() - 1)
        lang_row.addWidget(self.cb_lang)
        lang_tip = QLabel(
            "Supports live CN/EN switch + bilingual OCR" if en else "支持实时切换中/英文界面，并同时识别中英文海克斯与神器"
        )
        lang_tip.setStyleSheet("color: #8EA1B2; font-size: 11px;")
        lang_row.addWidget(lang_tip, 1)
        root.addLayout(lang_row)

        # Weekly Sheet URL section
        sheet_box = QFrame()
        sheet_box.setStyleSheet("QFrame { background: rgba(16, 26, 36, 210); border: 1px solid #4E3E22; border-radius: 5px; }")
        sl = QVBoxLayout(sheet_box)
        sl.setContentsMargins(10, 8, 10, 8)
        sl.setSpacing(6)

        stitle = QLabel(
            "Custom Weekly Comp Sheet URL (Optional — Paste Codes or Sheet Rows)"
            if en else
            "自定义在线攻略表格链接（可选，支持每周换新链快速导表）"
        )
        stitle.setStyleSheet("color: #E2C278; font-weight: 700; border: none; background: transparent;")
        sl.addWidget(stitle)

        srow = QHBoxLayout()
        self.in_sheet_url = QLineEdit(str(self.settings.get("sheet_url", "")))
        self.in_sheet_url.setPlaceholderText("https://docs.qq.com/sheet/... or Google Sheets URL")
        srow.addWidget(self.in_sheet_url, 1)

        btn_open_url = QPushButton("Open Link" if en else "打开表格")
        btn_open_url.clicked.connect(self._open_sheet_url)
        srow.addWidget(btn_open_url)

        btn_go_import = QPushButton("Batch Import" if en else "导表更新")
        btn_go_import.setProperty("active", "true")
        btn_go_import.clicked.connect(self._open_sheet_importer)
        srow.addWidget(btn_go_import)
        sl.addLayout(srow)

        shint = QLabel(
            "Tip: Copy rows containing 02...TFTSet19 Team Planner codes → click Batch Import to overwrite weekly comps."
            if en else
            "用法：每周更新链接后粘贴到此处 → 点「打开表格」框选云榜行 Ctrl+C → 点「导表更新」粘贴覆盖。"
        )
        shint.setWordWrap(True)
        shint.setStyleSheet("color: #8EA1B2; font-size: 11px; border: none; background: transparent;")
        sl.addWidget(shint)
        root.addWidget(sheet_box)

        # Hotkeys reference
        hk = QLabel(
            (
                "Global Hotkeys (Native Windows RegisterHotKey — zero hooks, zero input injection):\n"
                "• Ctrl+5 or F3: Full-screen OCR (Augment/Anvil ratings + recommended comps)\n"
                "• F4: Copy current comp Team Planner code   • Home / F1: Hide/Show   • F2: Compact   • Alt+↑/↓: Switch comp\n"
                "• Drag Bottom-Left / Bottom-Right panels freely; double-click header to snap back"
            )
            if en else
            (
                "全局热键 & 拖拽操作（Windows 原生 RegisterHotKey，无键盘钩子、无模拟按键/驱动）：\n"
                "• Ctrl+5 或 F3：一键识屏分析（海克斯评级 / 神器与光明适配 / 左侧自动推荐阵容）\n"
                "• F4：快捷复制当前阵容官方小队码    • Home / F1：隐藏/显示    • F2：精简模式    • Alt+↑/↓：切阵容\n"
                "• 左下装备栏 & 右下站位图：按住标题栏「✥」可自由拖动位置，双击标题栏回默认角落"
            )
        )
        hk.setWordWrap(True)
        hk.setStyleSheet("color: #9FB0C0; font-size: 11px;")
        root.addWidget(hk)

        # Utility & Info Row (Guide, Changelog, Feedback, Sponsor, Reset Pos)
        util_row = QHBoxLayout()
        util_row.setSpacing(6)

        btn_guide = QPushButton(t("btn_guide"))
        btn_guide.clicked.connect(self._open_guide_modal)
        util_row.addWidget(btn_guide)

        btn_changelog = QPushButton(t("btn_changelog"))
        btn_changelog.clicked.connect(self._open_changelog_modal)
        util_row.addWidget(btn_changelog)

        btn_feedback = QPushButton(t("btn_feedback"))
        btn_feedback.clicked.connect(self._open_feedback_modal)
        util_row.addWidget(btn_feedback)

        btn_reset_pos = QPushButton(t("btn_reset_pos"))
        btn_reset_pos.clicked.connect(self.reset_positions_requested.emit)
        util_row.addWidget(btn_reset_pos)

        util_row.addStretch()

        btn_sponsor = QPushButton(t("btn_sponsor"))
        btn_sponsor.setStyleSheet(
            "QPushButton { background: rgba(110, 82, 24, 215); border: 1px solid #E2C278; color: #FFF0B8; font-weight: 700; }"
            "QPushButton:hover { background: rgba(145, 110, 34, 235); border-color: #FFF4CC; color: #FFFFFF; }"
        )
        btn_sponsor.clicked.connect(self._open_sponsor_modal)
        util_row.addWidget(btn_sponsor)
        root.addLayout(util_row)

        root.addStretch()

        # Bottom Save / Cancel / Quit row
        foot = QHBoxLayout()
        btn_quit = QPushButton(t("btn_quit"))
        btn_quit.setStyleSheet(
            "QPushButton { background: rgba(120, 32, 36, 210); border: 1px solid #C94A4A; color: #FFD6D6; }"
            "QPushButton:hover { background: rgba(165, 42, 48, 235); border-color: #FF7878; }"
        )
        btn_quit.clicked.connect(self._on_quit)
        foot.addWidget(btn_quit)
        foot.addStretch()

        btn_cancel = QPushButton(t("btn_cancel"))
        btn_cancel.clicked.connect(self.reject)
        btn_ok = QPushButton(t("btn_save"))
        btn_ok.setProperty("active", "true")
        btn_ok.clicked.connect(self._save)
        foot.addWidget(btn_cancel)
        foot.addWidget(btn_ok)
        root.addLayout(foot)

    def _on_quit(self) -> None:
        self.accept()
        self.quit_requested.emit()

    def _open_guide_modal(self) -> None:
        dlg = QuickGuideDialog(first_launch=False, parent=self)
        dlg.exec()

    def _open_changelog_modal(self) -> None:
        dlg = ChangelogDialog(parent=self)
        dlg.exec()

    def _open_feedback_modal(self) -> None:
        dlg = FeedbackDialog(parent=self)
        dlg.exec()

    def _open_sponsor_modal(self) -> None:
        dlg = SponsorDialog(auto_triggered=False, parent=self)
        dlg.exec()

    def _open_sheet_url(self) -> None:
        url = self.in_sheet_url.text().strip()
        if url:
            self.settings["sheet_url"] = url
            self.settings_saved.emit(self.settings)
            safe_open_url(url)

    def _open_sheet_importer(self) -> None:
        url = self.in_sheet_url.text().strip()
        self.settings["sheet_url"] = url
        self.settings_saved.emit(self.settings)
        self.accept()
        self.open_batch_import_requested.emit()

    def _save(self) -> None:
        self.settings["show_bottom_left"] = self.chk_bl.isChecked()
        self.settings["show_bottom_right"] = self.chk_br.isChecked()
        self.settings["follow_game_window"] = self.chk_follow.isChecked()
        self.settings["auto_detect_choices"] = self.chk_auto_choice.isChecked()
        self.settings["auto_copy_team_code"] = self.chk_auto_copy.isChecked()
        self.settings["opacity"] = round(self.slider_op.value() / 100.0, 2)
        self.settings["ui_scale_mode"] = str(self.cb_scale.currentData() or "auto")
        self.settings["language"] = str(self.cb_lang.currentData() or "auto")
        self.settings["sheet_url"] = self.in_sheet_url.text().strip()
        self.settings_saved.emit(self.settings)
        self.accept()


def _resolve_asset_path(rel_path: str) -> Optional[Path]:
    """Locate bundled asset in PyInstaller _MEIPASS, exe folder, or project root."""
    candidates = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(Path(meipass) / rel_path)
    if getattr(sys, "frozen", False):
        candidates.append(Path(sys.executable).resolve().parent / rel_path)
    candidates.append(Path(__file__).resolve().parent.parent / rel_path)
    for p in candidates:
        if p.exists():
            return p
    return None


class ChangelogDialog(QDialog):
    """Scrollable viewer displaying bundled CHANGELOG.md."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(t("changelog_title"))
        self.setWindowFlags(
            Qt.WindowType.Tool
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowCloseButtonHint
        )
        self.resize(560, 460)

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(8)

        hdr = QLabel("📋 " + t("changelog_title"))
        hdr.setStyleSheet("color: #FFE594; font-size: 14px; font-weight: 800;")
        root.addWidget(hdr)

        viewer = QTextEdit()
        viewer.setReadOnly(True)
        viewer.setStyleSheet(
            "QTextEdit { background: rgba(14, 22, 31, 235); border: 1px solid #6E5629; "
            "border-radius: 6px; color: #E4ECF4; font-size: 12px; padding: 8px; }"
        )
        cl_path = _resolve_asset_path("CHANGELOG.md")
        if cl_path:
            try:
                viewer.setMarkdown(cl_path.read_text(encoding="utf-8"))
            except Exception:
                viewer.setPlainText(cl_path.read_text(encoding="utf-8", errors="ignore"))
        else:
            viewer.setPlainText("v1.0.0 — Initial open-source release (CHANGELOG.md not found).")
        root.addWidget(viewer, 1)

        foot = QHBoxLayout()
        foot.addStretch()
        btn_close = QPushButton(t("close"))
        btn_close.setProperty("active", "true")
        btn_close.clicked.connect(self.accept)
        foot.addWidget(btn_close)
        root.addLayout(foot)


class FeedbackDialog(QDialog):
    """Feedback & Bug Report dialog directing users to maomaousst@gmail.com or GitHub Issues."""

    FEEDBACK_EMAIL = "maomaousst@gmail.com"
    GITHUB_ISSUES_URL = "https://github.com/maomaousst-spec/tft-s19-assistant/issues"

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        en = is_en()
        self.setWindowTitle(t("feedback_title"))
        self.setWindowFlags(
            Qt.WindowType.Tool
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowCloseButtonHint
        )
        self.setFixedWidth(440)

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)

        hdr = QLabel("💬 " + t("feedback_title"))
        hdr.setStyleSheet("color: #FFE594; font-size: 14px; font-weight: 800;")
        root.addWidget(hdr)

        sub = QLabel(
            "Found a bug, missing augment/item recognition, or have a feature idea?\n"
            "Send feedback directly via email or open a GitHub Issue!"
            if en else
            "遇到 Bug、海克斯/神器识别遗漏，或者有好用功能建议？\n"
            "欢迎直接发邮件给作者，或在 GitHub Issues 提交反馈（附分辨率/截图定位更快）！"
        )
        sub.setWordWrap(True)
        sub.setStyleSheet("color: #CBD6E2; font-size: 11px;")
        root.addWidget(sub)

        box = QFrame()
        box.setStyleSheet(
            "QFrame { background: rgba(16, 26, 36, 225); border: 1px solid #7E6434; border-radius: 6px; }"
        )
        bl = QVBoxLayout(box)
        bl.setContentsMargins(12, 10, 12, 10)
        bl.setSpacing(8)

        lbl_mail_hdr = QLabel("Author Feedback Email:" if en else "作者反馈邮箱：")
        lbl_mail_hdr.setStyleSheet("color: #9FB2C4; font-size: 11px; border: none; background: transparent;")
        bl.addWidget(lbl_mail_hdr)

        mail_row = QHBoxLayout()
        mail_edit = QLineEdit(self.FEEDBACK_EMAIL)
        mail_edit.setReadOnly(True)
        mail_edit.setStyleSheet("color: #FFE594; font-weight: 700; font-size: 13px;")
        mail_row.addWidget(mail_edit, 1)

        btn_copy = QPushButton(t("copy_email"))
        btn_copy.setProperty("active", "true")
        btn_copy.clicked.connect(self._copy_email)
        mail_row.addWidget(btn_copy)
        bl.addLayout(mail_row)

        self.lbl_copied = QLabel("")
        self.lbl_copied.setStyleSheet("color: #52E09B; font-size: 11px; border: none; background: transparent;")
        self.lbl_copied.setVisible(False)
        bl.addWidget(self.lbl_copied)

        act_row = QHBoxLayout()
        act_row.setSpacing(8)
        btn_mail = QPushButton("✉ " + t("send_email"))
        btn_mail.clicked.connect(
            lambda: safe_open_url(
                f"mailto:{self.FEEDBACK_EMAIL}?subject=TFT%20S19%20Assistant%20Feedback",
                allow_mailto=True,
            )
        )
        act_row.addWidget(btn_mail, 1)

        btn_gh = QPushButton("🐙 " + t("open_github_issues"))
        btn_gh.clicked.connect(lambda: safe_open_url(self.GITHUB_ISSUES_URL))
        act_row.addWidget(btn_gh, 1)
        bl.addLayout(act_row)
        root.addWidget(box)

        foot = QHBoxLayout()
        foot.addStretch()
        btn_close = QPushButton(t("close"))
        btn_close.clicked.connect(self.accept)
        foot.addWidget(btn_close)
        root.addLayout(foot)

    def _copy_email(self) -> None:
        QApplication.clipboard().setText(self.FEEDBACK_EMAIL)
        self.lbl_copied.setText(
            f"✓ Copied {self.FEEDBACK_EMAIL} to clipboard"
            if is_en() else
            f"✓ 已复制邮箱 {self.FEEDBACK_EMAIL} 到剪贴板"
        )
        self.lbl_copied.setVisible(True)


class SponsorDialog(QDialog):
    """Friendly open-source appreciation QR dialog (Settings button + 1-time 3-hour usage prompt)."""

    def __init__(
        self,
        auto_triggered: bool = False,
        usage_hours: float = 0.0,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        en = is_en()
        self.setWindowTitle(t("sponsor_title"))
        self.setWindowFlags(
            Qt.WindowType.Tool
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowCloseButtonHint
        )
        self.setFixedWidth(360)

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 16)
        root.setSpacing(10)

        if auto_triggered:
            hdr_txt = (
                f"Thanks for using TFT S19 Assistant for {max(3.0, usage_hours):.1f}+ hours!"
                if en else
                f"感谢陪伴！你已累计使用助手超过 {max(3.0, usage_hours):.1f} 小时"
            )
        else:
            hdr_txt = "Free & Open Source — Good Luck Climbing!" if en else "开源免费，祝把把吃鸡！"
        hdr = QLabel(hdr_txt)
        hdr.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hdr.setWordWrap(True)
        hdr.setStyleSheet("color: #FFE594; font-size: 14px; font-weight: 800;")
        root.addWidget(hdr)

        sub = QLabel(
            (
                "If you find this overlay helpful, feel free to leave a tip.\n"
                "Your support is what keeps updates going!"
            )
            if en else
            (
                "如果觉得不错，就赞赏一下吧，你的赞赏是我更新的动力！\n"
                "本工具开源免费、纯只读无风险，感谢支持~"
            )
        )
        sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        sub.setWordWrap(True)
        sub.setStyleSheet("color: #CBD6E2; font-size: 11px;")
        root.addWidget(sub)

        qr_frame = QFrame()
        qr_frame.setStyleSheet(
            "QFrame { background: #FFFFFF; border: 2px solid #C8AA6E; border-radius: 10px; }"
        )
        ql = QVBoxLayout(qr_frame)
        ql.setContentsMargins(8, 8, 8, 8)
        qr_lbl = QLabel()
        qr_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        qr_path = _resolve_asset_path("assets/sponsor_qr.jpg")
        if qr_path:
            pm = QPixmap(str(qr_path)).scaled(
                268,
                268,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            qr_lbl.setPixmap(pm)
        else:
            qr_lbl.setText("QR image not found (assets/sponsor_qr.jpg)" if en else "赞赏码图片未找到（assets/sponsor_qr.jpg）")
            qr_lbl.setStyleSheet("color: #333333; font-size: 12px;")
        ql.addWidget(qr_lbl)
        root.addWidget(qr_frame, 0, Qt.AlignmentFlag.AlignHCenter)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        if auto_triggered:
            btn_later = QPushButton("Later" if en else "下次再说")
            btn_later.setProperty("active", "true")
            btn_later.clicked.connect(self.accept)
            btn_row.addWidget(btn_later, 1)
        else:
            btn_close = QPushButton(t("close"))
            btn_close.setProperty("active", "true")
            btn_close.clicked.connect(self.accept)
            btn_row.addStretch()
            btn_row.addWidget(btn_close)
            btn_row.addStretch()
        root.addLayout(btn_row)


class QuickGuideDialog(QDialog):
    """First-launch concise hotkey & controls cheat-sheet popup (also reopenable from Settings)."""

    dismissed = Signal(bool)  # dont_show_again

    def __init__(self, first_launch: bool = True, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        en = is_en()
        self.setWindowTitle(t("guide_title"))
        self.setWindowFlags(
            Qt.WindowType.Tool
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowCloseButtonHint
        )
        self.setFixedWidth(500)

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)

        hdr = QLabel(
            "🎯 30-Second Quick Start · Controls & Hotkeys"
            if en else
            "🎯 30 秒上手 · 常用快捷键与操控说明"
        )
        hdr.setStyleSheet("color: #FFE594; font-size: 15px; font-weight: 800;")
        root.addWidget(hdr)

        sub = QLabel(
            "100% read-only & ToS-friendly (no memory reading, no DLL injection, no auto-clicks). Run as Admin for fullscreen topmost."
            if en else
            "纯只读绿色信息工具（不改游戏、不自动操作），全屏模式下管理员启动可稳稳置顶。"
        )
        sub.setWordWrap(True)
        sub.setStyleSheet("color: #9FB2C4; font-size: 11px;")
        root.addWidget(sub)

        rows = (
            [
                ("Auto Badges", "Automatically detects Augment / Artifact / Radiant choice screens and floats click-through S/A/B/C tier pills directly above each card."),
                ("Ctrl + 5 / F3", "Full-screen OCR scan anytime: detects board traits & shop units to recommend best comps on the left."),
                ("F4 / Code", "Press F4 (or enable Auto-Copy in Settings) to copy the official Team Planner code → Ctrl+V in-game."),
                ("Home / F1", "Hide / Show the entire overlay (leaves a tiny 'S19 Show' pill at top-left). Press F2 for compact mode."),
                ("Drag Panels", "Drag Bottom-Left Core Items and Bottom-Right 4x7 Hex Board anywhere; double-click header to reset corner."),
                ("Top-Left Hub", "Click 'S19 ▲' to collapse the left nav so traits are never blocked; Left-click icon to mute, Right-click for Flex units."),
            ]
            if en else
            [
                ("自动贴标", "出现海克斯 / 神器 / 光明选择界面时自动识屏，1秒内在每个卡片正上方悬浮 S/A/B/C 评级与适配英雄（无需按键，点击穿透不挡选牌）"),
                ("Ctrl + 5 / F3", "随时一键全屏分析：识别场上羁绊与商店来牌，在左侧自动列出最适合转的推荐阵容"),
                ("F4 / 小队码", "按 F4 一键复制官方小队规划器代码（或在「设置」开启切换阵容自动复制）→ 游戏内小队规划器按 Ctrl+V 直接导入"),
                ("Home / F1", "一键隐藏 / 展开全部悬浮窗（隐藏后左上角保留「S19 展开」小按钮）；按 F2 开关底部面板；Alt + ↑/↓ 切阵容"),
                ("自由拖动", "左下「✥ 核心装备」和右下「✥ 推荐站位」可按住标题栏或空白处自由拖动，双击恢复角落；点「收起」折叠、点「×」关闭"),
                ("左上主栏操作", "点「S19 ▲」单独收起左侧菜单(阵容~退出)不挡羁绊；左键头像屏蔽(×)、右键加打工棋子；最底红色「退出」关闭"),
            ]
        )

        card = QFrame()
        card.setStyleSheet(
            "QFrame { background: rgba(16, 26, 36, 225); border: 1px solid #6E5629; border-radius: 6px; }"
        )
        cl = QVBoxLayout(card)
        cl.setContentsMargins(12, 10, 12, 10)
        cl.setSpacing(8)

        for key_txt, desc_txt in rows:
            r = QHBoxLayout()
            r.setSpacing(10)
            k = QLabel(key_txt)
            k.setFixedWidth(106)
            k.setAlignment(Qt.AlignmentFlag.AlignCenter)
            k.setStyleSheet(
                "background: rgba(200, 170, 110, 0.16); border: 1px solid #B5924E; "
                "border-radius: 4px; color: #FFE594; font-weight: 800; font-size: 11px; padding: 3px 4px;"
            )
            d = QLabel(desc_txt)
            d.setWordWrap(True)
            d.setStyleSheet("color: #E6EDF5; font-size: 11px; border: none; background: transparent;")
            r.addWidget(k, 0, Qt.AlignmentFlag.AlignTop)
            r.addWidget(d, 1)
            cl.addLayout(r)
        root.addWidget(card)

        foot = QHBoxLayout()
        self.chk_dont = QCheckBox(
            "Don't show automatically next time (reopen in Settings)"
            if en else
            "下次不再自动弹出（可在设置中重看）"
        )
        self.chk_dont.setChecked(True)
        self.chk_dont.setVisible(first_launch)
        foot.addWidget(self.chk_dont, 1)

        btn_ok = QPushButton(t("start_playing"))
        btn_ok.setProperty("active", "true")
        btn_ok.clicked.connect(self._on_ok)
        foot.addWidget(btn_ok)
        root.addLayout(foot)

    def _on_ok(self) -> None:
        self.dismissed.emit(self.chk_dont.isChecked())
        self.accept()

    def closeEvent(self, event) -> None:
        self.dismissed.emit(self.chk_dont.isChecked())
        super().closeEvent(event)
