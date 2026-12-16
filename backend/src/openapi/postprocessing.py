"""Post-process the generated OpenAPI schema."""

import json
from typing import Any, Dict, List, Optional

_HTTP_METHODS = {
    'get', 'put', 'post', 'delete', 'options', 'head', 'patch', 'trace',
}
_EXAMPLES_HEADING = '### Request examples'


def _example_to_markdown(key: str, example: Dict[str, Any]) -> Optional[str]:
    """Render one OpenAPI example object as a Markdown block.

    The title is the example summary, or the example key when there is
    no summary. Returns None for examples without an inline value, such
    as externalValue examples.

    Input:
        key = 'FileField(uploadFirst)'
        example = {
            'summary': 'File field (upload first)',
            'description': 'Upload the file first.',
            'value': {'output': {'attachments': ['[a.pdf](https://x/a)']}},
        }

    Result:
        **File field (upload first)**

        Upload the file first.

        ```json
        {
          "output": {
            "attachments": [
              "[a.pdf](https://x/a)"
            ]
          }
        }
        ```

    Input:
        key = 'Remote'
        example = {'externalValue': 'https://example.com/a.json'}

    Result:
        None
    """
    if 'value' not in example:
        return None
    body = json.dumps(example['value'], indent=2, ensure_ascii=False)
    parts = [f"**{example.get('summary') or key}**"]
    if example.get('description'):
        parts.append(example['description'])
    parts.append(f'```json\n{body}\n```')
    return '\n\n'.join(parts)


def _examples_to_markdown(operation: Dict[str, Any]) -> Optional[str]:
    """Render the JSON request examples of an operation as a section.

    Only requestBody examples for application/json are used. Returns
    None when the operation has no examples that can be rendered.

    Input:
        operation = {
            'description': 'Completes the task.',
            'requestBody': {
                'content': {
                    'application/json': {
                        'examples': {
                            'Minimal': {
                                'summary': 'Minimal: one string field',
                                'value': {'output': {'result': 'Done'}},
                            },
                        },
                    },
                },
            },
        }

    Result:
        ### Request examples

        **Minimal: one string field**

        ```json
        {
          "output": {
            "result": "Done"
          }
        }
        ```

    Input:
        operation = {'description': 'Returns the task.'}

    Result:
        None
    """
    content = operation.get('requestBody', {}).get('content', {})
    examples = content.get('application/json', {}).get('examples') or {}
    blocks: List[str] = []
    for key, example in examples.items():
        block = _example_to_markdown(key, example)
        if block:
            blocks.append(block)
    if not blocks:
        return None
    return f'{_EXAMPLES_HEADING}\n\n' + '\n\n'.join(blocks)


def append_request_examples(
    result: Dict[str, Any],
    generator: Any,
    request: Any,
    public: bool,
) -> Dict[str, Any]:
    """Render JSON request examples into operation descriptions.

    Scalar shows only one request example at a time, so every example is
    also written into the description as text. The examples themselves
    stay in the schema for clients and code samples.

    The schema is changed in place and returned, as drf-spectacular
    expects from postprocessing hooks. Path-level keys such as
    parameters are skipped.

    Input:
        result = {
            'paths': {
                '/v2/tasks/{id}/complete': {
                    'parameters': [{'name': 'id', 'in': 'path'}],
                    'post': {
                        'description': 'Completes the task.',
                        'requestBody': {
                            'content': {
                                'application/json': {
                                    'examples': {
                                        'Minimal': {
                                            'summary': 'Minimal',
                                            'value': {'output': {}},
                                        },
                                    },
                                },
                            },
                        },
                    },
                },
            },
        }

    Result: the same dict, where the post description becomes
        Completes the task.

        ### Request examples

        **Minimal**

        ```json
        {
          "output": {}
        }
        ```
    """
    for path_item in result.get('paths', {}).values():
        for method, operation in path_item.items():
            if method not in _HTTP_METHODS:
                continue
            examples = _examples_to_markdown(operation)
            if not examples:
                continue
            description = operation.get('description')
            operation['description'] = (
                f'{description}\n\n{examples}' if description else examples
            )
    return result
