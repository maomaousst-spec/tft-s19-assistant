"""Floating Ctrl+5 Choice Analyzer card & browseable Augment / Artifact / Radiant Tier Dialog."""
from __future__ import annotations

from typing import Dict, List, Optional

from PySide6.QtCore import QPoint, QRect, Qt, Signal
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from data.analyzer import (
    AugmentAnalysis,
    S19RatingEngine,
    ScreenAnalysisResult,
    SpecialItemAnalysis,
)
from data.image_cache import ImageCache
from i18n import is_en, t
from models import SeasonDataset, TeamComp
from ui.theme import TIER_COLORS
from ui.widgets import ChampionTileWidget, ChampionTooltipCard, ItemIconWidget


def _make_tier_badge(tier: str) -> QLabel:
    fg, bg = TIER_COLORS.get(tier, ("#D0D7DE", "#1E252D"))
    lbl = QLabel(tier)
    lbl.setFixedSize(28, 22)
    lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
    lbl.setStyleSheet(
        f"background: {bg}; color: {fg}; border: 1px solid {fg}; "
        "border-radius: 4px; font-weight: 800; font-size: 11px;"
    )
    return lbl


class ChoiceAnalyzerWindow(QFrame):
    """Non-activating floating overlay card showing Ctrl+5 detected Augments / Artifacts / Radiants."""

    comp_selected = Signal(str)  # comp_id

    def __init__(self, img_cache: ImageCache, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.img_cache = img_cache
        self.setObjectName("TooltipCard")
        self.setWindowFlags(
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setFixedWidth(480)

        self._root = QVBoxLayout(self)
        self._root.setContentsMargins(12, 10, 12, 10)
        self._root.setSpacing(8)

    def _clear_layout(self, lay) -> None:
        while lay.count():
            it = lay.takeAt(0)
            w = it.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()
            elif it.layout():
                self._clear_layout(it.layout())

    def show_result(
        self,
        res: ScreenAnalysisResult,
        ds: SeasonDataset,
        anchor_pos: QPoint,
    ) -> None:
        self._clear_layout(self._root)

        # Header
        hdr = QHBoxLayout()
        title = QLabel("🎯 Ctrl+5 识屏选牌分析")
        title.setStyleSheet("color: #FFE594; font-size: 14px; font-weight: 800; border: none;")
        hdr.addWidget(title)
        hdr.addStretch()
        btn_close = QPushButton("关闭 ×")
        btn_close.setFixedHeight(22)
        btn_close.setStyleSheet("font-size: 11px; padding: 1px 8px;")
        btn_close.clicked.connect(self.hide)
        hdr.addWidget(btn_close)
        self._root.addLayout(hdr)

        # Summary pills of what was detected
        summary_parts = []
        if res.detected_augments:
            summary_parts.append(f"海克斯 {len(res.detected_augments)} 个")
        if res.detected_items:
            summary_parts.append(f"神器/光明 {len(res.detected_items)} 件")
        if res.detected_traits:
            summary_parts.append("羁绊：" + "/".join(t.name for t in res.detected_traits[:5]))
        if res.detected_champions:
            summary_parts.append("商店：" + "/".join(c.display_name for c in res.detected_champions[:5]))
        if summary_parts:
            slbl = QLabel("  ·  ".join(summary_parts))
            slbl.setWordWrap(True)
            slbl.setStyleSheet("color: #82CFFF; font-size: 11px; border: none;")
            self._root.addWidget(slbl)

        # Section 1: Detected Augments (海克斯评级)
        if res.detected_augments:
            sh = QLabel("强化符文（海克斯）评级 — 按屏幕从左到右")
            sh.setStyleSheet("color: #C8AA6E; font-weight: 700; font-size: 12px; border: none;")
            self._root.addWidget(sh)

            ranked = sorted(res.detected_augments, key=lambda x: x.score, reverse=True)
            best_name = ranked[0].augment.name if ranked else ""

            for a in res.detected_augments:
                is_best = (a.augment.name == best_name and len(res.detected_augments) > 1)
                card = QFrame()
                card.setStyleSheet(
                    f"QFrame {{ background: {'rgba(44, 72, 62, 225)' if is_best else 'rgba(18, 29, 41, 220)'}; "
                    f"border: 1px solid {'#52E09B' if is_best else '#594624'}; border-radius: 5px; }}"
                )
                cl = QVBoxLayout(card)
                cl.setContentsMargins(8, 6, 8, 6)
                cl.setSpacing(4)

                top = QHBoxLayout()
                top.setSpacing(6)
                top.addWidget(_make_tier_badge(a.tier))
                top.addWidget(ItemIconWidget(a.augment.image_url, self.img_cache, 24, "#8A6D35"))
                nm = QLabel(a.augment.name + ("  [推荐首选]" if is_best else ""))
                nm.setStyleSheet(
                    f"color: {'#7FFFC0' if is_best else '#FFF4D2'}; font-weight: 700; font-size: 12px; border: none; background: transparent;"
                )
                top.addWidget(nm, 1)
                cat_lbl = QLabel(a.category)
                cat_lbl.setStyleSheet(
                    "color: #C8AA6E; font-size: 10px; background: rgba(200,170,110,0.14); "
                    "border: 1px solid #6E5629; border-radius: 3px; padding: 1px 5px;"
                )
                top.addWidget(cat_lbl)
                cl.addLayout(top)

                if a.avg_placement is not None and a.samples > 0:
                    st_text = (
                        f"Live: Top4 {a.top4_rate:.1f}% · Win {a.win_rate:.1f}% · Avg {a.avg_placement:.2f} ({a.samples:,})"
                        if is_en() else
                        f"实时数据：前四 {a.top4_rate:.1f}%  ·  吃鸡 {a.win_rate:.1f}%  ·  均排 {a.avg_placement:.2f}（{a.samples:,}场）"
                    )
                    if a.stage_summary:
                        st_text += f"  |  {a.stage_summary}"
                elif a.stage_summary or "端游" in (a.data_source or ""):
                    st_text = (
                        f"PC Tier (TFTAcademy): {a.stage_summary or a.tier}"
                        if is_en() else
                        f"PC端游分阶段：{a.stage_summary or a.tier}（TFTAcademy 世界冠军榜）"
                    )
                else:
                    st_text = ""
                if st_text:
                    stl = QLabel(st_text)
                    stl.setWordWrap(True)
                    stl.setStyleSheet("color: #7AD7FF; font-size: 10px; font-weight: 600; border: none; background: transparent;")
                    cl.addWidget(stl)

                if a.current_comp_fit:
                    fl = QLabel(a.current_comp_fit)
                    fl.setWordWrap(True)
                    is_warn = a.current_comp_fit.startswith(("⚠️", "💡"))
                    fl.setStyleSheet(
                        f"color: {'#FF9E57' if is_warn else '#FFD659'}; font-weight: 700; font-size: 11px; border: none; background: transparent;"
                    )
                    cl.addWidget(fl)

                dl = QLabel(a.summary)
                dl.setWordWrap(True)
                dl.setStyleSheet("color: #CBD6E2; font-size: 10px; border: none; background: transparent;")
                cl.addWidget(dl)

                if a.matching_comps:
                    crow = QHBoxLayout()
                    crow.setSpacing(4)
                    clbl = QLabel("适配阵容:")
                    clbl.setStyleSheet("color: #8EA1B2; font-size: 10px; border: none; background: transparent;")
                    crow.addWidget(clbl)
                    for mc in a.matching_comps[:2]:
                        b = QPushButton(mc.name[:14])
                        b.setFixedHeight(20)
                        b.setStyleSheet("font-size: 10px; padding: 1px 6px;")
                        b.clicked.connect(lambda _=False, cid=mc.comp_id: self.comp_selected.emit(cid))
                        crow.addWidget(b)
                    crow.addStretch()
                    cl.addLayout(crow)

                self._root.addWidget(card)

        # Section 2: Detected Artifacts / Radiant Items (神器 / 光明强度与适合谁)
        if res.detected_items:
            sh = QLabel("神器 / 光明装备强度与适配英雄")
            sh.setStyleSheet("color: #C8AA6E; font-weight: 700; font-size: 12px; border: none;")
            self._root.addWidget(sh)

            ranked_it = sorted(res.detected_items, key=lambda x: x.score, reverse=True)
            best_it = ranked_it[0].equip.api_name if ranked_it else ""

            for it in res.detected_items:
                is_best = (it.equip.api_name == best_it and len(res.detected_items) > 1)
                card = QFrame()
                card.setStyleSheet(
                    f"QFrame {{ background: {'rgba(46, 62, 74, 225)' if is_best else 'rgba(18, 29, 41, 220)'}; "
                    f"border: 1px solid {'#FFD659' if is_best else '#594624'}; border-radius: 5px; }}"
                )
                cl = QVBoxLayout(card)
                cl.setContentsMargins(8, 6, 8, 6)
                cl.setSpacing(4)

                top = QHBoxLayout()
                top.setSpacing(6)
                top.addWidget(_make_tier_badge(it.tier))
                top.addWidget(ItemIconWidget(it.equip.image_url, self.img_cache, 26, "#E2C278", it.equip.effect))
                nm = QLabel(f"【{it.kind}】{it.equip.name}" + ("  [版本首选]" if is_best else ""))
                nm.setStyleSheet(
                    f"color: {'#FFE58F' if is_best else '#FFF4D2'}; font-weight: 700; font-size: 12px; border: none; background: transparent;"
                )
                top.addWidget(nm, 1)
                cl.addLayout(top)

                if it.avg_placement is not None and it.samples > 0:
                    stl = QLabel(
                        f"Live: Top4 {it.top4_rate:.1f}% · Win {it.win_rate:.1f}% · Avg {it.avg_placement:.2f} ({it.samples:,})"
                        if is_en() else
                        f"实时数据：前四 {it.top4_rate:.1f}%  ·  吃鸡 {it.win_rate:.1f}%  ·  均排 {it.avg_placement:.2f}（{it.samples:,}场）"
                    )
                    stl.setStyleSheet("color: #7AD7FF; font-size: 10px; font-weight: 600; border: none; background: transparent;")
                    cl.addWidget(stl)

                nl = QLabel(it.note)
                nl.setWordWrap(True)
                nl.setStyleSheet("color: #CBD6E2; font-size: 10px; border: none; background: transparent;")
                cl.addWidget(nl)

                if it.current_comp_holders:
                    cur_names = "、".join(c.display_name for c in it.current_comp_holders)
                    chl = QLabel(f"★ 当前阵容最适合给：{cur_names}")
                    chl.setStyleSheet("color: #7FFFC0; font-weight: 700; font-size: 11px; border: none; background: transparent;")
                    cl.addWidget(chl)

                if it.best_holders:
                    hrow = QHBoxLayout()
                    hrow.setSpacing(4)
                    hl = QLabel("实战最适合:")
                    hl.setStyleSheet("color: #C8AA6E; font-size: 10px; border: none; background: transparent;")
                    hrow.addWidget(hl)
                    for ch in it.best_holders[:5]:
                        tile = ChampionTileWidget(ch, self.img_cache, size=26, show_name=False)
                        hst = it.holder_stats.get(ch.api_name, "")
                        if hst:
                            tile.setToolTip(f"{ch.display_name}：{hst}")
                        hrow.addWidget(tile)
                        cn = QLabel(ch.display_name)
                        cn.setStyleSheet("color: #EFE8D8; font-size: 10px; border: none; background: transparent;")
                        if hst:
                            cn.setToolTip(hst)
                        hrow.addWidget(cn)
                    hrow.addStretch()
                    cl.addLayout(hrow)

                self._root.addWidget(card)

        self._root.activate()
        self.resize(self.width(), self.sizeHint().height())
        self.adjustSize()

        screen = self.screen().availableGeometry() if self.screen() else QRect(0, 0, 1920, 1080)
        x = min(anchor_pos.x(), screen.right() - self.width() - 8)
        y = min(max(anchor_pos.y(), screen.top() + 8), screen.bottom() - self.height() - 8)
        self.move(x, y)
        self.show()


class MetaTierDialog(QDialog):
    """Browseable & searchable S19 Tier List for Augments (355), Artifacts (32), and Radiants (37)."""

    comp_selected = Signal(str)

    def __init__(
        self,
        ds: SeasonDataset,
        img_cache: ImageCache,
        engine: S19RatingEngine,
        current_comp: Optional[TeamComp],
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.ds = ds
        self.img_cache = img_cache
        self.engine = engine
        self.current_comp = current_comp
        self._tab = "海克斯"
        self._tier_filter = "全部"
        self.champ_tooltip = ChampionTooltipCard(self.img_cache)

        self.setWindowTitle(
            f"{ds.season_id.upper()} Augment / Artifact / Radiant / Emblem Tier List"
            if is_en() else
            f"{ds.season_id.upper()} 海克斯 / 神器 / 光明装备 / 纹章 实时强度榜"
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

        # Tabs + tier filter
        r1 = QHBoxLayout()
        r1.setSpacing(6)
        self._tab_btns: Dict[str, QPushButton] = {}
        tab_labels = {
            "海克斯": t("tab_aug"),
            "神器": t("tab_art"),
            "光明装备": t("tab_rad"),
            "纹章": "Emblems" if is_en() else "纹章",
        }
        for tb in ("海克斯", "神器", "光明装备", "纹章"):
            b = QPushButton(tab_labels[tb])
            b.setFixedHeight(26)
            b.setProperty("active", "true" if tb == self._tab else "false")
            b.clicked.connect(lambda _=False, tab_key=tb: self._set_tab(tab_key))
            r1.addWidget(b)
            self._tab_btns[tb] = b

        r1.addSpacing(12)
        self._tier_btns: Dict[str, QPushButton] = {}
        for tr in ("全部", "SS", "S", "A", "B", "C", "D"):
            b = QPushButton(tr)
            b.setFixedHeight(24)
            b.setStyleSheet("font-size: 11px; padding: 1px 7px;")
            b.setProperty("active", "true" if tr == "全部" else "false")
            b.clicked.connect(lambda _=False, lv=tr: self._set_tier(lv))
            r1.addWidget(b)
            self._tier_btns[tr] = b
        r1.addStretch()
        self.lbl_count = QLabel()
        self.lbl_count.setStyleSheet("color: #8EA1B2; font-size: 11px;")
        r1.addWidget(self.lbl_count)
        root.addLayout(r1)

        src_lbl = QLabel(f"数据来源：{self.engine.live_stats.summary_badge}（按实时均排/前四率自动分级）")
        src_lbl.setStyleSheet("color: #7AD7FF; font-size: 11px;")
        root.addWidget(src_lbl)

        self.search = QLineEdit()
        self.search.setPlaceholderText("搜索海克斯名 / 神器名 / 光明装 / 适合的英雄或效果（如：悬枪 / 智慧末刃 / 薇恩 / 经济）")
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

    def _set_tab(self, tab: str) -> None:
        self._tab = tab
        for k, b in self._tab_btns.items():
            b.setProperty("active", "true" if k == tab else "false")
            b.style().unpolish(b)
            b.style().polish(b)
        self._rebuild()

    def _set_tier(self, t: str) -> None:
        self._tier_filter = t
        for k, b in self._tier_btns.items():
            b.setProperty("active", "true" if k == t else "false")
            b.style().unpolish(b)
            b.style().polish(b)
        self._rebuild()

    def _rebuild(self) -> None:
        while self.grid.count():
            it = self.grid.takeAt(0)
            w = it.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()

        kw = self.search.text().strip().lower()

        if self._tab == "海克斯":
            ordered_augs = sorted(
                self.ds.augments.values(),
                key=lambda x: (1 if ("Plus" in (x.api_name or "") or "Minus" in (x.api_name or "") or x.name.endswith("+")) else 0, len(x.api_name or "")),
            )
            unique_map = {}
            for a in ordered_augs:
                if a.name not in unique_map:
                    unique_map[a.name] = a
            unique_augs = unique_map.values()
            rated = [self.engine.rate_augment(a, self.current_comp) for a in unique_augs]
            rated.sort(key=lambda x: (-x.score, x.augment.name))
            shown = []
            for a in rated:
                if self._tier_filter != "全部" and a.tier != self._tier_filter:
                    continue
                hay = f"{a.augment.name} {a.category} {a.augment.description} {a.current_comp_fit}".lower()
                if kw and kw not in hay:
                    continue
                shown.append(a)
            self.lbl_count.setText(f"{len(shown)} 个海克斯")
            for idx, a in enumerate(shown[:80]):
                card = QFrame()
                card.setFixedWidth(374)
                card.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Minimum)
                card.setStyleSheet(
                    "QFrame { background: rgba(18, 29, 41, 225); border: 1px solid #594624; border-radius: 5px; }"
                )
                cl = QVBoxLayout(card)
                cl.setContentsMargins(8, 6, 8, 6)
                cl.setSpacing(3)
                top = QHBoxLayout()
                top.setSpacing(6)
                top.addWidget(_make_tier_badge(a.tier))
                top.addWidget(ItemIconWidget(a.augment.image_url, self.img_cache, 22, "#8A6D35"))
                nm = QLabel(a.augment.name)
                nm.setStyleSheet("color: #FFF4D2; font-weight: 700; font-size: 12px; border: none; background: transparent;")
                top.addWidget(nm, 1)
                tier_txt = {1: "白银", 2: "黄金", 3: "棱彩"}.get(a.augment.tier, "")
                clbl = QLabel(f"{tier_txt}·{a.category}")
                clbl.setStyleSheet("color: #C8AA6E; font-size: 10px; border: none; background: transparent;")
                top.addWidget(clbl)
                cl.addLayout(top)
                if a.avg_placement is not None and a.samples > 0:
                    st_s = (
                        f"Top4 {a.top4_rate:.0f}% · Win {a.win_rate:.0f}% · Avg {a.avg_placement:.2f} ({a.samples:,})"
                        if is_en() else
                        f"前四 {a.top4_rate:.0f}% · 吃鸡 {a.win_rate:.0f}% · 均排 {a.avg_placement:.2f} ({a.samples:,}场)"
                    )
                    if a.stage_summary:
                        st_s += f" | {a.stage_summary}"
                elif a.stage_summary or "端游" in (a.data_source or ""):
                    st_s = (
                        f"PC TFTAcademy: {a.stage_summary or a.tier}"
                        if is_en() else
                        f"PC端游分阶段：{a.stage_summary or a.tier} · TFTAcademy"
                    )
                else:
                    st_s = ""
                if st_s:
                    stl = QLabel(st_s)
                    stl.setWordWrap(True)
                    stl.setStyleSheet("color: #7AD7FF; font-size: 10px; font-weight: 600; border: none; background: transparent;")
                    cl.addWidget(stl)
                if a.current_comp_fit:
                    fl = QLabel(a.current_comp_fit)
                    fl.setWordWrap(True)
                    is_warn = a.current_comp_fit.startswith(("⚠️", "💡"))
                    fl.setStyleSheet(
                        f"color: {'#FF9E57' if is_warn else '#7FFFC0'}; font-size: 10px; font-weight: 700; border: none; background: transparent;"
                    )
                    cl.addWidget(fl)
                dl = QLabel(a.summary)
                dl.setWordWrap(True)
                dl.setToolTip(a.augment.description)
                dl.setStyleSheet("color: #9FB2C4; font-size: 10px; border: none; background: transparent;")
                cl.addWidget(dl)
                self.grid.addWidget(card, idx // 2, idx % 2)
        else:
            if self._tab == "纹章":
                equips = [e for e in self.ds.equips.values() if e.is_show and (e.item_type == "5" or e.is_emblem)]
            else:
                target_type = "6" if self._tab == "神器" else "3"
                equips = [
                    e for e in self.ds.equips.values()
                    if e.is_show and e.item_type == target_type and "宝箱" not in e.name
                ]
            rated_it = [self.engine.rate_special_item(e, self.current_comp) for e in equips]
            rated_it.sort(key=lambda x: (-x.score, x.avg_placement or 9.9, x.equip.name))
            shown_it = []
            for it in rated_it:
                if self._tier_filter != "全部" and it.tier != self._tier_filter:
                    continue
                holder_str = " ".join(c.display_name for c in it.best_holders + it.current_comp_holders)
                hay = f"{it.equip.name} {it.note} {it.equip.effect} {holder_str}".lower()
                if kw and kw not in hay:
                    continue
                shown_it.append(it)
            self.lbl_count.setText(f"{len(shown_it)} 件{self._tab}")
            for idx, it in enumerate(shown_it):
                card = QFrame()
                card.setFixedWidth(374)
                card.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Minimum)
                card.setStyleSheet(
                    "QFrame { background: rgba(18, 29, 41, 225); border: 1px solid #594624; border-radius: 5px; }"
                )
                cl = QVBoxLayout(card)
                cl.setContentsMargins(8, 6, 8, 6)
                cl.setSpacing(4)
                top = QHBoxLayout()
                top.setSpacing(6)
                top.addWidget(_make_tier_badge(it.tier))
                top.addWidget(ItemIconWidget(it.equip.image_url, self.img_cache, 26, "#E2C278", it.equip.effect))
                nm = QLabel(it.equip.name)
                nm.setStyleSheet("color: #FFF4D2; font-weight: 700; font-size: 12px; border: none; background: transparent;")
                top.addWidget(nm, 1)
                cl.addLayout(top)
                if it.avg_placement is not None and it.samples > 0:
                    rec_tot = max(1, self.engine.live_stats.record_count)
                    pick_p = it.samples / rec_tot * 100.0
                    niche = " [小众]" if (self._tab == "神器" and it.samples < 300) else ""
                    stl = QLabel(
                        f"PC Top4 {it.top4_rate:.0f}% · Win {it.win_rate:.0f}% · Avg {it.avg_placement:.2f} · {it.samples:,}{niche}"
                        if is_en() else
                        f"PC大师+ 前四 {it.top4_rate:.0f}% · 吃鸡 {it.win_rate:.0f}% · 均排 {it.avg_placement:.2f} · {it.samples:,}场{niche}"
                    )
                    stl.setStyleSheet("color: #7AD7FF; font-size: 10px; font-weight: 600; border: none; background: transparent;")
                    cl.addWidget(stl)
                if it.matching_comps and self._tab in ("纹章", "光明装备"):
                    import re as _re
                    c_nms = " / ".join(
                        _re.sub(r"^【[^】]+】\s*", "", mc.name).replace(" [表]", "").strip()[:12]
                        for mc in it.matching_comps[:3]
                    )
                    mcl = QLabel(("Fit Comps: " if is_en() else "适配阵容：") + c_nms)
                    mcl.setStyleSheet("color: #FFE082; font-size: 10px; font-weight: 700; border: none; background: transparent;")
                    cl.addWidget(mcl)
                nl = QLabel(it.note)
                nl.setWordWrap(True)
                nl.setToolTip(it.equip.effect)
                nl.setStyleSheet("color: #A9BACB; font-size: 10px; border: none; background: transparent;")
                cl.addWidget(nl)
                if it.current_comp_holders:
                    cur_s = "、".join(c.display_name for c in it.current_comp_holders)
                    chl = QLabel(f"★ 当前阵容首选：{cur_s}")
                    chl.setStyleSheet("color: #7FFFC0; font-size: 10px; font-weight: 700; border: none; background: transparent;")
                    cl.addWidget(chl)
                if it.best_holders:
                    hrow = QHBoxLayout()
                    hrow.setSpacing(4)
                    hl = QLabel("实战适合:")
                    hl.setStyleSheet("color: #C8AA6E; font-size: 10px; border: none; background: transparent;")
                    hrow.addWidget(hl)
                    for ch in it.best_holders[:5]:
                        tile = ChampionTileWidget(ch, self.img_cache, size=24, show_name=False)
                        hst = it.holder_stats.get(ch.api_name, "")
                        tile.hovered.connect(
                            lambda api, pos: self.champ_tooltip.show_champion(
                                self.ds.champions[api], pos, self.ds, show_action_hint=False
                            )
                        )
                        tile.unhovered.connect(self.champ_tooltip.hide)
                        if hst:
                            tile.setToolTip(f"{ch.display_name}：{hst}")
                        hrow.addWidget(tile)
                    hrow.addStretch()
                    cl.addLayout(hrow)
                self.grid.addWidget(card, idx // 2, idx % 2)
        self.grid.activate()
        self.wrap.adjustSize()
        self._scroll.verticalScrollBar().setValue(0)

    def closeEvent(self, event) -> None:
        self.champ_tooltip.hide()
        super().closeEvent(event)


class _FloatingChoicePill(QFrame):
    """Click-through ARAMKit-style rating pill floating directly above each Augment / Artifact card."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowFlags(
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowDoesNotAcceptFocus
            | Qt.WindowType.WindowTransparentForInput
        )
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._lay = QVBoxLayout(self)
        self._lay.setContentsMargins(8, 5, 8, 5)
        self._lay.setSpacing(2)

    def _clear(self) -> None:
        while self._lay.count():
            it = self._lay.takeAt(0)
            w = it.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()
            elif it.layout():
                while it.layout().count():
                    sub = it.layout().takeAt(0)
                    sw = sub.widget()
                    if sw is not None:
                        sw.hide()
                        sw.setParent(None)
                        sw.deleteLater()

    def set_augment(self, a: AugmentAnalysis, is_best: bool) -> None:
        self._clear()
        self.setMaximumWidth(360)
        is_bis = bool(getattr(a, "is_comp_bis", False))
        if is_best:
            bg = "rgba(20, 48, 42, 240)"
            bd = "2px solid #52E09B"
        elif is_bis:
            bg = "rgba(48, 38, 18, 240)"
            bd = "2px solid #FFD659"
        else:
            bg = "rgba(14, 22, 32, 232)"
            bd = "1.5px solid #C8AA6E"
        self.setStyleSheet(f"QFrame {{ background: {bg}; border: {bd}; border-radius: 7px; }}")
        r1 = QHBoxLayout()
        r1.setSpacing(5)
        r1.addWidget(_make_tier_badge(a.tier))
        nm = QLabel(a.augment.label()[:14 if is_en() else 10])
        nm.setStyleSheet("color: #FFF4D2; font-weight: 800; font-size: 12px; border: none; background: transparent;")
        r1.addWidget(nm)
        if is_bis:
            bis_tag = QLabel("🔥COMP BIS" if is_en() else "🔥阵容推荐")
            bis_tag.setStyleSheet(
                "color: #1F1200; background: #FFD659; border-radius: 3px; "
                "font-weight: 800; font-size: 10px; padding: 1px 4px; border: none;"
            )
            r1.addWidget(bis_tag)
        if is_best:
            tag = QLabel(t("best_pick"))
            tag.setStyleSheet(
                "color: #0D1F18; background: #52E09B; border-radius: 3px; "
                "font-weight: 800; font-size: 10px; padding: 1px 4px; border: none;"
            )
            r1.addWidget(tag)
        r1.addStretch()
        self._lay.addLayout(r1)

        if a.avg_placement is not None and a.samples > 0:
            st = t("stat_fmt", avg=a.avg_placement, top4=a.top4_rate, win=(a.win_rate or 0.0), n=a.samples)
        elif a.stage_summary:
            st = f"PC: {a.stage_summary}" if is_en() else f"PC端游 · {a.stage_summary}"
        else:
            st = f"PC {a.tier} · {a.category}" if is_en() else f"PC端游 {a.tier} · {a.category}"
        lbl_st = QLabel(st)
        lbl_st.setStyleSheet("color: #7AD7FF; font-size: 10px; font-weight: 700; border: none; background: transparent;")
        self._lay.addWidget(lbl_st)

        if a.current_comp_fit:
            fl = QLabel(a.current_comp_fit)
            fl.setWordWrap(True)
            is_warn = a.current_comp_fit.startswith(("⚠️", "💡"))
            fl.setStyleSheet(
                f"color: {'#FF9E57' if is_warn else '#FFD659'}; font-size: 10px; font-weight: 700; border: none; background: transparent;"
            )
            self._lay.addWidget(fl)

        self._lay.activate()
        self.adjustSize()

    def set_special_item(self, it: SpecialItemAnalysis, is_best: bool) -> None:
        self._clear()
        self.setStyleSheet(
            f"QFrame {{ background: {'rgba(36, 44, 24, 238)' if is_best else 'rgba(14, 22, 32, 232)'}; "
            f"border: {'2px solid #FFD659' if is_best else '1.5px solid #C8AA6E'}; border-radius: 7px; }}"
        )
        self.setMaximumWidth(240)
        r1 = QHBoxLayout()
        r1.setSpacing(4)
        r1.addWidget(_make_tier_badge(it.tier))
        nm = QLabel(it.equip.label()[:13 if is_en() else 8])
        nm.setStyleSheet("color: #FFF4D2; font-weight: 800; font-size: 11px; border: none; background: transparent;")
        r1.addWidget(nm)
        if is_best:
            tag = QLabel(t("best_pick"))
            tag.setStyleSheet(
                "color: #1A1405; background: #FFD659; border-radius: 3px; "
                "font-weight: 800; font-size: 9px; padding: 1px 3px; border: none;"
            )
            r1.addWidget(tag)
        r1.addStretch()
        self._lay.addLayout(r1)

        if it.avg_placement is not None and it.samples > 0:
            st = t("stat_fmt", avg=it.avg_placement, top4=it.top4_rate, win=(it.win_rate or 0.0), n=it.samples)
            lbl_st = QLabel(st)
            lbl_st.setStyleSheet("color: #7AD7FF; font-size: 9px; font-weight: 700; border: none; background: transparent;")
            self._lay.addWidget(lbl_st)

        holders = it.current_comp_holders or it.best_holders[:3]
        if holders:
            prefix = t("give_cur") if it.current_comp_holders else t("give_best")
            hl = QLabel(prefix + "/".join(c.label() for c in holders[:3]))
            hl.setStyleSheet(
                f"color: {'#7FFFC0' if it.current_comp_holders else '#FFE082'}; "
                "font-size: 10px; font-weight: 700; border: none; background: transparent;"
            )
            self._lay.addWidget(hl)

        self._lay.activate()
        self.adjustSize()


class FloatingChoiceBadgesManager:
    """Manages click-through rating badges positioned directly above each Augment / Artifact card."""

    def __init__(self) -> None:
        self._pills: List[_FloatingChoicePill] = [_FloatingChoicePill() for _ in range(5)]
        self._active_key: str = ""
        self._win32_styled: set[int] = set()

    @property
    def is_showing(self) -> bool:
        return bool(self._active_key)

    def visible_windows(self) -> List[QWidget]:
        return [p for p in self._pills if p.isVisible()]

    def _apply_clickthrough_win32(self, pill: _FloatingChoicePill) -> None:
        try:
            import win32con
            import win32gui
            hwnd = int(pill.winId())
            if hwnd not in self._win32_styled:
                ex = win32gui.GetWindowLong(hwnd, win32con.GWL_EXSTYLE)
                new_ex = (
                    ex
                    | win32con.WS_EX_TOPMOST
                    | win32con.WS_EX_NOACTIVATE
                    | win32con.WS_EX_TRANSPARENT
                    | win32con.WS_EX_TOOLWINDOW
                )
                if new_ex != ex:
                    win32gui.SetWindowLong(hwnd, win32con.GWL_EXSTYLE, new_ex)
                self._win32_styled.add(hwnd)
            win32gui.SetWindowPos(
                hwnd,
                win32con.HWND_TOPMOST,
                0, 0, 0, 0,
                win32con.SWP_NOMOVE | win32con.SWP_NOSIZE | win32con.SWP_NOACTIVATE | win32con.SWP_SHOWWINDOW,
            )
        except Exception:
            pass

    def hide_all(self) -> None:
        self._active_key = ""
        for p in self._pills:
            if p.isVisible():
                p.hide()

    def show_result(self, res: ScreenAnalysisResult, anchor_rect: QRect, opacity: float = 0.95) -> None:
        entries = []
        if res.detected_augments:
            best_name = max(res.detected_augments, key=lambda x: x.score).augment.name
            for a in res.detected_augments[:4]:
                if a.screen_anchor_norm:
                    entries.append(("aug", a, a.augment.name == best_name and len(res.detected_augments) > 1, a.screen_anchor_norm))
        elif res.detected_items:
            best_api = max(res.detected_items, key=lambda x: x.score).equip.api_name
            for it in res.detected_items[:5]:
                if it.screen_anchor_norm:
                    entries.append(("item", it, it.equip.api_name == best_api and len(res.detected_items) > 1, it.screen_anchor_norm))

        if not entries:
            self.hide_all()
            return

        key = "|".join(
            f"{k}:{(obj.augment.name if k == 'aug' else obj.equip.api_name)}@{round(pos[0], 2)},{round(pos[1], 2)}"
            for k, obj, _, pos in entries
        )
        if key == self._active_key:
            for p in self._pills[:len(entries)]:
                if p.isVisible():
                    self._apply_clickthrough_win32(p)
            return
        self._active_key = key

        # Hide extra pills
        for p in self._pills[len(entries):]:
            p.hide()

        # Position each badge cleanly directly ABOVE its card (offset above title/icon, zero overlap)
        last_right = anchor_rect.left() - 100
        # Sort left-to-right so anti-overlap adjustment flows smoothly
        entries.sort(key=lambda e: e[3][0])
        for idx, (kind, obj, is_best, (cx_n, ty_n)) in enumerate(entries):
            pill = self._pills[idx]
            if kind == "aug":
                pill.set_augment(obj, is_best)
                # Augment card icons sit ~16% height above the augment Chinese title text
                y_offset = int(anchor_rect.height() * 0.165)
            else:
                pill.set_special_item(obj, is_best)
                # Artifact/Radiant anvil cards sit at bottom (title ~0.91, card top ~0.82 -> float right above at ~0.73!)
                y_offset = int(anchor_rect.height() * 0.135)

            pill.setWindowOpacity(opacity)
            px = anchor_rect.left() + int(cx_n * anchor_rect.width()) - pill.width() // 2
            py = anchor_rect.top() + int(ty_n * anchor_rect.height()) - y_offset - pill.height()

            # Clamp cleanly inside screen and prevent horizontal collision if cards are close
            px = max(anchor_rect.left() + 8, min(anchor_rect.right() - pill.width() - 8, px))
            if px < last_right + 6 and abs(ty_n - entries[idx - 1][3][1]) < 0.08 if idx > 0 else False:
                px = min(anchor_rect.right() - pill.width() - 8, last_right + 6)
            py = max(anchor_rect.top() + 8, min(anchor_rect.bottom() - pill.height() - 8, py))
            last_right = px + pill.width()

            pill.move(px, py)
            pill.show()
            self._apply_clickthrough_win32(pill)
