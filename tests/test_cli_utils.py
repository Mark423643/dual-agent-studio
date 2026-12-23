import io
import json
import time
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from cli_utils import (
    clear_fatal_pipeline_error,
    extract_error_text,
    extract_stream_json_text,
    format_cli_error_preview,
    get_fatal_pipeline_error,
    is_auth_required_error,
    is_capacity_unavailable_error,
    is_eligibility_error,
    is_rate_limit_error,
    set_fatal_pipeline_error,
    wait_process_with_activity,
)


class CliUtilsTests(unittest.TestCase):
    def test_rate_limit_ignores_init_tools_read_resource(self):
        stream = (
            json.dumps({"event": "init", "init": {"tools": ["read_resource", "run_command", "rate_limit_helper"]}})
            + "\n"
            + json.dumps({"event": "result", "result": {"status": "SUCCESS", "response": "def set_limit(): return 1"}})
        )
        self.assertFalse(is_rate_limit_error(stream))

    def test_rate_limit_detects_real_429_and_resource_exhausted(self):
        self.assertTrue(is_rate_limit_error("HTTP 429 Too Many Requests"))
        self.assertTrue(is_rate_limit_error("Error: RESOURCE_EXHAUSTED on model"))
        self.assertTrue(
            is_rate_limit_error(json.dumps({"event": "result", "result": {"status": "ERROR", "error": "Quota exceeded"}}))
        )

    def test_auth_required_and_eligibility_detection(self):
        self.assertTrue(is_auth_required_error("Authentication required. Please visit the URL to log in:"))
        self.assertTrue(is_auth_required_error("Failed to authenticate: OAuth session expired"))
        self.assertTrue(is_eligibility_error("Eligibility check failed: not currently available in your location"))
        self.assertFalse(is_eligibility_error("normal output"))

    def test_extract_error_text_skips_init_keeps_non_json_and_errors(self):
        raw = (
            '{"event":"init","init":{"tools":["read_resource"]}}\n'
            '{"event":"result","result":{"status":"ERROR","error":"Real API error"}}\n'
            "Plain stderr failure"
        )
        err = extract_error_text(raw)
        self.assertNotIn("read_resource", err)
        self.assertIn("Real API error", err)
        self.assertIn("Plain stderr failure", err)

    def test_extract_stream_json_text_prefers_result_response(self):
        raw = (
            '{"event":"step_update","step_update":{"step_type":"agent_response","text_delta":"part"}}\n'
            '{"event":"result","result":{"response":"final response"}}\n'
        )
        self.assertEqual(extract_stream_json_text(raw), "final response")

    def test_wait_process_aborts_immediately_on_oauth_prompt_and_waits_exit(self):
        class AuthPromptStream:
            def __init__(self):
                self._lines = ["Authentication required. Please visit the URL to log in:\n", "https://example.com\n"]
                self._idx = 0

            def readline(self):
                if self._idx < len(self._lines):
                    line = self._lines[self._idx]
                    self._idx += 1
                    return line
                time.sleep(2.0)
                return ""

        class FakeProc:
            def __init__(self):
                self.pid = 42424
                self.returncode = None
                self.stdout = AuthPromptStream()
                self.waited = False

            def wait(self, timeout=None):
                self.waited = True
                self.returncode = 1
                return 1

        proc = FakeProc()
        killed = []
        with redirect_stdout(io.StringIO()):
            out = wait_process_with_activity(
                proc,
                "Тест OAuth",
                inactivity_timeout_seconds=60,
                kill_fn=lambda pid: killed.append(pid),
            )
        self.assertEqual(killed, [42424])
        self.assertTrue(proc.waited)
        self.assertEqual(proc.returncode, 1)
        self.assertIn("требуется авторизация", out)

    def test_fatal_pipeline_error_lifecycle(self):
        clear_fatal_pipeline_error()
        self.assertIsNone(get_fatal_pipeline_error())
        set_fatal_pipeline_error("eligibility", "VPN location blocked")
        self.assertEqual(get_fatal_pipeline_error(), ("eligibility", "VPN location blocked"))
        clear_fatal_pipeline_error()
        self.assertIsNone(get_fatal_pipeline_error())

    def test_capacity_unavailable_and_error_preview_skips_init(self):
        stream = (
            '{"event":"init","conversation_id":"abc","init":{"tools":["read_file","write_file"]}}\n'
            '{"event":"error","error":{"message":"API error (attempt 8): UNAVAILABLE (code 503): No capacity available for model gemini-3.8-flash-high on the server"}}\n'
        )
        self.assertTrue(is_capacity_unavailable_error(stream))
        self.assertFalse(is_capacity_unavailable_error('{"event":"init","init":{"tools":["503"]}}\n'))
        preview = format_cli_error_preview(stream)
        self.assertIn("UNAVAILABLE (code 503)", preview)
        self.assertNotIn('"event":"init"', preview)


if __name__ == "__main__":
    unittest.main()
