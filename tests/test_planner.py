import io
import json
import os
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from planner import (
    _build_architect_prompt,
    _wait_planner_process,
    generate_plan_with_gemini,
    parse_json_from_output,
    validate_plan,
)


class PlannerTests(unittest.TestCase):
    def test_extracts_json_from_noisy_cli_output(self):
        raw = (
            "kimi version 2.5.2\n"
            "Работаю над задачей\n"
            "```json\n"
            '{"project_goal":"Тест","tasks":[{"id":1,"description":"Создать модуль","target_file":"src/app.py"}]}\n'
            "```\nЗавершено"
        )
        self.assertEqual(parse_json_from_output(raw)["project_goal"], "Тест")

    def test_invalid_json_returns_none(self):
        self.assertIsNone(parse_json_from_output("ответ без объекта"))

    def test_validation_allows_sequential_tasks_for_same_file(self):
        plan = validate_plan({
            "project_goal": "TDD",
            "tasks": [
                {"id": 1, "description": "Добавить тест", "target_file": "tests/test_app.py"},
                {"id": 2, "description": "Расширить тест", "target_file": "tests/test_app.py"},
            ],
        })
        self.assertEqual(len(plan["tasks"]), 2)

    def test_validation_rejects_parent_directory(self):
        with self.assertRaises(ValueError):
            validate_plan({
                "project_goal": "TDD",
                "tasks": [{"id": 1, "description": "Опасная запись", "target_file": "../outside.py"}],
            })

    def test_validation_rejects_duplicate_ids(self):
        with self.assertRaises(ValueError):
            validate_plan({
                "project_goal": "TDD",
                "tasks": [
                    {"id": 1, "description": "Первая", "target_file": "a.py"},
                    {"id": 1, "description": "Вторая", "target_file": "b.py"},
                ],
            })

    def test_validation_heals_tests_directory_with_trailing_slash(self):
        plan = validate_plan({
            "project_goal": "Проверь стратегию на тестах",
            "tasks": [
                {"id": 1, "description": "Тесты", "target_file": "tests/"},
            ],
        })
        self.assertEqual(plan["tasks"][0]["target_file"], "tests/test_strategy.py")

    def test_validation_heals_tests_directory_without_slash(self):
        plan = validate_plan({
            "project_goal": "Общий проект",
            "tasks": [
                {"id": 1, "description": "Набор тестов", "target_file": "tests"},
            ],
        })
        self.assertEqual(plan["tasks"][0]["target_file"], "tests/test_suite.py")

    def test_validation_normalizes_leading_dot_slash_and_double_slash(self):
        plan = validate_plan({
            "project_goal": "Нормализация путей",
            "tasks": [
                {"id": 1, "description": "Тесты", "target_file": "./tests//test_models.py"},
            ],
        })
        self.assertEqual(plan["tasks"][0]["target_file"], "tests/test_models.py")

    def test_validation_normalizes_missing_py_extension(self):
        plan = validate_plan({
            "project_goal": "Добавить модуль",
            "tasks": [
                {"id": 1, "description": "Реализация", "target_file": "src/calculator"},
            ],
        })
        self.assertEqual(plan["tasks"][0]["target_file"], "src/calculator.py")

    def test_validation_rejects_empty_or_whitespace_target_file(self):
        with self.assertRaises(ValueError):
            validate_plan({
                "project_goal": "Цель",
                "tasks": [{"id": 1, "description": "Задача", "target_file": "   "}],
            })

    def test_validation_rejects_absolute_windows_path(self):
        with self.assertRaises(ValueError):
            validate_plan({
                "project_goal": "Цель",
                "tasks": [{"id": 1, "description": "Задача", "target_file": "C:/Windows/cmd.exe"}],
            })

    def test_parse_json_from_stream_json_ignores_step_events(self):
        plan_payload = json.dumps({
            "project_goal": "CS2 Engine",
            "tasks": [
                {"id": 1, "description": "Создать models.py", "target_file": "models.py"},
                {"id": 2, "description": "Тесты", "target_file": "tests/test_engine.py"},
            ],
        }, ensure_ascii=False)
        stream = (
            '{"event":"init","init":{"session_id":"abc"}}\n'
            '{"event":"step_update","step_update":{"step_type":"thinking","text_delta":"думаю"}}\n'
            + json.dumps({"event": "result", "result": {"response": f"```json\n{plan_payload}\n```"}})
        )
        parsed = parse_json_from_output(stream)
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed["project_goal"], "CS2 Engine")
        self.assertEqual(len(parsed["tasks"]), 2)

    def test_parse_json_from_stream_json_deltas_without_result(self):
        stream = (
            '{"event":"init","init":{}}\n'
            '{"event":"step_update","step_update":{"step_type":"agent_response","text_delta":"{\\"project_goal\\": \\"Delta\\","}}\n'
            '{"event":"step_update","step_update":{"step_type":"agent_response","text_delta":" \\"tasks\\": [{\\"id\\":1,\\"description\\":\\"ok\\",\\"target_file\\":\\"a.py\\"}]}"}}\n'
        )
        parsed = parse_json_from_output(stream)
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed["project_goal"], "Delta")

    def test_architect_prompt_caps_length_for_windows_cli(self):
        huge_goal = "Строка ТЗ\n" * 4000
        prompt = _build_architect_prompt(huge_goal)
        self.assertLessEqual(len(prompt), 23000)
        self.assertIn('"project_goal"', prompt)

    def test_wait_planner_process_kills_only_on_inactivity_and_marks_hung(self):
        class HangingStream:
            def readline(self):
                time.sleep(2.0)
                return ""

        class FakeProc:
            def __init__(self):
                self.pid = 77777
                self.returncode = None
                self.stdout = HangingStream()

            def wait(self, timeout=None):
                self.returncode = -1
                return -1

        proc = FakeProc()
        with patch("planner._kill_planner_process_tree") as mock_kill, redirect_stdout(io.StringIO()):
            out = _wait_planner_process(proc, "Тест", inactivity_timeout_seconds=1)
        mock_kill.assert_called_once_with(77777)
        self.assertIn("планировщик завис", out)

    def test_generate_plan_with_gemini_rotates_on_hang_and_succeeds(self):
        with tempfile.TemporaryDirectory() as tmp:
            prev = os.getcwd()
            try:
                os.chdir(tmp)
                calls = []

                class DummyProc:
                    def __init__(self, rc):
                        self.returncode = rc
                        self.pid = 101

                def fake_popen(cmd, **kwargs):
                    calls.append(cmd)
                    return DummyProc(0 if len(calls) == 2 else -1)

                good_plan = json.dumps({
                    "event": "result",
                    "result": {
                        "response": json.dumps({
                            "project_goal": "OK",
                            "tasks": [{"id": 1, "description": "Создать", "target_file": "main.py"}],
                        })
                    },
                })
                with (
                    patch("planner.subprocess.Popen", side_effect=fake_popen),
                    patch("planner._wait_planner_process", side_effect=["ошибка: планировщик завис", good_plan]),
                    patch("planner.rotate_to_next_account") as mock_rotate,
                    patch("planner.record_slot_request"),
                    patch("planner.time.sleep"),
                    redirect_stdout(io.StringIO()),
                ):
                    result = generate_plan_with_gemini("Цель проекта", model="gemini-3.8-flash-high")
                mock_rotate.assert_called_once()
                self.assertEqual(result["project_goal"], "OK")
                self.assertTrue(os.path.isfile("plan.json"))
            finally:
                os.chdir(prev)

    def test_generate_plan_with_gemini_rotates_on_zero_rc_quota_text(self):
        with tempfile.TemporaryDirectory() as tmp:
            prev = os.getcwd()
            try:
                os.chdir(tmp)

                class DummyProc:
                    def __init__(self):
                        self.returncode = 0
                        self.pid = 202

                good_plan = json.dumps({
                    "project_goal": "Recovered",
                    "tasks": [{"id": 1, "description": "Init", "target_file": "app.py"}],
                })
                with (
                    patch("planner.subprocess.Popen", side_effect=[DummyProc(), DummyProc()]),
                    patch("planner._wait_planner_process", side_effect=["429 resource exhausted quota limit", good_plan]),
                    patch("planner.record_slot_rate_limit") as mock_rl,
                    patch("planner.rotate_to_next_account") as mock_rot,
                    patch("planner.record_slot_request"),
                    patch("planner.time.sleep"),
                    redirect_stdout(io.StringIO()),
                ):
                    result = generate_plan_with_gemini("Goal", model="gemini-3.8-flash-high")
                mock_rl.assert_called_once()
                mock_rot.assert_called_once()
                self.assertEqual(result["project_goal"], "Recovered")
            finally:
                os.chdir(prev)

    def test_generate_plan_with_gemini_rotates_away_from_auth_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            prev = os.getcwd()
            try:
                os.chdir(tmp)

                class DummyProc:
                    def __init__(self, rc):
                        self.returncode = rc
                        self.pid = 303

                good_plan = json.dumps({
                    "project_goal": "AuthOK",
                    "tasks": [{"id": 1, "description": "Init", "target_file": "app.py"}],
                })
                with (
                    patch("planner.subprocess.Popen", side_effect=[DummyProc(1), DummyProc(0)]),
                    patch("planner._wait_planner_process", side_effect=["Authentication required. Please visit the URL to log in:", good_plan]),
                    patch("planner.get_active_slot", return_value=3),
                    patch("planner.record_slot_auth_error") as mock_auth,
                    patch("planner.rotate_to_next_account", return_value=2) as mock_rot,
                    patch("planner.record_slot_request"),
                    patch("planner.time.sleep"),
                    redirect_stdout(io.StringIO()),
                ):
                    result = generate_plan_with_gemini("Goal", model="gemini-3.8-flash-high")
                mock_auth.assert_called_once_with(3)
                mock_rot.assert_called_once()
                self.assertEqual(result["project_goal"], "AuthOK")
            finally:
                os.chdir(prev)


if __name__ == "__main__":
    unittest.main()
