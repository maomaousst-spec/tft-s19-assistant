"""Top-left primary control hub: Champion strip, mini nav, collapsible comp list & hover preview card."""
from __future__ import annotations

from typing import Dict, List, Optional, Set

from PySide6.QtCore import QPoint, QRect, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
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

from data.analyzer import CompRecommendation
from data.image_cache import ImageCache
from data.safe_url import safe_open_url
from i18n import is_en, t
from models import Champion, CompMember, SeasonDataset, TeamComp
from ui.theme import TIER_COLORS, cost_color
from ui.widgets import ChampionTileWidget, ChampionTooltipCard, ItemIconWidget


class CompPreviewCard(QFrame):
    """Floating all-in-one comp preview card shown to the right when hovering a comp row."""

    def __init__(self, img_cache: ImageCache, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.img_cache = img_cache
        self.setObjectName("TooltipCard")
        self.setWindowFlags(
            Qt.WindowType.ToolTip
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setFixedWidth(480)

        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(12, 10, 12, 10)
        self._layout.setSpacing(8)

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

    def _clear(self) -> None:
        self._clear_layout(self._layout)

    def show_comp(self, comp: TeamComp, ds: SeasonDataset, anchor_pos: QPoint) -> None:
        self._clear()

        # 1. Header: Tier badge + title + ranked metrics
        hdr = QHBoxLayout()
        hdr.setSpacing(8)
        fg, bg = TIER_COLORS.get(comp.tier, ("#D0D7DE", "#1E252D"))
        tier_lbl = QLabel(comp.tier)
        tier_lbl.setFixedSize(26, 22)
        tier_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        tier_lbl.setStyleSheet(
            f"background: {bg}; color: {fg}; border: 1px solid {fg}; "
            "border-radius: 4px; font-weight: 800; font-size: 11px;"
        )
        hdr.addWidget(tier_lbl)

        title_lbl = QLabel(comp.name)
        title_lbl.setStyleSheet("font-size: 14px; font-weight: 700; color: #FFF5DC;")
        hdr.addWidget(title_lbl, 1)

        src_lbl = QLabel(comp.source)
        src_lbl.setStyleSheet(
            "font-size: 10px; color: #C8AA6E; background: rgba(200,170,110,0.14); "
            "border: 1px solid #6E5629; border-radius: 3px; padding: 1px 5px;"
        )
        hdr.addWidget(src_lbl)
        self._layout.addLayout(hdr)

        if comp.avg_rank is not None:
            stats_txt = (
                f"均排 {comp.avg_rank:.2f}   ·   前四率 {comp.top4_rate or 0:.1f}%   ·   "
                f"登顶率 {comp.win_rate or 0:.1f}%   ·   样本 {comp.sample_count or 0}"
            )
            st_lbl = QLabel(stats_txt)
            st_lbl.setStyleSheet("color: #79D2FF; font-size: 11px; font-weight: 600;")
            self._layout.addWidget(st_lbl)

        # 2. Full lineup strip with items directly under each carry
        lineup_row = QHBoxLayout()
        lineup_row.setSpacing(5)
        for m in comp.members[:10]:
            ch = ds.champions.get(m.champion_api)
            if not ch:
                continue
            col_w = QWidget()
            col_l = QVBoxLayout(col_w)
            col_l.setContentsMargins(0, 0, 0, 0)
            col_l.setSpacing(2)
            col_l.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter)

            tile = ChampionTileWidget(
                ch,
                self.img_cache,
                size=42,
                is_three_star=m.is_three_star,
                is_carry=m.is_carry,
                show_name=False,
            )
            col_l.addWidget(tile)

            if m.items:
                eq_row = QHBoxLayout()
                eq_row.setContentsMargins(0, 0, 0, 0)
                eq_row.setSpacing(1)
                eq_row.setAlignment(Qt.AlignmentFlag.AlignCenter)
                for eapi in m.items[:3]:
                    eq = ds.equips.get(eapi)
                    if eq:
                        eq_row.addWidget(ItemIconWidget(eq.image_url, self.img_cache, 13))
                col_l.addLayout(eq_row)
            lineup_row.addWidget(col_w)
        lineup_row.addStretch()
        self._layout.addLayout(lineup_row)

        # 3. Augments (强化符文)
        if comp.augments_recomm or comp.augments_replace:
            aug_title = QLabel("强化符文")
            aug_title.setStyleSheet("color: #C8AA6E; font-weight: 700; font-size: 12px;")
            self._layout.addWidget(aug_title)

            for prefix, aug_ids in (("优先:", comp.augments_recomm[:4]), ("备选:", comp.augments_replace[:4])):
                if not aug_ids:
                    continue
                arow = QHBoxLayout()
                arow.setSpacing(6)
                plbl = QLabel(prefix)
                plbl.setStyleSheet("color: #9FB0C0; font-size: 11px;")
                arow.addWidget(plbl)
                for aid in aug_ids:
                    aug = ds.augments.get(aid)
                    if not aug:
                        continue
                    arow.addWidget(ItemIconWidget(aug.image_url, self.img_cache, 18, "#8A6D35"))
                    albl = QLabel(aug.name)
                    albl.setStyleSheet("color: #EFE8D8; font-size: 11px;")
                    arow.addWidget(albl)
                arow.addStretch()
                self._layout.addLayout(arow)

        # 4. Concise guide sections (开局 / 解锁 / 早期 / D牌 / 装备与克制)
        sections = [
            ("开局条件", comp.opening_note),
            ("解锁提示", comp.hero_task_info),
            ("早期过渡", comp.early_info),
            ("D牌节奏", comp.d_time),
            ("装备与克制", comp.equipment_info or comp.enemy_info),
            ("公众号攻略", "有外链攻略（选中后点击左侧「攻略」按钮打开）" if comp.guide_url else ""),
        ]
        for heading, text in sections:
            if not text:
                continue
            clipped = text if len(text) <= 130 else text[:130] + "…"
            sec_lbl = QLabel(f"<span style='color:#E2C278;font-weight:700;'>{heading}：</span>{clipped}")
            sec_lbl.setWordWrap(True)
            sec_lbl.setFixedWidth(454)
            sec_lbl.setStyleSheet("color: #D4DEE8; font-size: 11px;")
            self._layout.addWidget(sec_lbl)

        self._layout.activate()
        self.resize(self.width(), self.sizeHint().height())
        self.adjustSize()
        screen = self.screen().availableGeometry() if self.screen() else QRect(0, 0, 1920, 1080)
        x = min(anchor_pos.x(), screen.right() - self.width() - 8)
        y = min(max(anchor_pos.y(), screen.top() + 8), screen.bottom() - self.height() - 8)
        self.move(x, y)
        self.show()


class CompRowWidget(QFrame):
    """Single clickable & hoverable row inside the collapsible Comp List."""

    clicked = Signal(str)          # comp_id
    fav_toggled = Signal(str)      # comp_id
    hovered = Signal(str, QPoint)  # comp_id, top-right global anchor
    unhovered = Signal()

    def __init__(
        self,
        comp: TeamComp,
        is_fav: bool,
        is_selected: bool,
        reason_text: str = "",
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.comp = comp
        self.is_fav = is_fav
        self.is_selected = is_selected
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        has_sub = bool(reason_text or comp.avg_rank is not None or comp.source == "每日速报")
        self.setFixedHeight(40 if has_sub else 31)
        self._apply_style(False)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(5, 2, 5, 2)
        lay.setSpacing(5)

        fg, bg = TIER_COLORS.get(comp.tier, ("#D0D7DE", "#1E252D"))
        tier = QLabel(comp.tier)
        tier.setFixedSize(22, 18)
        tier.setAlignment(Qt.AlignmentFlag.AlignCenter)
        tier.setStyleSheet(
            f"background: {bg}; color: {fg}; border: 1px solid {fg}; "
            "border-radius: 3px; font-weight: 800; font-size: 9px;"
        )
        lay.addWidget(tier)

        mid = QVBoxLayout()
        mid.setContentsMargins(0, 0, 0, 0)
        mid.setSpacing(0)
        if is_en():
            # Build clean English title from top 2 carries when original name is Chinese
            en_title = comp.name if comp.name.isascii() else ""
            if not en_title:
                carries = [m.champion_api for m in comp.members if m.is_carry or m.items][:2]
                if not carries:
                    carries = [m.champion_api for m in comp.members[:2]]
                from i18n import api_to_en_name
                c_names = " & ".join(api_to_en_name(a, a) for a in carries)
                en_prefix = "[Custom] " if comp.source == "我的阵容" else ("[Sheet] " if comp.source == "表格导入" else "")
                en_title = f"{en_prefix}{c_names}"
            title_text = en_title
        else:
            import re as _re
            clean_nm = _re.sub(r"^【(?:大盘|严选|表格|我的)】\s*", "", comp.name or "").strip() or comp.name
            if comp.source == "我的阵容":
                title_text = f"[我的] {clean_nm}"
            elif comp.source == "表格导入":
                title_text = f"[表] {clean_nm}"
            else:
                title_text = clean_nm
        lbl_name = QLabel(title_text)
        lbl_name.setStyleSheet("color: #F4EFE3; font-size: 11px; font-weight: 600; background: transparent; border: none;")
        mid.addWidget(lbl_name)

        if reason_text:
            sub = QLabel(f"🎯 {reason_text}")
            sub.setStyleSheet("color: #7FFFC0; font-size: 9px; font-weight: 600; background: transparent; border: none;")
            mid.addWidget(sub)
        elif comp.avg_rank is not None:
            pick_part_en = f" · Pick {comp.pick_rate:.1f}%" if comp.pick_rate else f" · {comp.sample_count or 0:,}"
            pick_part_zh = f" · 出场 {comp.pick_rate:.1f}%" if comp.pick_rate else f" · {comp.sample_count or 0:,}场"
            sub = QLabel(
                (
                    f"Top4 {comp.top4_rate or 0:.0f}% · Win {comp.win_rate or 0:.0f}% · Avg {comp.avg_rank:.2f}{pick_part_en}"
                    if is_en() else
                    f"前四 {comp.top4_rate or 0:.0f}% · 吃鸡 {comp.win_rate or 0:.0f}% · 均排 {comp.avg_rank:.2f}{pick_part_zh}"
                )
            )
            sub.setStyleSheet("color: #82CFFF; font-size: 9px; background: transparent; border: none;")
            mid.addWidget(sub)
        elif comp.source == "每日速报":
            sub = QLabel("🔥 每日高手速报新增 · 实时核实" if not is_en() else "🔥 Daily Pro Meta Pick")
            sub.setStyleSheet("color: #FFD27D; font-size: 9px; font-weight: 600; background: transparent; border: none;")
            mid.addWidget(sub)
        lay.addLayout(mid, 1)

        self.btn_fav = QPushButton("★" if is_fav else "☆")
        self.btn_fav.setFixedSize(19, 19)
        self.btn_fav.setStyleSheet(
            f"QPushButton {{ background: transparent; border: none; font-size: 13px; "
            f"color: {'#FFD644' if is_fav else '#6F7F8F'}; padding: 0; }}"
            f"QPushButton:hover {{ color: #FFE87C; }}"
        )
        self.btn_fav.clicked.connect(lambda: self.fav_toggled.emit(self.comp.comp_id))
        lay.addWidget(self.btn_fav)

    def _apply_style(self, hovering: bool) -> None:
        if self.is_selected:
            bg = "rgba(44, 86, 98, 225)"
            bd = "#C8AA6E"
        elif hovering:
            bg = "rgba(32, 54, 72, 220)"
            bd = "#7E6434"
        else:
            bg = "rgba(14, 22, 31, 185)"
            bd = "rgba(70, 56, 32, 110)"
        self.setStyleSheet(
            f"CompRowWidget {{ background: {bg}; border: 1px solid {bd}; border-radius: 4px; }}"
        )

    def enterEvent(self, event) -> None:
        self._apply_style(True)
        anchor = self.mapToGlobal(QPoint(self.width() + 8, -4))
        self.hovered.emit(self.comp.comp_id, anchor)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._apply_style(False)
        self.unhovered.emit()
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.comp.comp_id)
        super().mousePressEvent(event)


class TopLeftHubWindow(QWidget):
    """Independent frameless always-on-top window anchored to top-left corner."""

    comp_selected = Signal(str)           # comp_id
    fav_toggled = Signal(str)             # comp_id
    ban_toggled = Signal(str)             # champion api_name
    open_temp_picker = Signal()
    reset_temp_requested = Signal()
    copy_team_code_requested = Signal()
    open_emblems_requested = Signal()
    open_custom_comp_requested = Signal()
    open_batch_import_requested = Signal()
    open_settings_requested = Signal()
    hide_all_requested = Signal()
    analyze_screen_requested = Signal()
    open_meta_tier_requested = Signal()
    open_tier_board_requested = Signal()
    scale_changed = Signal(float)         # user dragged resize grip or clicked +/- (<=0 means reset auto)
    quit_requested = Signal()

    def __init__(self, img_cache: ImageCache, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.img_cache = img_cache
        self.ds: Optional[SeasonDataset] = None
        self.all_comps: List[TeamComp] = []
        self.current_comp: Optional[TeamComp] = None
        self.favorites: Set[str] = set()
        self.banned_apis: Set[str] = set()
        self.temp_apis: List[str] = []
        self._list_open = True
        self._nav_open = True
        self._season_tag = "S19"
        self._fav_only = False
        self._source_filter = "热门榜"
        self._ui_scale = 1.0
        self._tile_size = 40
        self._recommendations: Optional[List[CompRecommendation]] = None

        # NOTE: Do NOT set WindowDoesNotAcceptFocus here so QLineEdit search typing works natively!
        # Non-activating focus preservation for fullscreen games is managed via Win32 WS_EX_NOACTIVATE.
        self.setWindowFlags(
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

        self.champ_tooltip = ChampionTooltipCard(self.img_cache)
        self.comp_preview = CompPreviewCard(self.img_cache)
        self._hide_preview_timer = QTimer(self)
        self._hide_preview_timer.setSingleShot(True)
        self._hide_preview_timer.timeout.connect(self.comp_preview.hide)

        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(4)

        # ===== Row 1: Brand icon + Champion Portrait Strip =====
        top_frame = QFrame()
        top_frame.setObjectName("PanelCard")
        top_lay = QHBoxLayout(top_frame)
        top_lay.setContentsMargins(5, 4, 6, 4)
        top_lay.setSpacing(4)

        # Compact S19 badge / 1-click toggle for the entire left menu bar (阵容..退出 + 列表)
        self.btn_brand = QPushButton("S19\n▲")
        self.btn_brand.setFixedSize(36, 54)
        self.btn_brand.setToolTip("点击单独收起/展开下方菜单栏（阵容~退出），不遮挡左侧羁绊栏\n右键头像条可添加临时成员")
        self.btn_brand.setStyleSheet(
            "QPushButton { background: qlineargradient(y1:0,y2:1,stop:0 #2B3E52,stop:1 #131E2A); "
            "border: 1px solid #C8AA6E; border-radius: 5px; color: #FFE394; font-size: 10px; font-weight: 800; padding: 0 2px; }"
            "QPushButton:hover { border-color: #FFF0B8; background: #2D475E; }"
        )
        self.btn_brand.clicked.connect(self.toggle_nav_bar)
        top_lay.addWidget(self.btn_brand)

        self.member_strip = QHBoxLayout()
        self.member_strip.setContentsMargins(0, 0, 0, 0)
        self.member_strip.setSpacing(3)
        top_lay.addLayout(self.member_strip)

        # Compact right-side "+临时" and "重置" mini buttons
        temp_btns = QVBoxLayout()
        temp_btns.setSpacing(2)
        self.btn_add_temp = QPushButton("+临时")
        self.btn_add_temp.setFixedSize(44, 24)
        self.btn_add_temp.setStyleSheet("font-size: 10px; padding: 0 2px;")
        self.btn_add_temp.setToolTip("右键头像条也可快速打开「临时成员」选人窗")
        self.btn_add_temp.clicked.connect(self.open_temp_picker.emit)
        temp_btns.addWidget(self.btn_add_temp)

        self.btn_reset_temp = QPushButton("重置")
        self.btn_reset_temp.setFixedSize(44, 24)
        self.btn_reset_temp.setStyleSheet("font-size: 10px; padding: 0 2px;")
        self.btn_reset_temp.setToolTip("清除所有临时屏蔽(×)和临时添加(+)的弈子")
        self.btn_reset_temp.clicked.connect(self.reset_temp_requested.emit)
        self.btn_reset_temp.setVisible(False)
        temp_btns.addWidget(self.btn_reset_temp)
        top_lay.addLayout(temp_btns)

        root.addWidget(top_frame, 0, Qt.AlignmentFlag.AlignLeft)

        # ===== Row 2: Left Mini Vertical Nav (阵容..退出) + Collapsible Comp List =====
        self.body_widget = QWidget()
        self.body_widget.setObjectName("BodyWrap")
        self.body_widget.setStyleSheet("#BodyWrap { background: transparent; border: none; }")
        body = QHBoxLayout(self.body_widget)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(4)
        body.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)

        # Mini vertical nav (~25% smaller so it stays cleanly above game's left trait sidebar)
        self.nav_frame = QFrame()
        self.nav_frame.setObjectName("PanelCard")
        self.nav_frame.setFixedWidth(44)
        nav_lay = QVBoxLayout(self.nav_frame)
        nav_lay.setContentsMargins(2, 3, 2, 3)
        nav_lay.setSpacing(2)

        self.btn_nav_comps = self._make_nav_btn("阵容", "展开/收起阵容列表", True)
        self.btn_nav_comps.clicked.connect(self.toggle_comp_list)
        self.btn_nav_scan = self._make_nav_btn("识屏", "一键识屏分析（快捷键 Ctrl+5 / F3）：识别海克斯评级、神器/光明适配与当前推荐阵容", False)
        self.btn_nav_scan.clicked.connect(self.analyze_screen_requested.emit)
        self.btn_nav_tier = self._make_nav_btn("评级", "打开 S19 海克斯评级 / 神器与光明强度速查榜", False)
        self.btn_nav_tier.clicked.connect(self.open_meta_tier_requested.emit)
        self.btn_nav_emblems = self._make_nav_btn("转职", "打开 S19 金铲铲/金锅锅转职合成表", False)
        self.btn_nav_emblems.clicked.connect(self.open_emblems_requested.emit)
        self.btn_nav_code = self._make_nav_btn("小队", "一键复制官方 S19 小队规划器代码（已排除屏蔽弈子、含临时成员）", False)
        self.btn_nav_code.clicked.connect(self.copy_team_code_requested.emit)
        self.btn_nav_guide = self._make_nav_btn("攻略", "打开当前阵容附带的外部攻略链接", False)
        self.btn_nav_guide.clicked.connect(self._open_current_guide)
        self.btn_nav_guide.setVisible(False)
        self.btn_nav_hide = self._make_nav_btn("隐藏", "一键隐藏全部悬浮窗，仅在左上角保留小按钮（快捷键 Home / F1）", False)
        self.btn_nav_hide.clicked.connect(self.hide_all_requested.emit)
        self.btn_nav_settings = self._make_nav_btn(
            "设置",
            "快捷键说明：\n"
            "• Ctrl+5 / F3：一键识屏分析并推荐阵容\n"
            "• Home / F1：隐藏/显示整个悬浮窗\n"
            "• Alt + ↑/↓：快速切换上/下一套阵容\n"
            "• F2：精简模式（收起/展开底部装备与站位）\n"
            "点击打开设置与每周表格链接配置",
            False,
        )
        self.btn_nav_settings.clicked.connect(self.open_settings_requested.emit)

        self.btn_nav_quit = self._make_nav_btn("退出", "直接彻底关闭并退出云顶 S19 助手", False)
        self.btn_nav_quit.setStyleSheet(
            "QPushButton { background: rgba(96, 26, 30, 220); border: 1px solid #B64545; "
            "border-radius: 4px; color: #FFD2D2; font-size: 10px; font-weight: 700; padding: 0; }"
            "QPushButton:hover { background: rgba(155, 38, 44, 240); border-color: #FF7A7A; color: #FFFFFF; }"
        )
        self.btn_nav_quit.clicked.connect(self.quit_requested.emit)

        for b in (
            self.btn_nav_comps,
            self.btn_nav_scan,
            self.btn_nav_tier,
            self.btn_nav_emblems,
            self.btn_nav_code,
            self.btn_nav_guide,
            self.btn_nav_hide,
            self.btn_nav_settings,
            self.btn_nav_quit,
        ):
            nav_lay.addWidget(b)
        body.addWidget(self.nav_frame, 0, Qt.AlignmentFlag.AlignTop)

        # Collapsible Comp List Panel (~25% smaller: shows 3 clean comp rows without blocking left traits!)
        self.comp_panel = QFrame()
        self.comp_panel.setObjectName("PanelCard")
        self.comp_panel.setFixedSize(366, 206)
        cp_lay = QVBoxLayout(self.comp_panel)
        cp_lay.setContentsMargins(6, 5, 6, 5)
        cp_lay.setSpacing(4)

        # Ctrl+5 recommendation banner (hidden unless active)
        self.rec_banner = QFrame()
        self.rec_banner.setStyleSheet(
            "QFrame { background: rgba(24, 62, 54, 230); border: 1px solid #52E09B; border-radius: 4px; }"
        )
        rb_lay = QHBoxLayout(self.rec_banner)
        rb_lay.setContentsMargins(8, 3, 6, 3)
        rb_lay.setSpacing(6)
        self.lbl_rec_banner = QLabel("🎯 Ctrl+5 识屏智能推荐")
        self.lbl_rec_banner.setStyleSheet("color: #7FFFC0; font-size: 11px; font-weight: 700; border: none; background: transparent;")
        rb_lay.addWidget(self.lbl_rec_banner, 1)
        btn_exit_rec = QPushButton(t("back_all"))
        btn_exit_rec.setFixedHeight(20)
        btn_exit_rec.setStyleSheet("font-size: 10px; padding: 1px 6px;")
        btn_exit_rec.clicked.connect(self.clear_recommendations)
        self.btn_exit_rec = btn_exit_rec
        rb_lay.addWidget(btn_exit_rec)
        self.rec_banner.setVisible(False)
        cp_lay.addWidget(self.rec_banner)

        # Toolbar row 1: Search + Fav + Add
        tb1 = QHBoxLayout()
        tb1.setSpacing(4)
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("多关键字搜索（空格分隔，如 寒冰 露露）")
        self.search_input.textChanged.connect(self._rebuild_comp_list)
        self.search_input.installEventFilter(self)
        tb1.addWidget(self.search_input, 1)

        self.btn_fav_filter = QPushButton("★收藏")
        self.btn_fav_filter.setFixedHeight(26)
        self.btn_fav_filter.setProperty("active", "false")
        self.btn_fav_filter.clicked.connect(self._toggle_fav_filter)
        tb1.addWidget(self.btn_fav_filter)

        self.btn_batch_import = QPushButton("导表")
        self.btn_batch_import.setFixedHeight(26)
        self.btn_batch_import.setToolTip("批量导入在线表格（腾讯文档/Excel）或多行官方小队码")
        self.btn_batch_import.clicked.connect(self.open_batch_import_requested.emit)
        tb1.addWidget(self.btn_batch_import)

        self.btn_new_comp = QPushButton("+")
        self.btn_new_comp.setFixedSize(26, 26)
        self.btn_new_comp.setToolTip("新建单套自定义阵容")
        self.btn_new_comp.clicked.connect(self.open_custom_comp_requested.emit)
        tb1.addWidget(self.btn_new_comp)
        cp_lay.addLayout(tb1)

        # Toolbar row 2: Clean unified deduplicated tabs (热门榜 | 冷门/专属 | 我的) + count label
        tb2 = QHBoxLayout()
        tb2.setSpacing(4)
        self._src_btns: Dict[str, QPushButton] = {}
        for label in ("热门榜", "冷门/专属", "我的"):
            b = QPushButton(label)
            b.setFixedHeight(22)
            b.setStyleSheet("font-size: 10px; padding: 1px 8px;")
            b.setProperty("active", "true" if label == "热门榜" else "false")
            b.clicked.connect(lambda _=False, lv=label: self._set_source_filter(lv))
            tb2.addWidget(b)
            self._src_btns[label] = b
        tb2.addStretch()
        self.lbl_count = QLabel("0 套")
        self.lbl_count.setStyleSheet("color: #8EA1B2; font-size: 11px;")
        tb2.addWidget(self.lbl_count)
        cp_lay.addLayout(tb2)

        # Scrollable comp rows
        self.list_scroll = QScrollArea()
        self.list_scroll.setWidgetResizable(True)
        self.list_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.list_scroll.viewport().setStyleSheet("background: transparent;")
        self.list_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list_container = QWidget()
        self.list_container.setObjectName("ScrollContent")
        self.list_layout = QVBoxLayout(self.list_container)
        self.list_layout.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        self.list_layout.setContentsMargins(0, 0, 2, 0)
        self.list_layout.setSpacing(3)
        self.list_layout.addStretch()
        self.list_scroll.setWidget(self.list_container)
        cp_lay.addWidget(self.list_scroll, 1)

        # Compact bottom bar: 1-click Large Deduplicated Tier Board + Free Zoom/Drag-Resize Grip
        foot = QHBoxLayout()
        foot.setContentsMargins(0, 2, 0, 0)
        foot.setSpacing(4)

        self.btn_tier_board = QPushButton("🏆 阵容/海克斯大榜")
        self.btn_tier_board.setFixedHeight(21)
        self.btn_tier_board.setToolTip("打开 3/4 屏去重全阵容一图流排行（含开玩前置条件、冷门强势/专属强化、简明教学与海克斯大榜）")
        self.btn_tier_board.setStyleSheet(
            "QPushButton { background: rgba(66, 52, 22, 230); border: 1px solid #D4AE5E; border-radius: 4px; "
            "color: #FFF0BE; font-size: 10px; font-weight: 800; padding: 0 8px; }"
            "QPushButton:hover { background: rgba(96, 76, 30, 245); border-color: #FFE494; color: #FFFFFF; }"
        )
        self.btn_tier_board.clicked.connect(self.open_tier_board_requested.emit)
        foot.addWidget(self.btn_tier_board)
        foot.addStretch()

        btn_zoom_out = QPushButton("−")
        btn_zoom_out.setFixedSize(20, 20)
        btn_zoom_out.setToolTip("缩小左上角界面")
        btn_zoom_out.setStyleSheet("font-size: 12px; font-weight: 800; padding: 0;")
        btn_zoom_out.clicked.connect(lambda: self._step_scale(-0.08))
        foot.addWidget(btn_zoom_out)

        self.btn_zoom_reset = QPushButton("100%")
        self.btn_zoom_reset.setFixedHeight(20)
        self.btn_zoom_reset.setToolTip("点击恢复自动分辨率缩放；也可拖动右下角 ◢ 自由拉大缩小")
        self.btn_zoom_reset.setStyleSheet(
            "QPushButton { background: transparent; border: none; color: #9BB0C4; font-size: 10px; font-weight: 700; padding: 0 2px; }"
            "QPushButton:hover { color: #FFE58F; }"
        )
        self.btn_zoom_reset.clicked.connect(lambda: self.scale_changed.emit(0.0))
        foot.addWidget(self.btn_zoom_reset)

        btn_zoom_in = QPushButton("+")
        btn_zoom_in.setFixedSize(20, 20)
        btn_zoom_in.setToolTip("放大左上角界面")
        btn_zoom_in.setStyleSheet("font-size: 12px; font-weight: 800; padding: 0;")
        btn_zoom_in.clicked.connect(lambda: self._step_scale(0.08))
        foot.addWidget(btn_zoom_in)

        self._resize_grip = QLabel("◢")
        self._resize_grip.setFixedSize(16, 18)
        self._resize_grip.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignBottom)
        self._resize_grip.setCursor(Qt.CursorShape.SizeFDiagCursor)
        self._resize_grip.setToolTip("按住拖动右下角，自由缩放左上角主窗口大小")
        self._resize_grip.setStyleSheet("color: #C8AA6E; font-size: 12px; border: none; background: transparent;")
        self._resize_grip.installEventFilter(self)
        self._grip_drag_start: Optional[Tuple[QPoint, float]] = None
        foot.addWidget(self._resize_grip)

        cp_lay.addLayout(foot)

        body.addWidget(self.comp_panel, 0, Qt.AlignmentFlag.AlignTop)
        root.addWidget(self.body_widget, 0, Qt.AlignmentFlag.AlignLeft)
        self.retranslate_ui()

    def _make_nav_btn(self, text: str, tooltip: str, active: bool) -> QPushButton:
        b = QPushButton(text)
        b.setObjectName("NavBtn")
        b.setFixedSize(38, 22)
        b.setStyleSheet("font-size: 10px; padding: 0;")
        b.setToolTip(tooltip)
        b.setProperty("active", "true" if active else "false")
        return b

    def _step_scale(self, delta: float) -> None:
        nxt = max(0.68, min(1.45, round(self._ui_scale + delta, 2)))
        self.apply_scale(nxt)
        self.scale_changed.emit(nxt)

    def apply_scale(self, scale: float) -> None:
        self._ui_scale = max(0.68, min(1.45, float(scale)))
        self._tile_size = max(30, min(56, int(round(40 * self._ui_scale))))
        self.btn_brand.setFixedSize(max(32, int(round(36 * self._ui_scale))), self._tile_size + 14)
        cp_w = max(296, min(530, int(round(368 * self._ui_scale))))
        base_h = 248 if (self._recommendations is not None) else 226
        cp_h = max(178, min(360, int(round(base_h * self._ui_scale))))
        self.comp_panel.setFixedSize(cp_w, cp_h)
        if hasattr(self, "btn_zoom_reset"):
            self.btn_zoom_reset.setText(f"{int(round(self._ui_scale * 100))}%")
        if self.ds and self.current_comp:
            self._rebuild_member_strip()
        self.adjustSize()

    def show_recommendations(self, recs: List[CompRecommendation], summary: str) -> None:
        self._recommendations = list(recs)
        self.lbl_rec_banner.setText(f"🎯 {summary}" if summary else f"🎯 Ctrl+5 推荐（{len(recs)} 套适配阵容）")
        self.rec_banner.setVisible(True)
        self.apply_scale(self._ui_scale)
        if not self._nav_open:
            self.toggle_nav_bar()
        if not self._list_open:
            self.toggle_comp_list()
        self._rebuild_comp_list()

    def clear_recommendations(self) -> None:
        self._recommendations = None
        self.rec_banner.setVisible(False)
        self.apply_scale(self._ui_scale)
        self._rebuild_comp_list()

    def toggle_nav_bar(self) -> None:
        """Independently hide/show the entire left vertical menu (阵容..退出) + comp list, keeping only the top champion strip."""
        self._nav_open = not self._nav_open
        self.body_widget.setVisible(self._nav_open)
        self.btn_brand.setText(f"{self._season_tag}\n{'▲' if self._nav_open else '▼'}")
        if not self._nav_open:
            self.comp_preview.hide()
        self.layout().activate()
        self.resize(self.sizeHint())
        self.adjustSize()

    def toggle_comp_list(self) -> None:
        self._list_open = not self._list_open
        self.comp_panel.setVisible(self._list_open)
        self.btn_nav_comps.setProperty("active", "true" if self._list_open else "false")
        self.btn_nav_comps.style().unpolish(self.btn_nav_comps)
        self.btn_nav_comps.style().polish(self.btn_nav_comps)
        if not self._list_open:
            self.comp_preview.hide()
        self.layout().activate()
        self.resize(self.sizeHint())
        self.adjustSize()

    def _toggle_fav_filter(self) -> None:
        if self._recommendations is not None:
            self._recommendations = None
            self.rec_banner.setVisible(False)
            self.apply_scale(self._ui_scale)
        self._fav_only = not self._fav_only
        self.btn_fav_filter.setProperty("active", "true" if self._fav_only else "false")
        self.btn_fav_filter.style().unpolish(self.btn_fav_filter)
        self.btn_fav_filter.style().polish(self.btn_fav_filter)
        self._rebuild_comp_list()

    def _set_source_filter(self, src: str) -> None:
        # Always exit Ctrl+5 recommendation lock when user clicks a source tab (fixes unresponsive tabs!)
        if self._recommendations is not None:
            self._recommendations = None
            self.rec_banner.setVisible(False)
            self.apply_scale(self._ui_scale)
        self._source_filter = src
        for k, b in self._src_btns.items():
            b.setProperty("active", "true" if k == src else "false")
            b.style().unpolish(b)
            b.style().polish(b)
        self._rebuild_comp_list()

    def _open_current_guide(self) -> None:
        if self.current_comp and self.current_comp.guide_url:
            safe_open_url(self.current_comp.guide_url)

    def set_data(
        self,
        ds: SeasonDataset,
        all_comps: List[TeamComp],
        current_comp: Optional[TeamComp],
        favorites: Set[str],
        banned_apis: Set[str],
        temp_apis: List[str],
    ) -> None:
        self.ds = ds
        self.all_comps = all_comps
        self.current_comp = current_comp
        self.favorites = favorites
        self.banned_apis = banned_apis
        self.temp_apis = temp_apis
        self._season_tag = ds.season_id.upper()
        self.btn_brand.setText(f"{self._season_tag}\n{'▲' if self._nav_open else '▼'}")
        self.btn_nav_guide.setVisible(bool(current_comp and current_comp.guide_url))
        self._rebuild_member_strip()
        self._rebuild_comp_list()
        self.adjustSize()

    def refresh_member_strip(self, banned_apis: Set[str], temp_apis: List[str]) -> None:
        self.banned_apis = banned_apis
        self.temp_apis = temp_apis
        self._rebuild_member_strip()
        self.adjustSize()

    def _rebuild_member_strip(self) -> None:
        while self.member_strip.count():
            it = self.member_strip.takeAt(0)
            w = it.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()

        if not self.ds or not self.current_comp:
            return

        shown: Set[str] = set()
        for m in self.current_comp.members:
            ch = self.ds.champions.get(m.champion_api)
            if not ch or ch.api_name in shown:
                continue
            shown.add(ch.api_name)
            tile = ChampionTileWidget(
                ch,
                self.img_cache,
                size=self._tile_size,
                is_three_star=m.is_three_star,
                is_carry=m.is_carry,
                is_banned=(ch.api_name in self.banned_apis),
                is_temp=False,
                show_name=True,
            )
            tile.left_clicked.connect(self.ban_toggled.emit)
            tile.right_clicked.connect(lambda _api: self.open_temp_picker.emit())
            tile.hovered.connect(self._on_member_hover)
            tile.unhovered.connect(self.champ_tooltip.hide)
            self.member_strip.addWidget(tile)

        for tapi in self.temp_apis:
            if tapi in shown:
                continue
            ch = self.ds.champions.get(tapi)
            if not ch:
                continue
            shown.add(tapi)
            tile = ChampionTileWidget(
                ch,
                self.img_cache,
                size=self._tile_size,
                is_banned=(tapi in self.banned_apis),
                is_temp=True,
                show_name=True,
            )
            tile.left_clicked.connect(self.ban_toggled.emit)
            tile.right_clicked.connect(lambda _api: self.open_temp_picker.emit())
            tile.hovered.connect(self._on_member_hover)
            tile.unhovered.connect(self.champ_tooltip.hide)
            self.member_strip.addWidget(tile)

        has_temp = bool(self.banned_apis or self.temp_apis)
        self.btn_reset_temp.setVisible(has_temp)

    def _on_member_hover(self, api: str, pos: QPoint) -> None:
        if not self.ds:
            return
        ch = self.ds.champions.get(api)
        if not ch:
            return
        rec_items: List[str] = []
        if self.current_comp:
            for m in self.current_comp.members:
                if m.champion_api == api:
                    rec_items = m.items
                    break
        self.champ_tooltip.show_champion(ch, pos, self.ds, rec_items=rec_items, show_action_hint=True)

    def retranslate_ui(self) -> None:
        self.btn_nav_comps.setText(t("nav_comps"))
        self.btn_nav_scan.setText(t("nav_scan"))
        self.btn_nav_tier.setText(t("nav_tier"))
        self.btn_nav_emblems.setText(t("nav_emblems"))
        self.btn_nav_code.setText(t("nav_code"))
        self.btn_nav_guide.setText(t("nav_guide"))
        self.btn_nav_hide.setText(t("nav_hide"))
        self.btn_nav_settings.setText(t("nav_settings"))
        self.btn_nav_quit.setText(t("nav_quit"))
        self.btn_add_temp.setText(t("add_temp"))
        self.btn_reset_temp.setText(t("reset_temp"))
        self.search_input.setPlaceholderText(t("search_ph"))
        self.btn_fav_filter.setText(t("fav_btn"))
        self.btn_batch_import.setText(t("import_btn"))
        self.btn_exit_rec.setText(t("back_all"))
        if hasattr(self, "btn_tier_board"):
            self.btn_tier_board.setText("🏆 Full Tier Board" if is_en() else "🏆 阵容/海克斯大榜")
        src_keys = {
            "热门榜": "src_hot",
            "冷门/专属": "src_niche",
            "我的": "src_mine",
        }
        for k, b in self._src_btns.items():
            b.setText(t(src_keys.get(k, k)))
        if self.ds:
            self._rebuild_member_strip()
            self._rebuild_comp_list()

    def filtered_comps(self) -> List[TeamComp]:
        if not self.ds:
            return []
        from data.live_stats import classify_comp_bucket
        keywords = [k.strip().lower() for k in self.search_input.text().split() if k.strip()]
        out: List[TeamComp] = []
        for c in self.all_comps:
            if self._fav_only and c.comp_id not in self.favorites:
                continue
            # When user types search keywords, search seamlessly across ALL deduplicated buckets!
            if not keywords and not self._fav_only:
                bucket = classify_comp_bucket(c)
                if self._source_filter == "热门榜" and bucket != "hot":
                    continue
                elif self._source_filter == "冷门/专属" and bucket != "niche":
                    continue
                elif self._source_filter == "我的" and bucket != "mine" and c.source != "表格导入":
                    continue
            if keywords:
                haystack_parts = [c.name.lower(), c.source.lower(), c.tier.lower()]
                for m in c.members:
                    ch = self.ds.champions.get(m.champion_api)
                    if ch:
                        haystack_parts.append(ch.display_name.lower())
                        haystack_parts.append(ch.en_name.lower())
                        haystack_parts.extend(tr.lower() for tr in ch.all_traits)
                        haystack_parts.extend(self.ds.traits[tid].en_name.lower() for tid in ch.all_trait_ids if tid in self.ds.traits)
                        haystack_parts.append(f"{ch.cost}费")
                        haystack_parts.append(f"{ch.cost}cost")
                haystack = " ".join(haystack_parts)
                from data.comp_guides import matches_comp_keywords
                if not matches_comp_keywords(haystack, keywords):
                    continue
            out.append(c)
        if not keywords and not self._fav_only and self._source_filter == "冷门/专属":
            tier_ord = {"SS": 0, "S": 1, "A": 2, "B": 3, "C": 4, "D": 5}
            out.sort(
                key=lambda c: (
                    0 if (c.avg_rank is not None or c.source == "每日速报") else 1,
                    tier_ord.get(c.tier, 4),
                    c.avg_rank if c.avg_rank is not None else (5.0 - float(c.sort_score or 0.0) * 0.05),
                )
            )
        return out

    def _rebuild_comp_list(self) -> None:
        while self.list_layout.count():
            it = self.list_layout.takeAt(0)
            w = it.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()

        if self._recommendations is not None and not self.search_input.text().strip():
            recs = self._recommendations
            self.lbl_count.setText(f"{t('rec_prefix')} {len(recs)}")
            cur_id = self.current_comp.comp_id if self.current_comp else ""
            for rec in recs:
                comp = rec.comp
                row = CompRowWidget(
                    comp,
                    is_fav=(comp.comp_id in self.favorites),
                    is_selected=(comp.comp_id == cur_id),
                    reason_text=" · ".join(rec.reasons[:2]),
                )
                row.clicked.connect(self.comp_selected.emit)
                row.fav_toggled.connect(self.fav_toggled.emit)
                row.hovered.connect(self._on_comp_row_hover)
                row.unhovered.connect(self._on_comp_row_unhover)
                self.list_layout.addWidget(row)
            self.list_layout.addStretch()
            self.list_layout.activate()
            self.list_container.adjustSize()
            self.list_scroll.verticalScrollBar().setValue(0)
            return

        comps = self.filtered_comps()
        self.lbl_count.setText(f"{len(comps)} {t('count_suffix')}")
        cur_id = self.current_comp.comp_id if self.current_comp else ""

        for comp in comps:
            row = CompRowWidget(
                comp,
                is_fav=(comp.comp_id in self.favorites),
                is_selected=(comp.comp_id == cur_id),
            )
            row.clicked.connect(self.comp_selected.emit)
            row.fav_toggled.connect(self.fav_toggled.emit)
            row.hovered.connect(self._on_comp_row_hover)
            row.unhovered.connect(self._on_comp_row_unhover)
            self.list_layout.addWidget(row)
        self.list_layout.addStretch()
        self.list_layout.activate()
        self.list_container.adjustSize()
        self.list_container.updateGeometry()
        self.list_scroll.verticalScrollBar().setValue(0)
        self.list_scroll.viewport().update()

    def _on_comp_row_hover(self, comp_id: str, anchor: QPoint) -> None:
        self._hide_preview_timer.stop()
        if not self.ds:
            return
        for c in self.all_comps:
            if c.comp_id == comp_id:
                self.comp_preview.show_comp(c, self.ds, anchor)
                return

    def _on_comp_row_unhover(self) -> None:
        self._hide_preview_timer.start(120)

    def eventFilter(self, obj, event) -> bool:
        from PySide6.QtCore import QEvent
        if obj is getattr(self, "_resize_grip", None):
            if event.type() == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton:
                self._grip_drag_start = (event.globalPosition().toPoint(), self._ui_scale)
                return True
            elif event.type() == QEvent.Type.MouseMove and self._grip_drag_start is not None:
                p0, s0 = self._grip_drag_start
                cur = event.globalPosition().toPoint()
                dx = cur.x() - p0.x()
                dy = cur.y() - p0.y()
                delta_s = (dx / 368.0 + dy / 226.0) * 0.5
                nxt = max(0.68, min(1.45, round(s0 + delta_s, 2)))
                if abs(nxt - self._ui_scale) >= 0.02:
                    self.apply_scale(nxt)
                return True
            elif event.type() == QEvent.Type.MouseButtonRelease and self._grip_drag_start is not None:
                self._grip_drag_start = None
                self.scale_changed.emit(self._ui_scale)
                return True
        if obj is self.search_input:
            if event.type() == QEvent.Type.MouseButtonPress:
                try:
                    import win32con, win32gui
                    hwnd = int(self.winId())
                    ex = win32gui.GetWindowLong(hwnd, win32con.GWL_EXSTYLE)
                    if ex & win32con.WS_EX_NOACTIVATE:
                        win32gui.SetWindowLong(hwnd, win32con.GWL_EXSTYLE, ex & ~win32con.WS_EX_NOACTIVATE)
                    win32gui.SetForegroundWindow(hwnd)
                except Exception:
                    pass
                self.activateWindow()
                self.search_input.setFocus(Qt.FocusReason.MouseFocusReason)
            elif event.type() == QEvent.Type.KeyPress and event.key() in (Qt.Key.Key_Escape, Qt.Key.Key_Return):
                self.search_input.clearFocus()
            elif event.type() == QEvent.Type.FocusOut:
                try:
                    import win32con, win32gui
                    hwnd = int(self.winId())
                    ex = win32gui.GetWindowLong(hwnd, win32con.GWL_EXSTYLE)
                    win32gui.SetWindowLong(hwnd, win32con.GWL_EXSTYLE, ex | win32con.WS_EX_NOACTIVATE)
                except Exception:
                    pass
        return super().eventFilter(obj, event)

    def hideEvent(self, event) -> None:
        self.champ_tooltip.hide()
        self.comp_preview.hide()
        super().hideEvent(event)
