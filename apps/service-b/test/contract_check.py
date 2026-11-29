"""Validate observed HTTP exchanges against OpenAPI 3.1."""
import copy
import json
import sys
from pathlib import Path
import jsonschema
import yaml

spec = yaml.safe_load((Path(__file__).resolve().parents[3] / 'docs/api/service-b-v1.openapi.yaml').read_text())
exchanges = json.load(sys.stdin)
if '--mutate' in sys.argv:
    spec = copy.deepcopy(spec)
    spec['components']['schemas']['MutationOutcome']['properties']['version']['minimum'] = 999

def resolve(value):
    while isinstance(value, dict) and '$ref' in value:
        pointer = value['$ref']
        assert pointer.startswith('#/')
        value = spec
        for part in pointer[2:].split('/'):
            value = value[part.replace('~1', '/').replace('~0', '~')]
    return value

def validate(schema, value):
    root = {'$schema': 'https://json-schema.org/draft/2020-12/schema', 'components': spec['components'], 'allOf': [schema]}
    jsonschema.Draft202012Validator(root, format_checker=jsonschema.FormatChecker()).validate(value)

for item in exchanges:
    path = spec['paths'][item['path']]
    operation = path[item['method'].lower()]
    headers = {k.lower(): v for k, v in item['request_headers'].items()}
    for parameter in path.get('parameters', []) + operation.get('parameters', []):
        parameter = resolve(parameter)
        if parameter['in'] == 'header':
            value = headers.get(parameter['name'].lower())
            if parameter.get('required'):
                assert value is not None, parameter['name']
            if value is not None:
                validate(parameter['schema'], value)
        elif parameter['in'] == 'path':
            validate(parameter['schema'], item['path_id'])
    if 'request_body' in item:
        validate(operation['requestBody']['content']['application/json']['schema'], item['request_body'])
    response = resolve(operation['responses'][str(item['status'])])
    headers = {k.lower(): v for k, v in item['response_headers'].items()}
    for name, header in response.get('headers', {}).items():
        header = resolve(header)
        value = headers.get(name.lower())
        if header.get('required'):
            assert value is not None, name
        if value is not None:
            validate(header['schema'], value)
    if 'content' in response:
        media = headers['content-type'].split(';')[0]
        validate(response['content'][media]['schema'], item['response_body'])
