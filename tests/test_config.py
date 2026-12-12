import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from types import SimpleNamespace

from febiotest.config import load_config
from febiotest.errors import FEBioTestError


VALID_CONFIG = '''
[febio]
executable = "febio"
args = ["-silent"]

[gold_standard]
path = "baseline.json"

[[cases]]
category = "mechanics"
files = [{ input = "models/one.feb" }, { input = "models/two.feb" }]

[[cases]]
category = "chemistry"
files = [{ input = "models/chem.feb" }]

[[statistics]]
name = "iterations"
rule = "process_runtime"
fail_on_difference = true
'''


class ConfigTests(unittest.TestCase):
    def test_file_hash_requires_source_and_boolean_normalize(self):
        from febiotest.config import _validate_config
        base = {'name': 'hash', 'rule': 'file_hash', 'source': 'out.txt', 'normalize': True}
        for changes, message in (({'source': ''}, 'source'), ({'normalize': None}, 'normalize'),
                                 ({'normalize': 1}, 'normalize')):
            config = {'febio': {}, 'cases': [], 'statistics': [{**base, **changes}]}
            with self.subTest(changes=changes), self.assertRaisesRegex(FEBioTestError, message):
                _validate_config(config)
        for value in (True, False):
            _validate_config({'febio': {}, 'cases': [], 'statistics': [{**base, 'normalize': value}]})

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.directory = Path(self.temp_dir.name).resolve()
        self.config_path = self.directory / "suite.toml"
        self.config_path.write_text(VALID_CONFIG, encoding="utf-8")

    def load(self, **overrides):
        values = dict(config=self.config_path, filter=None, category=None,
                      febio=None, record=False, overwrite=False)
        values.update(overrides)
        with redirect_stdout(StringIO()):
            return load_config(SimpleNamespace(**values))

    def test_valid_config_resolves_paths_relative_to_config(self):
        settings = self.load()
        self.assertEqual(settings.executable, "febio")
        self.assertEqual(settings.arguments, ["-silent"])
        self.assertEqual(settings.environment, {})
        self.assertEqual(settings.config_dir, self.directory)
        self.assertEqual(settings.gold_standard, self.directory / "baseline.json")
        self.assertEqual(settings.cases[0].path, self.directory / "models" / "one.feb")
        self.assertEqual(settings.cases[0].identifier, "models/one.feb")
        self.assertEqual(len(settings.cases), 3)

    def test_environment_table(self):
        for value in ('"8"', '8', '-2'):
            with self.subTest(value=value):
                self.config_path.write_text(VALID_CONFIG + '\n[environment]\nOMP_NUM_THREADS = ' + value + '\n', encoding="utf-8")
                self.assertEqual(self.load().environment, {"OMP_NUM_THREADS": value.strip('"')})
        for entry in ('OMP_NUM_THREADS = true', 'OMP_NUM_THREADS = 1.5', '"" = "x"', '"bad=name" = "x"'):
            with self.subTest(entry=entry):
                self.config_path.write_text(VALID_CONFIG + '\n[environment]\n' + entry + '\n', encoding="utf-8")
                with self.assertRaisesRegex(FEBioTestError, "environment must be a table"):
                    self.load()

    def test_missing_required_sections(self):
        from febiotest.config import _validate_config
        for section in ('febio', 'cases', 'statistics'):
            config = {'febio': {}, 'cases': [], 'statistics': []}
            del config[section]
            with self.subTest(section=section), self.assertRaisesRegex(FEBioTestError, f"Missing '{section}' section"):
                _validate_config(config)

    def test_invalid_task_gold_path_and_empty_category_selection(self):
        for config, message in [
            (VALID_CONFIG.replace('executable = "febio"', 'executable = "febio"\ntask = " "'), 'febio.task'),
            (VALID_CONFIG.replace('path = "baseline.json"', 'path = ""'), 'gold_standard.path'),
        ]:
            self.config_path.write_text(config, encoding='utf-8')
            with self.subTest(message=message), self.assertRaisesRegex(FEBioTestError, message):
                self.load()
        self.config_path.write_text(VALID_CONFIG, encoding='utf-8')
        with self.assertRaisesRegex(FEBioTestError, 'No cases configured'):
            self.load(category='missing')

    def test_executable_override_and_combined_filters(self):
        settings = self.load(febio="other-febio", category="mechanics", filter=r"two\.feb$")
        self.assertEqual(settings.executable, "other-febio")
        self.assertEqual([case.identifier for case in settings.cases], ["models/two.feb"])

    def test_invalid_toml_and_missing_file_are_reported(self):
        for contents in ("[febio\n", None):
            with self.subTest(contents=contents):
                if contents is None:
                    self.config_path.unlink()
                else:
                    self.config_path.write_text(contents, encoding="utf-8")
                with self.assertRaisesRegex(FEBioTestError, "Failed to load config file"):
                    self.load()

    def test_invalid_fields_are_rejected(self):
        cases = [
            ('args = ["-silent"]', 'args = "-silent"', "febio.args must be a list of strings"),
            ('fail_on_difference = true', 'fail_on_difference = "yes"', "fail_on_difference must be true or false"),
            ('category = "mechanics"', 'category = ""', "case category must be a nonempty string"),
            ('executable = "febio"', 'executable = " "', "febio.executable must be a nonempty path"),
        ]
        for original, replacement, message in cases:
            with self.subTest(field=original):
                self.config_path.write_text(VALID_CONFIG.replace(original, replacement), encoding="utf-8")
                with self.assertRaisesRegex(FEBioTestError, message):
                    self.load()

    def test_statistic_requires_rule(self):
        for replacement in ('', 'rule = ""', 'rule = 123'):
            with self.subTest(replacement=replacement):
                self.config_path.write_text(VALID_CONFIG.replace('rule = "process_runtime"', replacement), encoding="utf-8")
                with self.assertRaisesRegex(FEBioTestError, "rule must be a nonempty string"):
                    self.load()

    def test_file_size_requires_nonempty_source(self):
        for source in ('', '\nsource = ""', '\nsource = 123'):
            with self.subTest(source=source):
                config = VALID_CONFIG.replace('rule = "process_runtime"', 'rule = "file_size"' + source)
                self.config_path.write_text(config, encoding="utf-8")
                with self.assertRaisesRegex(FEBioTestError, "file_size source must be a nonempty path"):
                    self.load()
        self.config_path.write_text(VALID_CONFIG.replace('rule = "process_runtime"',
                                    'rule = "file_size"\nsource = "outputs/{input.stem}.dat"'), encoding="utf-8")
        self.assertEqual(self.load().statistics[0]["source"], "outputs/{input.stem}.dat")

    def test_file_pattern_requires_nonempty_source(self):
        for source in ('', '\nsource = " "', '\nsource = 123'):
            with self.subTest(source=source):
                config = VALID_CONFIG.replace('rule = "process_runtime"', 'rule = "file_pattern"' + source)
                self.config_path.write_text(config, encoding="utf-8")
                with self.assertRaisesRegex(FEBioTestError, "file_pattern source must be a nonempty path"):
                    self.load()

    def test_duplicate_resolved_case_paths_are_rejected(self):
        config = VALID_CONFIG.replace('"models/two.feb"', '"models/../models/one.feb"')
        self.config_path.write_text(config, encoding="utf-8")
        with self.assertRaisesRegex(FEBioTestError, "Duplicate case path"):
            self.load()

    def test_case_objects_can_include_additional_fields(self):
        config = VALID_CONFIG.replace('{ input = "models/one.feb" }', '{ input = "models/one.feb", label = "one" }')
        self.config_path.write_text(config, encoding="utf-8")
        self.assertEqual([case.identifier for case in self.load().cases],
                         ["models/one.feb", "models/two.feb", "models/chem.feb"])

    def test_invalid_case_objects_are_rejected(self):
        for entry in ('"models/one.feb"', '{ input = "" }', '{ input = 123 }'):
            with self.subTest(entry=entry):
                config = VALID_CONFIG.replace('{ input = "models/one.feb" }', entry)
                self.config_path.write_text(config, encoding="utf-8")
                with self.assertRaises(FEBioTestError):
                    self.load()

    def test_case_object_requires_input_field(self):
        config = VALID_CONFIG.replace('{ input = "models/one.feb" }', '{ label = "one" }')
        self.config_path.write_text(config, encoding="utf-8")
        with self.assertRaisesRegex(FEBioTestError, "must be a table with an input path"):
            self.load()

    def test_task_options_resolve_to_task_log(self):
        config = VALID_CONFIG.replace('executable = "febio"', 'executable = "febio"\ntask = "optimize"')
        config = config.replace('{ input = "models/one.feb" }',
                                '{ input = "models/one.feb", options = "controls/one.ops" }')
        self.config_path.write_text(config, encoding="utf-8")
        case = self.load().cases[0]
        self.assertEqual(case.options, self.directory / "controls" / "one.ops")
        self.assertEqual(case.log, self.directory / "controls" / "one.log")

    def test_options_require_task(self):
        config = VALID_CONFIG.replace('{ input = "models/one.feb" }',
                                      '{ input = "models/one.feb", options = "one.ops" }')
        self.config_path.write_text(config, encoding="utf-8")
        with self.assertRaisesRegex(FEBioTestError, "require a task"):
            self.load()

    def test_filter_errors(self):
        with self.assertRaisesRegex(FEBioTestError, "invalid --filter regular expression"):
            self.load(filter="[")
        with self.assertRaisesRegex(FEBioTestError, "No cases match filter"):
            self.load(filter="missing")

    def test_recording_existing_baseline_requires_overwrite(self):
        (self.directory / "baseline.json").write_text("{}", encoding="utf-8")
        with self.assertRaisesRegex(FEBioTestError, "Gold standard already exists"):
            self.load(record=True)
        self.assertTrue(self.load(record=True, overwrite=True).overwrite)
