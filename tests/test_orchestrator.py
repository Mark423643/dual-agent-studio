import io
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from orchestrator import main, run_dual_agent_pipeline


class OrchestratorTests(unittest.TestCase):
    def _run_in_temp_dir(self, *args, **kwargs):
        with tempfile.TemporaryDirectory() as tmp:
            prev = os.getcwd()
            try:
                os.chdir(tmp)
                with (
                    patch("orchestrator.switch_to_worker_slot", return_value=1),
                    patch("orchestrator.switch_to_pro_slot", return_value=True),
                ):
                    return run_dual_agent_pipeline(*args, **kwargs)
            finally:
                os.chdir(prev)

    @patch("orchestrator.explain_exhausted_attempts", return_value="Диагностика ошибок")
    @patch("orchestrator.review_code")
    @patch("orchestrator.run_qa_suite", return_value=(False, "failed"))
    @patch("orchestrator.execute_plan_with_gemini", return_value=True)
    @patch("orchestrator.generate_plan", return_value={"project_goal": "goal", "tasks": [{}]})
    def test_failed_qa_blocks_review_and_success(self, _plan, _worker, _qa, review, explainer):
        with redirect_stdout(io.StringIO()):
            result = self._run_in_temp_dir("goal", max_attempts=2)
        self.assertFalse(result)
        review.assert_not_called()
        explainer.assert_called_once()

    @patch("orchestrator.review_code", return_value=True)
    @patch("orchestrator.run_qa_suite", return_value=(True, "ok"))
    @patch("orchestrator.execute_plan_with_gemini", return_value=True)
    @patch("orchestrator.generate_plan", return_value={"project_goal": "goal", "tasks": [{}]})
    def test_success_requires_qa_and_review(self, _plan, _worker, _qa, _review):
        with redirect_stdout(io.StringIO()):
            self.assertTrue(self._run_in_temp_dir("goal", max_attempts=5))

    @patch("orchestrator.review_code", side_effect=[False, True])
    @patch("orchestrator.run_qa_suite", return_value=(True, "ok"))
    @patch("orchestrator.execute_plan_with_gemini", return_value=True)
    @patch("orchestrator.generate_plan", return_value={"project_goal": "goal", "tasks": [{}]})
    def test_retry_loop_success_on_second_attempt(self, plan_mock, _worker, _qa, review_mock):
        with redirect_stdout(io.StringIO()):
            self.assertTrue(self._run_in_temp_dir("goal", max_attempts=5))
        self.assertEqual(review_mock.call_count, 2)
        self.assertEqual(plan_mock.call_count, 2)

    @patch("orchestrator.explain_exhausted_attempts", return_value="Причина: нерешаемый конфликт спецификации")
    @patch("orchestrator.review_code", return_value=False)
    @patch("orchestrator.run_qa_suite", return_value=(True, "ok"))
    @patch("orchestrator.execute_plan_with_gemini", return_value=True)
    @patch("orchestrator.generate_plan", return_value={"project_goal": "goal", "tasks": [{}]})
    def test_retry_loop_exhausts_five_attempts_and_calls_explainer(self, plan_mock, _worker, _qa, review_mock, explainer_mock):
        output = io.StringIO()
        with redirect_stdout(output):
            result = self._run_in_temp_dir("goal", max_attempts=5)
        self.assertFalse(result)
        self.assertEqual(review_mock.call_count, 5)
        self.assertEqual(plan_mock.call_count, 5)
        explainer_mock.assert_called_once()
        self.assertIn("ФИНАЛЬНЫЙ АНАЛИЗ РЕВЬЮЕРА", output.getvalue())
        self.assertIn("Причина: нерешаемый конфликт спецификации", output.getvalue())

    def test_empty_goal_does_not_wait_for_noninteractive_input(self):
        output = io.StringIO()
        with (
            patch("orchestrator.sys.stdin", io.StringIO("")),
            redirect_stdout(output),
        ):
            result = main([""])
        self.assertEqual(result, 1)
        self.assertIn("цель проекта не может быть пустой", output.getvalue())

    @patch("orchestrator.run_dual_agent_pipeline", return_value=True)
    def test_goal_file_argument_reads_large_goal(self, run_mock):
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", delete=False) as gf:
            gf.write("Большая цель из файла " * 100)
            gf_path = gf.name
        try:
            res = main(["--goal-file", gf_path])
            self.assertEqual(res, 0)
            run_mock.assert_called_once()
            self.assertEqual(run_mock.call_args[0][0], ("Большая цель из файла " * 100).strip())
        finally:
            if os.path.isfile(gf_path):
                os.remove(gf_path)

    @patch("orchestrator.switch_to_pro_slot", return_value=True)
    @patch("orchestrator.switch_to_worker_slot", return_value=1)
    @patch("orchestrator.review_code", side_effect=RuntimeError("boom"))
    @patch("orchestrator.run_qa_suite", return_value=(True, "ok"))
    @patch("orchestrator.execute_plan_with_gemini", return_value=True)
    @patch("orchestrator.generate_plan", return_value={"project_goal": "goal", "tasks": [{}]})
    def test_restores_pro_slot_even_on_exception(self, _plan, _worker, _qa, _review, _to_worker, to_pro):
        with tempfile.TemporaryDirectory() as tmp:
            prev = os.getcwd()
            try:
                os.chdir(tmp)
                with self.assertRaises(RuntimeError), redirect_stdout(io.StringIO()):
                    run_dual_agent_pipeline("goal", max_attempts=1)
            finally:
                os.chdir(prev)
        to_pro.assert_called_once()

    @patch("orchestrator.switch_to_pro_slot", return_value=True)
    @patch("orchestrator.switch_to_worker_slot", return_value=1)
    @patch("orchestrator.explain_exhausted_attempts")
    @patch("orchestrator.generate_plan", return_value={"project_goal": "goal", "tasks": [{}]})
    def test_stops_iterations_immediately_on_fatal_eligibility_error(self, plan_mock, explain_mock, _to_worker, to_pro):
        from cli_utils import set_fatal_pipeline_error

        def fake_worker(**_kwargs):
            set_fatal_pipeline_error("eligibility", "Eligibility check failed")
            return False

        output = io.StringIO()
        with tempfile.TemporaryDirectory() as tmp:
            prev = os.getcwd()
            try:
                os.chdir(tmp)
                with (
                    patch("orchestrator.execute_plan_with_gemini", side_effect=fake_worker) as worker_mock,
                    redirect_stdout(output),
                ):
                    approved = run_dual_agent_pipeline("goal", max_attempts=5)
            finally:
                os.chdir(prev)

        self.assertFalse(approved)
        self.assertEqual(plan_mock.call_count, 1)
        self.assertEqual(worker_mock.call_count, 1)
        explain_mock.assert_not_called()
        to_pro.assert_called_once()
        self.assertIn("Повторные итерации отключены", output.getvalue())
        self.assertIn("[PHASE:COMPLETE:REJECTED]", output.getvalue())


if __name__ == "__main__":
    unittest.main()
