# Handover packet: small, keeps the last prompts, drops dumps and cancelled prompts
import os
import sys
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
import paths  # noqa
import handover  # noqa

NOFILE = "no_such_session.json"


def big_history(n_prompts=40, steps=30):
    h = []
    for p in range(n_prompts):
        h.append({"role": "User", "content": "PROMPT-%d please do task %d " % (p, p) + "x" * 200})
        for s in range(steps):
            h.append({"role": "AI", "content": "reply %d-%d " % (p, s) + "y" * 1500})
            h.append({"role": "System", "content": "Ran 'run_command' on 'ls %d'. Result:\n" % s + "DUMPLINE\n" * 400})
    return h


def packet(hist):
    return handover.compile_handover_packet(hist, current_session_file=NOFILE)


class TestHandoverBudget(unittest.TestCase):
    def test_size_stays_small_on_huge_history(self):
        p = packet(big_history())
        self.assertLess(len(p), 26000)
        self.assertGreater(len(p), 3000)

    def test_last_three_prompts_in_full(self):
        p = packet(big_history())
        for i in (36, 37, 38, 39):
            self.assertIn("PROMPT-%d please do task %d " % (i, i) + "x" * 200, p)

    def test_tool_dumps_are_not_carried(self):
        p = packet(big_history())
        self.assertLess(p.count("DUMPLINE"), 60)

    def test_cancelled_prompt_is_dropped_but_pending_last_is_kept(self):
        h = [{"role": "User", "content": "CANCELLED-ONE"},
             {"role": "User", "content": "REAL-ONE"}, {"role": "AI", "content": "done real"},
             {"role": "User", "content": "PENDING-LAST"}]
        p = packet(h)
        self.assertNotIn("CANCELLED-ONE", p)
        self.assertIn("REAL-ONE", p)
        self.assertIn("PENDING-LAST", p)

    def test_file_activity_lists_ranges_and_edits(self):
        h = [{"role": "User", "content": "go"}, {"role": "AI", "content": "ok"},
             {"role": "System", "content": "Ran 'read_file' on '/a/b.py'. Result:\n--- Reading lines 10 to 60 of 99 in /a/b.py ---\ncode"},
             {"role": "System", "content": "Ran 'edit_file' on '/a/b.py'. Result:\nSuccessfully edited /a/b.py."}]
        p = packet(h)
        self.assertIn("/a/b.py (lines 10-60)", p)
        self.assertIn("Edited / written files: /a/b.py", p)

    def test_old_prompts_are_not_sent(self):
        p = packet(big_history(n_prompts=10))
        self.assertNotIn("PROMPT-0 please do task 0", p)


if __name__ == "__main__":
    unittest.main()
