"""Execute every post-authentication lifecycle operation declared in client YML."""
from datetime import date
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from driver_repositories import checkout_repository, git_environment, repository_path


def setting(document, binding):
    if not isinstance(binding, dict) or set(binding) != {'from'}:
        raise ValueError('Publish paths require a from: config... binding')
    value = document
    for key in binding['from'].split('.'):
        if not isinstance(value, dict) or key not in value:
            raise ValueError(f'Unknown configuration binding: {binding["from"]}')
        value = value[key]
    if not isinstance(value, str) or not value:
        raise ValueError('Publish path binding must resolve to text')
    return value


def publish_paths(document, step, root):
    definition = document['config']['repositories'][step['repository']]
    checkout = repository_path(definition, root)
    result = []
    for binding in step.get('paths', []):
        path = (root / setting(document, binding)).resolve()
        if not path.is_relative_to(checkout) or path == checkout:
            raise ValueError('Publish paths must be inside the selected data checkout')
        result.append(path.relative_to(checkout).as_posix())
    if not result:
        raise ValueError('A publish step must select at least one path')
    return result


def update_issues(document, artifact, environment):
    tree_path = document['config']['files']['tree']
    result = subprocess.run(['gh', 'issue', 'list', '--state', 'open', '--limit', '1000',
                             '--json', 'number,body'], check=True, capture_output=True, text=True, env=environment)
    start, end = '<!-- TREE-START -->', '<!-- TREE-END -->'
    for issue in json.loads(result.stdout):
        body = issue.get('body') or ''
        if tree_path not in body or start not in body or end not in body:
            continue
        updated = body[:body.index(start)+len(start)] + '\n' + artifact.read_text().strip() + '\n' + body[body.index(end):]
        if updated == body:
            continue
        with tempfile.NamedTemporaryFile(mode='w', suffix='.md', encoding='utf-8') as output:
            output.write(updated)
            output.flush()
            subprocess.run(['gh', 'issue', 'edit', str(issue['number']), '--body-file', output.name],
                           check=True, env=environment)


def drive(document, steps, root, environment, dry_run=False):
    config = document['config']
    environment = dict(environment)
    week = environment.get('CONTENT_WEEK') or str(date.today().isocalendar()[1])
    if not week.isdigit() or not 1 <= int(week) <= 53:
        raise ValueError('CONTENT_WEEK must be 1..53')
    environment['CONTENT_WEEK'] = week
    if environment.get('GITHUB_OUTPUT') and not dry_run:
        with open(environment['GITHUB_OUTPUT'], 'a') as output:
            output.write(f'week={week}\n')
    variables = {'CLIENT': environment['CLIENT'], 'CONTENT_WEEK': week, 'DATE': date.today().isoformat()}
    # Complete preflight before the first checkout, API request, or data write.
    prepared = []
    for step in steps:
        if not step['enabled']:
            continue
        handler = step.get('handler')
        for key in step['repositories']:
            repository_path(config['repositories'][key], root)
        if handler == 'publish':
            if step.get('repository') not in step['repositories']:
                raise ValueError('Publish repository must be declared in repositories')
            paths = publish_paths(document, step, root)
            try:
                message = step['message'].format_map(variables)
            except (KeyError, ValueError) as error:
                raise ValueError('Publish messages may use CLIENT, CONTENT_WEEK and DATE') from error
            prepared.append((step, (paths, message)))
        elif handler == 'checkout':
            prepared.append((step, None))
        elif handler == 'update_issues':
            prepared.append((step, None))
        elif handler is None:
            script = (root / step['script']).resolve()
            if not script.is_relative_to(root) or not script.is_file():
                raise ValueError(f'Missing script: {step["script"]}')
            prepared.append((step, script))
        else:
            raise ValueError(f'Unknown lifecycle handler: {handler}')
    artifacts, results = {}, []
    with tempfile.TemporaryDirectory(prefix='post-driver-') as directory:
        try:
            for step, detail in prepared:
                kind = step.get('handler') or step['script']
                print(f"[driver] {step['id']} {step['name']}: {kind}", file=sys.stderr, flush=True)
                if dry_run:
                    continue
                handler = step.get('handler')
                if handler == 'checkout':
                    for key in step['repositories']:
                        checkout_repository(config['repositories'][key], root, environment)
                elif handler == 'publish':
                    key = step['repository']
                    definition = config['repositories'][key]
                    checkout = repository_path(definition, root)
                    paths = []
                    for relative in detail[0]:
                        tracked = subprocess.run(['git', '-C', str(checkout), 'ls-files', '--', relative],
                                                 check=True, text=True, capture_output=True).stdout
                        if (checkout / relative).exists() or tracked.strip():
                            paths.append(relative)
                    if not paths:
                        results.append({'id': step['id'], 'status': 'no changes'})
                        continue
                    subprocess.run(['bash', str(root / '.github/scripts/publish-changes.sh'),
                                    definition['checkout_path'], detail[1], *paths], cwd=root,
                                   env=git_environment(definition, environment), check=True)
                elif handler == 'update_issues':
                    name = step.get('artifact')
                    if name not in artifacts:
                        raise ValueError(f'Missing generated artifact: {name}')
                    update_issues(document, artifacts[name], environment)
                else:
                    for key in step['repositories']:
                        if not repository_path(config['repositories'][key], root).is_dir():
                            raise ValueError(f'Missing required checkout: {key}')
                    child = dict(environment, STEP_ID=step['id'], STEP_NAME=str(step['name']),
                                 STEP_INSTRUCTIONS=json.dumps(step['instructions'], ensure_ascii=False))
                    if step.get('output'):
                        output = Path(directory) / f'{len(artifacts)}.md'
                        with output.open('w') as stream:
                            subprocess.run([sys.executable, str(detail)], cwd=root, env=child, check=True, stdout=stream)
                        artifacts[step['output']] = output
                    else:
                        subprocess.run([sys.executable, str(detail)], cwd=root, env=child, check=True)
                results.append({'id': step['id'], 'status': 'success'})
        except Exception:
            results.append({'id': step['id'], 'status': 'failed'})
            raise
        finally:
            if environment.get('GITHUB_STEP_SUMMARY') and not dry_run:
                with open(environment['GITHUB_STEP_SUMMARY'], 'a') as summary:
                    summary.write('### YML driver results\n\n' + '\n'.join(f"- {r['id']}: {r['status']}" for r in results) + '\n')
    return len(prepared)
