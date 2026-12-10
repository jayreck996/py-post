"""Prove client-YML steps cause actual Python execution in their declared order."""
from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import yaml

SCRIPTS = Path(__file__).resolve().parents[1] / '.github/scripts'
sys.path.insert(0, str(SCRIPTS))
from run_steps import configured_environment, execute
from step_plan import collect_steps
from pipeline_config import required_repositories_str


class ExecutableStepTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.log = self.root / 'executed.jsonl'
        scripts = self.root / '.github/scripts'
        scripts.mkdir(parents=True)
        for name in ('first', 'second', 'third'):
            (scripts / f'{name}.py').write_text(
                'import json, os\n'
                'with open(os.environ["EXECUTION_LOG"], "a") as output:\n'
                ' output.write(json.dumps({"id": os.environ["STEP_ID"], "script": "'+name+'", '
                '"instructions": json.loads(os.environ["STEP_INSTRUCTIONS"]), '
                '"posts": os.environ["POSTS_PATH"]})+"\\n")\n')
        (self.root / 'DATA').mkdir()
        self.document = {
            'execution_version': 1,
            'config': {'client': 'TEST', 'repositories': {'data': {'checkout_path': 'DATA'}},
                       'files': {'posts': 'DATA/posts.csv'}},
            'steps': [
                {'id': 'content', 'workflow': 'generate_content', 'substeps': [
                    {'id': 'a', 'name': 'first', 'script': '.github/scripts/first.py',
                     'repositories': ['data'], 'instructions': ['Choose the angle']},
                    {'id': 'b', 'name': 'second', 'script': '.github/scripts/second.py', 'repositories': ['data']},
                ]},
                {'id': 'fetch', 'workflow': 'fetch_linkedin', 'substeps': [
                    {'id': 'f1', 'phase': 'fetch', 'script': '.github/scripts/first.py', 'repositories': ['data']},
                    {'id': 'f2', 'phase': 'refresh', 'script': '.github/scripts/second.py', 'repositories': ['data']},
                ]},
            ],
        }
        self.environment = configured_environment(self.document, 'TEST', dict(os.environ, EXECUTION_LOG=str(self.log)))

    def records(self):
        return [json.loads(x) for x in self.log.read_text().splitlines()]

    def test_yml_script_order_is_real_execution_order(self):
        self.document['steps'][0]['substeps'].reverse()
        selected = collect_steps(self.document, 'generate_content')
        execute(self.document, selected, self.root, self.environment)
        self.assertEqual([r['script'] for r in self.records()], ['second', 'first'])
        self.assertEqual(self.records()[1]['instructions'], ['Choose the angle'])
        self.assertEqual(self.records()[0]['posts'], 'DATA/posts.csv')

    def test_new_yml_leaf_executes_without_a_workflow_code_change(self):
        self.document['steps'][0]['substeps'].append({
            'id': 'c', 'script': '.github/scripts/third.py', 'repositories': ['data']})
        execute(self.document, collect_steps(self.document, 'generate_content'), self.root, self.environment)
        self.assertEqual([r['script'] for r in self.records()], ['first', 'second', 'third'])

    def test_enabled_flags_disable_leaf_or_whole_workflow_group(self):
        self.document['steps'][0]['substeps'][1]['enabled'] = False
        execute(self.document, collect_steps(self.document, 'generate_content'), self.root, self.environment)
        self.assertEqual([r['id'] for r in self.records()], ['a'])
        self.document['steps'][0]['enabled'] = False
        count = execute(self.document, collect_steps(self.document, 'generate_content'), self.root, self.environment)
        self.assertEqual(count, 0)

    def test_failed_script_stops_later_substeps(self):
        (self.root / '.github/scripts/first.py').write_text('raise SystemExit(4)')
        with self.assertRaises(subprocess.CalledProcessError):
            execute(self.document, collect_steps(self.document, 'generate_content'), self.root, self.environment)
        self.assertFalse(self.log.exists())

    def test_preflight_checks_all_scripts_before_any_execution(self):
        (self.root / '.github/scripts/second.py').unlink()
        with self.assertRaisesRegex(ValueError, 'script missing'):
            execute(self.document, collect_steps(self.document, 'generate_content'), self.root, self.environment)
        self.assertFalse(self.log.exists())

    def test_missing_checkout_fails_before_execution(self):
        (self.root / 'DATA').rmdir()
        with self.assertRaisesRegex(ValueError, 'requires checkout'):
            execute(self.document, collect_steps(self.document, 'generate_content'), self.root, self.environment)
        self.assertFalse(self.log.exists())

    def test_fetch_and_refresh_phases_preserve_existing_job_boundaries(self):
        self.assertEqual([s['id'] for s in collect_steps(self.document, 'fetch_linkedin', 'fetch')], ['f1'])
        self.assertEqual([s['id'] for s in collect_steps(self.document, 'fetch_linkedin', 'refresh')], ['f2'])
        with self.assertRaisesRegex(ValueError, 'No steps for phase'):
            collect_steps(self.document, 'fetch_linkedin', 'missing')

    def test_nonexecutable_unsafe_or_ambiguous_leaves_are_rejected(self):
        original = deepcopy(self.document)
        for replacement in ({'script': None}, {'script': '../outside.py'}, {'script': 'run.sh'},
                            {'repositories': ['unknown']}, {'enabled': 'yes'}, {'id': 'b'}):
            self.document = deepcopy(original)
            self.document['steps'][0]['substeps'][0].update(replacement)
            with self.subTest(replacement=replacement), self.assertRaises(ValueError):
                collect_steps(self.document, 'generate_content')
        self.document = deepcopy(original)
        self.document['steps'][0]['script'] = 'ambiguous.py'
        with self.assertRaisesRegex(ValueError, 'either a script'):
            collect_steps(self.document)

    def test_repository_checkouts_are_derived_from_executable_steps(self):
        self.document['config']['repositories']['yml'] = {'checkout_path': 'YML'}
        self.assertEqual(required_repositories_str(self.document['config'], 'generate_content', self.document), 'yml data')

    def test_cli_executes_client_yml_without_a_shared_pipeline(self):
        client = self.root / 'YML/PY-POST/TEST/YML.yml'
        client.parent.mkdir(parents=True)
        client.write_text(yaml.safe_dump(self.document, sort_keys=False))
        result = subprocess.run([sys.executable, str(SCRIPTS / 'run_steps.py'), '--client', 'TEST',
                                 '--workflow', 'generate_content'], cwd=self.root,
                                env=dict(os.environ, EXECUTION_LOG=str(self.log)), text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual([r['script'] for r in self.records()], ['first', 'second'])
        self.assertEqual(result.stdout, '')

    def test_dry_run_has_no_side_effects(self):
        execute(self.document, collect_steps(self.document, 'generate_content'), self.root, self.environment, dry_run=True)
        self.assertFalse(self.log.exists())


if __name__ == '__main__':
    unittest.main()
