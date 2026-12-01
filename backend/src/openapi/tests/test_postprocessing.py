"""Request examples rendered into operation descriptions."""

import copy
import re

import pytest
from drf_spectacular.generators import SchemaGenerator

from src.openapi.postprocessing import append_request_examples

pytestmark = pytest.mark.django_db

CODE_RE = re.compile(r'```.*?```|`[^`]*`', re.DOTALL)
HTML_TAG_RE = re.compile(r'<[A-Za-z][^>]*>')


def test_append_request_examples__json_examples__appended_to_description():

    # arrange
    schema = {
        'paths': {
            '/items': {
                'post': {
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
                },
            },
        },
    }

    # act
    result = append_request_examples(
        schema,
        generator=None,
        request=None,
        public=True,
    )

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
    schema = {
        'paths': {
            '/items': {
                'post': {
                    'requestBody': {
                        'content': {
                            'application/json': {
                                'examples': {'Key': {'value': {'a': 1}}},
                            },
                        },
                    },
                },
            },
        },
    }

    # act
    result = append_request_examples(
        schema,
        generator=None,
        request=None,
        public=True,
    )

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
    schema = {'paths': {'/items': {'post': operation}}}
    expected = copy.deepcopy(schema)

    # act
    result = append_request_examples(
        schema,
        generator=None,
        request=None,
        public=True,
    )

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
    result = append_request_examples(
        schema,
        generator=None,
        request=None,
        public=True,
    )

    # assert
    assert result == expected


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


def test_schema__descriptions__no_html_tags_outside_code():
    """Every description in the schema is free of raw <name> placeholders.

    Descriptions are Markdown. Scalar parses a placeholder such as
    <template name> outside a code span as an HTML tag and hides the rest
    of the description, including the appended request examples. Each
    found tag is reported with the schema path of its description.
    """

    # arrange
    schema = SchemaGenerator().get_schema(request=None, public=True)

    # act
    found = []
    nodes = [('', schema)]
    while nodes:
        location, node = nodes.pop()
        if isinstance(node, list):
            for item in node:
                nodes.append((location, item))
        elif isinstance(node, dict):
            for key, value in node.items():
                if key == 'description' and isinstance(value, str):
                    text = CODE_RE.sub('', value)
                    for tag in HTML_TAG_RE.findall(text):
                        found.append((location, tag))
                else:
                    nodes.append((f'{location}/{key}', value))

    # assert
    assert found == []
