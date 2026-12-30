# FANGUARD 简体中文汉化

《卡片战斗先导者》（Cardfight!! Vanguard）D 标准在线对战模拟器 **FANGUARD** 的简体中文汉化补丁与维护工具链。**非官方项目**，与游戏官方无关。

- 原站：<https://fanguard-d.pages.dev/>（韩 / 英 / 日三语，没有简体中文）
- 当前基线：官方游戏 **1.0.101**（页面构建号 `06a6eaa9d0e10344`）
- 汉化补丁：**p86-1100**（2026-12-30）

![FANGUARD 简体中文界面](docs/screenshot-home.png)

## 汉化进度

| 部分 | 状态 |
| --- | --- |
| 卡牌总数 | **7,891 张** |
| 有中文卡名 | **7,891 / 7,891（100%）** |
| 有中文卡文 | **7,890 / 7,891**（剩 1 张 D-PR/1885 官方原文只有 `-`，不需要翻译） |
| 界面 / 引擎词条 | **2,594 / 2,594 全部中文**（仅 4 条原名保留：BanG Dream!、CoroCoro、EB3、Radmin·Hamachi·LAN） |
| 双重卡（Dualis） | 单位面 + 指令面名称、卡文均已汉化 |

卡文来源：优先采用官方简体原文；官方尚未发布简中的少量卡会单独标注「非官方临时译」，不顺带冒充官方。卡图上的字是图片，无法翻译。

## 怎么用

到 [Releases](../../releases) 下载：

| 文件 | 说明 |
| --- | --- |
| `FANGUARD-cn-<版本>-<补丁>-windows.zip` | Windows 整合包：解压后双击 `启动汉化版.cmd`，用 Edge / Chrome 独立窗口打开本地服务（默认 `http://127.0.0.1:8848/`）。游戏画面较宽，横屏体验最佳。 |
| `FANGUARD-cn-<版本>-<补丁>-android.apk` | 安卓自更版客户端（WebView 外壳 + 补丁脚本 + 词典）。p70 及之后启动自动拉取约 650 KB 的词典热更；更早版本覆盖安装这一次即可。 |

> Releases 里的资源名用 ASCII（GitHub 会清洗附件名里的非 ASCII 字符）；整合包内部文件名仍是中文原版。

语言：右上角 **⚙ → 游戏语言 → 简体中文**（默认已设为简体中文）。卡牌语言可单独开关，想对照原文可随时切回。

> 需要联网：卡图与部分数据实时来自原站，多人对战仍连官方服务器。

## 原理（为什么不改游戏逻辑）

- 补丁只往卡牌对象写 `name.zh` / `text.zh` 两个**显示字段**，原文 `ja / ko / en` 原样保留。
- 卡名判定、同名判定、效果检索统一锁定**日文原名**；效果文本解析读 `text.ja`；自动结算读官方英文元数据。译文写错字、换译名都不会影响规则结算。
- 界面汉化是把词典注入官方页面 i18n 词表（`TEXT2` 的 zh 列），并清掉语言缓存，默认语言设为 `zh`。
- 所有补丁以**锚点替换**方式打在官方页面上，找不到的锚点会列出并在自检里报告，不会静默破坏页面。

## 仓库结构

| 路径 | 作用 |
| --- | --- |
| `build_zh.py` | 把官方原始页面（`index.raw.html`）重建成汉化成品 `dist/index.html`，重算 CSP sha256，注入补丁脚本 |
| `update.py` | 检查官方版本 → 下载新页面 → 重建 → 列新卡缺口 → 复制进 `pack/` → 重打整合包 |
| `pack_zhpkg.py` | 生成云端热更包 `cn-patch_*.zip`、`latest.json`、manifest 与静态站点 |
| `selfupdate/patch.js` | 运行时补丁器（`window.__VGPATCH`）：安卓 / 桌面自更时给官方页面套词典，与 `build_zh.py` 注入的脚本逐字节一致（由 `selfupdate/_selftest.js` 校验） |
| `zh_ui.json` | K/O 界面词条 → 简体中文（累积式，只增不减） |
| `zh_names.json` / `zh_text.json` | 卡名 / 卡文，键为卡号，双重卡另一面用 `<卡号>#order` |
| `zh_extra.json` / `zh_labels.json` | 引擎直吐字符串、种族 / 国家 / 类型名等附加词条 |
| `pack_notes.json` | 每个补丁版本的更新说明（写进 `notes.txt` 与客户端「内置汉化包」提示） |
| `selfupdate/`、`pack/工具/` | 启动器、修复脚本、补丁扩展、安卓构建脚本 |
| `docs/更新日志.md` | 完整更新日志（改了什么、为什么、谁能收到、自查结果） |

## 本地重建

重建只需要 Python 3（仅标准库，无 pip 依赖）；Node.js 只在跑一致性自检 `selfupdate\_selftest.js` 时用到。以 Windows 为例：

```bat
:: 1) 检查并拉取官方最新页面，构建 dist/index.html、更新整合包
python update.py --check
python update.py --force

:: 2) 生成云端热更包与站点
python pack_zhpkg.py

:: 3) 构建安卓自更版 APK（需要 JDK + Android build-tools，见 selfupdate/build.ps1）
powershell -ExecutionPolicy Bypass -File selfupdate\build.ps1

:: 4) 跑一致性自检
node selfupdate\_selftest.js
```

`build_zh.py` 需要先把官方页面存为根目录 `index.raw.html`（`update.py` 会自动备份）。`dist/`、`pack/` 内的成品页与 `发布/` 目录不提交进仓库，统一走 Releases。

## 更新节奏

官方更新 → 比较版本与构建号 → 识别新增 / 改动卡牌与界面词条 → 补译入库 → 重建并重算 CSP → 两侧补丁脚本同步 + 自检 → 重新打包 Windows 整合包 / 手机 APK / 云端热更包。小版本（只换词典）通常当天跟上。

## 支持

汉化包本身免费。维护需要算力与时间，如果它帮你省去了啃韩文 / 英文的麻烦，可以通过爱发电支持：<https://ifdian.net/a/TRzhizhang_FANGUARD>。

## 致谢与声明

- 卡牌名称、卡文、图片与游戏本体版权归原作者及发行方所有；本仓库只包含汉化文本、补丁脚本与工具，不包含官方页面或卡图。
- 官方未发布简中的卡文标注为「非官方临时译」，仅供参考交流，如官方后续提供简体版本以官方为准。
- 固定使用日文原名做判定逻辑的卡名锁定思路，来自汉化过程中踩到的真实坑（译文名和效果文本引用名对不上导致检索失败），详情见 `docs/更新日志.md
## 许可证

本项目采用 [PolyForm Noncommercial License 1.0.0](https://polyformproject.org/licenses/noncommercial/1.0.0) 授权。

- 允许：个人学习、研究、修改、非商业分发（包括电脑整合包与手机 APK）
- 禁止：任何商业用途，包括销售、商业产品集成、付费服务等
- 完整条款见根目录 [LICENSE](./LICENSE) 文件
