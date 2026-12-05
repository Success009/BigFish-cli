import os, sys, unittest

sys.path[:0] = [os.path.join(os.path.dirname(__file__), "..", ".."), os.path.join(os.path.dirname(__file__), "..", "..", "core")]
from core import handover as h

NOFILE = "no_such_session_for_test.json"


def _hist():
    return [
        {"role": "User", "content": "back up my phone videos to the server"},
        {"role": "System", "content": "Ran 'run_command' on 'ssh home \"echo it's here; ls\"'. Result:\nfile1\nfile2"},
        {"role": "AI", "content": "Copied 123 files, 19 GB so far."},
        {"role": "System", "content": "Ran 'start_background_job' on 'rclone copy x y'. Result:\nJob ID: job_abc123\nLog File: /home/u/logs/job_abc123.log"},
        {"role": "AI", "content": "Started the Drive upload in the background."},
        {"role": "System", "content": "Ran 'run_command' on 'rclone check a b'. Result:\n" + ("noise line\n" * 300) + "exit code 0, 0 differences found"},
        {"role": "AI", "content": "Check finished."},
        {"role": "User", "content": "give me link " + ("x" * 9000) + " END_OF_PROMPT"},
    ]


class TestHandoverState(unittest.TestCase):
    def test_tool_target_with_quote_is_kept(self):
        tool, target, body = h._parse_tool(_hist()[1]["content"])
        self.assertEqual(tool, "run_command")
        self.assertIn("it's here", target)
        self.assertEqual(body, "file1\nfile2")

    def test_state_block_has_job_and_log(self):
        p = h.compile_handover_packet(_hist(), current_session_file=NOFILE)
        self.assertIn("=== STATE", p)
        self.assertIn("job_abc123", p)
        self.assertIn("/home/u/logs/job_abc123.log", p)
        self.assertIn("home", p.split("Remote hosts used with ssh:")[1].split("\n")[0])

    def test_pending_prompt_keeps_start_and_end(self):
        p = h.compile_handover_packet(_hist(), current_session_file=NOFILE)
        self.assertIn("give me link", p)
        self.assertIn("END_OF_PROMPT", p)

    def test_tool_result_end_is_kept(self):
        p = h.compile_handover_packet(_hist(), current_session_file=NOFILE)
        self.assertIn("exit code 0, 0 differences found", p)

    def test_packet_size_budget(self):
        p = h.compile_handover_packet(_hist(), current_session_file=NOFILE)
        self.assertLess(len(p), 26000)

    def test_header_forbids_guessing(self):
        p = h.compile_handover_packet(_hist(), current_session_file=NOFILE)
        self.assertIn("do not guess", p)


    def test_transfer_boilerplate_prompt_dropped(self):
        hist = _hist()
        hist.insert(1, {"role": "User", "content": "Please review the transferred context blueprint above. Then continue. [SYS_MARKER_123]"})
        hist.insert(2, {"role": "AI", "content": "ok reading"})
        p = h.compile_handover_packet(hist, current_session_file=NOFILE)
        self.assertNotIn("Please review the transferred", p)
        self.assertNotIn("SYS_MARKER", p)

    def test_box_drawing_removed_from_prompts(self):
        hist = _hist()
        hist[-1] = {"role": "User", "content": "\u256d\u2500\u2500\u2500\u256e\n\u2502 hello     world \u2502\n\u2570\u2500\u2500\u2500\u256f END"}
        p = h.compile_handover_packet(hist, current_session_file=NOFILE)
        self.assertNotIn("\u2502", p)
        self.assertIn("hello world", p)


    def test_skill_text_not_in_packet(self):
        hist = _hist()
        hist.insert(1, {"role": "User", "content": "=== ACTIVE SKILL: safe-changes ===\nSKILL_BODY_TEXT\n=== END SKILL ===\n\nfix the parser"})
        hist.insert(2, {"role": "AI", "content": "ok"})
        p = h.compile_handover_packet(hist, current_session_file=NOFILE)
        self.assertNotIn("SKILL_BODY_TEXT", p)
        self.assertIn("fix the parser", p)


if __name__ == "__main__":
    unittest.main()
