# Multi-instance registry: slots, ports, account claims, overlay Chrome folder, ledger lock
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
import paths  # noqa: F401,E402
import instance as I  # noqa: E402
import tokens  # noqa: E402


class TestInstance(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.saved = (I.DIR, dict(I._me))
        I.DIR = os.path.join(self.tmp, "instances")
        I._me.update(pid=None, slot=0, port=9222, profile=None, provider=None, started=0)

    def tearDown(self):
        I.DIR = self.saved[0]
        I._me.clear()
        I._me.update(self.saved[1])
        shutil.rmtree(self.tmp, ignore_errors=True)

    def fake_other(self, slot, port, profile, pid=None):
        os.makedirs(I.DIR, exist_ok=True)
        pid = pid or os.getppid()
        with open(os.path.join(I.DIR, "%d.json" % pid), "w") as f:
            json.dump({"pid": pid, "slot": slot, "port": port, "profile": profile}, f)

    def test_unregistered_defaults(self):
        self.assertEqual(I.port(), 9222)
        self.assertEqual(I.slot(), 0)
        self.assertTrue(I.claim_profile("Default"))
        self.assertEqual(I.claimed_by_others(), {})
        self.assertEqual(I.chrome_dir("/x"), "/x")

    def test_first_instance_is_slot0_on_9222(self):
        r = I.register()
        self.assertEqual((r["slot"], r["port"]), (0, 9222))

    def test_second_instance_gets_other_slot_and_port(self):
        self.fake_other(0, 9222, "Default")
        r = I.register()
        self.assertEqual(r["slot"], 1)
        self.assertNotEqual(r["port"], 9222)
        self.assertGreaterEqual(r["port"], I.BASE_PORT)

    def test_claims_do_not_overlap(self):
        self.fake_other(0, 9222, "Profile 1")
        I.register()
        self.assertFalse(I.claim_profile("Profile 1"))
        self.assertTrue(I.claim_profile("Profile 2"))
        self.assertTrue(I.claim_profile("Profile 3"))   # moving on drops Profile 2
        self.assertEqual(I.claimed_by_others(), {"Profile 1": 0})

    def test_stale_record_is_removed(self):
        self.fake_other(0, 9222, "Default", pid=999999)
        r = I.register()
        self.assertEqual(r["slot"], 0)
        self.assertFalse(os.path.exists(os.path.join(I.DIR, "999999.json")))

    def test_release_removes_record(self):
        I.register()
        path = os.path.join(I.DIR, "%d.json" % os.getpid())
        self.assertTrue(os.path.exists(path))
        I.release()
        self.assertFalse(os.path.exists(path))

    def test_extra_instance_links_profiles_without_copying(self):
        main = os.path.join(self.tmp, "main")
        for p in ("Default", "Profile 1"):
            os.makedirs(os.path.join(main, p))
            with open(os.path.join(main, p, "Cookies"), "w") as f:
                f.write(p)
        with open(os.path.join(main, "Local State"), "w") as f:
            f.write("{}")
        self.fake_other(0, 9222, "Default")
        I.register()
        d = I.chrome_dir(main, "Profile 1")
        self.assertNotEqual(d, main)
        self.assertTrue(os.path.islink(os.path.join(d, "Profile 1")))
        self.assertTrue(os.path.islink(os.path.join(d, "Default")))
        self.assertTrue(os.path.isfile(os.path.join(d, "Local State")))
        I.release()
        self.assertFalse(os.path.exists(d))
        self.assertTrue(os.path.isfile(os.path.join(main, "Profile 1", "Cookies")))

    def test_subagent_accounts_are_held(self):
        os.makedirs(I.DIR, exist_ok=True)
        pid = os.getppid()
        with open(os.path.join(I.DIR, "%d.json" % pid), "w") as f:
            json.dump({"pid": pid, "slot": 0, "port": 9222, "profile": "A", "extra": ["Profile 9"]}, f)
        I.register()
        self.assertIn("Profile 9", I.claimed_by_others())
        self.assertFalse(I.hold_extra("Profile 9"))
        self.assertFalse(I.claim_profile("Profile 9"))
        self.assertTrue(I.hold_extra("Profile 10"))
        I.drop_extra("Profile 10")

    def test_transfer_skips_account_held_by_other_instance(self):
        self.fake_other(0, 9222, "C")
        I.register()
        led = {"profiles": {}, "providers": {}}
        self.assertEqual(tokens.get_least_used_profile(["A", "B", "C"], "A", ledger=led, provider="deepseek"), "B")

    def test_ledger_lock_is_reentrant(self):
        with tokens._LEDGER_LOCK:
            with tokens._LEDGER_LOCK:
                pass


if __name__ == "__main__":
    unittest.main()
