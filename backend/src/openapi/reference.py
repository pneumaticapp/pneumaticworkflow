"""Static API reference content, safe to import while settings load."""

API_DESCRIPTION = (
    'Use the Pneumatic API to run workflows, manage tasks, and work '
    'with files.\n'
    '\n'
    'For operations that accept API keys, copy your key from '
    '**Integrations** and\n'
    'send it as `Authorization: Bearer <api_key>`. Each operation '
    'lists its\n'
    'authentication requirements.\n'
    '\n'
    '## Field values\n'
    '\n'
    'Task `output` and workflow `kickoff` objects are keyed by each '
    "field's\n"
    '`api_name`. Values must use these formats:\n'
    '\n'
    '| Type | Send | Example | Not accepted |\n'
    '| --- | --- | --- | --- |\n'
    '| string | string, max 140 chars | `"New laptop"` | '
    'non-string |\n'
    '| text | string (markdown OK) | `"Line one\\nLine two"` | '
    'non-string |\n'
    '| number | number or numeric string | `1250.5` | '
    '`"about 100"` |\n'
    '| date | Unix timestamp in **seconds** (JSON number); '
    'milliseconds are not validated and currently cause a server '
    'error, so never send them | '
    '`1767225600` | ISO `"2026-01-01"` |\n'
    '| url | string, scheme optional | '
    '`"https://example.com/spec"` | non-string, invalid URL |\n'
    '| radio | one selection **value text** | `"Approved"` | '
    'selection id |\n'
    '| dropdown | same as radio | `"Engineering"` | '
    'selection id |\n'
    '| checkbox | **array** of selection value texts | '
    '`["Legal", "Finance"]` | a single string; ids |\n'
    '| file | **array** of Markdown links whose URL is exactly the '
    '`public_url` from upload; file_id is 8+ chars of '
    '`[A-Za-z0-9_.%-]` | '
    '`["[invoice.pdf](https://app.example.com/files/'
    'a1b2c3d4e5f60789)"]` | bare filename, bare URL, bare file '
    'id |\n'
    '| user | account user **email** or **group name** '
    '(case-insensitive) | `"jane@example.com"` / '
    '`"Finance team"` | numeric user id |\n'
    '\n'
    '- Required fields must be filled. Optional fields can be '
    'cleared with\n'
    '  `null`, `""` or `[]`.\n'
    "- Discover a task's fields with `GET /v2/tasks/{id}`: each "
    'item in\n'
    '  `output` has `api_name`, `type`, `is_required`, `name` and\n'
    '  `selections` (a list of value strings).\n'
    "- Discover a template's kickoff fields with "
    '`GET /templates?is_active=true&search=<template name>`,\n'
    '  then read `kickoff.fields[]` of the item with the matching '
    '`id`:\n'
    '  `api_name`, `type`, `is_required`, `selections` (value '
    'strings, the\n'
    '  same as task output) and `dataset`. If a field has a '
    '`dataset` id,\n'
    "  allowed values are that dataset's items. Template owners "
    'can also\n'
    '  use `GET /templates/{id}`, where `selections` is a list of '
    'objects\n'
    '  with a `value` key. Kickoff values use the same formats as '
    'task\n'
    '  output.\n'
    '- Upload a file first: `POST <FILE_SERVICE_URL>/upload` '
    '(multipart field\n'
    '  `file`). Put the returned `public_url` into the Markdown '
    'link.\n'
)

HEADER_SECURITY_SCHEMES = {
    'publicTemplateAuth': {
        'type': 'apiKey',
        'in': 'header',
        'name': 'X-Public-Authorization',
        'description': (
            'Public or embedded template token. Enter the complete value '
            '`Token <public_id_or_embed_id>`, including the Token prefix. '
            'Only operations allowing public template access accept it.'
        ),
    },
    'guestAuth': {
        'type': 'apiKey',
        'in': 'header',
        'name': 'X-Guest-Authorization',
        'description': (
            'Raw guest JWT from a guest task link; do not add Bearer. '
            'Access is restricted to the assigned task and permitted '
            'workflow operations.'
        ),
    },
}
