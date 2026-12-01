"""Request examples rendered into operation descriptions."""

import copy

import pytest
from drf_spectacular.generators import SchemaGenerator

from src.openapi.postprocessing import append_request_examples


def _schema(operation):
    return {'paths': {'/items': {'post': operation}}}


def _run(schema):
    return append_request_examples(
        schema, generator=None, request=None, public=True,
    )


def test_append_request_examples__json_examples__appended_to_description():

    # arrange
    schema = _schema({
        'description': 'Creates an item.',
        'requestBody': {
            'content': {
                'application/json': {
                    'examples': {
                        'Minimal': {
                            'summary': 'Minimal item',
                            'description': 'Only the name.',
                            'value': {'name': 'Лампа'},
                        },
                    },
                },
            },
        },
    })

    # act
    result = _run(schema)

    # assert
    description = result['paths']['/items']['post']['description']
    assert description == (
        'Creates an item.\n\n'
        '### Request examples\n\n'
        '**Minimal item**\n\n'
        'Only the name.\n\n'
        '```json\n{\n  "name": "Лампа"\n}\n```'
    )


def test_append_request_examples__no_description__examples_only():

    # arrange
    schema = _schema({
        'requestBody': {
            'content': {
                'application/json': {
                    'examples': {'Key': {'value': {'a': 1}}},
                },
            },
        },
    })

    # act
    result = _run(schema)

    # assert
    assert result['paths']['/items']['post']['description'] == (
        '### Request examples\n\n**Key**\n\n```json\n{\n  "a": 1\n}\n```'
    )


@pytest.mark.parametrize('operation', [
    {'description': 'No body.'},
    {
        'description': 'Form only.',
        'requestBody': {
            'content': {
                'multipart/form-data': {
                    'examples': {'Key': {'value': {'a': 1}}},
                },
            },
        },
    },
    {
        'description': 'External only.',
        'requestBody': {
            'content': {
                'application/json': {
                    'examples': {
                        'Key': {'externalValue': 'https://example.com/a'},
                    },
                },
            },
        },
    },
])
def test_append_request_examples__nothing_to_render__unchanged(operation):

    # arrange
    schema = _schema(operation)
    expected = copy.deepcopy(schema)

    # act
    result = _run(schema)

    # assert
    assert result == expected


def test_append_request_examples__path_parameters__ignored():

    # arrange
    schema = {
        'paths': {
            '/items/{id}': {
                'parameters': [{'name': 'id', 'in': 'path'}],
            },
        },
    }
    expected = copy.deepcopy(schema)

    # act
    result = _run(schema)

    # assert
    assert result == expected


@pytest.mark.django_db
def test_schema__task_complete__description_contains_request_examples():

    # arrange
    # act
    schema = SchemaGenerator().get_schema(request=None, public=True)

    # assert
    operation = schema['paths']['/v2/tasks/{id}/complete']['post']
    assert '### Request examples' in operation['description']
    assert '**File field (upload first)**' in operation['description']
    assert '"attachments"' in operation['description']
    assert operation['requestBody']['content']['application/json'][
        'examples'
    ]
    assert 'TaskStatusEnum' in schema['components']['schemas']
