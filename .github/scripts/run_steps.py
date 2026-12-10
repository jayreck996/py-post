#!/usr/bin/env python3
"""Execute steps from a client's YML; Python and schedules remain in py-post."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys

from content_config import content_from_config
from pipeline_config import find_yml, read_document
from step_plan import collect_steps


def configured_environment(document, client, environment):
    config = document['config']
    files = config.get('files', {})
    result = dict(environment)
    result['CLIENT'] = config.get('client', client)
    result['QUARTER'] = config.get('quarter', '')
    for name, key in {'POSTS_PATH': 'posts', 'TREE_PATH': 'tree',
                      'LINKEDIN_CACHE_PATH': 'linkedin_cache',
                      'GENERATE_POST_SKILL_PATH': 'generate_post_skill',
                      'XLS_PATH': 'posts', 'LOGO_PATH': 'logo', 'LOGO_MIME': 'logo_mime',
                      'SKILL_PATH': 'generate_media_skill'}.items():
        if key in files:
            result[name] = str(files[key])
    content, rules = content_from_config(config)
    result['CONTENT_SETTINGS'] = json.dumps(content)
    result['GENERATE_POST_RULES'] = rules
    result['SLUG_ORDER'] = json.dumps(config.get('slug_order', []))
    media = config.get('media', {})
    if media:
        result['MEDIA_MODE'] = media.get('mode', '')
        for section, prefix in [('images', 'IMAGE'), ('documents', 'DOCUMENT')]:
            for setting, suffix in [('directory', 'DIR'), ('base_url', 'BASE_URL')]:
                if setting in media.get(section, {}):
                    result[f'{prefix}_{suffix}'] = str(media[section][setting])
    return result


def execute(document, selected, root, environment, dry_run=False):
    prepared = []
    # Validate every selected script and checkout before any script can write.
    for step in selected:
        if not step['enabled']:
            continue
        path = (root / step['script']).resolve()
        if not path.is_relative_to(root) or not path.is_file():
            raise ValueError(f"{step['id']}: script missing or outside the repository: {step['script']}")
        for key in step['repositories']:
            checkout = (root / document['config']['repositories'][key]['checkout_path']).resolve()
            if not checkout.is_relative_to(root):
                raise ValueError(f'Invalid checkout path: {key}')
            if not dry_run and not checkout.is_dir():
                raise ValueError(f"{step['id']} requires checkout: {key}")
        child = dict(environment, STEP_ID=step['id'], STEP_NAME=str(step['name']),
                     STEP_INSTRUCTIONS=json.dumps(step['instructions'], ensure_ascii=False))
        prepared.append((step, path, child))
    for step, path, child in prepared:
        print(f"[steps] {step['id']} {step['name']}: {step['script']}", file=sys.stderr, flush=True)
        if not dry_run:
            subprocess.run([sys.executable, str(path)], cwd=root, env=child, check=True)
    return len(prepared)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--client', required=True)
    parser.add_argument('--workflow', required=True)
    parser.add_argument('--phase')
    parser.add_argument('--plan', action='store_true')
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--full-cycle', action='store_true', help='Hand checkout, execution and publishing to YML')
    args = parser.parse_args()
    client = args.client.upper()
    if not re.fullmatch(r'[A-Z0-9_-]+', client):
        parser.error('client must be a single client name')
    document = read_document(client)
    selected = collect_steps(document, args.workflow, args.phase)
    if not args.full_cycle:
        selected = [step for step in selected if not step.get('handler')]
    elif document['execution_version'] != 2:
        raise ValueError('Full-cycle execution requires execution_version: 2')
    if args.plan:
        print(json.dumps(selected, ensure_ascii=False))
        return
    environment = configured_environment(document, client, os.environ)
    environment['PIPELINE_PATH'] = str(find_yml(client))
    if args.full_cycle:
        from lifecycle_driver import drive
        count = drive(document, selected, Path.cwd().resolve(), environment, args.dry_run)
    else:
        count = execute(document, selected, Path.cwd().resolve(), environment, args.dry_run)
    if not count:
        print('[steps] All selected steps are disabled', file=sys.stderr)


if __name__ == '__main__':
    try:
        main()
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        print(f'Step execution failed: {error}', file=sys.stderr)
        sys.exit(1)
