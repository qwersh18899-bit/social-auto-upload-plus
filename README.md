# social-auto-upload-plus

`social-auto-upload` 的维护增强版：**发布完整性硬门——宁可失败，也不发错。**

本仓库 fork 自 [dreammis/social-auto-upload](https://github.com/dreammis/social-auto-upload)（MIT 许可证，Copyright (c) 2023 dreammis），保留上游全部平台与 CLI，在此基础上加入一组在真实多账号日常发布生产中验证过的增强与修复。通用修复会陆续以 PR 形式回馈上游；本仓库的增强部分同样以 MIT 发布。

## Plus 增强功能

| 功能 | 解决的真实问题 |
|---|---|
| 快手发布挂购物车 `--product` | 发布时直接关联商品：按准确商品名搜索、只点 label 逐字相等的可见选项、提交前断言已选项逐字一致；找不到或不一致抛错中止，绝不无车发布 |
| 快手定时防漂移 | 定时输入框是 React 受控组件，原生 setter 设值会被回滚，出现「日志说设好了、后台是另一个时间」的静默提前播出。改为键盘事件输入 + 关闭面板后读回核对 + 定时选项仍选中校验，不符重试一次、再不符中止发布 |
| 快手图文配乐 `--bgm` | 图文发布自动选配乐并校验曲名上表单，选不上中止、绝不无配乐发。`--bgm` 可重复传候选（`搜索词` 或 `搜索词|完整曲名|歌手`，按顺序试），`--bgm none` 跳过；不传时用内置默认候选 |
| 视频号图文发布 `sau tencent upload-note` | 上游只有骨架，本仓库补全：CLI 子命令、标题长度前置校验、站内导航、图片上传完成判定、发表后离开创建页才算成功 |
| 视频号声明原创完整弹窗流程 | 只勾外层框不落盘（`isDeclared=0`）；走完权益弹窗→同意→确认，并断言弹窗消失且仍勾选 |
| 抖音图文新版发布页适配 | 接受新版 `publish-media/image-text` 页面、标题字数上限自动区分、BGM 搜空自动重试、图文自主声明（默认「内容由AI生成」，可覆盖） |
| 扫码登录与 cookie 校验防误判 | 快手先点扫码页签并截 QR 容器图；视频号在 `qrconnect` iframe 内检测扫码/过期；cookie 校验正向证明优先，慢加载不再把活会话判死 |
| 显式代理与应急开关 | `SAU_LOGIN_PROXY` / `SAU_NOTE_PROXY` 显式给浏览器传代理（Playwright 不可靠读取环境代理）；`DY_NO_STEALTH=1` 关闭会破坏抖音上传的 stealth 注入；`KS_SKIP_PRECHECK=1` 校验页不稳定时跳过预校验（默认关） |

共同原则：**不静默降级**。声明没落盘、定时读回不符、挂车不匹配、配乐选不上——一律抛错中止并说明原因，而不是带着错误发出去。

## 快速开始

安装与基础用法与上游一致，见下方上游文档（安装指南、快速开始、详细文档）。Plus 功能示例：

```bash
# 快手图文：挂购物车 + 指定配乐候选（按顺序试）
sau kuaishou upload-note --account <账号> --images a.jpg b.jpg \
  --title "标题" --note "正文" --tags 标签1,标签2 \
  --product "与小店 listing 逐字一致的商品名" \
  --bgm "搜索词|完整曲名|歌手" --bgm "备选曲名"

# 快手视频：挂购物车
sau kuaishou upload-video --account <账号> --file video.mp4 \
  --title "标题" --product "准确商品名"

# 视频号图文
sau tencent upload-note --account <账号> --images a.jpg --title "标题"
```

## 与上游的差异

见 [CHANGELOG.md](./CHANGELOG.md) 的 plus 版本记录；首个版本基线为上游 `ea11309`。

## 已知限制（如实说明）

- 平台前端改版会打破选择器：抖音/快手/视频号页面结构变化时，相关流程可能失效，需要跟进适配；遇到请提「平台改版报告」issue。
- 快手每日挂车配额在网页端数不出来：批量挂车前请先在 App/创作者后台确认当天已挂数量；已发布作品在网页端没有补挂入口，只能在 App 内改。
- 快手图文默认配乐候选是内置的两首已实测曲目，不合口味请用 `--bgm` 覆盖或 `--bgm none` 跳过。
- 慢网络下部分等待超时较长（面向跨境/慢链路调校），快网络下无感但失败时等待更久。
- 本工具通过浏览器自动化操作创作者后台，请遵守各平台规则与账号安全要求；cookie 文件等同登录凭据，不要提交到任何仓库。

## 贡献与反馈

- Bug / 功能建议 / 平台改版：用仓库的 issue 模板，日志请先脱敏（账号名、作品标题、商品名、cookie）。
- PR：请说明改动平台、验证方式；通用修复欢迎同时向上游提 PR。
- 致谢：上游 [dreammis/social-auto-upload](https://github.com/dreammis/social-auto-upload) 及全部贡献者。

## 许可证

MIT。原项目 Copyright (c) 2023 dreammis，见 [LICENSE](./LICENSE)；本仓库增强部分同为 MIT。

---

以下为上游项目文档（功能特性、安装、快速开始等），与 plus 版共用；其中赞助商与社区信息为上游内容。

## 目录

- [💡 功能特性](#功能特性)
- [💾 安装指南](#安装指南)
- [🤖 AI Agent](#ai-agent)
- [🏁 快速开始](#快速开始)
- [📝 更新日志](./CHANGELOG.md)
- [📃 详细文档](#详细文档)
- [🐾 交流与支持](#交流与支持)
- [🤝 贡献指南](#贡献指南)
- [📜 许可证](#许可证)
- [⭐ Star History](#star-history)

## 💡功能特性

| 平台 | 登录/账号准备 | 视频 | 文章 | 图文 | 定时发布 | CLI | Skill | 说明 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 抖音 | ✅ | ✅ | - | ✅ | ✅ | ✅ | ✅ | 视频与图文发布 |
| Bilibili | ✅ | ✅ | - | - | ✅ | ✅ | ✅ | 视频发布；运行时自动准备 `biliup` |
| 小红书（浏览器版） | ✅ | ✅ | - | ✅ | ✅ | ✅ | ✅ | 视频与图文发布 |
| 快手 | ✅ | ✅ | - | ✅ | ✅ | ✅ | ✅ | 视频与图文发布 |
| 视频号 | ✅ | ✅ | - | - | ✅ | ✅ | ✅ | 视频发布 |
| 百家号 | ✅ | ✅ | - | - | - | ✅ | ✅ | 视频发布 |
| 大鱼号 | ✅ | ✅ | ✅ | - | ✅ | ✅ | ✅ | [视频发布](./docs/dayu.md)；[文章发布](./docs/dayu-article.md)支持 HTML/Markdown/TXT、正文图片和封面 |
| 支付宝生活号 | ✅ | ✅ | - | - | - | ✅ | ✅ | 视频发布 |
| 微博 | ✅ | ✅ | - | - | - | ✅ | ✅ | 视频标题最多 30 字 |
| 虎扑 | ✅ | ✅ | - | - | - | ✅ | ✅ | 视频标题 4–40 字 |
| TikTok | ✅ | ✅ | - | - | ✅ | - | ✅ | Chrome 版实现；没有 `sau` CLI |
| 雪球 | ✅ | - | ✅ | - | - | ✅ | ✅ | [长文与配图](./docs/xueqiu.md)：支持 HTML/Markdown/TXT、正文图片和封面 |
| YouTube | ✅ | ✅ | - | - | 开发中 | ✅ | ✅ | 视频发布 |
| 知乎 | ✅ | ✅ | ✅ | - | 实验性 | ✅ | ✅ | [文章与视频发布](./skills/zhihu-upload/SKILL.md)，文章支持正文位置配图 |
| 微信公众号 | ✅ | - | ✅ | - | - | ✅ | ✅ | [图文发布](./skills/wechat-upload/SKILL.md)：标题、摘要、封面、正文位置配图；发表末步需管理员扫码验证 |
| Facebook | ✅ | ✅ | - | ✅ | - | ✅ | ✅ | 支持作品查询、移至回收站及永久删除 |
| Facebook Page | ✅ | ✅ | - | ✅ | ✅ | ✅ | ✅ | 支持视频与图文定时发布、查询和取消定时 |
| Instagram | ✅ | ✅ | - | ✅ | - | ✅ | ✅ | 支持 Reels、单图与轮播 |

`✅` 表示支持，`-` 表示不适用或未提供；`开发中`、`实验性` 不计入稳定能力。文章正文可以包含图片，与独立图文发布分列。

### 按内容形态

| 内容形态 | 平台与入口 |
| --- | --- |
| 视频 | 抖音、快手、小红书、Bilibili、视频号、百家号、大鱼号、知乎、YouTube 等；CLI 示例见下方和[CLI 使用说明](./docs/CLI.md) |
| 文章 | 大鱼号[文章发布](./docs/dayu-article.md)、雪球[长文与配图](./docs/xueqiu.md)、知乎[文章发布](./skills/zhihu-upload/SKILL.md#文章)、微信公众号[图文发布](./skills/wechat-upload/SKILL.md#图文发布) |
| 图文 | 抖音、快手、小红书、Facebook、Facebook Page、Instagram；CLI 示例见[CLI 使用说明](./docs/CLI.md) |

文章主题预览及 Markdown 转 HTML：见 [文章文件与主题渲染](./docs/article.md)。内置 `default/grace/simple/modern/plain` 主题；大鱼号可直接接收 Markdown，并将主题转换为保留文字颜色、背景和近似字号的兼容排版，圆角和精确间距等效果可能与本地预览不同。

## 💾安装指南

### 自己上手使用
普通用户可按以下文档安装和更新：

- [安装说明](./docs/install.md)
- [更新说明](./docs/update.md)


### AI Agent

若使用 `OpenClaw`、`Codex` 或 `Claude Code` 安装和操作本项目，可将仓库与启动提示词一并交给 Agent：

- [Agent Bootstrap Prompt](./docs/agent-bootstrap.md)

它会引导 Agent：

- 优先按当前主线安装项目
- 优先使用 `uv`、`sau` CLI 和 `skills/`
- 先验证 `bilibili`、`douyin`、`kuaishou`、`xiaohongshu` 四个平台入口是否可用


相关入口：

- [CLI 使用说明](./docs/CLI.md)
- [Agent Bootstrap Prompt](./docs/agent-bootstrap.md)
- 跨平台总入口：[social-auto-upload](./skills/social-auto-upload/SKILL.md)
- 各平台 Skill：[抖音](./skills/douyin-upload/SKILL.md)、[Bilibili](./skills/bilibili-upload/SKILL.md)、[小红书](./skills/xiaohongshu-upload/SKILL.md)、[快手](./skills/kuaishou-upload/SKILL.md)、[视频号](./skills/tencent-upload/SKILL.md)、[百家号](./skills/baijiahao-upload/SKILL.md)、[大鱼号](./skills/dayu-upload/SKILL.md)、[支付宝生活号](./skills/alipay-upload/SKILL.md)、[微博](./skills/weibo-upload/SKILL.md)、[虎扑](./skills/hupu-upload/SKILL.md)、[TikTok](./skills/tiktok-upload/SKILL.md)、[雪球](./skills/xueqiu-upload/SKILL.md)、[YouTube](./skills/youtube-upload/SKILL.md)、[知乎](./skills/zhihu-upload/SKILL.md)、[微信公众号](./skills/wechat-upload/SKILL.md)、[Facebook](./skills/facebook-upload/SKILL.md)、[Facebook Page](./skills/meta-upload/SKILL.md)、[Instagram](./skills/instagram-upload/SKILL.md)
- [历史 Web 版本说明](./docs/legacy-web.md)

#### Skill 分发与市场

仓库提供跨平台总入口和各平台独立 Skill。`skills.sh` 已收录[抖音 Skill](https://www.skills.sh/dreammis/social-auto-upload/douyin-upload)；各市场收录、上架方式和新增平台检查清单见[Skill 分发渠道与发布状态](./docs/skill-distribution.md)。

Skill 目录可从 GitHub 安装到兼容 Agent。安装单个 Skill：

```bash
npx skills add dreammis/social-auto-upload --skill douyin-upload
```

将 `douyin-upload` 换成总入口或其他平台目录名。各目录对应关系、市场上架方式和状态见 [Skill 分发说明](./docs/skill-distribution.md)；`sau skill install` 不是本项目提供的命令。


## 🏁快速开始

### 方式 1：使用 CLI

先按上方平台能力表确认支持范围，再选择下面的内容类型。视频、文章和图文分别使用独立发布命令；文章中的配图仍属于文章正文。

#### 账号准备

每个平台先登录一次，再检查会话。`--account` 是你给本地会话取的名字，例如 `creator`，用于区分多个账号。

```bash
sau douyin login --account creator
sau douyin check --account creator
# 换成 dayu、xueqiu、zhihu、wechat 等平台名称即可；具体登录要求见对应文档。
```

#### 视频

按平台选择 `upload-video`：

| 平台 | 平台参数 | 发布说明 |
| --- | --- | --- |
| 抖音、快手、小红书 | `douyin`、`kuaishou`、`xiaohongshu` | [CLI 参数](./docs/CLI.md) |
| Bilibili、视频号 | `bilibili`、`tencent` | [CLI 参数](./docs/CLI.md) |
| 百家号、大鱼号 | `baijiahao`、`dayu` | [大鱼号视频](./docs/dayu.md)、[CLI 参数](./docs/CLI.md) |
| 支付宝生活号、微博、虎扑 | `alipay`、`weibo`、`hupu` | [CLI 参数](./docs/CLI.md) |
| YouTube | `youtube` | [CLI 参数](./docs/CLI.md) |
| 知乎 | `zhihu` | [文章与视频发布](./skills/zhihu-upload/SKILL.md) |
| Facebook、Facebook Page、Instagram | `facebook`、`facebook-page`、`instagram` | [CLI 参数](./docs/CLI.md) |

```bash
sau douyin upload-video --account <account_name> --file videos/demo.mp4 --title "示例标题" --desc "示例简介"
sau kuaishou upload-video --account <account_name> --file videos/demo.mp4 --title "示例标题" --desc "示例简介"
sau xiaohongshu upload-video --account <account_name> --file videos/demo.mp4 --title "示例标题" --desc "示例简介"
sau bilibili upload-video --account <account_name> --file videos/demo.mp4 --title "示例标题" --desc "示例简介" --tid 249
sau tencent upload-video --account <account_name> --file videos/demo.mp4 --title "示例标题" --desc "示例简介" --tags tag1,tag2
sau baijiahao upload-video --account <account_name> --file videos/demo.mp4 --title "示例标题" --desc "示例简介" --tags tag1,tag2
sau alipay upload-video --account <account_name> --file videos/demo.mp4 --title "示例标题" --desc "示例简介" --tags tag1,tag2
sau weibo upload-video --account <account_name> --file videos/demo.mp4 --title "示例标题" --desc "示例简介" --tags tag1,tag2
sau hupu upload-video --account <account_name> --file videos/demo.mp4 --title "示例标题" --desc "示例简介" --tags tag1,tag2
sau youtube upload-video --account <account_name> --file videos/demo.mp4 --title "示例标题" --desc "示例简介" --tags tag1,tag2 --playlist "我的系列" --visibility public
sau zhihu upload-video --account <account_name> --file videos/demo.mp4 --title "示例标题" --desc "示例简介" --originality original --category "教育" --video-mark "内容无需标注"
sau facebook upload-video --account <account_name> --file videos/demo.mp4 --title "示例标题" --desc "示例简介" --tags Facebook,测试
sau facebook-page upload-video --account <account_name> --file videos/demo.mp4 --title "示例标题" --desc "示例简介" --page "我的 Page"
```

#### 文章

文章使用 `upload-article`，正文来自文件，图片应写在原稿对应段落中。支持平台分别如下：

| 平台 | 正文与说明 |
| --- | --- |
| 大鱼号 | HTML / Markdown / TXT、正文插图及封面，见[文章发布](./docs/dayu-article.md) |
| 雪球 | HTML / Markdown / TXT、正文原位置配图及独立封面，见[长文发布](./docs/xueqiu.md) |
| 知乎 | HTML / Markdown / TXT、正文原位置配图，见[文章发布](./skills/zhihu-upload/SKILL.md#文章) |
| 微信公众号 | HTML / Markdown / TXT、摘要、作者、独立封面与正文原位置配图，见[图文发布](./skills/wechat-upload/SKILL.md#图文发布)；发表末步需管理员扫码验证 |

```bash
sau dayu upload-article --account creator --title "如何阅读作品数据面板" --content-file examples/dayu_article.html --source "无需标注" --cover-indices 1
sau xueqiu upload-article --help
sau zhihu upload-article --account creator --title "文章标题" --content-file examples/article.md
sau wechat upload-article --account creator --title "文章标题" --content-file examples/article.md --digest "一句话摘要"
```

#### 图文

图文指独立图片帖、轮播或图片笔记，使用 `upload-note`；支持抖音、快手、小红书、Facebook、Facebook Page 和 Instagram。

```bash
sau douyin upload-note --account <account_name> --images videos/1.png videos/2.png --title "图文标题" --note "图文正文"
sau kuaishou upload-note --account <account_name> --images videos/1.png videos/2.png videos/3.png --title "图文标题" --note "图文正文"
sau xiaohongshu upload-note --account <account_name> --images videos/1.png videos/2.png videos/3.png --title "图文标题" --note "图文正文"
sau facebook-page upload-note --account <account_name> --images images/1.jpg --title "Page 图文" --note "正文" --page "我的 Page" --schedule "2026-10-21 10:30" --result .local/page-result.json
sau facebook upload-note --account creator --images images/1.jpg images/2.jpg --title "图片帖" --note "正文"
sau instagram upload-note --account creator --images images/1.jpg images/2.jpg --title "图片轮播" --note "正文"
```

知乎的 `--account` 是本地会话别名，不要求和展示名一致；登录时程序直接读取页面当前身份并保存绑定信息。

Facebook、Facebook Page 和 Instagram 默认使用系统网络直连。网络环境需要代理时，给对应命令显式添加 `--proxy "代理地址"`，或设置 `SAU_FACEBOOK_PROXY`、`SAU_FACEBOOK_PAGE_PROXY`、`SAU_INSTAGRAM_PROXY`；传 `--proxy ""` 可忽略环境变量并直连。

> YouTube 说明：登录是交互式的（Google 账号，浏览器里完成，无二维码）。这里走浏览器自动化而不是官方 API，
> 是因为**未通过 Google 合规审核的 API 项目上传的视频会被强制锁为私享、无法改公开**，对个人/单频道不实用；
> 浏览器自动化没有此限制，可直接发布公开视频，也与本项目其它平台的 cookie 方案一致。
> `--playlist` 适合连载/系列追更；`--visibility` 可选 `public`/`unlisted`/`private`。
> 上传会**等进度到 100% 再点发布**（浏览器上传靠窗口开着传，传一半就发布会被掐断卡在中途）。
> youtube.com 被墙的地区：在 `conf.py` 设 `YT_PROXY = "http://127.0.0.1:7890"`（chromium 不吃系统代理，需显式指定）。

Markdown 主题文章首次使用需要 Node.js 22+，先准备渲染依赖，再发布：

```bash
sau article setup
sau article render --content-file examples/article.md --theme modern --output output/article.html
sau dayu upload-article --account <account_name> --title "如何阅读作品数据面板" --content-file examples/article.md --theme modern --source "无需标注" --cover-indices 1
```

`sau article render` 只生成本地 HTML；`sau dayu upload-article` 会实际发表，平台确认发表后即返回成功，不等待审核。HTML/TXT 输入不需要 Node.js，也不使用 `--theme`。大鱼号视频参数和文章格式限制分别见 [视频说明](./docs/dayu.md)、[文章说明](./docs/dayu-article.md)。

补充说明：

- `creator` 之类的名字只是示例值，真正含义是 `account_name`
- 一个 `account_name` 对应一个账号文件，可以准备多个账号，也可以按账号名并发执行任务
- 抖音视频发布若触发短信二次验证，程序会优先读取项目根目录下的 `verify_code.txt`；如果你是在本地交互式终端手动运行 CLI，也可以直接按终端提示输入验证码
- 浏览器平台统一约定：
- 视频使用 `title + desc + tags`
- 抖音、快手、小红书的图片笔记使用 `title + note + tags`
- 大鱼号文章使用 `title + content-file + source`，正文保存在 HTML、Markdown 或 TXT 文件中
- Bilibili CLI 不要求用户手动安装 `biliup`
- 首次运行相关命令时，程序会自动下载 `biliup`
- 后续运行会自动检查上游 release 并更新
- Bilibili 登录建议由用户自己在本地真实终端里执行；如果终端二维码显示不完整，可以直接打开当前目录下的 `qrcode.png` 扫码

### 方式 2：使用 examples

`examples/` 目录里同时存在两类脚本：

- 当前主线 CLI 包装示例
- 历史直连 uploader 示例

对抖音、快手、小红书、Bilibili 来说，当前主线优先使用上面的 `sau ...` CLI。
下面这些脚本主要是历史直连 uploader 示例或调试入口：

- `examples/upload_to_douyin.py`
- `examples/upload_video_to_bilibili.py`
- `examples/upload_to_kuaishou.py`
- `examples/upload_video_to_tencent.py`
- `examples/upload_video_to_baijiahao.py`
- `examples/get_alipay_cookie.py`
- `examples/test_alipay_upload.py`
- `examples/upload_video_to_tiktok.py`
- `examples/upload_video_to_xiaohongshu.py`

## 📃详细文档

安装、更新和平台参数见仓库内对应文档：[安装说明](./docs/install.md)、[更新说明](./docs/update.md)、[CLI 使用说明](./docs/CLI.md)。产品介绍与社区信息见 [social-auto-upload 文档站](https://sap-doc.nasdaddy.com/)。

## 🐾交流与支持

[☕ Donate as u like](https://www.buymeacoffee.com/hysn2001m) - 如果您觉得这个项目对您有帮助，可以考虑赞助。

如果您也是独立开发者、技术爱好者，对 #技术变现 #AI创业 #跨境电商 #自动化工具 #视频创作 等话题感兴趣，欢迎加入社群交流。

### Creator

<table>
    <td align="center">
        <a href="https://sap-doc.nasdaddy.com/">
            <img src="media/mp.jpg" width="200px" alt="NasDaddy公众号"/>
            <br />
            <sub><b>微信公众号</b></sub>
        </a>
        <br />
        <a href="https://github.com/dreammis/social-auto-upload/commits?author=dreammis" title="Code">💻</a>
        <br />
        关注公众号，后台回复 `上传` 获取加群方式
    </td>
    <td align="center">
        <a href="https://sap-doc.nasdaddy.com/">
            <img src="media/QR.png" width="200px" alt="赞赏码/入群引导"/>
            <br />
            <sub><b>交流群 (通过公众号获取)</b></sub>
        </a>
        <br />
        <a href="https://sap-doc.nasdaddy.com/" title="Documentation">📖</a>
        <br />
        如果您觉得项目有用，可以考虑打赏支持一下
    </td>
</table>




## 🤝贡献指南

欢迎各种形式的贡献，包括但不限于：

-   提交 Bug报告 和 Feature请求。
-   改进代码、文档。
-   分享使用经验和教程。

如果您希望贡献代码，请遵循以下步骤：

1.  Fork 本仓库。
2.  创建一个新的分支 (`git checkout -b feature/YourFeature` 或 `bugfix/YourBugfix`)。
3.  提交您的更改 (`git commit -m 'Add some feature'`)。
4.  Push到您的分支 (`git push origin feature/YourFeature`)。
5.  创建一个 Pull Request。

提交代码或常规文档前，请确认您有权提交相关内容，并同意这些贡献按照本项目的 MIT License 发布。`skills/` 下的 Skill 按各自 frontmatter 声明为 MIT-0；提交第三方内容时，请同时说明来源及其适用的许可证。

新增或修改平台时，请在同一个 PR 更新 CLI 能力表、对应平台 Skill 和分发目录；缺少 CLI 的平台也要说明实际调用入口。GitHub PR 模板包含逐项检查清单，避免实现完成后漏掉 Skill 发布材料。

## 主要贡献者

<a href="https://github.com/dreammis/social-auto-upload/graphs/contributors">
  <img src="https://contrib.rocks/image?repo=dreammis/social-auto-upload" />
</a>


## 🙏致谢

本项目的 Bilibili 上传能力基于开源项目 `biliup` 的能力进行接入与封装。
感谢 `biliup` 项目及其贡献者提供的基础能力：

- https://github.com/biliup/biliup

本项目依赖的第三方组件和运行时工具仍受其各自许可证约束。下游发行或集成本项目时，请同时检查并保留相关第三方组件要求的版权、许可证和 NOTICE 声明。

## 📜许可证

仓库主体采用 [MIT License](LICENSE)。纳入版本控制的 Agent Skills 按各自 `SKILL.md` frontmatter 中声明的许可证发布；当前 18 个产品 Skill 为 MIT-0，以便在要求该许可证的平台分发。该范围不改变仓库其余代码的 MIT License。

## ⭐Star-History

> 如果这个项目对您有帮助，请给一个 ⭐ Star 以表示支持！




[![Star History Chart](https://star-history.dera.page/svg?repos=dreammis/social-auto-upload&type=Date)](https://star-history.dera.page/#dreammis/social-auto-upload&Date)
