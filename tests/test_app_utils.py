import unittest

import customtkinter as ctk

from app import _SafeStream, GoalTextbox


class SafeStreamTests(unittest.TestCase):
    def test_stream_without_console_has_read_only_compatible_metadata(self):
        stream = _SafeStream()
        self.assertEqual(stream.encoding, "utf-8")
        self.assertEqual(stream.errors, "replace")
        self.assertFalse(stream.isatty())
        self.assertIs(stream.buffer, stream)
        self.assertEqual(stream.write("Проверка"), 8)
        stream.flush()


class GoalTextboxTests(unittest.TestCase):
    def test_goal_textbox_operations_and_large_paste(self):
        root = ctk.CTk()
        root.withdraw()
        try:
            gt = GoalTextbox(root, placeholder_text="Тестовый плейсхолдер", height=46)
            self.assertEqual(gt.get(), "")
            gt.insert(0, "Короткая цель")
            self.assertEqual(gt.get(), "Короткая цель")
            gt.delete(0, "end")
            self.assertEqual(gt.get(), "")
            gt.set("Новая цель")
            self.assertEqual(gt.get(), "Новая цель")

            huge_text = "Большой текст с описанием задачи и логами\n" * 2500
            gt.set(huge_text)
            self.assertTrue(len(gt.get()) > 50000)
            gt.delete(0, "end")
            self.assertEqual(gt.get(), "")
        finally:
            root.destroy()

    def test_set_chat_name_does_not_overwrite_entry_goal(self):
        import json
        import os
        import tempfile
        from unittest.mock import MagicMock
        from app import DualAgentApp

        with tempfile.TemporaryDirectory() as tmp:
            dummy = DualAgentApp.__new__(DualAgentApp)
            dummy.current_project_dir = tmp
            dummy.chat_names = {}
            dummy.entry_goal = MagicMock()
            dummy._save_projects_state = MagicMock()
            dummy.refresh_plan_view = MagicMock()
            dummy._render_projects_list = MagicMock()
            dummy.log = MagicMock()

            ok = DualAgentApp.set_chat_name(dummy, tmp, "Новое имя пространства")
            self.assertTrue(ok)
            self.assertEqual(dummy.chat_names[os.path.abspath(tmp)], "Новое имя пространства")
            dummy.entry_goal.insert.assert_not_called()
            dummy.entry_goal.delete.assert_not_called()
            with open(os.path.join(tmp, "plan.json"), "r", encoding="utf-8") as f:
                self.assertEqual(json.load(f)["project_goal"], "Новое имя пространства")

    def test_main_window_shows_quota_boxes_on_normal_height(self):
        from unittest.mock import patch
        from app import DualAgentApp

        with (
            patch.object(DualAgentApp, "_start_background_services", lambda self: None),
            patch.object(DualAgentApp, "_auto_refresh_quotas", lambda self: None),
            patch.object(DualAgentApp, "_ensure_default_pro_slot", lambda self: None),
        ):
            app = DualAgentApp()
            try:
                if getattr(app, "_target_height", 900) >= 800:
                    self.assertFalse(app._compact_layout)
                    for card in app.slot_ui_cards:
                        self.assertEqual(card["quota_box"].winfo_manager(), "pack")
            finally:
                app._on_close()


if __name__ == "__main__":
    unittest.main()
