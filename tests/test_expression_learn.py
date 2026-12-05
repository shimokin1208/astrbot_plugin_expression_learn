"""Core behavior, including the archive format used in daily review."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from core.burst import BurstBuffer
from core.archive import parse_archive, render_archive
from core.commands import parse_command
from core.correct import apply_feedback, apply_forbid, feedback_kind
from core.fingerprint import analyze, classify_message
from core.inject import render_injection, select_rules
from core.learn import apply_learning, extract_json
from core.ops import handle_command, import_text
from core.profile import add_sample, make_rule, new_profile, upsert_rule
from core.review_board import apply_review, import_archive, list_profiles, profile_detail
from core.similarity import same_pattern
from core.store import Store

ARCHIVE = Path("/workspace/attachments/pasted-text.txt")


class ArchiveTests(unittest.TestCase):
    def test_parse_real_archive(self):
        if not ARCHIVE.exists():
            self.skipTest("sample archive not in the workspace")
        text = ARCHIVE.read_text(encoding="utf-8")
        profile = parse_archive(text, user_id="2559099352", user_name="霜瑾")
        self.assertEqual(profile["title"], "十六")
        self.assertEqual(profile["gear"], "affectionate")
        self.assertIn("温柔", profile["style_tags"])
        approved = [item for item in profile["rules"] if item["state"] == "approved"]
        pending = [item for item in profile["rules"] if item["state"] == "pending"]
        rejected = [item for item in profile["rules"] if item["state"] == "rejected"]
        self.assertEqual(len(approved), 66)
        self.assertEqual(len(pending), 20)
        self.assertEqual(len(rejected), rejected_count(text))
        self.assertEqual(profile["claimed_counts"]["pending"], 47)
        self.assertEqual(approved[0]["pattern"], "你要学会把想法藏起来")
        self.assertEqual(approved[0]["intent"], "boundary")
        self.assertEqual(approved[1]["kind"], "grammar")
        self.assertTrue(profile["samples"])
        self.assertEqual(profile["scene_rules"][0]["scene"], "casual")
        self.assertIn("叠词", profile["scene_rules"][0]["instruction"])
        again = parse_archive(render_archive(profile), user_id="2559099352")
        self.assertEqual(len([item for item in again["rules"] if item["state"] == "approved"]), 66)

    def test_import_replaces_rules_but_keeps_chat_id(self):
        if not ARCHIVE.exists():
            self.skipTest("sample archive not in the workspace")
        profile = new_profile("qq-1", "瑾")
        add_sample(profile, "旧样本，不该单独留着如果被覆盖")
        reply = import_text(profile, ARCHIVE.read_text(encoding="utf-8"))
        self.assertEqual(profile["user_id"], "qq-1")
        self.assertIn("已采纳 66", reply)
        self.assertEqual(profile["title"], "十六")


class LearningTests(unittest.TestCase):
    def test_ungrounded_signal_is_dropped(self):
        profile = new_profile("u")
        add_sample(profile, "发我一下表情包，要我感兴趣那种")
        payload = {
            "style_tags": ["干脆"],
            "gear": "plain",
            "signals": [
                {
                    "kind": "style",
                    "scene": "request",
                    "intent": "request",
                    "situation": "让对方找东西时",
                    "pattern": "发我一下____，要我感兴趣那种",
                    "instruction": "先说动作，再补自己想要的那种。",
                    "avoid": "正经排障时别用。",
                    "confidence": 0.8,
                    "evidence_quotes": ["发我一下表情包，要我感兴趣那种"],
                },
                {
                    "kind": "style",
                    "situation": "编的",
                    "pattern": "今天月亮真圆啊",
                    "instruction": "没有依据",
                    "avoid": "",
                    "confidence": 0.9,
                    "evidence_quotes": ["今天月亮真圆啊"],
                },
            ],
        }
        stats = apply_learning(profile, payload, ["发我一下表情包，要我感兴趣那种"])
        self.assertEqual(stats["added"], 1)
        self.assertEqual(stats["dropped"], 1)
        self.assertEqual(profile["rules"][0]["state"], "pending")
        self.assertEqual(profile["style_tags"], ["干脆"])

    def test_rejected_pattern_is_not_revived(self):
        profile = new_profile("u")
        sample = "你自己读读有没有逻辑？"
        add_sample(profile, sample)
        dead = make_rule(situation="逻辑不通", pattern="你自己读读有没有逻辑？", state="rejected")
        upsert_rule(profile, dead)
        stats = apply_learning(profile, {"signals": [{
            "kind": "style",
            "situation": "再学一次",
            "pattern": "你自己读读有没有逻辑？",
            "instruction": "不该复活",
            "avoid": "",
            "confidence": 0.9,
            "evidence_quotes": [sample],
        }]}, [sample])
        self.assertEqual(stats["dropped"], 1)
        self.assertEqual(len(profile["rules"]), 1)

    def test_json_fence(self):
        payload = extract_json("好的\n```json\n{\"signals\": []}\n```")
        self.assertEqual(payload, {"signals": []})

    def test_near_duplicate_merges(self):
        self.assertTrue(same_pattern("发我一下____看看", "发我一下____看看"))
        self.assertFalse(same_pattern("叽里咕噜说啥呢", "叽里呱啦说啥呢"))


class InjectTests(unittest.TestCase):
    def test_only_approved_and_matching_intent(self):
        profile = new_profile("u")
        pending = make_rule(situation="还没审", pattern="待审说法", intent="casual", state="pending")
        play = make_rule(situation="绕圈时打断", pattern="叽里咕噜说啥呢", intent="play", state="approved")
        ask = make_rule(situation="追问字数", pattern="____字呢？", intent="question", state="approved", kind="grammar")
        upsert_rule(profile, pending)
        upsert_rule(profile, play)
        upsert_rule(profile, ask)
        scene, intent = classify_message("这个插件是不是靠定时任务？")
        chosen = select_rules(profile, "这个插件是不是靠定时任务？", scene, intent, limit=2)
        ids = {item["id"] for item in chosen}
        self.assertIn(ask["id"], ids)
        self.assertNotIn(play["id"], ids)
        self.assertNotIn(pending["id"], ids)
        block = render_injection(profile, chosen, None, scene=scene, intent=intent)
        self.assertIn("只读数据", block)
        self.assertIn("整段", block)
        self.assertNotIn("待审说法", block)

    def test_short_habit_shortens_without_a_phrase(self):
        profile = new_profile("u")
        for text in ("嗯", "行", "到了", "别急", "知道了", "好"):
            add_sample(profile, text)
        from core.profile import recompute
        recompute(profile)
        block = render_injection(profile, [], None, scene="casual", intent="casual")
        self.assertIn("短话", block)
        self.assertNotIn("说法:", block)

    def test_ban_blocks_injection(self):
        profile = new_profile("u")
        rule = make_rule(situation="感叹", pattern="我去好有感觉", intent="emotion", state="approved")
        upsert_rule(profile, rule)
        phrase = apply_forbid(profile, "不要说「我去」这个词")
        self.assertEqual(phrase, "我去")
        scene, intent = classify_message("好有感觉")
        chosen = select_rules(profile, "好有感觉", scene, intent, limit=2)
        self.assertFalse(any("我去" in (item.get("pattern") or "") for item in chosen))


class CorrectionTests(unittest.TestCase):
    def test_negative_feedback_demotes_on_second_hit(self):
        profile = new_profile("u")
        rule = make_rule(situation="撒娇", pattern="现在给我撒撒娇", intent="request", state="approved")
        upsert_rule(profile, rule)
        profile["stats"]["last_injection"] = {"at": profile["updated_at"], "rule_ids": [rule["id"]]}
        self.assertEqual(feedback_kind("你这回复也太人机了"), "negative")
        first = apply_feedback(profile, "negative", window_ok=True)
        self.assertEqual(first["demoted"], 0)
        self.assertEqual(rule["state"], "approved")
        second = apply_feedback(profile, "negative", window_ok=True)
        self.assertEqual(second["demoted"], 1)
        self.assertEqual(rule["state"], "rejected")
        self.assertEqual(apply_feedback(profile, "negative", window_ok=False)["updated"], 0)


class CommandTests(unittest.TestCase):
    def test_review_flow(self):
        profile = new_profile("u")
        upsert_rule(profile, make_rule(situation="闲聊打断", pattern="叽里咕噜说啥呢", state="pending", intent="play"))
        upsert_rule(profile, make_rule(situation="另一条", pattern="啥玩意？", state="pending", intent="question"))
        reply = handle_command(profile, "通过", "1")["reply"]
        self.assertIn("采纳 1", reply)
        self.assertEqual(sum(item["state"] == "approved" for item in profile["rules"]), 1)
        handle_command(profile, "拒绝", "全部")
        self.assertEqual(sum(item["state"] == "pending" for item in profile["rules"]), 0)
        edited = handle_command(profile, "改", "1 笑着打断就行")
        self.assertIn("改好", edited["reply"])

    def test_command_parser(self):
        self.assertEqual(parse_command("表达"), ("summary", ""))
        self.assertEqual(parse_command("/表达 通过 全部"), ("通过", "全部"))
        self.assertIsNone(parse_command("表达一下这个功能"))

    def test_store_roundtrip(self):
        with tempfile.TemporaryDirectory() as folder:
            store = Store(Path(folder))
            profile = new_profile("2559099352", "瑾")
            add_sample(profile, "发俩表情包看看")
            store.save(profile)
            loaded = store.load("2559099352")
            self.assertEqual(loaded["samples"][0]["text"], "发俩表情包看看")
            stats = analyze(["发俩表情包看看", "好甜好甜"])
            self.assertGreaterEqual(stats["fingerprint"]["feature_counts"]["reduplication"], 1)


def rejected_count(text: str) -> int:
    return sum(1 for line in text.splitlines() if "拒绝" in line and "→" in line)


class ReviewBoardTests(unittest.TestCase):
    def test_dashboard_approve_and_edit(self):
        with tempfile.TemporaryDirectory() as folder:
            store = Store(Path(folder))
            profile = new_profile("2559099352", "瑾")
            upsert_rule(profile, make_rule(situation="打断绕圈", pattern="叽里咕噜说啥呢", state="pending", intent="play"))
            store.save(profile)
            cards = list_profiles(store)
            self.assertEqual(cards[0]["pending"], 1)
            edited = apply_review(store, {
                "user_id": "2559099352",
                "action": "save",
                "rule_id": profile["rules"][0]["id"],
                "instruction": "笑着打断，别写成说明。",
            })
            self.assertTrue(edited["ok"])
            approved = apply_review(store, {
                "user_id": "2559099352",
                "action": "approve",
                "rule_id": profile["rules"][0]["id"],
            })
            detail = profile_detail(store, "2559099352", "approved")
            self.assertEqual(detail["rules"][0]["instruction"], "笑着打断，别写成说明。")
            self.assertEqual(detail["rules"][0]["state"], "approved")
            self.assertEqual(approved["changed"], 1)
            self.assertIsNone(profile_detail(store, "nobody"))

    def test_dashboard_import_uses_archive_user(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Store(Path(folder) / "src")
            profile = new_profile("2559099352", "瑾")
            profile["title"] = "十六"
            upsert_rule(profile, make_rule(situation="打断", pattern="叽里咕噜说啥呢", instruction="笑着打断", state="approved"))
            source.save(profile)
            text = render_archive(profile)
            target = Store(Path(folder) / "dst")
            result = import_archive(target, "", text)
            self.assertTrue(result["ok"])
            self.assertEqual(result["profile"]["user_id"], "2559099352")
            self.assertEqual(result["profile"]["approved"], 1)
            self.assertIn("叽里咕噜", result["profile"]["rules"][0]["pattern"])


class BurstTests(unittest.TestCase):
    def test_only_the_latest_waiter_flushes(self):
        bursts = BurstBuffer()
        first, immediate = bursts.push("chat", "你到哪了", now=0, max_seconds=30)
        self.assertIsNone(immediate)
        second, immediate = bursts.push("chat", "别磨蹭", now=2, max_seconds=30)
        self.assertIsNone(immediate)
        self.assertIsNone(bursts.finish("chat", first))
        self.assertEqual(bursts.finish("chat", second), "你到哪了\n别磨蹭")

    def test_long_burst_flushes_without_another_wait(self):
        bursts = BurstBuffer()
        bursts.push("chat", "第一句", now=0, max_seconds=30)
        _token, immediate = bursts.push("chat", "太晚了", now=30, max_seconds=30)
        self.assertEqual(immediate, "第一句\n太晚了")


if __name__ == "__main__":
    unittest.main()
