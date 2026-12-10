"""Reusable custom-painted TFT widgets: ChampionTile, ItemIcon, ChampionTooltipCard, Toast."""
from __future__ import annotations

from typing import List, Optional

from PySide6.QtCore import QPoint, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from data.image_cache import ImageCache
from i18n import is_en
from models import Champion, Equip, SeasonDataset
from ui.theme import cost_color


class ChampionTileWidget(QWidget):
    """Square champion portrait tile with:
    - Cost-colored border
    - Gold '★★★' badge for 3-star priority targets
    - Lock badge '🔒' for S19 unlockable champions
    - Teal '+' badge for temporarily added champions
    - Red '×' overlay when temporarily banned (left-click)
    - Right-click signal to open temp champion selector
    - Hover enter/leave signals for rich ChampionTooltipCard
    """

    left_clicked = Signal(str)           # champion api_name
    right_clicked = Signal(str)          # champion api_name
    hovered = Signal(str, QPoint)        # champion api_name, global bottom-left point
    unhovered = Signal()

    def __init__(
        self,
        champion: Champion,
        img_cache: ImageCache,
        size: int = 56,
        is_three_star: bool = False,
        is_carry: bool = False,
        is_banned: bool = False,
        is_temp: bool = False,
        show_name: bool = True,
        selected: bool = False,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.champion = champion
        self.img_cache = img_cache
        self.tile_size = size
        self.is_three_star = is_three_star
        self.is_carry = is_carry
        self.is_banned = is_banned
        self.is_temp = is_temp
        self.show_name = show_name
        self.selected = selected
        self._hover = False

        total_h = size + (15 if show_name else 0)
        self.setFixedSize(size, total_h)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.img_cache.image_loaded.connect(self._on_img_loaded)

    def _on_img_loaded(self, url: str) -> None:
        if url == self.champion.portrait_url:
            self.update()

    def set_banned(self, banned: bool) -> None:
        if self.is_banned != banned:
            self.is_banned = banned
            self.update()

    def set_selected(self, selected: bool) -> None:
        if self.selected != selected:
            self.selected = selected
            self.update()

    def enterEvent(self, event) -> None:
        self._hover = True
        self.update()
        gp = self.mapToGlobal(QPoint(0, self.height() + 4))
        self.hovered.emit(self.champion.api_name, gp)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hover = False
        self.update()
        self.unhovered.emit()
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.left_clicked.emit(self.champion.api_name)
            event.accept()
        elif event.button() == Qt.MouseButton.RightButton:
            self.right_clicked.emit(self.champion.api_name)
            event.accept()
        else:
            super().mousePressEvent(event)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

        s = self.tile_size
        box = QRectF(1.5, 1.5, s - 3.0, s - 3.0)

        # Clip rounded square
        path = QPainterPath()
        path.addRoundedRect(box, 4, 4)
        p.save()
        p.setClipPath(path)

        # Background fill
        p.fillRect(box, QColor("#15202B"))

        # Portrait pixmap
        pm = self.img_cache.get_pixmap(self.champion.portrait_url, s, s)
        if pm and not pm.isNull():
            # Center crop
            sx = max(0, (pm.width() - s) // 2)
            sy = max(0, (pm.height() - s) // 2)
            p.drawPixmap(box.toRect(), pm, QRect(sx, sy, min(s, pm.width()), min(s, pm.height())))
        else:
            p.setPen(QColor("#9AA9B8"))
            f = QFont("Microsoft YaHei UI", 9, QFont.Weight.Bold)
            p.setFont(f)
            p.drawText(box, Qt.AlignmentFlag.AlignCenter, self.champion.display_name[:2])

        # Dim if banned
        if self.is_banned:
            p.fillRect(box, QColor(0, 0, 0, 145))

        # Top subtle dark gradient for 3-star readability
        if self.is_three_star:
            grad = QLinearGradient(0, 0, 0, 18)
            grad.setColorAt(0, QColor(0, 0, 0, 175))
            grad.setColorAt(1, QColor(0, 0, 0, 0))
            p.fillRect(QRectF(1.5, 1.5, s - 3.0, 18), grad)

        p.restore()

        # Border
        border_hex = cost_color(self.champion.cost)
        if self.selected:
            pen = QPen(QColor("#FFE58F"), 2.6)
        elif self._hover:
            pen = QPen(QColor("#FFF3C4"), 2.4)
        elif self.is_temp:
            pen = QPen(QColor("#2CE6C8"), 2.2)
        else:
            pen = QPen(QColor(border_hex), 2.0)
        p.setPen(pen)
        p.drawRoundedRect(box, 4, 4)

        # 3-star indicator (top center gold stars)
        if self.is_three_star:
            star_font = QFont("Segoe UI Symbol", max(8, s // 6), QFont.Weight.Bold)
            p.setFont(star_font)
            p.setPen(QColor("#000000"))
            p.drawText(QRectF(1, 2, s, 16), Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop, "★★★")
            p.setPen(QColor("#FFD644"))
            p.drawText(QRectF(0, 1, s, 16), Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop, "★★★")

        # Temp champion '+' badge (top-left)
        if self.is_temp:
            badge_r = QRectF(3, 3, 14, 14)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(18, 176, 152, 235))
            p.drawRoundedRect(badge_r, 3, 3)
            p.setPen(QColor("#FFFFFF"))
            p.setFont(QFont("Microsoft YaHei UI", 8, QFont.Weight.Bold))
            p.drawText(badge_r, Qt.AlignmentFlag.AlignCenter, "+")

        # Unlockable champion lock badge (bottom-right)
        if self.champion.is_unlockable:
            lr = QRectF(s - 18, s - 18, 15, 15)
            p.setPen(QPen(QColor("#F5C451"), 1.2))
            p.setBrush(QColor(15, 22, 30, 235))
            p.drawEllipse(lr)
            # Draw clean geometric padlock so it never depends on emoji font rendering
            cx, cy = lr.center().x(), lr.center().y()
            p.setPen(QPen(QColor("#FFD966"), 1.3))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawArc(QRectF(cx - 2.6, cy - 4.4, 5.2, 5.0), 0, 180 * 16)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#FFD966"))
            p.drawRoundedRect(QRectF(cx - 3.6, cy - 1.2, 7.2, 5.2), 1.0, 1.0)

        # Red X ban overlay
        if self.is_banned:
            pen_x = QPen(QColor("#FF3B30"), max(3.0, s / 14.0), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
            p.setPen(pen_x)
            m = s * 0.2
            p.drawLine(QPoint(int(m), int(m)), QPoint(int(s - m), int(s - m)))
            p.drawLine(QPoint(int(s - m), int(m)), QPoint(int(m), int(s - m)))

        # Name label underneath
        if self.show_name:
            name_rect = QRectF(0, s, s, 15)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(10, 16, 22, 210))
            p.drawRoundedRect(name_rect, 2, 2)
            p.setPen(QColor("#8A949E") if self.is_banned else QColor("#F0E9D8"))
            nf = QFont("Microsoft YaHei UI", 8)
            p.setFont(nf)
            disp = self.champion.label()
            max_ch = 7 if is_en() else 4
            if len(disp) > max_ch:
                disp = disp[:max_ch]
            p.drawText(name_rect, Qt.AlignmentFlag.AlignCenter, disp)


class ItemIconWidget(QWidget):
    """Small square TFT item/augment/trait icon with native tooltip."""

    def __init__(
        self,
        image_url: str,
        img_cache: ImageCache,
        size: int = 20,
        border_color: str = "#6B5630",
        tooltip: str = "",
        rounded: bool = True,
        badge_text: str = "",
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.image_url = image_url
        self.img_cache = img_cache
        self.icon_size = size
        self.border_color = border_color
        self.rounded = rounded
        self.badge_text = badge_text
        self.setFixedSize(size, size)
        if tooltip:
            self.setToolTip(tooltip)
        self.img_cache.image_loaded.connect(self._on_loaded)

    def _on_loaded(self, url: str) -> None:
        if url == self.image_url:
            self.update()

    def mousePressEvent(self, event) -> None:
        event.ignore()

    def mouseMoveEvent(self, event) -> None:
        event.ignore()

    def mouseReleaseEvent(self, event) -> None:
        event.ignore()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        r = QRectF(0.5, 0.5, self.icon_size - 1.0, self.icon_size - 1.0)
        path = QPainterPath()
        if self.rounded:
            path.addRoundedRect(r, 3, 3)
        else:
            path.addRect(r)
        p.save()
        p.setClipPath(path)
        p.fillRect(r, QColor("#16212C"))
        pm = self.img_cache.get_pixmap(self.image_url, self.icon_size, self.icon_size)
        if pm and not pm.isNull():
            p.drawPixmap(r.toRect(), pm)
        p.restore()
        if self.border_color:
            p.setPen(QPen(QColor(self.border_color), 1.0))
            if self.rounded:
                p.drawRoundedRect(r, 3, 3)
            else:
                p.drawRect(r)
        if self.badge_text:
            bw = max(11, int(self.icon_size * 0.44))
            bh = max(10, int(self.icon_size * 0.40))
            br = QRectF(self.icon_size - bw - 0.5, 0.5, bw, bh)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(224, 168, 46, 235))
            p.drawRoundedRect(br, 2, 2)
            p.setPen(QColor("#101820"))
            bf = QFont("Microsoft YaHei UI", max(6, int(bh * 0.62)), QFont.Weight.Bold)
            p.setFont(bf)
            p.drawText(br, Qt.AlignmentFlag.AlignCenter, self.badge_text)


class ChampionTooltipCard(QFrame):
    """Floating Hextech detail card shown when hovering any champion portrait."""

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
        self.setFixedWidth(340)

        self._root = QVBoxLayout(self)
        self._root.setContentsMargins(10, 10, 10, 10)
        self._root.setSpacing(7)

        # Header row: portrait + name/cost/traits
        hdr = QHBoxLayout()
        hdr.setSpacing(10)
        self.lbl_portrait = QLabel()
        self.lbl_portrait.setFixedSize(60, 60)
        self.lbl_portrait.setStyleSheet("border: 2px solid #C8AA6E; border-radius: 5px; background: #131E29;")
        hdr.addWidget(self.lbl_portrait)

        info_col = QVBoxLayout()
        info_col.setSpacing(3)
        top_line = QHBoxLayout()
        self.lbl_name = QLabel()
        self.lbl_name.setStyleSheet("font-size: 15px; font-weight: 700; color: #FFF5DC;")
        self.lbl_cost = QLabel()
        self.lbl_cost.setStyleSheet(
            "font-size: 12px; font-weight: 700; color: #FFD659; "
            "background: rgba(245,184,46,0.16); border: 1px solid #8A6B29; "
            "border-radius: 4px; padding: 1px 6px;"
        )
        top_line.addWidget(self.lbl_name)
        top_line.addStretch()
        top_line.addWidget(self.lbl_cost)
        info_col.addLayout(top_line)

        self.lbl_traits = QLabel()
        self.lbl_traits.setWordWrap(True)
        self.lbl_traits.setStyleSheet("color: #9DD6FF; font-size: 12px; font-weight: 600;")
        info_col.addWidget(self.lbl_traits)

        self.lbl_stats = QLabel()
        self.lbl_stats.setStyleSheet("color: #9FB0C0; font-size: 11px;")
        info_col.addWidget(self.lbl_stats)
        hdr.addLayout(info_col, 1)
        self._root.addLayout(hdr)

        # Unlock condition banner (only visible for unlockables)
        self.unlock_box = QFrame()
        self.unlock_box.setStyleSheet(
            "QFrame { background: rgba(245, 184, 46, 0.14); border: 1px solid #C89B3C; border-radius: 4px; }"
        )
        ub_lay = QVBoxLayout(self.unlock_box)
        ub_lay.setContentsMargins(8, 5, 8, 5)
        ub_lay.setSpacing(2)
        self.lbl_unlock_title = QLabel()
        self.lbl_unlock_title.setStyleSheet("color: #FFD966; font-weight: 700; font-size: 12px; border: none;")
        self.lbl_unlock_desc = QLabel()
        self.lbl_unlock_desc.setWordWrap(True)
        self.lbl_unlock_desc.setStyleSheet("color: #FFF3D1; font-size: 11px; border: none;")
        ub_lay.addWidget(self.lbl_unlock_title)
        ub_lay.addWidget(self.lbl_unlock_desc)
        self._root.addWidget(self.unlock_box)

        # Skill section
        skill_hdr = QHBoxLayout()
        skill_hdr.setSpacing(6)
        self.lbl_skill_icon = QLabel()
        self.lbl_skill_icon.setFixedSize(26, 26)
        self.lbl_skill_icon.setStyleSheet("border: 1px solid #6E5629; border-radius: 4px; background: #131E29;")
        self.lbl_skill_name = QLabel()
        self.lbl_skill_name.setStyleSheet("font-size: 13px; font-weight: 700; color: #E8D5A8;")
        skill_hdr.addWidget(self.lbl_skill_icon)
        skill_hdr.addWidget(self.lbl_skill_name, 1)
        self._root.addLayout(skill_hdr)

        self.lbl_skill_desc = QLabel()
        self.lbl_skill_desc.setWordWrap(True)
        self.lbl_skill_desc.setFixedWidth(316)
        self.lbl_skill_desc.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Minimum)
        self.lbl_skill_desc.setStyleSheet("color: #D2DCE6; font-size: 11px;")
        self._root.addWidget(self.lbl_skill_desc)

        # Recommended items row (optional)
        self.items_row_wrap = QWidget()
        self.items_row = QHBoxLayout(self.items_row_wrap)
        self.items_row.setContentsMargins(0, 2, 0, 0)
        self.items_row.setSpacing(6)
        self._root.addWidget(self.items_row_wrap)

        # Action hint footer
        self.lbl_hint = QLabel("左键：临时屏蔽/恢复    右键：添加临时成员")
        self.lbl_hint.setStyleSheet("color: #7D8E9E; font-size: 10px; padding-top: 2px;")
        self._root.addWidget(self.lbl_hint)

    def show_champion(
        self,
        champ: Champion,
        global_pos: QPoint,
        ds: SeasonDataset,
        rec_items: Optional[List[str]] = None,
        show_action_hint: bool = True,
    ) -> None:
        pm = self.img_cache.get_pixmap(champ.portrait_url, 60, 60)
        if pm and not pm.isNull():
            self.lbl_portrait.setPixmap(pm)
        else:
            self.lbl_portrait.clear()
        self.lbl_portrait.setStyleSheet(
            f"border: 2px solid {cost_color(champ.cost)}; border-radius: 5px; background: #131E29;"
        )

        self.lbl_name.setText(champ.label())
        if champ.cost > 0:
            self.lbl_cost.setText(f"{champ.cost}g" if is_en() else f"{champ.cost} 金币")
            self.lbl_stats.setText(
                f"Mana {champ.mana}  |  AR/MR {champ.armor}/{champ.mr}  |  Rng {champ.attack_range}"
                if is_en() else
                f"法力 {champ.mana}  |  双抗 {champ.armor}/{champ.mr}  |  射程 {champ.attack_range}"
            )
            self.lbl_stats.setVisible(True)
        else:
            self.lbl_cost.setText("Summon" if is_en() else "羁绊衍生物")
            self.lbl_stats.setVisible(False)
        if is_en():
            tr_labels = [ds.traits[tid].label() for tid in champ.all_trait_ids if tid in ds.traits]
            self.lbl_traits.setText(" · ".join(tr_labels) if tr_labels else "—")
        else:
            self.lbl_traits.setText(" · ".join(champ.all_traits) if champ.all_traits else "—")

        if champ.unlock_task:
            ut = champ.unlock_task
            lv_txt = f"（需要 {ut.required_level} 级）" if ut.required_level else ""
            self.lbl_unlock_title.setText(f"🔒 解锁弈子条件{lv_txt}")
            self.lbl_unlock_desc.setText(ut.desc or "需在对局中达成专属解锁条件")
            self.unlock_box.setVisible(True)
        else:
            self.unlock_box.setVisible(False)

        spm = self.img_cache.get_pixmap(champ.skill_image_url, 26, 26)
        if spm and not spm.isNull():
            self.lbl_skill_icon.setPixmap(spm)
            self.lbl_skill_icon.setVisible(True)
        else:
            self.lbl_skill_icon.setVisible(False)
        self.lbl_skill_name.setText(champ.skill_name or "技能")
        desc = champ.skill_desc or "暂无技能描述"
        if len(desc) > 220:
            desc = desc[:220] + "…"
        self.lbl_skill_desc.setText(desc)

        # Clear old item widgets immediately so none ghost at (0,0)
        while self.items_row.count():
            it = self.items_row.takeAt(0)
            w = it.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()

        if rec_items:
            lbl = QLabel("推荐装备:")
            lbl.setStyleSheet("color: #C8AA6E; font-size: 11px; font-weight: 600;")
            self.items_row.addWidget(lbl)
            for eapi in rec_items[:3]:
                eq = ds.equips.get(eapi)
                if eq:
                    self.items_row.addWidget(ItemIconWidget(eq.image_url, self.img_cache, 22))
                    nm = QLabel(eq.name)
                    nm.setStyleSheet("color: #E5DFD3; font-size: 11px;")
                    self.items_row.addWidget(nm)
            self.items_row.addStretch()
            self.items_row_wrap.setVisible(True)
        else:
            self.items_row_wrap.setVisible(False)

        self.lbl_hint.setVisible(show_action_hint)
        self.lbl_skill_desc.adjustSize()
        self.lbl_unlock_desc.adjustSize()
        self._root.activate()
        self.setMinimumHeight(0)
        self.resize(self.width(), self.sizeHint().height())
        self.adjustSize()

        # Keep inside screen bounds
        screen = self.screen().availableGeometry() if self.screen() else QRect(0, 0, 1920, 1080)
        x = min(max(global_pos.x(), screen.left() + 8), screen.right() - self.width() - 8)
        y = global_pos.y()
        if y + self.height() > screen.bottom() - 8:
            y = max(screen.top() + 8, global_pos.y() - self.height() - 80)
        self.move(x, y)
        self.show()


class ToastOverlay(QFrame):
    """Sleek temporary floating toast notification at top-center of game/screen."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowFlags(
            Qt.WindowType.ToolTip
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setStyleSheet(
            "QFrame { background: rgba(12, 22, 32, 238); border: 1px solid #E2C278; border-radius: 8px; }"
        )
        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 8, 16, 8)
        self.label = QLabel()
        self.label.setStyleSheet("color: #FFF4D2; font-size: 13px; font-weight: 700; border: none;")
        lay.addWidget(self.label)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)

    def show_message(self, text: str, anchor_rect: QRect, duration_ms: int = 2400) -> None:
        self.label.setText(text)
        self.adjustSize()
        x = anchor_rect.center().x() - self.width() // 2
        y = anchor_rect.top() + 84
        self.move(x, y)
        self.show()
        self._timer.start(duration_ms)


class MiniTogglePill(QWidget):
    """Tiny always-on-top non-activating Hextech pill shown in top-left when UI is hidden."""

    clicked = Signal()

    def __init__(self, text: str, tooltip: str = "", parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowFlags(
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.btn = QPushButton(text)
        self.btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn.setFixedHeight(26)
        self.btn.setToolTip(tooltip)
        self.btn.setStyleSheet(
            "QPushButton { background: qlineargradient(y1:0,y2:1,stop:0 rgba(36,54,72,235),stop:1 rgba(14,22,31,240)); "
            "border: 1px solid #C8AA6E; border-radius: 13px; padding: 2px 10px; "
            "color: #FFE594; font-size: 11px; font-weight: 800; }"
            "QPushButton:hover { background: rgba(52,78,102,245); border-color: #FFF0B8; color: #FFFFFF; }"
        )
        self.btn.clicked.connect(self.clicked.emit)
        lay.addWidget(self.btn)
        self.adjustSize()
