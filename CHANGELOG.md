# Changelog / 更新日志

## v1.2.5 (2026-12-18)

- **V19.2 大版本全量实测数据与梯队热更（100% 纯 PC 端游，基于 12-17 MaomiTFT 19.2 高分段 6.5 万面板 + MetaTFT PC 大师+ 19.2 装备/神器/纹章 + TFTAcademy 19.2 端游分阶段海克斯）**：
  - **梯队大洗牌同步**：将 19.2 实测并列全服第 1 的 **`非主流·奇亚娜&伊芙琳`**（`4.12 / 前四 57.5%`，暴涨 `-0.15`）升至 **SS 级** 与 **`6护卫·贾克斯&萨勒芬妮`**（`4.12 / 吃鸡 22.2%`）并肩领跑；拆分并提拔 19.2 两大新晋黑马 **`编舞铁男·莫德凯撒&奈德丽`**（`4.22 / 前四 55.4%`）与 **`4国风95·霞&李青`**（`4.32 / 吃鸡 18.2%`，暴涨 `-0.17`）进入热门榜 **S 级**；同步适配 19.2 改名簇 **`非主流·兔兔牛牛(阿萝拉&巴德)`**（`4.31`，标注巴德优先带虚空杖+鬼书）与 **`主宰·薇恩&格雷福斯`**（`4.33 / 出场 11.2%` 全服第 1）。
  - **19.2 暴跌与内卷降级预警**：精准降级并预警 19.2 实测大幅下滑的 **`高能流行·萨勒芬妮&提莫`**（`4.78 / +0.31`）、旧版不带豹女的 **`7五杀铁男`**（`4.73 / +0.32`）、高内卷 8 级难锁血的 **`安可猫咪金克丝`**（`4.72 / +0.12`）、锤石削弱的 **`古典乐·烬&弗拉基米尔`**（`4.55 / +0.17`）与 **`迅击鼓手·泽丽&蔚`**（`4.69 / +0.15`），并在 **`爵士天使`**（`4.36`）新增「切记别玩 5 迅天使」红字提示。
  - **刷新 19.2 `pc_meta_snapshot.json`**：同步 MetaTFT 19.2 装备大变动（`枯萎珠宝 3.53→4.26`、`古典乐纹章 4.09→4.46`、`高能流行纹章 3.34`、`经纪人纹章 3.43`、`密银黎明 3.77`、`光明蓝霸符 3.83`）与 TFTAcademy 19.2 海克斯改动（`稀有珍藏 B→A`、`冲进舞池 3-2/4-2→A`、`便携锻炉 2-1 S→A`）。

## v1.2.4 (2026-12-16)

- **深度巡检修复 8 项端游数据偏差、识屏 OCR 与运行时 Bug**：
  - **消除 7 费/解锁弈子对 PC 装备持装推荐的幸存者偏差**：在 `data/pc_meta.py` 接入 MetaTFT PC 大师+ 英雄基准均排，对全部神器/光明/纹章/成装的最佳持装英雄改按 **经验贝叶斯真实 Delta（`持装均排 − 英雄基准均排`）+ 主流样本量 + 7 费幸存者惩罚** 排序并保存 `delta`（如 `恶火小斧` 回归 `格雷福斯 Δ-0.54`、`密银黎明` 回归 `赛娜 Δ-0.89`、`鱼骨头` 回归 `烬 Δ-0.49`、`光明蓝霸符` 回归 `阿狸 Δ-0.66 / 赛娜 Δ-0.98`、`舞者纹章` 回归 `弗拉基米尔 Δ-1.56 / 烬 Δ-1.54`，不再被 7 费 `洛 / 史密奇 / 娑娜` 霸榜）；左下角推荐神器与 `Ctrl+5` 神器推荐同步过滤负收益搭配并在悬停提示展示 `Δ`。
  - **新增对局阶段自动识别（`2-1 / 3-2 / 4-2`）与同中文名变体精准区分**：自动识屏与 `Ctrl+5` 现会自动读取顶部阶段栏，按当前阶段给出精确的 PC 端游分阶段评级（例如 `盲盒` 与 `潘朵拉的装备` 在 `2-1` 自动判 `S`、在 `4-2` 自动判 `B`；`电火花 / 部分飞升 / 双子守护神 / D个痛快！` 在 `4-2` 自动判 `S`），同时修复此前同名变体（`DA_BlindBoxPlusPlus`）覆盖基础版 `DA_BlindBox` 的映射 Bug。
  - **修复纹章锻造器（Emblem Anvil）识屏失效**：将全部 S19 纹章纳入 `ScreenOCRAnalyzer` 特殊装备识别表，游戏内打开纹章锻造器 4 选 1 现可自动弹出 PC 大师+ 评级与适配英雄。
  - **修复英文混合海克斯 OCR 误匹配**：修复 `Drop 11 / Drop ll / Drop 2` 无法识别或误匹配为 `Drop` 而非 `Drop II` 的正则清洗 Bug。
  - **优化 `F3 / Ctrl+5` 偏科海克斯与转职推荐逻辑**：`冲进舞池` 不再因含「物理」二字而误推后排射手/天使，改为仅推 6 护卫 / 舞者等前排近战主 C 体系；`男爵幻域 / Drop / 飞升` 精准倾向硬前排持久战体系；`非主流之冕` 等纹章海克斯放宽至 `>=2` 同羁绊热门核心（正确推荐 `非主流·阿萝拉&梅尔`）。
  - **清理阵容推荐符文低评级杂项**：替换 `爵士天使` 中的 PC `B` 级 `五杀乐队之环` 为 PC `S` 级 `大百宝袋`，并在自动补齐推荐符文时跳过 PC `B` 级常规纹章。
  - **运行时性能优化与热更同步**：静态海克斯思考界面自动节流 RapidOCR 轮询至 2.5 秒（点击/刷新后仍 500ms 秒隐藏，显著降低挂机 CPU 占用）；后台每小时静默热更现同步刷新已打开的榜单弹窗，版本号升至 `1.2.4`。
  - **对齐纯 PC 端游宣传与文档口径**：全面清理 `README_CN.md`、`README.md`、`data/comp_guides.py` 与 `meta_live_guides.json` 中所有残留的旧版金铲铲海克斯胜率表述与旧截图引用（移除含旧海克斯前四/吃鸡数字的 `auto_augment_badges.png` 展示，修正 `大剑溢流(PC A级)`、`战时补给：女神之泪(PC S级)`、`夜空正被点亮(PC A级)`、`他是电 他是光(PC A级)` 等描述），明确区分「海克斯 = PC 端游世界冠军分阶段评级（2-1/3-2/4-2）+ 避坑预警」与「神器/光明/纹章锻造器 & 4 万局阵容 = PC 大师+ 实时前四/吃鸡/均排/Delta」。
  - **修复 7 费「洛」极小样本幸存子集劫持「安可猫咪金克丝」导致前四虚高至 89.8% 的 Bug**：此前 `7离子火花` 覆写规则未排除 `悠米/卢锡安`，误抢了主流 `金克丝+悠米` 簇，导致 `安可猫咪金克丝` 落入仅占 `0.2%`（663 场）的 7 费 `洛` 幸存子集并被提拔进热门榜显示 `均排 2.50 / 前四 89.8%`。现已在 `data/live_stats.py` 新增系统级防护（自动剔除 `<0.5%` 出场且含 7 费幸存锚点的极小虚高子集，并禁止常规覆写劫持 `<1.0%` 7 费子集及强提热门榜），同步在 `meta_live_guides.json` 精准拆分 `7离子火花·金克丝&格温`（`4.45 / 前四 49.8%`）与 `安可猫咪金克丝·爵士95`（`4.59 / 前四 48.5%`）。
  - **全量巡检顺手修复 3 项同类细节**：① `F3 / Ctrl+5` 刷到 `五杀乐队之冕/纹章`、`K/DA之冕/纹章`、`探索者的护臂/飞升护符` 时现可正确解锁并置顶对应的条件上限阵（`7五杀铁男` / `15星K/DA` / `战神狗头`）；② `classify_comp_bucket` 对 `>=5%` 高出场主流常青阵（如 `编舞师·阿狸&拉露恩` 8.1% 出场）放宽热门榜均排阈值至 `4.62`，防止 2.4 万场热门体系因均排浮动 `0.01` 掉入冷门榜；③ 清理 `meta_live_guides.json` 攻略文案里与卡片实时大盘数字打架的写死旧小数（如 `7离子火花`、`海之歌艾希`、`非主流阿萝拉`、`舞者佛耶戈` 等），确保文案与实时统计零矛盾。

## v1.2.3 (2026-12-16)

- **彻底移除全部金铲铲之战（JCC）数据源，全面切换为 100% 纯 PC 云顶之弈端游数据架构**：
  - 删除 `data/live_stats.py` 中的 `MAOMI_JCC`（金铲铲 19.1a）接口与缓存，新增自动缓存版本校验（`cache_schema=2 / pc_only=True`），老缓存将在启动时自动淘汰并升级为纯 PC 端游数据。
  - 新增纯 PC 端游数据管线 `data/pc_meta.py` 与本地/CDN 同步快照 `pc_meta_snapshot.json`（国内直连 jsDelivr 零代理可用）：
    - **海克斯评级**：全面接入世界冠军 **TFTAcademy（Dishsoap & Frodan）PC 端游 S19 分阶段评级**（按 `2-1 / 3-2 / 4-2` 精确分阶段，覆盖 352 个官方 `apiName`，彻底解决此前金铲铲 19.1a 慢节奏导致的 `高塔(S→B)`、`冲进舞池(S→B)`、`金蛋(S→C)`、`Drop/男爵幻域(S→A)` 虚高，以及端游 S 级神卡 `非主流之冕 / 贸易中心 / 羁绊树 / 盲盒` 被金铲铲误标为 C/D 的跨端错乱问题）。
    - **神器 / 光明 / 纹章 / 成装统计与最佳持装英雄**：全面切换为 **MetaTFT PC 端游大师+ 2 日滚动实时统计**（57 万+ PC 大师+对局面板，100% 覆盖全部 32 件神器、36 件光明装备、全部纹章与成装）+ **MetaTFT PC 186 万局装备-弈子胜率统计**（按经验贝叶斯均排选出最真实的主流 PC 持装核心，如 `枯萎宝珠→萨勒芬妮/梅尔`、`视界专注→阿利斯塔`、`金币收集者→奇亚娜/艾希/烬`）。
    - **阵容大盘与出装必要性**：继续保持 **MaomiTFT PC 40,000 局端游实时大盘**（`S19 · 19.1C` 纯端游数据）。
  - 在「全海克斯排行大榜」新增 **`全阶段 / 2-1 / 3-2 / 4-2` 端游分阶段筛选按钮**，并在大榜、Ctrl+5 识屏卡片与悬浮评级牌上统一展示 `PC端游分阶段评级` 及偏科/延迟/前排条件预警（如 `冲进舞池` 限前排主 C、`Drop / 男爵幻域 / 飞升` 需硬前排拖满 8–12 秒、`金蛋` 仅高血顺风局敢拿等）。
  - 清理 `meta_live_guides.json` 与 `data/comp_guides.py` 中残留的少量金铲铲统计文案，确保全仓零金铲铲数据混入。

## v1.2.2 (2026-12-15)

- **12-15 实时大数据同步 & V19.2（12-16 07:00 上线）前瞻校准**：
  - 正式将 **`安可猫咪金克丝·爵士95`**（原冷门榜 `离子火花·金克丝&悠米`）提拔回归 **热门榜**，并补齐 MetaTFT 18.7 万场实测最优出装与 9 级零换牌解锁史密奇攻略（8 人口 `金克丝+悠米+卢锡安+希瓦娜+加里奥+安妮+布隆+梅尔` 已自带 9 非唯一羁绊，实测 8 级均排 `5.84` → 9 级原盘解锁史密奇开 3 爵士直飙 **`3.74`**；金克丝 `羊刀+无尽+轻语`、悠米纯爆发 `青龙刀+法爆+强袭者`、梅尔 `虚空杖+鬼书+青龙刀` 避免重伤冲突、希瓦娜 `板甲+振奋+狂徒`、史密奇 `饮血+血手+泰坦`），同步标注 19.2 版本 `悠米 / 金克丝 / 2音乐制作人 / 爵士乐 / 法师 / 离子火花` 全线加强要点。
  - 将今日 MetaTFT 大师+单日涨幅第一的 **`7离子火花·金克丝&格温`**（单日均排飙升 `-0.20` 至 `4.23`、前四 `54.3%` / 吃鸡 `17.1%`，19.2 金克丝与离子粉丝浪潮无视 50% 魔抗再迎双加强）升至 **热门榜 S 级**；同步补齐近期升至 `4.43` 的 **`舞者·佛耶戈&贝蕾亚`** 专属攻略与 `冲进舞池` 推荐，并上调升至 `4.37` 的 **`海之歌·艾希&璐璐`** 权重与 19.2 双增强的 **`非主流·阿萝拉&梅尔`** 权重。
  - 刷新 12-15 最新 `pro_boards_snapshot.json`（TFTAcademy 54 套职业站位 + MetaTFT 48 簇实时万场热力图与阶段过渡阵）。
  - 清理 12-15 实时大盘跌入 C 级的推荐海克斯（将 `大剑溢流 C 4.79` 与 `战时补给：女神之泪 C 4.75` 替换为高分段 S/A 实测符文 `更要命的战刃 S 4.00`、`浓缩咖啡 A 4.28`、`冲进舞池 S 3.86` 等）。
  - 在 `data/comp_guides.py`、`ui/top_left.py` 与 `ui/tier_board.py` 新增云顶中文常用昵称搜索映射（`猫咪→悠米`、`龙女→希瓦娜`、`牛头→阿利斯塔`、`狗头→内瑟斯`、`武器→贾克斯`、`琴女→娑娜`、`寡妇→伊芙琳`、`男枪→格雷福斯`、`兔兔→阿萝拉`、`VN→薇恩` 等），搜索 `猫咪`、`安可猫咪金克丝` 或连写昵称均可直达对应阵容。

## v1.2.1 (2026-12-13)

- **强延时 / 高门槛海克斯「幸存者偏差」自动校准与预警（金蛋 / 武者之心 / 后期专家 / 棱彩巡演等）**：
  - 针对 `金蛋`（4-2 强延时 0 战力，低血/弱场面都会 D 掉导致大盘均排虚高至 `3.3~3.6`）、`武者之心，灭而后生`、`后期专家`、`不侦察，不变阵`、`棱彩巡演` 等典型幸存者/选择偏差海克斯，在 `data/analyzer.py` 限制虚高评级上限并降低无脑首选权重，同时在悬浮海克斯评级牌与评级榜以橙色醒目提示 **「⚠️【幸存者偏差·看血量】」**，防止残血/弱战力盲拿速八。
  - 顺手修复 `data/live_stats.py` 在上游切新窗口小样本（`<200` 场未定级 `rated:false`）时盲信默认占位 `B` 级导致 `他是电 他是光 (均排 2.57)` 等强海克斯被标成 `B` 的问题，改为平滑贝叶斯收缩（`K=45`）自动定级。
- **修复「解锁95」S19 非单人羁绊判定 Bug（`R&B` 与 `心之钢` 计入非单人羁绊）**：
  - 修复此前将 `1 R&B [1,2]` 与 `1 心之钢 [1,3,5,7]` 误排为单人羁绊的规则 Bug，现严格按 S19 真实机制只排除单人专属羁绊（`UniqueTrait`）。
  - 所有主流 95 阵容解锁史密奇现极度精简，并按 9 级商店刷新概率优先推荐 3/4 费易搜卡 + 标注任意同羁绊平替：`古典乐·烬` 与 `战神狗头` 保留 8 人 + 仅补 1 张【赛娜】（或任意音乐制作人）；`爵士天使` 保留 8 人 + 仅补 1 张【奎桑提】（或任意心之钢，不再让 9 级硬搜 1 费凯隐）；`离子火花·金克丝&悠米` 原 8 人即 9 羁绊，9 级任意补 1 张卡即可解锁！
- **新增「承诺之护·三冰甲牛头阿萝拉」特殊玩法 & 强化装备海克斯天配识别**：
  - 经 MetaTFT 大师+万场实测核验（三冰甲 `圣盾使的誓约×3` 均排 `3.69` / 前四 `67.6%`，碾压双冰甲+板甲 `4.64`；神器 `视界专注 + 双冰甲` 更达 `3.56 / 23.6%吃鸡`），在 `冷门/专属` 新增专属特殊玩法 **`承诺之护·三冰甲牛头阿萝拉 [需专属]`**（主坦阿利斯塔直接给三冰甲毕业），并同步将常规 **`非主流·阿萝拉&梅尔`** 的牛头出装升级为 `双冰甲 + 振奋`（均排 `4.04`）。
  - 在 `F3` / `Ctrl+5` 推荐算法中新增「强化成装类海克斯反查」（如 `承诺之护` → `圣盾使的誓约`、`炽天使之拥` → `大天使之杖`），刷到 `承诺之护` 时自动把 `承诺之护·双冰甲牛头阿萝拉`、`非主流·阿萝拉&梅尔`、`冰甲俄洛伊·莎弥拉` 顶至最前排，不再误当普通法系符文乱推。
- **大幅重构 `F3` / `Ctrl+5` 阵容推荐算法（修复 `金鳞精萃` / `闪若金鳞` 与弱势冷门阵乱推）**：
  - 修复仅靠 6 个写死符文槽精确匹配导致 `SS 金鳞精萃`（投机者之刃 + 大亨之铠）、`闪若金鳞+` 等 330+ 强化符文返回 0 匹配或只推琴女/心之钢/真伤赛娜的严重缺陷。
  - 新增「神器类海克斯实时天配引擎」：自动解析 `金鳞精萃 / 闪若金鳞 / 金霖龙` 等发放的神器（如 `投机者之刃`、`大亨之铠`、`金币收集者`）并实时反查大师+顶级佩戴者，自动将 `SS 爵士天使（凯尔投机者+约里克大亨）`、`S 主宰薇恩`、`S 离子火花金克丝` 等真正天胡阵顶上第一排。
  - 新增全 344 个海克斯语义匹配（D 牌赌狗 / 经济运营 / 物理 / 法系 / 羁绊转职），并按所刷海克斯实时段位胜率加权（SS `1.45×`、C/D 陷阱仅 `0.15×`），彻底杜绝 3 选 1 里混入弱海克斯带偏推荐；全面收紧冷门/未解锁转职与陷阱阵惩罚，确保 `F3` 优先推荐真正能吃分的热门强阵。
- **12-13 14:00 实时榜单手动同步 & 全部战术强化/转职/神器变阵彻底分流**：
  - 全面分离「常规不绑定专属阵（热门榜）」与「需特定强化/转职/神器才改主 C 或出装的变阵（冷门/专属）」：
    - `6护卫·贾克斯&萨勒芬妮`（不给凯南装） ⇄ `凯南强化专属·6护卫他是电他是光`（仅 2-1 刷到专属才主养凯南）
    - `爵士天使·凯尔&梅尔`（无需五杀转） ⇄ `7五杀铁男·凯尔&莫德凯撒 [需五杀转]`（有五杀转职再冲）
    - `古典乐·烬&弗拉基米尔`（常规不给狗头装） ⇄ `战神狗头·古典神器内瑟斯 [需神器/大天使]`（探索者护臂/飞升护符/大天使主养 3★ 狗头）
    - `离子火花·金克丝&格温`（常规早 3 装即可玩） ⇄ `离子火花专属·夜空/棱彩巡演 [需专属]`（仅刷到「夜空正被点亮」或「棱彩巡演」时触发，`Ctrl+5` 自动门控）
    - `花式射手·德莱文&卡莎`（清理误写俄洛伊攻略，回归常规德莱文/卡莎/布隆） ⇄ `冰甲俄洛伊·莎弥拉 [19.1c黑马]`
    - `非主流·奇亚娜&伊芙琳`（纯 4/5 非主流） ⇄ `15星K/DA·伊芙琳 [KDA转上限]`
  - 修正 `merge_and_deduplicate_comps` 排序让全部热门榜永远排在冷门/专属之前，启动默认选中热门榜第 1 `6护卫·贾克斯&萨勒芬妮`。
  - 刷新 MaomiTFT 40,000 场实时高分段数据（`非主流·奇亚娜&伊芙琳` 飙升至 `4.24 / 55.2%前四`、`花式射手·德莱文&卡莎` 重回热门 `4.50 / 15.6%吃鸡`、`凯南专属` 升至 `3.18 / 32.7%吃鸡`），合并大盘新浮现的 `5非主流男枪·格雷福斯&阿萝拉` 并补齐 `安可·悠米&阿狸` 开局条件。
- **全量装备、神器/光明装与强化符文核验（第 3 轮收官）**：
  - 彻底清理推荐海克斯中的 C/D 级陷阱与羁绊串台：修复 `enrich_comp_augments` 对羁绊纹章豁免胜率过滤导致 `海之歌·塔莉垭`、`舞者·佛耶戈`、`国风·霞`、`K/DA妮蔻` 等阵被塞入 5.1~6.3 均排 D 级陷阱纹章的 Bug；移除 `主宰·薇恩&格雷福斯` 误配的迅击专属 `千刀万剐`，并将全部热门/核心冷门阵的 6 个推荐符文统一校准为高分段实测 S/A/B+ 符文（零 D 级陷阱、零错羁绊串台）。
  - 修复 5 处真实出装与替补装冲突：`非主流·阿萝拉&梅尔` 的 `梅尔` 与 `天才·玛尔扎哈&拉露恩` 的 `拉露恩` 此前同戴 `莫雷洛秘典 + 红霸符`（重伤灼烧不叠加），均调整为 `虚空之杖 + 朔极之矛 + 莫雷洛秘典`；移除 `古典乐·烬` 史密奇、`天才` 阿木木、`海之歌·塔莉垭` 悠米核心位里的不可合成纹章；移除 `6护卫贾克斯` 内瑟斯替补装里与攻略相悖的 `石像鬼石板甲`（实测均排落后 0.50），改为 `坚定之心 / 圣盾使的誓约 / 大天使之杖`。
  - 修复左下角神器推荐定位误判与小样本噪声：`贾克斯` 不再因首件青龙刀被当成法系回蓝英雄推荐 `黎明核心/魔蕴`（改推 `死亡蔑视/巨型九头蛇` 等战士神器）；`伊芙琳/凯南` 归入近战法刺改推 `巫妖之祸/中娅悖论/探索者护臂`；阻止 `飞升护符` 等纯前排拖时间神器串台到后排脆皮（`萨勒芬妮/凯尔`），并补齐实测 `>=40` 场门槛与国风卷轴排除；顺手修复 `BottomLeftWindow.retranslate_ui()` 切换中英文时的属性报错。
- **琴女冷门归类、全阵容开局条件校准、95 解锁史密奇重构与三纹章城邦指南**：
  - 将极限定高门槛的 `九五琴女·娑娜&史密奇`（出场仅 0.8%）与 `5真伤B面挂机琴女` 移出热门榜归入 `冷门/专属`，并关闭 `<1.5%` 低出场幸存者偏差进入热门榜的漏洞，确保热门榜全是常规对局真正能玩的上分阵。
  - 重审全部 32 套阵容 `开局条件`：补齐妮蔻/凯特琳系与低费赌阵的「必须 D 牌海克斯」门槛、琴女系「早期 3 合奏 + 大经济海克斯 + 高血连胜」门槛；修复 `主宰·卡尔萨斯&莫德凯撒`、`法师·阿狸&梅尔`、`法师·弗拉基米尔&薇恩`、`离子火花·金克丝&格温` 的误匹配旧条件。
  - 重构 `解锁95`（9 羁绊解锁史密奇）求解器为「保留本阵核心的精确束搜索」：彻底不再推荐购买非本阵 5 费或他阵解锁卡，现每套史密奇阵容均能保留 4~7 名本阵核心 + 仅补 2~5 张 1~3 费低费打工卡精准凑齐 9 个非单人羁绊，并提示三纹章魔像可直接计入 9 羁绊。
  - 新增「三纹章 / 训练师魔像城邦」全链路支持：`Ctrl+5` 自动识别开局奇遇（三纹章魔像 / 顶流明星 / 神器锻造器 / 棱彩局）并加权推荐爵士 95 解史密奇与质变高羁绊阵；在 `转职` 面板顶部与大榜速报新增「三纹章/魔像城邦速查指南」，并过滤纹章适配里的 D 级陷阱阵。
- **全量阵容多数据源交叉核验（第 2 轮）**：
  - 修复双阿卡丽同名覆盖 Bug（`DA_AkaliKDA19` 与 `DA_Akali_TrueDamage19` 同名「阿卡丽」），`15星K/DA·伊芙琳` 现准确绑定 K/DA 阿卡丽并激活完整 `6 K/DA`、`5真伤B面挂机琴女` 绑定真伤阿卡丽并补齐 `赛娜` 以完整激活 `5真实伤害 + 3经纪人`。
  - 修复 `凯南强化专属·他是电他是光` 8 人口棋盘只开 4 护卫的图文矛盾，调整为准确 `6护卫 + 3真实伤害`（9 级补蔚开 2 电子舞曲）。
  - 新增热门榜速 8 高费路线 `5非主流男枪·格雷福斯&阿萝拉 [高费5非主流]`（`5非主流 + 4主宰 + 3海之歌`，无需 K/DA 转与低费赌狗，接入 TFTAcademy「ReneGraves」砂槌站位与 MetaTFT 430033 实测出装/过渡阵）。
  - 将原 `合奏·娑娜&史密奇` 更名为 `九五琴女·娑娜&史密奇`，避免终盘仅单挂琴女时被误解为 3 合奏体系。
- **全量阵容数据冲突与旧攻略清查**：修复规则串台导致的 6 处图文/出装冲突（`迅击鼓手·泽丽&蔚` 与 `海之歌·艾希&雷克顿` 误套用 `6护卫贾克斯` 前置条件、`主宰·格雷福斯&凯尔` 误套用 `爵士天使` 攻略、`五杀乐队·凯尔&莫德凯撒` 推荐出装仍留羊刀与文案矛盾、`合奏·娑娜&史密奇` 文案误提不在阵中的 `拉露恩`、近战核心在默认兜底文案里被写成「沉底安全角」），并清理 `comp_guides.py` 中 19.1a/b 过时旧文案与旧胜率数字。
- **真实大数据 + 职业站位与 4 阶段棋盘**：接入 TFTAcademy（54 套 S19 职业站位及 `炼狱偶像 / 砂槌 / 尤克里里` 衍生物格位）与 MetaTFT（48 个高分段大盘簇万场热力图 + 真实高出场 `前期(5级) / 6级 / 7级或8级` 过渡阵），右下角标注数据源与真实样本场次，并支持 jsDelivr CDN 热更。
- **右下角站位栏精简**：移除无用的右下角拖动提示，按节奏提供 `前期 → 6级 → 7级/8级 → 最终` 4 阶段切换（`解锁95` 仅在含 9 羁绊史密奇阵容显示）。
- **非主流与多路线分流**：修正热门榜 `非主流·奇亚娜&伊芙琳`（纯 4/5 非主流 + 3 真伤，无需 K/DA 转）与 `爵士天使·凯尔&梅尔` 命名与攻略；独立拆分 `15星K/DA·伊芙琳 [KDA转上限]` 至冷门榜；修复大榜误吞 `非主流·阿萝拉&梅尔` 与 `五杀乐队·凯尔&莫德凯撒` 的去重 Bug。
- **12 件核心成装/光明/神器补齐 21.9 万场实时胜率**：修复 PC 中文装备别名映射（`饮血剑 / 窃贼手套 / 灭世者的死亡之帽 / 巨人杀手 / 死亡之刃 / 死亡蔑视 / 棱彩版冕卫` 及对应光明装），并同步清理热更覆写后的重复替补装与旧必做标。
- **OCR 精确优先匹配修复**：修复 10 件光明装（如 `光明版无尽之刃 / 珠光护手 / 红霸符 / 狂徒`）与 69 个海克斯的模糊串台及描述误触；`Ctrl+5` 不再在未拿专属海克斯时误推英雄专属阵；修复悬浮评级牌宽度卡死在 `226px` 的问题。
- **安全与稳定性加固**：恢复官方接口 HTTPS 证书校验，外链统一走 `https://` 协议白名单，彻底移除 `pynput` 低级钩子残留；修复隐藏悬浮窗后后台仍扫屏、后台静默刷新与 OCR 并发竞态、图标缓存多线程锁及本地配置原子写入。

## v1.2.0 (2026-12-13)

- Switched to hourly live-rolling PC TFT high-elo stats with instant cache startup, silent 60-minute background auto-refresh, and automatic GitHub Release update notification.
- Added zero-reinstall daily meta hot-reload (`meta_live_guides.json` via jsDelivr CDN + GitHub Raw) for post-hotfix tier calibration, BIS item overrides, newly emerged comps, pitfall warnings, and a live banner on the Tier Board.
- Removed stale Tencent curated comp lineups completely across the Top-Left hub, Tier Board, Item Search, and Emblem Chart; merged all sources into a unified, zero-duplicate 3-tab list (`热门榜 / 冷门专属 / 我的`) and fixed false 3-star badges on 4-cost and 5-cost carries.
- Added live per-comp recommended augments and automatic backfill for augments missing from `hex.js` (including `珠光莲花 I / II` and 20+ localized aliases), plus strict Roman-numeral (`I / II / III`) OCR disambiguation.
- Upgraded `Ctrl+5` screen scan to read the right-side Champion Inspector panel and top Encounter banner (e.g. `顶流明星`).
- Simplified the usage reminder dialog bottom bar to a single `下次再说` button.

## v1.1.0 (2026-12-11)

- Fixed false-positive floating Augment/Artifact badges via triple guard: strict horizontal multi-card alignment validation (rejects personal left / enemy right vertical Augment drawers and tooltips), automatic pause while any popup dialog is open, and real-time black-out masking of our own overlay panels before OCR.
- Upgraded Bottom-Left Recommended Augments from icon-only squares to legible 2x3 icon + tier + name chips, and filtered out unrelated trait-locked or hero-exclusive augments across all comps (0 leaks verified across 64 comps).
- Fixed Bottom-Left initial startup vertical offset (`sizeHint` post-layout reflow + safe bottom clearance so it never opens clipped at the bottom edge).
- Added a large (~74% screen) deduplicated Comp & Augment Tier Board (`🏆 阵容/海克斯大榜`) with entry preconditions (`前置条件`), concise guides, a dedicated Sleeper & Hero-Augment tab (Kennen SS hero aug, Nasus Archangel/Titan/Artifact tank-carry, 7-Spark `夜空正被点亮`, Sona+Mel cap, Guard Jax/Renata, Renekton/Sett), and one-click comp selection / Team Planner code copy.
- Fixed 7-Ionic Spark (`离子火花·金克丝&格温`) aggregate 10-unit bloat down to the exact 9-unit / 7-Spark board.
- Added free live scaling (`− / 100% / +` buttons and draggable bottom-right `◢` resize grip) for the Top-Left hub, persisted in settings.

## v1.0.0 (2026-12-11)

- Read-only Windows overlay supporting S19 fullscreen and windowed clients (`WS_EX_TOPMOST | WS_EX_NOACTIVATE`), with no memory reading, DLL injection, or input automation.
- Auto Augment and Artifact/Radiant Anvil overlay via single-pass offline RapidOCR (~0.3-0.6s latency), showing Top4%, Win%, Avg Place, and best holders directly above each card.
- `Ctrl+5` / `F3` full-screen OCR for active traits and shop units with live comp recommendations.
- 40,000-match (319,665 boards) S19 high-elo meta comp stats and 57,000+ high-elo augment/item records with no Riot API key required.
- Bottom-left core items panel with carousel component priority, locked BIS indicators (`必` / `B`), slot-aligned alternatives, per-unit Artifact (`神` / `A`) and Radiant (`光` / `R`) recommendations, and a per-comp Recommended Augments bar (auto-tagged with `🔥` during Augment selection).
- Live Master+ rankings (Top4%, Win%, Avg Place, best holders) across Augments, Artifacts, Radiants, Emblems, and Crafted items in both Tier List and Item Search.
- Curated early, mid-game/unlock, and late-game positioning guides across all hot S19 comps (plus automatic early/Lv8 board synthesis).
- Bottom-right 4x7 hex board with `Final`, `Unlock95` (9-non-unique-trait Smeech unlock solver), `Lv8`/`Mid`, and `Early` tabs, S19 summon positions, and one-click stage Team Planner code copy.
- Global `F4` Team Planner code copy hotkey and optional auto-copy on comp switch.
- Collapsible left nav (`S19 ▲`), draggable bottom corners, and 720p/1080p/2K/4K auto-scaling.
- Bilingual UI and OCR (Chinese / English), in-app Changelog viewer, and Feedback dialog (`maomaousst@gmail.com`).
