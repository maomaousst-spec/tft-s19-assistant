"""Lightweight bilingual (zh / en) internationalization helper for TFT S19 Assistant."""
from __future__ import annotations

import locale
import re
from typing import Dict

_CURRENT_LANG = "zh"


def detect_system_lang() -> str:
    try:
        loc = (locale.getlocale()[0] or "").lower()
        if not loc:
            loc = (locale.getdefaultlocale()[0] or "").lower()  # type: ignore[attr-defined]
        if loc.startswith(("zh", "chinese")):
            return "zh"
        if loc:
            return "en"
    except Exception:
        pass
    return "zh"


def set_lang(mode: str) -> str:
    global _CURRENT_LANG
    m = str(mode or "auto").lower().strip()
    if m in ("zh", "en"):
        _CURRENT_LANG = m
    else:
        _CURRENT_LANG = detect_system_lang()
    return _CURRENT_LANG


def get_lang() -> str:
    return _CURRENT_LANG


def is_en() -> bool:
    return _CURRENT_LANG == "en"


def api_to_en_name(api_name: str, fallback: str = "") -> str:
    """Convert official TFT api_name (e.g. DA_Vayne19, DA_Artifact_NavoriFlickerblade) to clean English."""
    s = str(api_name or "").strip()
    if not s:
        return fallback
    is_rad = bool(re.search(r"_?Radiant$", s, re.I))
    s = re.sub(r"_?Radiant$", "", s, flags=re.I)
    s = re.sub(r"^(?:DA_Item_Artifact_|DA_Artifact_|DA_Component_|DA_19_|DA_|TFT\d*_Augment_|TFT\d*_Item_|TFT\d*_)", "", s)
    s = re.sub(r"(?:19_UniqueTrait|_UniqueTrait|19_Indie|19_KDA|KDA19|_TrueDamage19|19)$", "", s)
    s = re.sub(r"Plus$", "+", s)
    s = re.sub(r"([a-z])([A-Z])", r"\1 \2", s)
    s = s.replace("_", " ").strip()
    if not s or s.isdigit():
        return fallback
    if is_rad:
        return f"Radiant {s}"
    return s


STRINGS: Dict[str, Dict[str, str]] = {
    # Top-left nav & controls
    "nav_comps": {"zh": "阵容", "en": "Comps"},
    "nav_scan": {"zh": "识屏", "en": "Scan"},
    "nav_tier": {"zh": "评级", "en": "Tiers"},
    "nav_emblems": {"zh": "转职", "en": "Embl"},
    "nav_code": {"zh": "小队", "en": "Code"},
    "nav_guide": {"zh": "攻略", "en": "Guide"},
    "nav_hide": {"zh": "隐藏", "en": "Hide"},
    "nav_settings": {"zh": "设置", "en": "Opts"},
    "nav_quit": {"zh": "退出", "en": "Quit"},
    "add_temp": {"zh": "+临时", "en": "+Flex"},
    "reset_temp": {"zh": "重置", "en": "Reset"},
    "search_ph": {"zh": "多关键词搜索（空格分隔，如 主宰 VN）", "en": "Multi-keyword search (e.g. Vayne Jugg)"},
    "fav_btn": {"zh": "★收藏", "en": "★Fav"},
    "import_btn": {"zh": "导表", "en": "Import"},
    "back_all": {"zh": "返回全部", "en": "Show All"},
    "src_hot": {"zh": "热门榜", "en": "Meta"},
    "src_niche": {"zh": "冷门/专属", "en": "Niche/Hero"},
    "src_mine": {"zh": "我的", "en": "Custom"},
    "src_all": {"zh": "全部", "en": "All"},
    "src_official": {"zh": "官方严选", "en": "Curated"},
    "src_meta": {"zh": "胜率大盘", "en": "Meta 40K"},
    "src_sheet": {"zh": "表格导入", "en": "Sheet"},
    "count_suffix": {"zh": "套", "en": "comps"},
    "rec_prefix": {"zh": "推荐", "en": "Rec"},
    "expand_pill": {"zh": "S19 展开", "en": "S19 Show"},

    # Bottom-left items & traits
    "bl_title": {"zh": "✥ 核心装备（按住拖动）", "en": "✥ Core Items (Drag)"},
    "search_eq": {"zh": "搜装备", "en": "Items"},
    "fold": {"zh": "收起", "en": "Fold"},
    "carousel_prio": {"zh": "抢装:", "en": "Prio:"},
    "bis_hint": {"zh": "必=不可替 下=可替", "en": "B=Lock Sub=Alt"},
    "bis_badge": {"zh": "必", "en": "B"},
    "art_badge": {"zh": "神器", "en": "Art"},
    "rad_badge": {"zh": "光明", "en": "Rad"},
    "active_traits": {"zh": "当前羁绊", "en": "Active Traits"},
    "mini_items": {"zh": "装备 ▲", "en": "Items ▲"},
    "no_items": {"zh": "该阵容暂无推荐装备", "en": "No recommended items"},

    # Bottom-right board
    "br_title": {"zh": "推荐站位", "en": "Positioning"},
    "board_final": {"zh": "最终", "en": "Final"},
    "board_unlock95": {"zh": "解锁95", "en": "Unlock95"},
    "board_lv8": {"zh": "8级", "en": "Lv8"},
    "board_lv7": {"zh": "7级", "en": "Lv7"},
    "board_lv6": {"zh": "6级", "en": "Lv6"},
    "board_mid": {"zh": "中期", "en": "Mid"},
    "board_early": {"zh": "前期", "en": "Early"},
    "copy_stage_code": {"zh": "复制码", "en": "Copy"},
    "mini_board": {"zh": "站位 ▲", "en": "Board ▲"},
    "pet_tag": {"zh": "衍", "en": "Pet"},

    # Choice overlay & Tier list
    "best_pick": {"zh": "★首选", "en": "★BEST"},
    "best_pick_long": {"zh": "[推荐首选]", "en": "[BEST PICK]"},
    "stat_fmt": {"zh": "前四 {top4:.0f}% · 吃鸡 {win:.0f}% · 均排 {avg:.2f}", "en": "Top4 {top4:.0f}% · Win {win:.0f}% · Avg {avg:.2f}"},
    "give_cur": {"zh": "★给:", "en": "★For:"},
    "give_best": {"zh": "适合:", "en": "Best:"},
    "tab_aug": {"zh": "海克斯", "en": "Augments"},
    "tab_art": {"zh": "神器", "en": "Artifacts"},
    "tab_rad": {"zh": "光明装备", "en": "Radiants"},
    "tier_title": {"zh": "海克斯评级 / 神器与光明强度榜", "en": "Augment / Artifact / Radiant Meta Tier List"},
    "choice_title": {"zh": "🎯 Ctrl+5 识屏选牌分析", "en": "🎯 Ctrl+5 Screen Choice Analysis"},
    "close": {"zh": "关闭", "en": "Close"},

    # Settings / Guide / Sponsor / Feedback / Changelog
    "settings_title": {"zh": "设置与数据源管理", "en": "Settings & Data Sources"},
    "refresh_data": {"zh": "立即刷新数据", "en": "Refresh Data"},
    "chk_bl": {"zh": "显示左下角「核心装备与实时羁绊」", "en": "Show Bottom-Left Core Items && Traits"},
    "chk_br": {"zh": "显示右下角「4×7 推荐站位图」", "en": "Show Bottom-Right 4x7 Hex Board"},
    "chk_follow": {"zh": "自动跟随游戏窗口位置（支持全屏/窗口）", "en": "Auto-track Game Window (Fullscreen / Windowed)"},
    "chk_auto_choice": {
        "zh": "自动识别海克斯 / 神器选择界面，并在卡片正上方悬浮评级（免按快捷键）",
        "en": "Auto-detect Augment / Anvil choices && float click-through ratings above cards",
    },
    "chk_auto_copy": {
        "zh": "切换阵容时自动复制官方小队码（切回游戏 Team Planner 按 Ctrl+V 粘贴）",
        "en": "Auto-copy official Team Planner code when switching comps (Ctrl+V in-game)",
    },
    "opacity": {"zh": "不透明度:", "en": "Opacity:"},
    "ui_scale": {"zh": "界面缩放:", "en": "UI Scale:"},
    "language": {"zh": "界面语言:", "en": "Language:"},
    "lang_auto": {"zh": "自动跟随系统 (Auto)", "en": "Auto (System Locale)"},
    "btn_quit": {"zh": "退出助手", "en": "Quit App"},
    "btn_reset_pos": {"zh": "重置角落位置", "en": "Reset Pos"},
    "btn_guide": {"zh": "操作说明", "en": "Guide"},
    "btn_changelog": {"zh": "更新日志", "en": "Changelog"},
    "btn_feedback": {"zh": "问题反馈", "en": "Feedback"},
    "btn_sponsor": {"zh": "☕ 赞赏作者", "en": "☕ Sponsor"},
    "btn_cancel": {"zh": "取消", "en": "Cancel"},
    "btn_save": {"zh": "保存并应用", "en": "Save && Apply"},
    "feedback_title": {"zh": "问题反馈与建议", "en": "Feedback & Bug Report"},
    "changelog_title": {"zh": "更新日志 (Changelog)", "en": "Changelog"},
    "sponsor_title": {"zh": "赞赏作者 — 开源免费，祝把把吃鸡！", "en": "Sponsor Author — Free & Open Source!"},
    "guide_title": {"zh": "云顶 S19 绿色助手 — 快捷操控指南", "en": "TFT S19 Assistant — Quick Controls Guide"},
    "start_playing": {"zh": "我知道了，开始上分！", "en": "Got it, let's play!"},
    "copy_email": {"zh": "复制邮箱", "en": "Copy Email"},
    "send_email": {"zh": "打开邮件客户端发送", "en": "Open Mail App"},
    "open_github_issues": {"zh": "前往 GitHub Issues", "en": "Open GitHub Issues"},
}


def t(key: str, **kwargs) -> str:
    entry = STRINGS.get(key)
    if not entry:
        return key
    val = entry.get(_CURRENT_LANG) or entry.get("zh") or key
    return val.format(**kwargs) if kwargs else val
