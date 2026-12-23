import io
import json
import os
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from worker import _get_worker_cmd_and_env, _wait_with_progress, execute_plan_with_gemini


class FakeProcess:
    def __init__(self, returncode: int = 0, stdout: str = ""):
        self.returncode = returncode
        self._stdout = stdout

    def communicate(self):
        return self._stdout, ""


class WorkerTests(unittest.TestCase):
    def test_existing_target_file_is_not_skipped(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            previous = os.getcwd()
            try:
                os.chdir(temp_dir)
                with open("plan.json", "w", encoding="utf-8") as plan_file:
                    json.dump({
                        "project_goal": "Обновление",
                        "tasks": [{"id": 1, "description": "Улучшить модуль", "target_file": "module.py"}],
                    }, plan_file)
                with open("module.py", "w", encoding="utf-8") as module_file:
                    module_file.write("VALUE = 1\n")

                with patch("worker.subprocess.Popen", return_value=FakeProcess()) as popen, \
                     patch("worker.record_slot_request"):
                    self.assertTrue(execute_plan_with_gemini())
                popen.assert_called_once()
                prompt = popen.call_args.args[0][2]
                self.assertIn("Файл может уже существовать", prompt)
            finally:
                os.chdir(previous)

    def test_kimi_cmd_omits_auto_and_yolo_with_prompt(self):
        cmd, env, _label = _get_worker_cmd_and_env("kimi", "test prompt")
        self.assertIn("-p", cmd)
        self.assertNotIn("--auto", cmd)
        self.assertNotIn("--yolo", cmd)
        self.assertEqual(env.get("KIMI_CODE_TRUST_WORKSPACE"), "1")

    def test_claude_cmd_uses_bypass_permissions(self):
        cmd, _env, _label = _get_worker_cmd_and_env("claude", "test prompt")
        self.assertIn("--permission-mode", cmd)
        idx = cmd.index("--permission-mode")
        self.assertEqual(cmd[idx + 1], "bypassPermissions")
        self.assertIn("--dangerously-skip-permissions", cmd)

    def test_auto_falls_back_from_eligibility_error_to_kimi(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            previous = os.getcwd()
            try:
                os.chdir(temp_dir)
                with open("plan.json", "w", encoding="utf-8") as plan_file:
                    json.dump({
                        "project_goal": "Тест фоллбэка",
                        "tasks": [{"id": 1, "description": "Создать models.py", "target_file": "strategy_audit/models.py"}],
                    }, plan_file)

                calls = []

                def fake_popen(cmd, **kwargs):
                    calls.append(cmd)
                    if cmd[0] == "agy":
                        return FakeProcess(
                            returncode=1,
                            stdout="error: Eligibility check failed: Your current account is not eligible for Antigravity, because it is not currently available in your location.",
                        )
                    # Имитируем успешное создание файла воркером Kimi
                    with open("strategy_audit/models.py", "w", encoding="utf-8") as f:
                        f.write("VALUE: int = 42\n")
                    return FakeProcess(returncode=0, stdout="Created strategy_audit/models.py")

                with patch("worker.subprocess.Popen", side_effect=fake_popen), \
                     patch("worker.record_slot_request"), \
                     patch("worker.time.sleep"):
                    self.assertTrue(execute_plan_with_gemini(worker="auto", allow_kimi_fallback=True))

                self.assertEqual(len(calls), 2)
                self.assertEqual(calls[0][0], "agy")
                self.assertNotIn("--auto", calls[1])
                self.assertTrue(os.path.isfile("strategy_audit/models.py"))
            finally:
                os.chdir(previous)

    def test_auto_blocks_kimi_fallback_when_protection_active(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            previous = os.getcwd()
            try:
                os.chdir(temp_dir)
                with open("plan.json", "w", encoding="utf-8") as plan_file:
                    json.dump({
                        "project_goal": "Тест защиты квоты Kimi",
                        "tasks": [{"id": 1, "description": "Создать models.py", "target_file": "strategy_audit/models.py"}],
                    }, plan_file)

                calls = []

                def fake_popen(cmd, **kwargs):
                    calls.append(cmd)
                    return FakeProcess(
                        returncode=1,
                        stdout="error: Eligibility check failed: Your current account is not eligible for Antigravity, because it is not currently available in your location.",
                    )

                with patch("worker.subprocess.Popen", side_effect=fake_popen), \
                     patch("worker.record_slot_request"), \
                     patch("worker.time.sleep"):
                    # По умолчанию allow_kimi_fallback=False
                    self.assertFalse(execute_plan_with_gemini(worker="auto", allow_kimi_fallback=False))

                # Был совершен только вызов agy, Kimi не вызывался ни разу
                self.assertEqual(len(calls), 1)
                self.assertEqual(calls[0][0], "agy")
                self.assertFalse(os.path.isfile("strategy_audit/models.py"))
            finally:
                os.chdir(previous)

    def test_gemini_worker_never_falls_back_to_kimi(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            previous = os.getcwd()
            try:
                os.chdir(temp_dir)
                with open("plan.json", "w", encoding="utf-8") as plan_file:
                    json.dump({
                        "project_goal": "Тест строгого Gemini воркера",
                        "tasks": [{"id": 1, "description": "Создать models.py", "target_file": "strategy_audit/models.py"}],
                    }, plan_file)

                calls = []

                def fake_popen(cmd, **kwargs):
                    calls.append(cmd)
                    return FakeProcess(returncode=1, stdout="Some Gemini error")

                with patch("worker.subprocess.Popen", side_effect=fake_popen), \
                     patch("worker.record_slot_request"), \
                     patch("worker.time.sleep"):
                    self.assertFalse(execute_plan_with_gemini(worker="gemini", allow_kimi_fallback=True))

                for c in calls:
                    self.assertEqual(c[0], "agy")
            finally:
                os.chdir(previous)

    def test_wait_with_progress_kills_on_inactivity(self):
        class HangingStream:
            def readline(self):
                time.sleep(2.0)
                return ""

        class FakeHangingProcess:
            def __init__(self):
                self.pid = 99999
                self.returncode = None
                self.stdout = HangingStream()

        proc = FakeHangingProcess()
        with patch("worker._kill_process_tree") as mock_kill:
            out = _wait_with_progress(proc, task_id=1, worker_label="Тест", inactivity_timeout_seconds=1)
            mock_kill.assert_called_once_with(99999)
            self.assertIn("воркер завис", out)

    def test_wait_with_progress_streams_active_output(self):
        class FakeStreamingProcess:
            def __init__(self):
                self.pid = 11111
                self.returncode = 0
                self.stdout = io.StringIO("line 1\nline 2\nline 3\n")

        proc = FakeStreamingProcess()
        out = _wait_with_progress(proc, task_id=2, worker_label="Тест", inactivity_timeout_seconds=5)
        self.assertIn("line 1", out)
        self.assertIn("line 2", out)
        self.assertIn("line 3", out)

    def test_extract_code_from_stream_json(self):
        from worker import _extract_code_from_output
        stream_json = (
            '{"event":"init","init":{}}\n'
            '{"event":"step_update","step_update":{}}\n'
            '{"event":"result","result":{"response":"Here is code:\\n```python\\nclass A:\\n    pass\\n```"}}\n'
        )
        code = _extract_code_from_output(stream_json)
        self.assertEqual(code, "class A:\n    pass")

    def test_extract_code_from_stream_json_deltas(self):
        from worker import _extract_code_from_output
        stream_json = (
            '{"event":"init","init":{}}\n'
            '{"event":"step_update","step_update":{"step_type":"agent_response","text_delta":"```python\\nX = 1"}}\n'
            '{"event":"step_update","step_update":{"step_type":"agent_response","text_delta":"\\n```"}}\n'
        )
        code = _extract_code_from_output(stream_json)
        self.assertEqual(code, "X = 1")

    def test_failed_cli_does_not_falsely_accept_preexisting_target_file(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            previous = os.getcwd()
            try:
                os.chdir(temp_dir)
                with open("plan.json", "w", encoding="utf-8") as plan_file:
                    json.dump({
                        "project_goal": "Обновление",
                        "tasks": [{"id": 1, "description": "Изменить модуль", "target_file": "module.py"}],
                    }, plan_file)
                with open("module.py", "w", encoding="utf-8") as module_file:
                    module_file.write("OLD_VALUE = 1\n")

                with (
                    patch("worker.subprocess.Popen", return_value=FakeProcess(returncode=1, stdout="429 quota exceeded")),
                    patch("worker.record_slot_request"),
                    patch("worker.record_slot_rate_limit"),
                    patch("worker.rotate_to_next_account", return_value=2),
                    patch("worker.time.sleep"),
                ):
                    self.assertFalse(execute_plan_with_gemini(worker="gemini"))
            finally:
                os.chdir(previous)

    def test_capacity_unavailable_downgrades_flash_model_and_succeeds(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            previous = os.getcwd()
            try:
                os.chdir(temp_dir)
                with open("plan.json", "w", encoding="utf-8") as plan_file:
                    json.dump({
                        "project_goal": "Обновление",
                        "tasks": [{"id": 1, "description": "Создать module.py", "target_file": "module.py"}],
                    }, plan_file)

                models_used = []

                def fake_popen(cmd, **kwargs):
                    model_idx = cmd.index("--model") + 1
                    used_model = cmd[model_idx]
                    models_used.append(used_model)
                    if used_model == "gemini-3.8-flash-high":
                        err_stream = (
                            '{"event":"init","init":{"tools":["read_file"]}}\n'
                            '{"event":"error","error":{"message":"UNAVAILABLE (code 503): No capacity available for model gemini-3.8-flash-high"}}\n'
                        )
                        return FakeProcess(returncode=3, stdout=err_stream)
                    return FakeProcess(returncode=0, stdout="```python\nVALUE = 42\n```")

                with (
                    patch("worker.subprocess.Popen", side_effect=fake_popen),
                    patch("worker.record_slot_request"),
                    patch("worker.time.sleep"),
                    redirect_stdout(io.StringIO()),
                ):
                    ok = execute_plan_with_gemini(model="gemini-3.8-flash-high", worker="gemini")

                self.assertTrue(ok)
                self.assertEqual(models_used, ["gemini-3.8-flash-high", "gemini-3.8-flash-medium"])
            finally:
                os.chdir(previous)


if __name__ == "__main__":
    unittest.main()
