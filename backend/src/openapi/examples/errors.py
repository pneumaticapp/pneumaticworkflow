from drf_spectacular.utils import OpenApiExample

# Common errors

VALIDATION_ERROR_EXAMPLE = OpenApiExample(
    'Validation error',
    value={
        'message': 'Template name cannot be empty',
        'code': 'validation_error',
        'details': {
            'name': 'name',
            'reason': 'Template name cannot be empty',
        },
    },
    response_only=True,
    status_codes=['400'],
)

UNAUTHORIZED_EXAMPLE = OpenApiExample(
    'Unauthorized',
    value={'detail': 'Authentication credentials were not provided.'},
    response_only=True,
    status_codes=['401'],
)

FORBIDDEN_EXAMPLE = OpenApiExample(
    'Forbidden',
    value={
        'detail': 'You do not have permission to perform this action.',
    },
    response_only=True,
    status_codes=['403'],
)

NOT_FOUND_EXAMPLE = OpenApiExample(
    'Not found',
    value={'detail': 'Not found.'},
    response_only=True,
    status_codes=['404'],
)

TOO_MANY_REQUESTS_EXAMPLE = OpenApiExample(
    'Too many requests',
    value={'detail': 'Request was throttled.'},
    response_only=True,
    status_codes=['429'],
)

# Field values
# Field formats: see "Field values" in src/openapi/reference.py

FIELD_VALUE_ERROR_EXAMPLE = OpenApiExample(
    'Invalid field value',
    description=(
        'A bad field value returns validation_error with '
        'details.api_name of the failing field.'
    ),
    value={
        'code': 'validation_error',
        'message': (
            'The date value must be an integer or a floating-point number.'
        ),
        'details': {
            'reason': (
                'The date value must be an integer or a '
                'floating-point number.'
            ),
            'api_name': 'due-date',
        },
    },
    response_only=True,
    status_codes=['400'],
)
