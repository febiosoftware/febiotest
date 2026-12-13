import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from febiotest.config import load_config
from febiotest.errors import FEBioTestError


VALID_CONFIG = '''
[febio]
args = ["-silent"]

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
        user_config = patch('febiotest.user_config.config_path', return_value=self.directory / 'user.toml')
        user_config.start()
        self.addCleanup(user_config.stop)
        from febiotest.user_config import write_user_config
        write_user_config({'default': 'febio'}, 'default')
        self.config_path = self.directory / "suite.toml"
        self.config_path.write_text(VALID_CONFIG, encoding="utf-8")

    def load(self, **overrides):
        values = dict(config=self.config_path, filter=None, category=None,
                      febio=None, record=None, baseline=None, output=None, overwrite=False)
        values.update(overrides)
        with redirect_stdout(StringIO()):
            return load_config(SimpleNamespace(**values))

    def test_valid_config_resolves_paths_relative_to_config(self):
        settings = self.load()
        self.assertEqual(settings.executable, "febio")
        self.assertEqual(settings.arguments, ["-silent"])
        self.assertEqual(settings.environment, {})
        self.assertEqual(settings.config_dir, self.directory)
        self.assertIsNone(settings.gold_standard)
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
        for section in ('cases',):
            config = {'febio': {}, 'cases': [], 'statistics': []}
            del config[section]
            with self.subTest(section=section), self.assertRaisesRegex(FEBioTestError, f"Missing '{section}' section"):
                _validate_config(config)

    def test_cases_only_suite_and_baseline_restrictions(self):
        self.config_path.write_text(VALID_CONFIG.split('[[statistics]]')[0], encoding='utf-8')
        self.assertEqual(self.load().statistics, [])
        for option in ('record', 'baseline'):
            with self.subTest(option=option), self.assertRaisesRegex(FEBioTestError, 'requires at least one statistic'):
                self.load(**{option: self.directory / 'gold.json'})

    def test_febio_section_is_optional(self):
        self.config_path.write_text(VALID_CONFIG.replace('[febio]\nargs = ["-silent"]\n', ''), encoding='utf-8')
        settings = self.load()
        self.assertEqual((settings.executable, settings.arguments, settings.task), ('febio', [], None))
        self.assertEqual(self.load(febio='other-febio').executable, 'other-febio')
        from febiotest.user_config import write_user_config
        write_user_config({}, None)
        with self.assertRaisesRegex(FEBioTestError, 'No FEBio executable selected'):
            self.load()

    def test_febio_section_must_be_a_table(self):
        self.config_path.write_text(VALID_CONFIG.replace('[febio]\nargs = ["-silent"]', 'febio = "invalid"'), encoding='utf-8')
        with self.assertRaisesRegex(FEBioTestError, 'febio must be a table'):
            self.load()

    def test_unrecognized_options_report_location_before_filtering(self):
        variants = [
            ('typo = true\n' + VALID_CONFIG, "suite.*typo"),
            (VALID_CONFIG.replace('[febio]', '[febio]\narg = []'), r'\[febio\].*arg'),
            (VALID_CONFIG.replace('category = "mechanics"', 'category = "mechanics"\ncategorie = "x"'), r'cases.*entry 1.*categorie'),
            (VALID_CONFIG.replace('{ input = "models/chem.feb" }', '{ input = "models/chem.feb", optons = "x" }'), r'cases.*entry 2.*files entry 1.*optons'),
            (VALID_CONFIG.replace('rule = "process_runtime"', 'rule = "process_runtime"\nfail_on_diference = false'), r'statistics.*iterations.*fail_on_diference'),
            (VALID_CONFIG.replace('rule = "process_runtime"', 'rule = "process_runtime"\nsource = "x"'), r'statistics.*source'),
        ]
        for content, message in variants:
            with self.subTest(message=message):
                self.config_path.write_text(content, encoding='utf-8')
                with self.assertRaisesRegex(FEBioTestError, message):
                    self.load(category='mechanics')

    def test_recognized_statistic_options_and_environment_names(self):
        from febiotest.config import _validate_config
        rules = [
            {'name': 'runtime', 'rule': 'process_runtime', 'fail_on_difference': False},
            {'name': 'size', 'rule': 'file_size', 'source': 'x'},
            {'name': 'hash', 'rule': 'file_hash', 'source': 'x', 'normalize': True},
            {'name': 'pattern', 'rule': 'file_pattern', 'source': 'x', 'pattern': '(?VALUE)', 'type': 'integer', 'occurrence': 'last'},
        ]
        _validate_config({'febio': {'args': [], 'task': 'optimize'}, 'cases': [], 'statistics': rules,
                          'environment': {'ANY_VARIABLE': 'value'}})

    def test_invalid_task_gold_path_and_empty_category_selection(self):
        for config, message in [
            (VALID_CONFIG.replace('[febio]', '[febio]\ntask = " "'), 'febio.task'),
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

    def test_user_default_and_named_override_with_portable_suite(self):
        from febiotest.user_config import write_user_config
        self.config_path.write_text(VALID_CONFIG, encoding='utf-8')
        write_user_config({'release': 'release-command', 'develop': 'develop-command'}, 'release')
        settings = self.load()
        self.assertEqual((settings.executable, settings.febio_configuration), ('release-command', 'release'))
        settings = self.load(febio='develop')
        self.assertEqual((settings.executable, settings.febio_configuration), ('develop-command', 'develop'))
        settings = self.load(febio='direct-command')
        self.assertEqual((settings.executable, settings.febio_configuration), ('direct-command', None))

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

    def test_case_objects_reject_additional_fields(self):
        config = VALID_CONFIG.replace('{ input = "models/one.feb" }', '{ input = "models/one.feb", label = "one" }')
        self.config_path.write_text(config, encoding="utf-8")
        with self.assertRaisesRegex(FEBioTestError, "files entry 1.*label"):
            self.load()

    def test_invalid_case_objects_are_rejected(self):
        for entry in ('"models/one.feb"', '{ input = "" }', '{ input = 123 }'):
            with self.subTest(entry=entry):
                config = VALID_CONFIG.replace('{ input = "models/one.feb" }', entry)
                self.config_path.write_text(config, encoding="utf-8")
                with self.assertRaises(FEBioTestError):
                    self.load()

    def test_case_object_requires_input_field(self):
        config = VALID_CONFIG.replace('{ input = "models/one.feb" }', '{ options = "one.ops" }')
        self.config_path.write_text(config, encoding="utf-8")
        with self.assertRaisesRegex(FEBioTestError, "must be a table with an input path"):
            self.load()

    def test_task_options_resolve_to_task_log(self):
        config = VALID_CONFIG.replace('[febio]', '[febio]\ntask = "optimize"')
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
            self.load(record=self.directory / "baseline.json")
        self.assertTrue(self.load(record=self.directory / "baseline.json", overwrite=True).overwrite)
