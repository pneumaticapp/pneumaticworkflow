import pytest
from django.contrib.auth import get_user_model
from django.test import override_settings

from src.processes.enums import (
    FieldRuleOperator,
    FieldRuleType,
    FieldSetRuleOperator,
    FieldType,
    WorkflowEventType,
)
from src.processes.messages import workflow as messages
from src.processes.models.templates.fields import (
    FieldTemplate,
    FieldTemplateRuleGroupAnd,
    FieldTemplateRuleGroupOr,
    FieldTemplateRuleSet,
    FieldTemplateSelection,
)
from src.processes.models.workflows.fields import (
    FieldRuleSet,
    FieldSelection,
    TaskField,
)
from src.processes.services.tasks.exceptions import (
    TaskFieldException,
)
from src.processes.services.tasks.fields.field import (
    FieldData,
    TaskFieldService,
)
from src.processes.services.tasks.selection import SelectionService
from src.processes.tests.fixtures import (
    create_test_account,
    create_test_admin,
    create_test_event,
    create_test_group,
    create_test_owner,
    create_test_template,
    create_test_user,
    create_test_workflow,
    create_test_dataset,
    create_test_fieldset_template,
)
from src.storage.models import Attachment
from src.storage.enums import SourceType, AccessType

UserModel = get_user_model()
pytestmark = pytest.mark.django_db


def test__get_selections_values__instance_template__ok():

    """instance_template is set — uses it as source"""

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    template = create_test_template(user=user, tasks_count=1)
    field_template = FieldTemplate.objects.create(
        task=template.tasks.first(),
        type=FieldType.RADIO,
        name='Radio field',
        api_name='radio-field-1',
        template=template,
        account=account,
    )
    selection_1 = FieldTemplateSelection.objects.create(
        value='option_1',
        field_template=field_template,
        template=template,
    )
    selection_2 = FieldTemplateSelection.objects.create(
        value='option_2',
        field_template=field_template,
        template=template,
    )
    service = TaskFieldService(user=user)
    service.instance_template = field_template

    # act
    result = service._get_selections_values()

    # assert
    assert result == {selection_1.value, selection_2.value}


def test__get_selections_values__instance__ok():

    """instance_template is not set — uses instance as source"""

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    workflow = create_test_workflow(user=user, tasks_count=1)
    task = workflow.tasks.get(number=1)
    task_field = TaskField.objects.create(
        task=task,
        type=FieldType.RADIO,
        api_name='radio-field-1',
        workflow=workflow,
        account=account,
    )
    selection_1 = FieldSelection.objects.create(
        field=task_field,
        value='option_1',
    )
    selection_2 = FieldSelection.objects.create(
        field=task_field,
        value='option_2',
    )
    service = TaskFieldService(instance=task_field, user=user)

    # act
    result = service._get_selections_values()

    # assert
    assert result == {selection_1.value, selection_2.value}


def test__get_selections_values__instance_template_dataset_id_set__ok():

    """dataset_id is not None — dataset items merged into values"""

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    dataset = create_test_dataset(account=account, items_count=1)
    dataset_item = dataset.items.get(order=1)
    template = create_test_template(user=user, tasks_count=1)
    field_template = FieldTemplate.objects.create(
        task=template.tasks.first(),
        type=FieldType.RADIO,
        name='Radio field',
        api_name='radio-field-1',
        template=template,
        account=account,
        dataset=dataset,
    )
    selection_value = 'selection 1'
    FieldTemplateSelection.objects.create(
        value=selection_value,
        field_template=field_template,
        template=template,
    )
    service = TaskFieldService(user=user)
    service.instance_template = field_template

    # act
    result = service._get_selections_values()

    # assert
    assert {selection_value, dataset_item.value} == result


def test__get_selections_values__instance_dataset_id_set__ok():

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    dataset = create_test_dataset(account=account, items_count=1)
    dataset_item = dataset.items.get(order=1)
    workflow = create_test_workflow(user=user, tasks_count=1)
    task = workflow.tasks.get(number=1)
    task_field = TaskField.objects.create(
        task=task,
        type=FieldType.RADIO,
        api_name='radio-field-1',
        workflow=workflow,
        account=account,
        dataset=dataset,
    )
    selection_1 = FieldSelection.objects.create(
        field=task_field,
        value='option_1',
    )
    selection_2 = FieldSelection.objects.create(
        field=task_field,
        value='option_2',
    )
    service = TaskFieldService(instance=task_field, user=user)

    # act
    result = service._get_selections_values()

    # assert
    assert result == {selection_1.value, selection_2.value, dataset_item.value}


def test_create_instance__task_field__ok(mocker):

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    template = create_test_template(user=user, tasks_count=1)
    dataset = create_test_dataset(account=account, items_count=0)
    field_template = FieldTemplate.objects.create(
        type=FieldType.FILE,
        name='Some file',
        description='Some description',
        api_name='some-api-name',
        order=11,
        task=template.tasks.get(number=1),
        template=template,
        is_required=True,
        account=user.account,
        dataset=dataset,
    )
    workflow = create_test_workflow(user=user, template=template)
    task = workflow.tasks.get(number=1)
    value = 'https://john.cena/john.cena'
    markdown_value = '[john.cena](https://john.cena/john.cena)'
    clear_value = 'https://clear-john.cena/john.cena'
    user_id = 123
    group_id = 321
    get_valid_value_mock = mocker.patch(
        'src.processes.services.tasks.fields.field.'
        'TaskFieldService._get_valid_value',
        return_value=FieldData(
            value=value,
            markdown_value=markdown_value,
            clear_value=clear_value,
            user_id=user_id,
            group_id=group_id,
        ),
    )
    raw_value = ['555']
    service = TaskFieldService(
        user=user,
    )

    # act
    service._create_instance(
        instance_template=field_template,
        value=raw_value,
        task_id=task.id,
        workflow_id=workflow.id,
    )

    # assert
    get_valid_value_mock.assert_called_once_with(raw_value)
    task_field = service.instance
    assert task_field.kickoff is None
    assert task_field.task == task
    assert task_field.type == field_template.type
    assert task_field.is_required == field_template.is_required
    assert task_field.name == field_template.name
    assert task_field.description == field_template.description
    assert task_field.api_name == field_template.api_name
    assert task_field.order == field_template.order
    assert task_field.value == value
    assert task_field.markdown_value == markdown_value
    assert task_field.clear_value == clear_value
    assert task_field.user_id == user_id
    assert task_field.group_id == group_id
    assert task_field.dataset == dataset


def test_create_instance__kickoff_field__ok(mocker):

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    template = create_test_template(user=user, tasks_count=1)
    dataset = create_test_dataset(account=account, items_count=0)
    field_template = FieldTemplate.objects.create(
        type=FieldType.TEXT,
        name='Some text',
        kickoff=template.kickoff_instance,
        template=template,
        account=user.account,
        dataset=dataset,
    )
    workflow = create_test_workflow(user=user, template=template)
    value = 'https://john.cena/john.cena'
    markdown_value = '[john.cena](https://john.cena/john.cena)'
    get_valid_value_mock = mocker.patch(
        'src.processes.services.tasks.fields.field.'
        'TaskFieldService._get_valid_value',
        return_value=FieldData(
            value=value,
            markdown_value=markdown_value,
        ),
    )
    raw_value = ['555']
    service = TaskFieldService(
        user=user,
    )

    # act
    service._create_instance(
        instance_template=field_template,
        value=raw_value,
        kickoff_id=workflow.kickoff_instance.id,
        workflow_id=workflow.id,
    )

    # assert
    get_valid_value_mock.assert_called_once_with(raw_value)
    task_field = service.instance
    assert task_field.task is None
    assert task_field.kickoff_id == workflow.kickoff_instance.id
    assert task_field.dataset == dataset


def test_create_instance__skip_value__ok(mocker):

    # arrange
    user = create_test_user()
    template = create_test_template(user, tasks_count=1)
    field_template = FieldTemplate.objects.create(
        type=FieldType.USER,
        name='Some user',
        kickoff=template.kickoff_instance,
        template=template,
        account=user.account,
    )
    workflow = create_test_workflow(user=user, template=template)
    task = workflow.tasks.get(number=1)
    value = 'https://john.cena/john.cena'
    markdown_value = '[john.cena](https://john.cena/john.cena)'
    clear_value = 'https://clear-john.cena/john.cena'
    user_id = 123
    group_id = 321
    get_valid_value_mock = mocker.patch(
        'src.processes.services.tasks.fields.field.'
        'TaskFieldService._get_valid_value',
        return_value=FieldData(
            value=value,
            markdown_value=markdown_value,
            clear_value=clear_value,
            user_id=user_id,
            group_id=group_id,
        ),
    )
    service = TaskFieldService(
        user=user,
    )

    # act
    service._create_instance(
        instance_template=field_template,
        task_id=task.id,
        workflow_id=workflow.id,
        skip_value=True,
    )

    # assert
    get_valid_value_mock.assert_not_called()
    task_field = service.instance
    assert task_field.value == ''
    assert task_field.clear_value is None
    assert task_field.markdown_value is None
    assert task_field.user_id is None
    assert task_field.group_id is None


def test_create_selections__ok(
    mocker,
):

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    template = create_test_template(user=user, tasks_count=1)
    template_task = template.tasks.first()
    field_template = FieldTemplate.objects.create(
        task=template_task,
        type=FieldType.CHECKBOX,
        name='Checkbox field',
        template=template,
        account=account,
    )
    selection_1 = FieldTemplateSelection.objects.create(
        value='value 1',
        field_template=field_template,
        template=template,
    )
    selection_2 = FieldTemplateSelection.objects.create(
        value='value 2',
        field_template=field_template,
        template=template,
    )
    workflow = create_test_workflow(user=user, template=template)
    task = workflow.tasks.get(number=1)
    task_field = TaskField.objects.create(
        task=task,
        api_name=field_template.api_name,
        is_required=field_template.is_required,
        type=field_template.type,
        workflow=workflow,
        account=account,
    )
    service = TaskFieldService(
        instance=task_field,
        user=user,
    )
    selection_service_init_mock = mocker.patch.object(
        SelectionService,
        attribute='__init__',
        return_value=None,
    )
    create_selection_mock = mocker.patch(
        'src.processes.services.tasks.fields.field.'
        'SelectionService.create',
    )

    # act
    service._create_selections(
        instance_template=field_template,
    )

    # assert
    selection_service_init_mock.assert_has_calls([
        mocker.call(user=user),
        mocker.call(user=user),
    ])
    create_selection_mock.assert_has_calls([
        mocker.call(
            instance_template=selection_1,
            field_id=task_field.id,
        ),
        mocker.call(
            instance_template=selection_2,
            field_id=task_field.id,
        ),
    ])


def test_create_selections__not_selection_template__skip(mocker):

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    template = create_test_template(user=user, tasks_count=1)
    template_task = template.tasks.first()
    field_template = FieldTemplate.objects.create(
        task=template_task,
        type=FieldType.CHECKBOX,
        name='Checkbox field',
        template=template,
        api_name='api-name-1',
        account=account,
    )
    workflow = create_test_workflow(user=user, template=template)
    task = workflow.tasks.get(number=1)
    task_field = TaskField.objects.create(
        task=task,
        api_name=field_template.api_name,
        is_required=field_template.is_required,
        type=field_template.type,
        workflow=workflow,
        account=account,
    )
    service = TaskFieldService(
        instance=task_field,
        user=user,
    )
    selection_service_init_mock = mocker.patch.object(
        SelectionService,
        attribute='__init__',
        return_value=None,
    )
    create_selection_mock = mocker.patch(
        'src.processes.services.tasks.fields.field.'
        'SelectionService.create',
    )

    # act
    service._create_selections(
        instance_template=field_template,
    )

    # assert
    selection_service_init_mock.assert_not_called()
    create_selection_mock.assert_not_called()


def test_link_new_attachments__not_attached__ok():

    # arrange
    user = create_test_user()
    workflow = create_test_workflow(user=user, tasks_count=1)
    task = workflow.tasks.get(number=1)
    task_field = TaskField.objects.create(
        task=task,
        api_name='api-name-1',
        type=FieldType.FILE,
        workflow=workflow,
        account=user.account,
    )
    service = TaskFieldService(
        instance=task_field,
        user=user,
    )

    # act
    file_ids = ['john_cena_file']
    service._link_new_attachments(markdown_values=file_ids)

    # assert
    attachment = Attachment.objects.get(file_id=file_ids[0])
    assert attachment.task == task
    assert attachment.workflow == workflow
    assert attachment.account == user.account


def test_link_new_attachments__create_multiple__ok():

    # arrange
    user = create_test_user()
    workflow = create_test_workflow(user=user, tasks_count=1)
    task = workflow.tasks.get(number=1)
    task_field = TaskField.objects.create(
        task=task,
        api_name='api-name-1',
        type=FieldType.FILE,
        workflow=workflow,
        account=user.account,
    )
    service = TaskFieldService(
        instance=task_field,
        user=user,
    )

    # act
    file_ids = ['file1', 'file2']
    service._link_new_attachments(markdown_values=file_ids)

    # assert
    attachments = Attachment.objects.filter(file_id__in=file_ids)
    assert attachments.count() == 2

    for attachment in attachments:
        assert attachment.task == task
        assert attachment.workflow == workflow
        assert attachment.account == user.account


def test_link_new_attachments__creates_new_attachments():

    # arrange
    user = create_test_user()
    workflow = create_test_workflow(user=user, tasks_count=1)
    task = workflow.tasks.get(number=1)
    task_field = TaskField.objects.create(
        task=task,
        api_name='api-name-1',
        type=FieldType.FILE,
        workflow=workflow,
        account=user.account,
    )

    service = TaskFieldService(
        instance=task_field,
        user=user,
    )

    # act
    file_ids = ['event_file_123.jpg']
    service._link_new_attachments(markdown_values=file_ids)

    # assert
    attachment = Attachment.objects.get(file_id=file_ids[0])
    assert attachment.task == task
    assert attachment.workflow == workflow
    assert attachment.account == user.account


def test_link_new_attachments__creates_for_current_account():

    # arrange
    create_test_account()
    user = create_test_user()
    workflow = create_test_workflow(user=user, tasks_count=1)
    task = workflow.tasks.get(number=1)
    task_field = TaskField.objects.create(
        task=task,
        api_name='api-name-1',
        type=FieldType.FILE,
        workflow=workflow,
        account=user.account,
    )
    service = TaskFieldService(
        instance=task_field,
        user=user,
    )

    # act
    file_ids = ['account_file_123.jpg']
    service._link_new_attachments(markdown_values=file_ids)

    # assert
    attachment = Attachment.objects.get(file_id=file_ids[0])
    assert attachment.account == user.account
    assert attachment.task == task
    assert attachment.workflow == workflow


def test_link_new_attachments__empty_list__no_attachments_created():

    # arrange
    user = create_test_user()
    workflow = create_test_workflow(user=user, tasks_count=1)
    task = workflow.tasks.get(number=1)
    task_field = TaskField.objects.create(
        task=task,
        api_name='api-name-1',
        type=FieldType.FILE,
        workflow=workflow,
        account=user.account,
    )
    service = TaskFieldService(
        instance=task_field,
        user=user,
    )

    # act
    service._link_new_attachments(markdown_values=[])

    # assert
    attachments_count = Attachment.objects.filter(
        task=task,
        workflow=workflow,
    ).count()
    assert attachments_count == 0


def test_link_new_attachments__existing_file_id__does_not_overwrite():

    # arrange
    user = create_test_user()
    workflow = create_test_workflow(user=user, tasks_count=1)
    task = workflow.tasks.get(number=1)
    field_a = TaskField.objects.create(
        task=task,
        api_name='file-field-a',
        type=FieldType.FILE,
        workflow=workflow,
        account=user.account,
    )
    field_b = TaskField.objects.create(
        task=task,
        api_name='file-field-b',
        type=FieldType.FILE,
        workflow=workflow,
        account=user.account,
    )
    service_a = TaskFieldService(instance=field_a, user=user)
    service_a._link_new_attachments(markdown_values=['shared_file_id'])
    attachment = Attachment.objects.get(file_id='shared_file_id')
    original_output_id = attachment.output_id
    original_task_id = attachment.task_id

    # act
    service_b = TaskFieldService(instance=field_b, user=user)
    service_b._link_new_attachments(markdown_values=['shared_file_id'])

    # assert
    attachment.refresh_from_db()
    assert attachment.output_id == original_output_id
    assert attachment.output == field_a
    assert attachment.task_id == original_task_id
    assert attachment.workflow == workflow


def test__link_new_attachments__ids_none__skip():

    """attachments_ids is None (default) — no update performed"""

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    workflow = create_test_workflow(user=user, tasks_count=1)
    task = workflow.tasks.get(number=1)
    task_field = TaskField.objects.create(
        task=task,
        api_name='api-name-1',
        type=FieldType.FILE,
        workflow=workflow,
        account=account,
    )
    attachment = Attachment.objects.create(
        file_id='test.jpg',
        account=account,
        source_type=SourceType.TASK,
        access_type=AccessType.RESTRICTED,
    )
    service = TaskFieldService(instance=task_field, user=user)

    # act
    service._link_new_attachments()

    # assert
    attachment.refresh_from_db()
    assert attachment.output_id is None
    assert attachment.workflow_id is None


def test__remove_unused_attachments__value_some_deleted__ok():

    """value is truthy, some ids removed — only deleted ids are removed"""

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    workflow = create_test_workflow(user=user, tasks_count=1)
    task = workflow.tasks.get(number=1)
    task_field = TaskField.objects.create(
        task=task,
        api_name='api-name-1',
        type=FieldType.FILE,
        workflow=workflow,
        account=account,
    )
    attachment_1 = Attachment.objects.create(
        file_id='keep.jpg',
        account=account,
        source_type=SourceType.TASK,
        access_type=AccessType.RESTRICTED,
        output=task_field,
        workflow=workflow,
    )
    attachment_2 = Attachment.objects.create(
        file_id='delete.jpg',
        account=account,
        source_type=SourceType.TASK,
        access_type=AccessType.RESTRICTED,
        output=task_field,
        workflow=workflow,
    )
    service = TaskFieldService(instance=task_field, user=user)
    markdown_values = [attachment_1.file_id]

    # act
    service._remove_unused_attachments(
        markdown_values=markdown_values,
    )

    # assert
    assert Attachment.objects.filter(id=attachment_1.id).exists()
    assert not Attachment.objects.filter(id=attachment_2.id).exists()


def test__remove_unused_attachments__value_none_deleted__ok():

    """value is truthy, no ids removed — nothing deleted"""

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    workflow = create_test_workflow(user=user, tasks_count=1)
    task = workflow.tasks.get(number=1)
    task_field = TaskField.objects.create(
        task=task,
        api_name='api-name-1',
        type=FieldType.FILE,
        workflow=workflow,
        account=account,
    )
    attachment_1 = Attachment.objects.create(
        file_id='keep.jpg',
        account=account,
        source_type=SourceType.TASK,
        access_type=AccessType.RESTRICTED,
        output=task_field,
    )
    service = TaskFieldService(instance=task_field, user=user)
    markdown_values = [attachment_1.file_id]

    # act
    service._remove_unused_attachments(
        markdown_values=markdown_values,
    )

    # assert
    assert Attachment.objects.filter(id=attachment_1.id).exists()


def test__remove_unused_attachments__no_value__ok():

    """value is falsy — all current attachments deleted"""

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    workflow = create_test_workflow(user=user, tasks_count=1)
    task = workflow.tasks.get(number=1)
    task_field = TaskField.objects.create(
        task=task,
        api_name='api-name-1',
        type=FieldType.FILE,
        workflow=workflow,
        account=account,
    )
    attachment_1 = Attachment.objects.create(
        file_id='delete.jpg',
        account=account,
        source_type=SourceType.TASK,
        access_type=AccessType.RESTRICTED,
        output=task_field,
        workflow=workflow,
    )
    service = TaskFieldService(instance=task_field, user=user)

    # act
    service._remove_unused_attachments(
        markdown_values=None,
    )

    # assert
    assert not Attachment.objects.filter(id=attachment_1.id).exists()


def test__remove_unused_attachments__no_value_no_attachments__ok():

    """value is falsy, no current attachments — nothing deleted"""

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    workflow = create_test_workflow(user=user, tasks_count=1)
    task = workflow.tasks.get(number=1)
    task_field = TaskField.objects.create(
        task=task,
        api_name='api-name-1',
        type=FieldType.FILE,
        workflow=workflow,
        account=account,
    )
    service = TaskFieldService(instance=task_field, user=user)

    # act
    service._remove_unused_attachments(
        markdown_values=None,
    )

    # assert
    assert not Attachment.objects.filter(
        output=task_field,
    ).exists()


def test__create_related__file_type_not_skip__ok(mocker):

    """type is FILE and skip_value is False — _link_new_attachments called"""

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    template = create_test_template(user=user, tasks_count=1)
    field_template = FieldTemplate.objects.create(
        task=template.tasks.first(),
        type=FieldType.FILE,
        name='File field',
        api_name='file-field-1',
        template=template,
        account=account,
    )
    workflow = create_test_workflow(user=user, template=template)
    task = workflow.tasks.get(number=1)
    task_field = TaskField.objects.create(
        task=task,
        api_name='file-field-1',
        type=FieldType.FILE,
        workflow=workflow,
        account=account,
    )
    link_new_attachments_mock = mocker.patch(
        'src.processes.services.tasks.fields.field.'
        'TaskFieldService._link_new_attachments',
    )
    create_selections_mock = mocker.patch(
        'src.processes.services.tasks.fields.field.'
        'TaskFieldService._create_selections',
    )
    create_rulesets_mock = mocker.patch(
        'src.processes.services.tasks.fields.field.'
        'TaskFieldService._create_rulesets',
    )
    service = TaskFieldService(instance=task_field, user=user)
    raw_value = ['123']

    # act
    service._create_related(
        instance_template=field_template,
        value=raw_value,
        skip_value=False,
    )

    # assert
    link_new_attachments_mock.assert_called_once_with(raw_value)
    create_selections_mock.assert_not_called()
    create_rulesets_mock.assert_called_once_with(
        field_template,
        value=raw_value,
        skip_value=False,
    )


def test__create_related__file_type_skip__skip(mocker):

    """type is FILE and skip_value is True — neither method called"""

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    template = create_test_template(user=user, tasks_count=1)
    field_template = FieldTemplate.objects.create(
        task=template.tasks.first(),
        type=FieldType.FILE,
        name='File field',
        api_name='file-field-1',
        template=template,
        account=account,
    )
    workflow = create_test_workflow(user=user, template=template)
    task = workflow.tasks.get(number=1)
    task_field = TaskField.objects.create(
        task=task,
        api_name='file-field-1',
        type=FieldType.FILE,
        workflow=workflow,
        account=account,
    )
    link_new_attachments_mock = mocker.patch(
        'src.processes.services.tasks.fields.field.'
        'TaskFieldService._link_new_attachments',
    )
    create_selections_mock = mocker.patch(
        'src.processes.services.tasks.fields.field.'
        'TaskFieldService._create_selections',
    )
    create_rulesets_mock = mocker.patch(
        'src.processes.services.tasks.fields.field.'
        'TaskFieldService._create_rulesets',
    )
    service = TaskFieldService(instance=task_field, user=user)

    # act
    service._create_related(
        instance_template=field_template,
        value=['123'],
        skip_value=True,
    )

    # assert
    link_new_attachments_mock.assert_not_called()
    create_selections_mock.assert_not_called()
    create_rulesets_mock.assert_called_once_with(
        field_template,
        value=['123'],
        skip_value=True,
    )


def test__create_related__selection_type__ok(mocker):

    """type is in TYPES_WITH_SELECTIONS — _create_selections called"""

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    template = create_test_template(user=user, tasks_count=1)
    field_template = FieldTemplate.objects.create(
        task=template.tasks.first(),
        type=FieldType.RADIO,
        name='Radio field',
        api_name='radio-field-1',
        template=template,
        account=account,
    )
    workflow = create_test_workflow(user=user, template=template)
    task = workflow.tasks.get(number=1)
    task_field = TaskField.objects.create(
        task=task,
        api_name='radio-field-1',
        type=FieldType.RADIO,
        workflow=workflow,
        account=account,
    )
    link_new_attachments_mock = mocker.patch(
        'src.processes.services.tasks.fields.field.'
        'TaskFieldService._link_new_attachments',
    )
    create_selections_mock = mocker.patch(
        'src.processes.services.tasks.fields.field.'
        'TaskFieldService._create_selections',
    )
    create_rulesets_mock = mocker.patch(
        'src.processes.services.tasks.fields.field.'
        'TaskFieldService._create_rulesets',
    )
    service = TaskFieldService(instance=task_field, user=user)

    # act
    service._create_related(
        instance_template=field_template,
    )

    # assert
    create_selections_mock.assert_called_once_with(field_template)
    link_new_attachments_mock.assert_not_called()
    create_rulesets_mock.assert_called_once_with(field_template)


def test__create_related__other_type__skip(mocker):

    """type is neither FILE nor selection type — neither method called"""

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    template = create_test_template(user=user, tasks_count=1)
    field_template = FieldTemplate.objects.create(
        task=template.tasks.first(),
        type=FieldType.STRING,
        name='String field',
        api_name='string-field-1',
        template=template,
        account=account,
    )
    workflow = create_test_workflow(user=user, template=template)
    task = workflow.tasks.get(number=1)
    task_field = TaskField.objects.create(
        task=task,
        api_name='string-field-1',
        type=FieldType.STRING,
        workflow=workflow,
        account=account,
    )
    link_new_attachments_mock = mocker.patch(
        'src.processes.services.tasks.fields.field.'
        'TaskFieldService._link_new_attachments',
    )
    create_selections_mock = mocker.patch(
        'src.processes.services.tasks.fields.field.'
        'TaskFieldService._create_selections',
    )
    create_rulesets_mock = mocker.patch(
        'src.processes.services.tasks.fields.field.'
        'TaskFieldService._create_rulesets',
    )
    service = TaskFieldService(instance=task_field, user=user)

    # act
    service._create_related(
        instance_template=field_template,
    )

    # assert
    link_new_attachments_mock.assert_not_called()
    create_selections_mock.assert_not_called()
    create_rulesets_mock.assert_called_once_with(field_template)


def test__create_related__with_rules__ok(mocker):

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    template = create_test_template(user=user, tasks_count=1)
    task_template = template.tasks.first()
    fieldset_template = create_test_fieldset_template(
        account=account,
        template=template,
        task=task_template,
        rule_operator=FieldSetRuleOperator.SUM_EQUAL,
    )
    field_template = fieldset_template.fields.first()
    ruleset_template = fieldset_template.rulesets.first()
    ruleset_template.fields.add(field_template)
    workflow = create_test_workflow(user=user, template=template)
    task = workflow.tasks.get(number=1)
    task_field = TaskField.objects.create(
        task=task,
        api_name='string-field-1',
        type=FieldType.STRING,
        workflow=workflow,
        account=account,
    )
    link_new_attachments_mock = mocker.patch(
        'src.processes.services.tasks.fields.field.'
        'TaskFieldService._link_new_attachments',
    )
    create_selections_mock = mocker.patch(
        'src.processes.services.tasks.fields.field.'
        'TaskFieldService._create_selections',
    )
    create_rulesets_mock = mocker.patch(
        'src.processes.services.tasks.fields.field.'
        'TaskFieldService._create_rulesets',
    )
    service = TaskFieldService(instance=task_field, user=user)
    kwargs = {'some': 'data'}

    # act
    service._create_related(
        instance_template=field_template,
        **kwargs,
    )

    # assert
    link_new_attachments_mock.assert_not_called()
    create_selections_mock.assert_not_called()
    create_rulesets_mock.assert_called_once_with(field_template, **kwargs)


def test_partial_update__ok(mocker):

    # arrange
    user = create_test_user()
    workflow = create_test_workflow(user=user)
    task = workflow.tasks.get(number=1)
    task_field = TaskField.objects.create(
        task=task,
        api_name='api-name-1',
        is_required=True,
        type=FieldType.NUMBER,
        workflow=workflow,
        account=user.account,
    )
    value = 'value'
    clear_value = 'clear value'
    markdown_value = 'markdown value'
    user_id = 123
    group_id = 321
    get_valid_value_mock = mocker.patch(
        'src.processes.services.tasks.fields.field.'
        'TaskFieldService._get_valid_value',
        return_value=FieldData(
            value=value,
            markdown_value=markdown_value,
            clear_value=clear_value,
            user_id=user_id,
            group_id=group_id,
        ),
    )
    link_new_attachments_mock = mocker.patch(
        'src.processes.services.tasks.fields.field.'
        'TaskFieldService._link_new_attachments',
    )
    service = TaskFieldService(
        instance=task_field,
        user=user,
    )
    raw_value = 'raw value'

    # act
    service.partial_update(value=raw_value)

    # assert
    get_valid_value_mock.assert_called_once_with(
        raw_value=raw_value,
    )
    link_new_attachments_mock.assert_not_called()
    task_field.refresh_from_db()
    assert task_field.value == value
    assert task_field.markdown_value == markdown_value
    assert task_field.clear_value == clear_value
    assert task_field.user_id == user_id
    assert task_field.group_id == group_id


def test_partial_update__type_file__ok(mocker):

    # arrange
    user = create_test_user()
    workflow = create_test_workflow(user=user)
    task = workflow.tasks.get(number=1)
    task_field = TaskField.objects.create(
        task=task,
        api_name='api-name-1',
        is_required=True,
        type=FieldType.FILE,
        workflow=workflow,
        account=user.account,
    )
    deleted_attachment = Attachment.objects.create(
        file_id='deleted_file_123.png',
        account=user.account,
        source_type=SourceType.TASK,
        access_type=AccessType.RESTRICTED,
        task=task,
        workflow=workflow,
        output=task_field,
    )
    value = 'new_file_456.jpg'
    clear_value = 'new_file_456.jpg'
    markdown_value = 'File: new_file_456.jpg'
    get_valid_value_mock = mocker.patch(
        'src.processes.services.tasks.fields.field.'
        'TaskFieldService._get_valid_value',
        return_value=FieldData(
            value=value,
            markdown_value=markdown_value,
            clear_value=clear_value,
        ),
    )
    link_new_attachments_mock = mocker.patch(
        'src.processes.services.tasks.fields.field.'
        'TaskFieldService._link_new_attachments',
    )

    service = TaskFieldService(
        instance=task_field,
        user=user,
    )
    raw_value = ['new_file_456.jpg']

    # act
    service.partial_update(value=raw_value)

    # assert
    get_valid_value_mock.assert_called_once_with(
        raw_value=raw_value,
    )
    assert not Attachment.objects.filter(id=deleted_attachment.id).exists()
    link_new_attachments_mock.assert_called_once_with(raw_value)
    task_field.refresh_from_db()
    assert task_field.value == value
    assert task_field.markdown_value == markdown_value
    assert task_field.clear_value == clear_value
    assert task_field.user_id is None
    assert task_field.group_id is None


def test_partial_update__type_file_null_value__ok(mocker):

    # arrange
    value = ''
    markdown_value = ''
    clear_value = ''
    user = create_test_user()
    workflow = create_test_workflow(user=user)
    task = workflow.tasks.get(number=1)
    task_field = TaskField.objects.create(
        task=task,
        api_name='api-name-1',
        is_required=True,
        type=FieldType.FILE,
        workflow=workflow,
        account=user.account,
    )
    deleted_attachment = Attachment.objects.create(
        file_id='deleted_null_file_123.png',
        account=user.account,
        source_type=SourceType.TASK,
        access_type=AccessType.RESTRICTED,
        task=task,
        workflow=workflow,
        output=task_field,
    )
    service = TaskFieldService(
        instance=task_field,
        user=user,
    )
    raw_value = None

    get_valid_value_mock = mocker.patch(
        'src.processes.services.tasks.fields.field.'
        'TaskFieldService._get_valid_value',
        return_value=FieldData(
            value=value,
            markdown_value=markdown_value,
            clear_value=clear_value,
        ),
    )

    link_new_attachments_mock = mocker.patch(
        'src.processes.services.tasks.fields.field.'
        'TaskFieldService._link_new_attachments',
    )

    # act
    service.partial_update(value=raw_value)

    # assert
    get_valid_value_mock.assert_called_once_with(
        raw_value=raw_value,
    )
    assert not Attachment.objects.filter(id=deleted_attachment.id).exists()
    link_new_attachments_mock.assert_called_once_with(raw_value)
    task_field.refresh_from_db()
    assert task_field.value == value
    assert task_field.markdown_value == markdown_value
    assert task_field.clear_value == clear_value
    assert task_field.user_id is None
    assert task_field.group_id is None


def test_remove_unused_attachments__event_linked_attachment_preserved(
    mocker,
):
    """
    Attachment with both output (field) and event set must NOT be deleted.

    Without event__isnull=True in filter_kwargs such attachment would be
    selected and deleted when field is cleared. With event__isnull=True
    it is excluded and preserved (consistency refresh_attachments_for_text).
    """
    # arrange
    user = create_test_user()
    workflow = create_test_workflow(user=user)
    task = workflow.tasks.get(number=1)
    task_field = TaskField.objects.create(
        task=task,
        api_name='api-name-1',
        is_required=True,
        type=FieldType.FILE,
        workflow=workflow,
        account=user.account,
    )
    comment_event = create_test_event(
        workflow=workflow,
        user=user,
        type_event=WorkflowEventType.COMMENT,
    )
    attachment_linked_to_event = Attachment.objects.create(
        file_id='event_and_field_file.png',
        account=user.account,
        source_type=SourceType.TASK,
        access_type=AccessType.RESTRICTED,
        task=task,
        workflow=workflow,
        output=task_field,
        event=comment_event,
    )
    get_valid_value_mock = mocker.patch(
        'src.processes.services.tasks.fields.field.'
        'TaskFieldService._get_valid_value',
        return_value=FieldData(
            value='',
            markdown_value='',
            clear_value='',
        ),
    )
    link_new_mock = mocker.patch(
        'src.processes.services.tasks.fields.field.'
        'TaskFieldService._link_new_attachments',
    )
    create_selections_mock = mocker.patch(
        'src.processes.services.tasks.fields.field.'
        'TaskFieldService._create_selections',
    )
    service = TaskFieldService(
        instance=task_field,
        user=user,
    )

    # act
    service.partial_update(value=None)

    # assert
    get_valid_value_mock.assert_called_once()
    assert Attachment.objects.filter(
        id=attachment_linked_to_event.id,
    ).exists()
    link_new_mock.assert_called_once_with(None)
    create_selections_mock.assert_not_called()


def test_remove_unused_attachments__field_only_attachment_deleted(mocker):
    """
    Attachment with output=field and event=null is deleted when field cleared.

    Normal case: only field-level attachments are considered for removal.
    """
    # arrange
    user = create_test_user()
    workflow = create_test_workflow(user=user)
    task = workflow.tasks.get(number=1)
    task_field = TaskField.objects.create(
        task=task,
        api_name='api-name-2',
        is_required=False,
        type=FieldType.FILE,
        workflow=workflow,
        account=user.account,
    )
    field_only_attachment = Attachment.objects.create(
        file_id='field_only_file.png',
        account=user.account,
        source_type=SourceType.TASK,
        access_type=AccessType.RESTRICTED,
        task=task,
        workflow=workflow,
        output=task_field,
        event=None,
    )
    get_valid_value_mock = mocker.patch(
        'src.processes.services.tasks.fields.field.'
        'TaskFieldService._get_valid_value',
        return_value=FieldData(
            value='',
            markdown_value='',
            clear_value='',
        ),
    )
    link_new_mock = mocker.patch(
        'src.processes.services.tasks.fields.field.'
        'TaskFieldService._link_new_attachments',
    )
    create_selections_mock = mocker.patch(
        'src.processes.services.tasks.fields.field.'
        'TaskFieldService._create_selections',
    )
    service = TaskFieldService(
        instance=task_field,
        user=user,
    )

    # act
    service.partial_update(value=None)

    # assert
    get_valid_value_mock.assert_called_once()
    assert not Attachment.objects.filter(
        id=field_only_attachment.id,
    ).exists()
    link_new_mock.assert_called_once_with(None)
    create_selections_mock.assert_not_called()


def test_remove_unused_attachments__comment_attachment_unchanged(mocker):
    """
    Comment attachment (output=null, event set) is out of scope for field.

    Updating/clearing the field must not delete attachments linked to events.
    """
    # arrange
    user = create_test_user()
    workflow = create_test_workflow(user=user)
    task = workflow.tasks.get(number=1)
    task_field = TaskField.objects.create(
        task=task,
        api_name='api-name-3',
        is_required=False,
        type=FieldType.FILE,
        workflow=workflow,
        account=user.account,
    )
    comment_event = create_test_event(
        workflow=workflow,
        user=user,
        type_event=WorkflowEventType.COMMENT,
    )
    comment_attachment = Attachment.objects.create(
        file_id='comment_only_file.png',
        account=user.account,
        source_type=SourceType.TASK,
        access_type=AccessType.RESTRICTED,
        task=task,
        workflow=workflow,
        output=None,
        event=comment_event,
    )
    get_valid_value_mock = mocker.patch(
        'src.processes.services.tasks.fields.field.'
        'TaskFieldService._get_valid_value',
        return_value=FieldData(
            value='',
            markdown_value='',
            clear_value='',
        ),
    )
    link_new_mock = mocker.patch(
        'src.processes.services.tasks.fields.field.'
        'TaskFieldService._link_new_attachments',
    )
    service = TaskFieldService(
        instance=task_field,
        user=user,
    )

    # act
    service.partial_update(value=None)

    # assert
    get_valid_value_mock.assert_called_once()
    assert Attachment.objects.filter(id=comment_attachment.id).exists()
    link_new_mock.assert_called_once_with(None)


def test__partial_update__no_value_kwarg__ok(mocker):

    """value not provided in kwargs — defaults to None"""

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    workflow = create_test_workflow(user=user, tasks_count=1)
    task = workflow.tasks.get(number=1)
    task_field = TaskField.objects.create(
        task=task,
        api_name='api-name-1',
        type=FieldType.STRING,
        workflow=workflow,
        account=account,
    )
    get_valid_value_mock = mocker.patch(
        'src.processes.services.tasks.fields.field.'
        'TaskFieldService._get_valid_value',
        return_value=FieldData(),
    )
    remove_unused_attachments_mock = mocker.patch(
        'src.processes.services.tasks.fields.field.'
        'TaskFieldService._remove_unused_attachments',
    )
    link_new_attachments_mock = mocker.patch(
        'src.processes.services.tasks.fields.field.'
        'TaskFieldService._link_new_attachments',
    )
    service = TaskFieldService(instance=task_field, user=user)

    # act
    service.partial_update()

    # assert
    get_valid_value_mock.assert_called_once_with(
        raw_value=None,
    )
    remove_unused_attachments_mock.assert_not_called()
    link_new_attachments_mock.assert_not_called()


@pytest.mark.parametrize('raw_value', (0, 176516132789, 176516132.00000123))
def test_get_valid_number_value__valid_value__ok(raw_value):

    # arrange
    user = create_test_user()
    service = TaskFieldService(user=user)

    # act
    field_data = service._get_valid_number_value(raw_value=raw_value)

    # assert
    assert field_data.value == raw_value
    assert field_data.markdown_value == raw_value
    assert field_data.clear_value == raw_value


@pytest.mark.parametrize('raw_value', (None, '1,2', '1a'))
def test_get_valid_number_value__invalid_value__raise_exception(raw_value):

    # arrange
    user = create_test_user()
    workflow = create_test_workflow(user=user)
    task = workflow.tasks.get(number=1)
    field_api_name = 'api-name-1'
    task_field = TaskField.objects.create(
        task=task,
        api_name=field_api_name,
        type=FieldType.NUMBER,
        workflow=workflow,
        account=user.account,
    )
    service = TaskFieldService(instance=task_field)
    raw_value = None

    # act
    with pytest.raises(TaskFieldException) as ex:
        service._get_valid_number_value(raw_value=raw_value)

    # assert
    assert ex.value.message == messages.MSG_PW_0084
    assert ex.value.api_name == field_api_name


def test_get_valid_string_value__ok(mocker):

    # arrange
    user = create_test_user()
    service = TaskFieldService(user=user)
    raw_value = 'text 123'
    clear_value = 'clear value'
    clear_markdown_mock = mocker.patch(
        'src.processes.services.tasks.fields.field.'
        'MarkdownService.clear',
        return_value=clear_value,
    )

    # act
    field_data = service._get_valid_string_value(raw_value=raw_value)

    # assert
    assert field_data.value == raw_value
    assert field_data.markdown_value == raw_value
    assert field_data.clear_value == clear_value
    clear_markdown_mock.assert_called_once_with(raw_value)


@pytest.mark.parametrize('raw_value', (None, 0, []))
def test_get_valid_string_value__invalid_value__raise_exception(
    mocker,
    raw_value,
):

    # arrange
    user = create_test_user()
    workflow = create_test_workflow(user=user)
    task = workflow.tasks.get(number=1)
    field_api_name = 'api-name-1'
    task_field = TaskField.objects.create(
        task=task,
        api_name=field_api_name,
        type=FieldType.STRING,
        workflow=workflow,
        account=user.account,
    )
    service = TaskFieldService(instance=task_field)
    clear_markdown_mock = mocker.patch(
        'src.processes.services.tasks.fields.field.'
        'MarkdownService.clear',
    )

    # act
    with pytest.raises(TaskFieldException) as ex:
        service._get_valid_string_value(raw_value=raw_value)

    # assert
    assert ex.value.message == messages.MSG_PW_0025
    assert ex.value.api_name == field_api_name
    clear_markdown_mock.assert_not_called()


def test_get_valid_string_value__over_limit__raise_exception():

    # arrange
    user = create_test_user()
    workflow = create_test_workflow(user=user)
    task = workflow.tasks.get(number=1)
    field_api_name = 'api-name-1'
    task_field = TaskField.objects.create(
        task=task,
        api_name=field_api_name,
        type=FieldType.STRING,
        workflow=workflow,
        account=user.account,
    )
    service = TaskFieldService(instance=task_field)
    raw_value = 's' * (TaskFieldService.STRING_LENGTH + 1)

    # act
    with pytest.raises(TaskFieldException) as ex:
        service._get_valid_string_value(raw_value=raw_value)

    # assert
    assert ex.value.message == messages.MSG_PW_0026(
        TaskFieldService.STRING_LENGTH,
    )
    assert ex.value.api_name == field_api_name


def test_get_valid_text_value__ok(mocker):

    # arrange
    user = create_test_user()
    service = TaskFieldService(user=user)
    raw_value = 'text 123'
    clear_value = 'clear value'
    clear_markdown_mock = mocker.patch(
        'src.processes.services.tasks.fields.field.'
        'MarkdownService.clear',
        return_value=clear_value,
    )

    # act
    field_data = service._get_valid_text_value(raw_value=raw_value)

    # assert
    assert field_data.value == raw_value
    assert field_data.markdown_value == raw_value
    assert field_data.clear_value == clear_value
    clear_markdown_mock.assert_called_once_with(raw_value)


@pytest.mark.parametrize('raw_value', (None, 0, []))
def test_get_valid_text_value__invalid_value__raise_exception(
    mocker,
    raw_value,
):

    # arrange
    user = create_test_user()
    workflow = create_test_workflow(user=user)
    task = workflow.tasks.get(number=1)
    field_api_name = 'api-name-1'
    task_field = TaskField.objects.create(
        task=task,
        api_name=field_api_name,
        type=FieldType.TEXT,
        workflow=workflow,
        account=user.account,
    )
    service = TaskFieldService(instance=task_field)
    clear_markdown_mock = mocker.patch(
        'src.processes.services.tasks.fields.field.'
        'MarkdownService.clear',
    )

    # act
    with pytest.raises(TaskFieldException) as ex:
        service._get_valid_text_value(raw_value=raw_value)

    # assert
    assert ex.value.message == messages.MSG_PW_0025
    assert ex.value.api_name == field_api_name
    clear_markdown_mock.assert_not_called()


def test_get_valid_dropdown_value__ok(mocker):

    # arrange
    service = TaskFieldService()
    raw_value = 'api_name'
    result_mock = mocker.Mock()
    get_valid_radio_value_mock = mocker.patch(
        'src.processes.services.tasks.fields.field.'
        'TaskFieldService._get_valid_radio_value',
        return_value=result_mock,
    )

    # act
    field_data = service._get_valid_dropdown_value(raw_value)

    # assert
    assert field_data == result_mock
    get_valid_radio_value_mock.assert_called_once_with(raw_value)


def test_get_valid_radio_value__ok(mocker):

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    workflow = create_test_workflow(user=user, tasks_count=1)
    task = workflow.tasks.get(number=1)
    task_field = TaskField.objects.create(
        task=task,
        type=FieldType.RADIO,
        workflow=workflow,
        account=user.account,
    )
    value_1 = 'second option'
    value_2 = 'first option'
    raw_value = value_1
    allowed_values = {value_1, value_2}
    get_selections_valid_values_mock = mocker.patch(
        'src.processes.services.tasks.fields.field.'
        'TaskFieldService._get_selections_values',
        return_value=allowed_values,
    )
    clear_value = 'clear value'
    clear_markdown_mock = mocker.patch(
        'src.processes.services.tasks.fields.field.'
        'MarkdownService.clear',
        return_value=clear_value,
    )
    service = TaskFieldService(instance=task_field)

    # act
    field_data = service._get_valid_radio_value(raw_value)

    # assert
    assert field_data.value == value_1
    assert field_data.markdown_value == value_1
    assert field_data.clear_value == clear_value
    get_selections_valid_values_mock.assert_called_once_with()
    clear_markdown_mock.assert_called_once_with(value_1)


@pytest.mark.parametrize('raw_value', ([], 3, None))
def test_get_valid_radio_value__not_string__raise_exception(raw_value, mocker):

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    workflow = create_test_workflow(user=user, tasks_count=1)
    task = workflow.tasks.get(number=1)
    task_field = TaskField.objects.create(
        task=task,
        api_name='api-name-1',
        type=FieldType.RADIO,
        workflow=workflow,
        account=user.account,
    )
    get_selections_valid_values_mock = mocker.patch(
        'src.processes.services.tasks.fields.field.'
        'TaskFieldService._get_selections_values',
    )
    service = TaskFieldService(instance=task_field)

    # act
    with pytest.raises(TaskFieldException) as ex:
        service._get_valid_radio_value(raw_value)

    # assert
    assert ex.value.message == messages.MSG_PW_0028
    assert ex.value.api_name == task_field.api_name
    get_selections_valid_values_mock.assert_not_called()


def test_get_valid_radio_value__not_exists_selection__raise_exception(mocker):

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    workflow = create_test_workflow(user=user, tasks_count=1)
    task = workflow.tasks.get(number=1)
    task_field = TaskField.objects.create(
        task=task,
        api_name='api-name-1',
        type=FieldType.RADIO,
        workflow=workflow,
        account=user.account,
    )
    value_1 = 'second option'
    value_2 = 'first option'
    allowed_values = {value_1, value_2}
    get_selections_valid_values_mock = mocker.patch(
        'src.processes.services.tasks.fields.field.'
        'TaskFieldService._get_selections_values',
        return_value=allowed_values,
    )
    service = TaskFieldService(instance=task_field)

    # act
    with pytest.raises(TaskFieldException) as ex:
        service._get_valid_radio_value('12352')

    # assert
    assert ex.value.message == messages.MSG_PW_0028
    assert ex.value.api_name == task_field.api_name
    get_selections_valid_values_mock.assert_called_once_with()


def test_get_valid_checkbox_value__one_value__ok(mocker):

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    workflow = create_test_workflow(user=user, tasks_count=1)
    task = workflow.tasks.get(number=1)
    task_field = TaskField.objects.create(
        task=task,
        type=FieldType.CHECKBOX,
        workflow=workflow,
        account=user.account,
    )
    value_1 = 'second option'
    value_2 = 'first option'
    raw_value = [value_1]
    allowed_values = {value_1, value_2}
    get_selections_valid_values_mock = mocker.patch(
        'src.processes.services.tasks.fields.field.'
        'TaskFieldService._get_selections_values',
        return_value=allowed_values,
    )
    clear_value = 'clear value'
    clear_markdown_mock = mocker.patch(
        'src.processes.services.tasks.fields.field.'
        'MarkdownService.clear',
        return_value=clear_value,
    )
    service = TaskFieldService(instance=task_field)

    # act
    field_data = service._get_valid_checkbox_value(raw_value)

    # assert
    assert field_data.value == value_1
    assert field_data.markdown_value == value_1
    assert field_data.clear_value == clear_value
    get_selections_valid_values_mock.assert_called_once_with()
    clear_markdown_mock.assert_called_once_with(value_1)


def test_get_valid_checkbox_value__many_values__ok(mocker):

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    workflow = create_test_workflow(user=user, tasks_count=1)
    task = workflow.tasks.get(number=1)
    task_field = TaskField.objects.create(
        task=task,
        type=FieldType.CHECKBOX,
        workflow=workflow,
        account=user.account,
    )
    value_1 = 'second option'
    value_2 = 'first option'
    raw_value = [value_1, value_2]
    value = f'{value_1}, {value_2}'
    allowed_values = {value_1, value_2}
    get_selections_valid_values_mock = mocker.patch(
        'src.processes.services.tasks.fields.field.'
        'TaskFieldService._get_selections_values',
        return_value=allowed_values,
    )
    clear_value = 'clear value'
    clear_markdown_mock = mocker.patch(
        'src.processes.services.tasks.fields.field.'
        'MarkdownService.clear',
        return_value=clear_value,
    )
    service = TaskFieldService(instance=task_field)

    # act
    field_data = service._get_valid_checkbox_value(raw_value)

    # assert
    assert field_data.value == value
    assert field_data.markdown_value == value
    assert field_data.clear_value == clear_value
    get_selections_valid_values_mock.assert_called_once_with()
    clear_markdown_mock.assert_called_once_with(value)


@override_settings(FILE_SERVICE_HOST_PATH='example.com')
def test__get_valid_checkbox_value__not_list__raise_exception(mocker):

    """raw_value is not a list — raises TaskFieldException"""

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    workflow = create_test_workflow(user=user, tasks_count=1)
    task = workflow.tasks.get(number=1)
    task_field = TaskField.objects.create(
        task=task,
        api_name='api-name-1',
        type=FieldType.CHECKBOX,
        workflow=workflow,
        account=account,
    )
    get_selections_values_mock = mocker.patch(
        'src.processes.services.tasks.fields.field.'
        'TaskFieldService._get_selections_values',
    )
    service = TaskFieldService(instance=task_field, user=user)
    raw_value = 'not_a_list'

    # act
    with pytest.raises(TaskFieldException) as ex:
        service._get_valid_checkbox_value(raw_value)

    # assert
    assert ex.value.message == messages.MSG_PW_0029
    assert ex.value.api_name == task_field.api_name
    get_selections_values_mock.assert_not_called()


def test__get_valid_checkbox_value__element_not_str__raise_exception(mocker):

    """List contains a non-string element — raises TaskFieldException"""

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    workflow = create_test_workflow(user=user, tasks_count=1)
    task = workflow.tasks.get(number=1)
    task_field = TaskField.objects.create(
        task=task,
        api_name='api-name-1',
        type=FieldType.CHECKBOX,
        workflow=workflow,
        account=account,
    )
    get_selections_values_mock = mocker.patch(
        'src.processes.services.tasks.fields.field.'
        'TaskFieldService._get_selections_values',
    )
    service = TaskFieldService(instance=task_field, user=user)
    raw_value = ['valid_option', 123]

    # act
    with pytest.raises(TaskFieldException) as ex:
        service._get_valid_checkbox_value(raw_value)

    # assert
    assert ex.value.message == messages.MSG_PW_0030
    assert ex.value.api_name == task_field.api_name
    get_selections_values_mock.assert_not_called()


def test__get_valid_checkbox_value__not_in_allowed__raise_exception(mocker):

    """List values not subset of allowed — raises TaskFieldException"""

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    workflow = create_test_workflow(user=user, tasks_count=1)
    task = workflow.tasks.get(number=1)
    task_field = TaskField.objects.create(
        task=task,
        api_name='api-name-1',
        type=FieldType.CHECKBOX,
        workflow=workflow,
        account=account,
    )
    allowed_values = {'allowed_1', 'allowed_2'}
    get_selections_values_mock = mocker.patch(
        'src.processes.services.tasks.fields.field.'
        'TaskFieldService._get_selections_values',
        return_value=allowed_values,
    )
    service = TaskFieldService(instance=task_field, user=user)
    raw_value = ['allowed_1', 'not_allowed_value']

    # act
    with pytest.raises(TaskFieldException) as ex:
        service._get_valid_checkbox_value(raw_value=raw_value)

    # assert
    assert ex.value.message == messages.MSG_PW_0031
    assert ex.value.api_name == task_field.api_name
    get_selections_values_mock.assert_called_once_with()


@override_settings(FILE_SERVICE_HOST_PATH='example.com')
def test_get_valid_file_value__one_file__ok():

    # arrange
    user = create_test_owner()
    workflow = create_test_workflow(user=user, tasks_count=1)
    task = workflow.tasks.get(number=1)
    field = TaskField.objects.create(
        task=task,
        api_name='api-name-1',
        type=FieldType.FILE,
        workflow=workflow,
        account=user.account,
    )
    value = 'abc123def456ghi789'
    full_url = f'https://example.com/{value}'
    service = TaskFieldService(user=user, instance=field)
    file_id = f'[doc]({full_url})'
    raw_value = [file_id]

    # act
    field_data = service._get_valid_file_value(raw_value=raw_value)

    # assert
    assert field_data.value == full_url
    assert field_data.markdown_value == file_id
    assert field_data.clear_value == full_url


@override_settings(FILE_SERVICE_HOST_PATH='example.com')
def test_get_valid_file_value__multiple_files__ok():

    # arrange
    user = create_test_owner()
    workflow = create_test_workflow(user=user, tasks_count=1)
    task = workflow.tasks.get(number=1)
    field = TaskField.objects.create(
        task=task,
        api_name='api-name-1',
        type=FieldType.FILE,
        workflow=workflow,
        account=user.account,
    )
    service = TaskFieldService(user=user, instance=field)
    value = 'abc123def456ghi789'
    value_2 = 'abc123def456ghi7890'
    url_1 = f'https://example.com/{value}'
    url_2 = f'https://example.com/{value_2}'
    file_ids = [
        f'[doc]({url_1})',
        f'[doc2]({url_2})',
    ]
    raw_value = file_ids

    # act
    field_data = service._get_valid_file_value(raw_value=raw_value)

    # assert
    assert field_data.value == f'{url_1}, {url_2}'
    assert field_data.markdown_value == ', '.join(file_ids)
    assert field_data.clear_value == f'{url_1}, {url_2}'


def test_get_valid_file_value__empty_list__empty_result():

    # arrange
    user = create_test_owner()
    workflow = create_test_workflow(user=user, tasks_count=1)
    task = workflow.tasks.get(number=1)
    field = TaskField.objects.create(
        task=task,
        api_name='api-name-1',
        type=FieldType.FILE,
        workflow=workflow,
        account=user.account,
    )
    service = TaskFieldService(user=user, instance=field)
    raw_value = []

    # act
    field_data = service._get_valid_file_value(raw_value=raw_value)

    # assert
    assert field_data.value == ''
    assert field_data.markdown_value == ''
    assert field_data.clear_value == ''


def test_get_valid_file_value__not_list__raise_exception():

    # arrange
    user = create_test_owner()
    workflow = create_test_workflow(user=user, tasks_count=1)
    task = workflow.tasks.get(number=1)
    task_field = TaskField.objects.create(
        task=task,
        api_name='api-name-1',
        type=FieldType.FILE,
        workflow=workflow,
        account=user.account,
    )

    service = TaskFieldService(
        instance=task_field,
        user=user,
    )

    # act
    with pytest.raises(TaskFieldException) as ex:
        service._get_valid_file_value(
            raw_value='not_a_list',
        )

    # assert
    assert ex.value.message == messages.MSG_PW_0036
    assert ex.value.api_name == task_field.api_name


@override_settings(FILE_SERVICE_HOST_PATH='example.com')
def test_get_valid_file_value__external_domain_link__raise_exception():

    # arrange
    user = create_test_owner()
    workflow = create_test_workflow(user=user, tasks_count=1)
    task = workflow.tasks.get(number=1)
    field = TaskField.objects.create(
        task=task,
        api_name='api-name-1',
        type=FieldType.FILE,
        workflow=workflow,
        account=user.account,
    )
    service = TaskFieldService(user=user, instance=field)
    raw_value = ['[x](https://other.com/id12345678)']

    # act
    with pytest.raises(TaskFieldException) as ex:
        service._get_valid_file_value(raw_value=raw_value)

    # assert
    assert ex.value.message == messages.MSG_PW_0036
    assert ex.value.api_name == field.api_name


@override_settings(FILE_SERVICE_HOST_PATH='example.com')
def test_get_valid_file_value__invalid_attach_id__raise_exception():

    # arrange
    user = create_test_owner()
    workflow = create_test_workflow(user=user, tasks_count=1)
    task = workflow.tasks.get(number=1)
    task_field = TaskField.objects.create(
        task=task,
        api_name='api-name-1',
        type=FieldType.FILE,
        workflow=workflow,
        account=user.account,
    )
    service = TaskFieldService(instance=task_field)

    # act
    with pytest.raises(TaskFieldException) as ex:
        service._get_valid_file_value(raw_value=['abc'])

    # assert
    assert ex.value.message == messages.MSG_PW_0036
    assert ex.value.api_name == task_field.api_name


def test_get_valid_file_value__incorrect_attachments_count__raise_exception():

    # arrange
    user = create_test_owner()
    workflow = create_test_workflow(user=user, tasks_count=1)
    task = workflow.tasks.get(number=1)
    task_field = TaskField.objects.create(
        task=task,
        api_name='api-name-1',
        type=FieldType.FILE,
        workflow=workflow,
        account=user.account,
    )
    service = TaskFieldService(instance=task_field)
    raw_value = None

    # act
    with pytest.raises(TaskFieldException) as ex:
        service._get_valid_file_value(raw_value=raw_value)

    # assert
    assert ex.value.message == messages.MSG_PW_0036
    assert ex.value.api_name == task_field.api_name


def test_get_valid_user_value__ok():

    # arrange
    account = create_test_account()
    account_owner = create_test_owner(account=account)
    user = create_test_admin(account=account)

    service = TaskFieldService(user=account_owner)
    raw_value = str(user.email)
    user_name = f'{user.first_name} {user.last_name}'

    # act
    field_data = service._get_valid_user_value(raw_value=raw_value)

    # assert
    assert field_data.value == user_name
    assert field_data.markdown_value == user_name
    assert field_data.clear_value == user_name
    assert field_data.user_id == user.id
    assert field_data.group_id is None


@pytest.mark.parametrize('raw_value', (None, 'a1', []))
def test_get_valid_user_value__invalid_value__raise_exception(raw_value):

    # arrange
    account = create_test_account()
    account_owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=account_owner)
    task = workflow.tasks.get(number=1)
    field_api_name = 'api-name-1'
    task_field = TaskField.objects.create(
        task=task,
        api_name=field_api_name,
        type=FieldType.USER,
        workflow=workflow,
        account=account_owner.account,
    )
    service = TaskFieldService(
        user=account_owner,
        instance=task_field,
    )

    # act
    with pytest.raises(TaskFieldException) as ex:
        service._get_valid_user_value(raw_value=raw_value)

    # assert
    assert ex.value.message == messages.MSG_PW_0090
    assert ex.value.api_name == field_api_name


@pytest.mark.parametrize('raw_value', (176516132, 176516132.00))
def test_get_valid_date_value__valid_value__ok(raw_value):

    # arrange
    user = create_test_user()
    service = TaskFieldService(user=user)
    user_fmt_value = 'Aug 06, 1975, 12:15AM'

    # act
    field_data = service._get_valid_date_value(raw_value=raw_value)

    # assert
    assert field_data.value == str(raw_value)
    assert field_data.markdown_value == user_fmt_value
    assert field_data.clear_value == user_fmt_value


@pytest.mark.parametrize('raw_value', ('176516132', '176516132.00', ' '))
def test_get_valid_date_value__invalid_value__raise_exception(raw_value):
    # arrange
    user = create_test_user()
    template = create_test_template(user=user, tasks_count=1)
    template_task = template.tasks.first()
    field_template = FieldTemplate.objects.create(
        task=template_task,
        type=FieldType.DATE,
        name='Date field',
        template=template,
        api_name='api-name-1',
        account=user.account,
    )
    workflow = create_test_workflow(user=user, template=template)
    task = workflow.tasks.get(number=1)
    task_field = TaskField.objects.create(
        task=task,
        api_name=field_template.api_name,
        is_required=field_template.is_required,
        type=field_template.type,
        workflow=workflow,
        account=user.account,
    )
    service = TaskFieldService(instance=task_field)

    # act
    with pytest.raises(TaskFieldException) as ex:
        service._get_valid_date_value(raw_value=raw_value)

    # assert
    assert ex.value.api_name == task_field.api_name
    assert ex.value.message == messages.MSG_PW_0032


@pytest.mark.parametrize('raw_value', (5165, True))
def test_get_valid_url_value__not_string__raise_exception(raw_value):

    # arrange
    user = create_test_user()
    template = create_test_template(user=user, tasks_count=1)
    template_task = template.tasks.first()
    field_template = FieldTemplate.objects.create(
        task=template_task,
        type=FieldType.URL,
        name='URL field',
        template=template,
        api_name='api-name-1',
        account=user.account,
    )
    service = TaskFieldService(user=user, instance=field_template)

    # act
    with pytest.raises(TaskFieldException) as ex:
        service._get_valid_url_value(raw_value=raw_value)

    # assert
    assert ex.value.message == messages.MSG_PW_0034
    assert ex.value.api_name == field_template.api_name


@pytest.mark.parametrize(
    'raw_value',
    ('ssh://my.pneumatic.app', 'relative/path'),
)
def test_get_valid_url_value__invalid_url__raise_exception(raw_value):

    # arrange
    user = create_test_user()
    template = create_test_template(user=user, tasks_count=1)
    template_task = template.tasks.first()
    field_template = FieldTemplate.objects.create(
        task=template_task,
        type=FieldType.URL,
        name='URL field',
        template=template,
        api_name='api-name-1',
        account=user.account,
    )
    service = TaskFieldService(user=user, instance=field_template)

    # act
    with pytest.raises(TaskFieldException) as ex:
        service._get_valid_url_value(raw_value=raw_value)

    # assert
    assert ex.value.message == messages.MSG_PW_0035
    assert ex.value.api_name == field_template.api_name


@pytest.mark.parametrize(
    'raw_value',
    ('https://my.pneumatic.app', 'https://192.168.0.1'),
)
def test_get_valid_url_value__valid_value__ok(raw_value):

    # arrange
    user = create_test_user()
    template = create_test_template(user=user, tasks_count=1)
    template_task = template.tasks.first()
    field_template = FieldTemplate.objects.create(
        task=template_task,
        type=FieldType.URL,
        name='URL field',
        template=template,
        api_name='api-name-1',
        account=user.account,
    )
    service = TaskFieldService(user=user, instance=field_template)

    # act
    field_data = service._get_valid_url_value(raw_value=raw_value)

    # assert
    assert field_data.value == raw_value
    assert field_data.markdown_value == f'[URL field]({raw_value})'
    assert field_data.clear_value == raw_value


def test_get_valid_user_value__by_email__ok():

    # arrange
    account = create_test_account()
    account_owner = create_test_owner(account=account)
    user = create_test_admin(account=account, email='test@example.com')

    service = TaskFieldService(user=account_owner)
    raw_value = 'test@example.com'
    user_name = f'{user.first_name} {user.last_name}'

    # act
    field_data = service._get_valid_user_value(raw_value=raw_value)

    # assert
    assert field_data.value == user_name
    assert field_data.markdown_value == user_name
    assert field_data.clear_value == user_name
    assert field_data.user_id == user.id
    assert field_data.group_id is None


def test_get_valid_user_value__by_email_case_insensitive__ok():

    # arrange
    account = create_test_account()
    account_owner = create_test_owner(account=account)
    user = create_test_admin(account=account, email='test@example.com')

    service = TaskFieldService(user=account_owner)
    raw_value = 'TEST@EXAMPLE.COM'
    user_name = f'{user.first_name} {user.last_name}'

    # act
    field_data = service._get_valid_user_value(raw_value=raw_value)

    # assert
    assert field_data.value == user_name
    assert field_data.markdown_value == user_name
    assert field_data.clear_value == user_name
    assert field_data.user_id == user.id
    assert field_data.group_id is None


def test_get_valid_user_value__by_group_name__ok():

    # arrange
    account = create_test_account()
    account_owner = create_test_owner(account=account)
    group = create_test_group(account=account, name='Test Group')

    service = TaskFieldService(user=account_owner)
    raw_value = 'Test Group'

    # act
    field_data = service._get_valid_user_value(raw_value=raw_value)

    # assert
    assert field_data.value == group.name
    assert field_data.markdown_value == group.name
    assert field_data.clear_value == group.name
    assert field_data.user_id is None
    assert field_data.group_id == group.id


def test_get_valid_user_value__by_group_name_case_insensitive__ok():

    # arrange
    account = create_test_account()
    account_owner = create_test_owner(account=account)
    group = create_test_group(account=account, name='Test Group')
    workflow = create_test_workflow(user=account_owner)
    task = workflow.tasks.get(number=1)
    field_api_name = 'api-name-1'
    task_field = TaskField.objects.create(
        task=task,
        api_name=field_api_name,
        type=FieldType.USER,
        workflow=workflow,
        account=account_owner.account,
    )

    service = TaskFieldService(
        user=account_owner,
        instance=task_field,
    )
    raw_value = 'TEST GROUP'

    # act
    field_data = service._get_valid_user_value(raw_value=raw_value)

    # assert
    assert field_data.value == group.name
    assert field_data.markdown_value == group.name
    assert field_data.clear_value == group.name
    assert field_data.user_id is None
    assert field_data.group_id == group.id


def test_get_valid_user_value__email_vs_group_name__prefer_email():
    """
    The test checks that if the value is suitable as an email,
    then we first look for a user, and not a group
    """

    # arrange
    account = create_test_account()
    account_owner = create_test_owner(account=account)
    user = create_test_admin(account=account, email='test@example.com')
    create_test_group(account=account, name='test@example.com')
    workflow = create_test_workflow(user=account_owner)
    task = workflow.tasks.get(number=1)
    field_api_name = 'api-name-1'
    task_field = TaskField.objects.create(
        task=task,
        api_name=field_api_name,
        type=FieldType.USER,
        workflow=workflow,
        account=account_owner.account,
    )

    service = TaskFieldService(
        user=account_owner,
        instance=task_field,
    )
    raw_value = 'test@example.com'
    user_name = f'{user.first_name} {user.last_name}'

    # act
    field_data = service._get_valid_user_value(raw_value=raw_value)

    # assert
    assert field_data.value == user_name
    assert field_data.markdown_value == user_name
    assert field_data.clear_value == user_name
    assert field_data.user_id == user.id
    assert field_data.group_id is None


@pytest.mark.parametrize(
    'raw_value',
    (
        'nonexistent@email.com',
        'invalid-email',
        '',
        '   ',
    ),
)
def test_get_valid_user_value__invalid_string__raise_exception(raw_value):

    # arrange
    account = create_test_account()
    account_owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=account_owner)
    task = workflow.tasks.get(number=1)
    field_api_name = 'api-name-1'
    task_field = TaskField.objects.create(
        task=task,
        api_name=field_api_name,
        type=FieldType.USER,
        workflow=workflow,
        account=account_owner.account,
    )
    service = TaskFieldService(
        user=account_owner,
        instance=task_field,
    )

    # act
    with pytest.raises(TaskFieldException) as ex:
        service._get_valid_user_value(raw_value=raw_value)

    # assert
    assert ex.value.message == messages.MSG_PW_0090
    assert ex.value.api_name == field_api_name


@pytest.mark.parametrize('raw_value', ['', None, []])
def test__get_valid_value__required_and_null_value__raise_exception(
    mocker,
    raw_value,
):

    """raw_value is None and field is required — raises TaskFieldException"""

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    workflow = create_test_workflow(user=user, tasks_count=1)
    task = workflow.tasks.get(number=1)
    task_field = TaskField.objects.create(
        task=task,
        api_name='api-name-1',
        type=FieldType.STRING,
        is_required=True,
        workflow=workflow,
        account=account,
    )
    get_valid_string_value_mock = mocker.patch(
        'src.processes.services.tasks.fields.field.'
        'TaskFieldService._get_valid_string_value',
    )
    service = TaskFieldService(instance=task_field, user=user)

    # act
    with pytest.raises(TaskFieldException) as ex:
        service._get_valid_value(raw_value=raw_value)

    # assert
    assert ex.value.message == messages.MSG_PW_0023
    assert ex.value.api_name == task_field.api_name
    get_valid_string_value_mock.assert_not_called()


@pytest.mark.parametrize('raw_value', ['', None, []])
def test__get_valid_value__not_required_and_null_value__ok(
    mocker,
    raw_value,
):
    """raw_value is None and field is not required — returns empty FieldData"""

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    workflow = create_test_workflow(user=user, tasks_count=1)
    task = workflow.tasks.get(number=1)
    task_field = TaskField.objects.create(
        task=task,
        api_name='api-name-1',
        type=FieldType.STRING,
        is_required=False,
        workflow=workflow,
        account=account,
    )
    get_valid_string_value_mock = mocker.patch(
        'src.processes.services.tasks.fields.field.'
        'TaskFieldService._get_valid_string_value',
    )
    service = TaskFieldService(instance=task_field, user=user)

    # act
    result = service._get_valid_value(raw_value=raw_value)

    # assert
    assert result == FieldData()
    get_valid_string_value_mock.assert_not_called()


@pytest.mark.parametrize('raw_value', ['', None, []])
def test__get_valid_value__hidden_required_null__ok(
    mocker,
    raw_value,
):

    """Hidden required field with null value — returns empty FieldData."""

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    workflow = create_test_workflow(user=user, tasks_count=1)
    task = workflow.tasks.get(number=1)
    task_field = TaskField.objects.create(
        task=task,
        api_name='api-name-1',
        type=FieldType.STRING,
        is_required=True,
        is_hidden=True,
        workflow=workflow,
        account=account,
    )
    get_valid_string_value_mock = mocker.patch(
        'src.processes.services.tasks.fields.field.'
        'TaskFieldService._get_valid_string_value',
    )
    service = TaskFieldService(instance=task_field, user=user)

    # act
    result = service._get_valid_value(raw_value=raw_value)

    # assert
    assert result == FieldData()
    get_valid_string_value_mock.assert_not_called()


@pytest.mark.parametrize('raw_value', ['', None, []])
def test__get_valid_value__required_null_has_show_ruleset__ok(
    mocker,
    raw_value,
):

    """Required field with null value but has Show ruleset — no raise."""

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    workflow = create_test_workflow(user=user, tasks_count=1)
    task = workflow.tasks.get(number=1)
    task_field = TaskField.objects.create(
        task=task,
        api_name='api-name-1',
        type=FieldType.STRING,
        is_required=True,
        workflow=workflow,
        account=account,
    )
    FieldRuleSet.objects.create(
        account=account,
        workflow=workflow,
        field=task_field,
        name='Show when filled',
        type=FieldRuleType.SHOW,
        order=0,
        api_name='ruleset-show-1',
    )
    get_valid_string_value_mock = mocker.patch(
        'src.processes.services.tasks.fields.field.'
        'TaskFieldService._get_valid_string_value',
    )
    service = TaskFieldService(instance=task_field, user=user)

    # act
    result = service._get_valid_value(raw_value=raw_value)

    # assert
    assert result == FieldData()
    get_valid_string_value_mock.assert_not_called()


def test__has_show_rulesets__instance_has_show__true():

    """Runtime field has Show ruleset (no template) — returns True."""

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    workflow = create_test_workflow(user=user, tasks_count=1)
    task = workflow.tasks.get(number=1)
    task_field = TaskField.objects.create(
        task=task,
        api_name='api-name-1',
        type=FieldType.STRING,
        workflow=workflow,
        account=account,
    )
    FieldRuleSet.objects.create(
        account=account,
        workflow=workflow,
        field=task_field,
        name='Show rule',
        type=FieldRuleType.SHOW,
        order=0,
        api_name='ruleset-show-1',
    )
    service = TaskFieldService(instance=task_field, user=user)

    # act
    result = service._has_show_rulesets()

    # assert
    assert result is True


def test__has_show_rulesets__instance_no_rulesets__false():

    """Runtime field has no rulesets (no template) — returns False."""

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    workflow = create_test_workflow(user=user, tasks_count=1)
    task = workflow.tasks.get(number=1)
    task_field = TaskField.objects.create(
        task=task,
        api_name='api-name-1',
        type=FieldType.STRING,
        workflow=workflow,
        account=account,
    )
    service = TaskFieldService(instance=task_field, user=user)

    # act
    result = service._has_show_rulesets()

    # assert
    assert result is False


def test__has_show_rulesets__template_has_show__true():

    """instance_template has Show ruleset — returns True."""

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    template = create_test_template(user=user, tasks_count=1)
    task_template = template.tasks.first()
    field_template = FieldTemplate.objects.create(
        task=task_template,
        api_name='api-name-1',
        type=FieldType.STRING,
        name='Field',
        template=template,
        account=account,
    )
    FieldTemplateRuleSet.objects.create(
        account=account,
        template=template,
        field=field_template,
        name='Show rule',
        type=FieldRuleType.SHOW,
        order=0,
        api_name='ruleset-show-tpl',
    )
    workflow = create_test_workflow(user=user, tasks_count=1)
    task = workflow.tasks.get(number=1)
    task_field = TaskField.objects.create(
        task=task,
        api_name='api-name-1',
        type=FieldType.STRING,
        workflow=workflow,
        account=account,
    )
    service = TaskFieldService(instance=task_field, user=user)
    service.instance_template = field_template

    # act
    result = service._has_show_rulesets()

    # assert
    assert result is True


def test__has_show_rulesets__template_no_show__false():

    """instance_template has no Show rulesets — returns False."""

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    template = create_test_template(user=user, tasks_count=1)
    task_template = template.tasks.first()
    field_template = FieldTemplate.objects.create(
        task=task_template,
        api_name='api-name-1',
        type=FieldType.STRING,
        name='Field',
        template=template,
        account=account,
    )
    workflow = create_test_workflow(user=user, tasks_count=1)
    task = workflow.tasks.get(number=1)
    task_field = TaskField.objects.create(
        task=task,
        api_name='api-name-1',
        type=FieldType.STRING,
        workflow=workflow,
        account=account,
    )
    service = TaskFieldService(instance=task_field, user=user)
    service.instance_template = field_template

    # act
    result = service._has_show_rulesets()

    # assert
    assert result is False


def test__has_show_rulesets__only_validator__false():

    """Runtime field has only Validator rulesets — returns False."""

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    workflow = create_test_workflow(user=user, tasks_count=1)
    task = workflow.tasks.get(number=1)
    task_field = TaskField.objects.create(
        task=task,
        api_name='api-name-1',
        type=FieldType.STRING,
        workflow=workflow,
        account=account,
    )
    FieldRuleSet.objects.create(
        account=account,
        workflow=workflow,
        field=task_field,
        name='Validator rule',
        type=FieldRuleType.VALIDATOR,
        order=0,
        api_name='ruleset-val-1',
    )
    service = TaskFieldService(instance=task_field, user=user)

    # act
    result = service._has_show_rulesets()

    # assert
    assert result is False


def test__create_rulesets__one_ruleset__ok():

    """ Template ruleset of the field is copied with its group tree """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    template = create_test_template(user=user, tasks_count=1)
    task_template = template.tasks.first()
    field_template = FieldTemplate.objects.create(
        account=account,
        template=template,
        task=task_template,
        name='Source',
        type=FieldType.STRING,
        order=1,
        api_name='field-1',
    )
    ruleset_template = FieldTemplateRuleSet.objects.create(
        account=account,
        template=template,
        field=field_template,
        api_name='ruleset-1',
        name='Show when filled',
        type=FieldRuleType.SHOW,
        message='Fill it in',
        order=2,
    )
    group_or_template = FieldTemplateRuleGroupOr.objects.create(
        account=account,
        template=template,
        ruleset=ruleset_template,
        api_name='group-or-1',
    )
    FieldTemplateRuleGroupAnd.objects.create(
        account=account,
        template=template,
        group_or=group_or_template,
        api_name='group-and-1',
        field='field-1',
        operator=FieldRuleOperator.EQUAL,
        value='yes',
    )
    workflow = create_test_workflow(user=user, template=template)
    task = workflow.tasks.get(number=1)
    task_field = TaskField.objects.create(
        account=account,
        workflow=workflow,
        task=task,
        name='Source',
        type=FieldType.STRING,
        order=1,
        api_name='field-1',
    )
    service = TaskFieldService(instance=task_field, user=user)

    # act
    service._create_rulesets(instance_template=field_template)

    # assert
    ruleset = task_field.rulesets.get()
    assert ruleset.api_name == ruleset_template.api_name
    assert ruleset.name == ruleset_template.name
    assert ruleset.type == ruleset_template.type
    assert ruleset.message == ruleset_template.message
    assert ruleset.order == ruleset_template.order
    assert ruleset.workflow_id == workflow.id
    group_or = ruleset.groups_or.get()
    assert group_or.api_name == group_or_template.api_name
    group_and = group_or.groups_and.get()
    assert group_and.api_name == 'group-and-1'
    assert group_and.field == 'field-1'
    assert group_and.operator == FieldRuleOperator.EQUAL
    assert group_and.value == 'yes'


def test__create_rulesets__two_rulesets__ok():

    """ Every template ruleset of the field gets its runtime copy """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    template = create_test_template(user=user, tasks_count=1)
    task_template = template.tasks.first()
    field_template = FieldTemplate.objects.create(
        account=account,
        template=template,
        task=task_template,
        name='Source',
        type=FieldType.STRING,
        order=1,
        api_name='field-1',
    )
    for number in (1, 2):
        FieldTemplateRuleSet.objects.create(
            account=account,
            template=template,
            field=field_template,
            api_name=f'ruleset-{number}',
            name=f'Rule {number}',
            type=FieldRuleType.SHOW,
            order=number,
        )
    workflow = create_test_workflow(user=user, template=template)
    task = workflow.tasks.get(number=1)
    task_field = TaskField.objects.create(
        account=account,
        workflow=workflow,
        task=task,
        name='Source',
        type=FieldType.STRING,
        order=1,
        api_name='field-1',
    )
    service = TaskFieldService(instance=task_field, user=user)

    # act
    service._create_rulesets(instance_template=field_template)

    # assert
    api_names = list(
        task_field.rulesets.order_by('order').values_list(
            'api_name',
            flat=True,
        ),
    )
    assert api_names == ['ruleset-1', 'ruleset-2']


def test__create_rulesets__no_rulesets__empty():

    """ A field without template rulesets gets none """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    template = create_test_template(user=user, tasks_count=1)
    task_template = template.tasks.first()
    field_template = FieldTemplate.objects.create(
        account=account,
        template=template,
        task=task_template,
        name='Source',
        type=FieldType.STRING,
        order=1,
        api_name='field-1',
    )
    workflow = create_test_workflow(user=user, template=template)
    task = workflow.tasks.get(number=1)
    task_field = TaskField.objects.create(
        account=account,
        workflow=workflow,
        task=task,
        name='Source',
        type=FieldType.STRING,
        order=1,
        api_name='field-1',
    )
    service = TaskFieldService(instance=task_field, user=user)

    # act
    service._create_rulesets(instance_template=field_template)

    # assert
    assert task_field.rulesets.count() == 0
