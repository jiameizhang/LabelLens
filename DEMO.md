# LabelLens 2.1 现场操作

直播评论已经有原始标签，质检人员需要找出错标和分歧，判断哪些记录适合交付。双击 `index.html` 或 `LabelLens-2.1.html`，用 Edge 打开。先看首页的业务说明，再点顶部「操作 SOP」了解标签边界和指标口径。以下编号来自内置合成练习批次。

## 三个决定

1. **纠正误标。** 点 C01「下单三天还没发货怎么办？」。原标是商品属性。选「物流」和「标签误选」，依据写「用户追问发货进度」，提交。到「已完成」查看处理记录。人工决定可以更正，自动通过项须先重开复核。
2. **统一口径。** C04 与 C05 都在问「有优惠券吗」，原标却不一样。点关联编号对照，按同一标准判「优惠」。同文终标冲突会列在「质量分析」，解决前无法导出终版。
3. **处理争议。** C06 的 “Can I return this size?” 中，size 说明背景，return 才是请求，应选「售后」。若要演练仲裁，可先写下争议点并点「升级争议」，再进入「争议」队列填入裁决依据。升级仅登记，不会给他人发消息。

## 时间有限时如何验收

- 点「按工时排程」，输入可用分钟数并点「比较策略」。对照顺序处理与风险加权所选任务。风险权重和工时均为预设值。点「退出排程」恢复完整队列。
- 在「质量分析」查看一致样本抽检和不同语言的改标情况。发现系统性问题时，可将该语言仍自动通过的记录整组退回人工。操作前核对数量，预留复核时间。
- 在「导出与交接」下载交接包，解压后用浏览器打开 `report.html` 查看暂缓原因。待复核、争议和同文终标冲突均清零后，下载终版包。详见[交付说明](DELIVERY.md)。

## 换成自己的批次

选择「导入批次」，粘贴含表头的四列脱敏数据或选择 UTF-8 CSV。首次试用建议将一致样本抽检比例设为 100%。独立版关闭前逐批「保存进度」，下次仅恢复自己保存的可信明文文件。需要长期存储时，请在导入前从 `start.cmd` 打开本机服务。两种模式独立，详见[启动与恢复](START.md)。

## English walkthrough

Open `index.html` or `LabelLens-2.1.html` in Edge. Review the shipping request in C01, compare the conflicting original labels in C04 and C05, and explain why C06 is a return request. Try the time budget planner and inspect the handoff report. Final delivery requires no open reviews, pending disputes or conflicting final labels for equivalent text.

For your own batch, paste four columns with headers `id`, `lang`, `text`, `label` or import UTF-8 CSV. Use approved, de-identified data only. In standalone mode, save a plaintext progress file before closing the tab. Restore only trusted files. For persistent SQLite storage, start the local service before importing. The modes have separate storage. This single-workstation tool has no user accounts or shared editing.
