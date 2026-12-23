"""
Unit tests for spice_next_core.auth.jwt_token_validator, api/controls.get_controls
and api/app_version_policy. No Frappe DB required: get_controls runs with
Spice Settings and the User App Control lookup patched, matching the style of
tests/test_auth.py.
"""

import inspect
import unittest
from unittest import mock

from spice_next_core.api import controls
from spice_next_core.api.app_version_policy import (
    merge_version_policy,
    override_errors,
    version_settings_errors,
)
from spice_next_core.auth.jwt_token_validator import JWTDecodeError, JWTTokenValidator


class TestJWTTokenValidator(unittest.TestCase):

    def setUp(self):
        self.validator = JWTTokenValidator()

    def test_missing_header_raises(self):
        with self.assertRaises(JWTDecodeError):
            self.validator.extract_user_id(None)

    def test_non_bearer_header_raises(self):
        with self.assertRaises(JWTDecodeError):
            self.validator.extract_user_id("Basic abc123")

    def test_empty_bearer_token_raises(self):
        with self.assertRaises(JWTDecodeError):
            self.validator.extract_user_id("Bearer ")

    def test_valid_token_extracts_sub(self):
        token = (
            "eyJhbGciOiJub25lIiwidHlwIjoiSldUIn0."
            "eyJzdWIiOiJleHQtdXNlci00MiJ9."
        )
        user_id = self.validator.extract_user_id(f"Bearer {token}")
        self.assertEqual(user_id, "ext-user-42")

    def test_token_without_sub_claim_raises(self):
        token = (
            "eyJhbGciOiJub25lIiwidHlwIjoiSldUIn0."
            "eyJpYXQiOjE3NTE1MDAwMDB9."
        )
        with self.assertRaises(JWTDecodeError):
            self.validator.extract_user_id(f"Bearer {token}")

    def test_malformed_token_raises(self):
        with self.assertRaises(JWTDecodeError):
            self.validator.extract_user_id("Bearer not-a-jwt")


class _Doc(dict):
    """Stands in for a Frappe Document: attribute access plus .get()."""

    def __getattr__(self, name):
        return self.get(name)


SETTINGS = {
    "min_app_version_code": 18,
    "min_app_version": "1.4.0",
    "latest_app_version_code": 21,
    "latest_app_version": "1.6.2",
    "default_language": "en",
    "ai_feature_enabled": 0,
    "step1_summary_enabled": 1,
    "step1_asr_enabled": 1,
    "step2_asr_enabled": 1,
    "step3_summary_enabled": 1,
    "step3_referral_alert_enabled": 1,
    "step3_whatsapp_enabled": 1,
    "vad_enter_margin_db": 9,
    "vad_sustain_margin_db": 6,
    "vad_floor_ceiling_dbfs": -35,
    "vad_floor_alpha": 0.08,
    "vad_bootstrap_ms": 500,
    "vad_debounce_ms": 180,
    "vad_hangover_ms": 700,
    "vad_preroll_ms": 350,
}


class TestGetControls(unittest.TestCase):
    """Runs the real api/controls.get_controls with Frappe access patched."""

    def _call(self, override=None, settings=None):
        doc = _Doc({**SETTINGS, **(settings or {})})
        raw = inspect.unwrap(controls.get_controls)  # past whitelist + remote auth
        with mock.patch.object(controls, "current_remote_user_id", return_value="u-1"), \
                mock.patch.object(controls.frappe, "get_single", return_value=doc) as single, \
                mock.patch.object(controls, "_get_user_override", return_value=override) as lookup:
            result = raw()
        single.assert_called_once_with("Spice Settings")
        lookup.assert_called_once_with("u-1")
        return result

    def test_no_override_uses_system_values(self):
        result = self._call()
        self.assertEqual(result["minAppVersionCode"], 18)
        self.assertEqual(result["minAppVersion"], "1.4.0")
        self.assertEqual(result["latestAppVersionCode"], 21)
        self.assertEqual(result["latestAppVersion"], "1.6.2")
        self.assertEqual(result["language"], "en")
        self.assertFalse(result["AIFeature"])
        self.assertTrue(all(result["aiWidgets"].values()))
        self.assertEqual(result["vadTuning"]["preRollMs"], 350)

    def test_full_override_wins(self):
        result = self._call({
            "min_app_version_code": 1,
            "min_app_version": "1.0.0",
            "selected_language": "bn",
            "ai_feature": 1,
        })
        self.assertEqual(result["minAppVersionCode"], 1)
        self.assertEqual(result["minAppVersion"], "1.0.0")
        self.assertEqual(result["language"], "bn")
        self.assertTrue(result["AIFeature"])
        self.assertEqual(result["latestAppVersionCode"], 21)  # never overridden
        self.assertEqual(result["latestAppVersion"], "1.6.2")

    def test_partial_override_falls_back_per_field(self):
        result = self._call({
            "min_app_version_code": 0,
            "min_app_version": "",
            "selected_language": "bn",
            "ai_feature": 0,
        })
        self.assertEqual(result["minAppVersionCode"], 18)  # blank -> system
        self.assertEqual(result["minAppVersion"], "1.4.0")
        self.assertEqual(result["language"], "bn")         # overridden
        self.assertFalse(result["AIFeature"])               # row exists -> its value wins

    def test_unset_codes_are_zero(self):
        result = self._call(settings={
            "min_app_version_code": 0, "min_app_version": "",
            "latest_app_version_code": 0, "latest_app_version": "",
        })
        self.assertEqual(result["minAppVersionCode"], 0)
        self.assertEqual(result["latestAppVersionCode"], 0)


class TestMergeVersionPolicy(unittest.TestCase):
    """Runs the real api/app_version_policy.merge_version_policy (no DB needed)."""

    SETTINGS = {
        "min_app_version_code": 18,
        "min_app_version": "1.1.3",
        "latest_app_version_code": 21,
        "latest_app_version": "1.1.5",
    }

    def test_no_override_uses_system_values(self):
        self.assertEqual(
            merge_version_policy(self.SETTINGS, None),
            {
                "minAppVersionCode": 18,
                "minAppVersion": "1.1.3",
                "latestAppVersionCode": 21,
                "latestAppVersion": "1.1.5",
            },
        )

    def test_user_override_lowers_minimum(self):
        result = merge_version_policy(
            self.SETTINGS, {"min_app_version_code": 1, "min_app_version": "1.0.0"}
        )
        self.assertEqual(result["minAppVersionCode"], 1)
        self.assertEqual(result["minAppVersion"], "1.0.0")
        self.assertEqual(result["latestAppVersionCode"], 21)  # never overridden

    def test_zero_or_blank_override_falls_back(self):
        result = merge_version_policy(
            self.SETTINGS, {"min_app_version_code": 0, "min_app_version": ""}
        )
        self.assertEqual(result["minAppVersionCode"], 18)
        self.assertEqual(result["minAppVersion"], "1.1.3")

    def test_unset_settings_read_as_zero_and_blank(self):
        self.assertEqual(
            merge_version_policy({}, None),
            {
                "minAppVersionCode": 0,
                "minAppVersion": "",
                "latestAppVersionCode": 0,
                "latestAppVersion": "",
            },
        )

    def test_name_only_override_keeps_the_system_pair(self):
        result = merge_version_policy(self.SETTINGS, {"min_app_version": "1.0.0"})
        self.assertEqual(result["minAppVersionCode"], 18)
        self.assertEqual(result["minAppVersion"], "1.1.3")

    def test_code_only_override_keeps_the_system_name(self):
        result = merge_version_policy(self.SETTINGS, {"min_app_version_code": 1})
        self.assertEqual(result["minAppVersionCode"], 1)
        self.assertEqual(result["minAppVersion"], "1.1.3")

    def test_bad_code_values_read_as_zero(self):
        result = merge_version_policy(
            {"min_app_version_code": "abc", "latest_app_version_code": -5}, None
        )
        self.assertEqual(result["minAppVersionCode"], 0)
        self.assertEqual(result["latestAppVersionCode"], 0)


class TestVersionValidation(unittest.TestCase):
    """The Spice Settings / User App Control validate() rules."""

    VALID = {
        "min_app_version_code": 18,
        "min_app_version": "1.1.3",
        "latest_app_version_code": 21,
        "latest_app_version": "1.1.5",
    }

    def test_valid_settings_pass(self):
        self.assertEqual(version_settings_errors(self.VALID), [])

    def test_unset_codes_pass(self):
        self.assertEqual(version_settings_errors({}), [])

    def test_minimum_above_latest_is_rejected(self):
        errors = version_settings_errors({**self.VALID, "min_app_version_code": 180})
        self.assertEqual(len(errors), 1)
        self.assertIn("180", errors[0])

    def test_minimum_without_latest_passes(self):
        settings = {**self.VALID, "latest_app_version_code": 0, "latest_app_version": ""}
        self.assertEqual(version_settings_errors(settings), [])

    def test_equal_minimum_and_latest_pass(self):
        settings = {**self.VALID, "latest_app_version_code": 18}
        self.assertEqual(version_settings_errors(settings), [])

    def test_code_without_name_is_rejected(self):
        settings = {**self.VALID, "min_app_version": " ", "latest_app_version": ""}
        self.assertEqual(len(version_settings_errors(settings)), 2)

    def test_override_name_without_code_is_rejected(self):
        self.assertEqual(
            len(override_errors({"min_app_version": "1.0.0", "min_app_version_code": 0})),
            1,
        )

    def test_override_code_alone_passes(self):
        # The documented QA exemption: code 1, no name needed.
        self.assertEqual(override_errors({"min_app_version_code": 1}), [])

    def test_empty_override_passes(self):
        self.assertEqual(override_errors({}), [])


class TestAiWidgetsAndVadTuning(unittest.TestCase):
    """Mirrors api/controls._ai_widgets and _vad_tuning without DB access."""

    @staticmethod
    def _ai_widgets(settings):
        return {
            "step1SummaryEnabled": bool(settings["step1_summary_enabled"]),
            "step1AsrEnabled": bool(settings["step1_asr_enabled"]),
            "step2AsrEnabled": bool(settings["step2_asr_enabled"]),
            "step3SummaryEnabled": bool(settings["step3_summary_enabled"]),
            "step3ReferralAlertEnabled": bool(settings["step3_referral_alert_enabled"]),
            "step3WhatsAppEnabled": bool(settings["step3_whatsapp_enabled"]),
        }

    @staticmethod
    def _vad_tuning(settings):
        return {
            "enterMarginDb": settings["vad_enter_margin_db"],
            "sustainMarginDb": settings["vad_sustain_margin_db"],
            "floorCeilingDbfs": settings["vad_floor_ceiling_dbfs"],
            "floorAlpha": settings["vad_floor_alpha"],
            "bootstrapMs": settings["vad_bootstrap_ms"],
            "debounceMs": settings["vad_debounce_ms"],
            "hangoverMs": settings["vad_hangover_ms"],
            "preRollMs": settings["vad_preroll_ms"],
        }

    def test_ai_widgets_all_enabled_by_default(self):
        settings = {
            "step1_summary_enabled": 1,
            "step1_asr_enabled": 1,
            "step2_asr_enabled": 1,
            "step3_summary_enabled": 1,
            "step3_referral_alert_enabled": 1,
            "step3_whatsapp_enabled": 1,
        }
        result = self._ai_widgets(settings)
        self.assertTrue(all(result.values()))

    def test_ai_widgets_reflects_individually_disabled_toggle(self):
        settings = {
            "step1_summary_enabled": 1,
            "step1_asr_enabled": 0,
            "step2_asr_enabled": 1,
            "step3_summary_enabled": 1,
            "step3_referral_alert_enabled": 1,
            "step3_whatsapp_enabled": 1,
        }
        result = self._ai_widgets(settings)
        self.assertFalse(result["step1AsrEnabled"])
        self.assertTrue(result["step1SummaryEnabled"])
        self.assertTrue(result["step2AsrEnabled"])

    def test_vad_tuning_matches_flutter_factory_defaults(self):
        settings = {
            "vad_enter_margin_db": 9,
            "vad_sustain_margin_db": 6,
            "vad_floor_ceiling_dbfs": -35,
            "vad_floor_alpha": 0.08,
            "vad_bootstrap_ms": 500,
            "vad_debounce_ms": 180,
            "vad_hangover_ms": 700,
            "vad_preroll_ms": 350,
        }
        result = self._vad_tuning(settings)
        self.assertEqual(result["enterMarginDb"], 9)
        self.assertEqual(result["floorCeilingDbfs"], -35)
        self.assertEqual(result["preRollMs"], 350)


if __name__ == "__main__":
    unittest.main()
