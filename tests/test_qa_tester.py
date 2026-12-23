import os
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from qa_tester import _extract_test_count, _get_python_interpreter, run_tests


class QaTests(unittest.TestCase):
    def test_zero_tests_is_failure_even_with_zero_return_code(self):
        result = SimpleNamespace(returncode=0, stdout="", stderr="Ran 0 tests in 0.000s\n\nOK")
        with patch("qa_tester.subprocess.run", return_value=result), \
             patch("qa_tester.detect_test_directory", return_value="tests"):
            success, output = run_tests()
        self.assertFalse(success)
        self.assertIn("хотя бы одного теста", output)

    def test_extracts_test_count(self):
        self.assertEqual(_extract_test_count("Ran 17 tests in 0.100s"), 17)
        self.assertIsNone(_extract_test_count("Нет сводки"))

    def test_planned_test_files_preferred_over_discovery(self):
        result = SimpleNamespace(returncode=0, stdout="Ran 5 tests in 0.050s\n\nOK", stderr="")
        with patch("qa_tester.get_planned_test_files", return_value=["tests/test_sample.py"]), \
             patch("qa_tester.subprocess.run", return_value=result) as mock_run:
            success, output = run_tests()
            self.assertTrue(success)
            self.assertIn("tests/test_sample.py", mock_run.call_args[0][0])

    def test_frozen_interpreter_uses_exe_dir_venv(self):
        with tempfile.TemporaryDirectory() as exe_dir, tempfile.TemporaryDirectory() as proj_dir:
            venv_py = os.path.join(exe_dir, ".venv", "Scripts", "python.exe")
            os.makedirs(os.path.dirname(venv_py), exist_ok=True)
            with open(venv_py, "wb") as f:
                f.write(b"")
            fake_exe = os.path.join(exe_dir, "DualAgentStudio.exe")
            prev = os.getcwd()
            try:
                os.chdir(proj_dir)
                with patch.object(sys, "frozen", True, create=True), patch.object(sys, "executable", fake_exe):
                    self.assertEqual(os.path.abspath(_get_python_interpreter()), os.path.abspath(venv_py))
            finally:
                os.chdir(prev)


if __name__ == "__main__":
    unittest.main()
