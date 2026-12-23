import json
import os
import tempfile
import time
import unittest
from unittest.mock import patch

import account_manager


class FakeAuthProc:
    def __init__(self, on_wait):
        self._on_wait = on_wait

    def wait(self):
        self._on_wait()
        return 0


class AccountManagerTests(unittest.TestCase):
    def test_authorize_slot_clears_cache_and_saves_new_account(self):
        with tempfile.TemporaryDirectory() as tmp:
            profiles_dir = os.path.join(tmp, "account_profiles")
            meta_file = os.path.join(profiles_dir, "accounts_meta.json")
            creds_file = os.path.join(tmp, "oauth_creds.json")
            cli_file = os.path.join(tmp, "antigravity-cli", "antigravity-oauth-token")
            accounts_file = os.path.join(tmp, "google_accounts.json")
            os.makedirs(os.path.dirname(cli_file), exist_ok=True)
            with open(creds_file, "w", encoding="utf-8") as f:
                f.write('{"stale": true}')
            with open(cli_file, "w", encoding="utf-8") as f:
                f.write('{"stale": true}')
            with open(accounts_file, "w", encoding="utf-8") as f:
                f.write('{"active": "old@example.com"}')

            state = {"blob": json.dumps({"id_token_email": "old@example.com"}).encode("utf-8")}
            deleted_before_spawn = []

            def fake_read():
                return state["blob"]

            def fake_write(blob):
                state["blob"] = blob
                return True

            def fake_delete():
                state["blob"] = b""
                return True

            def fake_popen(cmd, **kwargs):
                deleted_before_spawn.append((state["blob"], os.path.exists(creds_file), os.path.exists(cli_file)))

                def finish_login():
                    state["blob"] = json.dumps({"id_token_email": "fresh@example.com"}).encode("utf-8")

                return FakeAuthProc(finish_login)

            with (
                patch.object(account_manager, "GEMINI_DIR", tmp),
                patch.object(account_manager, "PROFILES_DIR", profiles_dir),
                patch.object(account_manager, "META_FILE", meta_file),
                patch.object(account_manager, "CREDS_FILE", creds_file),
                patch.object(account_manager, "CLI_TOKEN_FILE", cli_file),
                patch.object(account_manager, "ACCOUNTS_FILE", accounts_file),
                patch.object(account_manager, "_read_keyring_blob", side_effect=fake_read),
                patch.object(account_manager, "_write_keyring_blob", side_effect=fake_write),
                patch.object(account_manager, "_delete_keyring_blob", side_effect=fake_delete),
                patch.object(account_manager.subprocess, "Popen", side_effect=fake_popen),
                patch.object(account_manager.subprocess, "run", side_effect=lambda *a, **k: fake_popen(*a, **k).wait()),
            ):
                ok = account_manager.authorize_slot_interactive(2)

            self.assertTrue(ok)
            self.assertEqual(deleted_before_spawn, [(b"", False, False)])
            with open(meta_file, "r", encoding="utf-8") as f:
                meta = json.load(f)
            self.assertEqual(meta["active_slot"], 2)
            self.assertEqual(meta["accounts"]["2"]["email"], "fresh@example.com")
            with open(accounts_file, "r", encoding="utf-8") as f:
                self.assertEqual(json.load(f)["active"], "fresh@example.com")

    def test_authorize_slot_restores_previous_account_on_cancel(self):
        with tempfile.TemporaryDirectory() as tmp:
            profiles_dir = os.path.join(tmp, "account_profiles")
            meta_file = os.path.join(profiles_dir, "accounts_meta.json")
            creds_file = os.path.join(tmp, "oauth_creds.json")
            cli_file = os.path.join(tmp, "antigravity-cli", "antigravity-oauth-token")
            accounts_file = os.path.join(tmp, "google_accounts.json")
            os.makedirs(os.path.dirname(cli_file), exist_ok=True)
            with open(creds_file, "w", encoding="utf-8") as f:
                f.write('{"orig": 1}')

            orig_blob = json.dumps({"id_token_email": "keep@example.com"}).encode("utf-8")
            state = {"blob": orig_blob}

            with (
                patch.object(account_manager, "GEMINI_DIR", tmp),
                patch.object(account_manager, "PROFILES_DIR", profiles_dir),
                patch.object(account_manager, "META_FILE", meta_file),
                patch.object(account_manager, "CREDS_FILE", creds_file),
                patch.object(account_manager, "CLI_TOKEN_FILE", cli_file),
                patch.object(account_manager, "ACCOUNTS_FILE", accounts_file),
                patch.object(account_manager, "_read_keyring_blob", side_effect=lambda: state["blob"]),
                patch.object(account_manager, "_write_keyring_blob", side_effect=lambda b: state.__setitem__("blob", b) or True),
                patch.object(account_manager, "_delete_keyring_blob", side_effect=lambda: state.__setitem__("blob", b"") or True),
                patch.object(account_manager.subprocess, "Popen", return_value=FakeAuthProc(lambda: None)),
                patch.object(account_manager.subprocess, "run", return_value=None),
            ):
                ok = account_manager.authorize_slot_interactive(2)

            self.assertFalse(ok)
            self.assertEqual(state["blob"], orig_blob)
            with open(creds_file, "r", encoding="utf-8") as f:
                self.assertEqual(f.read(), '{"orig": 1}')

    def test_get_account_status_reports_empty_after_delete(self):
        with tempfile.TemporaryDirectory() as tmp:
            profiles_dir = os.path.join(tmp, "account_profiles")
            meta_file = os.path.join(profiles_dir, "accounts_meta.json")
            with (
                patch.object(account_manager, "GEMINI_DIR", tmp),
                patch.object(account_manager, "PROFILES_DIR", profiles_dir),
                patch.object(account_manager, "META_FILE", meta_file),
            ):
                account_manager.init_storage()
                statuses = {item["slot"]: item for item in account_manager.get_account_status()}
                self.assertFalse(statuses[1]["is_saved"])
                self.assertEqual(statuses[1]["status"], "empty")
                self.assertEqual(statuses[1]["pct_5h"], 0)

    def test_rotate_prefers_slot_with_available_quota(self):
        with tempfile.TemporaryDirectory() as tmp:
            profiles_dir = os.path.join(tmp, "account_profiles")
            meta_file = os.path.join(profiles_dir, "accounts_meta.json")
            os.makedirs(profiles_dir, exist_ok=True)
            import time as _t
            now = _t.time()
            meta = {
                "active_slot": 1,
                "accounts": {
                    "1": {"name": "a1@example.com", "email": "a1@example.com", "status": "ready", "requests_5h": [now] * 50, "requests_week": [], "last_429_time": now},
                    "2": {"name": "a2@example.com", "email": "a2@example.com", "status": "ready", "requests_5h": [now] * 50, "requests_week": [], "last_429_time": now},
                    "3": {"name": "a3@example.com", "email": "a3@example.com", "status": "ready", "requests_5h": [], "requests_week": [], "last_429_time": 0},
                },
            }
            with open(meta_file, "w", encoding="utf-8") as f:
                json.dump(meta, f)
            with (
                patch.object(account_manager, "GEMINI_DIR", tmp),
                patch.object(account_manager, "PROFILES_DIR", profiles_dir),
                patch.object(account_manager, "META_FILE", meta_file),
                patch.object(account_manager, "ACCOUNTS_FILE", os.path.join(tmp, "google_accounts.json")),
                patch.object(account_manager, "CREDS_FILE", os.path.join(tmp, "oauth_creds.json")),
                patch.object(account_manager, "CLI_TOKEN_FILE", os.path.join(tmp, "cli_token")),
            ):
                chosen = account_manager.rotate_to_next_account()
            self.assertEqual(chosen, 3)

    def test_rotate_skips_needs_login_slot(self):
        with tempfile.TemporaryDirectory() as tmp:
            profiles_dir = os.path.join(tmp, "account_profiles")
            meta_file = os.path.join(profiles_dir, "accounts_meta.json")
            os.makedirs(profiles_dir, exist_ok=True)
            meta = {
                "active_slot": 1,
                "accounts": {
                    "1": {"name": "a1@example.com", "email": "a1@example.com", "status": "ready", "requests_5h": [], "requests_week": [], "last_429_time": 0},
                    "2": {"name": "a2@example.com", "email": "a2@example.com", "status": "ready", "requests_5h": [], "requests_week": [], "last_429_time": 0},
                    "3": {"name": "a3@example.com", "email": "a3@example.com", "status": "ready", "needs_login": True, "requests_5h": [], "requests_week": [], "last_429_time": 0},
                },
            }
            with open(meta_file, "w", encoding="utf-8") as f:
                json.dump(meta, f)
            with (
                patch.object(account_manager, "GEMINI_DIR", tmp),
                patch.object(account_manager, "PROFILES_DIR", profiles_dir),
                patch.object(account_manager, "META_FILE", meta_file),
                patch.object(account_manager, "ACCOUNTS_FILE", os.path.join(tmp, "google_accounts.json")),
                patch.object(account_manager, "CREDS_FILE", os.path.join(tmp, "oauth_creds.json")),
                patch.object(account_manager, "CLI_TOKEN_FILE", os.path.join(tmp, "cli_token")),
            ):
                account_manager.record_slot_auth_error(3)
                chosen = account_manager.rotate_to_next_account()
                statuses = {s["slot"]: s for s in account_manager.get_account_status()}
            self.assertEqual(chosen, 2)
            self.assertTrue(statuses[3]["needs_login"])
            self.assertEqual(statuses[3]["status"], "needs_login")

    def test_parse_quota_response_separates_gemini_argon_and_claude(self):
        payload = {
            "response": {
                "groups": [
                    {
                        "displayName": "Gemini Models",
                        "buckets": [
                            {"bucketId": "gemini-weekly", "remainingFraction": 0.9616, "resetTime": "2099-01-01T00:00:00Z"},
                            {"bucketId": "gemini-5h", "remainingFraction": 0.9064, "resetTime": "2099-01-01T00:00:00Z"},
                        ],
                    },
                    {
                        "displayName": "Claude and GPT models",
                        "buckets": [
                            {"bucketId": "3p-weekly", "remainingFraction": 0.85, "resetTime": "2099-01-01T00:00:00Z"},
                            {"bucketId": "3p-5h", "remainingFraction": 0.75, "resetTime": "2099-01-01T00:00:00Z"},
                        ],
                    },
                    {
                        "displayName": "Gemini 4 Argon",
                        "buckets": [
                            {"bucketId": "gemini-argon-wtu-weekly", "remainingFraction": 1.0},
                        ],
                    },
                ]
            }
        }
        parsed = account_manager._parse_quota_response(payload)
        self.assertEqual(parsed["gemini_week"], 96)
        self.assertEqual(parsed["gemini_5h"], 91)
        self.assertEqual(parsed["argon_week"], 100)
        self.assertEqual(parsed["claude_week"], 85)
        self.assertEqual(parsed["claude_5h"], 75)

    def test_get_account_status_binds_live_quota_strictly_by_email(self):
        with tempfile.TemporaryDirectory() as tmp:
            profiles_dir = os.path.join(tmp, "account_profiles")
            meta_file = os.path.join(profiles_dir, "accounts_meta.json")
            os.makedirs(profiles_dir, exist_ok=True)
            meta = {
                "active_slot": 1,
                "accounts": {
                    "1": {"name": "a1@example.com", "email": "a1@example.com", "status": "ready", "requests_5h": [], "requests_week": [], "last_429_time": 0},
                    "2": {"name": "a2@example.com", "email": "a2@example.com", "status": "ready", "requests_5h": [], "requests_week": [], "last_429_time": 0},
                    "3": {"name": "a3@example.com", "email": "a3@example.com", "status": "ready", "requests_5h": [], "requests_week": [], "last_429_time": 0},
                    "4": {"name": "pro@example.com", "email": "pro@example.com", "status": "ready", "requests_5h": [], "requests_week": [], "last_429_time": 0},
                },
            }
            with open(meta_file, "w", encoding="utf-8") as f:
                json.dump(meta, f)

            live_pro = {
                "is_live": True,
                "email": "pro@example.com",
                "user_plan": "Google AI Pro",
                "gemini_5h": 91,
                "gemini_week": 96,
                "argon_week": 88,
                "claude_5h": 77,
                "claude_week": 82,
            }
            with (
                patch.object(account_manager, "GEMINI_DIR", tmp),
                patch.object(account_manager, "PROFILES_DIR", profiles_dir),
                patch.object(account_manager, "META_FILE", meta_file),
                patch.object(account_manager, "ACCOUNTS_FILE", os.path.join(tmp, "google_accounts.json")),
                patch.object(account_manager, "CREDS_FILE", os.path.join(tmp, "oauth_creds.json")),
                patch.object(account_manager, "CLI_TOKEN_FILE", os.path.join(tmp, "cli_token")),
                patch.object(account_manager, "fetch_live_antigravity_quota", return_value=live_pro),
            ):
                statuses = {s["slot"]: s for s in account_manager.get_account_status()}
            self.assertFalse(statuses[1]["is_live"])
            self.assertEqual(statuses[1]["pct_5h"], 100)
            self.assertEqual(statuses[1]["pct_week"], 100)
            self.assertTrue(statuses[4]["is_live"])
            self.assertEqual(statuses[4]["pct_5h"], 91)
            self.assertEqual(statuses[4]["pct_week"], 96)
            self.assertEqual(statuses[4]["argon_week"], 88)
            self.assertEqual(statuses[4]["claude_5h"], 77)
            self.assertEqual(statuses[4]["claude_week"], 82)

    def test_rotate_from_pro_slot_includes_slot_one(self):
        with tempfile.TemporaryDirectory() as tmp:
            profiles_dir = os.path.join(tmp, "account_profiles")
            meta_file = os.path.join(profiles_dir, "accounts_meta.json")
            os.makedirs(profiles_dir, exist_ok=True)
            now = time.time()
            meta = {
                "active_slot": 4,
                "accounts": {
                    "1": {"name": "a1@example.com", "email": "a1@example.com", "status": "ready", "requests_5h": [], "requests_week": [], "last_429_time": 0},
                    "2": {"name": "a2@example.com", "email": "a2@example.com", "status": "ready", "requests_5h": [now] * 50, "requests_week": [], "last_429_time": now},
                    "3": {"name": "a3@example.com", "email": "a3@example.com", "status": "ready", "requests_5h": [now] * 50, "requests_week": [], "last_429_time": now},
                    "4": {"name": "pro@example.com", "email": "pro@example.com", "status": "ready", "requests_5h": [], "requests_week": [], "last_429_time": 0},
                },
            }
            with open(meta_file, "w", encoding="utf-8") as f:
                json.dump(meta, f)
            with (
                patch.object(account_manager, "GEMINI_DIR", tmp),
                patch.object(account_manager, "PROFILES_DIR", profiles_dir),
                patch.object(account_manager, "META_FILE", meta_file),
                patch.object(account_manager, "ACCOUNTS_FILE", os.path.join(tmp, "google_accounts.json")),
                patch.object(account_manager, "CREDS_FILE", os.path.join(tmp, "oauth_creds.json")),
                patch.object(account_manager, "CLI_TOKEN_FILE", os.path.join(tmp, "cli_token")),
                patch.object(account_manager, "_write_keyring_blob", return_value=True),
                patch.object(account_manager, "_delete_keyring_blob", return_value=True),
            ):
                chosen = account_manager.rotate_to_next_account()
                active = account_manager.get_active_slot()
            self.assertEqual(chosen, 1)
            self.assertEqual(active, 1)

    def test_cycle_next_account_cycles_through_ready_slots(self):
        with tempfile.TemporaryDirectory() as tmp:
            profiles_dir = os.path.join(tmp, "account_profiles")
            meta_file = os.path.join(profiles_dir, "accounts_meta.json")
            os.makedirs(profiles_dir, exist_ok=True)
            meta = {
                "active_slot": 4,
                "accounts": {
                    "1": {"name": "a1@example.com", "email": "a1@example.com", "status": "ready"},
                    "2": {"name": "", "email": "", "status": "empty"},
                    "3": {"name": "a3@example.com", "email": "a3@example.com", "status": "ready", "needs_login": True},
                    "4": {"name": "pro@example.com", "email": "pro@example.com", "status": "ready"},
                },
            }
            with open(meta_file, "w", encoding="utf-8") as f:
                json.dump(meta, f)
            with (
                patch.object(account_manager, "GEMINI_DIR", tmp),
                patch.object(account_manager, "PROFILES_DIR", profiles_dir),
                patch.object(account_manager, "META_FILE", meta_file),
                patch.object(account_manager, "ACCOUNTS_FILE", os.path.join(tmp, "google_accounts.json")),
                patch.object(account_manager, "CREDS_FILE", os.path.join(tmp, "oauth_creds.json")),
                patch.object(account_manager, "CLI_TOKEN_FILE", os.path.join(tmp, "cli_token")),
                patch.object(account_manager, "_write_keyring_blob", return_value=True),
                patch.object(account_manager, "_delete_keyring_blob", return_value=True),
                patch.object(account_manager, "fetch_live_antigravity_quota", return_value={}),
            ):
                first = account_manager.cycle_next_account()
                second = account_manager.cycle_next_account()
            self.assertEqual(first, 1)
            self.assertEqual(second, 4)

    def test_switch_to_pro_slot_always_targets_slot_four(self):
        with tempfile.TemporaryDirectory() as tmp:
            profiles_dir = os.path.join(tmp, "account_profiles")
            meta_file = os.path.join(profiles_dir, "accounts_meta.json")
            os.makedirs(profiles_dir, exist_ok=True)
            meta = {
                "active_slot": 1,
                "accounts": {
                    "1": {"name": "a1@example.com", "email": "a1@example.com", "status": "ready", "user_plan": "Google AI Pro"},
                    "4": {"name": "pro@example.com", "email": "pro@example.com", "status": "ready", "user_plan": "Google AI Pro"},
                },
            }
            with open(meta_file, "w", encoding="utf-8") as f:
                json.dump(meta, f)
            with (
                patch.object(account_manager, "GEMINI_DIR", tmp),
                patch.object(account_manager, "PROFILES_DIR", profiles_dir),
                patch.object(account_manager, "META_FILE", meta_file),
                patch.object(account_manager, "ACCOUNTS_FILE", os.path.join(tmp, "google_accounts.json")),
                patch.object(account_manager, "CREDS_FILE", os.path.join(tmp, "oauth_creds.json")),
                patch.object(account_manager, "CLI_TOKEN_FILE", os.path.join(tmp, "cli_token")),
                patch.object(account_manager, "_write_keyring_blob", return_value=True),
                patch.object(account_manager, "_delete_keyring_blob", return_value=True),
                patch.object(account_manager, "fetch_live_antigravity_quota", return_value={}),
            ):
                ok = account_manager.switch_to_pro_slot()
                active = account_manager.get_active_slot()
            self.assertTrue(ok)
            self.assertEqual(active, 4)

    def test_switch_to_pro_slot_resyncs_when_meta_says_four_but_keyring_differs(self):
        with tempfile.TemporaryDirectory() as tmp:
            profiles_dir = os.path.join(tmp, "account_profiles")
            meta_file = os.path.join(profiles_dir, "accounts_meta.json")
            accounts_file = os.path.join(tmp, "google_accounts.json")
            os.makedirs(profiles_dir, exist_ok=True)
            meta = {
                "active_slot": 4,
                "accounts": {
                    "1": {"name": "a1@example.com", "email": "a1@example.com", "status": "ready"},
                    "4": {"name": "pro4@example.com", "email": "pro4@example.com", "status": "ready"},
                },
            }
            with open(meta_file, "w", encoding="utf-8") as f:
                json.dump(meta, f)
            with open(accounts_file, "w", encoding="utf-8") as f:
                json.dump({"active": "a1@example.com", "old": []}, f)
            with (
                patch.object(account_manager, "GEMINI_DIR", tmp),
                patch.object(account_manager, "PROFILES_DIR", profiles_dir),
                patch.object(account_manager, "META_FILE", meta_file),
                patch.object(account_manager, "ACCOUNTS_FILE", accounts_file),
                patch.object(account_manager, "CREDS_FILE", os.path.join(tmp, "oauth_creds.json")),
                patch.object(account_manager, "CLI_TOKEN_FILE", os.path.join(tmp, "cli_token")),
                patch.object(account_manager, "get_current_email", return_value="a1@example.com"),
                patch.object(account_manager, "_write_keyring_blob", return_value=True),
                patch.object(account_manager, "_delete_keyring_blob", return_value=True),
                patch.object(account_manager, "fetch_live_antigravity_quota", return_value={}),
            ):
                ok = account_manager.switch_to_pro_slot()
            self.assertTrue(ok)
            with open(accounts_file, "r", encoding="utf-8") as f:
                self.assertEqual(json.load(f).get("active"), "pro4@example.com")


if __name__ == "__main__":
    unittest.main()
