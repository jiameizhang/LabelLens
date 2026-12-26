# LabelLens 2.1 · 直播电商评论标注质检

**简体中文** · [English](README.en.md) · [下载独立网页](https://github.com/jiameizhang/LabelLens/releases/download/v2.1.0/LabelLens-2.1.html) · [下载完整包 ZIP](https://github.com/jiameizhang/LabelLens/releases/download/v2.1.0/LabelLens-2.1.zip) · [版本与校验值](https://github.com/jiameizhang/LabelLens/releases/tag/v2.1.0) · [操作演示](DEMO.md)

同一句“有优惠券吗”，两位标注员分别选了“商品属性”和“优惠”。如果只统计已完成条数，这两条记录都可能进入训练集。LabelLens 关联相同评论，方便复核人对照标签并记录判断依据。**只要同一批次内仍有同文终标冲突，工作台就会拦截终版导出。**

这是一款单人、单机使用的质检工具，面向已经完成首轮标注的**中文、英语和西班牙语**直播购物评论。每条评论核对一个主要意图。界面为中文，内置操作 SOP 和合成练习批次。核心流程无需模型或云服务。

![LabelLens 质检工作台，左侧为任务队列，右侧展示原文、规则证据和人工复核操作](desktop.png)

[独立版截图](standalone.png) · [窄屏布局](mobile.png) · [标签边界与规则](RULES.md) · [交付 SOP](DELIVERY.md) · [试点清单](ROADMAP.md)

## 快速开始

### 直接打开网页

[下载 LabelLens-2.1.html](https://github.com/jiameizhang/LabelLens/releases/download/v2.1.0/LabelLens-2.1.html)，用 Edge 或 Chrome 打开，右上角应显示「独立版」。无需安装 Python。如果已经克隆源码，直接打开仓库根目录的 `index.html` 即可。

仓库文件页和聊天软件预览可能只显示源码或启动提示。请在本地浏览器打开完整网页，确认 JavaScript 可运行。详见[启动排查](START.md)。

### 长期使用本机数据库

```sh
git clone https://github.com/jiameizhang/LabelLens.git
cd LabelLens
```

也可[下载 2.1 完整包](https://github.com/jiameizhang/LabelLens/releases/download/v2.1.0/LabelLens-2.1.zip)，完整解压到可写目录。需要 Python 3.10+ 和标准库 SQLite，无需安装第三方 Python 包。发布包将源码和数据库放在 `core` 子目录。

- **Windows** 双击仓库根目录的 [start.cmd](start.cmd)。
- **macOS / Linux** 在仓库根目录或发布包的 `core` 目录运行 `python3 launcher.py`。

使用启动窗口显示的本机网址，确认右上角为「本机服务」。工作期间保留窗口，退出时按 Ctrl+C。服务仅监听 `127.0.0.1`。

| 如何续做 | 保存方式 |
| --- | --- |
| 独立版 | 当前标签页临时保存。关闭前，对每个自行导入的批次点「保存进度」。下次点「恢复进度」，选择自己保存的可信 `.llprogress.json`，核对批次与数量后确认。合成练习批次不提供进度下载。 |
| 本机服务 | 已提交的决定写入 `app.py` 同目录的 `reviews.sqlite`。下次从同一目录启动，备份前先停止服务。 |

**请在导入前选好模式。** 两个模式的数据相互隔离。未提交的草稿不会保存。浏览器提示暂存不可用时，刷新前先保存进度。交接 ZIP 和审计 JSON 不能恢复进度。

## 用内置批次走一遍

打开顶部「操作 SOP」，了解五类标签的边界，再回到「质检工作台」。在「全部」中按编号搜索即可找到练习记录。

| 场景 | 试一试 |
| --- | --- |
| C01 · 纠正错标 | 「下单三天还没发货怎么办？」原标为商品属性。选「物流」和「标签误选」，写下发货进度这一判断依据并提交。在「已完成」查看处理记录。 |
| C04 / C05 · 核对分歧 | 对照两条相同的优惠券请求。若分别保留不同终标，可在「质量分析」定位冲突。核实后将两条统一为「优惠」。 |
| C06 · 处理争议 | “Can I return this size?” 中尺码是背景，退货才是请求。可先写清争议点并「升级争议」，再到「争议」队列按「售后」裁决。升级只在本机登记。 |
| 时间有限 · 安排优先级 | 点「按工时排程」比较顺序处理和风险加权选择。后者用 0-1 背包算法，在预算内最大化所选记录的总权重。争议另行处理，排程不放宽交付条件。 |

## 导入自己的批次

先移除姓名、电话和真实订单号，设置复核人别名。在「导入批次」中粘贴带表头的四列表格，或选择 UTF-8 CSV。每批限 **2,000 条、1.5 MB**。仅接受以下四列，支持中英文表头和调整列序。

| 字段 | 约束 |
| --- | --- |
| `id` / 编号 | 批内唯一，最多 64 个字符 |
| `lang` / 语言 | `zh` 中文、`en` 英语、`es` 西班牙语 |
| `text` / 评论 | 非空，最多 1,000 个字符 |
| `label` / 标签 | `product` 商品属性、`promo` 优惠、`delivery` 物流、`refund` 售后、`other` 其他 |

点「检查字段并预览」，确认后导入。相同规则版本、抽检比例和相同顺序的规范化数据会复用当前存储中的已有批次。重命名不会创建副本。同文检查仅在批内进行，拆批时尽量把相同评论放在一起。

初次接入建议把一致样本抽检比例设为 **100%**。规则会标出同文异标、原标与规则不符、多意图、否定表达和无命中等情况。到「质量分析」查看改标流向与分语言抽检结果。发现系统性问题时，可将对应语言的自动通过项整组退回人工复核。

## 交付与审计

「导出与交接」始终覆盖当前整批，不受队列筛选影响。

- **交接包** 将可交付记录写入 `completed.jsonl` 和 `completed.csv`，将未决项及冲突项隔离到 `pending.csv`。
- **终版包** 需要待复核、争议和同文终标冲突全部清零。自动通过项也计入完成数，要求全量人工确认时请另核验审计记录。
- **核对数量** 用浏览器打开 `report.html`，对照 `manifest.json` 的统计。授权人员可从 `audit.jsonl` 查看操作别名、时间、依据和更正历史。CSV 面向表格查看，程序读取原文字段优先使用 JSONL。

仅处理获授权的脱敏数据。进度、数据库和导出文件均为明文。别名用于追踪操作，系统没有登录、角色权限或多人协作。请勿公开工作目录、业务文件或本机服务。

## 可选集成

- **本地模型第二意见** 仅限本机服务。先确认模型服务不会外发数据，并在 `http://127.0.0.1:11434/v1/chat/completions` 提供支持工具调用的接口。启动前将 `LABEL_MODEL` 设为本机模型名。手动请求时，[judge.py](judge.py) 发送当前评论和分类说明，允许最多两次只读 `lookup_guide` 调用。建议须给出原文引句，超时或校验失败交回人工。模型不会自动提交终标。
- **批量导入** 运行 `python batch.py first.csv second.csv`，按文件写入本机数据库，逐个输出 JSON 日志。
- **工作流** [n8n-manual.json](n8n-manual.json) 演示手动请求排程。按实际本机端口调整 URL 与 Origin。模型与 n8n 需在目标环境单独验证，项目不安装定时任务。

## 开发与验证

在仓库根目录运行。2.1 使用 `rules-2.0`。抽检、风险权重和模拟工时用于辅助判断。人工复核样本经过筛选，改标率不能推算整批错误率。[规则与测量](RULES.md) 说明了测试数据、指标和局限。

| 命令 | 用途 |
| --- | --- |
| `python -m unittest -q` | 检查规则、导入、历史兼容、事务冲突、交付、启动和入口页面 |
| `node test_checkpoint.cjs`、`node test_portable_export.cjs` | 检查独立版进度恢复与导出 |
| `python browser_test.py` | 使用 Node、Playwright 和 Edge 在临时数据库及空闲端口上检查两种模式，生成截图 |
| `python evaluate.py 10`、`python bench_engine.py` | 回放 30 条合成开发数据，测量 2,000 条数据的内存算法耗时 |
| `python build_ui.py` | 修改 `layout.html.in`、`ui.css`、`ui.js` 或 `portable*.js` 后重新生成 `index.html` 和兼容入口 `layout.html` |
| `python package_local.py` | 按清单生成本地 ZIP 与单文件网页，检查解压副本，排除工作数据库 |

本项目使用 AI 辅助开发。内置练习和回放数据均为合成数据，实际效果需在获授权的独立样本上评估。
