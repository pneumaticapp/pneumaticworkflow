import pytest

from src.authentication.enums import AuthTokenType
from src.processes.enums import (
    FieldRuleOperator,
    FieldRuleType,
    FieldSetLayout,
    FieldSetRuleOperator,
    FieldType,
    LabelPosition,
)
from src.processes.messages import fieldset as fs_messages
from src.processes.models.templates.fields import (
    FieldTemplate,
    FieldTemplateSelection,
)
from src.processes.models.templates.fieldset import (
    FieldsetTemplate,
    FieldSetTemplateRuleSet,
    FieldSetTemplateRuleGroupOr,
    FieldSetTemplateRuleGroupAnd,
)
from src.processes.services.exceptions import (
    FieldsetTemplateInUseException,
    FieldsetTemplateInUseException2,
    FieldsetTemplateRuleSumMaxFieldsNotNumber,
    FieldsetTemplateServiceException,
    FieldsetTemplateSharedIdMissing,
    FieldsetTemplateTemplateIdMissing,
)
from src.processes.services.fieldsets.fieldset import FieldSetTemplateService
from src.processes.services.templates.field_template import (
    FieldTemplateService,
)
from src.processes.tests.fixtures import (
    create_test_account,
    create_test_fieldset_template,
    create_test_owner,
    create_test_shared_fieldset,
    create_test_template,
)

pytestmark = pytest.mark.django_db


def test__create_instance__default_params__ok():

    """
    Call with default parameters
    """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    template = create_test_template(user=user, tasks_count=1)
    shared_fieldset = FieldsetTemplate.objects.create(
        account=account,
        name='Shared FS',
        is_shared=True,
    )
    service = FieldSetTemplateService(
        user=user,
        is_superuser=False,
        auth_type=AuthTokenType.USER,
    )
    name = 'Test fieldset'

    # act
    fieldset = service._create_instance(
        name=name,
        template_id=template.id,
        is_shared=False,
        shared_fieldset_id=shared_fieldset.id,
    )

    # assert
    assert service.instance == fieldset
    assert fieldset.name == name
    assert fieldset.api_name
    assert fieldset.template_id == template.id
    assert fieldset.shared_fieldset_id == shared_fieldset.id
    assert fieldset.account_id == account.id
    assert fieldset.title == name
    assert fieldset.description == ''
    assert fieldset.label_position == LabelPosition.TOP
    assert fieldset.layout == FieldSetLayout.VERTICAL


def test__create_instance__all_params__ok():

    """
    Call with all parameters
    """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    template = create_test_template(user=user, tasks_count=1)
    shared_fieldset = FieldsetTemplate.objects.create(
        account=account,
        name='Shared FS',
        is_shared=True,
    )
    service = FieldSetTemplateService(
        user=user,
        is_superuser=False,
        auth_type=AuthTokenType.USER,
    )
    name = 'Test fieldset'
    description = 'Test description'
    label_position = LabelPosition.LEFT
    layout = FieldSetLayout.HORIZONTAL
    api_name = 'fs-1'

    # act
    fieldset = service._create_instance(
        name=name,
        template_id=template.id,
        is_shared=False,
        shared_fieldset_id=shared_fieldset.id,
        description=description,
        label_position=label_position,
        layout=layout,
        api_name=api_name,
    )

    # assert
    assert fieldset.name == name
    assert fieldset.template_id == template.id
    assert fieldset.shared_fieldset_id == shared_fieldset.id
    assert fieldset.description == description
    assert fieldset.label_position == label_position
    assert fieldset.layout == layout
    assert fieldset.api_name == api_name


def test__create_instance__shared_fieldset__ok():

    """
    Call with default parameters
    """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    service = FieldSetTemplateService(
        user=user,
        is_superuser=False,
        auth_type=AuthTokenType.USER,
    )
    name = 'Test fieldset'
    title = 'User friendly title'
    description = 'User friendly description'

    # act
    fieldset = service._create_instance(
        name=name,
        title=title,
        description=description,
        is_shared=True,
    )

    # assert
    assert service.instance is not None
    assert fieldset.name == name
    assert fieldset.is_shared is True
    assert fieldset.template_id is None
    assert fieldset.title == title
    assert fieldset.description == description
    assert fieldset.kickoff_id is None
    assert fieldset.task_id is None
    assert fieldset.shared_fieldset_id is None
    assert fieldset.api_name
    assert fieldset.account_id == account.id
    assert fieldset.label_position == LabelPosition.TOP
    assert fieldset.layout == FieldSetLayout.VERTICAL


def test__create_instance__is_shared_api_name_provided__ok():

    """
    is_shared=True, api_name provided
    """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    service = FieldSetTemplateService(
        user=user,
        is_superuser=False,
        auth_type=AuthTokenType.USER,
    )
    name = 'Shared fieldset'
    api_name = 'fs-custom-1'

    # act
    fieldset = service._create_instance(
        name=name,
        is_shared=True,
        api_name=api_name,
    )

    # assert
    assert fieldset.api_name == api_name
    assert fieldset.is_shared is True
    assert fieldset.template_id is None


def test__create_instance__not_shared_no_template_id__raise_exception():

    """
    is_shared=False, template_id missing
    """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    shared_fieldset = FieldsetTemplate.objects.create(
        account=account,
        name='Shared FS',
        is_shared=True,
    )
    service = FieldSetTemplateService(
        user=user,
        is_superuser=False,
        auth_type=AuthTokenType.USER,
    )

    # act
    with pytest.raises(FieldsetTemplateTemplateIdMissing) as ex:
        service._create_instance(
            name='Fieldset',
            is_shared=False,
            shared_fieldset_id=shared_fieldset.id,
        )

    # assert
    assert ex.value.message == fs_messages.MSG_FS_0011


def test__create_instance__not_shared_no_shared_fieldset_id__raise_exception():

    """
    is_shared=False, shared_fieldset_id missing
    """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    template = create_test_template(user=user, tasks_count=1)
    service = FieldSetTemplateService(
        user=user,
        is_superuser=False,
        auth_type=AuthTokenType.USER,
    )

    # act
    with pytest.raises(FieldsetTemplateSharedIdMissing) as ex:
        service._create_instance(
            name='Fieldset',
            is_shared=False,
            template_id=template.id,
        )

    # assert
    assert ex.value.message == fs_messages.MSG_FS_0010


def test__create_fields__with_data__ok(mocker):

    """
    Call with fields data
    """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    template = create_test_template(user=user, tasks_count=1)
    fieldset = FieldsetTemplate.objects.create(
        template=template,
        account=account,
        name='Fieldset',
    )
    service = FieldSetTemplateService(
        user=user,
        is_superuser=False,
        auth_type=AuthTokenType.USER,
        instance=fieldset,
    )
    fields_data = [
        {'name': 'Field 1', 'type': 'string', 'order': 1},
        {'name': 'Field 2', 'type': 'number', 'order': 2},
    ]

    # mock
    field_template_service_init_mock = mocker.patch.object(
        FieldTemplateService,
        attribute='__init__',
        return_value=None,
    )
    field_template_service_create_mock = mocker.patch(
        'src.processes.services.templates.field_template.'
        'FieldTemplateService.create',
    )

    # act
    service._create_fields(fields_data=fields_data)

    # assert
    assert field_template_service_init_mock.call_count == 2
    assert field_template_service_create_mock.call_count == 2
    field_template_service_create_mock.assert_has_calls(
        [
            mocker.call(
                fieldset_id=fieldset.id,
                template_id=template.id,
                name='Field 1',
                type='string',
                order=1,
            ),
            mocker.call(
                fieldset_id=fieldset.id,
                template_id=template.id,
                name='Field 2',
                type='number',
                order=2,
            ),
        ],
        any_order=True,
    )


def test_create_rules__with_data__ok():

    """
    Call with rulesets data
    """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    template = create_test_template(user=user, tasks_count=1)
    fieldset = FieldsetTemplate.objects.create(
        template=template,
        account=account,
        name='Fieldset',
    )
    field = FieldTemplate.objects.create(
        account=account,
        template=template,
        fieldset=fieldset,
        name='Amount',
        type=FieldType.NUMBER,
        order=1,
    )
    service = FieldSetTemplateService(
        user=user,
        is_superuser=False,
        auth_type=AuthTokenType.USER,
        instance=fieldset,
    )
    rulesets_data = [
        {
            'fields': [field.api_name],
            'groups_or': [
                {
                    'groups_and': [
                        {
                            'operator': FieldSetRuleOperator.SUM_EQUAL,
                            'value': '100',
                        },
                    ],
                },
            ],
        },
    ]

    # act
    service.create_rulesets(rulesets_data=rulesets_data)

    # assert
    assert fieldset.rulesets.count() == 1
    ruleset = fieldset.rulesets.first()
    group_and = ruleset.groups_or.first().groups_and.first()
    assert group_and.operator == FieldSetRuleOperator.SUM_EQUAL
    assert group_and.value == '100'


def test_create_rulesets__duplicate_api_name__raises():

    """
    Two rulesets with the same api_name in create_rulesets must raise.
    """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    template = create_test_template(user=user, tasks_count=1)
    fieldset = FieldsetTemplate.objects.create(
        template=template,
        account=account,
        name='Fieldset',
    )
    field = FieldTemplate.objects.create(
        account=account,
        template=template,
        fieldset=fieldset,
        name='Amount',
        type=FieldType.NUMBER,
        order=1,
    )
    service = FieldSetTemplateService(
        user=user,
        is_superuser=False,
        auth_type=AuthTokenType.USER,
        instance=fieldset,
    )
    rulesets_data = [
        {
            'api_name': 'ruleset-dup',
            'fields': [field.api_name],
            'groups_or': [
                {
                    'groups_and': [
                        {
                            'operator': FieldSetRuleOperator.SUM_EQUAL,
                            'value': '100',
                        },
                    ],
                },
            ],
        },
        {
            'api_name': 'ruleset-dup',
            'fields': [field.api_name],
            'groups_or': [
                {
                    'groups_and': [
                        {
                            'operator': FieldSetRuleOperator.SUM_EQUAL,
                            'value': '200',
                        },
                    ],
                },
            ],
        },
    ]

    # act & assert
    with pytest.raises(FieldsetTemplateServiceException) as ex:
        service.create_rulesets(rulesets_data=rulesets_data)

    assert ex.value.message == fs_messages.MSG_FS_0023(api_name='ruleset-dup')


def test_update_rulesets__duplicate_api_name__raises():

    """
    Two rulesets with the same api_name in update_rulesets must raise.
    """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    template = create_test_template(user=user, tasks_count=1)
    fieldset = FieldsetTemplate.objects.create(
        template=template,
        account=account,
        name='Fieldset',
    )
    field = FieldTemplate.objects.create(
        account=account,
        template=template,
        fieldset=fieldset,
        name='Amount',
        type=FieldType.NUMBER,
        order=1,
    )
    service = FieldSetTemplateService(
        user=user,
        is_superuser=False,
        auth_type=AuthTokenType.USER,
        instance=fieldset,
    )
    rulesets_data = [
        {
            'api_name': 'ruleset-dup',
            'fields': [field.api_name],
            'groups_or': [
                {
                    'groups_and': [
                        {
                            'operator': FieldSetRuleOperator.SUM_EQUAL,
                            'value': '100',
                        },
                    ],
                },
            ],
        },
        {
            'api_name': 'ruleset-dup',
            'fields': [field.api_name],
            'groups_or': [
                {
                    'groups_and': [
                        {
                            'operator': FieldSetRuleOperator.SUM_EQUAL,
                            'value': '200',
                        },
                    ],
                },
            ],
        },
    ]

    # act & assert
    with pytest.raises(FieldsetTemplateServiceException) as ex:
        service.update_rulesets(rulesets_data=rulesets_data)

    assert ex.value.message == fs_messages.MSG_FS_0023(api_name='ruleset-dup')


def test__create_related__default_params__ok(mocker):

    """
    Call with default parameters (no rules, no fields)
    """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    service = FieldSetTemplateService(
        user=user,
        is_superuser=False,
        auth_type=AuthTokenType.USER,
    )

    # mock
    create_rules_mock = mocker.patch(
        'src.processes.services.fieldsets.fieldset.'
        'FieldSetTemplateService.create_rulesets',
    )
    create_fields_mock = mocker.patch(
        'src.processes.services.fieldsets.fieldset.'
        'FieldSetTemplateService._create_fields',
    )

    # act
    service._create_related()

    # assert
    create_rules_mock.assert_not_called()
    create_fields_mock.assert_not_called()


def test__create_related__rulesets_provided__ok(mocker):

    """
    Rulesets provided
    """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    service = FieldSetTemplateService(
        user=user,
        is_superuser=False,
        auth_type=AuthTokenType.USER,
    )
    rulesets = [
        {
            'groups_or': [
                {
                    'groups_and': [
                        {
                            'operator': FieldSetRuleOperator.SUM_EQUAL,
                            'value': '100',
                        },
                    ],
                },
            ],
        },
    ]

    # mock
    create_rules_mock = mocker.patch(
        'src.processes.services.fieldsets.fieldset.'
        'FieldSetTemplateService.create_rulesets',
    )
    create_fields_mock = mocker.patch(
        'src.processes.services.fieldsets.fieldset.'
        'FieldSetTemplateService._create_fields',
    )

    # act
    service._create_related(rulesets=rulesets)

    # assert
    create_rules_mock.assert_called_once_with(rulesets_data=rulesets)
    create_fields_mock.assert_not_called()


def test__create_related__fields_provided__ok(mocker):

    """
    Fields provided
    """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    service = FieldSetTemplateService(
        user=user,
        is_superuser=False,
        auth_type=AuthTokenType.USER,
    )
    fields = [{'name': 'Field 1', 'type': 'string', 'order': 1}]

    # mock
    create_rules_mock = mocker.patch(
        'src.processes.services.fieldsets.fieldset.'
        'FieldSetTemplateService.create_rulesets',
    )
    create_fields_mock = mocker.patch(
        'src.processes.services.fieldsets.fieldset.'
        'FieldSetTemplateService._create_fields',
    )

    # act
    service._create_related(fields=fields)

    # assert
    create_rules_mock.assert_not_called()
    create_fields_mock.assert_called_once_with(fields_data=fields)


def test__create_related__both_provided__ok(mocker):

    """
    Both rulesets and fields provided
    """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    service = FieldSetTemplateService(
        user=user,
        is_superuser=False,
        auth_type=AuthTokenType.USER,
    )
    rulesets = [
        {
            'groups_or': [
                {
                    'groups_and': [
                        {
                            'operator': FieldSetRuleOperator.SUM_EQUAL,
                            'value': '100',
                        },
                    ],
                },
            ],
        },
    ]
    fields = [{'name': 'Field 1', 'type': 'string', 'order': 1}]

    # mock
    create_rules_mock = mocker.patch(
        'src.processes.services.fieldsets.fieldset.'
        'FieldSetTemplateService.create_rulesets',
    )
    create_fields_mock = mocker.patch(
        'src.processes.services.fieldsets.fieldset.'
        'FieldSetTemplateService._create_fields',
    )

    # act
    service._create_related(rulesets=rulesets, fields=fields)

    # assert
    create_rules_mock.assert_called_once_with(rulesets_data=rulesets)
    create_fields_mock.assert_called_once_with(fields_data=fields)


def test__validate_rulesets__invalid_sum_rule__raises():
    account = create_test_account()
    user = create_test_owner(account=account)
    template = create_test_template(user=user, tasks_count=1)
    fieldset = FieldsetTemplate.objects.create(
        template=template,
        account=account,
        name='Fieldset',
    )
    field = FieldTemplate.objects.create(
        account=account,
        template=template,
        fieldset=fieldset,
        name='Field',
        type=FieldType.TEXT,
        order=1,
    )
    ruleset = FieldSetTemplateRuleSet.objects.create(
        fieldset=fieldset,
        account=account,
        template=template,
    )
    ruleset.fields.add(field)
    group_or = FieldSetTemplateRuleGroupOr.objects.create(
        ruleset=ruleset,
        account=account,
        template=template,
    )
    FieldSetTemplateRuleGroupAnd.objects.create(
        group_or=group_or,
        account=account,
        template=template,
        operator=FieldSetRuleOperator.SUM_EQUAL,
        value='10',
    )
    service = FieldSetTemplateService(user=user, instance=fieldset)

    with pytest.raises(FieldsetTemplateRuleSumMaxFieldsNotNumber):
        service._validate_rulesets()


def test_partial_update__field_type_changed_to_text_with_sum_rule__raises():
    account = create_test_account()
    user = create_test_owner(account=account)
    template = create_test_template(user=user, tasks_count=1)
    fieldset = FieldsetTemplate.objects.create(
        template=template,
        account=account,
        name='Fieldset',
    )
    field = FieldTemplate.objects.create(
        account=account,
        template=template,
        fieldset=fieldset,
        name='Field',
        type=FieldType.NUMBER,
        order=1,
        api_name='field-1',
    )
    ruleset = FieldSetTemplateRuleSet.objects.create(
        fieldset=fieldset,
        account=account,
        template=template,
        api_name='ruleset-1',
    )
    ruleset.fields.add(field)
    group_or = FieldSetTemplateRuleGroupOr.objects.create(
        ruleset=ruleset,
        account=account,
        template=template,
        api_name='or-1',
    )
    FieldSetTemplateRuleGroupAnd.objects.create(
        group_or=group_or,
        account=account,
        template=template,
        operator=FieldSetRuleOperator.SUM_EQUAL,
        value='10',
        api_name='and-1',
    )
    service = FieldSetTemplateService(user=user, instance=fieldset)

    with pytest.raises(FieldsetTemplateRuleSumMaxFieldsNotNumber):
        service.partial_update(
            fields=[
                {
                    'api_name': 'field-1',
                    'name': 'Field',
                    'type': FieldType.TEXT,
                },
            ],
        )


def test__update_fields__existing_field_with_rulesets__ok():

    """
    Nested field rulesets must not be assigned to FieldTemplate.rulesets
    """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    template = create_test_template(user=user, tasks_count=1)
    fieldset = FieldsetTemplate.objects.create(
        template=template,
        account=account,
        name='Fieldset',
    )
    field = FieldTemplate.objects.create(
        account=account,
        fieldset=fieldset,
        name='Checkbox Field',
        type=FieldType.CHECKBOX,
        order=0,
        api_name='field-cec847',
    )
    service = FieldSetTemplateService(
        user=user,
        is_superuser=False,
        auth_type=AuthTokenType.USER,
        instance=fieldset,
    )
    fields_data = [
        {
            'name': 'Checkbox Field',
            'description': '',
            'type': FieldType.CHECKBOX,
            'is_required': False,
            'is_hidden': False,
            'api_name': field.api_name,
            'selections': [
                {'value': 'New option 1', 'api_name': 'selection-60cac2'},
            ],
            'default': '',
            'dataset': None,
            'order': 0,
            'rulesets': [],
        },
    ]

    # act
    service._update_fields(fields_data=fields_data)

    # assert
    field.refresh_from_db()
    assert field.name == 'Checkbox Field'
    assert field.type == FieldType.CHECKBOX
    assert field.selections.count() == 1
    assert field.selections.first().value == 'New option 1'
    assert field.rulesets.count() == 0


def test__update_fields__existing_field__ok(mocker):

    """
    Update existing field
    """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    template = create_test_template(user=user, tasks_count=1)
    fieldset = FieldsetTemplate.objects.create(
        template=template,
        account=account,
        name='Fieldset',
    )
    field_1 = FieldTemplate.objects.create(
        account=account,
        fieldset=fieldset,
        name='Field 1',
        type='string',
        order=1,
    )
    service = FieldSetTemplateService(
        user=user,
        is_superuser=False,
        auth_type=AuthTokenType.USER,
        instance=fieldset,
    )
    fields_data = [{'api_name': field_1.api_name, 'name': 'Updated Field 1'}]

    # mock
    field_template_service_init_mock = mocker.patch.object(
        FieldTemplateService,
        attribute='__init__',
        return_value=None,
    )
    field_template_service_partial_update_mock = mocker.patch(
        'src.processes.services.templates.field_template.'
        'FieldTemplateService.partial_update',
    )
    field_template_service_create_mock = mocker.patch(
        'src.processes.services.templates.field_template.'
        'FieldTemplateService.create',
    )

    # act
    service._update_fields(fields_data=fields_data)

    # assert
    field_template_service_init_mock.assert_called_once_with(
        user=user,
        is_superuser=False,
        auth_type=AuthTokenType.USER,
        instance=field_1,
    )
    field_template_service_partial_update_mock.assert_called_once_with(
        name='Updated Field 1',
        api_name=field_1.api_name,
        force_save=True,
    )
    field_template_service_create_mock.assert_not_called()


def test__update_fields__new_field__ok(mocker):

    """
    Create new field
    """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    template = create_test_template(user=user, tasks_count=1)

    fieldset = create_test_fieldset_template(
        account=account,
        template=template,
        kickoff=template.kickoff_instance,
    )
    service = FieldSetTemplateService(
        user=user,
        is_superuser=False,
        auth_type=AuthTokenType.USER,
        instance=fieldset,
    )
    fields_data = [
        {
            'name': 'New Field',
            'type': 'number', 'order': 1,
            'api_name': 'field-api-name',
        },
    ]

    # mock
    create_return = mocker.Mock()
    create_return.api_name = 'field_api_name'
    field_template_service_init_mock = mocker.patch.object(
        FieldTemplateService,
        attribute='__init__',
        return_value=None,
    )
    field_template_service_create_mock = mocker.patch(
        'src.processes.services.templates.field_template.'
        'FieldTemplateService.create',
        return_value=create_return,
    )
    field_template_service_partial_update_mock = mocker.patch(
        'src.processes.services.templates.field_template.'
        'FieldTemplateService.partial_update',
    )

    # act
    service._update_fields(fields_data=fields_data)

    # assert
    field_template_service_init_mock.assert_called_once_with(
        user=user,
        is_superuser=False,
        auth_type=AuthTokenType.USER,
    )
    field_template_service_create_mock.assert_called_once_with(
        fieldset_id=fieldset.id,
        template_id=template.id,
        api_name='field-api-name',
        name='New Field',
        type='number',
        order=1,
    )
    field_template_service_partial_update_mock.assert_not_called()


def test__update_fields__orphan_fields__deleted(mocker):

    """
    Orphan fields deleted
    """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    template = create_test_template(user=user, tasks_count=1)
    fieldset = FieldsetTemplate.objects.create(
        template=template,
        account=account,
        name='Fieldset',
    )
    field_1 = FieldTemplate.objects.create(
        account=account,
        fieldset=fieldset,
        name='Field 1',
        type='string',
        order=1,
    )
    field_2 = FieldTemplate.objects.create(
        account=account,
        fieldset=fieldset,
        name='Field 2',
        type='string',
        order=2,
    )
    service = FieldSetTemplateService(
        user=user,
        is_superuser=False,
        auth_type=AuthTokenType.USER,
        instance=fieldset,
    )
    fields_data = [{'api_name': field_1.api_name, 'name': 'Updated Field 1'}]

    # mock
    field_template_service_init_mock = mocker.patch.object(
        FieldTemplateService,
        attribute='__init__',
        return_value=None,
    )
    field_template_service_update_mock = mocker.patch(
        'src.processes.services.templates.field_template.'
        'FieldTemplateService.partial_update',
    )

    # act
    service._update_fields(fields_data=fields_data)

    # assert
    field_template_service_init_mock.assert_called_once()
    field_template_service_update_mock.assert_called_once()
    assert not FieldTemplate.objects.filter(
        id=field_2.id,
    ).exists()
    assert FieldTemplate.objects.filter(id=field_1.id).exists()


def test_update_rules__existing_rule__ok(mocker):

    """
    Update existing ruleset
    """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    template = create_test_template(user=user, tasks_count=1)
    fieldset = FieldsetTemplate.objects.create(
        template=template,
        account=account,
        name='Fieldset',
    )
    ruleset = FieldSetTemplateRuleSet.objects.create(
        account=account,
        fieldset=fieldset,
        api_name='ruleset-1',
    )
    group_or = FieldSetTemplateRuleGroupOr.objects.create(
        ruleset=ruleset,
        account=account,
        api_name='group-or-1',
    )
    group_and = FieldSetTemplateRuleGroupAnd.objects.create(
        group_or=group_or,
        account=account,
        api_name='group-and-1',
        operator=FieldSetRuleOperator.SUM_EQUAL,
        value='100',
    )
    service = FieldSetTemplateService(
        user=user,
        is_superuser=False,
        auth_type=AuthTokenType.USER,
        instance=fieldset,
    )

    partial_update_mock = mocker.patch(
        'src.processes.services.fieldsets.fieldset.'
        'FieldsetTemplateRuleSetService.partial_update',
    )
    create_ruleset_mock = mocker.patch(
        'src.processes.services.fieldsets.fieldset.'
        'FieldSetTemplateService.create_ruleset',
    )
    ruleset_data = {
        'api_name': ruleset.api_name,
        'groups_or': [
            {
                'api_name': group_or.api_name,
                'groups_and': [
                    {
                        'api_name': group_and.api_name,
                        'operator': FieldSetRuleOperator.SUM_EQUAL,
                        'value': '200',
                    },
                ],
            },
        ],
    }

    # act
    service.update_rulesets(rulesets_data=[ruleset_data])

    # assert
    partial_update_mock.assert_called_once_with(**ruleset_data)
    create_ruleset_mock.assert_not_called()


def test_update_rules__existing_rule_empty_fields__stripped(
    mocker,
):

    """Regression: empty fields from serializer default=list
    must not be passed to partial_update for existing rulesets."""

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    template = create_test_template(user=user, tasks_count=1)
    fieldset = FieldsetTemplate.objects.create(
        template=template,
        account=account,
        name='Fieldset',
    )
    ruleset = FieldSetTemplateRuleSet.objects.create(
        account=account,
        fieldset=fieldset,
        api_name='ruleset-1',
    )
    service = FieldSetTemplateService(
        user=user,
        is_superuser=False,
        auth_type=AuthTokenType.USER,
        instance=fieldset,
    )
    partial_update_mock = mocker.patch(
        'src.processes.services.fieldsets.fieldset.'
        'FieldsetTemplateRuleSetService.partial_update',
    )
    ruleset_data = {
        'api_name': ruleset.api_name,
        'fields': [],
        'groups_or': [],
    }

    # act
    service.update_rulesets(rulesets_data=[ruleset_data])

    # assert — 'fields' must be stripped from the call
    partial_update_mock.assert_called_once_with(
        api_name=ruleset.api_name,
        groups_or=[],
    )


def test_update_rules__existing_rule_nonempty_fields__passed(
    mocker,
):

    """Non-empty fields must be forwarded to partial_update."""

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    template = create_test_template(user=user, tasks_count=1)
    fieldset = FieldsetTemplate.objects.create(
        template=template,
        account=account,
        name='Fieldset',
    )
    ruleset = FieldSetTemplateRuleSet.objects.create(
        account=account,
        fieldset=fieldset,
        api_name='ruleset-1',
    )
    service = FieldSetTemplateService(
        user=user,
        is_superuser=False,
        auth_type=AuthTokenType.USER,
        instance=fieldset,
    )
    partial_update_mock = mocker.patch(
        'src.processes.services.fieldsets.fieldset.'
        'FieldsetTemplateRuleSetService.partial_update',
    )
    ruleset_data = {
        'api_name': ruleset.api_name,
        'fields': ['num-1', 'num-2'],
        'groups_or': [],
    }

    # act
    service.update_rulesets(rulesets_data=[ruleset_data])

    # assert — non-empty fields must pass through
    partial_update_mock.assert_called_once_with(
        api_name=ruleset.api_name,
        fields=['num-1', 'num-2'],
        groups_or=[],
    )


def test_update_rules__new_rule__ok(mocker):

    """
    Create new ruleset
    """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    template = create_test_template(user=user, tasks_count=1)
    fieldset = FieldsetTemplate.objects.create(
        template=template,
        account=account,
        name='Fieldset',
    )
    rule_api_name = 'r-1'
    group_or_api_name = 'gp-1'
    group_and_api_name = 'ga-1'

    partial_update_mock = mocker.patch(
        'src.processes.services.fieldsets.fieldset.'
        'FieldsetTemplateRuleSetService.partial_update',
    )
    ruleset_mock = mocker.Mock()
    ruleset_mock.api_name = rule_api_name
    create_ruleset_mock = mocker.patch(
        'src.processes.services.fieldsets.fieldset.'
        'FieldSetTemplateService.create_ruleset',
        return_value=ruleset_mock,
    )
    service = FieldSetTemplateService(
        user=user,
        is_superuser=False,
        auth_type=AuthTokenType.USER,
        instance=fieldset,
    )

    ruleset_data = {
        'api_name': rule_api_name,
        'groups_or': [
            {
                'api_name': group_or_api_name,
                'groups_and': [
                    {
                        'api_name': group_and_api_name,
                        'operator': FieldSetRuleOperator.SUM_EQUAL,
                        'value': '100',
                    },
                ],
            },
        ],
    }

    # act
    service.update_rulesets(rulesets_data=[ruleset_data])

    # assert
    partial_update_mock.assert_not_called()
    create_ruleset_mock.assert_called_once_with(ruleset_data)


def test_update_rules__orphan_rules__deleted():

    """
    Orphan rulesets deleted
    """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    template = create_test_template(user=user, tasks_count=1)
    fieldset = FieldsetTemplate.objects.create(
        template=template,
        account=account,
        name='Fieldset',
    )
    field = FieldTemplate.objects.create(
        account=account,
        template=template,
        fieldset=fieldset,
        name='Amount',
        type=FieldType.NUMBER,
        order=1,
    )
    ruleset_1 = FieldSetTemplateRuleSet.objects.create(
        account=account,
        fieldset=fieldset,
        api_name='ruleset-1',
    )
    ruleset_1.fields.add(field)
    group_or_1 = FieldSetTemplateRuleGroupOr.objects.create(
        ruleset=ruleset_1,
        account=account,
        api_name='group-or-1',
    )
    FieldSetTemplateRuleGroupAnd.objects.create(
        group_or=group_or_1,
        account=account,
        api_name='group-and-1',
        operator=FieldSetRuleOperator.SUM_EQUAL,
        value='100',
    )
    ruleset_2 = FieldSetTemplateRuleSet.objects.create(
        account=account,
        fieldset=fieldset,
        api_name='ruleset-2',
    )
    group_or_2 = FieldSetTemplateRuleGroupOr.objects.create(
        ruleset=ruleset_2,
        account=account,
        api_name='group-or-2',
    )
    FieldSetTemplateRuleGroupAnd.objects.create(
        group_or=group_or_2,
        account=account,
        api_name='group-and-2',
        operator=FieldSetRuleOperator.SUM_EQUAL,
        value='200',
    )
    service = FieldSetTemplateService(
        user=user,
        is_superuser=False,
        auth_type=AuthTokenType.USER,
        instance=fieldset,
    )
    rulesets_data = [
        {
            'api_name': ruleset_1.api_name,
            'groups_or': [
                {
                    'groups_and': [
                        {
                            'operator': FieldSetRuleOperator.SUM_EQUAL,
                            'value': '150',
                        },
                    ],
                },
            ],
        },
    ]

    # act
    service.update_rulesets(rulesets_data=rulesets_data)

    # assert
    assert not FieldSetTemplateRuleSet.objects.filter(
        id=ruleset_2.id,
    ).exists()
    assert FieldSetTemplateRuleSet.objects.filter(
        id=ruleset_1.id,
    ).exists()
    group_and = ruleset_1.groups_or.first().groups_and.first()
    assert group_and.value == '150'


def test_update_rules__two_rules_same_type_no_api_name__create_new_rule():

    """
    Two rules with the same type in rulesets_data:
    one existing (with api_name) and one new (without api_name).
    Both rules must be persisted after update_rulesets completes.
    """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    fieldset = create_test_shared_fieldset(
        account=account,
        rule_operator=FieldSetRuleOperator.SUM_EQUAL,
        rule_value='1',
    )
    field_1 = fieldset.fields.first()
    field_2 = FieldTemplate.objects.create(
        account=account,
        name='Field 2',
        type=FieldType.NUMBER,
        api_name='f2',
        fieldset=fieldset,
    )
    existing_ruleset = fieldset.rulesets.first()
    existing_ruleset.fields.add(field_1)
    existing_ruleset.fields.add(field_2)

    service = FieldSetTemplateService(
        user=user,
        is_superuser=False,
        auth_type=AuthTokenType.USER,
        instance=fieldset,
    )
    rulesets_data = [
        {
            'api_name': existing_ruleset.api_name,
            'fields': [field_1.api_name, field_2.api_name],
            'groups_or': [
                {
                    'groups_and': [
                        {
                            'operator': FieldSetRuleOperator.SUM_EQUAL,
                            'value': '1',
                        },
                    ],
                },
            ],
        },
        {
            'fields': [field_1.api_name, field_2.api_name],
            'groups_or': [
                {
                    'groups_and': [
                        {
                            'operator': FieldSetRuleOperator.SUM_EQUAL,
                            'value': '100',
                        },
                    ],
                },
            ],
        },
    ]

    # act
    service.update_rulesets(rulesets_data=rulesets_data)

    # assert
    assert fieldset.rulesets.count() == 2
    existing_ruleset.refresh_from_db()
    assert existing_ruleset.fields.count() == 2
    assert existing_ruleset.fields.get(id=field_1.id)
    assert existing_ruleset.fields.get(id=field_2.id)
    existing_group_and = (
        existing_ruleset.groups_or.first().groups_and.first()
    )
    assert existing_group_and.operator == FieldSetRuleOperator.SUM_EQUAL
    assert existing_group_and.value == '1'

    new_ruleset = fieldset.rulesets.exclude(
        api_name=existing_ruleset.api_name,
    ).get()
    assert new_ruleset.fields.count() == 2
    assert new_ruleset.fields.get(id=field_1.id)
    assert new_ruleset.fields.get(id=field_2.id)
    new_group_and = new_ruleset.groups_or.first().groups_and.first()
    assert new_group_and.operator == FieldSetRuleOperator.SUM_EQUAL
    assert new_group_and.value == '100'


def test_partial_update_name__ok(mocker):

    """Call `partial_update` with default parameters"""

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    template = create_test_template(user=owner, tasks_count=1)
    template.tasks.get(number=1)
    fieldset = create_test_fieldset_template(
        account=account,
        template=template,
    )
    mock_update_fields = mocker.patch(
        'src.processes.services.fieldsets.fieldset.'
        'FieldSetTemplateService._update_fields',
    )
    mock_update_rules = mocker.patch(
        'src.processes.services.fieldsets.fieldset.'
        'FieldSetTemplateService.update_rulesets',
    )
    service = FieldSetTemplateService(instance=fieldset, user=owner)
    data = {"name": 'Updated Name'}

    # act
    result = service.partial_update(**data)

    # assert
    assert result.name == data['name']
    mock_update_fields.assert_not_called()
    mock_update_rules.assert_not_called()


def test_partial_update_fields_ok(mocker):
    """Verify fields update logic for existing and new fields"""

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    template = create_test_template(user=owner, tasks_count=1)
    template.tasks.get(number=1)
    fieldset = create_test_fieldset_template(
        account=account,
        template=template,
    )
    service = FieldSetTemplateService(user=owner, instance=fieldset)

    mock_update_fields = mocker.patch(
        'src.processes.services.fieldsets.fieldset.'
        'FieldSetTemplateService._update_fields',
    )
    mock_update_rules = mocker.patch(
        'src.processes.services.fieldsets.fieldset.'
        'FieldSetTemplateService.update_rulesets',
    )
    mock_validate_rulesets = mocker.patch(
        'src.processes.services.fieldsets.fieldset.'
        'FieldSetTemplateService._validate_rulesets',
    )
    mock_super_partial_update = mocker.patch(
        'src.generics.base.service.'
        'BaseModelService.partial_update',
    )
    fieldset_updated_mock = mocker.patch(
        'src.processes.services.fieldsets.fieldset.'
        'AuditEventService.fieldset_updated',
    )
    data = {
        "fields": [
            {"api_name": "field_1", "value": "val"},
        ],
    }

    # act
    service.partial_update(**data)

    # assert
    mock_super_partial_update.assert_not_called()
    mock_update_fields.assert_called_once_with(fields_data=data['fields'])
    mock_update_rules.assert_not_called()
    mock_validate_rulesets.assert_called_once_with()
    fieldset_updated_mock.assert_called_once_with(
        user=owner,
        auth_type=AuthTokenType.USER,
        fieldset=fieldset,
        update_kwargs={},
        fields=[{"api_name": "field_1", "value": "val"}],
        rules=None,
    )


def test_partial_update__rulesets__ok(mocker):
    """Verify rulesets update logic for existing and new rulesets"""

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    template = create_test_template(user=owner, tasks_count=1)
    template.tasks.get(number=1)
    fieldset = create_test_fieldset_template(
        account=account,
        template=template,
    )

    mock_super_partial_update = mocker.patch(
        'src.generics.base.service.'
        'BaseModelService.partial_update',
    )
    mock_update_fields = mocker.patch(
        'src.processes.services.fieldsets.fieldset.'
        'FieldSetTemplateService._update_fields',
    )
    mock_update_rules = mocker.patch(
        'src.processes.services.fieldsets.fieldset.'
        'FieldSetTemplateService.update_rulesets',
    )
    mock_validate_rulesets = mocker.patch(
        'src.processes.services.fieldsets.fieldset.'
        'FieldSetTemplateService._validate_rulesets',
    )
    fieldset_updated_mock = mocker.patch(
        'src.processes.services.fieldsets.fieldset.'
        'AuditEventService.fieldset_updated',
    )
    service = FieldSetTemplateService(user=owner, instance=fieldset)
    data = {
        'rulesets': [
            {
                'api_name': 'ruleset-1',
                'groups_or': [
                    {
                        'groups_and': [
                            {
                                'operator': FieldSetRuleOperator.SUM_EQUAL,
                                'value': '100',
                            },
                        ],
                    },
                ],
            },
        ],
    }

    # act
    result = service.partial_update(**data)

    # assert
    assert result is fieldset
    mock_super_partial_update.assert_not_called()
    mock_update_fields.assert_not_called()
    mock_update_rules.assert_called_once_with(rulesets_data=data['rulesets'])
    mock_validate_rulesets.assert_called_once_with()
    fieldset_updated_mock.assert_called_once_with(
        user=owner,
        auth_type=AuthTokenType.USER,
        fieldset=fieldset,
        update_kwargs={},
        fields=None,
        rules=data['rulesets'],
    )


def test_delete__not_in_use__ok():

    """
    Not in use → deleted
    """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    template = create_test_template(user=user, tasks_count=1)
    fieldset = FieldsetTemplate.objects.create(
        template=template,
        account=account,
        name='Fieldset',
    )
    service = FieldSetTemplateService(
        user=user,
        is_superuser=False,
        auth_type=AuthTokenType.USER,
        instance=fieldset,
    )

    # act
    service.delete()

    # assert
    assert not FieldsetTemplate.objects.filter(id=fieldset.id).exists()


def test_delete__used_by_kickoff_deleted_record__ok():

    """
    Fieldset previously linked to kickoff but now cleared → deleted
    """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    template = create_test_template(user=user, tasks_count=1)
    kickoff = template.kickoff_instance
    fieldset = FieldsetTemplate.objects.create(
        template=template,
        account=account,
        name='Fieldset',
        kickoff=kickoff,
    )
    fieldset.kickoff = None
    fieldset.save(update_fields=['kickoff'])
    fieldset.refresh_from_db()
    service = FieldSetTemplateService(
        user=user,
        is_superuser=False,
        auth_type=AuthTokenType.USER,
        instance=fieldset,
    )

    # act
    service.delete()

    # assert
    assert not FieldsetTemplate.objects.filter(id=fieldset.id).exists()


def test_delete__used_by_task_deleted_record__ok():

    """
    Fieldset previously linked to task but now cleared → deleted
    """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    template = create_test_template(user=user, tasks_count=1)
    task = template.tasks.get(number=1)
    fieldset = FieldsetTemplate.objects.create(
        template=template,
        account=account,
        name='Fieldset',
        task=task,
    )
    fieldset.task = None
    fieldset.save(update_fields=['task'])
    fieldset.refresh_from_db()
    service = FieldSetTemplateService(
        user=user,
        is_superuser=False,
        auth_type=AuthTokenType.USER,
        instance=fieldset,
    )

    # act
    service.delete()

    # assert
    assert not FieldsetTemplate.objects.filter(id=fieldset.id).exists()


def test_delete__used_by_kickoff__raise_exception():

    """
    In use by kickoff (kickoff_id is set) → exception
    """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    template = create_test_template(user=user, tasks_count=1)
    kickoff = template.kickoff_instance
    fieldset = FieldsetTemplate.objects.create(
        template=template,
        account=account,
        name='Fieldset',
        kickoff=kickoff,
    )
    service = FieldSetTemplateService(
        user=user,
        is_superuser=False,
        auth_type=AuthTokenType.USER,
        instance=fieldset,
    )

    # act
    with pytest.raises(FieldsetTemplateInUseException) as ex:
        service.delete()

    # assert
    assert ex.value.message == fs_messages.MSG_FS_0001
    assert FieldsetTemplate.objects.filter(id=fieldset.id).exists()


def test_delete__used_by_task__raise_exception():

    """
    In use by task → exception
    """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    template = create_test_template(user=user, tasks_count=1)
    task_template = template.tasks.first()
    fieldset = FieldsetTemplate.objects.create(
        template=template,
        account=account,
        name='Fieldset',
        task=task_template,
    )
    service = FieldSetTemplateService(
        user=user,
        is_superuser=False,
        auth_type=AuthTokenType.USER,
        instance=fieldset,
    )

    # act
    with pytest.raises(FieldsetTemplateInUseException) as ex:
        service.delete()

    # assert
    assert ex.value.message == fs_messages.MSG_FS_0001
    assert FieldsetTemplate.objects.filter(id=fieldset.id).exists()


def test_create_shared_fieldset__ok():

    """
    Default params
    """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    service = FieldSetTemplateService(
        user=user,
        is_superuser=False,
        auth_type=AuthTokenType.USER,
    )
    name = 'My Shared Fieldset'

    # act
    result = service.create_shared_fieldset(name=name)

    # assert
    assert result.name == name
    assert result.is_shared is True
    assert result.title == name
    assert result.description == ''
    assert result.label_position == LabelPosition.TOP
    assert result.layout == FieldSetLayout.VERTICAL
    assert result.api_name
    assert result.template_id is None


def test__create_shared_fieldset__all_params__ok():

    """
    All params provided
    """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    service = FieldSetTemplateService(
        user=user,
        is_superuser=False,
        auth_type=AuthTokenType.USER,
    )
    name = 'Custom Fieldset'
    title = 'Custom Title'
    description = 'Custom description'
    api_name = 'fs-custom'
    label_position = LabelPosition.LEFT
    layout = FieldSetLayout.HORIZONTAL

    # act
    result = service.create_shared_fieldset(
        name=name,
        title=title,
        description=description,
        api_name=api_name,
        label_position=label_position,
        layout=layout,
    )

    # assert
    assert result.name == name
    assert result.title == title
    assert result.description == description
    assert result.api_name == api_name
    assert result.label_position == label_position
    assert result.layout == layout
    assert result.is_shared is True


def test__replace_api_names__fields_and_rules__ok(mocker):

    """
    Default params, fields and rules present
    """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    service = FieldSetTemplateService(
        user=user,
        is_superuser=False,
        auth_type=AuthTokenType.USER,
    )
    old_field_api = 'old-field-1'
    shared_fieldset_data = {
        'api_name': 'old-fs',
        'fields': [
            {
                'api_name': old_field_api,
                'name': 'F 1',
                'selections': [{'api_name': 'old-selection-1', 'value': 'A'}],
            },
        ],
        'rulesets': [
            {
                'api_name': 'old-rule-1',
                'fields': [old_field_api],
                'groups_or': [
                    {
                        'api_name': 'old-group-or-1',
                        'groups_and': [
                            {
                                'api_name': 'old-group-and-1',
                                'operator': FieldSetRuleOperator.SUM_EQUAL,
                                'value': '100',
                            },
                        ],
                    },
                ],
            },
        ],
    }
    new_fs_api = 'new-fs-1'
    new_field_api = 'new-field-1'
    new_selection_api = 'new-selection-1'
    new_ruleset_api = 'new-ruleset-1'
    new_group_or_api = 'new-group-or-1'
    new_group_and_api = 'new-group-and-1'
    create_api_name_mock = mocker.patch(
        'src.processes.services.fieldsets.fieldset.create_api_name',

        side_effect=[
            new_fs_api,
            new_field_api,
            new_selection_api,
            new_ruleset_api,
            new_group_or_api,
            new_group_and_api,
        ],
    )

    # act
    result = service._replace_api_names(
        shared_fieldset_data=shared_fieldset_data,
    )

    # assert
    assert result['api_name'] == new_fs_api
    field_data = result['fields'][0]
    assert field_data['api_name'] == new_field_api

    selection_data = field_data['selections'][0]
    assert selection_data['api_name'] == new_selection_api

    rule_data = result['rulesets'][0]
    assert rule_data['api_name'] == new_ruleset_api
    assert rule_data['fields'][0] == new_field_api

    group_or_data = rule_data['groups_or'][0]
    assert group_or_data['api_name'] == new_group_or_api

    group_and_data = group_or_data['groups_and'][0]
    assert group_and_data['api_name'] == new_group_and_api
    assert create_api_name_mock.call_count == 6
    create_api_name_mock.assert_has_calls(
        [
            mocker.call(FieldsetTemplate.api_name_prefix),
            mocker.call(FieldTemplate.api_name_prefix),
            mocker.call(FieldTemplateSelection.api_name_prefix),
            mocker.call(FieldSetTemplateRuleSet.api_name_prefix),
            mocker.call(FieldSetTemplateRuleGroupOr.api_name_prefix),
            mocker.call(FieldSetTemplateRuleGroupAnd.api_name_prefix),
        ],
        any_order=True,
    )


def test__replace_api_names__no_fields_key__ok(mocker):

    """
    No fields key
    """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    service = FieldSetTemplateService(
        user=user,
        is_superuser=False,
        auth_type=AuthTokenType.USER,
    )
    shared_fieldset_data = {'api_name': 'old-fs'}
    create_api_name_mock = mocker.patch(
        'src.processes.services.fieldsets.fieldset.create_api_name',
        return_value='new-fs-1',
    )

    # act
    result = service._replace_api_names(
        shared_fieldset_data=shared_fieldset_data,
    )

    # assert
    assert result['fields'] == []
    create_api_name_mock.assert_called_once_with(
        FieldsetTemplate.api_name_prefix,
    )


def test__replace_api_names__empty_fields__ok(mocker):

    """
    Fields is empty list
    """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    service = FieldSetTemplateService(
        user=user,
        is_superuser=False,
        auth_type=AuthTokenType.USER,
    )
    shared_fieldset_data = {'api_name': 'old-fs', 'fields': []}
    create_api_name_mock = mocker.patch(
        'src.processes.services.fieldsets.fieldset.create_api_name',
        return_value='new-fs-1',
    )

    # act
    result = service._replace_api_names(
        shared_fieldset_data=shared_fieldset_data,
    )

    # assert
    assert result['fields'] == []
    create_api_name_mock.assert_called_once_with(
        FieldsetTemplate.api_name_prefix,
    )


def test__replace_api_names__no_rules_key__ok(mocker):

    """
    No rules key
    """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    service = FieldSetTemplateService(
        user=user,
        is_superuser=False,
        auth_type=AuthTokenType.USER,
    )
    shared_fieldset_data = {'api_name': 'old-fs', 'fields': []}
    create_api_name_mock = mocker.patch(
        'src.processes.services.fieldsets.fieldset.create_api_name',
        return_value='new-fs-1',
    )

    # act
    result = service._replace_api_names(
        shared_fieldset_data=shared_fieldset_data,
    )

    # assert
    assert result['rulesets'] == []
    create_api_name_mock.assert_called_once_with(
        FieldsetTemplate.api_name_prefix,
    )


def test__replace_api_names__empty_rules__ok(mocker):

    """
    Rules is empty list
    """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    service = FieldSetTemplateService(
        user=user,
        is_superuser=False,
        auth_type=AuthTokenType.USER,
    )
    shared_fieldset_data = {'api_name': 'old-fs', 'rulesets': []}
    create_api_name_mock = mocker.patch(
        'src.processes.services.fieldsets.fieldset.create_api_name',
        return_value='new-fs-1',
    )

    # act
    result = service._replace_api_names(
        shared_fieldset_data=shared_fieldset_data,
    )

    # assert
    assert result['rulesets'] == []
    create_api_name_mock.assert_called_once_with(
        FieldsetTemplate.api_name_prefix,
    )


def test__replace_api_names__original_not_mutated__ok(mocker):

    """
    Original dict not mutated
    """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    service = FieldSetTemplateService(
        user=user,
        is_superuser=False,
        auth_type=AuthTokenType.USER,
    )
    old_field_api = 'old-field-1'
    shared_fieldset_data = {
        'api_name': 'old-fs',
        'fields': [{'api_name': old_field_api, 'name': 'F 1'}],
        'rulesets': [],
    }
    create_api_name_mock = mocker.patch(
        'src.processes.services.fieldsets.fieldset.create_api_name',
        side_effect=['new-fs', 'new-field'],
    )

    # act
    service._replace_api_names(shared_fieldset_data=shared_fieldset_data)

    # assert
    assert shared_fieldset_data['api_name'] == 'old-fs'
    assert shared_fieldset_data['fields'][0]['api_name'] == old_field_api
    assert create_api_name_mock.call_count == 2


def test__replace_api_names__field_rulesets_cross_ref__ok(mocker):

    """
    Field-level Show rulesets referencing another field within the same
    fieldset get their field api_name remapped correctly.
    """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    service = FieldSetTemplateService(
        user=user,
        is_superuser=False,
        auth_type=AuthTokenType.USER,
    )
    shared_fieldset_data = {
        'api_name': 'old-fs',
        'fields': [
            {
                'api_name': 'old-field-trigger',
                'name': 'Trigger',
                'selections': [],
                'rulesets': [],
            },
            {
                'api_name': 'old-field-secret',
                'name': 'Secret',
                'selections': [],
                'rulesets': [
                    {
                        'api_name': 'old-ruleset-1',
                        'name': 'Show when trigger',
                        'type': FieldRuleType.SHOW,
                        'groups_or': [
                            {
                                'api_name': 'old-group-or-1',
                                'groups_and': [
                                    {
                                        'api_name': 'old-group-and-1',
                                        'field': 'old-field-trigger',
                                        'operator': (
                                            FieldRuleOperator.EQUAL
                                        ),
                                        'value': 'show',
                                    },
                                ],
                            },
                        ],
                    },
                ],
            },
        ],
        'rulesets': [],
    }
    new_fs = 'new-fs'
    new_trigger = 'new-field-trigger'
    new_secret = 'new-field-secret'
    new_ruleset = 'new-ruleset-1'
    new_group_or = 'new-group-or-1'
    new_group_and = 'new-group-and-1'
    mocker.patch(
        'src.processes.services.fieldsets.fieldset.create_api_name',
        side_effect=[
            new_fs,
            new_trigger,
            new_secret,
            new_ruleset,
            new_group_or,
            new_group_and,
        ],
    )

    # act
    result = service._replace_api_names(
        shared_fieldset_data=shared_fieldset_data,
    )

    # assert — field reference remapped from old to new
    secret_field = result['fields'][1]
    group_and = (
        secret_field['rulesets'][0]['groups_or'][0]['groups_and'][0]
    )
    assert group_and['field'] == new_trigger
    assert group_and['api_name'] == new_group_and
    assert secret_field['api_name'] == new_secret


def test__replace_api_names__cross_fieldset_ref__ok(mocker):

    """
    BUG-13 regression: field-level Show rulesets referencing a field
    from ANOTHER shared fieldset resolve via external_fields_map.
    """

    # arrange
    service = FieldSetTemplateService(
        user=create_test_owner(account=create_test_account()),
        is_superuser=False,
        auth_type=AuthTokenType.USER,
    )
    shared_fieldset_data = {
        'api_name': 'old-fs-B',
        'fields': [
            {
                'api_name': 'old-text-field',
                'name': 'Text',
                'selections': [],
                'rulesets': [
                    {
                        'api_name': 'old-ruleset-1',
                        'name': 'Show when dropdown',
                        'type': FieldRuleType.SHOW,
                        'groups_or': [
                            {
                                'api_name': 'old-or-1',
                                'groups_and': [
                                    {
                                        'api_name': 'old-and-1',
                                        'field': (
                                            'approve-dropdown'
                                        ),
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
        'rulesets': [],
    }
    external_fields_map = {
        'approve-dropdown': 'field-gqdx2x',
    }
    new_fs = 'new-fs-B'
    new_text = 'new-text-field'
    new_ruleset = 'new-ruleset-1'
    new_or = 'new-or-1'
    new_and = 'new-and-1'
    mocker.patch(
        'src.processes.services.fieldsets.fieldset'
        '.create_api_name',
        side_effect=[
            new_fs, new_text, new_ruleset, new_or, new_and,
        ],
    )

    # act
    result = service._replace_api_names(
        shared_fieldset_data=shared_fieldset_data,
        external_fields_map=external_fields_map,
    )

    # assert — cross-fieldset reference resolved
    group_and = (
        result['fields'][0]['rulesets'][0]
        ['groups_or'][0]['groups_and'][0]
    )
    assert group_and['field'] == 'field-gqdx2x'
    assert group_and['api_name'] == new_and


def test__replace_api_names__cross_ref_no_map__unchanged(mocker):

    """
    BUG-13: without external_fields_map a cross-fieldset
    reference stays as the original shared api_name.
    """

    # arrange
    service = FieldSetTemplateService(
        user=create_test_owner(account=create_test_account()),
        is_superuser=False,
        auth_type=AuthTokenType.USER,
    )
    shared_fieldset_data = {
        'api_name': 'old-fs',
        'fields': [
            {
                'api_name': 'old-text',
                'name': 'Text',
                'selections': [],
                'rulesets': [
                    {
                        'api_name': 'old-rs',
                        'name': 'Show',
                        'type': FieldRuleType.SHOW,
                        'groups_or': [
                            {
                                'api_name': 'old-or',
                                'groups_and': [
                                    {
                                        'api_name': 'old-and',
                                        'field': 'ext-field',
                                        'operator': (
                                            FieldRuleOperator
                                            .EQUAL
                                        ),
                                        'value': 'x',
                                    },
                                ],
                            },
                        ],
                    },
                ],
            },
        ],
        'rulesets': [],
    }
    mocker.patch(
        'src.processes.services.fieldsets.fieldset'
        '.create_api_name',
        side_effect=[
            'new-fs', 'new-text', 'new-rs',
            'new-or', 'new-and',
        ],
    )

    # act — no external_fields_map
    result = service._replace_api_names(
        shared_fieldset_data=shared_fieldset_data,
    )

    # assert — reference unchanged (original behaviour)
    group_and = (
        result['fields'][0]['rulesets'][0]
        ['groups_or'][0]['groups_and'][0]
    )
    assert group_and['field'] == 'ext-field'


def test__get_new_fieldset_data__default_params__ok(mocker):

    """
    Default params
    """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    service = FieldSetTemplateService(
        user=user,
        is_superuser=False,
        auth_type=AuthTokenType.USER,
    )
    shared_fieldset_data = {'api_name': 'old-fs'}
    replace_api_names_mock = mocker.patch(
        'src.processes.services.fieldsets.fieldset.'
        'FieldSetTemplateService._replace_api_names',
        return_value={'api_name': 'mocked-api', 'order': 3},
    )

    # act
    result = service.get_new_fieldset_data(
        shared_fieldset_data=shared_fieldset_data,
    )

    # assert
    assert 'order' not in result
    replace_api_names_mock.assert_called_once_with(
        shared_fieldset_data,
        external_fields_map=None,
    )


def test__get_new_fieldset_data__api_name_provided__ok(mocker):

    """
    api_name provided
    """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    service = FieldSetTemplateService(
        user=user,
        is_superuser=False,
        auth_type=AuthTokenType.USER,
    )
    shared_fieldset_data = {'api_name': 'old-fs'}
    override_api_name = 'custom-api'
    replace_api_names_mock = mocker.patch(
        'src.processes.services.fieldsets.fieldset.'
        'FieldSetTemplateService._replace_api_names',
        return_value={'api_name': 'mocked-api'},
    )

    # act
    result = service.get_new_fieldset_data(
        shared_fieldset_data=shared_fieldset_data,
        api_name=override_api_name,
    )

    # assert
    assert result['api_name'] == override_api_name
    replace_api_names_mock.assert_called_once_with(
        shared_fieldset_data,
        external_fields_map=None,
    )


def test__get_new_fieldset_data__api_name_omitted__ok(mocker):

    """
    api_name omitted
    """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    service = FieldSetTemplateService(
        user=user,
        is_superuser=False,
        auth_type=AuthTokenType.USER,
    )
    shared_fieldset_data = {'api_name': 'old-fs'}
    mocked_api_name = 'mocked-api'
    replace_api_names_mock = mocker.patch(
        'src.processes.services.fieldsets.fieldset.'
        'FieldSetTemplateService._replace_api_names',
        return_value={'api_name': mocked_api_name},
    )

    # act
    result = service.get_new_fieldset_data(
        shared_fieldset_data=shared_fieldset_data,
    )

    # assert
    assert result['api_name'] == mocked_api_name
    replace_api_names_mock.assert_called_once_with(
        shared_fieldset_data,
        external_fields_map=None,
    )


def test__get_new_fieldset_data__title_provided__ok(mocker):

    """
    title provided
    """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    service = FieldSetTemplateService(
        user=user,
        is_superuser=False,
        auth_type=AuthTokenType.USER,
    )
    shared_fieldset_data = {'api_name': 'old-fs'}
    override_title = 'Custom Title'
    replace_api_names_mock = mocker.patch(
        'src.processes.services.fieldsets.fieldset.'
        'FieldSetTemplateService._replace_api_names',
        return_value={'api_name': 'api', 'title': 'Original'},
    )

    # act
    result = service.get_new_fieldset_data(
        shared_fieldset_data=shared_fieldset_data,
        title=override_title,
    )

    # assert
    assert result['title'] == override_title
    replace_api_names_mock.assert_called_once_with(
        shared_fieldset_data,
        external_fields_map=None,
    )


def test__get_new_fieldset_data__title_omitted__ok(mocker):

    """
    title omitted
    """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    service = FieldSetTemplateService(
        user=user,
        is_superuser=False,
        auth_type=AuthTokenType.USER,
    )
    shared_fieldset_data = {'api_name': 'old-fs'}
    original_title = 'Original Title'
    replace_api_names_mock = mocker.patch(
        'src.processes.services.fieldsets.fieldset.'
        'FieldSetTemplateService._replace_api_names',
        return_value={'api_name': 'api', 'title': original_title},
    )

    # act
    result = service.get_new_fieldset_data(
        shared_fieldset_data=shared_fieldset_data,
    )

    # assert
    assert result['title'] == original_title
    replace_api_names_mock.assert_called_once_with(
        shared_fieldset_data,
        external_fields_map=None,
    )


def test__get_new_fieldset_data__title_empty_string__ok(mocker):

    """
    empty title clears shared value
    """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    service = FieldSetTemplateService(
        user=user,
        is_superuser=False,
        auth_type=AuthTokenType.USER,
    )
    shared_fieldset_data = {'api_name': 'old-fs'}
    replace_api_names_mock = mocker.patch(
        'src.processes.services.fieldsets.fieldset.'
        'FieldSetTemplateService._replace_api_names',
        return_value={'api_name': 'api', 'title': 'Original'},
    )

    # act
    result = service.get_new_fieldset_data(
        shared_fieldset_data=shared_fieldset_data,
        title='',
    )

    # assert
    assert result['title'] == ''
    replace_api_names_mock.assert_called_once_with(
        shared_fieldset_data,
        external_fields_map=None,
    )


def test__get_new_fieldset_data__description_provided__ok(mocker):

    """
    description provided
    """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    service = FieldSetTemplateService(
        user=user,
        is_superuser=False,
        auth_type=AuthTokenType.USER,
    )
    shared_fieldset_data = {'api_name': 'old-fs'}
    override_description = 'New description'
    replace_api_names_mock = mocker.patch(
        'src.processes.services.fieldsets.fieldset.'
        'FieldSetTemplateService._replace_api_names',
        return_value={'api_name': 'api', 'description': 'Old desc'},
    )

    # act
    result = service.get_new_fieldset_data(
        shared_fieldset_data=shared_fieldset_data,
        description=override_description,
    )

    # assert
    assert result['description'] == override_description
    replace_api_names_mock.assert_called_once_with(
        shared_fieldset_data,
        external_fields_map=None,
    )


def test__get_new_fieldset_data__description_omitted__ok(mocker):

    """
    description omitted
    """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    service = FieldSetTemplateService(
        user=user,
        is_superuser=False,
        auth_type=AuthTokenType.USER,
    )
    shared_fieldset_data = {'api_name': 'old-fs'}
    original_description = 'Original description'
    replace_api_names_mock = mocker.patch(
        'src.processes.services.fieldsets.fieldset.'
        'FieldSetTemplateService._replace_api_names',
        return_value={'api_name': 'api', 'description': original_description},
    )

    # act
    result = service.get_new_fieldset_data(
        shared_fieldset_data=shared_fieldset_data,
    )

    # assert
    assert result['description'] == original_description
    replace_api_names_mock.assert_called_once_with(
        shared_fieldset_data,
        external_fields_map=None,
    )


def test__get_new_fieldset_data__description_empty_string__ok(mocker):

    """
    empty description clears shared value
    """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    service = FieldSetTemplateService(
        user=user,
        is_superuser=False,
        auth_type=AuthTokenType.USER,
    )
    shared_fieldset_data = {'api_name': 'old-fs'}
    replace_api_names_mock = mocker.patch(
        'src.processes.services.fieldsets.fieldset.'
        'FieldSetTemplateService._replace_api_names',
        return_value={'api_name': 'api', 'description': 'Old desc'},
    )

    # act
    result = service.get_new_fieldset_data(
        shared_fieldset_data=shared_fieldset_data,
        description='',
    )

    # assert
    assert result['description'] == ''
    replace_api_names_mock.assert_called_once_with(
        shared_fieldset_data,
        external_fields_map=None,
    )


def test__get_new_fieldset_data__order_present__removed(mocker):

    """
    order present in data
    """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    service = FieldSetTemplateService(
        user=user,
        is_superuser=False,
        auth_type=AuthTokenType.USER,
    )
    shared_fieldset_data = {'api_name': 'old-fs', 'order': 5}
    replace_api_names_mock = mocker.patch(
        'src.processes.services.fieldsets.fieldset.'
        'FieldSetTemplateService._replace_api_names',
        return_value={'api_name': 'api', 'order': 5},
    )

    # act
    result = service.get_new_fieldset_data(
        shared_fieldset_data=shared_fieldset_data,
    )

    # assert
    assert 'order' not in result
    replace_api_names_mock.assert_called_once_with(
        shared_fieldset_data,
        external_fields_map=None,
    )


def test__get_new_fieldset_data__no_order__ok(mocker):

    """
    order absent in data
    """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    service = FieldSetTemplateService(
        user=user,
        is_superuser=False,
        auth_type=AuthTokenType.USER,
    )
    shared_fieldset_data = {'api_name': 'old-fs'}
    replace_api_names_mock = mocker.patch(
        'src.processes.services.fieldsets.fieldset.'
        'FieldSetTemplateService._replace_api_names',
        return_value={'api_name': 'api'},
    )

    # act
    result = service.get_new_fieldset_data(
        shared_fieldset_data=shared_fieldset_data,
    )

    # assert
    assert 'order' not in result
    replace_api_names_mock.assert_called_once_with(
        shared_fieldset_data,
        external_fields_map=None,
    )


def test__create_from_shared__default_params__ok(mocker):

    """
    Default optional params
    """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    template = create_test_template(user=user, tasks_count=1)
    service = FieldSetTemplateService(
        user=user,
        is_superuser=False,
        auth_type=AuthTokenType.USER,
    )
    shared_fieldset_data = {'api_name': 'old-fs', 'name': 'Fieldset'}
    shared_fieldset_id = 42
    fieldset_data_from_mock = {'api_name': 'new-fs', 'name': 'Fieldset'}
    get_new_fieldset_data_mock = mocker.patch(
        'src.processes.services.fieldsets.fieldset.'
        'FieldSetTemplateService.get_new_fieldset_data',
        return_value=fieldset_data_from_mock,
    )
    create_mock = mocker.patch(
        'src.processes.services.fieldsets.fieldset.'
        'FieldSetTemplateService.create',
        return_value=mocker.Mock(),
    )

    # act
    result = service.create_from_shared(
        shared_fieldset_data=shared_fieldset_data,
        shared_fieldset_id=shared_fieldset_id,
        template_id=template.id,
    )

    # assert
    assert result is create_mock.return_value
    get_new_fieldset_data_mock.assert_called_once_with(
        shared_fieldset_data=shared_fieldset_data,
        api_name=None,
        title=None,
        description=None,
        external_fields_map=None,
    )
    create_mock.assert_called_once_with(
        api_name='new-fs',
        name='Fieldset',
        is_shared=False,
        shared_fieldset_id=shared_fieldset_id,
        order=0,
        kickoff_id=None,
        task_id=None,
        template_id=template.id,
    )


def test__create_from_shared__all_params__ok(mocker):

    """
    All params provided
    """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    template = create_test_template(user=user, tasks_count=1)
    kickoff = template.kickoff_instance
    task = template.tasks.get(number=1)
    service = FieldSetTemplateService(
        user=user,
        is_superuser=False,
        auth_type=AuthTokenType.USER,
    )
    shared_fieldset_data = {'api_name': 'old-fs', 'name': 'Fieldset'}
    shared_fieldset_id = 10
    api_name = 'custom-api'
    title = 'Custom Title'
    description = 'Custom desc'
    order = 3
    fieldset_data_from_mock = {'api_name': api_name, 'name': 'Fieldset'}
    get_new_fieldset_data_mock = mocker.patch(
        'src.processes.services.fieldsets.fieldset.'
        'FieldSetTemplateService.get_new_fieldset_data',
        return_value=fieldset_data_from_mock,
    )
    create_mock = mocker.patch(
        'src.processes.services.fieldsets.fieldset.'
        'FieldSetTemplateService.create',
        return_value=mocker.Mock(),
    )

    # act
    result = service.create_from_shared(
        shared_fieldset_data=shared_fieldset_data,
        shared_fieldset_id=shared_fieldset_id,
        template_id=template.id,
        order=order,
        kickoff_id=kickoff.id,
        task_id=task.id,
        api_name=api_name,
        title=title,
        description=description,
    )

    # assert
    assert result is create_mock.return_value
    get_new_fieldset_data_mock.assert_called_once_with(
        shared_fieldset_data=shared_fieldset_data,
        api_name=api_name,
        title=title,
        description=description,
        external_fields_map=None,
    )
    create_mock.assert_called_once_with(
        api_name=api_name,
        name='Fieldset',
        is_shared=False,
        shared_fieldset_id=shared_fieldset_id,
        order=order,
        kickoff_id=kickoff.id,
        task_id=task.id,
        template_id=template.id,
    )


def test__to_json__is_shared__ok(mocker):

    """
    is_shared=True
    """

    # arrange
    account = create_test_account()
    fieldset = FieldsetTemplate.objects.create(
        account=account,
        name='Shared FS',
        is_shared=True,
    )
    serializer_data = {'id': fieldset.id, 'name': 'Shared FS'}
    shared_fs_slz_mock = mocker.patch(
        'src.processes.serializers.templates.fieldset.'
        'SharedFieldsetTemplateSerializer',
    )
    shared_fs_slz_mock.return_value.data = serializer_data

    # act
    result = FieldSetTemplateService.to_json(fieldset=fieldset)

    # assert
    assert result == serializer_data
    shared_fs_slz_mock.assert_called_once_with(fieldset)


def test__to_json__not_shared__ok(mocker):

    """
    is_shared=False
    """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    template = create_test_template(user=user, tasks_count=1)
    fieldset = create_test_fieldset_template(
        account=account,
        template=template,
    )
    serializer_data = {'id': fieldset.id, 'name': fieldset.name}
    fieldset_template_serializer_mock = mocker.patch(
        'src.processes.serializers.templates.fieldset.'
        'FieldsetTemplateSerializer',
    )
    fieldset_template_serializer_mock.return_value.data = serializer_data

    # act
    result = FieldSetTemplateService.to_json(fieldset=fieldset)

    # assert
    assert result == serializer_data
    fieldset_template_serializer_mock.assert_called_once_with(fieldset)


def test__get_clone__ok(mocker):

    """
    Clone shared fieldset via to_json + get_new_fieldset_data +
    _create_shared_fieldset
    """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    fieldset = create_test_shared_fieldset(
        account=account,
        name='Original Fieldset',
        title='Original Title',
        description='Original description',
        label_position=LabelPosition.LEFT,
        layout=FieldSetLayout.HORIZONTAL,
    )
    service = FieldSetTemplateService(
        user=user,
        instance=fieldset,
    )
    instance_data = {
        'id': fieldset.id,
        'name': fieldset.name,
        'title': fieldset.title,
        'description': fieldset.description,
        'api_name': fieldset.api_name,
        'label_position': fieldset.label_position,
        'layout': fieldset.layout,
        'fields': [],
        'rulesets': [],
    }
    clone_data = dict(instance_data)
    clone_data['api_name'] = 'new-fs-api'
    result_data = dict(clone_data)
    result_data['name'] = f'{clone_data["name"]} - clone'

    clone = mocker.Mock()
    to_json_mock = mocker.patch(
        'src.processes.services.fieldsets.fieldset.'
        'FieldSetTemplateService.to_json',
        return_value=instance_data,
    )
    get_new_fieldset_data_mock = mocker.patch(
        'src.processes.services.fieldsets.fieldset.'
        'FieldSetTemplateService.get_new_fieldset_data',
        return_value=result_data,
    )
    create_shared_fieldset_mock = mocker.patch(
        'src.processes.services.fieldsets.fieldset.'
        'FieldSetTemplateService._create_shared_fieldset',
        return_value=clone,
    )

    # act
    result = service.get_clone()

    # assert
    assert result is clone
    to_json_mock.assert_called_once_with(fieldset)
    get_new_fieldset_data_mock.assert_called_once_with(
        shared_fieldset_data=instance_data,
    )
    create_shared_fieldset_mock.assert_called_once_with(
        **result_data,
    )


def test_create_shared_fieldset__valid__emit_fieldset_created(mocker):

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    service = FieldSetTemplateService(
        user=user,
        auth_type=AuthTokenType.API,
    )
    fieldset_created_mock = mocker.patch(
        'src.processes.services.fieldsets.fieldset.'
        'AuditEventService.fieldset_created',
    )

    # act
    result = service.create_shared_fieldset(name='Contacts')

    # assert
    fieldset_created_mock.assert_called_once_with(
        user=user,
        auth_type=AuthTokenType.API,
        fieldset=result,
    )


def test_partial_update__not_used__emit_fieldset_updated(mocker):

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    fieldset = create_test_shared_fieldset(
        account=account,
        name='Contacts',
    )
    service = FieldSetTemplateService(
        user=user,
        instance=fieldset,
        auth_type=AuthTokenType.API,
    )
    fieldset_updated_mock = mocker.patch(
        'src.processes.services.fieldsets.fieldset.'
        'AuditEventService.fieldset_updated',
    )

    # act
    service.partial_update(name='Clients')

    # assert
    fieldset_updated_mock.assert_called_once_with(
        user=user,
        auth_type=AuthTokenType.API,
        fieldset=fieldset,
        update_kwargs={'name': 'Clients'},
        fields=None,
        rules=None,
    )
    assert fieldset.name == 'Clients'


def test_partial_update__fieldset_in_use__not_emit(mocker):

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    template = create_test_template(
        user=user,
        tasks_count=1,
    )
    fieldset = create_test_shared_fieldset(account=account)
    create_test_fieldset_template(
        account=account,
        template=template,
        task=template.tasks.get(number=1),
        shared_fieldset=fieldset,
    )
    service = FieldSetTemplateService(
        user=user,
        instance=fieldset,
    )
    fieldset_updated_mock = mocker.patch(
        'src.processes.services.fieldsets.fieldset.'
        'AuditEventService.fieldset_updated',
    )

    # act
    with pytest.raises(FieldsetTemplateInUseException2):
        service.partial_update(name='Clients')

    # assert
    fieldset_updated_mock.assert_not_called()


def test_delete__not_used__emit_fieldset_deleted(mocker):

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    fieldset = create_test_shared_fieldset(account=account)
    service = FieldSetTemplateService(
        user=user,
        instance=fieldset,
        auth_type=AuthTokenType.API,
    )
    fieldset_deleted_mock = mocker.patch(
        'src.processes.services.fieldsets.fieldset.'
        'AuditEventService.fieldset_deleted',
    )

    # act
    service.delete()

    # assert
    fieldset_deleted_mock.assert_called_once_with(
        user=user,
        auth_type=AuthTokenType.API,
        fieldset=fieldset,
    )
    assert not FieldsetTemplate.objects.filter(id=fieldset.id).exists()


def test_delete__fieldset_in_use__not_emit(mocker):

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    template = create_test_template(
        user=user,
        tasks_count=1,
    )
    fieldset = create_test_shared_fieldset(account=account)
    create_test_fieldset_template(
        account=account,
        template=template,
        task=template.tasks.get(number=1),
        shared_fieldset=fieldset,
    )
    service = FieldSetTemplateService(
        user=user,
        instance=fieldset,
    )
    fieldset_deleted_mock = mocker.patch(
        'src.processes.services.fieldsets.fieldset.'
        'AuditEventService.fieldset_deleted',
    )

    # act
    with pytest.raises(FieldsetTemplateInUseException):
        service.delete()

    # assert
    fieldset_deleted_mock.assert_not_called()


def test_get_clone__shared__emit_fieldset_cloned_only(mocker):

    """ The clone is created by _create_shared_fieldset, the part
        without the record, so it is not journaled as a creation
        too. """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    fieldset = create_test_shared_fieldset(
        account=account,
        name='Contacts',
    )
    service = FieldSetTemplateService(
        user=user,
        instance=fieldset,
        auth_type=AuthTokenType.API,
    )
    fieldset_created_mock = mocker.patch(
        'src.processes.services.fieldsets.fieldset.'
        'AuditEventService.fieldset_created',
    )
    fieldset_cloned_mock = mocker.patch(
        'src.processes.services.fieldsets.fieldset.'
        'AuditEventService.fieldset_cloned',
    )

    # act
    clone = service.get_clone()

    # assert
    assert clone.id != fieldset.id
    assert clone.name == 'Contacts - clone'
    fieldset_cloned_mock.assert_called_once_with(
        user=user,
        auth_type=AuthTokenType.API,
        clone=clone,
        source_fieldset=fieldset,
    )
    fieldset_created_mock.assert_not_called()


def test__update_fields__duplicate_api_name__last_wins():

    """

    Two fields with the same api_name in one request.
    The second must update the first instead of IntegrityError.

    """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    template = create_test_template(user=user, tasks_count=1)
    fieldset = FieldsetTemplate.objects.create(
        template=template,
        account=account,
        name='Fieldset',
    )
    service = FieldSetTemplateService(
        user=user,
        is_superuser=False,
        auth_type=AuthTokenType.USER,
        instance=fieldset,
    )
    fields_data = [
        {
            'name': 'Field First',
            'type': FieldType.STRING,
            'api_name': 'field-dup',
            'is_required': False,
            'is_hidden': False,
            'description': '',
            'default': '',
            'order': 0,
            'selections': [],
            'dataset': None,
        },
        {
            'name': 'Field Second',
            'type': FieldType.STRING,
            'api_name': 'field-dup',
            'is_required': True,
            'is_hidden': False,
            'description': '',
            'default': '',
            'order': 1,
            'selections': [],
            'dataset': None,
        },
    ]

    # act
    service._update_fields(fields_data=fields_data)

    # assert
    assert fieldset.fields.count() == 1
    field = fieldset.fields.first()
    assert field.api_name == 'field-dup'
    assert field.name == 'Field Second'
    assert field.is_required is True
