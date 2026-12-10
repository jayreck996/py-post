"""Validate executable client-YML steps and retain their declared ordering."""
from pathlib import PurePosixPath


def collect_steps(document, workflow=None, phase=None):
    if type(document.get('execution_version')) is not int or document['execution_version'] not in (1, 2):
        raise ValueError('Executable steps require execution_version: 1 or 2')
    groups = document.get('steps')
    if not isinstance(groups, list) or not groups:
        raise ValueError('steps must be a nonempty list')
    repositories = document['config'].get('repositories', {})
    seen, result, workflows = set(), [], set()

    def walk(node, owner, inherited_phase=None, enabled=True, instructions=()):
        if not isinstance(node, dict):
            raise ValueError('Each step must be a mapping')
        identifier = node.get('id')
        if not isinstance(identifier, str) or not identifier or identifier in seen:
            raise ValueError(f'Step IDs must be nonempty and unique: {identifier}')
        seen.add(identifier)
        flag = node.get('enabled', True)
        if type(flag) is not bool:
            raise ValueError(f'{identifier}.enabled must be a boolean')
        enabled = enabled and flag
        step_phase = node.get('phase', inherited_phase)
        if step_phase is not None and (not isinstance(step_phase, str) or not step_phase):
            raise ValueError(f'{identifier}.phase must be text')
        extra = node.get('instructions', [])
        if not isinstance(extra, list) or any(not isinstance(x, str) or not x.strip() for x in extra):
            raise ValueError(f'{identifier}.instructions must be a list of text instructions')
        instructions = [*instructions, *extra]
        if 'substeps' in node:
            if 'script' in node or 'handler' in node or not isinstance(node['substeps'], list) or not node['substeps']:
                raise ValueError(f'{identifier} must have either a script or nonempty substeps')
            for child in node['substeps']:
                walk(child, owner, step_phase, enabled, instructions)
            return
        script, handler = node.get('script'), node.get('handler')
        if handler is not None:
            if document['execution_version'] != 2 or script is not None or handler not in ('checkout', 'publish', 'update_issues'):
                raise ValueError(f'{identifier}: unknown or ambiguous lifecycle handler')
        else:
            if not isinstance(script, str):
                raise ValueError(f'{identifier} is not executable: script is required')
            path = PurePosixPath(script)
            if path.is_absolute() or '..' in path.parts or path.suffix != '.py':
                raise ValueError(f'{identifier}.script must be a relative Python file')
        required = node.get('repositories')
        if not isinstance(required, list) or any(not isinstance(key, str) for key in required):
            raise ValueError(f'{identifier}.repositories must be a list')
        if set(required) - repositories.keys():
            raise ValueError(f'{identifier} references an unknown repository')
        result.append({**node, 'id': identifier, 'name': node.get('name', identifier),
                       'workflow': owner, 'phase': step_phase, 'script': script, 'handler': handler,
                       'repositories': required, 'enabled': enabled, 'instructions': instructions})

    for group in groups:
        owner = group.get('workflow') if isinstance(group, dict) else None
        if not isinstance(owner, str) or not owner:
            raise ValueError('Each top-level step must specify its workflow')
        workflows.add(owner)
        walk(group, owner)
    if workflow is not None and workflow not in workflows:
        raise ValueError(f'No executable steps for workflow: {workflow}')
    selected = [item for item in result if workflow is None or item['workflow'] == workflow]
    if phase is not None:
        selected = [item for item in selected if item['phase'] == phase]
        if not selected:
            raise ValueError(f'No steps for phase: {workflow}/{phase}')
    return selected
