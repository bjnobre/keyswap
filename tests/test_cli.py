import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


MODULE_PATH = Path(__file__).resolve().parents[1] / "keyswap.py"
SPEC = importlib.util.spec_from_file_location("keyswap_cli_under_test", MODULE_PATH)
keyswap = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
sys.modules[SPEC.name] = keyswap
SPEC.loader.exec_module(keyswap)


class CliTests(unittest.TestCase):
    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.config_path = Path(self.temporary_directory.name) / "config.json"
        self.config = {
            "devices": "auto",
            "substitutions": {"C-nk_minus": "="},
            "expansions": {":sig": "Kind regards"},
            "xkb": {"layout": "br"},
        }
        self.write_config()

    def tearDown(self):
        self.temporary_directory.cleanup()

    def write_config(self):
        self.config_path.write_text(
            json.dumps(self.config, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    def run_cli(self, *arguments):
        stdout = io.StringIO()
        stderr = io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            result = keyswap.main(["--config", str(self.config_path), *arguments])
        return result, stdout.getvalue(), stderr.getvalue()

    def read_config(self):
        return json.loads(self.config_path.read_text(encoding="utf-8"))

    def test_list_all_uses_expansion_cli_terminology(self):
        result, stdout, stderr = self.run_cli("list", "all")

        self.assertEqual(result, 0)
        self.assertEqual(stderr, "")
        self.assertIn("substitutions:", stdout)
        self.assertIn("C-nk_minus -> '='", stdout)
        self.assertIn("expansions:", stdout)
        self.assertIn("':sig' -> 'Kind regards'", stdout)

    def test_list_can_show_only_substitutions(self):
        result, stdout, _stderr = self.run_cli("list", "substitutions")

        self.assertEqual(result, 0)
        self.assertIn("substitutions:", stdout)
        self.assertNotIn("expansions:", stdout)

    def test_add_substitution(self):
        result, _stdout, stderr = self.run_cli(
            "add", "substitution", "C-nk_delete", "."
        )

        self.assertEqual(result, 0)
        self.assertEqual(stderr, "")
        self.assertEqual(
            self.read_config()["substitutions"]["C-nk_delete"],
            ".",
        )

    def test_add_expansion_writes_expansions_format(self):
        result, _stdout, _stderr = self.run_cli(
            "add", "expansion", ":phone", "1234"
        )

        self.assertEqual(result, 0)
        config = self.read_config()
        self.assertEqual(config["expansions"][":phone"], "1234")
        self.assertNotIn("sequences", config)

    def test_add_refuses_duplicate_without_force(self):
        before = self.config_path.read_text(encoding="utf-8")

        result, _stdout, stderr = self.run_cli(
            "add", "substitution", "C-nk_minus", "new"
        )

        self.assertEqual(result, 2)
        self.assertIn("already exists", stderr)
        self.assertEqual(self.config_path.read_text(encoding="utf-8"), before)

    def test_add_force_replaces_duplicate(self):
        result, _stdout, _stderr = self.run_cli(
            "add", "substitution", "C-nk_minus", "new", "--force"
        )

        self.assertEqual(result, 0)
        self.assertEqual(
            self.read_config()["substitutions"]["C-nk_minus"],
            "new",
        )

    def test_invalid_addition_does_not_modify_config(self):
        before = self.config_path.read_text(encoding="utf-8")

        result, _stdout, stderr = self.run_cli(
            "add", "substitution", "invalid-modifier-x", "value"
        )

        self.assertEqual(result, 2)
        self.assertIn("invalid change", stderr)
        self.assertEqual(self.config_path.read_text(encoding="utf-8"), before)

    def test_delete_expansion(self):
        result, _stdout, _stderr = self.run_cli(
            "delete", "expansion", ":sig"
        )

        self.assertEqual(result, 0)
        self.assertNotIn(":sig", self.read_config()["expansions"])

    def test_delete_substitution_ignores_modifier_order(self):
        self.config["substitutions"] = {"A-C-S-g": "great"}
        self.write_config()

        result, stdout, _stderr = self.run_cli("delete", "substitution", "S-C-A-G")

        self.assertEqual(result, 0)
        self.assertIn("'A-C-S-g'", stdout)
        self.assertEqual(self.read_config()["substitutions"], {})

    def test_add_detects_duplicate_in_other_modifier_order(self):
        self.config["substitutions"] = {"C-S-g": "old"}
        self.write_config()
        before = self.config_path.read_text(encoding="utf-8")

        result, _stdout, stderr = self.run_cli("add", "substitution", "S-C-g", "new")

        self.assertEqual(result, 2)
        self.assertIn("'C-S-g' already exists", stderr)
        self.assertEqual(self.config_path.read_text(encoding="utf-8"), before)

    def test_add_force_replaces_combo_written_in_other_order(self):
        self.config["substitutions"] = {"C-S-g": "old"}
        self.write_config()

        result, _stdout, _stderr = self.run_cli(
            "add", "substitution", "S-C-g", "new", "--force"
        )

        self.assertEqual(result, 0)
        self.assertEqual(self.read_config()["substitutions"], {"C-S-g": "new"})

    def test_delete_expansion_requires_exact_trigger(self):
        before = self.config_path.read_text(encoding="utf-8")

        result, _stdout, stderr = self.run_cli("delete", "expansion", ":SIG")

        self.assertEqual(result, 2)
        self.assertIn("does not exist", stderr)
        self.assertEqual(self.config_path.read_text(encoding="utf-8"), before)

    def test_delete_without_type_finds_expansion(self):
        result, stdout, stderr = self.run_cli("delete", ":sig")

        self.assertEqual(result, 0)
        self.assertEqual(stderr, "")
        self.assertIn("deleted expansion ':sig' -> 'Kind regards'", stdout)
        self.assertEqual(self.read_config()["expansions"], {})
        self.assertEqual(self.read_config()["substitutions"], {"C-nk_minus": "="})

    def test_delete_without_type_finds_substitution(self):
        result, stdout, _stderr = self.run_cli("delete", "C-nk_minus")

        self.assertEqual(result, 0)
        self.assertIn("deleted substitution 'C-nk_minus'", stdout)
        self.assertEqual(self.read_config()["substitutions"], {})
        self.assertEqual(self.read_config()["expansions"], {":sig": "Kind regards"})

    def test_delete_without_type_refuses_ambiguous_trigger(self):
        self.config["expansions"]["C-nk_minus"] = "text"
        self.write_config()
        before = self.config_path.read_text(encoding="utf-8")

        result, _stdout, stderr = self.run_cli("delete", "C-nk_minus")

        self.assertEqual(result, 2)
        self.assertIn("more than one mapping", stderr)
        self.assertEqual(self.config_path.read_text(encoding="utf-8"), before)

    def test_delete_with_type_resolves_ambiguous_trigger(self):
        self.config["expansions"]["C-nk_minus"] = "text"
        self.write_config()

        result, _stdout, _stderr = self.run_cli("delete", "expansion", "C-nk_minus")

        self.assertEqual(result, 0)
        self.assertNotIn("C-nk_minus", self.read_config()["expansions"])
        self.assertEqual(self.read_config()["substitutions"], {"C-nk_minus": "="})

    def test_delete_without_type_reports_missing_trigger(self):
        before = self.config_path.read_text(encoding="utf-8")

        result, _stdout, stderr = self.run_cli("delete", ":missing")

        self.assertEqual(result, 2)
        self.assertIn("mapping ':missing' does not exist", stderr)
        self.assertEqual(self.config_path.read_text(encoding="utf-8"), before)

    def test_delete_rejects_unknown_type(self):
        result, _stdout, stderr = self.run_cli("delete", "sequence", ":sig")

        self.assertEqual(result, 2)
        self.assertIn("invalid mapping type 'sequence'", stderr)

    def test_legacy_sequences_key_is_rejected(self):
        self.config["sequences"] = self.config.pop("expansions")
        self.write_config()

        result, _stdout, stderr = self.run_cli("test")

        self.assertEqual(result, 2)
        self.assertIn("unsupported config key 'sequences'", stderr)

    def test_delete_reports_missing_mapping_without_modifying_config(self):
        before = self.config_path.read_text(encoding="utf-8")

        result, _stdout, stderr = self.run_cli(
            "delete", "expansion", ":missing"
        )

        self.assertEqual(result, 2)
        self.assertIn("does not exist", stderr)
        self.assertEqual(self.config_path.read_text(encoding="utf-8"), before)

    def test_test_command_validates_config(self):
        result, stdout, stderr = self.run_cli("test")

        self.assertEqual(result, 0)
        self.assertEqual(stderr, "")
        self.assertIn("config is valid", stdout)

    def test_test_command_reports_malformed_config(self):
        self.config_path.write_text("{", encoding="utf-8")

        result, _stdout, stderr = self.run_cli("test")

        self.assertEqual(result, 2)
        self.assertIn("keyswap: error:", stderr)

    def test_service_command_uses_user_service(self):
        with patch.object(keyswap.subprocess, "run") as run:
            run.return_value.returncode = 0
            result, _stdout, _stderr = self.run_cli("restart")

        self.assertEqual(result, 0)
        run.assert_called_once_with(
            ["systemctl", "--user", "restart", "keyswap.service"],
            check=False,
        )

    def test_status_disables_pager(self):
        with patch.object(keyswap.subprocess, "run") as run:
            run.return_value.returncode = 3
            result, _stdout, _stderr = self.run_cli("status")

        self.assertEqual(result, 3)
        run.assert_called_once_with(
            [
                "systemctl",
                "--user",
                "status",
                "keyswap.service",
                "--no-pager",
            ],
            check=False,
        )

    def test_history_uses_existing_journal(self):
        with patch.object(keyswap.subprocess, "run") as run:
            run.return_value.returncode = 0
            result, _stdout, _stderr = self.run_cli(
                "history", "--lines", "25", "--since", "today", "--bugs"
            )

        self.assertEqual(result, 0)
        run.assert_called_once_with(
            [
                "journalctl",
                "--user",
                "-u",
                "keyswap.service",
                "--no-pager",
                "-n",
                "25",
                "--since",
                "today",
                "--grep",
                "BUG_CONTEXT",
            ],
            check=False,
        )

    def test_call_without_arguments_prints_help_and_fails(self):
        stderr = io.StringIO()
        with (
            patch.object(keyswap, "load_config") as load_config,
            contextlib.redirect_stderr(stderr),
            self.assertRaises(SystemExit) as raised,
        ):
            keyswap.main([])

        self.assertEqual(raised.exception.code, 2)
        self.assertIn("usage:", stderr.getvalue())
        load_config.assert_not_called()

    def test_process_arguments_are_checked_when_argv_is_omitted(self):
        with (
            patch.object(keyswap.sys, "argv", ["keyswap.py"]),
            contextlib.redirect_stderr(io.StringIO()),
            self.assertRaises(SystemExit) as raised,
        ):
            keyswap.parse_args()

        self.assertEqual(raised.exception.code, 2)

    def test_run_reaches_daemon_startup(self):
        result, stdout, _stderr = self.run_cli("--dump-config", "run")

        self.assertEqual(result, 0)
        self.assertIn(str(self.config_path), stdout)

    def test_service_units_pass_run(self):
        root = MODULE_PATH.parent
        unit = (root / "systemd" / "user" / "keyswap.service").read_text(encoding="utf-8")
        setup = (root / "setup-local-keyswap.sh").read_text(encoding="utf-8")

        self.assertIn("keyswap.py run\n", unit)
        self.assertIn("${APP_SCRIPT} run\n", setup)


if __name__ == "__main__":
    unittest.main()
