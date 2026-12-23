import io
import json
import os
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from reviewer import (
    _build_reviewer_prompt,
    _extract_reviewer_stream_text,
    _wait_reviewer_process,
    explain_exhausted_attempts,
    extract_review_verdict,
    review_code,
    review_code_with_kimi,
)


class ReviewerTests(unittest.TestCase):
    def test_verdict_must_be_explicit_line(self):
        self.assertTrue(extract_review_verdict("ВЕРДИКТ: ПРИНЯТО\nЗамечаний нет"))
        self.assertTrue(extract_review_verdict("• ВЕРДИКТ: ПРИНЯТО"))
        self.assertTrue(extract_review_verdict("# ВЕРДИКТ: ПРИНЯТО"))
        self.assertTrue(extract_review_verdict("**ВЕРДИКТ: ПРИНЯТО**"))
        self.assertTrue(extract_review_verdict("**`ВЕРДИКТ: ПРИНЯТО`.**"))
        self.assertFalse(extract_review_verdict("Фраза ВЕРДИКТ: ПРИНЯТО внутри пояснения"))
        self.assertFalse(extract_review_verdict("ВЕРДИКТ: ОТКЛОНЕНО"))
        self.assertFalse(extract_review_verdict("• ВЕРДИКТ: ОТКЛОНЕНО"))

    @patch("reviewer.review_code_with_kimi")
    @patch("reviewer.run_tests", return_value=(False, "Ran 0 tests"))
    def test_failed_tests_block_external_review(self, _tests, kimi):
        with tempfile.TemporaryDirectory() as temp_dir:
            previous = os.getcwd()
            try:
                os.chdir(temp_dir)
                self.assertFalse(review_code())
                with open("review_report.txt", encoding="utf-8") as report_file:
                    self.assertIn("Вердикт : ОТКЛОНЕНО", report_file.read())
            finally:
                os.chdir(previous)
        kimi.assert_not_called()

    @patch("reviewer._call_llm_for_explanation", return_value="ВЕРДИКТ: ОТКЛОНЕНО (ИСЧЕРПАН ЛИМИТ ПОПЫТОК)\n\n1. ЧТО НЕ ТАК: дефект А\n2. ПОЧЕМУ НЕВОЗМОЖНО: причина Б\n3. ДЕЙСТВИЯ: исправить В")
    def test_explain_exhausted_attempts_calls_llm_and_saves_report(self, mock_llm):
        with tempfile.TemporaryDirectory() as temp_dir:
            previous = os.getcwd()
            try:
                os.chdir(temp_dir)
                explanation = explain_exhausted_attempts("Тестовая цель", "Замечание 1", reviewer="kimi")
                self.assertIn("ВЕРДИКТ: ОТКЛОНЕНО (ИСЧЕРПАН ЛИМИТ ПОПЫТОК)", explanation)
                self.assertIn("ЧТО НЕ ТАК", explanation)
                self.assertTrue(os.path.exists("review_report.txt"))
                with open("review_report.txt", "r", encoding="utf-8") as f:
                    content = f.read()
                self.assertIn("ОТКЛОНЕНО (ИСЧЕРПАН ЛИМИТ ПОПЫТОК)", content)
            finally:
                os.chdir(previous)
        mock_llm.assert_called_once()

    @patch("reviewer._call_llm_for_explanation", return_value="")
    def test_explain_exhausted_attempts_fallback_when_llm_fails(self, _mock_llm):
        with tempfile.TemporaryDirectory() as temp_dir:
            previous = os.getcwd()
            try:
                os.chdir(temp_dir)
                explanation = explain_exhausted_attempts("Тестовая цель", "Критическая ошибка X", reviewer="kimi")
                self.assertIn("ВЕРДИКТ: ОТКЛОНЕНО (ИСЧЕРПАН ЛИМИТ ПОПЫТОК)", explanation)
                self.assertIn("Критическая ошибка X", explanation)
                self.assertIn("ПОЧЕМУ НЕВОЗМОЖНО СДАТЬ", explanation)
            finally:
                os.chdir(previous)

    def test_reviewer_prompt_uses_actual_plan_files_not_hardcoded_strategy(self):
        with tempfile.TemporaryDirectory() as tmp:
            prev = os.getcwd()
            try:
                os.chdir(tmp)
                with open("plan.json", "w", encoding="utf-8") as f:
                    json.dump({
                        "project_goal": "CS2",
                        "tasks": [
                            {"id": 1, "description": "Config", "target_file": "config.py"},
                            {"id": 2, "description": "Analyzer", "target_file": "analyzer.py"},
                        ],
                    }, f)
                prompt = _build_reviewer_prompt("CS2", "diff", True, "Ran 2 tests")
                self.assertIn("config.py", prompt)
                self.assertIn("analyzer.py", prompt)
                self.assertNotIn("strategy.py", prompt)
            finally:
                os.chdir(prev)

    def test_extract_reviewer_stream_text_unwraps_result_or_deltas(self):
        stream = (
            '{"event":"init","init":{}}\n'
            '{"event":"result","result":{"response":"ВЕРДИКТ: ПРИНЯТО\\nПроверено"}}\n'
        )
        self.assertEqual(_extract_reviewer_stream_text(stream), "ВЕРДИКТ: ПРИНЯТО\nПроверено")

    def test_wait_reviewer_process_kills_on_inactivity_and_marks_hung(self):
        class HangingStream:
            def readline(self):
                time.sleep(2.0)
                return ""

        class FakeProc:
            def __init__(self):
                self.pid = 88888
                self.returncode = None
                self.stdout = HangingStream()

            def wait(self, timeout=None):
                self.returncode = -1
                return -1

        proc = FakeProc()
        with patch("reviewer.subprocess.run") as mock_run, redirect_stdout(io.StringIO()):
            out = _wait_reviewer_process(proc, "Ревью", inactivity_timeout_seconds=1)
        self.assertIn("ревьюер завис", out)
        if os.name == "nt":
            mock_run.assert_called()

    def test_review_code_with_kimi_uses_inactivity_waiter(self):
        with tempfile.TemporaryDirectory() as tmp:
            prev = os.getcwd()
            try:
                os.chdir(tmp)
                with open("plan.json", "w", encoding="utf-8") as f:
                    json.dump({"project_goal": "Test", "tasks": []}, f)

                class FakeProc:
                    returncode = 0
                    pid = 555

                with (
                    patch("reviewer.collect_code", return_value=("Test", "")),
                    patch("reviewer.run_tests", return_value=(True, "Ran 1 test\nOK")),
                    patch("reviewer.prepare_review_payload", return_value="diff"),
                    patch("reviewer.subprocess.Popen", return_value=FakeProc()),
                    patch("reviewer._wait_reviewer_process", return_value="ВЕРДИКТ: ПРИНЯТО\nОк") as mock_wait,
                    redirect_stdout(io.StringIO()),
                ):
                    self.assertTrue(review_code_with_kimi())
                mock_wait.assert_called_once()
            finally:
                os.chdir(prev)

    def test_explain_exhausted_attempts_falls_back_to_gemini_and_handles_auto(self):
        with tempfile.TemporaryDirectory() as tmp:
            prev = os.getcwd()
            try:
                os.chdir(tmp)
                with (
                    patch("reviewer._call_llm_for_explanation", side_effect=["", "", "ВЕРДИКТ: ОТКЛОНЕНО (ИСЧЕРПАН ЛИМИТ ПОПЫТОК)\nOK"]) as mock_llm,
                    redirect_stdout(io.StringIO()),
                ):
                    res = explain_exhausted_attempts("Goal", "Error", reviewer="auto")
                self.assertIn("ВЕРДИКТ: ОТКЛОНЕНО", res)
                self.assertEqual(mock_llm.call_count, 3)
            finally:
                os.chdir(prev)

    def test_reviewer_run_tests_delegates_zero_test_rejection_to_qa_tester(self):
        from types import SimpleNamespace
        import reviewer
        result = SimpleNamespace(returncode=0, stdout="", stderr="Ran 0 tests in 0.000s\n\nOK")
        with (
            patch("qa_tester.subprocess.run", return_value=result),
            patch("qa_tester.detect_test_directory", return_value="tests"),
        ):
            ok, out = reviewer.run_tests()
        self.assertFalse(ok)
        self.assertIn("хотя бы одного теста", out)

    def test_clean_review_output_preserves_full_report_around_verdict(self):
        from reviewer import _clean_review_output
        raw = (
            "(node:1234) Warning: NODE_TLS_REJECT_UNAUTHORIZED\n"
            "## 1. Проверенные файлы\n"
            "- app.py: корректно\n"
            "## 2. Тесты\n"
            "- 83 теста пройдено\n"
            "ВЕРДИКТ: ПРИНЯТО"
        )
        cleaned = _clean_review_output(raw)
        self.assertIn("Проверенные файлы", cleaned)
        self.assertIn("83 теста пройдено", cleaned)
        self.assertIn("ВЕРДИКТ: ПРИНЯТО", cleaned)
        self.assertNotIn("NODE_TLS_REJECT_UNAUTHORIZED", cleaned)


if __name__ == "__main__":
    unittest.main()
