from drf_spectacular.utils import OpenApiExample

# Template run

TEMPLATE_RUN_EXAMPLE = OpenApiExample(
    'Minimal: one kickoff field',
    description=(
        'Replace kickoff keys with api_name values from '
        '`GET /templates?is_active=true&search=<template name>` '
        '(matching item kickoff.fields[]: api_name, type, '
        'is_required, selections as value strings, dataset). '
        "Dataset fields use that dataset's items. Template owners "
        'can also use GET /templates/{id} (selections are objects '
        'with a value key). Values use the same formats as task '
        'output.'
    ),
    value={
        'name': 'Onboard: Jane Doe',
        'is_urgent': False,
        'kickoff': {
            'employee-name': 'Jane Doe',
        },
    },
    request_only=True,
)

TEMPLATE_RUN_ALL_TYPES_EXAMPLE = OpenApiExample(
    'All kickoff field types',
    description=(
        'One kickoff key per field type. Replace keys, selection texts, '
        'user email/group and file URLs using '
        '`GET /templates?is_active=true&search=<template name>` '
        '(matching item kickoff.fields[]: api_name, type, '
        'is_required, selections as value strings, dataset; dataset '
        "fields use that dataset's items) and your file service. "
        'Template owners can also use GET /templates/{id} '
        '(selections are objects with a value key).'
    ),
    value={
        'name': 'Approve purchase',
        'is_urgent': False,
        'kickoff': {
            'short-answer': 'New laptop',
            'details': 'Line one\nLine two',
            'amount': 1250.5,
            'due-date': 1767225600,
            'website': 'https://example.com/spec',
            'decision': 'Approved',
            'department': 'Engineering',
            'approvals': ['Legal', 'Finance'],
            'attachments': [
                (
                    '[invoice.pdf]'
                    '(https://app.example.com/files/a1b2c3d4e5f60789)'
                ),
            ],
            'reviewer': 'jane@example.com',
        },
    },
    request_only=True,
)

TEMPLATE_RUN_SELECTIONS_EXAMPLE = OpenApiExample(
    'Selection fields (radio, dropdown, checkbox)',
    description=(
        'Send selection value texts from kickoff.fields[].selections, '
        'not selection ids. Checkbox must be an array of strings. '
        'Discover fields via '
        '`GET /templates?is_active=true&search=<template name>`.'
    ),
    value={
        'name': 'Approve purchase',
        'is_urgent': False,
        'kickoff': {
            'decision': 'Approved',
            'department': 'Engineering',
            'approvals': ['Legal', 'Finance'],
        },
    },
    request_only=True,
)

TEMPLATE_RUN_FILE_EXAMPLE = OpenApiExample(
    'File field (upload first)',
    description=(
        '1) POST multipart file to the file service /upload and read '
        'public_url from the response.\n  2) Send an array of Markdown '
        'links "[name](public_url)" using exactly that public_url. '
        'A bare filename, bare URL or file id is rejected.'
    ),
    value={
        'name': 'Approve purchase',
        'is_urgent': False,
        'kickoff': {
            'attachments': [
                (
                    '[invoice.pdf]'
                    '(https://app.example.com/files/a1b2c3d4e5f60789)'
                ),
            ],
        },
    },
    request_only=True,
)

TEMPLATE_RUN_USER_EXAMPLE = OpenApiExample(
    'User field (email or group name)',
    description=(
        'Send an account user email or a group name (case-insensitive). '
        'Numeric user ids are rejected.'
    ),
    value={
        'name': 'Approve purchase',
        'is_urgent': False,
        'kickoff': {
            'reviewer': 'jane@example.com',
        },
    },
    request_only=True,
)

TEMPLATE_RUN_CLEAR_OPTIONAL_EXAMPLE = OpenApiExample(
    'Clearing optional fields',
    description=(
        'Optional fields accept null, an empty string or an empty array. '
        'Required fields must still be filled.'
    ),
    value={
        'name': 'Approve purchase',
        'is_urgent': False,
        'kickoff': {
            'details': None,
            'website': '',
            'approvals': [],
        },
    },
    request_only=True,
)

# Public template run (same field-value formats; body key is fields)

TEMPLATE_PUBLIC_RUN_EXAMPLE = OpenApiExample(
    'Minimal: one kickoff field',
    description=(
        'Replace fields keys with api_name values from '
        'GET /templates/public. Value formats match authenticated '
        'run-workflow kickoff fields. captcha is required only when '
        'show_captcha=true.'
    ),
    value={
        'fields': {
            'employee-name': 'Jane Doe',
        },
    },
    request_only=True,
)

TEMPLATE_PUBLIC_RUN_ALL_TYPES_EXAMPLE = OpenApiExample(
    'All kickoff field types',
    description=(
        'One fields key per field type. Replace keys, selection texts, '
        'user email/group and file URLs using GET /templates/public '
        'and your file service.'
    ),
    value={
        'fields': {
            'short-answer': 'New laptop',
            'details': 'Line one\nLine two',
            'amount': 1250.5,
            'due-date': 1767225600,
            'website': 'https://example.com/spec',
            'decision': 'Approved',
            'department': 'Engineering',
            'approvals': ['Legal', 'Finance'],
            'attachments': [
                (
                    '[invoice.pdf]'
                    '(https://app.example.com/files/a1b2c3d4e5f60789)'
                ),
            ],
            'reviewer': 'jane@example.com',
        },
    },
    request_only=True,
)

TEMPLATE_PUBLIC_RUN_SELECTIONS_EXAMPLE = OpenApiExample(
    'Selection fields (radio, dropdown, checkbox)',
    description=(
        'Send selection value texts from the public template field '
        'selections, not selection ids. Checkbox must be an array of '
        'strings. Discover fields via GET /templates/public.'
    ),
    value={
        'fields': {
            'decision': 'Approved',
            'department': 'Engineering',
            'approvals': ['Legal', 'Finance'],
        },
    },
    request_only=True,
)

TEMPLATE_PUBLIC_RUN_FILE_EXAMPLE = OpenApiExample(
    'File field (upload first)',
    description=(
        '1) POST multipart file to the file service /upload and read '
        'public_url from the response.\n  2) Send an array of Markdown '
        'links "[name](public_url)" using exactly that public_url. '
        'A bare filename, bare URL or file id is rejected.'
    ),
    value={
        'fields': {
            'attachments': [
                (
                    '[invoice.pdf]'
                    '(https://app.example.com/files/a1b2c3d4e5f60789)'
                ),
            ],
        },
    },
    request_only=True,
)

TEMPLATE_PUBLIC_RUN_USER_EXAMPLE = OpenApiExample(
    'User field (email or group name)',
    description=(
        'Send an account user email or a group name (case-insensitive). '
        'Numeric user ids are rejected.'
    ),
    value={
        'fields': {
            'reviewer': 'jane@example.com',
        },
    },
    request_only=True,
)

TEMPLATE_PUBLIC_RUN_CLEAR_OPTIONAL_EXAMPLE = OpenApiExample(
    'Clearing optional fields',
    description=(
        'Optional fields accept null, an empty string or an empty array. '
        'Required fields must still be filled.'
    ),
    value={
        'fields': {
            'details': None,
            'website': '',
            'approvals': [],
        },
    },
    request_only=True,
)

# Template create

TEMPLATE_CREATE_ACTIVE_EXAMPLE = OpenApiExample(
    'Create active template',
    description=(
        'Replace owner and performer source_id with a user ID on your '
        'account. IDs are strings. Includes an empty kickoff form.'
    ),
    value={
        'name': 'Employee onboarding',
        'kickoff': {'fields': []},
        'owners': [{'type': 'user', 'role': 'owner', 'source_id': '1'}],
        'tasks': [
            {
                'name': 'Fill out paperwork',
                'number': 1,
                'raw_performers': [{'type': 'user', 'source_id': '1'}],
            },
        ],
        'is_active': True,
    },
    request_only=True,
)

TEMPLATE_CREATE_DRAFT_EXAMPLE = OpenApiExample(
    'Create draft template',
    value={
        'name': 'Employee onboarding',
        'is_active': False,
        'description': 'Prepare a new employee for their first day.',
        'wf_name_template': 'Employee onboarding',
        'is_public': False,
        'is_embedded': False,
        'public_success_url': None,
        'finalizable': True,
        'reminder_notification': True,
        'completion_notification': False,
        'starter_can_delete': False,
    },
    description=(
        'Inactive drafts accept incomplete data, including an empty object '
        'or a null name. An active template additionally requires kickoff '
        'and non-empty tasks and owners. Most draft settings are stored as '
        'supplied and validated only when activating the template. '
        'Public and embed flags are normalized to booleans.'
    ),
    request_only=True,
)

# AI

TEMPLATE_AI_EXAMPLE = OpenApiExample(
    'Unsaved template preview',
    description=(
        'Returned before saving. Generated api_name values vary. '
        'The owner source_id is a string; the default performer user ID '
        'is an integer.'
    ),
    value={
        'name': 'Employee onboarding',
        'wf_name_template': None,
        'description': '',
        'is_active': False,
        'finalizable': True,
        'starter_can_delete': True,
        'is_public': False,
        'owners': [{'type': 'user', 'source_id': '1', 'role': 'owner'}],
        'kickoff': {
            'description': '',
            'fields': [{
                'name': 'Employee', 'type': 'text',
                'api_name': 'field-employee',
            }],
            'fieldsets': [{
                'title': 'Contact details',
                'api_name': 'contact-details',
                'fields': [{
                    'name': 'Phone', 'type': 'text',
                    'api_name': 'field-phone',
                }],
            }],
        },
        'tasks': [{
            'name': 'Fill out paperwork',
            'number': 1,
            'api_name': 'task-onboarding',
            'raw_performers': [{
                'type': 'user', 'source_id': 1, 'label': 'Jane Doe',
            }],
        }],
    },
    response_only=True,
    status_codes=['200'],
)
