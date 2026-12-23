import os
import tempfile
import unittest
from unittest import mock

import launcher


class LauncherTests(unittest.TestCase):
    def test_launch_uses_project_directory_from_any_cwd(self):
        expected_dir = os.path.dirname(os.path.abspath(launcher.__file__))
        expected_app = os.path.join(expected_dir, "app.py")
        previous_cwd = os.getcwd()

        with tempfile.TemporaryDirectory() as other_dir:
            os.chdir(other_dir)
            try:
                with (
                    mock.patch.object(launcher, "_already_running", return_value=False),
                    mock.patch.object(launcher.sys, "platform", "linux"),
                    mock.patch.object(launcher.os.path, "isfile", return_value=True),
                    mock.patch.object(launcher.subprocess, "Popen") as popen,
                ):
                    self.assertEqual(launcher.main(), 0)
            finally:
                os.chdir(previous_cwd)

        popen.assert_called_once()
        args, kwargs = popen.call_args
        self.assertEqual(args[0], [launcher.sys.executable, expected_app])
        self.assertEqual(kwargs["cwd"], expected_dir)
        self.assertIs(kwargs["stdin"], launcher.subprocess.DEVNULL)


if __name__ == "__main__":
    unittest.main()
