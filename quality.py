"""Offline triage for live commerce. No network calls or probabilistic claims."""
import csv
import hashlib
import io
import re
import unicodedata
from collections import defaultdict

VERSION = "rules-2.0"
LABEL_NAMES = {
    "product": "商品属性", "promo": "优惠", "delivery": "物流",
    "refund": "售后", "other": "其他",
}
LABELS = list(LABEL_NAMES)
LANGS = ("zh", "en", "es")
COLUMNS = ("id", "lang", "text", "label")
MAX_ROWS = 2000
MAX_TEXT = 1000
MAX_ID = 64
_HEADERS = {
    "编号": "id", "样本编号": "id", "样本id": "id", "语言": "lang",
    "评论": "text", "评论内容": "text", "文本": "text",
    "标签": "label", "原标签": "label",
}
_LABELS = {v: k for k, v in LABEL_NAMES.items()}
_LANGS = {"中文": "zh", "英文": "en", "英语": "en", "西语": "es", "西班牙语": "es"}


def normalize(text):
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def _header(fields):
    keys = []
    for field in fields:
        name = normalize(field)
        key = _HEADERS.get(name, name)
        if key in keys:
            raise ValueError(f"第 1 行表头 {key[:32]} 重复，请仅保留一列")
        if key not in COLUMNS:
            raise ValueError(f"第 1 行第 {len(keys)+1} 列表头无效，仅支持 id、lang、text、label")
        keys.append(key)
    missing = [k for k in COLUMNS if k not in keys]
    if missing:
        raise ValueError("第 1 行表头缺少 " + ", ".join(missing))
    return keys


def _clean_row(record, line, seen):
    for key in COLUMNS:
        v = record[key]
        if not v:
            raise ValueError(f"第 {line} 行 {key} 不能为空")
        if "\ufffd" in v or re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ud800-\udfff]", v):
            raise ValueError(f"第 {line} 行 {key} 含异常字符，请检查 UTF-8 编码")
    key = record["id"]
    if len(key) > MAX_ID or re.search(r"[\r\n\t]", key):
        raise ValueError(f"第 {line} 行 id 须为单行且最多 {MAX_ID} 个字符")
    if key in seen:
        raise ValueError(f"第 {line} 行 id 与第 {seen[key]} 行重复")
    seen[key] = line
    if len(record["text"]) > MAX_TEXT:
        raise ValueError(f"第 {line} 行 text 超过 {MAX_TEXT} 个字符")
    lang = normalize(record["lang"])
    label = normalize(record["label"])
    record["lang"] = _LANGS.get(lang, lang)
    record["label"] = _LABELS.get(label, label)
    if record["lang"] not in LANGS:
        raise ValueError(f"第 {line} 行 lang 需为 zh、en 或 es")
    if record["label"] not in LABELS:
        raise ValueError(f"第 {line} 行 label 需为 " + "、".join(LABELS))
    return record


def parse(raw):
    """Validate the whole UTF-8 text before handing any row to storage."""
    if not isinstance(raw, str):
        raise ValueError("请提交 UTF-8 编码的 CSV 文本")
    if "\0" in raw:
        line = raw[:raw.index("\0")].count("\n") + 1
        raise ValueError(f"第 {line} 行含异常字符，请检查 UTF-8 编码")
    reader = csv.reader(io.StringIO(raw.lstrip("\ufeff"), newline=""), strict=True)
    items, seen = [], {}
    try:
        header = _header(next(reader, []))
        while True:
            line = reader.line_num + 1
            values = next(reader, None)
            if values is None:
                break
            if not values:
                continue
            if len(values) != len(header):
                raise ValueError(f"第 {line} 行需要 4 列，实际 {len(values)} 列。含逗号的评论请加英文双引号")
            if len(items) >= MAX_ROWS:
                raise ValueError(f"第 {line} 行超出上限，每批最多 {MAX_ROWS} 条记录")
            record = {k: v.strip() for k, v in zip(header, values)}
            items.append(_clean_row(record, line, seen))
    except csv.Error as exc:
        raise ValueError(f"第 {reader.line_num} 行附近 CSV 解析失败，请检查引号及字段长度") from exc
    if not items:
        raise ValueError("未找到评论，请在表头后添加数据")
    return items


# Bound Latin words without insisting on whitespace between Chinese and English.
# \b alone misses mixed text such as “查tracking号”. Unbounded "size" fires on "resize".
_LATIN = r"a-z0-9_À-ÖØ-öø-ÿĀ-ſ"


def _pattern(cjk, latin):
    # Inputs were casefolded by normalize(). Restrict the Latin path to its
    # possible first letters to avoid trying every English word on every CJK glyph.
    return re.compile(rf"(?:{cjk})|(?=[a-z])(?<![{_LATIN}])(?:{latin})(?![{_LATIN}])")


RULES = {
    "product": _pattern(
        r"尺码|尺寸|成分|材质|颜色|面料|色号|规格",
        r"sizes?|sizing|materials?|colou?rs?|ingredients?|fabric|tallas?|colores|colorido|materiales|ingredientes|tejido",
    ),
    "promo": _pattern(
        r"优惠券|优惠|折扣|满减|打折|领券|折扣码|促销|券",
        r"discounts?|coupons?|promos?|promotions?|vouchers?|descuentos?|cup[oó]n|cupones|ofertas?|promoci[oó]n|promociones",
    ),
    "delivery": _pattern(
        r"发货|物流|配送|运费|到货|快递|包邮|包裹|运单|签收",
        r"ships?|shipping|shipped|tracking|delivery|deliveries|postage|parcels?|packages?|env[ií]os?|entregas?|paquetes?|rastreo|rastrear|seguimiento",
    ),
    "refund": _pattern(
        r"退货|退款|换货|退换|退钱|退回|退费",
        r"refunds?|refunded|returns?|returning|exchanges?|devoluci[oó]n|devoluciones|reembolsos?|devolver",
    ),
}
NEGATION = _pattern(
    r"不想|不要|不用|无需|不是|别给|不需要|并非|不打算|没要求|不考虑",
    r"no|not|never|nunca|sin|tampoco|cannot|(?:do|does|did|wo|is|are|ca|would|could|should)n['’]t",
)
_EXPLANATIONS = {
    "conflict": "同一评论存在不同原标签。对照关联样本，按同一标准判断主诉求。",
    "ambiguous": "同时涉及多个意图。区分用户正在请求的操作和背景信息。",
    "negation": "命中了否定词。检查用户是否否认了某个操作，避免仅按关键词改标。",
    "unknown": "未找到明确的领域关键词。阅读完整评论，不能仅凭未命中就标为其他。",
    "mismatch": "命中的意图与原标签不一致。确认关键词是否指向用户的实际诉求。",
    "audit": "原标签和规则一致，进入稳定抽检。独立判断，检查规则是否遗漏上下文。",
    "pass": "单一意图与原标签一致，未触发其他风险条件。自动通过不代表人工确认。",
}


def _surface(text, match):
    """Use the original substring for evidence even after case/width folding."""
    if not match:
        return None
    raw = " ".join(text.split())
    start, end = match.span()
    if normalize(raw[start:end]) == match.group():
        return raw[start:end]
    # NFKC may expand ligatures or combine code points. Never fabricate a quote.
    for word in re.finditer(r"\S+", text):
        if match.group() in normalize(word.group()):
            return word.group()
    return text


def _bucket(key):
    return int(hashlib.sha256(key.encode()).hexdigest(), 16) % 100


def _group_key(text):
    # Ignore closing punctuation common in repeated chat posts, not internal
    # punctuation. Keep punctuation-only posts distinct.
    return text.rstrip(" !?。…~") or text


def _reason(hits, original, conflict, negation, sampled):
    if conflict:
        return "conflict"
    if len(hits) > 1:
        return "ambiguous"
    if not hits:
        return "unknown"
    if negation:
        return "negation"
    if original not in hits:
        return "mismatch"
    return "audit" if sampled else "pass"


def triage(items, sample=10, guard=True):
    """Return per-row dispositions. guard=False replays the frozen v1 baseline."""
    if type(sample) is not int or not 0 <= sample <= 100:
        raise ValueError("抽检比例需为 0–100 的整数")
    items = list(items)
    if not guard:
        yield from _legacy(items, sample, guard=False)
        return
    groups = defaultdict(lambda: defaultdict(list))
    normalized = [normalize(row["text"]) for row in items]
    for row, text in zip(items, normalized):
        groups[_group_key(text)][row["label"]].append(row["id"])
    for row, text in zip(items, normalized):
        peers = groups[_group_key(text)]
        others = [ids for label, ids in peers.items() if label != row["label"]]
        hits = {k: _surface(row["text"], m) for k, p in RULES.items()
                if (m := p.search(text))}
        negation = _surface(row["text"], NEGATION.search(text))
        reason = _reason(hits, row["label"], others, negation, _bucket(row["id"]) < sample)
        suggestion = next(iter(hits)) if len(hits) == 1 and not negation else None
        explanation = _EXPLANATIONS[reason]
        if negation and reason in ("conflict", "ambiguous"):
            explanation += " 留意否定词，排除被否认的意图。"
        yield dict(row, reason=reason, evidence=hits, suggestion=suggestion,
                   final=row["label"] if reason == "pass" else None, version=VERSION,
                   negation=negation, explanation=explanation,
                   related_ids=[i for ids in others for i in ids[:5]][:5],
                   related_count=sum(map(len, others)))


# Frozen historical policies are only for controlled regression comparisons.
_LEGACY = {
    "product": "尺码|成分|材质|颜色|size|material|color|talla|colorido",
    "promo": "优惠|折扣|券|满减|discount|coupon|promo|descuento|cupón",
    "delivery": "发货|物流|配送|运费|到货|shipping|tracking|delivery|envío|entrega",
    "refund": "退货|退款|换货|refund|return|exchange|devolución|reembolso",
}
_NEG_11 = re.compile(r"不想|不要|不用|无需|不是|别给|\b(no|not|never|don't|don't want|sin)\b")


def _legacy(items, sample, guard):
    groups = defaultdict(set)
    for row in items:
        groups[normalize(row["text"])].add(row["label"])
    for row in items:
        text = normalize(row["text"])
        hits = {k: m.group() for k, p in _LEGACY.items() if (m := re.search(p, text))}
        suggestion = next(iter(hits)) if len(hits) == 1 else None
        neg = guard and suggestion == row["label"] and _NEG_11.search(text)
        reason = _reason(hits, row["label"], len(groups[text]) > 1, neg, _bucket(row["id"]) < sample)
        yield dict(row, reason=reason, evidence=hits,
                   suggestion=None if reason == "negation" else suggestion,
                   final=row["label"] if reason == "pass" else None,
                   version="rules-1.1" if guard else "rules-1.0")
