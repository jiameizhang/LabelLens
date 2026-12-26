"""Build a self-contained offline handoff from one immutable batch snapshot."""
import csv
import hashlib
import io
import json
import unicodedata
import zipfile
from collections import Counter, defaultdict
from datetime import datetime, timezone
from html import escape

from quality import LABELS, LABEL_NAMES, _group_key, normalize


REASONS = {"conflict": "同文异标", "ambiguous": "多意图", "mismatch": "标签冲突",
           "unknown": "无规则命中", "negation": "否定表达", "audit": "一致抽检",
           "pass": "规则通过"}
LANG_NAMES = {"zh": "中文", "en": "英语", "es": "西班牙语"}


def _csv_cell(value):
    """Escape formulas even after leading whitespace, BOM or format controls."""
    s = "" if value is None else str(value)
    for ch in s:
        if ch.isspace() or unicodedata.category(ch) in ("Cf", "Cc"):
            continue
        if unicodedata.normalize("NFKC", ch).startswith(("=", "+", "-", "@")):
            return "'" + s
        break
    return s


def _csv(fields, rows):
    buf = io.StringIO(newline="")
    writer = csv.writer(buf, quoting=csv.QUOTE_ALL)
    writer.writerow(fields)
    for row in rows:
        writer.writerow(_csv_cell(row.get(key)) for key in fields)
    return buf.getvalue().encode("utf-8-sig")


def _jsonl(rows):
    try:
        return "".join(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n"
                       for row in rows).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise ValueError("审计记录含无法导出的值，请检查数据") from exc


def _status(row):
    if row.get("handoff") in ("reconcile", "escalate", "reopen") or not row.get("final"):
        return "pending"
    if row.get("reviewed_at"):
        return "human"
    # Fail closed if a partial update left a provisional label on a queued row.
    return "auto" if row["reason"] == "pass" and row["label"] == row["final"] else "pending"


def _classify(rows):
    """Keep the audit snapshot intact and quarantine contradictory decisions."""
    seen = set()
    grouped = defaultdict(set)
    classified = []
    for line, row in enumerate(rows, 1):
        if not isinstance(row, dict) or not all(
                isinstance(row.get(k), str) and row[k].strip()
                for k in ("id", "text", "lang", "label", "reason")):
            raise ValueError(f"第 {line} 条记录缺少导出必需的字段")
        if row["id"] in seen:
            raise ValueError(f"第 {line} 条记录的 ID 重复")
        seen.add(row["id"])
        if row["label"] not in LABELS or row.get("final") not in [None, "", *LABELS]:
            raise ValueError(f"第 {line} 条记录的标签无效")
        key = _group_key(normalize(row["text"]))
        if row.get("escalated"):
            action = "escalate"
        elif row.get("reopened"):
            action = "reopen"
        else:
            action = "review"
            if row.get("final"):
                grouped[key].add(row["final"])
        classified.append((key, dict(row, handoff=action)))
    for key, row in classified:
        if row["handoff"] == "review" and row.get("final") and len(grouped[key]) > 1:
            row["handoff"] = "reconcile"
    return [row for _, row in classified]


def _split(rows):
    completed, pending = [], []
    for row in rows:
        if _status(row) == "pending":
            pending.append(row)
        else:
            completed.append(dict(id=row["id"], lang=row["lang"],
                                  text=row["text"], label=row["final"]))
    return completed, pending


def _counts(rows):
    counts = Counter(_status(row) for row in rows)
    changed = sum(_status(r) == "human" and r["label"] != r["final"] for r in rows)
    return dict(total=len(rows), pending=counts["pending"], auto=counts["auto"],
                human=counts["human"], changed=changed,
                complete=counts["auto"] + counts["human"])


def _by(rows, key):
    groups = defaultdict(list)
    for row in rows:
        groups[row[key]].append(row)
    return {value: _counts(items) for value, items in sorted(groups.items())}


def _percent(n, total):
    return f"{n / total:.1%}" if total else "—"


def _table(headers, lines):
    heading = "".join(f"<th scope='col'>{escape(h)}</th>" for h in headers)
    entries = []
    for line in lines:
        cells = "".join(f"<td>{escape(str(v))}</td>" for v in line)
        entries.append(f"<tr>{cells}</tr>")
    if not entries:
        return "<p>本批暂未记录人工改标。</p>"
    return (f"<div class='table'><table><thead><tr>{heading}</tr></thead>"
            f"<tbody>{''.join(entries)}</tbody></table></div>")


def _summary(groups, name, titles):
    headers = [name, "总量", "待复核", "自动通过", "人工已审", "人工改标", "人工改标率"]
    ordered = sorted(groups.items(), key=lambda item: -item[1]["pending"])
    return _table(headers, (
        [titles.get(k, k), g["total"], g["pending"], g["auto"], g["human"],
         g["changed"], _percent(g["changed"], g["human"])] for k, g in ordered))


def _report(meta, rows):
    counts = meta["counts"]
    languages = _summary(meta["languages"], "语言", LANG_NAMES)
    reasons = _summary(meta["reasons"], "触发原因", REASONS)
    changes = Counter((r["label"], r["final"], str(r.get("category") or "未填写"))
                      for r in rows if _status(r) == "human" and r["label"] != r["final"])
    transfers = _table(["原标签", "最终标签", "复核归因", "件数"], (
        [LABEL_NAMES.get(src, src), LABEL_NAMES.get(dst, dst), category, n]
        for (src, dst, category), n in changes.most_common()))
    pending, human = counts["pending"], counts["human"]
    changed = counts["changed"]
    holds = meta["holds"]
    status = "部分完成" if pending else "复核队列已清空"
    if holds["reconcile"]:
        status = "同文终标冲突待处理"
    if pending:
        recommendation = (f"待统一终标 {holds['reconcile']} 条，已升级 {holds['escalate']} 条，"
                          f"重开 {holds['reopen']} 条，常规待审 {holds['review']} 条。"
                          "先按 ID 统一冲突标签，由专家裁决升级件，再分派剩余工作。"
                          "这些记录均已从已完成数据中排除。处理后请重新导出整批。")
    else:
        recommendation = "建议随机抽查自动通过项，核对规则版本和标签含义后再接收本批数据。"
    versions = escape("、".join(meta["versions"]))
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>LabelLens · 批次质检报告</title>
<style>
*{{box-sizing:border-box}}body{{margin:auto;max-width:1000px;padding:32px;color:#17324a;
font:15px/1.65 system-ui,"Microsoft YaHei",sans-serif;font-variant-numeric:tabular-nums}}
header{{border-bottom:3px solid #138174;padding-bottom:16px}}
small,p{{color:#50657a}}small{{overflow-wrap:anywhere}}
h1{{font-size:28px;margin:6px 0}}h2{{font-size:19px;margin:24px 0 8px}}
section{{display:grid;grid-template-columns:repeat(4,1fr);gap:10px;margin-top:18px}}
article{{background:#eff7f5;border-radius:8px;padding:14px}}b{{color:#09665c;font-size:26px;display:block}}
.table{{overflow:auto}}table{{border-collapse:collapse;width:100%;min-width:580px}}
th,td{{padding:8px;text-align:right;border-bottom:1px solid #dae4eb;overflow-wrap:anywhere}}
th{{background:#f2f6f9;font-weight:600}}th:first-child,td:first-child{{text-align:left}}
@media(max-width:700px){{body{{padding:14px}}section{{grid-template-columns:repeat(2,1fr)}}}}
@media print{{body{{padding:0;font-size:11px}}h2{{break-after:avoid}}tr{{break-inside:avoid}}
.table{{overflow:visible}}table{{min-width:0}}}}
</style></head><body>
<header><small>LabelLens　/　QUALITY REVIEW</small>
<h1>批次质检报告 · {status}</h1>
<small>批次 {escape(meta['batch'])}　/　{versions}　/　{meta['created_utc']}</small></header>
<section>
<article>已完成 / 总量<b>{counts['complete']} / {counts['total']}</b></article>
<article>暂缓交付<b>{pending}</b></article>
<article>自动通过<b>{counts['auto']}</b></article>
<article>人工改标 / 已审<b>{changed} / {human}</b></article>
</section>
<p>{recommendation}</p>
<h2>按语言分派</h2>{languages}
<h2>复核队列与规则表现</h2>{reasons}
<p>触发原因记录初始分流结果。待复核包括暂缓交付的终标冲突。
改标率按可交付的人工改标数除以可交付的人工已审数计算，分母为零时显示“—”。</p>
<h2>人工改标流向</h2>{transfers}
<p>优先检查高频标签对，逐条回看审计记录中的证据和复核理由，确认是否需要更新标注指南。</p>
<h2>交付范围</h2>
<p>completed.jsonl 保留已完成数据的原文和最终标签，包含自动通过项。CSV 面向表格查看，已防护公式前缀。
pending.csv 包括暂缓交付的记录和操作人别名。audit.jsonl 包含原文、人员和备注，请限制访问。</p>
<p>本报告只反映当前快照。人工选择性复核存在偏差，不能由此推断整体准确率。
同文异标和重复文本需按业务规则另行确认，拆分训练集和测试集时应避免同文泄漏。</p>
</body></html>""".encode("utf-8")


def build_bundle(batch, rows):
    """Return a ZIP snapshot. Reject malformed records before writing any output."""
    if not isinstance(batch, str) or not batch.strip():
        raise ValueError("缺少批次 ID")
    rows = list(rows)
    if not rows:
        raise ValueError("空批次无法交付")
    classified = _classify(rows)
    completed, pending = _split(classified)
    holds = Counter(row["handoff"] for row in pending)
    meta = dict(schema="labellens-delivery/2", batch=batch,
                created_utc=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                versions=sorted({str(r.get("version") or "未记录") for r in rows}),
                counts=_counts(classified), languages=_by(classified, "lang"),
                reasons=_by(classified, "reason"),
                holds={k: holds[k] for k in ("reconcile", "escalate", "reopen", "review")})
    fields = ("id", "lang", "text", "label")
    files = {
        "completed.jsonl": _jsonl(completed),
        "completed.csv": _csv(fields, completed),
        "pending.csv": _csv(fields + ("reason", "suggestion", "reopened", "version",
                                     "handoff", "escalated", "reviewer", "category", "stamp"), pending),
        "audit.jsonl": _jsonl(rows),
        "report.html": _report(meta, classified),
    }
    meta["sha256"] = {name: hashlib.sha256(data).hexdigest() for name, data in files.items()}
    files["manifest.json"] = json.dumps(meta, ensure_ascii=False, indent=2).encode("utf-8")
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return buffer.getvalue()
