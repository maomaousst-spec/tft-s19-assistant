# 云顶之弈 S19 绿色信息助手

[English](./README.md) | [下载安装包 (.exe)](https://github.com/maomaousst-spec/tft-s19-assistant/releases/latest) | [更新日志](./CHANGELOG.md)

一款开源免费的《云顶之弈》S19 桌面悬浮攻略窗，不用切屏、支持全屏置顶，帮你在对局里更快选对海克斯、装备和过渡阵容。

对局弹出海克斯时，会在 0.3-0.6 秒内自动在卡片上方贴出**纯 PC 端游世界冠军分阶段评级（2-1 / 3-2 / 4-2，TFTAcademy 端游榜）**、首选推荐与条件避坑预警（不掺金铲铲数据，遵循拳头 PC 端游规范不展示海克斯胜率）；弹出神器/光明/纹章锻造器时，自动贴出 **PC 大师+ 实时前四率、吃鸡率、均排与真实 Delta 适配英雄**，不用按快捷键也不挡点选；左下和右下同步显示装备（含神器与光明）、纹章/光明实时排名、95 九羁绊解锁阵和 8 级过渡阵，点一下即可复制对应阶段的官方小队码。

软件仅使用本地离线识屏（RapidOCR）和普通 Windows 置顶窗口：不读内存，不注 DLL，不装驱动，不自动拿牌或模拟按键。国内直连无需梯子和 Riot API Key，支持中英文切换。

<p align="center">
  <img src="./docs/images/topleft_compact.png" width="49%" alt="左上主栏与PC4万局胜率大盘" />
  <img src="./docs/images/core_items_art_rad.png" width="49%" alt="核心装备与神器光明推荐" />
</p>

## 主要功能

- 海克斯与锻造器自动贴标：选海克斯时约 0.3-0.6 秒自动识别当前阶段（`2-1 / 3-2 / 4-2`），在卡片上方贴出纯 PC 端游世界冠军分阶段评级、首选推荐与避坑预警（点击穿透，不挡选牌）；开底部神器 / 光明 / 纹章锻造器时，直接展示 PC 大师+ 实时前四率、吃鸡率、均排与真实 Delta 适配英雄。
- 装备、神器、光明与纹章排名：左下角显示选秀抢装顺序、不可替换必备装（标 `必`）、可替换装，以及每个主 C/主坦推荐的神器（`神`）和光明装备（`光`）；左上「评级」与左下「搜装备」均内置成装、纹章、神器、光明装备的高分段实时排名。
- 九五解锁阵与分阶段复制码：右下 4x7 站位支持 `最终 / 解锁95 / 8级 / 前期` 切换并标注 S19 衍生物位置。遇到史密奇等九五解锁阵容时自动给出 9 羁绊解锁阵和 8 级过渡阵，点站位栏右上 `复制码` 即可复制当前阶段的官方小队码。
- 全阵容一图流与海克斯大榜：点左上底栏「阵容/海克斯大榜」打开 3/4 屏去重总榜，顶部自带每日热补速报横幅，一页看清实时滚动热门榜、开玩前置条件、简明运营教学、冷门黑马/专属与全海克斯排行，支持每小时自动静默同步数据与每日攻略热更（无需重装）。
- 不挡界面、可拖动可缩放：点左上 `S19 ▲` 可单独收起左侧菜单不挡羁绊栏，左上底栏支持 `− / +` 或拖右下角 `◢` 自由缩放；左下和右下栏可按住标题栏自由拖动（双击回角落）；自动适配 720p / 1080p / 2K / 4K。

<p align="center">
  <img src="./docs/images/unlock95_board.png" width="60%" alt="九五9羁绊解锁阵" />
</p>

## 下载使用

前往 [GitHub Releases](https://github.com/maomaousst-spec/tft-s19-assistant/releases/latest) 下载：

- `TFT-S19-Assistant-Setup-v1.2.0.exe`：一键安装版，自动建桌面快捷方式。
- `TFT-S19-Assistant-Portable-v1.2.0-win64.zip`：免安装便携版，解压后运行 `TFT_S19_Assistant.exe`。

程序启动时会请求管理员权限（UAC），用于让只读悬浮窗在游戏全屏模式下保持置顶。

## 快捷键

使用 Windows 原生 `RegisterHotKey` 注册，无底层键盘钩子：

| 快捷键 | 作用 |
| :--- | :--- |
| `Ctrl+5` 或 `F3` | 全屏识屏（识别羁绊、商店、海克斯/神器）并在左侧推荐阵容 |
| `F4` | 复制当前阵容官方小队码（进游戏小队规划器按 `Ctrl+V` 粘贴） |
| `Home` 或 `F1` | 隐藏或恢复全部悬浮窗 |
| `F2` | 开关底部装备栏和站位图 |
| `Alt+↑` / `Alt+↓` | 切换上/下一套阵容 |

> 提示：可在「设置」里勾选「切换阵容时自动复制官方小队码」，切阵容后直接回游戏 `Ctrl+V`。

## 源码运行

需要 Windows 10/11 与 Python 3.10+：

```powershell
git clone https://github.com/maomaousst-spec/tft-s19-assistant.git
cd tft-s19-assistant
pip install -r requirements.txt
python main.py
```

全屏模式请用 `run_admin.bat` 启动。

## 反馈与协议

遇到问题或有建议请发邮件到 `maomaousst@gmail.com` 或提交 [GitHub Issue](https://github.com/maomaousst-spec/tft-s19-assistant/issues)。

基于 [MIT License](./LICENSE) 开源，与 Riot Games、腾讯游戏无关。
