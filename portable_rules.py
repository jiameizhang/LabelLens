"""Serialize the offline engine's shared rules at UI build time."""
import json
from pathlib import Path
import quality


# Pin Unicode 15.0 for reproducible HTML across Python runtimes. Generated
# once with {c:c.casefold() for c in map(chr,range(0x110000)) if c!=c.casefold()}.
CASEFOLD = json.loads(Path(__file__).with_name("casefold.json").read_text("utf8"))


def portable_rules():
    return {
        "version": quality.VERSION,
        "columns": list(quality.COLUMNS),
        "headers": quality._HEADERS,
        "languages": list(quality.LANGS),
        "langAliases": quality._LANGS,
        "labels": quality.LABELS,
        "labelAliases": quality._LABELS,
        "maxRows": quality.MAX_ROWS,
        "maxText": quality.MAX_TEXT,
        "maxId": quality.MAX_ID,
        "keywords": {k: v.pattern for k, v in quality.RULES.items()},
        "negative": quality.NEGATION.pattern,
        "explanations": quality._EXPLANATIONS,
        "casefold": CASEFOLD,
    }
