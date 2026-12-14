"""Synthetic YAML contract tests using selected actual Kingfisher ASTs only."""
import argparse
import ast
from collections.abc import Mapping
from copy import deepcopy
import datetime
import hashlib
import json
from pathlib import Path
import sys

import yaml

ROOT = Path(__file__).resolve().parents[1]
DEV = Path('/home/ian/WAMF-DEV')
CONFIG = '''config_version: 2
classification:
  model: fixture.tflite
  threshold: 0.7
  threads: 4
frigate:
  camera: [Garden, "Jardin – 鳥"]
  enabled: true
retention:
  schedule: {enabled: false, hour: 3}
custom:
  absent: null
  quoted_bool: "on"
  quoted_int: "007"
  nested: [{name: "mésange 🐦", values: [1, 2.5, false, null]}]
'''
SECRETS = '''secrets_version: 1
mqtt: {username: "fixture-user", password: "SYNTHETIC-ONLY: # pass"}
admin: {password_hash: "SYNTHETIC-HASH", session_secret: "SYNTHETIC-SESSION"}
api: {token_hash: "SYNTHETIC-TOKEN"}
'''
CATALOGUE = '''catalogue_version: 1
default: {model_id: synthetic-bird, version: v1}
models:
  - id: synthetic-bird
    name: "Synthetic 鳥"
    description: "No downloaded model"
    artifacts:
      - version: v1
        filename: fixture.tflite
        sha256: "0000000000000000000000000000000000000000000000000000000000000000"
        size_bytes: 123
        background: {index: 964, display_label: Background, category_label: background}
'''


def selected(file, names, namespace):
    source = (DEV / file).read_text()
    tree = ast.parse(source)
    nodes = [n for n in tree.body if isinstance(n, (ast.ClassDef, ast.FunctionDef)) and n.name in names]
    assert {n.name for n in nodes} == set(names)
    exec(compile(ast.Module(body=nodes, type_ignores=[]), file, 'exec'), namespace)
    return {n.name: hashlib.sha256(ast.get_source_segment(source, n).encode()).hexdigest() for n in nodes}


def typed(value):
    if isinstance(value, dict):
        return ['dict', [[typed(k), typed(v)] for k, v in value.items()]]
    if isinstance(value, (list, tuple)):
        return [type(value).__name__, [typed(v) for v in value]]
    if isinstance(value, (datetime.date, datetime.datetime)):
        return [type(value).__name__, value.isoformat()]
    return [type(value).__name__, value]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    assert args.output.resolve().is_relative_to(ROOT) and not args.output.exists()
    ns = dict(yaml=yaml, Mapping=Mapping, deepcopy=deepcopy, CURRENT_SECRETS_VERSION=1, Path=Path)
    hashes = {}
    hashes.update(selected('app/model_catalogue.py', ['ModelCatalogueError', '_CatalogueLoader', '_unique_mapping'], ns))
    ns['_CatalogueLoader'].add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, ns['_unique_mapping'])
    hashes.update(selected('app/config_secrets.py', ['SecretsValidationError', 'validate_secrets', 'parse_secrets_content'], ns))
    hashes.update(selected('app/config_loader.py', ['load_persisted_config'], ns))
    hashes.update(selected('app/config_editor.py', ['load_config_from_content'], ns))
    results = {}

    def record(name, action, expected=None, error=None):
        try:
            value = action()
        except Exception as exc:
            assert error is not None and type(exc).__name__ == error, (name, type(exc).__name__, error)
            results[name] = dict(exception=type(exc).__name__, yaml_error=isinstance(exc, yaml.YAMLError),
                                 message=str(exc) if not isinstance(exc, yaml.YAMLError) else None,
                                 cause=type(exc.__cause__).__name__ if exc.__cause__ else None)
        else:
            assert error is None, (name, 'expected exception', error)
            if expected is not None:
                assert typed(value) == typed(expected), (name, value, expected)
            results[name] = dict(value=typed(value))
        return results[name]

    config = yaml.safe_load(CONFIG)
    assert config['classification'] == {'model': 'fixture.tflite', 'threshold': .7, 'threads': 4}
    assert config['custom']['quoted_bool'] == 'on' and config['custom']['quoted_int'] == '007'
    record('nested_unicode_config', lambda: yaml.safe_load(CONFIG), config)
    record('secrets_validated', lambda: ns['parse_secrets_content'](SECRETS), yaml.safe_load(SECRETS))
    record('catalogue_custom_loader', lambda: yaml.load(CATALOGUE, Loader=ns['_CatalogueLoader']), yaml.safe_load(CATALOGUE))
    dumps = {}
    for name, value in [('config', config), ('secrets', yaml.safe_load(SECRETS)), ('catalogue', yaml.safe_load(CATALOGUE))]:
        dumps[name] = yaml.safe_dump(value, sort_keys=False)
        record(name + '_roundtrip', lambda: yaml.safe_load(dumps[name]), value)
    record('scalar_resolution', lambda: yaml.safe_load('[yes, no, on, off, true, FALSE, null, ~, 007, 0x10, 1.25, "yes", "007", "null"]'),
           [True, False, True, False, True, False, None, None, 7, 16, 1.25, 'yes', '007', 'null'])
    record('timestamp', lambda: yaml.safe_load('day: 2026-01-02'), {'day': datetime.date(2026, 1, 2)})
    record('alias_mapping', lambda: yaml.safe_load('base: &base {x: 1}\ncopy: *base'), {'base': {'x': 1}, 'copy': {'x': 1}})
    record('safe_duplicate_last_wins', lambda: yaml.safe_load('x: 1\nx: 2'), {'x': 2})
    record('safe_nested_duplicate', lambda: yaml.safe_load('outer: {x: 1, x: 2}'), {'outer': {'x': 2}})
    for name, text in [('duplicate', 'x: 1\nx: 2'), ('nested_duplicate', 'outer: {x: 1, x: 2}'),
                       ('nonstring', '1: value'), ('bool_key', 'true: value')]:
        record('custom_' + name, lambda text=text: yaml.load(text, Loader=ns['_CatalogueLoader']), error='ModelCatalogueError')
    record('catalogue_merge_key', lambda: yaml.load('base: &b {x: 1}\ncopy: {<<: *b}', Loader=ns['_CatalogueLoader']), error='ConstructorError')
    for name, text in [('empty', ''), ('comments', '# synthetic only\n'), ('explicit_null', 'null')]:
        record(name + '_safe', lambda text=text: yaml.safe_load(text))
        record(name + '_editor', lambda text=text: ns['load_config_from_content'](text), {})
    for name, text, exception in [('malformed', 'x: [1,', 'ParserError'),
                                  ('unknown_tag', 'x: !unsupported value', 'ConstructorError'),
                                  ('python_tag', '!!python/object:builtins.object {}', 'ConstructorError'),
                                  ('multiple_documents', 'x: 1\n---\nx: 2', 'ComposerError')]:
        record(name, lambda text=text: yaml.safe_load(text), error=exception)
        record(name + '_custom', lambda text=text: yaml.load(text, Loader=ns['_CatalogueLoader']), error=exception)
    record('secrets_empty', lambda: ns['parse_secrets_content'](''), error='SecretsValidationError')
    record('secrets_unquoted_password', lambda: ns['parse_secrets_content']('secrets_version: 1\nmqtt: {password: on}'), error='SecretsValidationError')
    record('secrets_quoted_password', lambda: ns['parse_secrets_content']('secrets_version: 1\nmqtt: {password: "on"}'), {'secrets_version': 1, 'mqtt': {'password': 'on'}})
    record('secrets_malformed_wrapped', lambda: ns['parse_secrets_content']('mqtt: [SYNTHETIC-SENTINEL'), error='SecretsValidationError')
    assert 'SYNTHETIC-SENTINEL' not in results['secrets_malformed_wrapped']['message']
    for name, text, expected, error in [('valid', CONFIG, config, None), ('empty', '', {}, None),
                                       ('null', 'null', {}, None), ('list', '[1,2]', None, 'ValueError'),
                                       ('malformed', 'x: [1,', None, 'ValueError')]:
        ns['read_active_text'] = lambda path, text=text: text
        record('persisted_' + name, lambda: ns['load_persisted_config']('synthetic.yml'), expected, error)
    assert yaml.__with_libyaml__
    from yaml import _yaml
    assert _yaml.__file__.endswith(".so")
    record('compiled_safe_load', lambda: yaml.load(CONFIG, Loader=yaml.CSafeLoader), config)
    record('compiled_dump_roundtrip', lambda: yaml.safe_load(yaml.dump(config, Dumper=yaml.CSafeDumper, sort_keys=False)), config)
    assert not any(k.startswith('app.') for k in sys.modules)
    report = dict(python=sys.version, pyyaml=yaml.__version__, compiled_extension=True,
                  source_function_sha256=hashes, cases=results, dumps=dumps, all_expectations_passed=True,
                  qualification='Selected source ASTs; synthetic input only; no application imports or lifecycle execution')
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + '\n')
    print(len(results), 'YAML cases passed', yaml.__version__, sys.version.split()[0])


if __name__ == '__main__':
    main()
