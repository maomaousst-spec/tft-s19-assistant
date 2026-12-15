"""Main overlay coordinator: manages all corner windows, game-window tracking, hotkeys, and tray."""
from __future__ import annotations

import ctypes
from ctypes import wintypes
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

from PySide6.QtCore import QAbstractNativeEventFilter, QObject, QRect, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

import numpy as np
from data.analyzer import (
    ANVIL_STRIP_NORM,
    AUG_STRIP_NORM,
    S19RatingEngine,
    ScreenAnalysisResult,
    ScreenOCRAnalyzer,
)
from data.image_cache import ImageCache
from data.live_stats import (
    LiveMetaStats,
    LiveMetaStatsFetcher,
    build_40k_meta_comps,
    merge_and_deduplicate_comps,
    sync_missing_augments_from_live,
)
from data.official_fetcher import (
    OfficialDataFetcher,
    encode_team_planner_code,
)
from data.storage import LocalStorage
from i18n import is_en, set_lang, t
from models import SeasonDataset, TeamComp
from ui.analyzer_ui import ChoiceAnalyzerWindow, FloatingChoiceBadgesManager, MetaTierDialog
from ui.bottom_panels import BottomLeftWindow, BottomRightWindow
from ui.dialogs import (
    BatchImportDialog,
    CustomCompDialog,
    EmblemChartDialog,
    EquipSearchDialog,
    QuickGuideDialog,
    SettingsDialog,
    SponsorDialog,
    TempChampionDialog,
)
from ui.theme import HEXTECH_QSS
from data.safe_url import safe_open_url
from ui.tier_board import TierBoardDialog
from ui.top_left import TopLeftHubWindow
from ui.widgets import MiniTogglePill, ToastOverlay

try:
    import win32con
    import win32gui
except Exception:
    win32con = None  # type: ignore
    win32gui = None  # type: ignore


GAME_CANDIDATES = (
    ("UnrealWindow", None),                                # S19+ TFT Unreal Engine standalone client
    ("RiotWindowClass", "League of Legends (TM) Client"),  # Classic LoL / TFT client
)

APP_VERSION = "1.2.4"
GITHUB_LATEST_RELEASE_API = "https://api.github.com/repos/maomaousst-spec/tft-s19-assistant/releases/latest"


def _parse_semver(tag: str) -> tuple:
    import re
    nums = [int(x) for x in re.findall(r"\d+", str(tag or ""))[:3]]
    while len(nums) < 3:
        nums.append(0)
    return tuple(nums)


def _make_tray_icon() -> QIcon:
    pm = QPixmap(32, 32)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setBrush(QColor("#142230"))
    p.setPen(QColor("#E2C278"))
    p.drawRoundedRect(2, 2, 28, 28, 6, 6)
    p.setPen(QColor("#FFE58F"))
    p.drawText(pm.rect(), Qt.AlignmentFlag.AlignCenter, "S19")
    p.end()
    return QIcon(pm)


WM_HOTKEY = 0x0312
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_NOREPEAT = 0x4000
VK_HOME = 0x24
VK_F1 = 0x70
VK_F2 = 0x71
VK_F3 = 0x72
VK_F4 = 0x73
VK_5 = 0x35
VK_UP = 0x26
VK_DOWN = 0x28


class _NativeHotkeyFilter(QAbstractNativeEventFilter):
    def __init__(self, callback) -> None:
        super().__init__()
        self._callback = callback

    def nativeEventFilter(self, eventType, message):
        if eventType in (b"windows_generic_MSG", b"windows_dispatcher_MSG"):
            try:
                msg = wintypes.MSG.from_address(int(message))
                if msg.message == WM_HOTKEY:
                    self._callback(int(msg.wParam))
                    return True, 0
            except Exception:
                pass
        return False, 0


class HotkeyBridge(QObject):
    """Native Windows RegisterHotKey bridge (zero low-level keyboard hooks).

    Hotkeys:
    - Home or F1: Hide / Show entire overlay
    - F2: Toggle compact / full 4-corner mode
    - Alt + Up / Down: Switch previous / next comp
    """

    toggle_ui = Signal()
    toggle_bottom = Signal()
    prev_comp = Signal()
    next_comp = Signal()
    analyze_screen = Signal()
    copy_code = Signal()

    def __init__(self, app: QApplication) -> None:
        super().__init__()
        self._app = app
        self._registered_ids: List[int] = []
        self._filter = _NativeHotkeyFilter(self._on_hotkey_id)

    def start(self) -> None:
        self._app.installNativeEventFilter(self._filter)
        user32 = ctypes.windll.user32
        bindings = [
            (1, MOD_NOREPEAT, VK_HOME),
            (2, MOD_NOREPEAT, VK_F1),
            (3, MOD_NOREPEAT, VK_F2),
            (4, MOD_ALT | MOD_NOREPEAT, VK_UP),
            (5, MOD_ALT | MOD_NOREPEAT, VK_DOWN),
            (6, MOD_CONTROL | MOD_NOREPEAT, VK_5),
            (7, MOD_NOREPEAT, VK_F3),
            (8, MOD_NOREPEAT, VK_F4),
        ]
        for hid, mods, vk in bindings:
            if user32.RegisterHotKey(None, hid, mods, vk):
                self._registered_ids.append(hid)

    def stop(self) -> None:
        user32 = ctypes.windll.user32
        for hid in self._registered_ids:
            try:
                user32.UnregisterHotKey(None, hid)
            except Exception:
                pass
        self._registered_ids.clear()
        try:
            self._app.removeNativeEventFilter(self._filter)
        except Exception:
            pass

    def _on_hotkey_id(self, hid: int) -> None:
        if hid in (1, 2):
            self.toggle_ui.emit()
        elif hid == 3:
            self.toggle_bottom.emit()
        elif hid == 4:
            self.prev_comp.emit()
        elif hid == 5:
            self.next_comp.emit()
        elif hid in (6, 7):
            self.analyze_screen.emit()
        elif hid == 8:
            self.copy_code.emit()


class TFTAssistantController(QObject):
    data_ready = Signal(object, object)         # SeasonDataset, LiveMetaStats (initial / manual refresh)
    silent_data_ready = Signal(object, object)  # SeasonDataset, LiveMetaStats (background hotfix sync)
    data_error = Signal(str)
    toast_signal = Signal(str, int)
    screen_analysis_ready = Signal(object)      # ScreenAnalysisResult
    auto_choices_ready = Signal(object)         # ScreenAnalysisResult (auto watcher)
    update_available = Signal(str, str)         # (latest_tag, release_url)

    def __init__(self, base_dir: Path, app: QApplication) -> None:
        super().__init__()
        self.base_dir = base_dir
        self.app = app
        self.app.setStyleSheet(HEXTECH_QSS)

        self.storage = LocalStorage(base_dir)
        self.settings: Dict[str, Any] = self.storage.load_settings()
        set_lang(str(self.settings.get("language", "auto")))
        self.favorites: Set[str] = self.storage.load_favorites()
        self.custom_comps: List[TeamComp] = self.storage.load_custom_comps()
        self.sheet_comps, self._sheet_status_msg = self.storage.load_sheet_comps_with_status()

        self.fetcher = OfficialDataFetcher(base_dir)
        self.live_stats_fetcher = LiveMetaStatsFetcher(base_dir)
        self.live_stats: LiveMetaStats = LiveMetaStats()
        self.img_cache = ImageCache(base_dir / "cache", self)
        self.ocr_analyzer = ScreenOCRAnalyzer()
        self.rating_engine: Optional[S19RatingEngine] = None
        self._scanning = False
        self._auto_scanning = False
        self._last_strip_thumb: Optional[np.ndarray] = None
        self._last_choice_ocr_ts: float = 0.0
        self._current_scale = 1.0

        self.ds: Optional[SeasonDataset] = None
        self.all_comps: List[TeamComp] = []
        self.current_comp: Optional[TeamComp] = None
        self.banned_apis: Set[str] = set()
        self.temp_apis: List[str] = []
        self.ui_visible = True
        self._anchor_rect = self._primary_screen_rect()
        self._temp_dlg: Optional[TempChampionDialog] = None
        self._emblem_dlg: Optional[EmblemChartDialog] = None
        self._equip_dlg: Optional[EquipSearchDialog] = None
        self._tier_dlg: Optional[MetaTierDialog] = None
        self._tier_board_dlg: Optional[TierBoardDialog] = None
        self._settings_dlg: Optional[SettingsDialog] = None

        # Corner windows (independent frameless windows -> game center stays 100% natively clickable!)
        self.win_tl = TopLeftHubWindow(self.img_cache)
        self.win_bl = BottomLeftWindow(self.img_cache)
        self.win_br = BottomRightWindow(self.img_cache)
        self.win_choice = ChoiceAnalyzerWindow(self.img_cache)
        self.choice_badges = FloatingChoiceBadgesManager()
        self.pill_tl = MiniTogglePill(t("expand_pill"), "Click to restore overlay (Home / F1)" if is_en() else "点击展开全部悬浮窗（快捷键 Home / F1）")
        self.toast = ToastOverlay()

        self._wire_signals()
        self._setup_tray()

        # Hotkeys (native Windows RegisterHotKey: Home / F1 / F2 / F3 / F4 / Ctrl+5 / Alt+Up/Down)
        self.hotkeys = HotkeyBridge(self.app)
        self.hotkeys.toggle_ui.connect(self.toggle_all_ui)
        self.hotkeys.toggle_bottom.connect(self.toggle_bottom_panels)
        self.hotkeys.prev_comp.connect(lambda: self.step_comp(-1))
        self.hotkeys.next_comp.connect(lambda: self.step_comp(1))
        self.hotkeys.analyze_screen.connect(self.trigger_screen_analysis)
        self.hotkeys.copy_code.connect(self.copy_team_code)
        self.hotkeys.start()

        # Periodic game-window geometry tracker & Win32 HWND_TOPMOST assertion (read-only)
        self._track_timer = QTimer(self)
        self._track_timer.setInterval(500)
        self._track_timer.timeout.connect(self._sync_anchor_rect)
        self._track_timer.start()
        self._noactivate_applied: Set[int] = set()

        # Cumulative usage timer (ticks every 60s -> shows 1-time friendly sponsor dialog after 3 hours)
        self._usage_timer = QTimer(self)
        self._usage_timer.setInterval(60_000)
        self._usage_timer.timeout.connect(self._on_usage_tick)
        self._usage_timer.start()

        # Ultra-fast auto-watcher (500ms tick, <1ms two-strip diff gate, ~150ms OCR -> <0.6s total!)
        self._choice_watch_timer = QTimer(self)
        self._choice_watch_timer.setInterval(500)
        self._choice_watch_timer.timeout.connect(self._poll_choice_screen)
        self._choice_watch_timer.start()

        # Hourly silent background meta refresh so fast hotfix days stay fresh without restarting!
        self._bg_refreshing = False
        self._auto_refresh_timer = QTimer(self)
        self._auto_refresh_timer.setInterval(60 * 60 * 1000)  # every 60 minutes
        self._auto_refresh_timer.timeout.connect(lambda: self._silent_refresh_async(force_live=True))
        self._auto_refresh_timer.start()

        self._sponsor_dlg: Optional[SponsorDialog] = None
        self._guide_dlg: Optional[QuickGuideDialog] = None
        self._latest_release_url: str = ""

        self.data_ready.connect(self._on_dataset_loaded)
        self.silent_data_ready.connect(self._on_silent_data_refreshed)
        self.data_error.connect(self._on_dataset_error)
        self.toast_signal.connect(lambda m, d: self.toast.show_message(m, self._anchor_rect, d))
        self.screen_analysis_ready.connect(self._on_screen_analysis_ready)
        self.auto_choices_ready.connect(self._on_auto_choices_ready)
        self.update_available.connect(self._on_update_available)

    def _wire_signals(self) -> None:
        self.win_tl.comp_selected.connect(self.select_comp)
        self.win_tl.fav_toggled.connect(self.toggle_favorite)
        self.win_tl.ban_toggled.connect(self.toggle_ban)
        self.win_tl.open_temp_picker.connect(self.open_temp_picker)
        self.win_tl.reset_temp_requested.connect(self.reset_temp)
        self.win_tl.copy_team_code_requested.connect(self.copy_team_code)
        self.win_tl.open_emblems_requested.connect(self.open_emblem_chart)
        self.win_tl.open_custom_comp_requested.connect(self.open_custom_comp_dialog)
        self.win_tl.open_batch_import_requested.connect(self.open_batch_import_dialog)
        self.win_tl.open_settings_requested.connect(self.open_settings_dialog)
        self.win_tl.hide_all_requested.connect(self.toggle_all_ui)
        self.win_tl.analyze_screen_requested.connect(self.trigger_screen_analysis)
        self.win_tl.open_meta_tier_requested.connect(self.open_meta_tier_dialog)
        self.win_tl.open_tier_board_requested.connect(self.open_tier_board_dialog)
        self.win_tl.scale_changed.connect(self._on_tl_scale_changed)
        self.win_tl.quit_requested.connect(self.quit_app)
        self.win_choice.comp_selected.connect(self.select_comp)
        self.pill_tl.clicked.connect(self.toggle_all_ui)
        self.win_bl.open_equip_search_requested.connect(self.open_equip_search)
        self.win_bl.close_panel_requested.connect(lambda: self._close_corner_panel("show_bottom_left", self.win_bl, "左下装备栏"))
        self.win_br.close_panel_requested.connect(lambda: self._close_corner_panel("show_bottom_right", self.win_br, "右下站位图"))
        self.win_br.copy_stage_code_requested.connect(self.copy_stage_team_code)
        self.win_bl.layout_changed.connect(self._reposition_windows)
        self.win_br.layout_changed.connect(self._reposition_windows)
        self.win_bl.position_dragged.connect(lambda p: self._on_panel_dragged("bl_custom_pos", p, self.win_bl))
        self.win_bl.reset_position_requested.connect(lambda: self._reset_panel_pos("bl_custom_pos", "左下装备栏"))

    def _setup_tray(self) -> None:
        self.tray = QSystemTrayIcon(_make_tray_icon(), self.app)
        self.tray.setToolTip("云顶之弈 S19 绿色助手（Home 隐藏/显示）")
        menu = QMenu()

        act_toggle = QAction("显示 / 隐藏悬浮窗 (Home)", menu)
        act_toggle.triggered.connect(self.toggle_all_ui)
        menu.addAction(act_toggle)

        act_emblem = QAction("打开转职合成表", menu)
        act_emblem.triggered.connect(self.open_emblem_chart)
        menu.addAction(act_emblem)

        act_refresh = QAction("刷新 S19 最新数据", menu)
        act_refresh.triggered.connect(lambda: self.load_data_async(force_refresh=True))
        menu.addAction(act_refresh)

        act_settings = QAction("设置", menu)
        act_settings.triggered.connect(self.open_settings_dialog)
        menu.addAction(act_settings)

        menu.addSeparator()
        act_quit = QAction("退出助手", menu)
        act_quit.triggered.connect(self.quit_app)
        menu.addAction(act_quit)

        self.tray.setContextMenu(menu)
        self.tray.activated.connect(
            lambda reason: self.toggle_all_ui()
            if reason == QSystemTrayIcon.ActivationReason.Trigger
            else None
        )
        self.tray.show()

    def start(self, force_refresh: bool = False) -> None:
        self._apply_opacity()
        self.win_tl.show()
        self._reposition_windows()

        # Instant boot from local cache when available, then silently fetch latest hourly hotfix in background!
        if not force_refresh:
            cached_ds = self.fetcher.load_cached_only()
            cached_live = self.live_stats_fetcher.load_cached_only()
            if cached_ds is not None and cached_live is not None:
                self._on_dataset_loaded(cached_ds, cached_live)
                # Silently pull fresh upstream data on every open if cache is >15 min old
                if self.live_stats_fetcher.cache_age_seconds() > 900 or self.fetcher.cache_age_seconds() > 7200:
                    QTimer.singleShot(1500, lambda: self._silent_refresh_async(force_live=True))
                QTimer.singleShot(6000, self._check_github_release_async)
                return

        self.toast.show_message("正在加载云顶之弈 S19 最新数据...", self._anchor_rect, 2200)
        self.load_data_async(force_refresh=force_refresh)
        QTimer.singleShot(6000, self._check_github_release_async)

    def load_data_async(self, force_refresh: bool = False) -> None:
        def worker() -> None:
            try:
                ds = self.fetcher.load_dataset(force_refresh=force_refresh)
                live = self.live_stats_fetcher.load(force_refresh=force_refresh)
                self.data_ready.emit(ds, live)
            except Exception as exc:
                self.data_error.emit(str(exc))

        threading.Thread(target=worker, daemon=True).start()

    def _silent_refresh_async(self, force_live: bool = True) -> None:
        """Background hotfix sync: refreshes live rolling stats & stale official data without interrupting play."""
        if self._bg_refreshing:
            return
        self._bg_refreshing = True

        def worker() -> None:
            try:
                need_off = self.fetcher.cache_age_seconds() > self.fetcher.CACHE_TTL_SECONDS
                ds = self.fetcher.load_dataset(force_refresh=need_off)
                live = self.live_stats_fetcher.load(force_refresh=force_live)
                self.silent_data_ready.emit(ds, live)
            except Exception:
                self._bg_refreshing = False

        threading.Thread(target=worker, daemon=True).start()

    def _on_silent_data_refreshed(self, ds: SeasonDataset, live: LiveMetaStats) -> None:
        self._bg_refreshing = False
        prev_comp_id = self.current_comp.comp_id if self.current_comp else ""
        prev_comp_name = self.current_comp.name if self.current_comp else ""
        self.ds = ds
        self.live_stats = live or LiveMetaStats()
        self._rebuild_all_comps()

        # Preserve user's active comp selection smoothly (never yank their board mid-game!)
        restored = next((c for c in self.all_comps if c.comp_id == prev_comp_id), None)
        if restored is None and prev_comp_name:
            restored = next((c for c in self.all_comps if c.name == prev_comp_name), None)
        if restored is not None:
            self.current_comp = restored
        elif self.all_comps and self.current_comp is None:
            self.current_comp = self.all_comps[0]

        self._refresh_all_views()
        # Keep any already-open TierBoardDialog / MetaTierDialog seamlessly synced on background hotfix!
        if self._tier_dlg is not None and self._tier_dlg.isVisible() and self.rating_engine:
            self._tier_dlg.ds = self.ds
            self._tier_dlg.engine = self.rating_engine
            self._tier_dlg.current_comp = self.current_comp
            self._tier_dlg._rebuild()
        if self._tier_board_dlg is not None and self._tier_board_dlg.isVisible() and self.ds:
            self._tier_board_dlg.ds = self.ds
            self._tier_board_dlg.live_stats = self.live_stats
            self._tier_board_dlg.all_comps = list(self.all_comps)
            self._tier_board_dlg._rebuild_comp_board()
            self._tier_board_dlg._rebuild_aug_board()
        ts_str = live.pc_updated_at or live.updated_at or ""
        rec_k = f"{live.record_count / 10000:.1f}万" if live.record_count >= 10000 else str(live.record_count)
        msg = (
            f"🔄 Live PC S19 meta synced ({ts_str})"
            if is_en()
            else f"🔄 已自动同步最新 PC 端游数据（{ts_str} · {rec_k}场大师+）"
        )
        self.toast.show_message(msg, self._anchor_rect, 2800)

    def _check_github_release_async(self) -> None:
        def worker() -> None:
            try:
                import requests
                r = requests.get(
                    GITHUB_LATEST_RELEASE_API,
                    headers={"User-Agent": "TFT-S19-Assistant", "Accept": "application/vnd.github+json"},
                    timeout=4,
                )
                if r.status_code != 200:
                    return
                data = r.json()
                tag = str(data.get("tag_name") or "").strip()
                url = str(data.get("html_url") or "").strip()
                if tag and url and _parse_semver(tag) > _parse_semver(APP_VERSION):
                    self.update_available.emit(tag, url)
            except Exception:
                pass

        threading.Thread(target=worker, daemon=True).start()

    def _on_update_available(self, latest_tag: str, release_url: str) -> None:
        self._latest_release_url = release_url
        # Add quick clickable menu item in system tray too
        if hasattr(self, "tray") and self.tray.contextMenu():
            act_upd = QAction(f"🆕 下载新版本 {latest_tag}", self.tray.contextMenu())
            act_upd.triggered.connect(lambda: safe_open_url(release_url))
            self.tray.contextMenu().insertAction(self.tray.contextMenu().actions()[0], act_upd)
        msg = (
            f"🆕 New version {latest_tag} available on GitHub Releases (click tray icon to download)"
            if is_en()
            else f"🆕 发现助手新版本 {latest_tag}！右键右下角托盘图标可一键直达下载"
        )
        self.toast.show_message(msg, self._anchor_rect, 4500)

    def _on_dataset_error(self, msg: str) -> None:
        self.toast.show_message(f"数据加载失败：{msg}", self._anchor_rect, 4500)

    def _rebuild_all_comps(self) -> None:
        if self.ds and self.live_stats:
            sync_missing_augments_from_live(self.ds, self.live_stats)
        meta_40k = build_40k_meta_comps(self.live_stats, self.ds) if self.ds else []
        self.all_comps = (
            merge_and_deduplicate_comps(
                meta_40k,
                self.ds.comps,
                self.sheet_comps,
                self.custom_comps,
                self.ds,
                self.live_stats,
            )
            if self.ds
            else list(self.custom_comps)
        )
        if self.ds:
            from data.comp_guides import enrich_comp_augments, enrich_comp_guidance
            for c in self.all_comps:
                enrich_comp_guidance(c, self.ds, self.live_stats)
                enrich_comp_augments(c, self.ds, self.live_stats)
            # Keep ds.comps pointing purely to our unified zero-Tencent comp list for Equip/Emblem/Sheet lookups!
            self.ds.comps = list(self.all_comps)
            # Atomic reference swap instead of mutating live engine in-place (100% thread-safe with OCR workers!)
            self.rating_engine = S19RatingEngine(self.ds, self.all_comps, self.live_stats)

    def _on_dataset_loaded(self, ds: SeasonDataset, live: LiveMetaStats) -> None:
        prev_comp_id = self.current_comp.comp_id if self.current_comp else ""
        prev_comp_name = self.current_comp.name if self.current_comp else ""
        self.ds = ds
        self.live_stats = live or LiveMetaStats()
        self._rebuild_all_comps()
        self._apply_responsive_scale(force=True)

        # Prefetch icons & pre-warm RapidOCR engine once in background so first Augment/Anvil pops in ~0.3s!
        urls = [c.portrait_url for c in ds.champions.values()]
        urls += [s.portrait_url for s in ds.summons.values()]
        urls += [e.image_url for e in ds.equips.values() if e.is_show]
        urls += [t.image_url for t in ds.traits.values()]
        urls += [a.image_url for a in ds.augments.values() if a.image_url]
        self.img_cache.prefetch(urls)
        if not getattr(self, "_ocr_warmed", False):
            self._ocr_warmed = True
            threading.Thread(target=self.ocr_analyzer.warmup, daemon=True).start()

        # Preserve active comp selection on manual refresh instead of yanking board back to #1
        restored = next((c for c in self.all_comps if c.comp_id == prev_comp_id), None) if prev_comp_id else None
        if restored is None and prev_comp_name:
            restored = next((c for c in self.all_comps if c.name == prev_comp_name), None)
        if restored is not None:
            self.current_comp = restored
        elif self.all_comps:
            self.current_comp = self.all_comps[0]
            self.banned_apis.clear()
            self.temp_apis.clear()
        self._refresh_all_views()
        if self._sheet_status_msg and "自动清理" in self._sheet_status_msg:
            self.toast.show_message(self._sheet_status_msg, self._anchor_rect, 4500)
        else:
            self.toast.show_message(
                f"已加载 {ds.season_id.upper()} {ds.season_name}（版本 {ds.patch_version}）· 共 {len(self.all_comps)} 套阵容（按 Ctrl+5 一键识屏推荐）",
                self._anchor_rect,
                3200,
            )
        if not self.settings.get("guide_shown", False):
            QTimer.singleShot(500, lambda: self.open_quick_guide(first_launch=True))

    def _active_champion_apis(self) -> List[str]:
        if not self.current_comp:
            return []
        apis: List[str] = []
        for m in self.current_comp.members:
            if m.champion_api not in self.banned_apis:
                apis.append(m.champion_api)
        for tapi in self.temp_apis:
            if tapi not in self.banned_apis and tapi not in apis:
                apis.append(tapi)
        return apis

    def _refresh_all_views(self) -> None:
        if not self.ds:
            return
        self.win_tl.set_data(
            self.ds,
            self.all_comps,
            self.current_comp,
            self.favorites,
            self.banned_apis,
            self.temp_apis,
        )
        active_apis = self._active_champion_apis()
        self.win_bl.update_view(self.ds, self.current_comp, active_apis, live_stats=self.live_stats)
        self.win_br.update_view(self.ds, self.current_comp)

        if self.ui_visible:
            self.win_tl.show()
            self.win_bl.setVisible(bool(self.settings.get("show_bottom_left", True)))
            self.win_br.setVisible(bool(self.settings.get("show_bottom_right", True)))
        QTimer.singleShot(30, self._reposition_windows)
        self._reposition_windows()

    def select_comp(self, comp_id: str) -> None:
        for c in self.all_comps:
            if c.comp_id == comp_id:
                self.current_comp = c
                # Reset per-game temp bans & additions when switching comps
                self.banned_apis.clear()
                self.temp_apis.clear()
                self._refresh_all_views()
                if self.settings.get("auto_copy_team_code", False):
                    self.copy_team_code(silent=True)
                return

    def step_comp(self, delta: int) -> None:
        comps = self.win_tl.filtered_comps()
        if not comps:
            return
        cur_id = self.current_comp.comp_id if self.current_comp else ""
        idx = 0
        for i, c in enumerate(comps):
            if c.comp_id == cur_id:
                idx = i
                break
        nxt = max(0, min(len(comps) - 1, idx + delta))
        self.select_comp(comps[nxt].comp_id)
        self.toast.show_message(f"已切换阵容：{comps[nxt].name}", self._anchor_rect, 1500)

    def toggle_favorite(self, comp_id: str) -> None:
        if comp_id in self.favorites:
            self.favorites.remove(comp_id)
        else:
            self.favorites.add(comp_id)
        self.storage.save_favorites(self.favorites)
        self.win_tl.favorites = self.favorites
        self.win_tl._rebuild_comp_list()

    def toggle_ban(self, api: str) -> None:
        if api in self.banned_apis:
            self.banned_apis.remove(api)
        else:
            self.banned_apis.add(api)
        self.win_tl.refresh_member_strip(self.banned_apis, self.temp_apis)
        if self.ds:
            self.win_bl.update_view(self.ds, self.current_comp, self._active_champion_apis(), live_stats=self.live_stats)
        self._reposition_windows()

    def open_temp_picker(self) -> None:
        if not self.ds:
            return
        if self._temp_dlg is not None and self._temp_dlg.isVisible():
            self._temp_dlg.raise_()
            return
        dlg = TempChampionDialog(self.ds, self.img_cache, self.temp_apis)
        dlg.temp_changed.connect(self._on_temp_changed)
        dlg.move(self._anchor_rect.left() + 60, self._anchor_rect.top() + 95)
        self._temp_dlg = dlg
        dlg.show()

    def _on_temp_changed(self, new_temp: List[str]) -> None:
        self.temp_apis = list(new_temp)
        self.win_tl.refresh_member_strip(self.banned_apis, self.temp_apis)
        if self.ds:
            self.win_bl.update_view(self.ds, self.current_comp, self._active_champion_apis(), live_stats=self.live_stats)
        self._reposition_windows()

    def reset_temp(self) -> None:
        self.banned_apis.clear()
        self.temp_apis.clear()
        self.win_tl.refresh_member_strip(self.banned_apis, self.temp_apis)
        if self.ds:
            self.win_bl.update_view(self.ds, self.current_comp, self._active_champion_apis(), live_stats=self.live_stats)
        self._reposition_windows()
        self.toast.show_message("已重置所有临时屏蔽与临时成员", self._anchor_rect, 1600)

    def copy_team_code(self, silent: bool = False) -> None:
        if not self.ds or not self.current_comp:
            return
        apis = self._active_champion_apis()
        code = encode_team_planner_code(apis, self.ds)
        QApplication.clipboard().setText(code)
        if not silent:
            msg = (
                f"Copied {self.ds.season_id.upper()} Team Planner code ({min(len(apis), 10)} units) — Ctrl+V in-game!"
                if is_en() else
                f"已复制 {self.ds.season_id.upper()} 官方小队代码（{min(len(apis), 10)} 弈子），小队规划器内 Ctrl+V 粘贴"
            )
            self.toast.show_message(msg, self._anchor_rect, 2400)

    def copy_stage_team_code(self, apis: List[str], stage_label: str) -> None:
        if not self.ds or not apis:
            return
        code = encode_team_planner_code(apis, self.ds)
        QApplication.clipboard().setText(code)
        msg = (
            f"Copied [{stage_label}] Team Planner code ({min(len(apis), 10)} units) — Ctrl+V in-game!"
            if is_en() else
            f"已复制【{stage_label}】官方小队码（{min(len(apis), 10)} 弈子），游戏内小队规划器 Ctrl+V 粘贴"
        )
        self.toast.show_message(msg, self._anchor_rect, 2600)

    def open_emblem_chart(self) -> None:
        if not self.ds:
            return
        if self._emblem_dlg is not None and self._emblem_dlg.isVisible():
            self._emblem_dlg.raise_()
            return
        dlg = EmblemChartDialog(self.ds, self.img_cache, live_stats=self.live_stats)
        dlg.move(self._anchor_rect.left() + 65, self._anchor_rect.top() + 95)
        self._emblem_dlg = dlg
        dlg.show()

    def open_equip_search(self) -> None:
        if not self.ds:
            return
        if self._equip_dlg is not None and self._equip_dlg.isVisible():
            self._equip_dlg.raise_()
            return
        dlg = EquipSearchDialog(self.ds, self.img_cache, live_stats=self.live_stats)
        dlg.move(self._anchor_rect.left() + 65, self._anchor_rect.top() + 95)
        self._equip_dlg = dlg
        dlg.show()

    def open_custom_comp_dialog(self) -> None:
        if not self.ds:
            return
        dlg = CustomCompDialog(self.ds, self.img_cache)
        dlg.comp_created.connect(self._on_custom_comp_created)
        dlg.exec()

    def _on_custom_comp_created(self, comp: TeamComp) -> None:
        self.custom_comps.insert(0, comp)
        self.storage.save_custom_comps(self.custom_comps)
        self._rebuild_all_comps()
        self.current_comp = comp
        self.banned_apis.clear()
        self.temp_apis.clear()
        self._refresh_all_views()
        self.toast.show_message(f"已保存自定义阵容：{comp.name}", self._anchor_rect, 2200)

    def open_batch_import_dialog(self) -> None:
        if not self.ds:
            return
        dlg = BatchImportDialog(self.ds, sheet_url=str(self.settings.get("sheet_url", "")))
        dlg.comps_imported.connect(self._on_batch_imported)
        dlg.exec()

    def _on_batch_imported(self, comps: List[TeamComp], replace_existing: bool, ttl_days: int = 7) -> None:
        if replace_existing:
            self.sheet_comps = list(comps)
        else:
            self.sheet_comps = list(comps) + self.sheet_comps
        exp_at = self.storage.save_sheet_comps(self.sheet_comps, ttl_days=ttl_days)
        self._rebuild_all_comps()
        if comps:
            self.current_comp = comps[0]
            self.banned_apis.clear()
            self.temp_apis.clear()
        self._refresh_all_views()
        exp_tip = f"，有效期至 {exp_at} 后自动清理" if exp_at else ""
        self.toast.show_message(
            f"已导入 {len(comps)} 套「表格导入」阵容{exp_tip}",
            self._anchor_rect,
            3000,
        )

    def open_meta_tier_dialog(self) -> None:
        if not self.ds or not self.rating_engine:
            return
        if self._tier_dlg is not None and self._tier_dlg.isVisible():
            self._tier_dlg.raise_()
            return
        dlg = MetaTierDialog(self.ds, self.img_cache, self.rating_engine, self.current_comp)
        dlg.comp_selected.connect(self.select_comp)
        dlg.move(self._anchor_rect.left() + 65, self._anchor_rect.top() + 90)
        self._tier_dlg = dlg
        dlg.show()

    def trigger_screen_analysis(self) -> None:
        """Ctrl+5 / F3: capture clean game screen, OCR augments/artifacts/traits/shop, recommend comps."""
        if not self.ds or not self.rating_engine or self._scanning:
            return
        self._scanning = True
        self.win_choice.hide()

        # Briefly make overlay invisible for ~45ms so our own panel doesn't occlude left trait bar
        prev_op = float(self.settings.get("opacity", 0.94))
        for w in (self.win_tl, self.win_bl, self.win_br, self.pill_tl):
            w.setWindowOpacity(0.0)
        self.app.processEvents()

        r = self._anchor_rect
        scr = self._screen_for_rect(r)
        pm = scr.grabWindow(0, r.left(), r.top(), r.width(), r.height()) if scr else None

        for w in (self.win_tl, self.win_bl, self.win_br, self.pill_tl):
            w.setWindowOpacity(prev_op)
        self.app.processEvents()

        if pm is None or pm.isNull():
            self._scanning = False
            self.toast.show_message("截屏失败，请重试", self._anchor_rect, 2000)
            return

        qimg = pm.toImage().convertToFormat(pm.toImage().Format.Format_RGB888)
        w, h = qimg.width(), qimg.height()
        bpl = qimg.bytesPerLine()
        ptr = qimg.constBits()
        arr = np.frombuffer(ptr, dtype=np.uint8).reshape((h, bpl))[:, : w * 3].reshape((h, w, 3)).copy()

        self.toast.show_message("🎯 正在识屏分析海克斯 / 神器 / 场上羁绊与商店...", self._anchor_rect, 1800)
        ds = self.ds
        engine = self.rating_engine
        cur = self.current_comp

        def worker() -> None:
            try:
                res = self.ocr_analyzer.analyze_image(arr, ds, engine, current_comp=cur)
                self.screen_analysis_ready.emit(res)
            except Exception as exc:
                err_res = ScreenAnalysisResult(error=str(exc))
                self.screen_analysis_ready.emit(err_res)

        threading.Thread(target=worker, daemon=True).start()

    def _on_screen_analysis_ready(self, res: ScreenAnalysisResult) -> None:
        self._scanning = False
        if res.error:
            self.toast.show_message(f"识屏分析失败：{res.error}", self._anchor_rect, 3200)
            return
        if not self.ds:
            return

        # Make sure overlay is visible when Ctrl+5 returns results
        if not self.ui_visible:
            self.toggle_all_ui()

        parts = []
        if res.detected_encounter:
            parts.append(f"🌟奇遇:{res.detected_encounter}")
        if res.inspected_champion:
            parts.append(f"锁定核心:{res.inspected_champion.display_name}")
        if res.detected_augments:
            parts.append("海克斯:" + "/".join(a.augment.name for a in res.detected_augments[:3]))
        if res.detected_items:
            parts.append("装备:" + "/".join(i.equip.name for i in res.detected_items[:3]))
        if res.detected_traits:
            parts.append("羁绊:" + "/".join(t.name for t in res.detected_traits[:3]))
        if res.detected_champions and not res.inspected_champion:
            parts.append("商店:" + "/".join(c.display_name for c in res.detected_champions[:3]))

        if res.recommended_comps:
            self.win_tl.show_recommendations(res.recommended_comps, " · ".join(parts[:2]))
            self._reposition_windows()

        if res.detected_augments or res.detected_items:
            # Show BOTH ARAMKit-style badges directly above each card AND detailed side panel!
            self.choice_badges.show_result(
                res,
                self._anchor_rect,
                opacity=float(self.settings.get("opacity", 0.94)),
            )
            anchor = self.win_tl.mapToGlobal(
                self.win_tl.comp_panel.geometry().topRight()
            )
            anchor.setX(anchor.x() + 10)
            self.win_choice.show_result(res, self.ds, anchor)
            self._assert_topmost()
        elif res.recommended_comps:
            self.toast.show_message(
                f"🎯 已识别 {' · '.join(parts[:2])} → 左侧已列出 {len(res.recommended_comps)} 套推荐阵容",
                self._anchor_rect,
                3000,
            )
        else:
            self.toast.show_message(
                "未识别到海克斯/神器/羁绊文字（请在对局选牌或主界面按 Ctrl+5）",
                self._anchor_rect,
                2600,
            )

    def _has_blocking_dialog_open(self) -> bool:
        """Pause background auto-choice OCR whenever any of our own info/search dialogs are open."""
        for dlg in (
            self._equip_dlg,
            self._tier_dlg,
            self._tier_board_dlg,
            self._emblem_dlg,
            self._settings_dlg,
            self._temp_dlg,
            self._sponsor_dlg,
            self._guide_dlg,
            self.win_choice,
        ):
            if dlg is not None and dlg.isVisible():
                return True
        return False

    def _mask_self_overlays(self, arr: np.ndarray, game_rect: QRect, dpr: float) -> None:
        """Paint our own overlay windows black on the captured frame so our UI text NEVER triggers OCR."""
        qh, qw = arr.shape[:2]
        for w in (self.win_tl, self.win_bl, self.win_br, self.pill_tl, self.win_choice):
            if w is None or not w.isVisible():
                continue
            g = w.frameGeometry()
            x0 = max(0, int((g.left() - game_rect.left()) * dpr) - 4)
            y0 = max(0, int((g.top() - game_rect.top()) * dpr) - 4)
            x1 = min(qw, int((g.right() - game_rect.left()) * dpr) + 4)
            y1 = min(qh, int((g.bottom() - game_rect.top()) * dpr) + 4)
            if x1 > x0 and y1 > y0:
                arr[y0:y1, x0:x1] = 0

    def open_tier_board_dialog(self, initial_tab: int = 0) -> None:
        if not self.ds:
            return
        if self._tier_board_dlg is not None and self._tier_board_dlg.isVisible():
            self._tier_board_dlg.tabs.setCurrentIndex(initial_tab)
            self._tier_board_dlg.raise_()
            self._tier_board_dlg.activateWindow()
            return
        dlg = TierBoardDialog(
            self.ds,
            self.all_comps,
            self.img_cache,
            live_stats=self.live_stats,
            anchor_rect=self._anchor_rect,
            initial_tab=initial_tab,
        )
        dlg.comp_selected.connect(self.select_comp)
        dlg.copy_code_requested.connect(self._copy_comp_code_by_id)
        self._tier_board_dlg = dlg
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()

    def _copy_comp_code_by_id(self, comp_id: str) -> None:
        if not self.ds:
            return
        comp = next((c for c in self.all_comps if c.comp_id == comp_id), None)
        if not comp:
            return
        apis = [m.champion_api for m in comp.members if m.champion_api in self.ds.champions]
        code = encode_team_planner_code(apis, self.ds)
        QApplication.clipboard().setText(code)
        self.toast.show_message(f"已复制「{comp.name}」官方小队码，进游戏 Ctrl+V 粘贴", self._anchor_rect, 2200)

    def _on_tl_scale_changed(self, scale: float) -> None:
        if scale <= 0.0:
            self.settings["tl_custom_scale"] = None
            self.storage.save_settings(self.settings)
            self.win_tl.apply_scale(self._compute_ui_scale())
            self.toast.show_message("左上角已恢复自动分辨率缩放", self._anchor_rect, 1500)
        else:
            clamped = max(0.68, min(1.45, round(float(scale), 2)))
            self.settings["tl_custom_scale"] = clamped
            self.storage.save_settings(self.settings)
            self.win_tl.apply_scale(clamped)
        self._reposition_windows()

    def _poll_choice_screen(self) -> None:
        """Fast & reliable auto-detector for Augment & Artifact/Radiant choice screens (720p..4K)."""
        if (
            not self.ui_visible
            or not self.settings.get("auto_detect_choices", True)
            or not self.ds
            or not self.rating_engine
            or self._scanning
            or self._auto_scanning
        ):
            return
        # Guard A: Pause auto-floating badges while any of our own popup dialogs are open!
        if self._has_blocking_dialog_open():
            if self.choice_badges.is_showing:
                self.choice_badges.hide_all()
            return
        # Only auto-scan when the game window is actually open (avoids OCRing desktop/browser!)
        game_rect = self._detect_game_rect()
        if game_rect is None:
            if self.choice_badges.is_showing:
                self.choice_badges.hide_all()
            return
        scr = self._screen_for_rect(game_rect)
        if scr is None:
            return

        # Full game-rect capture avoids all Qt6 High-DPI sub-rect offset quirks on 4K monitors!
        pm = scr.grabWindow(0, game_rect.left(), game_rect.top(), game_rect.width(), game_rect.height())
        if pm is None or pm.isNull():
            return
        qimg = pm.toImage().convertToFormat(pm.toImage().Format.Format_RGB888)
        qw, qh = qimg.width(), qimg.height()
        bpl = qimg.bytesPerLine()
        arr = np.frombuffer(qimg.constBits(), dtype=np.uint8).reshape((qh, bpl))[:, : qw * 3].reshape((qh, qw, 3)).copy()

        # Guard B: Black out our own overlay windows so our own text/icons can NEVER trigger OCR!
        dpr = float(scr.devicePixelRatio()) if scr else 1.0
        self._mask_self_overlays(arr, game_rect, dpr)

        # Ultra-fast <1ms frame-diff gate over Augment + Anvil bands: skip OCR completely if static!
        # When badges are already showing on a static Augment screen, throttle re-check to every 2.5s (saves CPU),
        # while still reacting within 500ms the instant the user clicks/rerolls (diff >= 1.0)!
        import time as _time
        now_ts = _time.monotonic()
        step_y = max(1, qh // 32)
        step_x = max(1, qw // 48)
        thumb = arr[int(qh * 0.30)::step_y, int(qw * 0.12):int(qw * 0.88):step_x, :].mean(axis=2)
        if self._last_strip_thumb is not None and self._last_strip_thumb.shape == thumb.shape:
            diff = float(np.abs(thumb - self._last_strip_thumb).mean())
            if diff < 1.8 and not self.choice_badges.is_showing:
                return
            if diff < 0.9 and self.choice_badges.is_showing and (now_ts - self._last_choice_ocr_ts) < 2.5:
                return
        self._last_strip_thumb = thumb
        self._last_choice_ocr_ts = now_ts

        self._auto_scanning = True
        ds = self.ds
        engine = self.rating_engine
        cur = self.current_comp

        def worker() -> None:
            try:
                res = self.ocr_analyzer.detect_choices_fast(arr, ds, engine, current_comp=cur)
                self.auto_choices_ready.emit(res)
            except Exception:
                self.auto_choices_ready.emit(ScreenAnalysisResult())

        threading.Thread(target=worker, daemon=True).start()

    def _on_auto_choices_ready(self, res: ScreenAnalysisResult) -> None:
        self._auto_scanning = False
        if not self.ui_visible or not self.settings.get("auto_detect_choices", True) or self._has_blocking_dialog_open():
            self.choice_badges.hide_all()
            return
        if res.detected_augments or res.detected_items:
            self.choice_badges.show_result(
                res,
                self._anchor_rect,
                opacity=float(self.settings.get("opacity", 0.94)),
            )
        else:
            if self.choice_badges.is_showing:
                self.choice_badges.hide_all()

    def open_settings_dialog(self) -> None:
        if not self.ds:
            return
        if self._settings_dlg is not None and self._settings_dlg.isVisible():
            self._settings_dlg.raise_()
            self._settings_dlg.activateWindow()
            return
        dlg = SettingsDialog(self.settings, self.ds)
        dlg.settings_saved.connect(self._on_settings_saved)
        dlg.refresh_data_requested.connect(lambda: self.load_data_async(force_refresh=True))
        dlg.open_batch_import_requested.connect(self.open_batch_import_dialog)
        dlg.reset_positions_requested.connect(self._reset_all_panel_positions)
        dlg.open_guide_requested.connect(lambda: self.open_quick_guide(first_launch=False))
        dlg.open_sponsor_requested.connect(lambda: self.open_sponsor_dialog(auto_triggered=False))
        dlg.quit_requested.connect(self.quit_app)
        self._settings_dlg = dlg
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()

    def _close_corner_panel(self, key: str, win, label: str) -> None:
        self.settings[key] = False
        self.storage.save_settings(self.settings)
        win.hide()
        self.toast.show_message(f"已关闭{label}，按 F2 或在「设置」中可重新打开", self._anchor_rect, 2200)

    def open_quick_guide(self, first_launch: bool = False) -> None:
        if self._guide_dlg is not None and self._guide_dlg.isVisible():
            self._guide_dlg.raise_()
            return
        dlg = QuickGuideDialog(first_launch=first_launch)
        def _on_done(dont_show: bool) -> None:
            if first_launch and dont_show:
                self.settings["guide_shown"] = True
                self.storage.save_settings(self.settings)
        dlg.dismissed.connect(_on_done)
        r = self._anchor_rect
        dlg.adjustSize()
        dlg.move(
            r.left() + max(20, (r.width() - dlg.width()) // 2),
            r.top() + max(20, (r.height() - dlg.height()) // 2),
        )
        self._guide_dlg = dlg
        dlg.show()

    def _on_usage_tick(self) -> None:
        sec = int(self.settings.get("total_usage_seconds") or 0) + 60
        self.settings["total_usage_seconds"] = sec
        last_prompt = int(self.settings.get("last_sponsor_prompt_sec") or 0)
        # Remind every 3 cumulative hours (10,800s), deferring cleanly if user is mid-Augment pick or has modal open
        if sec - last_prompt >= 10800 and not self.choice_badges.is_showing and not self._has_blocking_dialog_open():
            self.settings["last_sponsor_prompt_sec"] = sec
            self.storage.save_settings(self.settings)
            self.open_sponsor_dialog(auto_triggered=True, usage_hours=sec / 3600.0)
        elif sec % 300 == 0:
            self.storage.save_settings(self.settings)

    def open_sponsor_dialog(self, auto_triggered: bool = False, usage_hours: float = 0.0) -> None:
        if self._sponsor_dlg is not None and self._sponsor_dlg.isVisible():
            self._sponsor_dlg.raise_()
            return
        dlg = SponsorDialog(auto_triggered=auto_triggered, usage_hours=usage_hours)
        r = self._anchor_rect
        dlg.adjustSize()
        dlg.move(
            r.left() + max(20, (r.width() - dlg.width()) // 2),
            r.top() + max(20, (r.height() - dlg.height()) // 2),
        )
        self._sponsor_dlg = dlg
        dlg.show()

    def _on_settings_saved(self, new_settings: Dict[str, Any]) -> None:
        self.settings = new_settings
        self.storage.save_settings(new_settings)
        set_lang(str(new_settings.get("language", "auto")))
        self.win_tl.retranslate_ui()
        self.win_br.retranslate_ui()
        self.pill_tl.setText(t("expand_pill"))
        self._apply_opacity()
        self._apply_responsive_scale(force=True)
        self._refresh_all_views()
        if self.ui_visible:
            self.win_bl.setVisible(bool(self.settings.get("show_bottom_left", True)))
            self.win_br.setVisible(bool(self.settings.get("show_bottom_right", True)))
        if not self.settings.get("auto_detect_choices", True):
            self.choice_badges.hide_all()
        self._sync_anchor_rect()
        self.toast.show_message("Settings saved" if is_en() else "设置已保存", self._anchor_rect, 1500)

    def _compute_ui_scale(self) -> float:
        mode = str(self.settings.get("ui_scale_mode", "auto"))
        if mode != "auto":
            try:
                return max(0.70, min(1.30, float(mode)))
            except ValueError:
                pass
        # Responsive auto-scale across 720p (1280x720), 1080p (1920x1080), 2K (2560x1440), 4K
        w = max(800, self._anchor_rect.width())
        h = max(600, self._anchor_rect.height())
        ratio = min(w / 1920.0, h / 1080.0)
        if ratio <= 0.72:
            return 0.74
        if ratio <= 0.88:
            return 0.84
        if ratio <= 1.05:
            return 0.96
        if ratio <= 1.38:
            return 1.04
        return 1.12

    def _apply_responsive_scale(self, force: bool = False) -> None:
        s = self._compute_ui_scale()
        if not force and abs(s - self._current_scale) < 0.03:
            return
        self._current_scale = s
        tl_custom = self.settings.get("tl_custom_scale")
        tl_s = float(tl_custom) if isinstance(tl_custom, (int, float)) and 0.65 <= float(tl_custom) <= 1.50 else s
        self.win_tl.apply_scale(tl_s)
        self.win_bl.apply_scale(s)
        self.win_br.apply_scale(s)
        if self.ds and self.current_comp:
            self.win_bl.update_view(self.ds, self.current_comp, self._active_champion_apis(), live_stats=self.live_stats)
        self._reposition_windows()

    def _apply_opacity(self) -> None:
        op = float(self.settings.get("opacity", 0.94))
        for w in (self.win_tl, self.win_bl, self.win_br, self.win_choice, self.pill_tl):
            w.setWindowOpacity(op)

    def toggle_all_ui(self) -> None:
        self.ui_visible = not self.ui_visible
        if self.ui_visible:
            self.pill_tl.hide()
            self.win_tl.show()
            self.win_bl.setVisible(bool(self.settings.get("show_bottom_left", True)))
            self.win_br.setVisible(bool(self.settings.get("show_bottom_right", True)))
            self._reposition_windows()
            self.toast.show_message("已展开悬浮窗（点「隐藏」或按 Home/F1 收起）", self._anchor_rect, 1400)
        else:
            self.win_tl.hide()
            self.win_bl.hide()
            self.win_br.hide()
            self.win_choice.hide()
            self.choice_badges.hide_all()
            self.pill_tl.show()
            self._reposition_windows()
            self.toast.show_message("已全部隐藏，点击左上角「S19 展开」可随时恢复", self._anchor_rect, 1500)

    def toggle_bottom_panels(self) -> None:
        cur = bool(self.settings.get("show_bottom_left", True)) or bool(
            self.settings.get("show_bottom_right", True)
        )
        nxt = not cur
        self.settings["show_bottom_left"] = nxt
        self.settings["show_bottom_right"] = nxt
        self.storage.save_settings(self.settings)
        if self.ui_visible:
            self.win_bl.setVisible(nxt)
            self.win_br.setVisible(nxt)
        self.toast.show_message("完整四角模式" if nxt else "精简模式（仅保留左上栏）", self._anchor_rect, 1400)

    def _screen_for_rect(self, rect: QRect):
        return self.app.screenAt(rect.center()) or self.app.primaryScreen()

    def _primary_screen_rect(self) -> QRect:
        scr = self.app.primaryScreen()
        return scr.availableGeometry() if scr else QRect(0, 0, 1920, 1080)

    def _detect_game_rect(self) -> Optional[QRect]:
        if win32gui is None or not self.settings.get("follow_game_window", True):
            return None
        try:
            hwnd = 0
            for cls, title in GAME_CANDIDATES:
                h = win32gui.FindWindow(cls, title)
                if h and win32gui.IsWindowVisible(h):
                    c_rect = win32gui.GetClientRect(h)
                    if (c_rect[2] - c_rect[0]) >= 800 and (c_rect[3] - c_rect[1]) >= 600:
                        hwnd = h
                        break
            if not hwnd:
                return None
            c_rect = win32gui.GetClientRect(hwnd)
            p0 = win32gui.ClientToScreen(hwnd, (c_rect[0], c_rect[1]))
            p1 = win32gui.ClientToScreen(hwnd, (c_rect[2], c_rect[3]))
            w, h = p1[0] - p0[0], p1[1] - p0[1]
            if w >= 800 and h >= 600:
                cx, cy = p0[0] + w // 2, p0[1] + h // 2
                # Match the monitor containing the game window so secondary monitors use their own DPR!
                scr = self.app.primaryScreen()
                for cand_scr in self.app.screens():
                    sg = cand_scr.geometry()
                    cdpr = float(cand_scr.devicePixelRatio() or 1.0)
                    if (
                        sg.left() * cdpr <= cx <= (sg.right() + 1) * cdpr
                        and sg.top() * cdpr <= cy <= (sg.bottom() + 1) * cdpr
                    ):
                        scr = cand_scr
                        break
                dpr = float(scr.devicePixelRatio() or 1.0) if scr else 1.0
                return QRect(int(p0[0] / dpr), int(p0[1] / dpr), int(w / dpr), int(h / dpr))
        except Exception:
            pass
        return None

    def _assert_topmost(self) -> None:
        """Apply WS_EX_NOACTIVATE | WS_EX_TOPMOST and keep overlay above Fullscreen/Borderless clients."""
        if win32gui is None or win32con is None:
            return
        flags = (
            win32con.SWP_NOMOVE
            | win32con.SWP_NOSIZE
            | win32con.SWP_NOACTIVATE
            | win32con.SWP_SHOWWINDOW
        )
        for w in (self.win_tl, self.win_bl, self.win_br, self.win_choice, self.pill_tl):
            if w.isVisible():
                try:
                    hwnd = int(w.winId())
                    # Never re-lock WS_EX_NOACTIVATE on TopLeft while user is actively typing in search!
                    if w is self.win_tl and self.win_tl.search_input.hasFocus():
                        win32gui.SetWindowPos(hwnd, win32con.HWND_TOPMOST, 0, 0, 0, 0, flags)
                        continue
                    if hwnd not in self._noactivate_applied:
                        ex = win32gui.GetWindowLong(hwnd, win32con.GWL_EXSTYLE)
                        new_ex = ex | win32con.WS_EX_TOPMOST | win32con.WS_EX_NOACTIVATE | win32con.WS_EX_TOOLWINDOW
                        if new_ex != ex:
                            win32gui.SetWindowLong(hwnd, win32con.GWL_EXSTYLE, new_ex)
                        self._noactivate_applied.add(hwnd)
                    win32gui.SetWindowPos(hwnd, win32con.HWND_TOPMOST, 0, 0, 0, 0, flags)
                except Exception:
                    pass

    def _sync_anchor_rect(self) -> None:
        target = self._detect_game_rect() or self._primary_screen_rect()
        if target != self._anchor_rect:
            self._anchor_rect = target
            self._apply_responsive_scale(force=False)
            self._reposition_windows()
        self._assert_topmost()

    def _on_panel_dragged(self, key: str, pos, win) -> None:
        r = self._anchor_rect
        max_x = max(1, r.width() - win.width())
        max_y = max(1, r.height() - win.height())
        cx = max(r.left(), min(r.right() - win.width(), pos.x()))
        cy = max(r.top(), min(r.bottom() - win.height(), pos.y()))
        win.move(cx, cy)
        rx = round((cx - r.left()) / max_x, 4)
        ry = round((cy - r.top()) / max_y, 4)
        self.settings[key] = [rx, ry]
        self.storage.save_settings(self.settings)

    def _reset_panel_pos(self, key: str, label: str) -> None:
        if self.settings.get(key) is not None:
            self.settings[key] = None
            self.storage.save_settings(self.settings)
            self._reposition_windows()
            self.toast.show_message(f"{label}已恢复默认角落位置", self._anchor_rect, 1500)

    def _reset_all_panel_positions(self) -> None:
        self.settings["bl_custom_pos"] = None
        self.settings["br_custom_pos"] = None
        self.storage.save_settings(self.settings)
        self._reposition_windows()
        self.toast.show_message("左下装备栏与右下站位图已恢复默认角落", self._anchor_rect, 1600)

    def _reposition_windows(self) -> None:
        r = self._anchor_rect
        pad = 6
        self.win_tl.adjustSize()
        self.win_bl.adjustSize()
        self.win_br.adjustSize()
        self.pill_tl.adjustSize()

        # Always trust post-layout sizeHint so BottomLeft grows accurately on startup AND shrinks cleanly when folded!
        bl_hint = self.win_bl.sizeHint()
        bl_w = bl_hint.width() if bl_hint.width() > 20 else self.win_bl.width()
        bl_h = bl_hint.height() if bl_hint.height() > 20 else self.win_bl.height()
        if bl_w != self.win_bl.width() or bl_h != self.win_bl.height():
            self.win_bl.resize(bl_w, bl_h)

        br_hint = self.win_br.sizeHint()
        br_w = br_hint.width() if br_hint.width() > 20 else self.win_br.width()
        br_h = br_hint.height() if br_hint.height() > 20 else self.win_br.height()
        if br_w != self.win_br.width() or br_h != self.win_br.height():
            self.win_br.resize(br_w, br_h)

        self.win_tl.move(r.left() + pad, r.top() + pad)
        self.pill_tl.move(r.left() + pad, r.top() + pad)

        bl_bottom_margin = 42  # Clean bottom clearance above edge/taskbar so items + recommended augs are 100% visible!
        bl_pos = self.settings.get("bl_custom_pos")
        if isinstance(bl_pos, list) and len(bl_pos) == 2:
            rx, ry = float(bl_pos[0]), float(bl_pos[1])
            bx = r.left() + int(rx * max(1, r.width() - bl_w))
            by = r.top() + int(ry * max(1, r.height() - bl_h))
            bx = max(r.left() + pad, min(r.right() - bl_w - pad, bx))
            by = max(r.top() + pad, min(r.bottom() - bl_h - 14, by))
            self.win_bl.move(bx, by)
        else:
            by_default = max(r.top() + pad, r.bottom() - bl_h - bl_bottom_margin)
            self.win_bl.move(r.left() + pad, by_default)

        # Bottom-right board stays cleanly anchored in the bottom-right corner (no drag clutter)
        self.win_br.move(
            r.right() - br_w - pad,
            max(r.top() + pad, r.bottom() - br_h - pad),
        )
        self._assert_topmost()

    def quit_app(self) -> None:
        for tmr in (self._choice_watch_timer, self._track_timer, self._usage_timer, self._auto_refresh_timer):
            try:
                tmr.stop()
            except Exception:
                pass
        try:
            self.storage.save_settings(self.settings)
        except Exception:
            pass
        self.choice_badges.hide_all()
        for w in (
            self._temp_dlg, self._emblem_dlg, self._equip_dlg, self._tier_dlg,
            self._tier_board_dlg, self._settings_dlg, self._sponsor_dlg, self._guide_dlg,
            self.win_choice, self.win_tl, self.win_bl, self.win_br, self.pill_tl, self.toast,
        ):
            if w is not None:
                try:
                    w.close()
                except Exception:
                    pass
        try:
            self.img_cache.shutdown()
        except Exception:
            pass
        self.hotkeys.stop()
        self.tray.hide()
        self.app.quit()
