import pytest

from src.processes.enums import (
    FieldRuleOperator,
    FieldRuleType,
    FieldRuleValueType,
    FieldType,
    OwnerRole,
    OwnerType,
    PerformerType,
)
from src.processes.models.templates.fields import (
    FieldTemplateRuleGroupAnd,
    FieldTemplateRuleGroupOr,
    FieldTemplateRuleSet,
)
from src.processes.messages.template import (
    MSG_PT_0079,
    MSG_PT_0080,
    MSG_PT_0081,
    MSG_PT_0083,
)
from src.processes.models.templates.template import Template
from src.processes.tests.fixtures import (
    create_test_account,
    create_test_group,
    create_test_owner,
)

pytestmark = pytest.mark.django_db


def test_create_task_field_rules__active_template_all_data__ok(api_client):

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    field_1_api_name = 'field-1'
    field_2_api_name = 'field-2'
    ruleset_api_name = 'field-ruleset-1'
    group_or_api_name = 'field-group-or-1'
    group_and_api_name = 'field-group-and-1'
    rule_name = 'Show when value is yes'
    rule_message = 'Show when value is yes'
    rule_order = 1
    rule_value = 'yes'
    request_rules = [
        {
            'api_name': ruleset_api_name,
            'name': rule_name,
            'type': FieldRuleType.SHOW,
            'message': rule_message,
            'order': rule_order,
            'groups_or': [
                {
                    'api_name': group_or_api_name,
                    'groups_and': [
                        {
                            'api_name': group_and_api_name,
                            'field': field_1_api_name,
                            'operator': FieldRuleOperator.EQUAL,
                            'value': rule_value,
                        },
                    ],
                },
            ],
        },
    ]
    api_client.token_authenticate(user)

    # act
    response = api_client.post(
        '/templates',
        data={
            'name': 'Template',
            'is_active': True,
            'owners': [
                {
                    'type': OwnerType.USER,
                    'source_id': user.id,
                    'role': OwnerRole.OWNER,
                },
            ],
            'kickoff': {},
            'tasks': [
                {
                    'number': 1,
                    'name': 'First step',
                    'raw_performers': [
                        {
                            'type': PerformerType.USER,
                            'source_id': user.id,
                        },
                    ],
                    'fields': [
                        {
                            'type': FieldType.NUMBER,
                            'name': 'Number field',
                            'order': 1,
                            'api_name': field_1_api_name,
                        },
                        {
                            'type': FieldType.STRING,
                            'name': 'String field',
                            'order': 2,
                            'api_name': field_2_api_name,
                            'rulesets': request_rules,
                        },
                    ],
                },
            ],
        },
    )

    # assert
    assert response.status_code == 200

    # FieldTemplate ordering is -order
    field_2_data = response.data['tasks'][0]['fields'][0]
    assert field_2_data['api_name'] == field_2_api_name
    assert len(field_2_data['rulesets']) == 1
    field_1_data = response.data['tasks'][0]['fields'][1]
    assert field_1_data['api_name'] == field_1_api_name
    assert field_1_data['rulesets'] == []

    ruleset_data = field_2_data['rulesets'][0]
    assert ruleset_data['api_name'] == ruleset_api_name
    assert ruleset_data['name'] == rule_name
    assert ruleset_data['type'] == FieldRuleType.SHOW
    assert ruleset_data['message'] == rule_message
    assert ruleset_data['order'] == rule_order
    assert len(ruleset_data['groups_or']) == 1

    group_or_data = ruleset_data['groups_or'][0]
    assert group_or_data['api_name'] == group_or_api_name
    assert len(group_or_data['groups_and']) == 1

    group_and_data = group_or_data['groups_and'][0]
    assert group_and_data['api_name'] == group_and_api_name
    assert group_and_data['field'] == field_1_api_name
    assert group_and_data['operator'] == FieldRuleOperator.EQUAL
    assert group_and_data['value'] == rule_value

    ruleset = FieldTemplateRuleSet.objects.get(api_name=ruleset_api_name)
    assert ruleset.name == rule_name
    assert ruleset.type == FieldRuleType.SHOW
    assert ruleset.message == rule_message
    assert ruleset.order == rule_order
    assert ruleset.field.api_name == field_2_api_name

    group_or = FieldTemplateRuleGroupOr.objects.get(
        api_name=group_or_api_name,
        ruleset=ruleset,
    )

    group_and = FieldTemplateRuleGroupAnd.objects.get(
        api_name=group_and_api_name,
        group_or=group_or,
    )
    assert group_and.field == field_1_api_name
    assert group_and.operator == FieldRuleOperator.EQUAL
    assert group_and.value == rule_value


def test_create_task_field_rules__missing_name__validation_error(api_client):

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    api_client.token_authenticate(user)

    # act
    response = api_client.post(
        '/templates',
        data={
            'name': 'Template',
            'is_active': True,
            'owners': [
                {
                    'type': OwnerType.USER,
                    'source_id': user.id,
                    'role': OwnerRole.OWNER,
                },
            ],
            'kickoff': {},
            'tasks': [
                {
                    'number': 1,
                    'name': 'First step',
                    'raw_performers': [
                        {
                            'type': PerformerType.USER,
                            'source_id': user.id,
                        },
                    ],
                    'fields': [
                        {
                            'type': FieldType.STRING,
                            'name': 'String field',
                            'order': 1,
                            'api_name': 'field-1',
                            'rulesets': [
                                {
                                    'type': FieldRuleType.SHOW,
                                    'groups_or': [],
                                },
                            ],
                        },
                    ],
                },
            ],
        },
    )

    # assert
    assert response.status_code == 400
    assert response.data['message'] == 'Name: this field is required.'


def test_create_task_field_rules__show_missing_field__validation_error(
    api_client,
):

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    api_client.token_authenticate(user)

    # act
    response = api_client.post(
        '/templates',
        data={
            'name': 'Template',
            'is_active': True,
            'owners': [
                {
                    'type': OwnerType.USER,
                    'source_id': user.id,
                    'role': OwnerRole.OWNER,
                },
            ],
            'kickoff': {},
            'tasks': [
                {
                    'number': 1,
                    'name': 'First step',
                    'raw_performers': [
                        {
                            'type': PerformerType.USER,
                            'source_id': user.id,
                        },
                    ],
                    'fields': [
                        {
                            'type': FieldType.STRING,
                            'name': 'String field',
                            'order': 1,
                            'api_name': 'field-1',
                            'rulesets': [
                                {
                                    'name': 'Show ruleset',
                                    'type': FieldRuleType.SHOW,
                                    'groups_or': [
                                        {
                                            'groups_and': [
                                                {
                                                    'operator': (
                                                        FieldRuleOperator.EQUAL
                                                    ),
                                                    'value': 'yes',
                                                },
                                            ],
                                        },
                                    ],
                                },
                            ],
                        },
                    ],
                },
            ],
        },
    )

    # assert
    assert response.status_code == 400
    assert response.data['message'] == MSG_PT_0079


def test_create_task_field_rules__show_field_null__validation_error(
    api_client,
):

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    api_client.token_authenticate(user)

    # act
    response = api_client.post(
        '/templates',
        data={
            'name': 'Template',
            'is_active': True,
            'owners': [
                {
                    'type': OwnerType.USER,
                    'source_id': user.id,
                    'role': OwnerRole.OWNER,
                },
            ],
            'kickoff': {},
            'tasks': [
                {
                    'number': 1,
                    'name': 'First step',
                    'raw_performers': [
                        {
                            'type': PerformerType.USER,
                            'source_id': user.id,
                        },
                    ],
                    'fields': [
                        {
                            'type': FieldType.STRING,
                            'name': 'String field',
                            'order': 1,
                            'api_name': 'field-1',
                            'rulesets': [
                                {
                                    'name': 'Show ruleset',
                                    'type': FieldRuleType.SHOW,
                                    'groups_or': [
                                        {
                                            'groups_and': [
                                                {
                                                    'field': None,
                                                    'operator': (
                                                        FieldRuleOperator.EQUAL
                                                    ),
                                                    'value': 'yes',
                                                },
                                            ],
                                        },
                                    ],
                                },
                            ],
                        },
                    ],
                },
            ],
        },
    )

    # assert
    assert response.status_code == 400
    assert response.data['message'] == MSG_PT_0079


@pytest.mark.parametrize(
    ('field_type', 'operator', 'value'),
    (
        (FieldType.STRING, FieldRuleOperator.EQUAL, 'yes'),
        (FieldType.TEXT, FieldRuleOperator.CONTAIN, 'text'),
        (FieldType.URL, FieldRuleOperator.NOT_EQUAL, 'http://example.com'),
        (FieldType.DATE, FieldRuleOperator.GREATER_THAN, '1577836800'),
        (FieldType.NUMBER, FieldRuleOperator.LESS_THAN, '10'),
        (FieldType.FILE, FieldRuleOperator.EXIST, None),
    ),
)
def test_create_task_field_rules__validator_by_field_type__ok(
    api_client,
    field_type,
    operator,
    value,
):

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    rule_message = 'Value is invalid'
    field_data = {
        'type': field_type,
        'name': 'Field',
        'order': 1,
        'rulesets': [
            {
                'name': 'Some name',
                'type': FieldRuleType.VALIDATOR,
                'message': rule_message,
                'order': 1,
                'groups_or': [
                    {
                        'groups_and': [
                            {
                                'operator': operator,
                                'value': value,
                                'field': None,
                            },
                        ],
                    },
                ],
            },
        ],
    }
    api_client.token_authenticate(user)

    # act
    response = api_client.post(
        '/templates',
        data={
            'name': 'Template',
            'is_active': True,
            'owners': [
                {
                    'type': OwnerType.USER,
                    'source_id': user.id,
                    'role': OwnerRole.OWNER,
                },
            ],
            'kickoff': {},
            'tasks': [
                {
                    'number': 1,
                    'name': 'First step',
                    'raw_performers': [
                        {
                            'type': PerformerType.USER,
                            'source_id': user.id,
                        },
                    ],
                    'fields': [field_data],
                },
            ],
        },
    )

    # assert
    assert response.status_code == 200
    field_response = response.data['tasks'][0]['fields'][0]
    ruleset_data = field_response['rulesets'][0]
    assert ruleset_data['type'] == FieldRuleType.VALIDATOR
    group_or_data = ruleset_data['groups_or'][0]
    group_and_data = group_or_data['groups_and'][0]
    assert group_and_data['field'] is None
    assert group_and_data['operator'] == operator
    assert group_and_data['value'] == value


def test_create_task_field_rules__date_invalid_value__validation_error(
    api_client,
):

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    api_client.token_authenticate(user)

    # act
    response = api_client.post(
        '/templates',
        data={
            'name': 'Template',
            'is_active': True,
            'owners': [
                {
                    'type': OwnerType.USER,
                    'source_id': user.id,
                    'role': OwnerRole.OWNER,
                },
            ],
            'kickoff': {},
            'tasks': [
                {
                    'number': 1,
                    'name': 'First step',
                    'raw_performers': [
                        {
                            'type': PerformerType.USER,
                            'source_id': user.id,
                        },
                    ],
                    'fields': [
                        {
                            'type': FieldType.DATE,
                            'name': 'Field',
                            'order': 1,
                            'rulesets': [
                                {
                                    'name': 'Some name',
                                    'type': FieldRuleType.VALIDATOR,
                                    'message': 'Date is invalid',
                                    'groups_or': [
                                        {
                                            'groups_and': [
                                                {
                                                    'operator': (
                                                        FieldRuleOperator
                                                        .GREATER_THAN
                                                    ),
                                                    'value': '2020-01-01',
                                                },
                                            ],
                                        },
                                    ],
                                },
                            ],
                        },
                    ],
                },
            ],
        },
    )

    # assert
    assert response.status_code == 400
    assert response.data['message'] == MSG_PT_0080


def test_create_task_field_rules__validator_user_field__ok(api_client):

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    operator = FieldRuleOperator.EQUAL
    value = '1'
    rule_message = 'Value is invalid'
    field_data = {
        'type': FieldType.USER,
        'name': 'Field',
        'order': 1,
        'is_required': True,
        'rulesets': [
            {
                'name': 'Some name',
                'type': FieldRuleType.VALIDATOR,
                'message': rule_message,
                'order': 1,
                'groups_or': [
                    {
                        'groups_and': [
                            {
                                'operator': operator,
                                'value': value,
                            },
                        ],
                    },
                ],
            },
        ],
    }
    api_client.token_authenticate(user)

    # act
    response = api_client.post(
        '/templates',
        data={
            'name': 'Template',
            'is_active': True,
            'owners': [
                {
                    'type': OwnerType.USER,
                    'source_id': user.id,
                    'role': OwnerRole.OWNER,
                },
            ],
            'kickoff': {},
            'tasks': [
                {
                    'number': 1,
                    'name': 'First step',
                    'raw_performers': [
                        {
                            'type': PerformerType.USER,
                            'source_id': user.id,
                        },
                    ],
                    'fields': [field_data],
                },
            ],
        },
    )

    # assert
    assert response.status_code == 200
    field_response = response.data['tasks'][0]['fields'][0]
    ruleset_data = field_response['rulesets'][0]
    assert ruleset_data['type'] == FieldRuleType.VALIDATOR
    group_or_data = ruleset_data['groups_or'][0]
    group_and_data = group_or_data['groups_and'][0]
    assert group_and_data['field'] is None
    assert group_and_data['operator'] == operator
    assert group_and_data['value'] == value


@pytest.mark.parametrize(
    ('field_type', 'operator', 'value'),
    (
        (FieldType.CHECKBOX, FieldRuleOperator.CONTAIN, 'First'),
        (FieldType.RADIO, FieldRuleOperator.EQUAL, 'First'),
        (FieldType.DROPDOWN, FieldRuleOperator.NOT_EQUAL, 'First'),
    ),
)
def test_create_task_field_rules__validator_types_with_selections__ok(
    api_client,
    field_type,
    operator,
    value,
):

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    rule_message = 'Value is invalid'
    field_data = {
        'type': field_type,
        'name': 'Field',
        'order': 1,
        'selections': [
            {'value': 'First'},
            {'value': 'Second'},
        ],
        'rulesets': [
            {
                'name': 'Some name',
                'type': FieldRuleType.VALIDATOR,
                'message': rule_message,
                'order': 1,
                'groups_or': [
                    {
                        'groups_and': [
                            {
                                'operator': operator,
                                'value': value,
                            },
                        ],
                    },
                ],
            },
        ],
    }
    api_client.token_authenticate(user)

    # act
    response = api_client.post(
        '/templates',
        data={
            'name': 'Template',
            'is_active': True,
            'owners': [
                {
                    'type': OwnerType.USER,
                    'source_id': user.id,
                    'role': OwnerRole.OWNER,
                },
            ],
            'kickoff': {},
            'tasks': [
                {
                    'number': 1,
                    'name': 'First step',
                    'raw_performers': [
                        {
                            'type': PerformerType.USER,
                            'source_id': user.id,
                        },
                    ],
                    'fields': [field_data],
                },
            ],
        },
    )

    # assert
    assert response.status_code == 200
    field_response = response.data['tasks'][0]['fields'][0]
    ruleset_data = field_response['rulesets'][0]
    assert ruleset_data['type'] == FieldRuleType.VALIDATOR
    group_or_data = ruleset_data['groups_or'][0]
    group_and_data = group_or_data['groups_and'][0]
    assert group_and_data['field'] is None
    assert group_and_data['operator'] == operator
    assert group_and_data['value'] == value


def test_create_task_field_rules__group_value_type__ok(api_client):

    """ User-field rule keeps group id and value_type. """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    group = create_test_group(account=account)
    source_api_name = 'user-field'
    target_api_name = 'target-field'
    group_id = str(group.id)
    api_client.token_authenticate(user)

    # act
    response = api_client.post(
        '/templates',
        data={
            'name': 'Template',
            'is_active': True,
            'owners': [
                {
                    'type': OwnerType.USER,
                    'source_id': user.id,
                    'role': OwnerRole.OWNER,
                },
            ],
            'kickoff': {},
            'tasks': [
                {
                    'number': 1,
                    'name': 'First step',
                    'raw_performers': [
                        {
                            'type': PerformerType.USER,
                            'source_id': user.id,
                        },
                    ],
                    'fields': [
                        {
                            'type': FieldType.USER,
                            'name': 'User field',
                            'order': 1,
                            'api_name': source_api_name,
                            'is_required': True,
                        },
                        {
                            'type': FieldType.STRING,
                            'name': 'Target field',
                            'order': 2,
                            'api_name': target_api_name,
                            'rulesets': [
                                {
                                    'name': 'Show when group matches',
                                    'type': FieldRuleType.SHOW,
                                    'order': 1,
                                    'groups_or': [
                                        {
                                            'groups_and': [
                                                {
                                                    'field': source_api_name,
                                                    'operator': (
                                                        FieldRuleOperator.EQUAL
                                                    ),
                                                    'value': group_id,
                                                    'value_type': (
                                                        FieldRuleValueType
                                                        .GROUP
                                                    ),
                                                },
                                            ],
                                        },
                                    ],
                                },
                            ],
                        },
                    ],
                },
            ],
        },
    )

    # assert
    assert response.status_code == 200
    fields = response.data['tasks'][0]['fields']
    field_data = next(
        item for item in fields
        if item['api_name'] == target_api_name
    )
    group_and_data = (
        field_data['rulesets'][0]['groups_or'][0]['groups_and'][0]
    )
    assert group_and_data['field'] == source_api_name
    assert group_and_data['operator'] == FieldRuleOperator.EQUAL
    assert group_and_data['value'] == group_id
    assert group_and_data['value_type'] == FieldRuleValueType.GROUP

    group_and = FieldTemplateRuleGroupAnd.objects.get(
        api_name=group_and_data['api_name'],
    )
    assert group_and.value == group_id
    assert group_and.value_type == FieldRuleValueType.GROUP


def test_create_kickoff_field_rules__group_value_type__ok(api_client):

    """ Kickoff user-field rule keeps group id and value_type. """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    group = create_test_group(account=account)
    source_api_name = 'user-field'
    target_api_name = 'target-field'
    group_id = str(group.id)
    api_client.token_authenticate(user)

    # act
    response = api_client.post(
        '/templates',
        data={
            'name': 'Template',
            'is_active': True,
            'owners': [
                {
                    'type': OwnerType.USER,
                    'source_id': user.id,
                    'role': OwnerRole.OWNER,
                },
            ],
            'kickoff': {
                'fields': [
                    {
                        'type': FieldType.USER,
                        'name': 'User field',
                        'order': 1,
                        'api_name': source_api_name,
                        'is_required': True,
                    },
                    {
                        'type': FieldType.STRING,
                        'name': 'Target field',
                        'order': 2,
                        'api_name': target_api_name,
                        'rulesets': [
                            {
                                'name': 'Show when group matches',
                                'type': FieldRuleType.SHOW,
                                'order': 1,
                                'groups_or': [
                                    {
                                        'groups_and': [
                                            {
                                                'field': source_api_name,
                                                'operator': (
                                                    FieldRuleOperator.EQUAL
                                                ),
                                                'value': group_id,
                                                'value_type': (
                                                    FieldRuleValueType.GROUP
                                                ),
                                            },
                                        ],
                                    },
                                ],
                            },
                        ],
                    },
                ],
            },
            'tasks': [
                {
                    'number': 1,
                    'name': 'First step',
                    'raw_performers': [
                        {
                            'type': PerformerType.USER,
                            'source_id': user.id,
                        },
                    ],
                },
            ],
        },
    )

    # assert
    assert response.status_code == 200
    fields = response.data['kickoff']['fields']
    field_data = next(
        item for item in fields
        if item['api_name'] == target_api_name
    )
    group_and_data = (
        field_data['rulesets'][0]['groups_or'][0]['groups_and'][0]
    )
    assert group_and_data['field'] == source_api_name
    assert group_and_data['operator'] == FieldRuleOperator.EQUAL
    assert group_and_data['value'] == group_id
    assert group_and_data['value_type'] == FieldRuleValueType.GROUP

    group_and = FieldTemplateRuleGroupAnd.objects.get(
        api_name=group_and_data['api_name'],
    )
    assert group_and.value == group_id
    assert group_and.value_type == FieldRuleValueType.GROUP


def test_create__date_show_rule_cross_field__ok(api_client):

    """ Show rule from a Date field to another field accepts
        a non-timestamp value because validation applies only
        to self-referencing rules. """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    api_client.token_authenticate(user)

    # act
    response = api_client.post(
        '/templates',
        data={
            'name': 'Template',
            'is_active': True,
            'owners': [
                {
                    'type': OwnerType.USER,
                    'source_id': user.id,
                    'role': OwnerRole.OWNER,
                },
            ],
            'kickoff': {},
            'tasks': [
                {
                    'number': 1,
                    'name': 'First step',
                    'raw_performers': [
                        {
                            'type': PerformerType.USER,
                            'source_id': user.id,
                        },
                    ],
                    'fields': [
                        {
                            'type': FieldType.DATE,
                            'name': 'Date field',
                            'order': 1,
                            'api_name': 'date-field',
                        },
                        {
                            'type': FieldType.STRING,
                            'name': 'Target field',
                            'order': 2,
                            'api_name': 'target-field',
                            'rulesets': [
                                {
                                    'name': 'Show from date',
                                    'type': FieldRuleType.SHOW,
                                    'order': 1,
                                    'groups_or': [
                                        {
                                            'groups_and': [
                                                {
                                                    'field': 'date-field',
                                                    'operator': (
                                                        FieldRuleOperator
                                                        .GREATER_THAN
                                                    ),
                                                    'value': '1577836800',
                                                },
                                            ],
                                        },
                                    ],
                                },
                            ],
                        },
                    ],
                },
            ],
        },
    )

    # assert
    assert response.status_code == 200
    fields = response.data['tasks'][0]['fields']
    target = next(
        f for f in fields if f['api_name'] == 'target-field'
    )
    group_and = (
        target['rulesets'][0]['groups_or'][0]['groups_and'][0]
    )
    assert group_and['field'] == 'date-field'
    assert group_and['value'] == '1577836800'


@pytest.mark.parametrize(
    ('source_api_name', 'message'),
    (
        ('field-a', MSG_PT_0083),
        ('nonexistent-field', MSG_PT_0081(field='nonexistent-field')),
    ),
)
def test_create__show_invalid_source_field__validation_error(
    source_api_name,
    message,
    api_client,
):

    """
    Show rule referencing its own or a nonexistent field returns 400,
    nothing is saved
    """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    api_client.token_authenticate(user)

    # act
    response = api_client.post(
        '/templates',
        data={
            'name': 'Template',
            'is_active': True,
            'owners': [
                {
                    'type': OwnerType.USER,
                    'source_id': user.id,
                    'role': OwnerRole.OWNER,
                },
            ],
            'kickoff': {},
            'tasks': [
                {
                    'number': 1,
                    'name': 'First step',
                    'raw_performers': [
                        {
                            'type': PerformerType.USER,
                            'source_id': user.id,
                        },
                    ],
                    'fields': [
                        {
                            'type': FieldType.STRING,
                            'name': 'Field A',
                            'order': 1,
                            'api_name': 'field-a',
                            'rulesets': [
                                {
                                    'name': 'Show rule',
                                    'type': FieldRuleType.SHOW,
                                    'order': 1,
                                    'groups_or': [
                                        {
                                            'groups_and': [
                                                {
                                                    'field': source_api_name,
                                                    'operator': (
                                                        FieldRuleOperator
                                                        .EQUAL
                                                    ),
                                                    'value': 'yes',
                                                },
                                            ],
                                        },
                                    ],
                                },
                            ],
                        },
                    ],
                },
            ],
        },
    )

    # assert
    assert response.status_code == 400
    assert response.data['message'] == message
    assert not Template.objects.filter(account=account).exists()


def test_create__same_field_duplicate_ruleset_api_name__validation_error(
    api_client,
):

    """ Duplicate api_name in rulesets of one field returns 400 """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    ruleset_data = {
        'api_name': 'dup-ruleset',
        'name': 'Rule',
        'type': FieldRuleType.VALIDATOR,
        'message': 'Value is invalid',
        'groups_or': [],
    }
    api_client.token_authenticate(user)

    # act
    response = api_client.post(
        '/templates',
        data={
            'name': 'Template',
            'is_active': True,
            'owners': [
                {
                    'type': OwnerType.USER,
                    'source_id': user.id,
                    'role': OwnerRole.OWNER,
                },
            ],
            'kickoff': {},
            'tasks': [
                {
                    'number': 1,
                    'name': 'First step',
                    'raw_performers': [
                        {
                            'type': PerformerType.USER,
                            'source_id': user.id,
                        },
                    ],
                    'fields': [
                        {
                            'type': FieldType.STRING,
                            'name': 'Field A',
                            'order': 1,
                            'api_name': 'field-a',
                            'rulesets': [ruleset_data, ruleset_data],
                        },
                    ],
                },
            ],
        },
    )

    # assert
    assert response.status_code == 400
    assert 'dup-ruleset' in str(response.data['message'])
    assert not Template.objects.filter(account=account).exists()


def test_create__show_on_date_from_string__ok(api_client):

    """
    Show rule ON a Date field FROM a String field with a non-timestamp
    value must not trigger timestamp validation.
    """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    api_client.token_authenticate(user)

    # act
    response = api_client.post(
        '/templates',
        data={
            'name': 'Template',
            'is_active': True,
            'owners': [
                {
                    'type': OwnerType.USER,
                    'source_id': user.id,
                    'role': OwnerRole.OWNER,
                },
            ],
            'kickoff': {},
            'tasks': [
                {
                    'number': 1,
                    'name': 'First step',
                    'raw_performers': [
                        {
                            'type': PerformerType.USER,
                            'source_id': user.id,
                        },
                    ],
                    'fields': [
                        {
                            'type': FieldType.STRING,
                            'name': 'Status',
                            'order': 1,
                            'api_name': 'status-field',
                        },
                        {
                            'type': FieldType.DATE,
                            'name': 'Deadline',
                            'order': 2,
                            'api_name': 'deadline-field',
                            'rulesets': [
                                {
                                    'name': 'Show deadline',
                                    'type': FieldRuleType.SHOW,
                                    'order': 1,
                                    'groups_or': [
                                        {
                                            'groups_and': [
                                                {
                                                    'field': 'status-field',
                                                    'operator': (
                                                        FieldRuleOperator
                                                        .EQUAL
                                                    ),
                                                    'value': 'Да',
                                                },
                                            ],
                                        },
                                    ],
                                },
                            ],
                        },
                    ],
                },
            ],
        },
    )

    # assert
    assert response.status_code == 200
    fields = response.data['tasks'][0]['fields']
    deadline = next(
        f for f in fields if f['api_name'] == 'deadline-field'
    )
    group_and = (
        deadline['rulesets'][0]['groups_or'][0]['groups_and'][0]
    )
    assert group_and['field'] == 'status-field'
    assert group_and['value'] == 'Да'
