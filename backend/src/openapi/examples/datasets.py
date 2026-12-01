from drf_spectacular.utils import OpenApiExample

# Dataset create

DATASET_CREATE_EXAMPLE = OpenApiExample(
    'Create dataset',
    value={
        'name': 'Departments',
        'description': 'Company departments list',
        'items': [
            {'value': 'Engineering', 'order': 0},
            {'value': 'Marketing', 'order': 1},
        ],
    },
    request_only=True,
)
