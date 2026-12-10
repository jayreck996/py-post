"""Load and validate content generation settings from a client pipeline YML."""
from copy import deepcopy
from pathlib import Path

import yaml

DEFAULT_CONTENT = {
    'posts_per_batch': 6,
    'pillars': ['SERVICES', 'INDUSTRY', 'AUTHORITY', 'PEOPLE', 'TRUST', 'ENGAGEMENT'],
    'activity_window_days': 7,
    'allowed_media_types': ['png', 'jpg', 'gif', 'pdf', 'mp4'],
    'required_media_types': ['png', 'jpg', 'gif', 'pdf', 'mp4'],
    'min_distinct_media_types': 5,
    'prohibit_double_hyphens': True,
}


def validate_content(settings):
    if not isinstance(settings, dict):
        raise ValueError('config.content must be a mapping')
    unknown = set(settings) - set(DEFAULT_CONTENT)
    if unknown:
        raise ValueError(f'Unknown config.content settings: {sorted(unknown)}')
    result = deepcopy(DEFAULT_CONTENT)
    result.update(settings)
    for key in ('posts_per_batch', 'activity_window_days', 'min_distinct_media_types'):
        if type(result[key]) is not int or result[key] < 1:
            raise ValueError(f'config.content.{key} must be a positive integer')
    for key in ('pillars', 'allowed_media_types', 'required_media_types'):
        values = result[key]
        if not isinstance(values, list) or any(not isinstance(v, str) or not v.strip() for v in values):
            raise ValueError(f'config.content.{key} must be a list of nonempty strings')
        if len(values) != len(set(values)):
            raise ValueError(f'config.content.{key} must not contain duplicates')
    if result['posts_per_batch'] != len(result['pillars']):
        raise ValueError('config.content.posts_per_batch must equal the number of pillars (one post per pillar)')
    allowed = set(result['allowed_media_types'])
    if any(v != v.lower() for v in allowed):
        raise ValueError('config.content.allowed_media_types must be lowercase')
    if not set(result['required_media_types']) <= allowed:
        raise ValueError('config.content.required_media_types must be allowed media types')
    if max(result['min_distinct_media_types'], len(result['required_media_types'])) > min(len(allowed), result['posts_per_batch']):
        raise ValueError('config.content media requirements cannot fit in the batch')
    if type(result['prohibit_double_hyphens']) is not bool:
        raise ValueError('config.content.prohibit_double_hyphens must be a boolean')
    return result


def load_content(path):
    with Path(path).open(encoding='utf-8') as source:
        document = yaml.safe_load(source)
    if not isinstance(document, dict) or not isinstance(document.get('config'), dict):
        raise ValueError(f'{path} must contain a config mapping')
    return content_from_config(document['config'])


def content_from_config(config):
    """Validate the effective client config after shared defaults have been merged."""
    if not isinstance(config, dict):
        raise ValueError('Client config must be a mapping')
    settings = validate_content(config.get('content', {}))
    rules = config.get('generate_post_rules', '')
    if not isinstance(rules, str):
        raise ValueError('config.generate_post_rules must be text')
    return settings, rules.strip()
