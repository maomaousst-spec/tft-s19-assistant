"""Hextech dark-gold visual theme and color palettes for the TFT overlay."""
from __future__ import annotations

COST_COLORS = {
    1: "#8C9AA8",  # Common gray
    2: "#26C273",  # Uncommon green
    3: "#2E9BFF",  # Rare blue
    4: "#C94BF5",  # Epic purple
    5: "#F5B82E",  # Legendary gold
    6: "#FF68B4",  # Special prismatic
    7: "#FF68B4",
}

TIER_COLORS = {
    "SS": ("#FF4D5E", "#3B111A"),
    "S":  ("#F5B82E", "#38290A"),
    "A":  ("#C94BF5", "#2B1136"),
    "B":  ("#2E9BFF", "#0E253B"),
    "C":  ("#26C273", "#0D2D1E"),
    "D":  ("#8C9AA8", "#1E252D"),
}

# Trait activation color_level from Tencent API (1 bronze, 2 silver, 3 gold, 4/5 prismatic/unique)
TRAIT_TIER_COLORS = {
    0: ("#5C6873", "#141D26", "#2A3642"),  # inactive
    1: ("#CD8C5A", "#2B1D13", "#8A5B36"),  # bronze
    2: ("#D3DDE6", "#242D36", "#8FA1B3"),  # silver
    3: ("#F5C451", "#33270C", "#C89B3C"),  # gold
    4: ("#7EF9FF", "#162A36", "#64D2FF"),  # prismatic
    5: ("#FFB347", "#36200D", "#E88B28"),  # unique / 5-cost trait
}


def cost_color(cost: int) -> str:
    return COST_COLORS.get(cost, COST_COLORS[5] if cost >= 5 else COST_COLORS[1])


HEXTECH_QSS = """
QWidget {
    font-family: "Microsoft YaHei UI", "Microsoft YaHei", "Segoe UI", sans-serif;
    color: #EDE6D6;
    font-size: 12px;
}

QFrame#PanelCard, QDialog {
    background-color: rgba(12, 20, 28, 240);
    border: 1px solid #6E5629;
    border-radius: 6px;
}

QFrame#TooltipCard {
    background-color: rgba(10, 17, 24, 248);
    border: 1px solid #C8AA6E;
    border-radius: 6px;
}

QPushButton {
    background-color: rgba(24, 38, 52, 225);
    border: 1px solid #594624;
    border-radius: 4px;
    padding: 4px 8px;
    color: #E8DEC8;
    font-weight: 600;
}
QPushButton:hover {
    background-color: rgba(42, 64, 84, 240);
    border-color: #C8AA6E;
    color: #FFF6DC;
}
QPushButton:pressed {
    background-color: rgba(200, 170, 110, 60);
}
QPushButton[active="true"] {
    background-color: rgba(200, 170, 110, 55);
    border-color: #E2C278;
    color: #FFE9A8;
}

QPushButton#NavBtn {
    background-color: rgba(15, 25, 35, 232);
    border: 1px solid #5A4725;
    border-radius: 4px;
    padding: 4px 2px;
    font-size: 11px;
    font-weight: 700;
    color: #D8C79F;
}
QPushButton#NavBtn:hover {
    background-color: rgba(48, 68, 86, 240);
    border-color: #E2C278;
    color: #FFF7E0;
}
QPushButton#NavBtn[active="true"] {
    background-color: rgba(168, 130, 58, 120);
    border-color: #F0D28C;
    color: #FFFFFF;
}

QLineEdit, QTextEdit, QComboBox {
    background-color: rgba(8, 14, 20, 235);
    border: 1px solid #4E3E22;
    border-radius: 4px;
    padding: 3px 6px;
    color: #F2ECE0;
    selection-background-color: #8C6D32;
}
QLineEdit:focus, QTextEdit:focus, QComboBox:focus {
    border-color: #C8AA6E;
}

QComboBox::drop-down {
    border: none;
    width: 18px;
}
QComboBox QAbstractItemView {
    background-color: #0E1721;
    border: 1px solid #C8AA6E;
    selection-background-color: #2B4257;
    color: #F2ECE0;
}

QScrollArea {
    border: none;
    background: transparent;
}
QScrollArea > QWidget > QWidget {
    background: transparent;
}
QWidget#ScrollContent {
    background: transparent;
}
QScrollBar:vertical {
    background: rgba(12, 20, 28, 140);
    width: 6px;
    margin: 2px 0;
    border-radius: 3px;
}
QScrollBar::handle:vertical {
    background: #6B552C;
    min-height: 24px;
    border-radius: 3px;
}
QScrollBar::handle:vertical:hover {
    background: #C8AA6E;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}

QCheckBox {
    spacing: 6px;
    color: #E6DEC8;
}
QCheckBox::indicator {
    width: 14px;
    height: 14px;
    border: 1px solid #785E2F;
    border-radius: 3px;
    background: #0D1620;
}
QCheckBox::indicator:checked {
    background: #C8AA6E;
    border-color: #F0D28C;
}
"""
