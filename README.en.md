# LabelLens 2.1 · Annotation QA for live commerce

[简体中文](README.md) · **English** · [Standalone HTML](https://github.com/jiameizhang/LabelLens/releases/download/v2.1.0/LabelLens-2.1.html) · [Full ZIP](https://github.com/jiameizhang/LabelLens/releases/download/v2.1.0/LabelLens-2.1.zip) · [Release and checksums](https://github.com/jiameizhang/LabelLens/releases/tag/v2.1.0) · [Walkthrough](DEMO.md)

Two reviewers label the same coupon question differently. Both rows look complete. Should either enter the training set? LabelLens links matching comments, records the reasoning behind each correction and **blocks final export while equivalent text has conflicting labels within a batch**.

Use it on one workstation to check existing, single-intent annotations in **Chinese, English and Spanish**. The interface is in Chinese. The steps below include the button labels. The built-in practice batch is synthetic. The core workflow runs locally without a model.

![Review queue, highlighted evidence and decision controls](desktop.png)

[Standalone view](standalone.png) · [Narrow screen](mobile.png) · [Rules and evaluation](RULES.md) · [Delivery guide](DELIVERY.md) · [Pilot checklist](ROADMAP.md)

## Start here

**Browser only.** Open the [standalone HTML file](https://github.com/jiameizhang/LabelLens/releases/download/v2.1.0/LabelLens-2.1.html) or a local copy of `index.html` in Edge or Chrome. Look for **独立版** in the header. If a preview shows source code or a startup message, open the complete file locally with JavaScript enabled.

**Persistent SQLite storage.** Use Python 3.10+ with standard-library SQLite. Clone the repository or extract the [main branch ZIP](https://github.com/jiameizhang/LabelLens/archive/refs/heads/main.zip) into a writable directory.

```sh
git clone https://github.com/jiameizhang/LabelLens.git
cd LabelLens
```

On Windows, double-click [start.cmd](start.cmd). On macOS or Linux, run `python3 launcher.py`. Open the loopback URL shown in the terminal and check for **本机服务**. Keep the terminal open until you finish, then press Ctrl+C.

| Mode | Resume work |
| --- | --- |
| Standalone | The tab can temporarily retain committed decisions. Before closing it, use **保存进度** for each imported batch. Next time, choose **恢复进度**, select your trusted `.llprogress.json` and check the counts. Practice batches have no downloadable checkpoint. |
| Local service | Committed decisions go to `reviews.sqlite` beside `app.py`. Restart from the same directory. Stop the service before backing up the database. |

Choose a mode before importing. Storage is separate. Drafts are excluded from saved progress. Handoff ZIPs and audit JSON cannot restore a session.

## Try the practice batch

Read the built-in guide under **操作 SOP**. Return to **质检工作台** and search by ID under **全部**.

1. **C01** asks when an order will ship. Change the product label to **物流** (shipping), select **标签误选** (incorrect label), add a reason and submit. Review the history under **已完成**.
2. **C04 and C05** ask the same coupon question. Compare their original labels. If you retain conflicting decisions, **质量分析** flags both rows. Correct both to **优惠** (promotion).
3. **C06** asks “Can I return this size?” Size supplies context. The request concerns a return. Try **升级争议** with a note, then resolve it under **争议** as **售后**. Escalation creates a local record without sending a notification.
4. Choose **按工时排程** to compare queue order with a 0–1 knapsack planner that maximizes total priority weight within a time budget. The weights and durations are assumptions. Disputes stay separate.

## Review a batch

Set a reviewer alias. Under **导入批次**, paste a spreadsheet with headers or import UTF-8 CSV. Include exactly four columns in any order, up to **2,000 rows and 1.5 MB** per batch.

| Header | Values |
| --- | --- |
| `id` | Unique within the batch, up to 64 characters |
| `lang` | `zh`, `en`, `es` |
| `text` | Nonempty comment, up to 1,000 characters |
| `label` | `product` (item details), `promo` (deals), `delivery` (shipping), `refund` (returns, exchanges, refunds), `other` |

Preview with **检查字段并预览** and confirm with **确认导入**. Matching normalized rows in the same order, rule version and sampling rate reuse an existing batch within the current store. Keep duplicate comments in the same batch.

For a first pilot, consider reviewing 100% of rule–label agreements. Check disagreements, negation, mixed intents and unmatched comments. Inspect corrections by language under **质量分析**. If an issue recurs, return all remaining automatic passes in that language to manual review. Correction rates in a selected queue cannot estimate the overall error rate.

## Audit and export

**导出与交接** covers the entire batch regardless of filters. **下载交接包** separates eligible rows in `completed.jsonl` and `completed.csv` from held rows in `pending.csv`. To enable **下载终版包**, complete every review, resolve all disputes and reconcile conflicting final labels.

Open `report.html` and reconcile counts with `manifest.json`. Check `audit.jsonl` for reviewer aliases, timestamps, notes and revisions. Eligible rows can include automatic passes. Verify human review separately if required.

Use authorized, de-identified data only. Checkpoints, databases and exports contain plaintext. There are no accounts, access controls or shared editing. Keep the service on `127.0.0.1` and keep working files private.

## Optional integrations and development

- **Local second opinion.** Before starting the service, set `LABEL_MODEL` to a model available at `http://127.0.0.1:11434/v1/chat/completions`. Verify tool calling and data handling first. Clicking **本地模型第二意见** sends the current comment and classification instructions. [judge.py](judge.py) allows up to two read-only `lookup_guide` calls and checks for verbatim evidence. Failures return to human review. The model cannot submit a decision.
- **Batch tools.** `python batch.py first.csv second.csv` imports files into SQLite with per-file JSON logs. [n8n-manual.json](n8n-manual.json) demonstrates a manual planning request. Match the URL and Origin to your local port. Validate both integrations in your environment.
- **Checks.** Run `python -m unittest -q`, `node test_checkpoint.cjs` and `node test_portable_export.cjs` from the repository root. `python browser_test.py` uses Node, Playwright, Edge and a temporary database.
- **Build.** After editing `layout.html.in`, `ui.css`, `ui.js` or `portable*.js`, run `python build_ui.py`. Use `python package_local.py` for a local ZIP and standalone HTML.

Version 2.1 uses `rules-2.0`. Development used AI assistance. The synthetic replay in `python evaluate.py 10` and the timing benchmark in `python bench_engine.py` support development. Evaluate accuracy and review time on independent data before operational use.
