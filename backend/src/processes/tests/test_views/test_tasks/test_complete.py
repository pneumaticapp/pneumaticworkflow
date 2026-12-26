import pytest

from rest_framework import status
from src.authentication.enums import AuthTokenType
from src.authentication.services.guest_auth import GuestJWTAuthService
from src.processes.enums import (
    ConditionAction,
    FieldRuleOperator,
    FieldRuleType,
    FieldSetRuleOperator,
    FieldSetRuleType,
    FieldType,
    OwnerRole,
    OwnerType,
    PerformerType,
    PredicateOperator,
    PredicateType,
    TaskStatus,
    WorkflowStatus,
)
from src.processes.models.workflows.conditions import (
    Condition,
    Predicate,
    Rule,
)
from src.processes.models.workflows.fields import (
    FieldRuleGroupAnd,
    FieldRuleGroupOr,
    FieldRuleSet,
    TaskField,
)
from src.processes.models.workflows.fieldset import (
    FieldSet,
    FieldSetRule,
    FieldSetRuleGroupAnd,
    FieldSetRuleGroupOr,
    FieldSetRuleSet,
)
from src.processes.models.workflows.task import TaskPerformer
from src.processes.models.templates.owner import TemplateOwner
from src.processes.services.exceptions import (
    FieldRuleCheckServiceException,
)
from src.processes.services.workflow_action import (
    WorkflowActionService,
)
from src.processes.tests.fixtures import (
    create_test_account,
    create_test_admin,
    create_test_group,
    create_test_guest,
    create_test_owner,
    create_test_template,
    create_test_user,
    create_test_workflow, create_test_dataset,
)
from src.processes.messages.workflow import MSG_PW_0023
from src.utils.validation import ErrorCode
from src.permissions.enums import PermissionSource
from src.processes.services.workflow_permissions import (
    WorkflowPermissionService,
)

pytestmark = pytest.mark.django_db


def test_complete__next_task_require_all_and_skip_for_starter__ok(
    api_client,
):
    """
    P1: require_completion_by_all + skip_for_starter on the next task
    must not 500 when completing the predecessor via /v2/tasks/:id/complete.

    Minimal reproduction from the RCBA report: clean starter who is not
    a performer on either task; task 2 has both flags true.
    """

    # arrange
    account = create_test_account()
    starter = create_test_owner(account=account)
    performer = create_test_admin(account=account)
    workflow = create_test_workflow(performer, tasks_count=2)
    workflow.workflow_starter = starter
    workflow.save(update_fields=['workflow_starter'])

    task_1 = workflow.tasks.get(number=1)
    task_1.skip_for_starter = True
    task_1.require_completion_by_all = False
    task_1.save(
        update_fields=['skip_for_starter', 'require_completion_by_all'],
    )

    task_2 = workflow.tasks.get(number=2)
    task_2.skip_for_starter = True
    task_2.require_completion_by_all = True
    task_2.save(
        update_fields=['skip_for_starter', 'require_completion_by_all'],
    )

    api_client.token_authenticate(performer)

    # act
    response = api_client.post(f'/v2/tasks/{task_1.id}/complete')

    # assert
    assert response.status_code == 200
    task_1.refresh_from_db()
    task_2.refresh_from_db()
    assert task_1.status == TaskStatus.COMPLETED
    assert task_2.status == TaskStatus.ACTIVE


def test_complete__after_revert_with_skip_on_return_branch__workflow_stuck(
    api_client,
):

    """
             task_1
             /    \\
        task_2    task_3   (complete after the return)
   (skip on return) |
             \\    /
             task_4        (returned, starts when task_2
                            and task_3 are "completed")

    Expected behavior, not a bug: the return from task_4 starts task_3
    and leaves task_2 skipped. Skipped task_2 does not meet
    the "completed" start condition of task_4, so after task_3
    is completed the workflow is running without active tasks.

    For task_4 to start in this scenario, its start condition
    must be: task_2 is "completed or skipped".

    task_2 cannot be left pending instead of skipped: its own start
    condition is passed (task_1 is completed), so the first check
    of the pending tasks would start it. task_2 would be active together
    with task_3, which is not allowed because of its "skip on return"
    """

    # arrange
    owner = create_test_owner()
    workflow = create_test_workflow(
        user=owner,
        tasks_count=4,
        active_task_number=4,
    )
    task_1 = workflow.tasks.get(number=1)
    task_2 = workflow.tasks.get(number=2)
    task_3 = workflow.tasks.get(number=3)
    task_4 = workflow.tasks.get(number=4)
    task_2.skip_on_return = True
    task_2.save(update_fields=['skip_on_return'])

    # Task 3 starts after task 1
    task_3.conditions.all().delete()
    task_3.parents = [task_1.api_name]
    task_3.save(update_fields=['parents'])
    condition_3 = Condition.objects.create(
        task=task_3,
        action=ConditionAction.START_TASK,
        order=0,
    )
    rule_3 = Rule.objects.create(condition=condition_3)
    Predicate.objects.create(
        rule=rule_3,
        operator=PredicateOperator.COMPLETED,
        field_type=PredicateType.TASK,
        field=task_1.api_name,
        value=None,
    )

    # Task 4 starts after tasks 2 and 3 are completed (not skipped)
    task_4.conditions.all().delete()
    task_4.parents = [task_2.api_name, task_3.api_name]
    task_4.save(update_fields=['parents'])
    condition_4 = Condition.objects.create(
        task=task_4,
        action=ConditionAction.START_TASK,
        order=0,
    )
    rule_4 = Rule.objects.create(condition=condition_4)
    Predicate.objects.create(
        rule=rule_4,
        operator=PredicateOperator.COMPLETED,
        field_type=PredicateType.TASK,
        field=task_2.api_name,
        value=None,
    )
    Predicate.objects.create(
        rule=rule_4,
        operator=PredicateOperator.COMPLETED,
        field_type=PredicateType.TASK,
        field=task_3.api_name,
        value=None,
    )

    api_client.token_authenticate(owner)

    # Task 4 is returned: task 3 is active again
    response_revert = api_client.post(
        f'/v2/tasks/{task_4.id}/revert',
        data={'comment': 'text_comment'},
    )

    # act
    response = api_client.post(f'/v2/tasks/{task_3.id}/complete')

    # assert
    assert response_revert.status_code == 204
    assert response.status_code == 200
    workflow.refresh_from_db()
    assert workflow.status == WorkflowStatus.RUNNING
    task_1.refresh_from_db()
    assert task_1.status == TaskStatus.COMPLETED
    task_2.refresh_from_db()
    assert task_2.status == TaskStatus.SKIPPED
    task_3.refresh_from_db()
    assert task_3.status == TaskStatus.COMPLETED
    task_4.refresh_from_db()
    assert task_4.status == TaskStatus.PENDING


def test_complete__response_body__ok(
    mocker,
    api_client,
):

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    user = create_test_admin(account=account)
    workflow = create_test_workflow(user, tasks_count=1)
    task = workflow.tasks.get(number=1)
    service_init_mock = mocker.patch.object(
        WorkflowActionService,
        attribute='__init__',
        return_value=None,
    )
    complete_task_for_user_mock = mocker.patch(
        'src.processes.services.'
        'workflow_action.WorkflowActionService.'
        'complete_task_for_user',
        return_value=task,
    )
    check_delay_workflow_mock = mocker.patch(
        'src.processes.services.'
        'workflow_action.WorkflowActionService.'
        'check_delay_workflow',
    )
    api_client.token_authenticate(owner)

    # act
    response = api_client.post(
        f'/v2/tasks/{task.id}/complete',
    )

    # assert
    assert response.status_code == 200
    assert response.data['id'] == task.id
    assert response.data['name'] == task.name
    assert response.data['api_name'] == task.api_name
    assert response.data['description'] == task.description
    assert response.data['is_urgent'] is False
    assert response.data['date_started_tsp'] == (
        task.date_started.timestamp()
    )
    assert response.data['date_completed_tsp'] is None
    assert response.data['due_date_tsp'] is None
    assert response.data['delay'] is None
    assert response.data['sub_workflows'] == []
    assert response.data['checklists'] == []
    assert response.data['status'] == TaskStatus.ACTIVE

    workflow_data = response.data['workflow']
    assert workflow_data['id'] == workflow.id
    assert workflow_data['name'] == workflow.name
    assert workflow_data['status'] == workflow.status
    assert workflow_data['template_name'] == workflow.get_template_name()
    assert workflow_data['date_completed_tsp'] is None
    service_init_mock.assert_called_once_with(
        workflow=workflow,
        user=owner,
        auth_type=AuthTokenType.USER,
        is_superuser=False,
    )
    complete_task_for_user_mock.assert_called_once_with(
        task=task,
        fields_values=None,
    )
    check_delay_workflow_mock.assert_called_once()


def test_complete__account_owner_not_performer__ok(
    mocker,
    api_client,
):

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    user = create_test_admin(account=account)
    workflow = create_test_workflow(user, tasks_count=1)
    task = workflow.tasks.get(number=1)
    service_init_mock = mocker.patch.object(
        WorkflowActionService,
        attribute='__init__',
        return_value=None,
    )
    complete_task_for_user_mock = mocker.patch(
        'src.processes.services.'
        'workflow_action.WorkflowActionService.'
        'complete_task_for_user',
        return_value=task,
    )
    check_delay_workflow_mock = mocker.patch(
        'src.processes.services.'
        'workflow_action.WorkflowActionService.'
        'check_delay_workflow',
    )
    api_client.token_authenticate(owner)

    # act
    response = api_client.post(
        f'/v2/tasks/{task.id}/complete',
    )

    # assert
    assert response.status_code == 200
    service_init_mock.assert_called_once_with(
        workflow=workflow,
        user=owner,
        auth_type=AuthTokenType.USER,
        is_superuser=False,
    )
    complete_task_for_user_mock.assert_called_once_with(
        task=task,
        fields_values=None,
    )
    check_delay_workflow_mock.assert_called_once()


def test_complete__group_performer__ok(
    mocker,
    api_client,
):

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(owner, tasks_count=1)
    performer = create_test_admin(
        account=account,
        email='test@test.test',
    )
    group = create_test_group(account, users=[performer])
    task = workflow.tasks.get(number=1)
    TaskPerformer.objects.create(
        task_id=task.id,
        type=PerformerType.GROUP,
        group_id=group.id,
    )
    service_init_mock = mocker.patch.object(
        WorkflowActionService,
        attribute='__init__',
        return_value=None,
    )
    complete_task_for_user_mock = mocker.patch(
        'src.processes.services.'
        'workflow_action.WorkflowActionService.'
        'complete_task_for_user',
        return_value=task,
    )
    check_delay_workflow_mock = mocker.patch(
        'src.processes.services.'
        'workflow_action.WorkflowActionService.'
        'check_delay_workflow',
    )
    api_client.token_authenticate(performer)

    # act
    response = api_client.post(
        f'/v2/tasks/{task.id}/complete',
    )

    # assert
    assert response.status_code == 200
    assert response.data['id'] == task.id
    service_init_mock.assert_called_once_with(
        workflow=workflow,
        user=performer,
        auth_type=AuthTokenType.USER,
        is_superuser=False,
    )
    complete_task_for_user_mock.assert_called_once_with(
        task=task,
        fields_values=None,
    )
    check_delay_workflow_mock.assert_called_once()


def test_complete__user_performer__ok(
    mocker,
    api_client,
):

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(owner, tasks_count=1)
    task = workflow.tasks.get(number=1)
    performer = create_test_admin(
        account=account,
        email='test@test.test',
    )
    task.performers.add(performer)
    service_init_mock = mocker.patch.object(
        WorkflowActionService,
        attribute='__init__',
        return_value=None,
    )
    complete_task_by_user_mock = mocker.patch(
        'src.processes.services.'
        'workflow_action.WorkflowActionService.'
        'complete_task_for_user',
        return_value=task,
    )
    check_delay_workflow_mock = mocker.patch(
        'src.processes.services.'
        'workflow_action.WorkflowActionService.'
        'check_delay_workflow',
    )
    api_client.token_authenticate(performer)
    task = workflow.tasks.get(number=1)

    # act
    response = api_client.post(
        f'/v2/tasks/{task.id}/complete',
    )

    # assert
    assert response.status_code == 200
    assert response.data['id'] == task.id
    service_init_mock.assert_called_once_with(
        workflow=workflow,
        user=performer,
        auth_type=AuthTokenType.USER,
        is_superuser=False,
    )
    complete_task_by_user_mock.assert_called_once_with(
        task=task,
        fields_values=None,
    )
    check_delay_workflow_mock.assert_called_once()


def test_complete__guest__ok(
    mocker,
    api_client,
):
    # arrange
    account = create_test_account()
    account_owner = create_test_user(account=account)
    guest = create_test_guest(account=account)
    workflow = create_test_workflow(account_owner, tasks_count=1)
    task = workflow.tasks.first()
    TaskPerformer.objects.create(
        task_id=task.id,
        user_id=guest.id,
    )
    str_token = GuestJWTAuthService.get_str_token(
        task_id=task.id,
        user_id=guest.id,
        account_id=account.id,
    )
    service_init_mock = mocker.patch.object(
        WorkflowActionService,
        attribute='__init__',
        return_value=None,
    )
    complete_task_for_user_mock = mocker.patch(
        'src.processes.services.'
        'workflow_action.WorkflowActionService.'
        'complete_task_for_user',
        return_value=task,
    )
    check_delay_workflow_mock = mocker.patch(
        'src.processes.services.'
        'workflow_action.WorkflowActionService.'
        'check_delay_workflow',
    )

    # act
    response = api_client.post(
        f'/v2/tasks/{task.id}/complete',
        **{'X-Guest-Authorization': str_token},

    )
    # assert
    assert response.status_code == 200
    assert response.data['id'] == task.id
    service_init_mock.assert_called_once_with(
        workflow=workflow,
        user=guest,
        auth_type=AuthTokenType.GUEST,
        is_superuser=False,
    )
    complete_task_for_user_mock.assert_called_once_with(
        task=task,
        fields_values=None,
    )
    check_delay_workflow_mock.assert_called_once()


def test_complete__user_not_performer__permission_denied(
    mocker,
    api_client,
):

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(owner, tasks_count=1)
    task = workflow.tasks.get(number=1)
    user = create_test_admin(account=account)
    WorkflowPermissionService(workflow).grant_view(
        user=user,
        source_type=PermissionSource.PERFORMER,
        source_id=0,
    )
    service_init_mock = mocker.patch.object(
        WorkflowActionService,
        attribute='__init__',
        return_value=None,
    )
    complete_task_by_user_mock = mocker.patch(
        'src.processes.services.'
        'workflow_action.WorkflowActionService.'
        'complete_task_for_user',
        return_value=task,
    )
    check_delay_workflow_mock = mocker.patch(
        'src.processes.services.'
        'workflow_action.WorkflowActionService.'
        'check_delay_workflow',
    )
    api_client.token_authenticate(user)
    task = workflow.tasks.get(number=1)

    # act
    response = api_client.post(
        f'/v2/tasks/{task.id}/complete',
    )

    # assert
    assert response.status_code == 403
    service_init_mock.assert_not_called()
    complete_task_by_user_mock.assert_not_called()
    check_delay_workflow_mock.assert_not_called()


def test_complete__not_authorized__permission_denied(
    mocker,
    api_client,
):

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(owner, tasks_count=1)
    task = workflow.tasks.get(number=1)
    service_init_mock = mocker.patch.object(
        WorkflowActionService,
        attribute='__init__',
        return_value=None,
    )
    complete_task_for_user_mock = mocker.patch(
        'src.processes.services.'
        'workflow_action.WorkflowActionService.'
        'complete_task_for_user',
        return_value=task,
    )
    check_delay_workflow_mock = mocker.patch(
        'src.processes.services.'
        'workflow_action.WorkflowActionService.'
        'check_delay_workflow',
    )

    # act
    response = api_client.post(
        f'/v2/tasks/{task.id}/complete',
    )

    # assert
    assert response.status_code == 401
    service_init_mock.assert_not_called()
    complete_task_for_user_mock.assert_not_called()
    check_delay_workflow_mock.assert_not_called()


def test_complete__fields_values__ok(
    mocker,
    api_client,
):

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(owner, tasks_count=1)
    task = workflow.tasks.get(number=1)
    performer = create_test_admin(
        account=account,
        email='test@test.test',
    )
    task.performers.add(performer)
    service_init_mock = mocker.patch.object(
        WorkflowActionService,
        attribute='__init__',
        return_value=None,
    )
    complete_task_by_user_mock = mocker.patch(
        'src.processes.services.'
        'workflow_action.WorkflowActionService.'
        'complete_task_for_user',
        return_value=task,
    )
    check_delay_workflow_mock = mocker.patch(
        'src.processes.services.'
        'workflow_action.WorkflowActionService.'
        'check_delay_workflow',
    )
    fields_data = {
        'field_1': 'value_1',
        'field_2': 2,
    }
    api_client.token_authenticate(performer)
    task = workflow.tasks.get(number=1)

    # act
    response = api_client.post(
        f'/v2/tasks/{task.id}/complete',
        data={
            'output': fields_data,
        },
    )

    # assert
    assert response.status_code == 200
    assert response.data['id'] == task.id
    service_init_mock.assert_called_once_with(
        workflow=workflow,
        user=performer,
        auth_type=AuthTokenType.USER,
        is_superuser=False,
    )
    complete_task_by_user_mock.assert_called_once_with(
        task=task,
        fields_values=fields_data,
    )
    check_delay_workflow_mock.assert_called_once()


def test_complete__empty_fields_data__ok(
    mocker,
    api_client,
):

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(owner, tasks_count=1)
    task = workflow.tasks.get(number=1)
    performer = create_test_admin(
        account=account,
        email='test@test.test',
    )
    task.performers.add(performer)
    service_init_mock = mocker.patch.object(
        WorkflowActionService,
        attribute='__init__',
        return_value=None,
    )
    complete_task_by_user_mock = mocker.patch(
        'src.processes.services.'
        'workflow_action.WorkflowActionService.'
        'complete_task_for_user',
        return_value=task,
    )
    check_delay_workflow_mock = mocker.patch(
        'src.processes.services.'
        'workflow_action.WorkflowActionService.'
        'check_delay_workflow',
    )
    api_client.token_authenticate(performer)
    task = workflow.tasks.get(number=1)

    # act
    response = api_client.post(
        f'/v2/tasks/{task.id}/complete',
        data={
            'output': {},
        },
    )

    # assert
    assert response.status_code == 200
    assert response.data['id'] == task.id
    service_init_mock.assert_called_once_with(
        workflow=workflow,
        user=performer,
        auth_type=AuthTokenType.USER,
        is_superuser=False,
    )
    complete_task_by_user_mock.assert_called_once_with(
        task=task,
        fields_values={},
    )
    check_delay_workflow_mock.assert_called_once()


def test_complete__field_with_dataset__ok(
    mocker,
    api_client,
):

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    dataset = create_test_dataset(account=account, items_count=1)
    dataset_item = dataset.items.get(order=1)
    workflow = create_test_workflow(user=user, tasks_count=1)
    task = workflow.tasks.get(number=1)
    field = TaskField.objects.create(
        type=FieldType.DROPDOWN,
        name='dropdown',
        task=task,
        value=dataset_item.value,
        workflow=workflow,
        account=account,
        dataset=dataset,
    )
    service_init_mock = mocker.patch.object(
        WorkflowActionService,
        attribute='__init__',
        return_value=None,
    )
    complete_task_by_user_mock = mocker.patch(
        'src.processes.services.'
        'workflow_action.WorkflowActionService.'
        'complete_task_for_user',
        return_value=task,
    )
    check_delay_workflow_mock = mocker.patch(
        'src.processes.services.'
        'workflow_action.WorkflowActionService.'
        'check_delay_workflow',
    )
    fields_data = {
        field.api_name: dataset_item.value,
    }
    api_client.token_authenticate(user)

    # act
    response = api_client.post(
        f'/v2/tasks/{task.id}/complete',
        data={
            'output': fields_data,
        },
    )

    # assert
    assert response.status_code == 200
    assert response.data['id'] == task.id
    field_data = response.data['output'][0]
    assert field_data['id'] == field.id
    assert field_data['type'] == FieldType.DROPDOWN
    assert field_data['selections'] == [dataset_item.value]
    service_init_mock.assert_called_once_with(
        workflow=workflow,
        user=user,
        auth_type=AuthTokenType.USER,
        is_superuser=False,
    )
    complete_task_by_user_mock.assert_called_once_with(
        task=task,
        fields_values=fields_data,
    )
    check_delay_workflow_mock.assert_called_once()


def test_complete__guest_another_workflow__permission_denied(
    mocker,
    api_client,
):

    # arrange
    account = create_test_account()
    account_owner = create_test_user(account=account)
    workflow_1 = create_test_workflow(account_owner, tasks_count=1)
    task_1 = workflow_1.tasks.get(number=1)
    guest_1 = create_test_guest(account=account)
    TaskPerformer.objects.create(
        task_id=task_1.id,
        user_id=guest_1.id,
    )
    GuestJWTAuthService.get_str_token(
        task_id=task_1.id,
        user_id=guest_1.id,
        account_id=account.id,
    )

    workflow_2 = create_test_workflow(account_owner, tasks_count=1)
    task_2 = workflow_2.tasks.get(number=1)
    guest_2 = create_test_guest(
        account=account,
        email='guest2@test.test',
    )
    TaskPerformer.objects.create(
        task_id=task_2.id,
        user_id=guest_2.id,
    )
    str_token_2 = GuestJWTAuthService.get_str_token(
        task_id=task_2.id,
        user_id=guest_2.id,
        account_id=account.id,
    )
    service_init_mock = mocker.patch.object(
        WorkflowActionService,
        attribute='__init__',
        return_value=None,
    )
    complete_task_for_user_mock = mocker.patch(
        'src.processes.services.'
        'workflow_action.WorkflowActionService.'
        'complete_task_for_user',
    )
    check_delay_workflow_mock = mocker.patch(
        'src.processes.services.'
        'workflow_action.WorkflowActionService.'
        'check_delay_workflow',
    )

    # act
    response = api_client.post(
        f'/v2/tasks/{task_1.id}/complete',
        **{'X-Guest-Authorization': str_token_2},
    )

    # assert
    assert response.status_code == 403
    service_init_mock.assert_not_called()
    complete_task_for_user_mock.assert_not_called()
    check_delay_workflow_mock.assert_not_called()


def test_complete__guest_another_workflow_task__permission_denied(
    mocker,
    api_client,
):

    # arrange
    account = create_test_account()
    account_owner = create_test_owner(account=account)
    workflow = create_test_workflow(
        account_owner,
        tasks_count=2,
        active_task_number=2,
    )
    task_1 = workflow.tasks.get(number=1)
    guest_1 = create_test_guest(account=account)
    TaskPerformer.objects.create(
        task_id=task_1.id,
        user_id=guest_1.id,
    )
    GuestJWTAuthService.get_str_token(
        task_id=task_1.id,
        user_id=guest_1.id,
        account_id=account.id,
    )

    task_2 = workflow.tasks.get(number=2)
    guest_2 = create_test_guest(
        account=account,
        email='guest2@test.test',
    )
    TaskPerformer.objects.create(
        task_id=task_2.id,
        user_id=guest_2.id,
    )
    str_token_2 = GuestJWTAuthService.get_str_token(
        task_id=task_2.id,
        user_id=guest_2.id,
        account_id=account.id,
    )
    service_init_mock = mocker.patch.object(
        WorkflowActionService,
        attribute='__init__',
        return_value=None,
    )
    complete_task_for_user_mock = mocker.patch(
        'src.processes.services.'
        'workflow_action.WorkflowActionService.'
        'complete_task_for_user',
    )
    check_delay_workflow_mock = mocker.patch(
        'src.processes.services.'
        'workflow_action.WorkflowActionService.'
        'check_delay_workflow',
    )

    # act
    response = api_client.post(
        f'/v2/tasks/{task_1.id}/complete',
        **{'X-Guest-Authorization': str_token_2},
    )

    # assert
    assert response.status_code == 403
    service_init_mock.assert_not_called()
    complete_task_for_user_mock.assert_not_called()
    check_delay_workflow_mock.assert_not_called()


@pytest.mark.parametrize(
    'output',
    (
        ([], 'Expected a dictionary of items but got type "list".'),
        ('null', 'Expected a dictionary of items but got type "str".'),
        (123, 'Expected a dictionary of items but got type "int".'),
    ),
)
def test_complete__invalid_output__validation_error(
    mocker,
    api_client,
    output,
):

    # arrange
    output, message = output
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(owner, tasks_count=1)
    task = workflow.tasks.get(number=1)
    service_init_mock = mocker.patch.object(
        WorkflowActionService,
        attribute='__init__',
        return_value=None,
    )
    complete_task_by_user_mock = mocker.patch(
        'src.processes.services.'
        'workflow_action.WorkflowActionService.'
        'complete_task_for_user',
        return_value=task,
    )
    check_delay_workflow_mock = mocker.patch(
        'src.processes.services.'
        'workflow_action.WorkflowActionService.'
        'check_delay_workflow',
    )
    api_client.token_authenticate(owner)
    task = workflow.tasks.get(number=1)

    # act
    response = api_client.post(
        f'/v2/tasks/{task.id}/complete',
        data={
            'output': output,
        },
    )

    # assert
    assert response.status_code == 400
    assert response.data['message'] == message
    assert response.data['code'] == ErrorCode.VALIDATION_ERROR
    service_init_mock.assert_not_called()
    complete_task_by_user_mock.assert_not_called()
    check_delay_workflow_mock.assert_not_called()


def test_task_complete__template_starter_own_workflow__forbidden(api_client):
    # arrange
    account = create_test_account()
    template_owner = create_test_user(account=account)
    template = create_test_template(template_owner)

    starter_user = create_test_user(
        account=account,
        email='starter@test.com',
        is_admin=False,
        is_account_owner=False,
    )

    TemplateOwner.objects.create(
        role=OwnerRole.STARTER,
        template=template,
        type=OwnerType.USER,
        user=starter_user,
        account=account,
    )

    workflow = create_test_workflow(template=template, user=starter_user)
    task = workflow.tasks.order_by('number').first()

    api_client.token_authenticate(starter_user)

    # act
    response = api_client.post(f'/v2/tasks/{task.id}/complete')

    # assert
    # Starter is not a performer, should be forbidden
    assert response.status_code == status.HTTP_403_FORBIDDEN


def test_complete__field_rule_check_service_exception__validation_error(
    api_client,
    mocker,
):
    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(owner, tasks_count=1)
    task = workflow.tasks.get(number=1)

    mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService.'
        'complete_task_for_user',
        side_effect=FieldRuleCheckServiceException(
            field_api_name='score-field',
            message='Score must be greater than 10',
        ),
    )
    api_client.token_authenticate(owner)

    # act
    response = api_client.post(
        f'/v2/tasks/{task.id}/complete',
        data={'output': {'score-field': '5'}},
    )

    # assert
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.data['code'] == ErrorCode.VALIDATION_ERROR
    assert response.data['message'] == 'Score must be greater than 10'
    assert response.data['details']['api_name'] == 'score-field'


def test_complete__field_rule_show_rule__updates_is_hidden(api_client):
    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(owner, tasks_count=1)
    task = workflow.tasks.get(number=1)

    source_field = TaskField.objects.create(
        name='Choice',
        api_name='choice-field',
        type=FieldType.STRING,
        value='',
        workflow=workflow,
        task=task,
        account=account,
    )
    target_field = TaskField.objects.create(
        name='Dependent Field',
        api_name='dep-field',
        type=FieldType.STRING,
        workflow=workflow,
        task=task,
        account=account,
        is_hidden=True,
    )
    ruleset = FieldRuleSet.objects.create(
        account=account,
        workflow=workflow,
        field=target_field,
        name='Show dep when Choice is yes',
        type=FieldRuleType.SHOW,
        order=1,
        api_name='ruleset-show-dep',
    )
    group_or = FieldRuleGroupOr.objects.create(
        account=account,
        workflow=workflow,
        ruleset=ruleset,
        api_name='group-or-dep',
    )
    FieldRuleGroupAnd.objects.create(
        account=account,
        workflow=workflow,
        group_or=group_or,
        field=source_field.api_name,
        operator=FieldRuleOperator.EQUAL,
        value='yes',
        api_name='group-and-dep',
    )
    api_client.token_authenticate(owner)

    # act
    response = api_client.post(
        f'/v2/tasks/{task.id}/complete',
        data={'output': {source_field.api_name: 'yes'}},
    )

    # assert
    assert response.status_code == status.HTTP_200_OK
    target_field.refresh_from_db()
    assert target_field.is_hidden is False
    source_field.refresh_from_db()
    assert source_field.value == 'yes'


def test_complete__required_field_on_next_step__not_blocked(api_client):

    """ Required field on Step 2 does not block completing Step 1
        when Step 1 has a Show ruleset. """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(owner, tasks_count=2)
    task_1 = workflow.tasks.get(number=1)
    task_2 = workflow.tasks.get(number=2)

    source_field = TaskField.objects.create(
        name='Trigger',
        api_name='trigger-field',
        type=FieldType.STRING,
        value='',
        workflow=workflow,
        task=task_1,
        account=account,
    )
    hidden_field = TaskField.objects.create(
        name='Hidden on Step1',
        api_name='hidden-step1',
        type=FieldType.STRING,
        workflow=workflow,
        task=task_1,
        account=account,
        is_hidden=True,
    )
    ruleset = FieldRuleSet.objects.create(
        account=account,
        workflow=workflow,
        field=hidden_field,
        name='Show when trigger=yes',
        type=FieldRuleType.SHOW,
        order=1,
        api_name='ruleset-show-hidden',
    )
    group_or = FieldRuleGroupOr.objects.create(
        account=account,
        workflow=workflow,
        ruleset=ruleset,
        api_name='group-or-hidden',
    )
    FieldRuleGroupAnd.objects.create(
        account=account,
        workflow=workflow,
        group_or=group_or,
        field=source_field.api_name,
        operator=FieldRuleOperator.EQUAL,
        value='yes',
        api_name='group-and-hidden',
    )
    TaskField.objects.create(
        name='Step2 Required',
        api_name='step2-req',
        type=FieldType.STRING,
        workflow=workflow,
        task=task_2,
        account=account,
        is_required=True,
        value='',
    )
    api_client.token_authenticate(owner)

    # act
    response = api_client.post(
        f'/v2/tasks/{task_1.id}/complete',
        data={'output': {source_field.api_name: 'no'}},
    )

    # assert
    assert response.status_code == status.HTTP_200_OK


def test_complete__required_field_show_rule_visible__validation_error(
    api_client,
):

    """ Required field on current task with Show rule that makes it
        visible must still be validated (empty → 400). """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(owner, tasks_count=1)
    task = workflow.tasks.get(number=1)

    source_field = TaskField.objects.create(
        name='Trigger',
        api_name='trigger',
        type=FieldType.STRING,
        value='',
        workflow=workflow,
        task=task,
        account=account,
    )
    required_field = TaskField.objects.create(
        name='Must fill',
        api_name='must-fill',
        type=FieldType.STRING,
        workflow=workflow,
        task=task,
        account=account,
        is_required=True,
        is_hidden=True,
        value='',
    )
    ruleset = FieldRuleSet.objects.create(
        account=account,
        workflow=workflow,
        field=required_field,
        name='Show when trigger=show',
        type=FieldRuleType.SHOW,
        order=1,
        api_name='ruleset-show-must',
    )
    group_or = FieldRuleGroupOr.objects.create(
        account=account,
        workflow=workflow,
        ruleset=ruleset,
        api_name='group-or-must',
    )
    FieldRuleGroupAnd.objects.create(
        account=account,
        workflow=workflow,
        group_or=group_or,
        field=source_field.api_name,
        operator=FieldRuleOperator.EQUAL,
        value='show',
        api_name='group-and-must',
    )
    api_client.token_authenticate(owner)

    # act — trigger='show' makes required_field visible but it's empty
    response = api_client.post(
        f'/v2/tasks/{task.id}/complete',
        data={'output': {source_field.api_name: 'show'}},
    )

    # assert
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.data['code'] == ErrorCode.VALIDATION_ERROR
    assert response.data['details']['api_name'] == 'must-fill'


def test_complete__required_field_show_rule_hidden__ok(api_client):

    """ Required field on current task with Show rule that keeps it
        hidden should not block task completion. """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(owner, tasks_count=1)
    task = workflow.tasks.get(number=1)

    source_field = TaskField.objects.create(
        name='Trigger',
        api_name='trigger-h',
        type=FieldType.STRING,
        value='',
        workflow=workflow,
        task=task,
        account=account,
    )
    required_field = TaskField.objects.create(
        name='Must fill',
        api_name='must-fill-h',
        type=FieldType.STRING,
        workflow=workflow,
        task=task,
        account=account,
        is_required=True,
        is_hidden=True,
        value='',
    )
    ruleset = FieldRuleSet.objects.create(
        account=account,
        workflow=workflow,
        field=required_field,
        name='Show when trigger=show',
        type=FieldRuleType.SHOW,
        order=1,
        api_name='ruleset-show-hidden',
    )
    group_or = FieldRuleGroupOr.objects.create(
        account=account,
        workflow=workflow,
        ruleset=ruleset,
        api_name='group-or-hidden',
    )
    FieldRuleGroupAnd.objects.create(
        account=account,
        workflow=workflow,
        group_or=group_or,
        field=source_field.api_name,
        operator=FieldRuleOperator.EQUAL,
        value='show',
        api_name='group-and-hidden',
    )
    api_client.token_authenticate(owner)

    # act — trigger != 'show' → required_field stays hidden
    response = api_client.post(
        f'/v2/tasks/{task.id}/complete',
        data={'output': {source_field.api_name: 'no'}},
    )

    # assert
    assert response.status_code == status.HTTP_200_OK


def test_complete__required_field_show_rule_hidden_empty_str__ok(
    api_client,
):

    """ Required field kept hidden by a Show rule does not block
        completion when the client sends an empty string for it. """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(owner, tasks_count=1)
    task = workflow.tasks.get(number=1)

    source_field = TaskField.objects.create(
        name='Trigger',
        api_name='trigger-h',
        type=FieldType.STRING,
        value='',
        workflow=workflow,
        task=task,
        account=account,
    )
    required_field = TaskField.objects.create(
        name='Must fill',
        api_name='must-fill-h',
        type=FieldType.STRING,
        workflow=workflow,
        task=task,
        account=account,
        is_required=True,
        is_hidden=True,
        value='',
    )
    ruleset = FieldRuleSet.objects.create(
        account=account,
        workflow=workflow,
        field=required_field,
        name='Show when trigger=show',
        type=FieldRuleType.SHOW,
        order=1,
        api_name='ruleset-show-hidden',
    )
    group_or = FieldRuleGroupOr.objects.create(
        account=account,
        workflow=workflow,
        ruleset=ruleset,
        api_name='group-or-hidden',
    )
    FieldRuleGroupAnd.objects.create(
        account=account,
        workflow=workflow,
        group_or=group_or,
        field=source_field.api_name,
        operator=FieldRuleOperator.EQUAL,
        value='show',
        api_name='group-and-hidden',
    )
    api_client.token_authenticate(owner)

    # act — trigger != 'show' → required_field stays hidden
    response = api_client.post(
        f'/v2/tasks/{task.id}/complete',
        data={
            'output': {
                source_field.api_name: 'no',
                required_field.api_name: '',
            },
        },
    )

    # assert
    assert response.status_code == status.HTTP_200_OK
    required_field.refresh_from_db()
    assert required_field.is_hidden is True
    assert required_field.value == ''
    source_field.refresh_from_db()
    assert source_field.value == 'no'


def test_complete__required_field_key_omitted__validation_error(
    api_client,
):

    """ Required field not sent in output at all must be caught
        by server-side validation (API bypass). """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(owner, tasks_count=1)
    task = workflow.tasks.get(number=1)

    TaskField.objects.create(
        name='Must fill',
        api_name='required-text',
        type=FieldType.STRING,
        is_required=True,
        value='',
        workflow=workflow,
        task=task,
        account=account,
    )

    api_client.token_authenticate(owner)

    # act — required field key is NOT included in output
    response = api_client.post(
        f'/v2/tasks/{task.id}/complete',
        data={'output': {}},
    )

    # assert
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.data['code'] == ErrorCode.VALIDATION_ERROR
    assert response.data['message'] == MSG_PW_0023
    assert response.data['details']['api_name'] == 'required-text'


def test_complete__required_field_partial_output__validation_error(
    api_client,
):

    """ Two fields on the task, one optional is sent, one required
        is omitted — server must reject. """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(owner, tasks_count=1)
    task = workflow.tasks.get(number=1)

    TaskField.objects.create(
        name='Optional note',
        api_name='optional-note',
        type=FieldType.STRING,
        is_required=False,
        value='',
        workflow=workflow,
        task=task,
        account=account,
    )
    TaskField.objects.create(
        name='Mandatory name',
        api_name='mandatory-name',
        type=FieldType.STRING,
        is_required=True,
        value='',
        workflow=workflow,
        task=task,
        account=account,
    )

    api_client.token_authenticate(owner)

    # act — only optional field sent, required omitted
    response = api_client.post(
        f'/v2/tasks/{task.id}/complete',
        data={'output': {'optional-note': 'some text'}},
    )

    # assert
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.data['code'] == ErrorCode.VALIDATION_ERROR
    assert response.data['message'] == MSG_PW_0023
    assert response.data['details']['api_name'] == 'mandatory-name'


def test_complete__required_hidden_field_key_omitted__ok(
    api_client,
):

    """ Hidden required field not sent in output must NOT block
        task completion. """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(owner, tasks_count=1)
    task = workflow.tasks.get(number=1)

    TaskField.objects.create(
        name='Hidden required',
        api_name='hidden-req',
        type=FieldType.STRING,
        is_required=True,
        is_hidden=True,
        value='',
        workflow=workflow,
        task=task,
        account=account,
    )

    api_client.token_authenticate(owner)

    # act
    response = api_client.post(
        f'/v2/tasks/{task.id}/complete',
        data={'output': {}},
    )

    # assert
    assert response.status_code == status.HTTP_200_OK


def test_complete__required_field_with_value__ok(
    api_client,
):

    """ Required field that already has a value should not block
        completion even when key is omitted from output. """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(owner, tasks_count=1)
    task = workflow.tasks.get(number=1)

    TaskField.objects.create(
        name='Pre-filled',
        api_name='prefilled-req',
        type=FieldType.STRING,
        is_required=True,
        value='already set',
        workflow=workflow,
        task=task,
        account=account,
    )

    api_client.token_authenticate(owner)

    # act
    response = api_client.post(
        f'/v2/tasks/{task.id}/complete',
        data={'output': {}},
    )

    # assert
    assert response.status_code == status.HTTP_200_OK


def test_complete__required_fieldset_field_omitted__validation_error(
    api_client,
):

    """ Required field inside a FieldSet not sent in output
        must also be caught by server-side validation. """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(owner, tasks_count=1)
    task = workflow.tasks.get(number=1)

    fieldset = FieldSet.objects.create(
        account=account,
        workflow=workflow,
        task=task,
        name='Details',
    )
    TaskField.objects.create(
        name='FS required',
        api_name='fs-required',
        type=FieldType.STRING,
        is_required=True,
        value='',
        workflow=workflow,
        fieldset=fieldset,
        account=account,
    )

    api_client.token_authenticate(owner)

    # act
    response = api_client.post(
        f'/v2/tasks/{task.id}/complete',
        data={'output': {}},
    )

    # assert
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.data['code'] == ErrorCode.VALIDATION_ERROR
    assert response.data['message'] == MSG_PW_0023
    assert response.data['details']['api_name'] == 'fs-required'


def test_complete__required_field_before_sum_rule__validation_error(
    api_client,
):

    """

    BUG-OC regression: when both a required field is empty and
    a sum rule would fail, the required-field error (MSG_PW_0023)
    is returned — not the sum-rule error.

    """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(owner, tasks_count=1)
    task = workflow.tasks.get(number=1)

    fieldset = FieldSet.objects.create(
        account=account,
        workflow=workflow,
        task=task,
        name='Allocation',
    )
    TaskField.objects.create(
        name='Recipient',
        api_name='recipient',
        type=FieldType.STRING,
        is_required=True,
        value='',
        workflow=workflow,
        fieldset=fieldset,
        account=account,
    )
    field_a = TaskField.objects.create(
        name='Part A',
        api_name='part-a',
        type=FieldType.NUMBER,
        value='30',
        workflow=workflow,
        fieldset=fieldset,
        account=account,
    )
    field_b = TaskField.objects.create(
        name='Part B',
        api_name='part-b',
        type=FieldType.NUMBER,
        value='20',
        workflow=workflow,
        fieldset=fieldset,
        account=account,
    )
    ruleset = FieldSetRuleSet.objects.create(
        account=account,
        workflow=workflow,
        fieldset=fieldset,
    )
    ruleset.fields.add(field_a, field_b)
    group_or = FieldSetRuleGroupOr.objects.create(
        account=account,
        workflow=workflow,
        ruleset=ruleset,
    )
    FieldSetRuleGroupAnd.objects.create(
        account=account,
        workflow=workflow,
        group_or=group_or,
        operator=FieldSetRuleOperator.SUM_EQUAL,
        value='100',
    )
    api_client.token_authenticate(owner)

    # act
    response = api_client.post(
        f'/v2/tasks/{task.id}/complete',
        data={'output': {}},
    )

    # assert — required-field error, not sum error
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.data['code'] == ErrorCode.VALIDATION_ERROR
    assert response.data['message'] == MSG_PW_0023
    assert response.data['details']['api_name'] == 'recipient'


def test_complete__legacy_fieldset_rule_validated__validation_error(
    api_client,
):

    """

    BUG-OF regression: fieldsets with only deprecated FieldSetRule
    (no FieldSetRuleSet) must still be validated on task completion.

    """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(owner, tasks_count=1)
    task = workflow.tasks.get(number=1)

    fieldset = FieldSet.objects.create(
        account=account,
        workflow=workflow,
        task=task,
        name='Budget',
    )
    field_1 = TaskField.objects.create(
        name='Part 1',
        api_name='part-1',
        type=FieldType.NUMBER,
        value='30',
        workflow=workflow,
        fieldset=fieldset,
        account=account,
    )
    field_2 = TaskField.objects.create(
        name='Part 2',
        api_name='part-2',
        type=FieldType.NUMBER,
        value='20',
        workflow=workflow,
        fieldset=fieldset,
        account=account,
    )
    rule = FieldSetRule.objects.create(
        account=account,
        fieldset=fieldset,
        type=FieldSetRuleType.SUM_EQUAL,
        value='100',
    )
    field_1.rules.add(rule)
    field_2.rules.add(rule)

    api_client.token_authenticate(owner)

    # act
    response = api_client.post(
        f'/v2/tasks/{task.id}/complete',
        data={'output': {}},
    )

    # assert — sum error from legacy FieldSetRule
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.data['code'] == ErrorCode.VALIDATION_ERROR


def test_complete__fieldset_sum_equal_hidden_field__ok(api_client):

    """ 5B: Task fieldset with SUM_EQUAL, one required number
        field hidden by Show rule.  Hidden field excluded from
        sum, sum of visible fields matches → 200. """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(owner, tasks_count=1)
    task = workflow.tasks.get(number=1)

    source_field = TaskField.objects.create(
        name='Trigger',
        api_name='trigger-5b',
        type=FieldType.STRING,
        value='',
        workflow=workflow,
        task=task,
        account=account,
    )
    fieldset = FieldSet.objects.create(
        account=account,
        workflow=workflow,
        task=task,
        name='Allocation',
    )
    visible_field = TaskField.objects.create(
        name='Visible part',
        api_name='vis-part',
        type=FieldType.NUMBER,
        value='',
        is_required=True,
        workflow=workflow,
        fieldset=fieldset,
        account=account,
    )
    hidden_field = TaskField.objects.create(
        name='Hidden part',
        api_name='hid-part',
        type=FieldType.NUMBER,
        value='',
        is_required=True,
        is_hidden=True,
        workflow=workflow,
        fieldset=fieldset,
        account=account,
    )
    ruleset = FieldSetRuleSet.objects.create(
        account=account,
        workflow=workflow,
        fieldset=fieldset,
    )
    ruleset.fields.add(visible_field, hidden_field)
    group_or = FieldSetRuleGroupOr.objects.create(
        account=account,
        workflow=workflow,
        ruleset=ruleset,
    )
    FieldSetRuleGroupAnd.objects.create(
        account=account,
        workflow=workflow,
        group_or=group_or,
        operator=FieldSetRuleOperator.SUM_EQUAL,
        value='100',
    )
    show_ruleset = FieldRuleSet.objects.create(
        account=account,
        workflow=workflow,
        field=hidden_field,
        name='Show when trigger=show',
        type=FieldRuleType.SHOW,
        order=0,
        api_name='show-hid-5b',
    )
    show_or = FieldRuleGroupOr.objects.create(
        account=account,
        workflow=workflow,
        ruleset=show_ruleset,
        api_name='show-or-5b',
    )
    FieldRuleGroupAnd.objects.create(
        account=account,
        workflow=workflow,
        group_or=show_or,
        field=source_field.api_name,
        operator=FieldRuleOperator.EQUAL,
        value='show',
        api_name='show-and-5b',
    )
    api_client.token_authenticate(owner)

    # act — trigger='no' → hidden_field stays hidden, sum = 100
    response = api_client.post(
        f'/v2/tasks/{task.id}/complete',
        data={
            'output': {
                source_field.api_name: 'no',
                visible_field.api_name: 100,
            },
        },
    )

    # assert
    assert response.status_code == status.HTTP_200_OK
    hidden_field.refresh_from_db()
    assert hidden_field.is_hidden is True


def test_complete__fieldset_sum_equal_show_reveals_field__error(
    api_client,
):

    """ 5B: When Show reveals a hidden field, its value participates
        in sum → 100+50=150 ≠ 100 → 400. """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(owner, tasks_count=1)
    task = workflow.tasks.get(number=1)

    source_field = TaskField.objects.create(
        name='Trigger',
        api_name='trigger-5b-rev',
        type=FieldType.STRING,
        value='',
        workflow=workflow,
        task=task,
        account=account,
    )
    fieldset = FieldSet.objects.create(
        account=account,
        workflow=workflow,
        task=task,
        name='Allocation',
    )
    visible_field = TaskField.objects.create(
        name='Visible part',
        api_name='vis-part-rev',
        type=FieldType.NUMBER,
        value='',
        workflow=workflow,
        fieldset=fieldset,
        account=account,
    )
    hidden_field = TaskField.objects.create(
        name='Hidden part',
        api_name='hid-part-rev',
        type=FieldType.NUMBER,
        value='',
        is_required=True,
        is_hidden=True,
        workflow=workflow,
        fieldset=fieldset,
        account=account,
    )
    ruleset = FieldSetRuleSet.objects.create(
        account=account,
        workflow=workflow,
        fieldset=fieldset,
    )
    ruleset.fields.add(visible_field, hidden_field)
    group_or = FieldSetRuleGroupOr.objects.create(
        account=account,
        workflow=workflow,
        ruleset=ruleset,
    )
    FieldSetRuleGroupAnd.objects.create(
        account=account,
        workflow=workflow,
        group_or=group_or,
        operator=FieldSetRuleOperator.SUM_EQUAL,
        value='100',
    )
    show_ruleset = FieldRuleSet.objects.create(
        account=account,
        workflow=workflow,
        field=hidden_field,
        name='Show when trigger=show',
        type=FieldRuleType.SHOW,
        order=0,
        api_name='show-hid-5b-rev',
    )
    show_or = FieldRuleGroupOr.objects.create(
        account=account,
        workflow=workflow,
        ruleset=show_ruleset,
        api_name='show-or-5b-rev',
    )
    FieldRuleGroupAnd.objects.create(
        account=account,
        workflow=workflow,
        group_or=show_or,
        field=source_field.api_name,
        operator=FieldRuleOperator.EQUAL,
        value='show',
        api_name='show-and-5b-rev',
    )
    api_client.token_authenticate(owner)

    # act — trigger='show' → both visible, 100+50=150 ≠ 100
    response = api_client.post(
        f'/v2/tasks/{task.id}/complete',
        data={
            'output': {
                source_field.api_name: 'show',
                visible_field.api_name: 100,
                hidden_field.api_name: 50,
            },
        },
    )

    # assert
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.data['code'] == ErrorCode.VALIDATION_ERROR


def test_complete__required_number_zero__ok(api_client):

    """ Number = 0 is a valid value, not empty.
        Required number field with value 0 must pass completion. """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(owner, tasks_count=1)
    task = workflow.tasks.get(number=1)

    number_field = TaskField.objects.create(
        name='Amount',
        api_name='amount-field',
        type=FieldType.NUMBER,
        value='',
        is_required=True,
        workflow=workflow,
        task=task,
        account=account,
    )
    api_client.token_authenticate(owner)

    # act
    response = api_client.post(
        f'/v2/tasks/{task.id}/complete',
        data={
            'output': {
                number_field.api_name: 0,
            },
        },
    )

    # assert
    assert response.status_code == status.HTTP_200_OK
    number_field.refresh_from_db()
    assert number_field.value == '0'


def test_complete__required_number_zero_show_hidden__ok(api_client):

    """ Number = 0 on a visible required field + a hidden required
        field with Show.  Both pass: 0 is valid, hidden is skipped. """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(owner, tasks_count=1)
    task = workflow.tasks.get(number=1)

    trigger_field = TaskField.objects.create(
        name='Trigger',
        api_name='trigger-n0',
        type=FieldType.STRING,
        value='',
        workflow=workflow,
        task=task,
        account=account,
    )
    visible_number = TaskField.objects.create(
        name='Visible Amount',
        api_name='vis-amount',
        type=FieldType.NUMBER,
        value='',
        is_required=True,
        workflow=workflow,
        task=task,
        account=account,
    )
    hidden_number = TaskField.objects.create(
        name='Hidden Amount',
        api_name='hid-amount',
        type=FieldType.NUMBER,
        value='',
        is_required=True,
        is_hidden=True,
        workflow=workflow,
        task=task,
        account=account,
    )
    show_ruleset = FieldRuleSet.objects.create(
        account=account,
        workflow=workflow,
        field=hidden_number,
        name='Show when trigger=show',
        type=FieldRuleType.SHOW,
        order=0,
        api_name='show-hid-n0',
    )
    show_or = FieldRuleGroupOr.objects.create(
        account=account,
        workflow=workflow,
        ruleset=show_ruleset,
        api_name='show-or-n0',
    )
    FieldRuleGroupAnd.objects.create(
        account=account,
        workflow=workflow,
        group_or=show_or,
        field=trigger_field.api_name,
        operator=FieldRuleOperator.EQUAL,
        value='show',
        api_name='show-and-n0',
    )
    api_client.token_authenticate(owner)

    # act — trigger='no', hidden stays hidden; visible gets 0
    response = api_client.post(
        f'/v2/tasks/{task.id}/complete',
        data={
            'output': {
                trigger_field.api_name: 'no',
                visible_number.api_name: 0,
            },
        },
    )

    # assert
    assert response.status_code == status.HTTP_200_OK
    visible_number.refresh_from_db()
    assert visible_number.value == '0'
    hidden_number.refresh_from_db()
    assert hidden_number.is_hidden is True
