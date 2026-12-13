import json
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from febiotest.errors import FEBioTestError
from febiotest.recovery import RecoveryJournal
from febiotest.test import run_all_cases, run_test_suite
from febiotest.types import Case


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        config = self.root / 'suite.toml'
        config.write_text('test = true')
        cases = [Case(self.root / f'{i}.feb', f'{i}.feb') for i in range(3)]
        self.settings = SimpleNamespace(config_path=config, executable='febio', arguments=[], task=None,
                                        environment={}, statistics=[], record=True, overwrite=False,
                                        gold_standard=self.root / 'gold.json', cases=cases)
        self.path = self.root / 'suite.recovery.jsonl'

    def test_results_list_round_trip_with_missing_and_diagnostics(self):
        self.settings.statistics = [{'name': 'iterations'}, {'name': 'runtime'}]
        journal = RecoveryJournal(self.path, self.settings, False)
        journal.append(0, {'iterations': 12, 'febio_exit_code': None, 'launch_error': 'failed'}, False)
        journal.close()
        record = json.loads(self.path.read_text().splitlines()[1])
        self.assertEqual(record['results'], [12, None])
        self.assertIsNone(record['febio_exit_code'])
        self.assertEqual(record['launch_error'], 'failed')
        journal = RecoveryJournal(self.path, self.settings, True)
        self.addCleanup(journal.close)
        self.assertEqual(journal.completed[0], ({'iterations': 12, 'febio_exit_code': None, 'launch_error': 'failed'}, False))

    def test_rejects_wrong_result_count(self):
        self.settings.statistics = [{'name': 'iterations'}]
        journal = RecoveryJournal(self.path, self.settings, False)
        journal.close()
        with self.path.open('ab') as file:
            file.write(b'{"type":"case","index":0,"results":[],"success":true}\n')
        with self.assertRaisesRegex(FEBioTestError, 'invalid or duplicate'):
            RecoveryJournal(self.path, self.settings, True)

    def test_resume_out_of_order_and_remove_incomplete_tail(self):
        journal = RecoveryJournal(self.path, self.settings, False)
        journal.append(2, {'febio_exit_code': 1}, False)
        journal.append(0, {'febio_exit_code': 0}, True)
        journal.close()
        with self.path.open('ab') as file:
            file.write(b'{"type":"case"')
        journal = RecoveryJournal(self.path, self.settings, True)
        self.addCleanup(journal.close)
        process = SimpleNamespace(poll=lambda: 0)
        output = StringIO()
        with (patch('febiotest.test._snapshot_files', return_value={}),
              patch('febiotest.test.start_case', return_value=(process, 0)) as start,
              patch('febiotest.test._collect_results', return_value=({'febio_exit_code': 0}, True)),
              patch('febiotest.test.write_test_results') as write, redirect_stdout(output)):
            failed, results = run_all_cases(self.settings, self.root / 'suite.results.json', None, 2, journal)
        self.assertEqual(start.call_count, 1)
        self.assertEqual(start.call_args.args[1], self.settings.cases[1])
        self.assertEqual(failed, {self.settings.cases[2].path})
        self.assertEqual([case for case, _ in results], self.settings.cases)
        rows = [line.split('|')[0].strip() for line in output.getvalue().splitlines()
                if '|' in line and line.split('|')[0].strip() in {'0', '1', '2'}]
        self.assertEqual(rows, ['2', '0', '1'])
        write.assert_called_once()
        journal.close()
        self.assertEqual(len([json.loads(line) for line in self.path.read_text().splitlines()]), 4)

    def test_existing_mismatch_and_malformed_are_rejected(self):
        journal = RecoveryJournal(self.path, self.settings, False)
        journal.close()
        header = json.loads(self.path.read_text().splitlines()[0])
        self.assertEqual(header['febio_executable'], 'febio')
        self.assertEqual(header['config'], 'suite.toml')
        with self.assertRaisesRegex(FEBioTestError, 'already exists'):
            RecoveryJournal(self.path, self.settings, False)
        self.settings.config_path.write_text('test = false')
        with self.assertRaisesRegex(FEBioTestError, 'does not match'):
            RecoveryJournal(self.path, self.settings, True)
        self.settings.config_path.write_text('test = true')
        self.settings.executable = 'different'
        with self.assertRaisesRegex(FEBioTestError, 'does not match'):
            RecoveryJournal(self.path, self.settings, True)
        self.settings.executable = 'febio'
        self.settings.arguments = ['changed']
        recovered = RecoveryJournal(self.path, self.settings, True)
        recovered.close()
        self.settings.arguments = []
        with self.path.open('ab') as file:
            file.write(b'not-json\n')
        with self.assertRaisesRegex(FEBioTestError, 'Invalid recovery'):
            RecoveryJournal(self.path, self.settings, True)

    def test_journal_removed_only_after_finalization(self):
        with (patch('febiotest.test.Path.cwd', return_value=self.root),
              patch('febiotest.test.run_all_cases', return_value=(set(), [])),
              patch('febiotest.test.finalize_results', side_effect=OSError('output failed')),
              redirect_stdout(StringIO()), self.assertRaisesRegex(OSError, 'output failed')):
            run_test_suite(self.settings)
        self.assertTrue(self.path.exists())
        with (patch('febiotest.test.Path.cwd', return_value=self.root),
              patch('febiotest.test.run_all_cases', return_value=(set(), [])),
              patch('febiotest.test.finalize_results', return_value=0), redirect_stdout(StringIO())):
            self.assertEqual(run_test_suite(self.settings, recover=True), 0)
        self.assertFalse(self.path.exists())
