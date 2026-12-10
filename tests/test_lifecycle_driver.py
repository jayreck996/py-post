"""Full lifecycle tests execute fixture scripts while stubbing external Git writes."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / '.github/scripts'
sys.path.insert(0, str(SCRIPTS))
from driver_repositories import checkout_repository, git_environment
from lifecycle_driver import drive, publish_paths
from step_plan import collect_steps


class LifecycleTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        (self.root / '.github/scripts').mkdir(parents=True)
        (self.root / '.github/scripts/write.py').write_text(
            'import os\nfrom pathlib import Path\n'
            'Path("DATA/posts.csv").write_text("generated posts")\n'
            'with open(os.environ["EVENTS"], "a") as stream: stream.write("script\\n")\n')
        self.document = {'execution_version': 2, 'config': {
            'repositories': {'data': {'name': 'owner/data', 'checkout_path': 'DATA', 'token_env': 'DATA_TOKEN'}},
            'files': {'posts': 'DATA/posts.csv'}}, 'steps': [
                {'id': 'group', 'workflow': 'generate_content', 'substeps': [
                    {'id': 'checkout', 'handler': 'checkout', 'repositories': ['data']},
                    {'id': 'generate', 'script': '.github/scripts/write.py', 'repositories': ['data']},
                    {'id': 'publish', 'handler': 'publish', 'repository': 'data', 'repositories': ['data'],
                     'paths': [{'from': 'config.files.posts'}], 'message': 'content(w{CONTENT_WEEK}): {CLIENT}'},
                ]}]}
        self.events = self.root / 'events'
        self.environment = dict({k: v for k, v in os.environ.items() if k not in ('GITHUB_OUTPUT', 'GITHUB_STEP_SUMMARY')}, CLIENT='ASIS', CONTENT_WEEK='50', DATA_TOKEN='test-only-token', EVENTS=str(self.events))

    def test_checkout_script_and_publish_execute_in_yml_order(self):
        original = subprocess.run
        def checkout(*args):
            (self.root / 'DATA').mkdir()
            self.events.write_text('checkout\n')
        def command(args, **kwargs):
            if args[0] == 'git':
                return subprocess.CompletedProcess(args, 0, stdout='posts.csv\n')
            if args[0] == 'bash':
                self.assertEqual(args[-1], 'posts.csv')
                self.assertIn('GIT_CONFIG_VALUE_0', kwargs['env'])
                with self.events.open('a') as stream: stream.write('publish\n')
                return subprocess.CompletedProcess(args, 0)
            return original(args, **kwargs)
        with patch('lifecycle_driver.checkout_repository', side_effect=checkout), patch('lifecycle_driver.subprocess.run', side_effect=command):
            drive(self.document, collect_steps(self.document, 'generate_content'), self.root, self.environment)
        self.assertEqual(self.events.read_text().splitlines(), ['checkout', 'script', 'publish'])
        self.assertEqual((self.root / 'DATA/posts.csv').read_text(), 'generated posts')

    def test_failure_stops_publishing_and_records_result(self):
        script = self.root / '.github/scripts/write.py'
        script.write_text('raise SystemExit(7)')
        self.environment['GITHUB_STEP_SUMMARY'] = str(self.root / 'summary.md')
        with patch('lifecycle_driver.checkout_repository', side_effect=lambda *args: (self.root / 'DATA').mkdir()):
            with self.assertRaises(subprocess.CalledProcessError):
                drive(self.document, collect_steps(self.document), self.root, self.environment)
        self.assertIn('generate: failed', (self.root / 'summary.md').read_text())
        self.assertFalse((self.root / 'DATA/posts.csv').exists())

    def test_dry_run_does_not_checkout_execute_or_publish(self):
        with patch('lifecycle_driver.checkout_repository') as checkout:
            drive(self.document, collect_steps(self.document), self.root, self.environment, True)
        checkout.assert_not_called()
        self.assertFalse(self.events.exists())

    def test_media_publish_paths_are_relative_to_the_shared_repository(self):
        document = {'config': {'repositories': {'img': {'name': 'owner/IMG', 'checkout_path': 'IMG'}},
                               'media': {'images': {'directory': 'IMG/PY-POST/ASIS'}}}}
        step = {'repository': 'img', 'paths': [{'from': 'config.media.images.directory'}]}
        self.assertEqual(publish_paths(document, step, self.root), ['PY-POST/ASIS'])
        document['config']['media']['images']['directory'] = '../outside'
        with self.assertRaises(ValueError):
            publish_paths(document, step, self.root)

    def test_repository_token_is_only_passed_through_git_environment(self):
        definition = self.document['config']['repositories']['data']
        env = git_environment(definition, self.environment)
        self.assertNotIn('test-only-token', env['GIT_CONFIG_VALUE_0'])
        with patch('driver_repositories.subprocess.run') as command:
            checkout_repository(definition, self.root, self.environment)
        self.assertNotIn('test-only-token', str(command.call_args.args))
        self.assertEqual(command.call_args.kwargs['env']['GIT_CONFIG_VALUE_0'], env['GIT_CONFIG_VALUE_0'])

    def test_bad_publish_binding_is_rejected_before_checkout(self):
        self.document['steps'][0]['substeps'][2]['paths'] = [{'from': 'config.missing'}]
        with patch('lifecycle_driver.checkout_repository') as checkout:
            with self.assertRaises(ValueError):
                drive(self.document, collect_steps(self.document), self.root, self.environment)
        checkout.assert_not_called()


if __name__ == '__main__':
    unittest.main()
