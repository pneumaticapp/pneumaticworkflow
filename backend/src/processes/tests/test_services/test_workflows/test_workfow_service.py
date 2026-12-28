# ruff: noqa: UP031
from datetime import timedelta

import pytest
from django.utils import timezone

from src.authentication.enums import AuthTokenType
from src.processes.enums import (
    FieldRuleOperator,
    FieldRuleType,
    FieldType,
)
from src.processes.messages.workflow import MSG_PW_0091
from src.processes.models.templates.fields import FieldTemplate
from src.processes.models.workflows.fields import (
    FieldRuleGroupAnd,
    FieldRuleGroupOr,
    FieldRuleSet,
    TaskField,
)
from src.processes.services.exceptions import (
    FieldRuleCheckServiceException,
)
from src.processes.services.tasks.task import TaskService
from src.processes.services.workflows.workflow import WorkflowService
from src.processes.tests.fixtures import (
    create_test_account,
    create_test_owner,
    create_test_template,
    create_test_workflow,
)

pytestmark = pytest.mark.django_db


def test_create_instance__only_required_fields__ok(mocker):

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow_name = 'New workflow'
    template = create_test_template(
        user=owner,
        is_active=True,
        tasks_count=1,
        finalizable=True,
    )
    create_workflow_name_mock = mocker.patch(
        'src.processes.services.workflows.workflow.'
        'WorkflowService._create_workflow_name',
        return_value=workflow_name,
    )
    contains_fields_vars_mock = mocker.patch(
        'src.processes.services.workflows.workflow.'
        'contains_fields_vars',
        return_value=False,
    )
    string_abbreviation_mock = mocker.patch(
        'src.processes.services.workflows.workflow.'
        'string_abbreviation',
    )
    service = WorkflowService(
        user=owner,
        is_superuser=False,
        auth_type=AuthTokenType.USER,
    )

    # act
    workflow = service._create_instance(
        instance_template=template,
        workflow_starter=owner,
    )

    # assert
    create_workflow_name_mock.assert_called_once_with(
        workflow_starter=owner,
        template=template,
        user_provided_name=None,
    )
    contains_fields_vars_mock.assert_called_once_with(workflow_name)
    string_abbreviation_mock.assert_not_called()
    assert workflow.template == template
    assert workflow.name == workflow_name
    assert workflow.name_template == workflow_name
    assert workflow.description == template.description
    assert workflow.account == account
    assert workflow.finalizable is True
    assert workflow.status_updated
    assert workflow.version == template.version
    assert workflow.workflow_starter == owner
    assert workflow.workflow_starter == owner
    assert workflow.is_external is False
    assert workflow.is_external is False
    assert workflow.is_urgent is False
    assert workflow.due_date is None
    assert workflow.ancestor_task is None
    kickoff = workflow.kickoff_instance
    assert kickoff.account == account


def test_create_instance__all_fields__ok(mocker):

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow_name = 'New workflow'
    template = create_test_template(
        user=owner,
        is_active=True,
        tasks_count=1,
        finalizable=True,
        reminder_notification=True,
        completion_notification=True,
        starter_can_delete=True,
    )
    create_workflow_name_mock = mocker.patch(
        'src.processes.services.workflows.workflow.'
        'WorkflowService._create_workflow_name',
        return_value=workflow_name,
    )
    contains_fields_vars_mock = mocker.patch(
        'src.processes.services.workflows.workflow.'
        'contains_fields_vars',
        return_value=False,
    )
    string_abbreviation_mock = mocker.patch(
        'src.processes.services.workflows.workflow.'
        'string_abbreviation',
    )
    service = WorkflowService(
        user=owner,
        is_superuser=False,
        auth_type=AuthTokenType.USER,
    )
    due_date = timezone.now() + timedelta(hours=1)
    is_external = False
    is_urgent = True
    ancestor_task = None

    # act
    workflow = service._create_instance(
        instance_template=template,
        workflow_starter=owner,
        is_external=is_external,
        is_urgent=is_urgent,
        due_date=due_date,
        ancestor_task=ancestor_task,
    )

    # assert
    create_workflow_name_mock.assert_called_once_with(
        workflow_starter=owner,
        template=template,
        user_provided_name=None,
    )
    contains_fields_vars_mock.assert_called_once_with(workflow_name)
    string_abbreviation_mock.assert_not_called()
    assert workflow.template == template
    assert workflow.name == workflow_name
    assert workflow.name_template == workflow_name
    assert workflow.description == template.description
    assert workflow.account == account
    assert workflow.finalizable is True
    assert workflow.status_updated
    assert workflow.version == template.version
    assert workflow.workflow_starter == owner
    assert workflow.is_external == is_external
    assert workflow.is_urgent == is_urgent
    assert workflow.due_date == due_date
    assert workflow.ancestor_task == ancestor_task
    assert workflow.reminder_notification is True
    assert workflow.completion_notification is True
    assert workflow.starter_can_delete is True


def test_create_instance__external_workflow__ok(mocker):

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow_name = 'New workflow'
    template = create_test_template(
        user=owner,
        is_active=True,
        tasks_count=1,
        finalizable=True,
    )
    create_workflow_name_mock = mocker.patch(
        'src.processes.services.workflows.workflow.'
        'WorkflowService._create_workflow_name',
        return_value=workflow_name,
    )
    contains_fields_vars_mock = mocker.patch(
        'src.processes.services.workflows.workflow.'
        'contains_fields_vars',
        return_value=False,
    )
    string_abbreviation_mock = mocker.patch(
        'src.processes.services.workflows.workflow.'
        'string_abbreviation',
    )
    service = WorkflowService(
        user=owner,
        is_superuser=False,
        auth_type=AuthTokenType.USER,
    )

    # act
    workflow = service._create_instance(
        instance_template=template,
        workflow_starter=None,
        is_external=True,
    )

    # assert
    create_workflow_name_mock.assert_called_once_with(
        workflow_starter=None,
        template=template,
        user_provided_name=None,
    )
    contains_fields_vars_mock.assert_called_once_with(workflow_name)
    string_abbreviation_mock.assert_not_called()
    assert workflow.is_external is True
    assert workflow.workflow_starter is None


def test_create_instance__insert_kickoff_fields__ok(mocker):

    # arrange
    owner = create_test_owner()
    field_api_name = 'field-123'
    field_value = 1729624335
    template = create_test_template(
        user=owner,
        is_active=True,
        tasks_count=1,
    )
    workflow_name = 'Feedback from {{%s}}' % field_api_name
    create_workflow_name_mock = mocker.patch(
        'src.processes.services.workflows.workflow.'
        'WorkflowService._create_workflow_name',
        return_value=workflow_name,
    )
    contains_fields_vars_mock = mocker.patch(
        'src.processes.services.workflows.workflow.'
        'contains_fields_vars',
        return_value=True,
    )
    string_abbreviation_mock = mocker.patch(
        'src.processes.services.workflows.workflow.'
        'string_abbreviation',
    )
    field_template = FieldTemplate.objects.create(
        name='Date',
        type=FieldType.DATE,
        is_required=True,
        kickoff=template.kickoff_instance,
        template=template,
        api_name=field_api_name,
        account=owner.account,
    )
    service = WorkflowService(
        user=owner,
        is_superuser=False,
        auth_type=AuthTokenType.USER,
    )

    # act
    workflow = service._create_instance(
        instance_template=template,
        kickoff_fields_data={field_api_name: field_value},
        workflow_starter=owner,
    )

    # assert
    create_workflow_name_mock.assert_called_once_with(
        workflow_starter=owner,
        template=template,
        user_provided_name=None,
    )
    contains_fields_vars_mock.assert_called_once_with(workflow_name)
    string_abbreviation_mock.assert_not_called()
    formatted_date = 'Oct 22, 2024, 07:12PM'
    assert workflow.name == f'Feedback from {formatted_date}'
    assert workflow.name_template == 'Feedback from {{%s}}' % field_api_name
    kickoff = workflow.kickoff_instance
    assert kickoff.output.count() == 1
    assert kickoff.output.get(
        name=field_template.name,
        type=field_template.type,
        is_required=field_template.is_required,
        workflow=workflow,
        api_name=field_api_name,
        value=str(field_value),
    )


def test_create_related__ok(mocker):

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    template = create_test_template(
        user=owner,
        is_active=True,
        tasks_count=1,
    )
    workflow = create_test_workflow(
        user=owner,
        template=template,
    )
    service = WorkflowService(
        user=owner,
        is_superuser=False,
        auth_type=AuthTokenType.USER,
        instance=workflow,
    )
    update_owners_mock = mocker.patch(
        'src.processes.services.workflows.workflow.'
        'WorkflowService.update_owners',
    )
    task_service_init_mock = mocker.patch.object(
        TaskService,
        attribute='__init__',
        return_value=None,
    )
    task_service_create_mock = mocker.patch(
        'src.processes.services.workflows.workflow.'
        'TaskService.create',
    )

    # act
    service._create_related(
        instance_template=template,
        redefined_performer=None,
    )

    # assert
    task_service_init_mock.assert_called_once_with(user=owner)
    task_service_create_mock.assert_called_once_with(
        instance_template=template.tasks.get(number=1),
        workflow=workflow,
        redefined_performer=None,
    )
    update_owners_mock.assert_called_once()


def test_partial_update__ok(mocker):
    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    service = WorkflowService(
        user=owner,
        is_superuser=False,
        auth_type=AuthTokenType.USER,
        instance=workflow,
    )
    new_name = 'Updated workflow name'
    refresh_mock = mocker.patch(
        'src.processes.services.workflows.workflow.refresh_attachments',
    )

    # act
    result = service.partial_update(name=new_name, force_save=True)

    # assert
    assert result is workflow
    workflow.refresh_from_db()
    assert workflow.name == new_name
    refresh_mock.assert_not_called()


def test_partial_update__description__refresh_attachments_called(mocker):
    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    service = WorkflowService(
        user=owner,
        is_superuser=False,
        auth_type=AuthTokenType.USER,
        instance=workflow,
    )
    new_description = 'Updated description with file_123.png'
    refresh_mock = mocker.patch(
        'src.processes.services.workflows.workflow.refresh_attachments',
    )

    # act
    service.partial_update(
        description=new_description,
        force_save=True,
    )

    # assert
    workflow.refresh_from_db()
    assert workflow.description == new_description
    refresh_mock.assert_called_once_with(
        workflow,
        owner,
    )


def test_partial_update__without_description__refresh_attachments_not_called(
    mocker,
):
    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    service = WorkflowService(
        user=owner,
        is_superuser=False,
        auth_type=AuthTokenType.USER,
        instance=workflow,
    )
    refresh_mock = mocker.patch(
        'src.processes.services.workflows.workflow.refresh_attachments',
    )

    # act
    service.partial_update(
        name='Other name',
        force_save=True,
    )

    # assert
    refresh_mock.assert_not_called()


def test_create_workflow_name__with_workflow_starter_variable__ok():

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    template = create_test_template(
        user=owner,
        is_active=True,
        tasks_count=1,
        wf_name_template='WF by {{ workflow-starter }}',
    )
    service = WorkflowService(
        user=owner,
        is_superuser=False,
        auth_type=AuthTokenType.USER,
    )

    # act
    result = service._create_workflow_name(
        template=template,
        workflow_starter=owner,
    )

    # assert
    assert result == 'WF by John Doe'


def test_create_workflow_name__without_user__guest_name():

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    template = create_test_template(
        user=owner,
        is_active=True,
        tasks_count=1,
        wf_name_template='WF by {{ workflow-starter }}',
    )
    service = WorkflowService(
        user=owner,
        is_superuser=False,
        auth_type=AuthTokenType.USER,
    )

    # act
    result = service._create_workflow_name(
        template=template,
        workflow_starter=None,
    )

    # assert
    assert result == f'WF by {MSG_PW_0091}'


class _FakeFieldset:
    """Minimal fieldset stub for _is_field_in_scope tests."""

    def __init__(self, kickoff_id=None, task_id=None):
        self.kickoff_id = kickoff_id
        self.task_id = task_id


class _FakeField:
    """Minimal field stub for _is_field_in_scope tests."""

    def __init__(self, kickoff_id=None, task_id=None, fieldset=None):
        self.kickoff_id = kickoff_id
        self.task_id = task_id
        self.fieldset = fieldset


def test_is_field_in_scope__kickoff_field__kickoff_scope__true():
    field = _FakeField(kickoff_id=1)
    assert WorkflowService._is_field_in_scope(field, task_id=None) is True


def test_is_field_in_scope__kickoff_fieldset_field__kickoff_scope__true():
    fieldset = _FakeFieldset(kickoff_id=1)
    field = _FakeField(fieldset=fieldset)
    assert WorkflowService._is_field_in_scope(field, task_id=None) is True


def test_is_field_in_scope__task_field__kickoff_scope__false():
    field = _FakeField(task_id=10)
    assert WorkflowService._is_field_in_scope(field, task_id=None) is False


def test_is_field_in_scope__task_fieldset_field__kickoff_scope__false():
    fieldset = _FakeFieldset(task_id=10)
    field = _FakeField(fieldset=fieldset)
    assert WorkflowService._is_field_in_scope(field, task_id=None) is False


def test_is_field_in_scope__task_field__same_task_scope__true():
    field = _FakeField(task_id=10)
    assert WorkflowService._is_field_in_scope(field, task_id=10) is True


def test_is_field_in_scope__task_fieldset_field__same_task_scope__true():
    fieldset = _FakeFieldset(task_id=10)
    field = _FakeField(fieldset=fieldset)
    assert WorkflowService._is_field_in_scope(field, task_id=10) is True


def test_is_field_in_scope__task_field__other_task_scope__false():
    field = _FakeField(task_id=10)
    assert WorkflowService._is_field_in_scope(field, task_id=20) is False


def test_is_field_in_scope__task_fieldset_field__other_task_scope__false():
    fieldset = _FakeFieldset(task_id=10)
    field = _FakeField(fieldset=fieldset)
    assert WorkflowService._is_field_in_scope(field, task_id=20) is False


def test_is_field_in_scope__kickoff_field__task_scope__false():
    field = _FakeField(kickoff_id=1)
    assert WorkflowService._is_field_in_scope(field, task_id=10) is False


def test_is_field_in_scope__no_fieldset_no_ids__kickoff_scope__false():
    field = _FakeField()
    assert WorkflowService._is_field_in_scope(field, task_id=None) is False


def test_is_field_in_scope__no_fieldset_no_ids__task_scope__false():
    field = _FakeField()
    assert WorkflowService._is_field_in_scope(field, task_id=10) is False


# --- apply_field_rulesets ---


def test_apply_field_rulesets__show_removed__keeps_hidden():

    """

    Field hidden by a Show ruleset stays hidden after the
    ruleset is deleted. Unhiding is handled by version update
    (which syncs is_hidden from the template).

    """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(
        user=owner,
        tasks_count=1,
    )
    task = workflow.tasks.get(number=1)
    source_field = TaskField.objects.create(
        name='Source',
        api_name='source-1',
        type=FieldType.STRING,
        value='no',
        workflow=workflow,
        task=task,
        account=account,
    )
    target_field = TaskField.objects.create(
        name='Target',
        api_name='target-1',
        type=FieldType.STRING,
        workflow=workflow,
        task=task,
        account=account,
        is_hidden=False,
    )

    # Create a Show ruleset → hide the field
    ruleset = FieldRuleSet.objects.create(
        account=account,
        workflow=workflow,
        field=target_field,
        name='Show when yes',
        type=FieldRuleType.SHOW,
        order=1,
        api_name='rs-show-1',
    )
    group_or = FieldRuleGroupOr.objects.create(
        account=account,
        workflow=workflow,
        ruleset=ruleset,
        api_name='gor-1',
    )
    FieldRuleGroupAnd.objects.create(
        account=account,
        workflow=workflow,
        group_or=group_or,
        field=source_field.api_name,
        operator=FieldRuleOperator.EQUAL,
        value='yes',
        api_name='gand-1',
    )
    service = WorkflowService(
        user=owner,
        instance=workflow,
    )
    service.apply_field_rulesets()
    target_field.refresh_from_db()
    assert target_field.is_hidden is True

    # Now delete the Show ruleset
    ruleset.delete()

    # act
    service.apply_field_rulesets()

    # assert — field stays hidden (version update resets via
    # _update_field defaults, not apply_field_rulesets)
    target_field.refresh_from_db()
    assert target_field.is_hidden is True


def test_apply_field_rulesets__empty_list__preserves_hidden():

    """

    Explicit empty rulesets list does not change is_hidden.
    Fields retain their current visibility.

    """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(
        user=owner,
        tasks_count=1,
    )
    task = workflow.tasks.get(number=1)
    hidden_field = TaskField.objects.create(
        name='Stale hidden',
        api_name='stale-1',
        type=FieldType.STRING,
        workflow=workflow,
        task=task,
        account=account,
        is_hidden=True,
    )
    visible_field = TaskField.objects.create(
        name='Visible',
        api_name='visible-1',
        type=FieldType.STRING,
        workflow=workflow,
        task=task,
        account=account,
        is_hidden=False,
    )
    service = WorkflowService(
        user=owner,
        instance=workflow,
    )

    # act
    service.apply_field_rulesets(rulesets=[])

    # assert
    hidden_field.refresh_from_db()
    visible_field.refresh_from_db()
    assert hidden_field.is_hidden is True
    assert visible_field.is_hidden is False


def test_apply_field_rulesets__show_not_met__stays_hidden():

    """

    Field with an active Show ruleset whose condition is not
    satisfied stays hidden.

    """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(
        user=owner,
        tasks_count=1,
    )
    task = workflow.tasks.get(number=1)
    source_field = TaskField.objects.create(
        name='Source',
        api_name='source-1',
        type=FieldType.STRING,
        value='no',
        workflow=workflow,
        task=task,
        account=account,
    )
    target_field = TaskField.objects.create(
        name='Target',
        api_name='target-1',
        type=FieldType.STRING,
        workflow=workflow,
        task=task,
        account=account,
        is_hidden=False,
    )
    ruleset = FieldRuleSet.objects.create(
        account=account,
        workflow=workflow,
        field=target_field,
        name='Show when yes',
        type=FieldRuleType.SHOW,
        order=1,
        api_name='rs-show-1',
    )
    group_or = FieldRuleGroupOr.objects.create(
        account=account,
        workflow=workflow,
        ruleset=ruleset,
        api_name='gor-1',
    )
    FieldRuleGroupAnd.objects.create(
        account=account,
        workflow=workflow,
        group_or=group_or,
        field=source_field.api_name,
        operator=FieldRuleOperator.EQUAL,
        value='yes',
        api_name='gand-1',
    )
    service = WorkflowService(
        user=owner,
        instance=workflow,
    )

    # act
    service.apply_field_rulesets()

    # assert
    target_field.refresh_from_db()
    assert target_field.is_hidden is True


def test_apply_field_rulesets__validator_only__stays_hidden():

    """

    Field with only validator rulesets and is_hidden=True
    stays hidden. Validators are skipped for hidden fields.

    """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(
        user=owner,
        tasks_count=1,
    )
    task = workflow.tasks.get(number=1)
    target_field = TaskField.objects.create(
        name='Target',
        api_name='target-1',
        type=FieldType.NUMBER,
        value='50',
        workflow=workflow,
        task=task,
        account=account,
        is_hidden=True,
    )
    validator_ruleset = FieldRuleSet.objects.create(
        account=account,
        workflow=workflow,
        field=target_field,
        name='Must be > 10',
        type=FieldRuleType.VALIDATOR,
        order=1,
        api_name='rs-val-1',
    )
    group_or = FieldRuleGroupOr.objects.create(
        account=account,
        workflow=workflow,
        ruleset=validator_ruleset,
        api_name='gor-val-1',
    )
    FieldRuleGroupAnd.objects.create(
        account=account,
        workflow=workflow,
        group_or=group_or,
        field=target_field.api_name,
        operator=FieldRuleOperator.GREATER_THAN,
        value='10',
        api_name='gand-val-1',
    )
    rulesets = list(
        workflow.field_rulesets
        .for_kickoff()
        .with_groups(),
    )
    service = WorkflowService(
        user=owner,
        instance=workflow,
    )

    # act
    service.apply_field_rulesets(rulesets=rulesets)

    # assert
    target_field.refresh_from_db()
    assert target_field.is_hidden is True


def test_apply_field_rulesets__mix__show_hidden_no_show_preserved():

    """

    Field A has a Show rule (not met) and stays hidden.
    Field B was hidden and has no Show rules — stays hidden.

    """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(
        user=owner,
        tasks_count=1,
    )
    task = workflow.tasks.get(number=1)
    source_field = TaskField.objects.create(
        name='Source',
        api_name='source-1',
        type=FieldType.STRING,
        value='no',
        workflow=workflow,
        task=task,
        account=account,
    )
    field_a = TaskField.objects.create(
        name='Field A',
        api_name='field-a',
        type=FieldType.STRING,
        workflow=workflow,
        task=task,
        account=account,
        is_hidden=False,
    )
    field_b = TaskField.objects.create(
        name='Field B',
        api_name='field-b',
        type=FieldType.STRING,
        workflow=workflow,
        task=task,
        account=account,
        is_hidden=True,
    )
    ruleset = FieldRuleSet.objects.create(
        account=account,
        workflow=workflow,
        field=field_a,
        name='Show A when yes',
        type=FieldRuleType.SHOW,
        order=1,
        api_name='rs-show-a',
    )
    group_or = FieldRuleGroupOr.objects.create(
        account=account,
        workflow=workflow,
        ruleset=ruleset,
        api_name='gor-a',
    )
    FieldRuleGroupAnd.objects.create(
        account=account,
        workflow=workflow,
        group_or=group_or,
        field=source_field.api_name,
        operator=FieldRuleOperator.EQUAL,
        value='yes',
        api_name='gand-a',
    )
    service = WorkflowService(
        user=owner,
        instance=workflow,
    )

    # act
    service.apply_field_rulesets()

    # assert
    field_a.refresh_from_db()
    field_b.refresh_from_db()
    assert field_a.is_hidden is True
    assert field_b.is_hidden is True


def test_apply_field_rulesets__no_rulesets_in_db__ok():

    """

    No rulesets in DB, rulesets=None (default).
    No error, hidden fields are preserved.

    """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(
        user=owner,
        tasks_count=1,
    )
    task = workflow.tasks.get(number=1)
    hidden_field = TaskField.objects.create(
        name='Hidden',
        api_name='hidden-1',
        type=FieldType.STRING,
        workflow=workflow,
        task=task,
        account=account,
        is_hidden=True,
    )
    service = WorkflowService(
        user=owner,
        instance=workflow,
    )

    # act
    service.apply_field_rulesets()

    # assert
    hidden_field.refresh_from_db()
    assert hidden_field.is_hidden is True


def test_apply_field_rulesets__user_field_with_user_id__no_error():

    """

    Required visible User field with empty value but filled
    user_id must NOT raise FieldRuleCheckServiceException.

    """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(
        user=owner,
        tasks_count=1,
    )
    kickoff = workflow.kickoff_instance
    source_field = TaskField.objects.create(
        name='Trigger',
        api_name='trigger-1',
        type=FieldType.STRING,
        value='yes',
        workflow=workflow,
        kickoff=kickoff,
        account=account,
    )
    user_field = TaskField.objects.create(
        name='Assignee',
        api_name='assignee-1',
        type=FieldType.USER,
        is_required=True,
        value='',
        user_id=owner.id,
        workflow=workflow,
        kickoff=kickoff,
        account=account,
        is_hidden=False,
    )
    ruleset = FieldRuleSet.objects.create(
        account=account,
        workflow=workflow,
        field=user_field,
        name='Show when trigger=yes',
        type=FieldRuleType.SHOW,
        order=1,
        api_name='rs-show-user-1',
    )
    group_or = FieldRuleGroupOr.objects.create(
        account=account,
        workflow=workflow,
        ruleset=ruleset,
        api_name='gor-user-1',
    )
    FieldRuleGroupAnd.objects.create(
        account=account,
        workflow=workflow,
        group_or=group_or,
        field=source_field.api_name,
        operator=FieldRuleOperator.EQUAL,
        value='yes',
        api_name='gand-user-1',
    )
    service = WorkflowService(
        user=owner,
        instance=workflow,
    )

    # act — must not raise
    service.apply_field_rulesets()

    # assert
    user_field.refresh_from_db()
    assert user_field.is_hidden is False
    assert user_field.user_id == owner.id


def test_apply_field_rulesets__user_field_empty__raises():

    """

    Required visible User field with empty value AND no user_id
    must raise FieldRuleCheckServiceException.

    """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(
        user=owner,
        tasks_count=1,
    )
    kickoff = workflow.kickoff_instance
    source_field = TaskField.objects.create(
        name='Trigger',
        api_name='trigger-2',
        type=FieldType.STRING,
        value='yes',
        workflow=workflow,
        kickoff=kickoff,
        account=account,
    )
    user_field = TaskField.objects.create(
        name='Assignee',
        api_name='assignee-2',
        type=FieldType.USER,
        is_required=True,
        value='',
        user_id=None,
        workflow=workflow,
        kickoff=kickoff,
        account=account,
        is_hidden=False,
    )
    ruleset = FieldRuleSet.objects.create(
        account=account,
        workflow=workflow,
        field=user_field,
        name='Show when trigger=yes',
        type=FieldRuleType.SHOW,
        order=1,
        api_name='rs-show-user-2',
    )
    group_or = FieldRuleGroupOr.objects.create(
        account=account,
        workflow=workflow,
        ruleset=ruleset,
        api_name='gor-user-2',
    )
    FieldRuleGroupAnd.objects.create(
        account=account,
        workflow=workflow,
        group_or=group_or,
        field=source_field.api_name,
        operator=FieldRuleOperator.EQUAL,
        value='yes',
        api_name='gand-user-2',
    )
    service = WorkflowService(
        user=owner,
        instance=workflow,
    )

    # act
    with pytest.raises(FieldRuleCheckServiceException):
        service.apply_field_rulesets()


def test_apply_field_rulesets__user_field_with_group_id__no_error():

    """

    Required visible User field with empty value but filled
    group_id must NOT raise FieldRuleCheckServiceException.

    """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(
        user=owner,
        tasks_count=1,
    )
    kickoff = workflow.kickoff_instance
    source_field = TaskField.objects.create(
        name='Trigger',
        api_name='trigger-3',
        type=FieldType.STRING,
        value='yes',
        workflow=workflow,
        kickoff=kickoff,
        account=account,
    )
    group_field = TaskField.objects.create(
        name='Team',
        api_name='team-1',
        type=FieldType.USER,
        is_required=True,
        value='',
        group_id=999,
        workflow=workflow,
        kickoff=kickoff,
        account=account,
        is_hidden=False,
    )
    ruleset = FieldRuleSet.objects.create(
        account=account,
        workflow=workflow,
        field=group_field,
        name='Show when trigger=yes',
        type=FieldRuleType.SHOW,
        order=1,
        api_name='rs-show-grp-1',
    )
    group_or = FieldRuleGroupOr.objects.create(
        account=account,
        workflow=workflow,
        ruleset=ruleset,
        api_name='gor-grp-1',
    )
    FieldRuleGroupAnd.objects.create(
        account=account,
        workflow=workflow,
        group_or=group_or,
        field=source_field.api_name,
        operator=FieldRuleOperator.EQUAL,
        value='yes',
        api_name='gand-grp-1',
    )
    service = WorkflowService(
        user=owner,
        instance=workflow,
    )

    # act — must not raise
    service.apply_field_rulesets()

    # assert
    group_field.refresh_from_db()
    assert group_field.is_hidden is False
    assert group_field.group_id == 999


@pytest.mark.django_db
def test_apply_field_rulesets__template_hidden_no_show__stays_hidden():

    """

    BUG-UH regression: field hidden via Hidden toggle in the
    template (is_hidden=True, no Show rulesets) must stay
    hidden after apply_field_rulesets.

    """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(
        user=owner,
        tasks_count=1,
    )
    task = workflow.tasks.get(number=1)
    hidden_field = TaskField.objects.create(
        name='Secret',
        api_name='secret-1',
        type=FieldType.STRING,
        is_required=True,
        is_hidden=True,
        workflow=workflow,
        task=task,
        account=account,
    )
    visible_field = TaskField.objects.create(
        name='Visible',
        api_name='visible-1',
        type=FieldType.STRING,
        workflow=workflow,
        task=task,
        account=account,
        is_hidden=False,
    )
    service = WorkflowService(
        user=owner,
        instance=workflow,
    )

    # act
    service.apply_field_rulesets()

    # assert
    hidden_field.refresh_from_db()
    visible_field.refresh_from_db()
    assert hidden_field.is_hidden is True
    assert visible_field.is_hidden is False


def test_apply_field_rulesets__source_hidden__target_hidden():

    """

    Field B has Show rule "Show B when A = yes".
    Field A is hidden → B must also be hidden
    regardless of A's value.

    """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(
        user=owner,
        tasks_count=1,
    )
    task = workflow.tasks.get(number=1)
    field_a = TaskField.objects.create(
        name='Field A',
        api_name='field-a',
        type=FieldType.STRING,
        value='yes',
        is_hidden=True,
        workflow=workflow,
        task=task,
        account=account,
    )
    field_b = TaskField.objects.create(
        name='Field B',
        api_name='field-b',
        type=FieldType.STRING,
        is_hidden=False,
        workflow=workflow,
        task=task,
        account=account,
    )
    ruleset = FieldRuleSet.objects.create(
        account=account,
        workflow=workflow,
        field=field_b,
        name='Show B when A = yes',
        type=FieldRuleType.SHOW,
        order=1,
        api_name='rs-show-b',
    )
    group_or = FieldRuleGroupOr.objects.create(
        account=account,
        workflow=workflow,
        ruleset=ruleset,
        api_name='gor-b',
    )
    FieldRuleGroupAnd.objects.create(
        account=account,
        workflow=workflow,
        group_or=group_or,
        field=field_a.api_name,
        operator=FieldRuleOperator.EQUAL,
        value='yes',
        api_name='gand-b',
    )
    service = WorkflowService(
        user=owner,
        instance=workflow,
    )

    # act
    service.apply_field_rulesets()

    # assert
    field_b.refresh_from_db()
    assert field_b.is_hidden is True


def test_apply_field_rulesets__cascade_a_b_c__all_hidden():

    """

    Chain A → B → C:
    Source = "no" → A hidden → B hidden → C hidden.
    Cascade must work regardless of evaluation order.

    """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(
        user=owner,
        tasks_count=1,
    )
    task = workflow.tasks.get(number=1)
    source_field = TaskField.objects.create(
        name='Source',
        api_name='source-1',
        type=FieldType.STRING,
        value='no',
        workflow=workflow,
        task=task,
        account=account,
    )
    field_a = TaskField.objects.create(
        name='Field A',
        api_name='field-a',
        type=FieldType.STRING,
        value='a-val',
        is_hidden=False,
        workflow=workflow,
        task=task,
        account=account,
    )
    field_b = TaskField.objects.create(
        name='Field B',
        api_name='field-b',
        type=FieldType.STRING,
        value='b-val',
        is_hidden=False,
        workflow=workflow,
        task=task,
        account=account,
    )
    field_c = TaskField.objects.create(
        name='Field C',
        api_name='field-c',
        type=FieldType.STRING,
        is_hidden=False,
        workflow=workflow,
        task=task,
        account=account,
    )

    ruleset_a = FieldRuleSet.objects.create(
        account=account,
        workflow=workflow,
        field=field_a,
        name='Show A when source = yes',
        type=FieldRuleType.SHOW,
        order=1,
        api_name='rs-show-a',
    )
    gor_a = FieldRuleGroupOr.objects.create(
        account=account,
        workflow=workflow,
        ruleset=ruleset_a,
        api_name='gor-a',
    )
    FieldRuleGroupAnd.objects.create(
        account=account,
        workflow=workflow,
        group_or=gor_a,
        field=source_field.api_name,
        operator=FieldRuleOperator.EQUAL,
        value='yes',
        api_name='gand-a',
    )

    ruleset_b = FieldRuleSet.objects.create(
        account=account,
        workflow=workflow,
        field=field_b,
        name='Show B when A = a-val',
        type=FieldRuleType.SHOW,
        order=2,
        api_name='rs-show-b',
    )
    gor_b = FieldRuleGroupOr.objects.create(
        account=account,
        workflow=workflow,
        ruleset=ruleset_b,
        api_name='gor-b',
    )
    FieldRuleGroupAnd.objects.create(
        account=account,
        workflow=workflow,
        group_or=gor_b,
        field=field_a.api_name,
        operator=FieldRuleOperator.EQUAL,
        value='a-val',
        api_name='gand-b',
    )

    ruleset_c = FieldRuleSet.objects.create(
        account=account,
        workflow=workflow,
        field=field_c,
        name='Show C when B = b-val',
        type=FieldRuleType.SHOW,
        order=3,
        api_name='rs-show-c',
    )
    gor_c = FieldRuleGroupOr.objects.create(
        account=account,
        workflow=workflow,
        ruleset=ruleset_c,
        api_name='gor-c',
    )
    FieldRuleGroupAnd.objects.create(
        account=account,
        workflow=workflow,
        group_or=gor_c,
        field=field_b.api_name,
        operator=FieldRuleOperator.EQUAL,
        value='b-val',
        api_name='gand-c',
    )

    service = WorkflowService(
        user=owner,
        instance=workflow,
    )

    # act
    service.apply_field_rulesets()

    # assert
    field_a.refresh_from_db()
    field_b.refresh_from_db()
    field_c.refresh_from_db()
    assert field_a.is_hidden is True
    assert field_b.is_hidden is True
    assert field_c.is_hidden is True


@pytest.mark.django_db
def test_apply_field_rulesets__cascade_validator_before_settle__ok():

    """

    Chain: Source → A → B, where B has a validator.
    B is created before A so it has a lower field_id and is
    processed first in the dict iteration.  Source = "no" hides A,
    which cascades to hide B.  The validator on B must NOT fire
    during intermediate iterations — only after the cascade
    has stabilized and B is hidden.

    """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(
        user=owner,
        tasks_count=1,
    )
    task = workflow.tasks.get(number=1)
    source_field = TaskField.objects.create(
        name='Source',
        api_name='source-1',
        type=FieldType.STRING,
        value='no',
        workflow=workflow,
        task=task,
        account=account,
    )

    field_b = TaskField.objects.create(
        name='Field B',
        api_name='field-b',
        type=FieldType.STRING,
        value='',
        is_required=True,
        is_hidden=False,
        workflow=workflow,
        task=task,
        account=account,
    )
    field_a = TaskField.objects.create(
        name='Field A',
        api_name='field-a',
        type=FieldType.STRING,
        value='a-val',
        is_hidden=False,
        workflow=workflow,
        task=task,
        account=account,
    )

    ruleset_a = FieldRuleSet.objects.create(
        account=account,
        workflow=workflow,
        field=field_a,
        name='Show A when source = yes',
        type=FieldRuleType.SHOW,
        order=1,
        api_name='rs-show-a',
    )
    gor_a = FieldRuleGroupOr.objects.create(
        account=account,
        workflow=workflow,
        ruleset=ruleset_a,
        api_name='gor-a',
    )
    FieldRuleGroupAnd.objects.create(
        account=account,
        workflow=workflow,
        group_or=gor_a,
        field=source_field.api_name,
        operator=FieldRuleOperator.EQUAL,
        value='yes',
        api_name='gand-a',
    )

    ruleset_b_show = FieldRuleSet.objects.create(
        account=account,
        workflow=workflow,
        field=field_b,
        name='Show B when A = a-val',
        type=FieldRuleType.SHOW,
        order=2,
        api_name='rs-show-b',
    )
    gor_b = FieldRuleGroupOr.objects.create(
        account=account,
        workflow=workflow,
        ruleset=ruleset_b_show,
        api_name='gor-b',
    )
    FieldRuleGroupAnd.objects.create(
        account=account,
        workflow=workflow,
        group_or=gor_b,
        field=field_a.api_name,
        operator=FieldRuleOperator.EQUAL,
        value='a-val',
        api_name='gand-b',
    )

    ruleset_b_val = FieldRuleSet.objects.create(
        account=account,
        workflow=workflow,
        field=field_b,
        name='B must be non-empty',
        type=FieldRuleType.VALIDATOR,
        message='B is required',
        order=3,
        api_name='rs-val-b',
    )
    gor_bv = FieldRuleGroupOr.objects.create(
        account=account,
        workflow=workflow,
        ruleset=ruleset_b_val,
        api_name='gor-bv',
    )
    FieldRuleGroupAnd.objects.create(
        account=account,
        workflow=workflow,
        group_or=gor_bv,
        field=field_b.api_name,
        operator=FieldRuleOperator.NOT_EQUAL,
        value='',
        api_name='gand-bv',
    )

    service = WorkflowService(
        user=owner,
        instance=workflow,
    )

    # act — must not raise FieldRuleCheckServiceException
    service.apply_field_rulesets()

    # assert
    field_a.refresh_from_db()
    field_b.refresh_from_db()
    assert field_a.is_hidden is True
    assert field_b.is_hidden is True


def test_apply_field_rulesets__cascade_source_met__all_visible():

    """

    Chain A → B → C with source = "yes":
    all conditions met → all fields stay visible.

    """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(
        user=owner,
        tasks_count=1,
    )
    task = workflow.tasks.get(number=1)
    source_field = TaskField.objects.create(
        name='Source',
        api_name='source-1',
        type=FieldType.STRING,
        value='yes',
        workflow=workflow,
        task=task,
        account=account,
    )
    field_a = TaskField.objects.create(
        name='Field A',
        api_name='field-a',
        type=FieldType.STRING,
        value='a-val',
        is_hidden=False,
        workflow=workflow,
        task=task,
        account=account,
    )
    field_b = TaskField.objects.create(
        name='Field B',
        api_name='field-b',
        type=FieldType.STRING,
        value='b-val',
        is_hidden=False,
        workflow=workflow,
        task=task,
        account=account,
    )
    field_c = TaskField.objects.create(
        name='Field C',
        api_name='field-c',
        type=FieldType.STRING,
        is_hidden=False,
        workflow=workflow,
        task=task,
        account=account,
    )

    ruleset_a = FieldRuleSet.objects.create(
        account=account,
        workflow=workflow,
        field=field_a,
        name='Show A when source = yes',
        type=FieldRuleType.SHOW,
        order=1,
        api_name='rs-show-a',
    )
    gor_a = FieldRuleGroupOr.objects.create(
        account=account,
        workflow=workflow,
        ruleset=ruleset_a,
        api_name='gor-a',
    )
    FieldRuleGroupAnd.objects.create(
        account=account,
        workflow=workflow,
        group_or=gor_a,
        field=source_field.api_name,
        operator=FieldRuleOperator.EQUAL,
        value='yes',
        api_name='gand-a',
    )

    ruleset_b = FieldRuleSet.objects.create(
        account=account,
        workflow=workflow,
        field=field_b,
        name='Show B when A = a-val',
        type=FieldRuleType.SHOW,
        order=2,
        api_name='rs-show-b',
    )
    gor_b = FieldRuleGroupOr.objects.create(
        account=account,
        workflow=workflow,
        ruleset=ruleset_b,
        api_name='gor-b',
    )
    FieldRuleGroupAnd.objects.create(
        account=account,
        workflow=workflow,
        group_or=gor_b,
        field=field_a.api_name,
        operator=FieldRuleOperator.EQUAL,
        value='a-val',
        api_name='gand-b',
    )

    ruleset_c = FieldRuleSet.objects.create(
        account=account,
        workflow=workflow,
        field=field_c,
        name='Show C when B = b-val',
        type=FieldRuleType.SHOW,
        order=3,
        api_name='rs-show-c',
    )
    gor_c = FieldRuleGroupOr.objects.create(
        account=account,
        workflow=workflow,
        ruleset=ruleset_c,
        api_name='gor-c',
    )
    FieldRuleGroupAnd.objects.create(
        account=account,
        workflow=workflow,
        group_or=gor_c,
        field=field_b.api_name,
        operator=FieldRuleOperator.EQUAL,
        value='b-val',
        api_name='gand-c',
    )

    service = WorkflowService(
        user=owner,
        instance=workflow,
    )

    # act
    service.apply_field_rulesets()

    # assert
    field_a.refresh_from_db()
    field_b.refresh_from_db()
    field_c.refresh_from_db()
    assert field_a.is_hidden is False
    assert field_b.is_hidden is False
    assert field_c.is_hidden is False
