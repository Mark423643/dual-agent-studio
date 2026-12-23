import unittest

from model_registry import (
    AGY_ARCHITECT_MODELS,
    AGY_REVIEWER_MODELS,
    ALLOWED_ARCHITECT_MODELS,
    ALLOWED_WORKER_MODELS,
    ARCHITECT_OPTIONS,
    DEFAULT_ARCHITECT_MODEL,
    DEFAULT_REVIEWER_MODEL,
    DEFAULT_WORKER_MODEL,
    REVIEWER_OPTIONS,
    WORKER_CAPACITY_FALLBACK,
    WORKER_OPTIONS,
    is_pro_pool_model,
    map_ui_label_to_model,
    next_pro_pool_model,
    render_html_options,
)


class ModelRegistryTests(unittest.TestCase):
    def test_defaults_and_helium_present_in_all_roles(self):
        self.assertIn(DEFAULT_ARCHITECT_MODEL, ALLOWED_ARCHITECT_MODELS)
        self.assertIn(DEFAULT_WORKER_MODEL, ALLOWED_WORKER_MODELS)
        self.assertIn(DEFAULT_REVIEWER_MODEL, ALLOWED_ARCHITECT_MODELS)

        for tier in ("low", "medium", "high", "xhigh"):
            helium_id = f"gemini-helium-{tier}"
            self.assertIn(helium_id, AGY_ARCHITECT_MODELS)
            self.assertIn(helium_id, AGY_REVIEWER_MODELS)
            self.assertIn(helium_id, ALLOWED_WORKER_MODELS)
            self.assertTrue(is_pro_pool_model(helium_id))

    def test_ui_labels_map_back_to_valid_models(self):
        for model_id, label, _group in ARCHITECT_OPTIONS:
            self.assertEqual(map_ui_label_to_model(label), model_id)
            self.assertIn(model_id, ALLOWED_ARCHITECT_MODELS)
        for model_id, label, _group in WORKER_OPTIONS:
            self.assertEqual(map_ui_label_to_model(label), model_id)
            self.assertIn(model_id, ALLOWED_WORKER_MODELS)
        for model_id, label, _group in REVIEWER_OPTIONS:
            self.assertEqual(map_ui_label_to_model(label), model_id)
            self.assertIn(model_id, ALLOWED_ARCHITECT_MODELS)

    def test_capacity_fallback_and_pro_pool_rotation(self):
        self.assertEqual(WORKER_CAPACITY_FALLBACK["gemini-helium-xhigh"], "gemini-helium-high")
        self.assertEqual(WORKER_CAPACITY_FALLBACK["gemini-helium-low"], "gemini-4-hydrogen-high")
        self.assertNotEqual(next_pro_pool_model("gemini-4-neon-medium"), "gemini-4-neon-medium")
        self.assertNotEqual(next_pro_pool_model("gemini-4-carbon-medium"), "gemini-4-carbon-medium")

    def test_render_html_options_uses_optgroup_and_marks_default(self):
        html = render_html_options(WORKER_OPTIONS, DEFAULT_WORKER_MODEL)
        self.assertIn("<optgroup label=", html)
        self.assertIn(f'value="{DEFAULT_WORKER_MODEL}" selected', html)
        self.assertIn('value="gemini-helium-high"', html)


if __name__ == "__main__":
    unittest.main()
