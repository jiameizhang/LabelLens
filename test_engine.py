"""Rule, import, replay and optimization tests using synthetic rows only."""
from itertools import combinations
import unittest
from unittest.mock import patch

import evaluate
from quality import VERSION, MAX_ROWS, parse, triage


def item(text, label="delivery", lang="en", key="ID"):
    return dict(id=key, lang=lang, label=label, text=text)


def classify(text, label="delivery", **kw):
    return next(triage([item(text, label, **kw)], sample=0))


class Intake(unittest.TestCase):
    def test_reordered_bom_and_quoted_comma(self):
        rows = parse('\ufeffLaBel, text, ID ,LANG\r\nPROMO,"coupon, please",X1,EN\r\n')
        self.assertEqual(rows, [item("coupon, please", "promo", key="X1")])

    def test_local_headers(self):
        self.assertEqual(parse("语言,标签,编号,评论\n中文,售后,001,我要退款"),
                         [item("我要退款", "refund", "zh", "001")])

    def test_invalid_inputs(self):
        for raw, pattern in [
            ("id,text,lang,语言", "lang 重复"),
            ("id,text,lang", "缺少 label"),
            ("id,text,lang,label\nX,,en,product", "第 2 行 text"),
            ("id,text,lang,label\nX,a,de,delivery", "第 2 行 lang"),
            ("id,text,lang,label\nX,a,en,new", "第 2 行 label"),
            ("id,text,lang,label\nX,a,en,delivery,d", "实际 5 列"),
            ('id,text,lang,label\nX,"oops,en,refund', "解析失败"),
            ("id,text,lang,label\nX,ab\x00cd,en,promo", "异常字符"),
            ("id,text,lang,label\nX,"+"a"*1001+",en,promo", "第 2 行 text 超过"),
            ('id,text,lang,label\nX,"start\nend",en,promo\n\nX,ok,en,promo', "第 5 行 id 与第 2 行"),
        ]:
            with self.subTest(raw=raw[:60]), self.assertRaisesRegex(ValueError, pattern):
                parse(raw)

    def test_maximum_batch(self):
        raw = "id,text,lang,label\n"+"".join(f"{i},size,en,product\n" for i in range(MAX_ROWS))
        self.assertEqual(len(parse(raw)), MAX_ROWS)
        with self.assertRaisesRegex(ValueError, "超出上限"):
            parse(raw+"extra,size,en,product\n")


class IntentGuard(unittest.TestCase):
    def test_no_substring_false_pass(self):
        for text in ("resize", "discoloration", "friendship", "compromoter",
                     "overtracking", "prepaid_returning2", "intercambiocolor"):
            with self.subTest(text=text):
                self.assertEqual(classify(text)["reason"], "unknown")

    def test_bilingual_evidence(self):
        for text, label, token in [
            ("查TRACKING号", "delivery", "TRACKING"),
            ("¿Dónde está mi ENVÍO?", "delivery", "ENVÍO"),
            ("ＤＩＳＣＯＵＮＴ!", "promo", "ＤＩＳＣＯＵＮＴ"),
            ("¿Aceptan cupones?", "promo", "cupones"),
            ("这件有其它尺码吗？", "product", "尺码"),
        ]:
            row = classify(text, label)
            self.assertEqual(row["evidence"][label], token)
            self.assertIn(token, text)
            self.assertEqual(row["reason"], "pass")

    def test_negative_overrides_agreement_and_mismatch(self):
        for text in ("I don’t want a refund", "No quiero devolución", "不需要退款", "Never return"):
            for label in ("refund", "product"):
                row = classify(text, label)
                self.assertEqual(row["reason"], "negation")
                self.assertTrue(row["negation"])
                self.assertIsNone(row["suggestion"])
                self.assertIsNone(row["final"])

    def test_overlap(self):
        row = classify("无需退款，请查物流")
        self.assertEqual(row["reason"], "ambiguous")
        self.assertEqual(row["negation"], "无需")
        self.assertIn("否定", row["explanation"])
        self.assertIsNone(row["suggestion"])

    def test_conflict_context(self):
        rows = [item("ＳｉＺＥ？！", "product", key="p")]
        rows += [item("Size", "other", key=str(i)) for i in range(9)]
        actual = list(triage(iter(rows)))
        self.assertEqual(actual[0]["related_count"], 9)
        self.assertEqual(actual[0]["related_ids"], ["0", "1", "2", "3", "4"])
        self.assertEqual(actual[-1]["related_ids"], ["p"])
        self.assertTrue(all(r["reason"] == "conflict" and not r["final"] for r in actual))

    def test_audit_and_sampling_limits(self):
        self.assertEqual(next(triage([item("shipping")], 100))["reason"], "audit")
        for sample in (-1, 101, 1.1, True):
            with self.assertRaises(ValueError):
                list(triage([item("shipping")], sample))


class Replay(unittest.TestCase):
    def test_no_gold_leakage(self):
        original = evaluate.plan

        def verify(rows, minutes):
            self.assertTrue(all("gold" not in r for r in rows))
            return original(rows, minutes)

        with patch.object(evaluate, "plan", side_effect=verify):
            report = evaluate.replay()
        self.assertEqual(report["version"], VERSION)
        self.assertEqual(sum(report["confusion"].values()), 30)

    def test_frozen_baselines(self):
        for version, n, missed, fifo, opt in [
            ("rules-1.0", 20, 3, 5, 8), ("rules-1.1", 24, 0, 5, 9),
        ]:
            result = evaluate.replay(version=version)
            summary = result["summary"]["all"]
            self.assertEqual(summary["queue"], n)
            self.assertEqual(len(summary["missed"]), missed)
            self.assertEqual(result["strategies"]["fifo"]["captured"], fifo)
            self.assertEqual(result["strategies"]["optimized"]["captured"], opt)

    def test_optimizer_against_exhaustive_search(self):
        reasons = list(evaluate.WEIGHTS)
        rows = [dict(id=i, reason=k) for i, k in enumerate(reasons)]
        rows.append(dict(id="already-reviewed", reason="mismatch", final="delivery"))
        for minutes in range(11):
            answer = evaluate.plan(rows, minutes)
            stats = answer["stats"]["optimized"]
            best = max(sum(evaluate.WEIGHTS[k] for k in subset)
                       for n in range(len(reasons)+1)
                       for subset in combinations(reasons, n)
                       if sum(evaluate.MINUTES[k] for k in subset) <= minutes)
            self.assertLessEqual(stats["minutes"], minutes)
            self.assertEqual(stats["score"], best)
            self.assertNotIn("already-reviewed", answer["optimized"])
            self.assertEqual(stats["count"], len(set(answer["optimized"])))

    def test_reopened_auto_pass(self):
        rows = [
            dict(id="a", reason="mismatch"),
            dict(id="b", reason="pass", final="delivery", reviewed_at="today", reopened=True),
            dict(id="c", reason="pass", final="product"),
            dict(id="d", reason="mismatch", escalated=True),
        ]
        answer = evaluate.plan(rows, 1)
        self.assertEqual(answer["optimized"], ["b"])
        self.assertEqual(answer["fifo"], ["a"])
        self.assertEqual(answer["stats"]["optimized"]["minutes"], 1)
        self.assertEqual(evaluate.plan(rows, 10)["optimized"], ["a", "b"])
