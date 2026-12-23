import json
import os
import tempfile
import unittest
import urllib.error
import urllib.request
from unittest.mock import patch

import remote_server


class FakeStdout:
    def __init__(self, lines):
        self.lines = lines
        self.closed = False

    def __iter__(self):
        return iter(self.lines)

    def close(self):
        self.closed = True


class FakeProcess:
    def __init__(self, lines, return_code=0):
        self.stdout = FakeStdout(lines)
        self.returncode = return_code
        self.pid = 12345

    def wait(self):
        return self.returncode

    def poll(self):
        return self.returncode


class RemoteServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp_home = tempfile.TemporaryDirectory()
        cls._fake_gemini = os.path.join(cls._tmp_home.name, ".gemini")
        os.makedirs(cls._fake_gemini, exist_ok=True)
        cls._orig_expanduser = remote_server.os.path.expanduser
        cls._home_patcher = patch(
            "remote_server.os.path.expanduser",
            side_effect=lambda p: cls._fake_gemini if p == "~/.gemini" else cls._orig_expanduser(p),
        )
        cls._home_patcher.start()
        cls._pro_patcher = patch("remote_server.switch_to_pro_slot", return_value=True)
        cls._pro_patcher.start()
        remote_server.start_remote_server(0)
        cls.base_url = f"http://127.0.0.1:{remote_server._server_port}"

    @classmethod
    def tearDownClass(cls):
        remote_server.stop_remote_server()
        cls._pro_patcher.stop()
        cls._home_patcher.stop()
        cls._tmp_home.cleanup()

    def setUp(self):
        remote_server.state = remote_server.RemoteState()
        remote_server.state.lan_url = remote_server._access_url("127.0.0.1", remote_server._server_port)

    def request(self, path, authorized=False, method="GET", payload=None):
        headers = {}
        data = None
        if authorized:
            headers["X-Access-Token"] = remote_server._ACCESS_TOKEN
        if payload is not None:
            data = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"
        return urllib.request.urlopen(
            urllib.request.Request(self.base_url + path, data=data, headers=headers, method=method),
            timeout=3,
        )

    def test_api_requires_access_token(self):
        with self.assertRaises(urllib.error.HTTPError) as context:
            self.request("/api/status")
        self.assertEqual(context.exception.code, 401)

    @patch("remote_server.get_account_status", return_value=[])
    def test_authorized_status_is_json(self, _accounts):
        with self.request("/api/status", authorized=True) as response:
            data = json.load(response)
        self.assertFalse(data["is_running"])
        self.assertIn("lan_url", data)

    def test_dashboard_uses_safe_dom_api(self):
        with self.request("/") as response:
            html = response.read().decode("utf-8")
        self.assertIn("textContent", html)
        self.assertNotIn("innerHTML", html)
        self.assertIn("@media (max-width: 480px)", html)

    def test_invalid_slot_is_rejected(self):
        with self.assertRaises(urllib.error.HTTPError) as context:
            self.request("/api/switch_slot", authorized=True, method="POST", payload={"slot": 9})
        self.assertEqual(context.exception.code, 400)

    def test_reset_is_rejected_while_running(self):
        remote_server.state.is_running = True
        with self.assertRaises(urllib.error.HTTPError) as context:
            self.request("/api/reset", authorized=True, method="POST", payload={})
        self.assertEqual(context.exception.code, 409)

    def test_successful_pipeline_reaches_final_state(self):
        run_id = remote_server.state.begin_run()
        process = FakeProcess(["[PHASE:PLANNING]\n", "[PHASE:COMPLETE:APPROVED]\n"])
        with patch("remote_server.subprocess.Popen", return_value=process):
            remote_server.RemoteHandler._run_pipeline_thread(None, "goal", run_id)
        self.assertFalse(remote_server.state.is_running)
        self.assertEqual(remote_server.state.active_step, 4)
        self.assertIsNone(remote_server.state.current_process)

    def test_stop_status_is_not_overwritten_by_worker(self):
        run_id = remote_server.state.begin_run()
        remote_server.state.stop_requested = True
        process = FakeProcess([], return_code=1)
        with patch("remote_server.subprocess.Popen", return_value=process):
            remote_server.RemoteHandler._run_pipeline_thread(None, "goal", run_id)
        self.assertEqual(remote_server.state.status_text, "● Остановлено пользователем")
        self.assertFalse(remote_server.state.is_running)

    def test_get_active_project_dir_uses_saved_project_if_exists(self):
        with tempfile.TemporaryDirectory() as fake_home, tempfile.TemporaryDirectory() as proj_dir:
            gem_dir = os.path.join(fake_home, ".gemini")
            os.makedirs(gem_dir, exist_ok=True)
            with open(os.path.join(gem_dir, "dual_agent_projects.json"), "w", encoding="utf-8") as f:
                json.dump({"current_project_dir": proj_dir}, f)
            with patch("remote_server.os.path.expanduser", return_value=gem_dir):
                self.assertEqual(remote_server._get_active_project_dir(), os.path.abspath(proj_dir))

    def test_rename_chat_endpoint_updates_plan_and_config(self):
        with tempfile.TemporaryDirectory() as fake_home, tempfile.TemporaryDirectory() as proj_dir:
            gem_dir = os.path.join(fake_home, ".gemini")
            os.makedirs(gem_dir, exist_ok=True)
            cfg_file = os.path.join(gem_dir, "dual_agent_projects.json")
            with open(cfg_file, "w", encoding="utf-8") as f:
                json.dump({"current_project_dir": proj_dir, "recent_projects": [proj_dir]}, f)

            with patch("remote_server.os.path.expanduser", return_value=gem_dir):
                response = self.request(
                    "/api/rename_chat",
                    authorized=True,
                    method="POST",
                    payload={"project_dir": proj_dir, "new_title": "Новое название чата"}
                )
                self.assertEqual(response.status, 200)
                body = json.loads(response.read().decode("utf-8"))
                self.assertEqual(body.get("status"), "ok")
                self.assertEqual(body.get("new_title"), "Новое название чата")

                plan_file = os.path.join(proj_dir, "plan.json")
                self.assertTrue(os.path.isfile(plan_file))
                with open(plan_file, "r", encoding="utf-8") as f:
                    plan_data = json.load(f)
                self.assertEqual(plan_data.get("project_goal"), "Новое название чата")

                with open(cfg_file, "r", encoding="utf-8") as f:
                    saved_cfg = json.load(f)
                chat_names = saved_cfg.get("chat_names", {})
                self.assertEqual(chat_names.get(os.path.abspath(proj_dir)), "Новое название чата")

    def test_dashboard_four_column_slots_and_role_selectors(self):
        response = self.request("/")
        self.assertEqual(response.status, 200)
        html = response.read().decode("utf-8")
        self.assertIn("repeat(4, minmax(0, 1fr))", html)
        self.assertIn("archSelect", html)
        self.assertIn("workSelect", html)
        self.assertIn("revSelect", html)
        self.assertIn("refreshQuotasButton", html)
        self.assertNotIn("innerHTML", html)

    def test_api_start_accepts_selected_models(self):
        with patch.object(remote_server.RemoteHandler, "_run_pipeline_thread") as run_mock:
            response = self.request(
                "/api/start",
                authorized=True,
                method="POST",
                payload={
                    "goal": "Тест выбора моделей",
                    "architect": "gemini-4-hydrogen-medium",
                    "worker": "gemini-3.8-flash-medium",
                    "reviewer": "gemini-4-argon-medium",
                },
            )
            self.assertEqual(response.status, 202)
            snap = remote_server.state.snapshot()
        self.assertEqual(snap["models"]["architect"], "gemini-4-hydrogen-medium")
        self.assertEqual(snap["models"]["worker"], "gemini-3.8-flash-medium")
        self.assertEqual(snap["models"]["reviewer"], "gemini-4-argon-medium")
        self.assertGreaterEqual(run_mock.call_count, 1)

    def test_switch_slot_is_rejected_while_running(self):
        remote_server.state.is_running = True
        with self.assertRaises(urllib.error.HTTPError) as context:
            self.request("/api/switch_slot", authorized=True, method="POST", payload={"slot": 1})
        self.assertEqual(context.exception.code, 409)

    def test_remote_ui_refreshes_immediately_after_slot_change(self):
        response = self.request("/")
        self.assertEqual(response.status, 200)
        html = response.read().decode("utf-8")
        switch_idx = html.index("async function switchSlot(slot)")
        rotate_idx = html.index("async function rotateSlot()")
        self.assertIn("await pollStatus();", html[switch_idx:rotate_idx])
        self.assertIn("await pollStatus();", html[rotate_idx:rotate_idx + 400])

    def test_status_exposes_elapsed_seconds_and_live_progress(self):
        remote_server.state.reset()
        remote_server.state.begin_external_run("● Конвейер выполняется")
        remote_server.state.started_at -= 14.0
        remote_server.state.step_started_at -= 6.0
        remote_server.state.add_log("[PROGRESS] Планирование... (6 сек, активен)")

        response = self.request("/api/status", authorized=True)
        self.assertEqual(response.status, 200)
        data = json.loads(response.read().decode("utf-8"))
        self.assertGreaterEqual(data.get("elapsed_seconds", 0), 14)
        self.assertGreaterEqual(data.get("step_elapsed_seconds", 0), 6)
        self.assertEqual(data.get("progress_text"), "Планирование... (6 сек, активен)")
        self.assertFalse(any("[PROGRESS]" in item for item in data.get("logs", [])))

        remote_server.state.finish_run("● Проект принят", active_step=4)
        done_resp = self.request("/api/status", authorized=True)
        done_data = json.loads(done_resp.read().decode("utf-8"))
        self.assertFalse(done_data.get("is_running"))
        self.assertGreaterEqual(done_data.get("elapsed_seconds", 0), 14)
        self.assertGreaterEqual(done_data.get("elapsed_ms", 0), 14000)
        self.assertIn("0", done_data.get("step_durations", {}))
        self.assertEqual(done_data.get("progress_text"), "")

    def test_remote_ui_includes_second_timers_and_progress_banner(self):
        response = self.request("/")
        self.assertEqual(response.status, 200)
        html = response.read().decode("utf-8")
        self.assertIn('<span class="timer-pill" id="pipelineTimer">', html)
        self.assertIn("remoteProgressBanner", html)
        self.assertIn("stepTimer0", html)
        self.assertIn("renderTimers", html)
        self.assertIn("stepDurations", html)
        self.assertIn("runAnchorMs", html)
        self.assertNotIn(r"сек\b", html)
        self.assertIn("window.setInterval(renderTimers, 1000)", html)

    def test_step_durations_recorded_across_phases(self):
        remote_server.state.reset()
        remote_server.state.begin_external_run("● Конвейер выполняется", architect="kimi", worker="gemini", reviewer="claude")
        remote_server.state.started_at -= 20.0
        remote_server.state.step_started_at -= 8.0
        remote_server.state.update_phase(1, "● Реализация кода")
        snap = remote_server.state.snapshot()
        self.assertGreaterEqual(snap["step_durations"].get("0", 0), 8)
        self.assertEqual(snap["models"]["architect"], "kimi")
        remote_server.state.finish_run("● Проект принят", active_step=4)
        # Повторный finish_run не должен затирать сохранённый статус и время
        first_elapsed = remote_server.state.finished_elapsed
        remote_server.state.finish_run("● Готов к запуску")
        self.assertEqual(remote_server.state.finished_elapsed, first_elapsed)

    def test_tunnel_providers_use_land_vps_and_remove_pinggy(self):
        with patch.dict(os.environ, {"LAND_VPS_HOST": "198.51.100.10"}):
            providers = remote_server._build_tunnel_providers(8080)
        names = [item[0] for item in providers]
        self.assertEqual(names[0], "landvps")
        self.assertNotIn("pinggy", names)
        vps_cmd_str = " ".join(providers[0][1])
        self.assertIn("198.51.100.10", vps_cmd_str)
        self.assertNotIn("a.pinggy.io", " ".join(" ".join(p[1]) for p in providers))

    def test_stop_endpoint_terminates_external_process(self):
        class DummyProc:
            pid = 999999

            def poll(self):
                return None

        proc = DummyProc()
        remote_server.state.begin_external_run("● Конвейер выполняется", process=proc)
        with (
            patch("remote_server._terminate_process_tree") as kill_mock,
            patch("remote_server.switch_to_pro_slot", return_value=True) as pro_mock,
        ):
            response = self.request("/api/stop", authorized=True, method="POST", payload={})
            self.assertEqual(response.status, 200)
        kill_mock.assert_called_once_with(proc)
        pro_mock.assert_called_once()
        self.assertFalse(remote_server.state.is_running)
        self.assertTrue(remote_server.state.stop_requested)
        self.assertIsNone(remote_server.state.current_process)

    def test_qr_and_report_endpoints_work(self):
        with self.request("/qr", authorized=True) as resp:
            self.assertEqual(resp.status, 200)
            self.assertTrue(resp.read().startswith(b"\x89PNG"))
        with self.request("/api/projects", authorized=True) as resp:
            data = json.load(resp)
            self.assertIn("current_project_dir", data)
        with self.request("/api/plan", authorized=True) as resp:
            plan = json.load(resp)
            self.assertIn("tasks", plan)
        with self.request("/api/qa", authorized=True) as resp:
            self.assertEqual(resp.status, 200)
        with self.request("/api/review", authorized=True) as resp:
            self.assertEqual(resp.status, 200)

    def test_cookie_issued_on_token_visit_allows_subsequent_access_without_query(self):
        with self.request(f"/?token={remote_server._ACCESS_TOKEN}") as resp:
            self.assertEqual(resp.status, 200)
            set_cookie = resp.headers.get("Set-Cookie", "")
            self.assertIn("studio_token=", set_cookie)
            cookie_pair = set_cookie.split(";", 1)[0]
            html = resp.read().decode("utf-8")
            self.assertIn("localStorage", html)
            self.assertNotIn("history.replaceState", html)
            self.assertNotIn("innerHTML", html)

        # Повторный запрос без ?token= и без заголовка X-Access-Token, только с Cookie
        req = urllib.request.Request(self.base_url + "/api/status", headers={"Cookie": cookie_pair})
        with urllib.request.urlopen(req, timeout=3) as status_resp:
            self.assertEqual(status_resp.status, 200)
            payload = json.load(status_resp)
            self.assertIn("is_running", payload)

    def test_api_auth_endpoint_and_persistent_token_storage(self):
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self.request("/api/auth", authorized=False, method="POST", payload={"token": "wrong-token"})
        self.assertEqual(ctx.exception.code, 401)

        with self.request("/api/auth", authorized=False, method="POST", payload={"token": remote_server._ACCESS_TOKEN}) as resp:
            self.assertEqual(resp.status, 200)
            self.assertIn("studio_token=", resp.headers.get("Set-Cookie", ""))

        with tempfile.TemporaryDirectory() as fake_home:
            gem_dir = os.path.join(fake_home, ".gemini")
            with patch("remote_server.os.path.expanduser", return_value=gem_dir):
                tok1 = remote_server._load_or_create_access_token()
                tok2 = remote_server._load_or_create_access_token()
            self.assertGreaterEqual(len(tok1), 16)
            self.assertEqual(tok1, tok2)

    def test_api_start_accepts_large_goal_and_new_pro_models(self):
        large_goal = "Подробное ТЗ для сервиса " * 400  # ~10000 символов (> 4000)
        with patch.object(remote_server.RemoteHandler, "_run_pipeline_thread") as run_mock:
            response = self.request(
                "/api/start",
                authorized=True,
                method="POST",
                payload={
                    "goal": large_goal,
                    "architect": "gemini-4-hydrogen-xhigh",
                    "worker": "gemini-helium-high",
                    "reviewer": "gemini-4-carbon-high",
                },
            )
            self.assertEqual(response.status, 202)
            snap = remote_server.state.snapshot()
        self.assertEqual(snap["models"]["architect"], "gemini-4-hydrogen-xhigh")
        self.assertEqual(snap["models"]["worker"], "gemini-helium-high")
        self.assertEqual(snap["models"]["reviewer"], "gemini-4-carbon-high")
        run_mock.assert_called_once()

        with self.request("/") as dash_resp:
            html = dash_resp.read().decode("utf-8")
        self.assertIn('value="gemini-4-hydrogen-xhigh"', html)
        self.assertIn('value="gemini-helium-high"', html)
        self.assertIn('value="gemini-4-carbon-high"', html)


if __name__ == "__main__":
    unittest.main()
