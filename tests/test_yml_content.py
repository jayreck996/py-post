"""Regression tests for YML-driven generation without contacting the Mac mini."""
import csv
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import yaml

SCRIPTS = Path(__file__).resolve().parents[1] / '.github' / 'scripts'
sys.path.insert(0, str(SCRIPTS))
from content_config import DEFAULT_CONTENT, load_content, validate_content
import pipeline_config


def client_document(client='ASIS'):
    repositories = {
        key: {'name': f'jayreck996/{key.upper()}', 'checkout_path': key.upper()}
        for key in ('yml', 'xls', 'json', 'log', 'img', 'pdf')
    }
    return {'config': {
        'quarter': '2026Q4',
        'repositories': repositories,
        'files': {
            'posts': f'XLS/PY-POST/{client}/XLS.csv',
            'tree': f'JSON/PY-POST/{client}/JSON.json',
            'linkedin_cache': f'LOG/PY-POST/{client}/LOG.log',
            'pipeline': f'YML/PY-POST/{client}/YML.yml',
            'asset_log': f'{client}/ASSET-2026Q4.md',
            'generate_post_skill': f'{client}/post.md',
            'generate_media_skill': f'{client}/media.md',
            'logo': f'{client}/logo.svg',
        },
        'secrets': {'generate_content_url': f'{client}_GENERATE_CONTENT_URL'},
        'workflows': {'generate_content': ['yml', 'xls', 'json', 'log']},
        'slug_order': [],
        'generate_post_rules': 'Use New Zealand English.\nKeep client rules intact.\n_EOF_',
        'content': {
            'posts_per_batch': 2,
            'pillars': ['SERVICES', 'TRUST'],
            'activity_window_days': 3,
            'allowed_media_types': ['png', 'pdf'],
            'required_media_types': ['png'],
            'min_distinct_media_types': 1,
            'prohibit_double_hyphens': False,
        },
    }}


class ContentConfigTests(unittest.TestCase):
    def test_existing_files_without_content_keep_current_behavior(self):
        self.assertEqual(validate_content({}), DEFAULT_CONTENT)

    def test_invalid_and_impossible_settings_fail_early(self):
        invalid = [
            {'posts_per_batch': True},
            {'activity_window_days': 0},
            {'pillars': ['A', 'A']},
            {'posts_per_batch': 5},
            {'required_media_types': ['unknown']},
            {'min_distinct_media_types': 6},
            {'allowed_media_types': ['PNG']},
            {'prohibit_double_hyphens': 'false'},
            {'activity_widow_days': 3},
        ]
        for setting in invalid:
            with self.subTest(setting=setting), self.assertRaises(ValueError):
                validate_content(setting)

    def test_checkout_requirements_follow_client_workflow_settings(self):
        config = client_document()['config']
        config['workflows']['generate_content'] = ['yml', 'xls', 'img']
        self.assertEqual(pipeline_config.required_repositories_str(config, 'generate_content'), 'yml xls img')

    def test_invalid_yaml_shapes_and_rules_fail(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'YML.yml'
            for document in ([], {'config': []}, {'config': {'generate_post_rules': []}}):
                path.write_text(yaml.safe_dump(document))
                with self.subTest(document=document), self.assertRaises(ValueError):
                    load_content(path)

    def test_multiline_rules_cannot_terminate_actions_output(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'outputs'
            rules = 'First\n_EOF_\ninjected=value\nLast'
            with patch.dict(os.environ, {'GITHUB_OUTPUT': str(output)}):
                pipeline_config.emit({'rules': rules})
            lines = output.read_text().splitlines()
            delimiter = lines[0].split('<<', 1)[1]
            self.assertNotIn(delimiter, rules.splitlines())
            self.assertEqual(lines[-1], delimiter)
            self.assertEqual('\n'.join(lines[1:-1]), rules)

    def test_loader_prioritizes_namespaced_client_config(self):
        with tempfile.TemporaryDirectory() as directory:
            previous = Path.cwd()
            try:
                os.chdir(directory)
                canonical = Path('YML/PY-POST/ASIS/YML.yml')
                legacy = Path('YML/ASIS/YML.yml')
                for path in (canonical, legacy):
                    path.parent.mkdir(parents=True)
                    path.write_text('config: {}')
                self.assertEqual(pipeline_config.find_yml('ASIS'), canonical)
            finally:
                os.chdir(previous)

    def test_client_loader_does_not_import_a_shared_runner(self):
        with tempfile.TemporaryDirectory() as directory:
            previous = Path.cwd()
            try:
                os.chdir(directory)
                path = Path('YML/PY-POST/ASIS/YML.yml')
                path.parent.mkdir(parents=True)
                path.write_text('config: {client: ASIS, quarter: 2026Q4}\n')
                helper = Path('YML/.github/scripts/pipeline_document.py')
                helper.parent.mkdir(parents=True)
                helper.write_text("raise RuntimeError('Shared runner must not be imported')\n")
                self.assertEqual(pipeline_config.load_config('ASIS')['quarter'], '2026Q4')
            finally:
                os.chdir(previous)

    def test_cli_reads_each_client_and_emits_rules_and_settings(self):
        for client in ('ASIS', 'REDWOLF'):
            with self.subTest(client=client), tempfile.TemporaryDirectory() as directory:
                pipeline = Path(directory) / f'YML/PY-POST/{client}/YML.yml'
                pipeline.parent.mkdir(parents=True)
                document = client_document(client)
                pipeline.write_text(yaml.safe_dump(document))
                completed = subprocess.run(
                    [sys.executable, str(SCRIPTS / 'pipeline_config.py'), client, 'generate_content'],
                    cwd=directory, capture_output=True, text=True,
                    env={k: v for k, v in os.environ.items() if k != 'GITHUB_OUTPUT'},
                )
                self.assertEqual(completed.returncode, 0, completed.stderr)
                self.assertIn(f'pipeline_path=YML/PY-POST/{client}/YML.yml', completed.stdout)
                self.assertIn(f'secret_generate_content_url={client}_GENERATE_CONTENT_URL', completed.stdout)
                line = next(x for x in completed.stdout.splitlines() if x.startswith('content_settings='))
                self.assertEqual(json.loads(line.split('=', 1)[1]), document['config']['content'])
                self.assertIn('Use New Zealand English.', completed.stdout)


class GenerationTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.document = client_document()
        self.pipeline = self.root / 'YML.yml'
        self.pipeline.write_text(yaml.safe_dump(self.document))
        self.skill = self.root / 'skill.md'
        self.skill.write_text('---\nname: existing-skill\n---\nExisting brand voice and defaults.')
        self.table = self.root / 'posts.csv'
        self.tree = self.root / 'tree.json'
        self.tree.write_text('{}')
        environment = {
            'CLIENT': 'ASIS', 'QUARTER': '2026Q4', 'POSTS_PATH': str(self.table),
            'TREE_PATH': str(self.tree), 'LINKEDIN_CACHE_PATH': str(self.root / 'log.log'),
            'GENERATE_POST_SKILL_PATH': str(self.skill), 'SLUG_ORDER': '[]',
            'PIPELINE_PATH': str(self.pipeline), 'CONTENT_WEEK': '50', 'CONTENT_REPLACE': 'false',
            'CONTENT_SETTINGS': json.dumps(self.document['config']['content']),
            'GENERATE_POST_RULES': self.document['config']['generate_post_rules'],
            'GENERATE_CONTENT_URL': 'https://example.invalid', 'LISTENER_SHARED_SECRET': 'test-only',
        }
        self.environment = patch.dict(os.environ, environment)
        self.environment.start()
        self.addCleanup(self.environment.stop)
        spec = importlib.util.spec_from_file_location('gen_posts_test', SCRIPTS / 'gen_posts.py')
        self.module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.module)
        self.posts = [
            {'topic': pillar, 'media-type': 'png', 'title': 'Title -- allowed by YML',
             'description': 'Test description', 'type': 'Example', 'subtopic': 'Example'}
            for pillar in ('SERVICES', 'TRUST')
        ]

    def test_payload_uses_yml_rules_and_activity_window(self):
        payload = self.module.build_payload(50, [], {})
        self.assertIn('Existing brand voice', payload['systemPrompt'])
        self.assertIn('Use New Zealand English.', payload['systemPrompt'])
        self.assertIn('"posts_per_batch": 2', payload['systemPrompt'])
        self.assertIn('override conflicting defaults', payload['systemPrompt'])
        start, end = payload['window'].split(' to ')
        from datetime import date
        self.assertEqual((date.fromisoformat(end) - date.fromisoformat(start)).days, 3)

    def test_executable_step_instructions_reach_the_generation_prompt(self):
        with patch.dict(os.environ, {'STEP_INSTRUCTIONS': '["Select an unused angle", "Write the configured batch"]'}):
            payload = self.module.build_payload(50, [], {})
        self.assertIn('Select an unused angle', payload['systemPrompt'])
        self.assertIn('Write the configured batch', payload['systemPrompt'])

    def test_validation_follows_yml_instead_of_six_post_defaults(self):
        self.module.validate_posts(self.posts)
        with patch.dict(self.module.CONTENT, {'prohibit_double_hyphens': True}):
            with self.assertRaisesRegex(ValueError, 'Double hyphen'):
                self.module.validate_posts(self.posts)
        with patch.dict(self.module.CONTENT, {'min_distinct_media_types': 2}):
            with self.assertRaisesRegex(ValueError, 'distinct media types'):
                self.module.validate_posts(self.posts)
        self.posts[0]['media-type'] = 'mp4'
        with self.assertRaisesRegex(ValueError, 'Unsupported media'):
            self.module.validate_posts(self.posts)

    def test_invalid_model_response_is_rejected(self):
        for posts in (None, ['bad'], [{'topic': None}], self.posts[:1]):
            with self.subTest(posts=posts), self.assertRaises(ValueError):
                self.module.validate_posts(posts)
        self.posts[0]['topic'] = 'TRUST'
        with self.assertRaisesRegex(ValueError, 'pillars'):
            self.module.validate_posts(self.posts)

    def test_main_writes_configured_batch_after_mocked_mac_response(self):
        fields = ['week', 'item', 'topic', 'type', 'subtopic', 'title', 'description', 'media',
                  'media-type', 'media URL', 'linkedin account tag', 'hashtag', 'score',
                  'createdat', 'updatedat', 'feedback', 'feedback-comment', 'sources']
        with self.table.open('w', newline='') as output:
            writer = csv.DictWriter(output, fieldnames=fields)
            writer.writeheader()
            writer.writerow({'week': '49', 'item': 'post-001', 'topic': 'OLD'})
        with patch.object(self.module.requests, 'post') as request, patch('sys.stdout', new_callable=io.StringIO):
            request.return_value.json.return_value = {'posts': self.posts}
            self.module.main()
        sent = request.call_args.kwargs['json']
        self.assertIn('Use New Zealand English.', sent['systemPrompt'])
        with self.table.open(newline='') as source:
            rows = list(csv.DictReader(source))
        self.assertEqual([r['item'] for r in rows], ['post-001', 'post-002', 'post-003'])
        self.assertEqual([r['topic'] for r in rows[1:]], ['SERVICES', 'TRUST'])
        self.assertTrue(all(r['week'] == '50' for r in rows[1:]))

    def test_validation_failure_does_not_modify_csv(self):
        original = 'week,item\n49,post-001\n'
        self.table.write_text(original)
        with patch.object(self.module, 'call_mac_mini', return_value=self.posts[:1]):
            with self.assertRaises(ValueError):
                self.module.main()
        self.assertEqual(self.table.read_text(), original)


if __name__ == '__main__':
    unittest.main()
