import pytest
from django.db import connection
from django.utils import timezone

from src.authentication.enums import AuthTokenType
from src.authentication.services.guest_auth import GuestJWTAuthService
from src.processes.enums import (
    ConditionAction,
    DirectlyStatus,
    FieldType,
    PredicateOperator,
    PredicateType,
    TaskStatus,
    WorkflowEventType,
    WorkflowStatus,
)
from src.processes.messages import workflow as messages
from src.processes.models.workflows.conditions import (
    Condition,
    Predicate,
    Rule,
)
from src.processes.models.workflows.event import WorkflowEvent
from src.processes.models.workflows.fields import TaskField
from src.processes.models.workflows.task import TaskPerformer
from src.processes.services.exceptions import (
    WorkflowActionServiceException,
)
from src.processes.services.workflow_action import (
    WorkflowActionService,
)
from src.processes.tests.fixtures import (
    create_task_returned_webhook,
    create_test_account,
    create_test_guest,
    create_test_not_admin,
    create_test_owner,
    create_test_workflow,
)
from src.utils.validation import ErrorCode

pytestmark = pytest.mark.django_db


def test_revert__account_owner__ok(
    api_client,
    mocker,
):
    # arrange
    owner = create_test_owner()
    workflow = create_test_workflow(
        user=owner,
        tasks_count=2,
        active_task_number=2,
    )
    task_2 = workflow.tasks.get(number=2)
    service_init_mock = mocker.patch.object(
        WorkflowActionService,
        attribute='__init__',
        return_value=None,
    )
    service_revert_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowActionService.revert',
    )
    api_client.token_authenticate(owner)
    text_comment = 'text_comment'

    # act
    response = api_client.post(
        f'/v2/tasks/{task_2.id}/revert',
        data={
            'comment': text_comment,
        },
    )

    # assert
    assert response.status_code == 204
    service_init_mock.assert_called_once_with(
        workflow=workflow,
        user=owner,
        auth_type=AuthTokenType.USER,
        is_superuser=False,
    )
    service_revert_mock.assert_called_once_with(
        revert_from_task=task_2,
        comment=text_comment,
    )


def test_revert__user_performer__ok(
    api_client,
    mocker,
):
    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(
        user=owner,
        tasks_count=2,
        active_task_number=2,
    )
    task_2 = workflow.tasks.get(number=2)
    performer = create_test_not_admin(account=account)
    TaskPerformer.objects.create(
        task_id=task_2.id,
        user_id=performer.id,
    )
    service_init_mock = mocker.patch.object(
        WorkflowActionService,
        attribute='__init__',
        return_value=None,
    )
    service_revert_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowActionService.revert',
    )
    api_client.token_authenticate(performer)
    text_comment = 'text_comment'

    # act
    response = api_client.post(
        f'/v2/tasks/{task_2.id}/revert',
        data={
            'comment': text_comment,
        },
    )

    # assert
    assert response.status_code == 204
    service_init_mock.assert_called_once_with(
        workflow=workflow,
        user=performer,
        auth_type=AuthTokenType.USER,
        is_superuser=False,
    )
    service_revert_mock.assert_called_once_with(
        revert_from_task=task_2,
        comment=text_comment,
    )


def test_revert__deleted_performer__permission_denied(
    api_client,
    mocker,
):
    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(
        user=owner,
        tasks_count=2,
        active_task_number=2,
    )
    task_2 = workflow.tasks.get(number=2)
    performer = create_test_not_admin(account=account)
    TaskPerformer.objects.create(
        task_id=task_2.id,
        user_id=performer.id,
        directly_status=DirectlyStatus.DELETED,
    )
    service_init_mock = mocker.patch.object(
        WorkflowActionService,
        attribute='__init__',
        return_value=None,
    )
    service_revert_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowActionService.revert',
    )
    api_client.token_authenticate(performer)
    text_comment = 'text_comment'

    # act
    response = api_client.post(
        f'/v2/tasks/{task_2.id}/revert',
        data={
            'comment': text_comment,
        },
    )

    # assert
    assert response.status_code == 403
    service_init_mock.assert_not_called()
    service_revert_mock.assert_not_called()


def test_revert__user_not_performer__permission_denied(
    api_client,
    mocker,
):
    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(
        user=owner,
        tasks_count=2,
        active_task_number=2,
    )
    task_2 = workflow.tasks.get(number=2)
    performer = create_test_not_admin(account=account)
    service_init_mock = mocker.patch.object(
        WorkflowActionService,
        attribute='__init__',
        return_value=None,
    )
    service_revert_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowActionService.revert',
    )
    api_client.token_authenticate(performer)
    text_comment = 'text_comment'

    # act
    response = api_client.post(
        f'/v2/tasks/{task_2.id}/revert',
        data={
            'comment': text_comment,
        },
    )

    # assert
    assert response.status_code == 403
    service_init_mock.assert_not_called()
    service_revert_mock.assert_not_called()


def test_revert__guest_performer__permission_denied(
    mocker,
    api_client,
):
    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(
        owner,
        tasks_count=2,
        active_task_number=2,
    )
    task_2 = workflow.tasks.get(number=2)

    guest = create_test_guest(account=account)
    TaskPerformer.objects.create(
        task_id=task_2.id,
        user_id=guest.id,
    )
    str_token = GuestJWTAuthService.get_str_token(
        task_id=task_2.id,
        user_id=guest.id,
        account_id=account.id,
    )
    service_revert_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowActionService.revert',
    )
    text_comment = 'text_comment'

    # act
    response = api_client.post(
        path=f'/v2/tasks/{task_2.id}/revert',
        data={
            'comment': text_comment,
        },
        **{'X-Guest-Authorization': str_token},
    )

    # assert
    assert response.status_code == 403
    service_revert_mock.assert_not_called()


def test_revert__service_exception__validation_error(
    api_client,
    mocker,
):
    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(
        owner,
        tasks_count=2,
        active_task_number=2,
    )
    task_2 = workflow.tasks.get(number=2)

    service_init_mock = mocker.patch.object(
        WorkflowActionService,
        attribute='__init__',
        return_value=None,
    )
    message = 'Some message'
    ex = WorkflowActionServiceException(message)
    service_revert_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowActionService.revert',
        side_effect=ex,
    )
    api_client.token_authenticate(owner)
    text_comment = 'text_comment'

    # act
    response = api_client.post(
        path=f'/v2/tasks/{task_2.id}/revert',
        data={
            'comment': text_comment,
        },
    )

    # assert
    assert response.status_code == 400
    assert response.data['code'] == ErrorCode.VALIDATION_ERROR
    assert response.data['message'] == message
    service_init_mock.assert_called_once_with(
        workflow=workflow,
        user=owner,
        auth_type=AuthTokenType.USER,
        is_superuser=False,
    )
    service_revert_mock.assert_called_once_with(
        revert_from_task=task_2,
        comment=text_comment,
    )


@pytest.mark.parametrize('text_comment', ('', '   '))
def test_revert__invalid_comment__validation_error(
    api_client,
    mocker,
    text_comment,
):
    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(
        owner,
        tasks_count=2,
        active_task_number=2,
    )
    task_2 = workflow.tasks.get(number=2)
    service_init_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowActionService',
    )
    service_revert_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowActionService.revert',
    )
    api_client.token_authenticate(owner)

    # act
    response = api_client.post(
        path=f'/v2/tasks/{task_2.id}/revert',
        data={
            'comment': text_comment,
        },
    )

    # assert
    assert response.status_code == 400
    assert response.data['message'] == messages.MSG_PW_0083
    assert response.data['code'] == ErrorCode.VALIDATION_ERROR
    service_init_mock.assert_not_called()
    service_revert_mock.assert_not_called()


def test_revert__multi_step_return__send_removed_for_completed_tasks(
    mocker,
    api_client,
):

    # arrange
    owner = create_test_owner()
    workflow = create_test_workflow(user=owner, tasks_count=3)
    task_1 = workflow.tasks.get(number=1)
    task_2 = workflow.tasks.get(number=2)
    task_3 = workflow.tasks.get(number=3)
    task_3.revert_task = task_1.api_name
    task_3.save(update_fields=['revert_task'])
    api_client.token_authenticate(owner)
    text_comment = 'text_comment'

    mocker.patch(
        'src.processes.tasks.webhooks.'
        'send_task_completed_webhook.delay',
    )
    mocker.patch(
        'src.processes.tasks.webhooks.'
        'send_workflow_started_webhook.delay',
    )
    response_complete_1 = api_client.post(f'/v2/tasks/{task_1.id}/complete')
    response_complete_2 = api_client.post(f'/v2/tasks/{task_2.id}/complete')

    send_task_deleted_notification_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'send_task_deleted_notification.delay',
    )
    send_new_task_notification_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'send_new_task_notification.delay',
    )

    # act
    response = api_client.post(
        f'/v2/tasks/{task_3.id}/revert',
        data={
            'comment': text_comment,
        },
    )

    # assert
    assert response_complete_1.status_code == 200
    assert response_complete_2.status_code == 200
    assert response.status_code == 204
    task_1.refresh_from_db()
    assert task_1.is_active
    task_2.refresh_from_db()
    assert task_2.is_pending
    task_3.refresh_from_db()
    assert task_3.is_pending
    assert send_task_deleted_notification_mock.call_count == 3
    send_new_task_notification_mock.assert_called_once()


def test_revert__start_multiple_tasks__ok(api_client):
    # arrange
    owner = create_test_owner()
    workflow = create_test_workflow(
        user=owner,
        tasks_count=4,
        active_task_number=3,
    )
    task_1 = workflow.tasks.get(number=1)
    task_2 = workflow.tasks.get(number=2)
    task_2.conditions.all().delete()
    task_2.parents = []
    task_2.save()
    task_3 = workflow.tasks.get(number=3)
    task_3.conditions.all().delete()
    condition = Condition.objects.create(
        task=task_3,
        action=ConditionAction.START_TASK,
        order=0,
    )
    rule = Rule.objects.create(
        condition=condition,
    )
    Predicate.objects.create(
        rule=rule,
        operator=PredicateOperator.COMPLETED,
        field_type=PredicateType.TASK,
        field=task_1.api_name,
        value=None,
    )
    Predicate.objects.create(
        rule=rule,
        operator=PredicateOperator.COMPLETED,
        field_type=PredicateType.TASK,
        field=task_2.api_name,
        value=None,
    )
    task_3.parents = [task_1.api_name, task_2.api_name]
    task_3.save()
    api_client.token_authenticate(owner)
    text_comment = 'text_comment'

    # act
    response = api_client.post(
        f'/v2/tasks/{task_3.id}/revert',
        data={
            'comment': text_comment,
        },
    )

    # assert
    assert response.status_code == 204
    workflow.refresh_from_db()
    assert workflow.status == WorkflowStatus.RUNNING
    task_3.refresh_from_db()
    assert task_3.status == TaskStatus.PENDING
    task_2.refresh_from_db()
    assert task_2.status == TaskStatus.ACTIVE
    task_1.refresh_from_db()
    assert task_1.status == TaskStatus.ACTIVE


def test_revert__parallel_end_on_task_1__start_task_2_keep_active(api_client):
    # arrange
    owner = create_test_owner()
    workflow = create_test_workflow(
        user=owner,
        tasks_count=4,
        active_task_number=3,
    )
    task_1 = workflow.tasks.get(number=1)
    task_2 = workflow.tasks.get(number=2)
    task_2.conditions.all().delete()
    task_2.parents = []
    task_2.save()
    task_3 = workflow.tasks.get(number=3)
    task_3.parents = [task_1.api_name, task_2.api_name]
    task_3.save()
    condition = Condition.objects.create(
        task=task_1,
        action=ConditionAction.END_WORKFLOW,
        order=0,
    )
    rule = Rule.objects.create(condition=condition)
    Predicate.objects.create(
        rule=rule,
        operator=PredicateOperator.COMPLETED,
        field_type=PredicateType.TASK,
        field=task_2.api_name,
        value=None,
    )
    api_client.token_authenticate(owner)

    # act
    response = api_client.post(
        f'/v2/tasks/{task_3.id}/revert',
        data={'comment': 'text_comment'},
    )

    # assert
    assert response.status_code == 204
    workflow.refresh_from_db()
    assert workflow.status == WorkflowStatus.DONE
    task_2.refresh_from_db()
    assert task_2.status == TaskStatus.ACTIVE
    task_1.refresh_from_db()
    assert task_1.status == TaskStatus.PENDING
    task_3.refresh_from_db()
    assert task_3.status == TaskStatus.PENDING


def test_revert__parallel_end_on_task_2__start_task_1_keep_active(api_client):
    # arrange
    owner = create_test_owner()
    workflow = create_test_workflow(
        user=owner,
        tasks_count=4,
        active_task_number=3,
    )
    task_1 = workflow.tasks.get(number=1)
    task_2 = workflow.tasks.get(number=2)
    task_2.conditions.all().delete()
    task_2.parents = []
    task_2.save()
    task_3 = workflow.tasks.get(number=3)
    task_3.parents = [task_1.api_name, task_2.api_name]
    task_3.save()
    condition = Condition.objects.create(
        task=task_2,
        action=ConditionAction.END_WORKFLOW,
        order=0,
    )
    rule = Rule.objects.create(condition=condition)
    Predicate.objects.create(
        rule=rule,
        operator=PredicateOperator.COMPLETED,
        field_type=PredicateType.TASK,
        field=task_1.api_name,
        value=None,
    )
    api_client.token_authenticate(owner)

    # act
    response = api_client.post(
        f'/v2/tasks/{task_3.id}/revert',
        data={'comment': 'text_comment'},
    )

    # assert
    assert response.status_code == 204
    workflow.refresh_from_db()
    assert workflow.status == WorkflowStatus.DONE
    task_1.refresh_from_db()
    assert task_1.status == TaskStatus.ACTIVE
    task_2.refresh_from_db()
    assert task_2.status == TaskStatus.PENDING
    task_3.refresh_from_db()
    assert task_3.status == TaskStatus.PENDING


def test_revert__return_target_ends_workflow__keep_parallel_branch_active(
    mocker,
    api_client,
):

    """
             task_1        (return to, condition: end workflow)
             /    \\
        task_2    task_3
                           (task_2: revert from, task_3: active)

    task_1 ends the workflow on return, but its child tasks are still
    deactivated: active task_3 is reset to pending in the completed
    workflow and its performers get a second "task removed"
    notification
    """

    # arrange
    owner = create_test_owner()
    workflow = create_test_workflow(
        user=owner,
        tasks_count=3,
        active_task_number=2,
    )
    task_1 = workflow.tasks.get(number=1)
    task_2 = workflow.tasks.get(number=2)
    task_3 = workflow.tasks.get(number=3)

    # Task 3 starts after task 1, in parallel with task 2
    task_3.conditions.all().delete()
    task_3.parents = [task_1.api_name]
    task_3.status = TaskStatus.ACTIVE
    task_3.date_started = task_2.date_started
    task_3.date_first_started = task_2.date_started
    task_3.save(
        update_fields=[
            'parents',
            'status',
            'date_started',
            'date_first_started',
        ],
    )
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

    # Task 1 ends the workflow
    field = TaskField.objects.create(
        kickoff=workflow.kickoff_instance,
        name='End workflow',
        api_name='field-1',
        type=FieldType.STRING,
        workflow=workflow,
        value='Yes',
        account=owner.account,
    )
    condition_1 = Condition.objects.create(
        task=task_1,
        action=ConditionAction.END_WORKFLOW,
        order=0,
    )
    rule_1 = Rule.objects.create(condition=condition_1)
    Predicate.objects.create(
        rule=rule_1,
        operator=PredicateOperator.EQUAL,
        field_type=PredicateType.STRING,
        field=field.api_name,
        value='Yes',
    )
    task_1_data = task_1.get_data_for_list()
    task_2_data = task_2.get_data_for_list()
    recipients = [(owner.id, owner.email)]
    send_task_deleted_notification_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'send_task_deleted_notification.delay',
    )
    api_client.token_authenticate(owner)

    # act
    response = api_client.post(
        f'/v2/tasks/{task_2.id}/revert',
        data={'comment': 'text_comment'},
    )

    # assert
    assert response.status_code == 204
    workflow.refresh_from_db()
    assert workflow.status == WorkflowStatus.DONE
    task_1.refresh_from_db()
    assert task_1.status == TaskStatus.PENDING
    task_2.refresh_from_db()
    assert task_2.status == TaskStatus.PENDING
    task_3.refresh_from_db()
    assert task_3.status == TaskStatus.ACTIVE
    assert send_task_deleted_notification_mock.call_count == 3
    send_task_deleted_notification_mock.assert_has_calls(
        [
            mocker.call(
                task_id=task_2.id,
                recipients=recipients,
                account_id=owner.account_id,
                task_data=task_2_data,
            ),
            mocker.call(
                task_id=task_1.id,
                recipients=recipients,
                account_id=owner.account_id,
                task_data=task_1_data,
            ),
            mocker.call(
                task_id=task_3.id,
                recipients=recipients,
                account_id=owner.account_id,
            ),
        ],
        any_order=True,
    )


def test_revert__first_task__validation_error(api_client):

    """
        task_1   (active, revert from)
          |
        task_2   (pending)

    task_1 has neither parents nor a revert task:
    there is no task to return to
    """

    # arrange
    owner = create_test_owner()
    workflow = create_test_workflow(
        user=owner,
        tasks_count=2,
        active_task_number=1,
    )
    task_1 = workflow.tasks.get(number=1)
    task_2 = workflow.tasks.get(number=2)
    api_client.token_authenticate(owner)

    # act
    response = api_client.post(
        f'/v2/tasks/{task_1.id}/revert',
        data={'comment': 'text_comment'},
    )

    # assert
    assert response.status_code == 400
    assert response.data['code'] == ErrorCode.VALIDATION_ERROR
    assert response.data['message'] == messages.MSG_PW_0078
    workflow.refresh_from_db()
    assert workflow.status == WorkflowStatus.RUNNING
    task_1.refresh_from_db()
    assert task_1.status == TaskStatus.ACTIVE
    task_2.refresh_from_db()
    assert task_2.status == TaskStatus.PENDING


def test_revert__to_first_skipped_task__validation_error(api_client):

    # arrange
    owner = create_test_owner()
    workflow = create_test_workflow(
        user=owner,
        tasks_count=2,
        active_task_number=2,
    )
    task_1 = workflow.tasks.get(number=1)
    task_1.status = TaskStatus.SKIPPED
    task_1.save()
    field = TaskField.objects.create(
        kickoff=workflow.kickoff_instance,
        name='Skip task 1',
        api_name='field-1',
        type=FieldType.STRING,
        workflow=workflow,
        value='Yes',
        account=owner.account,
    )
    condition = Condition.objects.create(
        task=task_1,
        action=ConditionAction.SKIP_TASK,
        order=0,
    )
    rule = Rule.objects.create(
        condition=condition,
    )
    Predicate.objects.create(
        rule=rule,
        operator=PredicateOperator.EQUAL,
        field_type=PredicateType.STRING,
        field=field.api_name,
        value='Yes',
    )
    api_client.token_authenticate(owner)
    text_comment = 'text_comment'
    task_2 = workflow.tasks.get(number=2)

    # act
    response = api_client.post(
        f'/v2/tasks/{task_2.id}/revert',
        data={
            'comment': text_comment,
        },
    )

    # assert
    assert response.status_code == 400
    assert response.data['message'] == messages.MSG_PW_0079(task_1.name)
    assert response.data['code'] == ErrorCode.VALIDATION_ERROR
    workflow.refresh_from_db()
    assert workflow.status == WorkflowStatus.RUNNING
    task_2.refresh_from_db()
    assert task_2.status == TaskStatus.ACTIVE
    task_1.refresh_from_db()
    assert task_1.status == TaskStatus.SKIPPED


def test_revert__first_task_condition_not_passed__validation_error(
    api_client,
):

    """
        task_1   (completed, start condition: Approved=yes,
          |       the kickoff field "Approved" is "no")
        task_2   (active, revert from)

    The start condition of task_1 is not passed
    and there are no tasks before it: the return is not possible
    """

    # arrange
    owner = create_test_owner()
    workflow = create_test_workflow(
        user=owner,
        tasks_count=2,
        active_task_number=2,
    )
    task_1 = workflow.tasks.get(number=1)
    task_2 = workflow.tasks.get(number=2)
    field = TaskField.objects.create(
        kickoff=workflow.kickoff_instance,
        name='Approved',
        api_name='field-1',
        type=FieldType.STRING,
        workflow=workflow,
        value='no',
        account=owner.account,
    )
    condition_1 = Condition.objects.create(
        task=task_1,
        action=ConditionAction.START_TASK,
        order=0,
    )
    rule_1 = Rule.objects.create(condition=condition_1)
    Predicate.objects.create(
        rule=rule_1,
        operator=PredicateOperator.EQUAL,
        field_type=PredicateType.STRING,
        field=field.api_name,
        value='yes',
    )
    api_client.token_authenticate(owner)

    # act
    response = api_client.post(
        f'/v2/tasks/{task_2.id}/revert',
        data={'comment': 'text_comment'},
    )

    # assert
    assert response.status_code == 400
    assert response.data['code'] == ErrorCode.VALIDATION_ERROR
    assert response.data['message'] == messages.MSG_PW_0079(task_1.name)
    workflow.refresh_from_db()
    assert workflow.status == WorkflowStatus.RUNNING
    task_1.refresh_from_db()
    assert task_1.status == TaskStatus.COMPLETED
    task_2.refresh_from_db()
    assert task_2.status == TaskStatus.ACTIVE


def test_revert__parallel_parents_skipped_by_condition__validation_error(
    api_client,
):

    """
      task_1 (skipped by condition)   task_2 (skipped by condition)
                     \\                 /
                      task_3 (active, revert from)

    Both parents of task_3 are skipped by conditions
    and there are no tasks before them: the return is not possible
    """

    # arrange
    owner = create_test_owner()
    workflow = create_test_workflow(
        user=owner,
        tasks_count=3,
        active_task_number=3,
    )
    task_1 = workflow.tasks.get(number=1)
    task_2 = workflow.tasks.get(number=2)
    task_3 = workflow.tasks.get(number=3)
    field = TaskField.objects.create(
        kickoff=workflow.kickoff_instance,
        name='Skip',
        api_name='field-1',
        type=FieldType.STRING,
        workflow=workflow,
        value='yes',
        account=owner.account,
    )

    # Task 2 has no parents
    task_2.conditions.all().delete()
    task_2.parents = []
    task_2.save(update_fields=['parents'])

    # Task 3 starts after tasks 1 and 2
    task_3.parents = [task_1.api_name, task_2.api_name]
    task_3.save(update_fields=['parents'])

    # Tasks 1 and 2 are skipped if "Skip" is "yes"
    for task in (task_1, task_2):
        task.status = TaskStatus.SKIPPED
        task.save(update_fields=['status'])
        condition = Condition.objects.create(
            task=task,
            action=ConditionAction.SKIP_TASK,
            order=0,
        )
        rule = Rule.objects.create(condition=condition)
        Predicate.objects.create(
            rule=rule,
            operator=PredicateOperator.EQUAL,
            field_type=PredicateType.STRING,
            field=field.api_name,
            value='yes',
        )
    api_client.token_authenticate(owner)

    # act
    response = api_client.post(
        f'/v2/tasks/{task_3.id}/revert',
        data={'comment': 'text_comment'},
    )

    # assert
    assert response.status_code == 400
    assert response.data['code'] == ErrorCode.VALIDATION_ERROR
    assert response.data['message'] == messages.MSG_PW_0079(task_1.name)
    workflow.refresh_from_db()
    assert workflow.status == WorkflowStatus.RUNNING
    task_1.refresh_from_db()
    assert task_1.status == TaskStatus.SKIPPED
    task_2.refresh_from_db()
    assert task_2.status == TaskStatus.SKIPPED
    task_3.refresh_from_db()
    assert task_3.status == TaskStatus.ACTIVE


def test_revert__parallel_skip_on_return_and_skipped__validation_error(
    api_client,
):

    """
      task_1 (completed,              task_2 (skipped by condition)
              skip on return)          /
                     \\               /
                      task_3 (active, revert from)

    task_1 is skipped on return, task_2 is skipped by condition
    and there are no tasks before them. Not all of the parents
    are skipped on return, so the "skipped by condition" error
    is returned
    """

    # arrange
    owner = create_test_owner()
    workflow = create_test_workflow(
        user=owner,
        tasks_count=3,
        active_task_number=3,
    )
    task_1 = workflow.tasks.get(number=1)
    task_2 = workflow.tasks.get(number=2)
    task_3 = workflow.tasks.get(number=3)
    task_1.skip_on_return = True
    task_1.save(update_fields=['skip_on_return'])
    field = TaskField.objects.create(
        kickoff=workflow.kickoff_instance,
        name='Skip',
        api_name='field-1',
        type=FieldType.STRING,
        workflow=workflow,
        value='yes',
        account=owner.account,
    )

    # Task 2 has no parents and is skipped if "Skip" is "yes"
    task_2.conditions.all().delete()
    task_2.parents = []
    task_2.status = TaskStatus.SKIPPED
    task_2.save(update_fields=['parents', 'status'])
    condition_2 = Condition.objects.create(
        task=task_2,
        action=ConditionAction.SKIP_TASK,
        order=0,
    )
    rule_2 = Rule.objects.create(condition=condition_2)
    Predicate.objects.create(
        rule=rule_2,
        operator=PredicateOperator.EQUAL,
        field_type=PredicateType.STRING,
        field=field.api_name,
        value='yes',
    )

    # Task 3 starts after tasks 1 and 2
    task_3.parents = [task_1.api_name, task_2.api_name]
    task_3.save(update_fields=['parents'])
    api_client.token_authenticate(owner)

    # act
    response = api_client.post(
        f'/v2/tasks/{task_3.id}/revert',
        data={'comment': 'text_comment'},
    )

    # assert
    assert response.status_code == 400
    assert response.data['code'] == ErrorCode.VALIDATION_ERROR
    assert response.data['message'] == messages.MSG_PW_0079(task_1.name)
    workflow.refresh_from_db()
    assert workflow.status == WorkflowStatus.RUNNING
    task_1.refresh_from_db()
    assert task_1.status == TaskStatus.COMPLETED
    task_2.refresh_from_db()
    assert task_2.status == TaskStatus.SKIPPED
    task_3.refresh_from_db()
    assert task_3.status == TaskStatus.ACTIVE


def test_revert__prev_task_skipped__start_task_before_skipped(api_client):

    # arrange
    owner = create_test_owner()
    workflow = create_test_workflow(
        user=owner,
        tasks_count=3,
        active_task_number=3,
    )
    task_2 = workflow.tasks.get(number=2)
    task_2.status = TaskStatus.SKIPPED
    task_2.save()
    field = TaskField.objects.create(
        kickoff=workflow.kickoff_instance,
        name='Skip task 2',
        api_name='field-1',
        type=FieldType.STRING,
        workflow=workflow,
        value='Yes',
        account=owner.account,
    )
    condition = Condition.objects.create(
        task=task_2,
        action=ConditionAction.SKIP_TASK,
        order=0,
    )
    rule = Rule.objects.create(
        condition=condition,
    )
    Predicate.objects.create(
        rule=rule,
        operator=PredicateOperator.EQUAL,
        field_type=PredicateType.STRING,
        field=field.api_name,
        value='Yes',
    )
    api_client.token_authenticate(owner)
    task_3 = workflow.tasks.get(number=3)

    # act
    response = api_client.post(
        f'/v2/tasks/{task_3.id}/revert',
        data={
            'comment': 'text_comment',
        },
    )

    # assert
    assert response.status_code == 204
    workflow.refresh_from_db()
    assert workflow.status == WorkflowStatus.RUNNING
    task_1 = workflow.tasks.get(number=1)
    assert task_1.status == TaskStatus.ACTIVE
    task_2.refresh_from_db()
    assert task_2.status == TaskStatus.PENDING
    task_3.refresh_from_db()
    assert task_3.status == TaskStatus.PENDING


def test_revert__all_tasks_skipped__validation_error(api_client):

    # arrange
    owner = create_test_owner()
    workflow = create_test_workflow(
        user=owner,
        tasks_count=3,
        active_task_number=3,
    )
    # Skip task 1
    task_1 = workflow.tasks.get(number=1)
    task_1.status = TaskStatus.SKIPPED
    task_1.save()
    field = TaskField.objects.create(
        task=task_1,
        name='Skip task 1',
        api_name='field-1',
        type=FieldType.STRING,
        workflow=workflow,
        value='Yes',
        account=owner.account,
    )
    condition = Condition.objects.create(
        task=task_1,
        action=ConditionAction.SKIP_TASK,
        order=0,
    )
    rule = Rule.objects.create(
        condition=condition,
    )
    Predicate.objects.create(
        rule=rule,
        operator=PredicateOperator.EQUAL,
        field_type=PredicateType.STRING,
        field=field.api_name,
        value='Yes',
    )

    # Skip task 2
    task_2 = workflow.tasks.get(number=2)
    task_2.status = TaskStatus.SKIPPED
    task_2.save()
    field_2 = TaskField.objects.create(
        task=task_2,
        name='Skip task 2',
        api_name='field-2',
        type=FieldType.STRING,
        workflow=workflow,
        value='Yes',
        account=owner.account,
    )
    condition_2 = Condition.objects.create(
        task=task_2,
        action=ConditionAction.SKIP_TASK,
        order=0,
    )
    rule_2 = Rule.objects.create(
        condition=condition_2,
    )
    Predicate.objects.create(
        rule=rule_2,
        operator=PredicateOperator.EQUAL,
        field_type=PredicateType.STRING,
        field=field_2.api_name,
        value='Yes',
    )
    task_3 = workflow.tasks.get(number=3)
    api_client.token_authenticate(owner)
    text_comment = 'text_comment'

    # act
    response = api_client.post(
        f'/v2/tasks/{task_3.id}/revert',
        data={
            'comment': text_comment,
        },
    )

    # assert
    assert response.status_code == 400
    assert response.data['message'] == messages.MSG_PW_0080(task_2.name)
    assert response.data['code'] == ErrorCode.VALIDATION_ERROR
    workflow.refresh_from_db()
    assert workflow.status == WorkflowStatus.RUNNING
    task_3.refresh_from_db()
    assert task_3.status == TaskStatus.ACTIVE
    task_2.refresh_from_db()
    assert task_2.status == TaskStatus.SKIPPED
    task_1.refresh_from_db()
    assert task_1.status == TaskStatus.SKIPPED


def test_revert__skip_on_return_after_skipped_task__validation_error(
    api_client,
):

    """
        task_1   (skipped by condition)
          |
        task_2   (completed, skip on return)
          |
        task_3   (active, revert from)

    task_2 is skipped on return, task_1 before it is skipped
    by condition and there are no tasks before task_1:
    the return is not possible
    """

    # arrange
    owner = create_test_owner()
    workflow = create_test_workflow(
        user=owner,
        tasks_count=3,
        active_task_number=3,
    )
    task_1 = workflow.tasks.get(number=1)
    task_2 = workflow.tasks.get(number=2)
    task_3 = workflow.tasks.get(number=3)
    task_2.skip_on_return = True
    task_2.save(update_fields=['skip_on_return'])
    task_1.status = TaskStatus.SKIPPED
    task_1.save(update_fields=['status'])
    field = TaskField.objects.create(
        kickoff=workflow.kickoff_instance,
        name='Skip task 1',
        api_name='field-1',
        type=FieldType.STRING,
        workflow=workflow,
        value='yes',
        account=owner.account,
    )
    condition_1 = Condition.objects.create(
        task=task_1,
        action=ConditionAction.SKIP_TASK,
        order=0,
    )
    rule_1 = Rule.objects.create(condition=condition_1)
    Predicate.objects.create(
        rule=rule_1,
        operator=PredicateOperator.EQUAL,
        field_type=PredicateType.STRING,
        field=field.api_name,
        value='yes',
    )
    api_client.token_authenticate(owner)

    # act
    response = api_client.post(
        f'/v2/tasks/{task_3.id}/revert',
        data={'comment': 'text_comment'},
    )

    # assert
    assert response.status_code == 400
    assert response.data['code'] == ErrorCode.VALIDATION_ERROR
    assert response.data['message'] == messages.MSG_PW_0080(task_2.name)
    workflow.refresh_from_db()
    assert workflow.status == WorkflowStatus.RUNNING
    task_1.refresh_from_db()
    assert task_1.status == TaskStatus.SKIPPED
    task_2.refresh_from_db()
    assert task_2.status == TaskStatus.COMPLETED
    task_3.refresh_from_db()
    assert task_3.status == TaskStatus.ACTIVE


def test_revert__prev_condition_not_passed_and_first_skipped__validation_error(
    api_client,
):

    """
        task_1   (skipped by condition)
          |
        task_2   (completed, start condition: Approved=yes,
          |       the kickoff field "Approved" is "no")
        task_3   (active, revert from)

    The start condition of task_2 is not passed, task_1 before it
    is skipped by condition and there are no tasks before task_1:
    the return is not possible
    """

    # arrange
    owner = create_test_owner()
    workflow = create_test_workflow(
        user=owner,
        tasks_count=3,
        active_task_number=3,
    )
    task_1 = workflow.tasks.get(number=1)
    task_2 = workflow.tasks.get(number=2)
    task_3 = workflow.tasks.get(number=3)
    skip_field = TaskField.objects.create(
        kickoff=workflow.kickoff_instance,
        name='Skip task 1',
        api_name='field-1',
        type=FieldType.STRING,
        workflow=workflow,
        value='yes',
        account=owner.account,
    )
    approved_field = TaskField.objects.create(
        kickoff=workflow.kickoff_instance,
        name='Approved',
        api_name='field-2',
        type=FieldType.STRING,
        workflow=workflow,
        value='no',
        account=owner.account,
    )

    # Task 1 is skipped if "Skip task 1" is "yes"
    task_1.status = TaskStatus.SKIPPED
    task_1.save(update_fields=['status'])
    condition_1 = Condition.objects.create(
        task=task_1,
        action=ConditionAction.SKIP_TASK,
        order=0,
    )
    rule_1 = Rule.objects.create(condition=condition_1)
    Predicate.objects.create(
        rule=rule_1,
        operator=PredicateOperator.EQUAL,
        field_type=PredicateType.STRING,
        field=skip_field.api_name,
        value='yes',
    )

    # Task 2 starts after task 1 if "yes" approved
    task_2.conditions.all().delete()
    condition_2 = Condition.objects.create(
        task=task_2,
        action=ConditionAction.START_TASK,
        order=0,
    )
    rule_2 = Rule.objects.create(condition=condition_2)
    Predicate.objects.create(
        rule=rule_2,
        operator=PredicateOperator.COMPLETED_OR_SKIPPED,
        field_type=PredicateType.TASK,
        field=task_1.api_name,
        value=None,
    )
    Predicate.objects.create(
        rule=rule_2,
        operator=PredicateOperator.EQUAL,
        field_type=PredicateType.STRING,
        field=approved_field.api_name,
        value='yes',
    )
    api_client.token_authenticate(owner)

    # act
    response = api_client.post(
        f'/v2/tasks/{task_3.id}/revert',
        data={'comment': 'text_comment'},
    )

    # assert
    assert response.status_code == 400
    assert response.data['code'] == ErrorCode.VALIDATION_ERROR
    assert response.data['message'] == messages.MSG_PW_0080(task_2.name)
    workflow.refresh_from_db()
    assert workflow.status == WorkflowStatus.RUNNING
    task_1.refresh_from_db()
    assert task_1.status == TaskStatus.SKIPPED
    task_2.refresh_from_db()
    assert task_2.status == TaskStatus.COMPLETED
    task_3.refresh_from_db()
    assert task_3.status == TaskStatus.ACTIVE


def test_revert__deep_blocked_and_next_depth__validation_error(api_client):

    """
                 task_1   (completed)
                 /    \\
            task_2    task_5   (active, the branch is not joined)
    (completed,
     skip on return)
               |
            task_3             (completed, skip on return)
               |
            task_4             (active, revert from)

    task_3 and task_2 are skipped on return, task_1 cannot be
    restarted because its descendant task_5 is active.
    The return went deeper than the parent of task_4, so the
    "skipped with all the tasks before it" error has priority
    over the "active tasks in another branch" error
    """

    # arrange
    owner = create_test_owner()
    workflow = create_test_workflow(
        user=owner,
        tasks_count=5,
        active_task_number=4,
    )
    task_1 = workflow.tasks.get(number=1)
    task_2 = workflow.tasks.get(number=2)
    task_3 = workflow.tasks.get(number=3)
    task_4 = workflow.tasks.get(number=4)
    task_5 = workflow.tasks.get(number=5)
    workflow.tasks.filter(id__in=[task_2.id, task_3.id]).update(
        skip_on_return=True,
    )

    # Task 5 starts after task 1 and is active
    task_5.conditions.all().delete()
    task_5.parents = [task_1.api_name]
    task_5.status = TaskStatus.ACTIVE
    task_5.date_started = task_4.date_started
    task_5.date_first_started = task_4.date_first_started
    task_5.save(
        update_fields=[
            'parents',
            'status',
            'date_started',
            'date_first_started',
        ],
    )
    condition_5 = Condition.objects.create(
        task=task_5,
        action=ConditionAction.START_TASK,
        order=0,
    )
    rule_5 = Rule.objects.create(condition=condition_5)
    Predicate.objects.create(
        rule=rule_5,
        operator=PredicateOperator.COMPLETED_OR_SKIPPED,
        field_type=PredicateType.TASK,
        field=task_1.api_name,
        value=None,
    )
    api_client.token_authenticate(owner)

    # act
    response = api_client.post(
        f'/v2/tasks/{task_4.id}/revert',
        data={'comment': 'text_comment'},
    )

    # assert
    assert response.status_code == 400
    assert response.data['code'] == ErrorCode.VALIDATION_ERROR
    assert response.data['message'] == messages.MSG_PW_0080(task_3.name)
    workflow.refresh_from_db()
    assert workflow.status == WorkflowStatus.RUNNING
    task_1.refresh_from_db()
    assert task_1.status == TaskStatus.COMPLETED
    task_2.refresh_from_db()
    assert task_2.status == TaskStatus.COMPLETED
    task_3.refresh_from_db()
    assert task_3.status == TaskStatus.COMPLETED
    task_4.refresh_from_db()
    assert task_4.status == TaskStatus.ACTIVE
    task_5.refresh_from_db()
    assert task_5.status == TaskStatus.ACTIVE


def test_revert__mixed_roots_skip_on_return_and_skipped__validation_error(
    api_client,
):

    """
      task_1 (completed,              task_2 (skipped by condition)
              skip on return)          /
                     \\               /
                      task_3 (completed, skip on return)
                         |
                      task_4 (active, revert from)

    task_3 is skipped on return, before it task_1 is skipped
    on return and task_2 is skipped by condition, there are no
    tasks before them. Not all of the first tasks are skipped
    on return, so the "skipped with all the tasks before it"
    error is returned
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
    workflow.tasks.filter(id__in=[task_1.id, task_3.id]).update(
        skip_on_return=True,
    )
    field = TaskField.objects.create(
        kickoff=workflow.kickoff_instance,
        name='Skip',
        api_name='field-1',
        type=FieldType.STRING,
        workflow=workflow,
        value='yes',
        account=owner.account,
    )

    # Task 2 has no parents and is skipped if "Skip" is "yes"
    task_2.conditions.all().delete()
    task_2.parents = []
    task_2.status = TaskStatus.SKIPPED
    task_2.save(update_fields=['parents', 'status'])
    condition_2 = Condition.objects.create(
        task=task_2,
        action=ConditionAction.SKIP_TASK,
        order=0,
    )
    rule_2 = Rule.objects.create(condition=condition_2)
    Predicate.objects.create(
        rule=rule_2,
        operator=PredicateOperator.EQUAL,
        field_type=PredicateType.STRING,
        field=field.api_name,
        value='yes',
    )

    # Task 3 starts after tasks 1 and 2
    task_3.parents = [task_1.api_name, task_2.api_name]
    task_3.save(update_fields=['parents'])
    api_client.token_authenticate(owner)

    # act
    response = api_client.post(
        f'/v2/tasks/{task_4.id}/revert',
        data={'comment': 'text_comment'},
    )

    # assert
    assert response.status_code == 400
    assert response.data['code'] == ErrorCode.VALIDATION_ERROR
    assert response.data['message'] == messages.MSG_PW_0080(task_3.name)
    workflow.refresh_from_db()
    assert workflow.status == WorkflowStatus.RUNNING
    task_1.refresh_from_db()
    assert task_1.status == TaskStatus.COMPLETED
    task_2.refresh_from_db()
    assert task_2.status == TaskStatus.SKIPPED
    task_3.refresh_from_db()
    assert task_3.status == TaskStatus.COMPLETED
    task_4.refresh_from_db()
    assert task_4.status == TaskStatus.ACTIVE


def test_revert__revert_task_skip_on_return__start_prev_task(api_client):

    # arrange
    owner = create_test_owner()
    workflow = create_test_workflow(
        user=owner,
        tasks_count=3,
        active_task_number=3,
    )
    task_1 = workflow.tasks.get(number=1)
    task_2 = workflow.tasks.get(number=2)
    task_2.skip_on_return = True
    task_2.save(update_fields=['skip_on_return'])
    task_3 = workflow.tasks.get(number=3)
    api_client.token_authenticate(owner)

    # act
    response = api_client.post(
        f'/v2/tasks/{task_3.id}/revert',
        data={'comment': 'text_comment'},
    )

    # assert
    assert response.status_code == 204
    task_1.refresh_from_db()
    assert task_1.status == TaskStatus.ACTIVE
    task_2.refresh_from_db()
    assert task_2.status == TaskStatus.PENDING
    task_3.refresh_from_db()
    assert task_3.status == TaskStatus.PENDING


def test_revert__chain_skip_on_return__start_first_not_skipped_task(
    api_client,
):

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
    workflow.tasks.filter(id__in=[task_2.id, task_3.id]).update(
        skip_on_return=True,
    )
    task_4 = workflow.tasks.get(number=4)
    api_client.token_authenticate(owner)

    # act
    response = api_client.post(
        f'/v2/tasks/{task_4.id}/revert',
        data={'comment': 'text_comment'},
    )

    # assert
    assert response.status_code == 204
    task_1.refresh_from_db()
    assert task_1.status == TaskStatus.ACTIVE
    task_2.refresh_from_db()
    assert task_2.status == TaskStatus.PENDING
    task_3.refresh_from_db()
    assert task_3.status == TaskStatus.PENDING
    task_4.refresh_from_db()
    assert task_4.status == TaskStatus.PENDING


def test_revert__shared_ancestor_of_skipped_branches__start_once(
    api_client,
):

    """
             task_1
             /    \\
        task_2    task_3   (skip on return)
             \\    /
             task_4        (revert from)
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
    workflow.tasks.filter(id__in=[task_2.id, task_3.id]).update(
        skip_on_return=True,
    )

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
        operator=PredicateOperator.COMPLETED_OR_SKIPPED,
        field_type=PredicateType.TASK,
        field=task_1.api_name,
        value=None,
    )

    # Task 4 starts after tasks 2 and 3
    task_4.conditions.all().delete()
    task_4.parents = [task_2.api_name, task_3.api_name]
    task_4.save(update_fields=['parents'])
    condition_4 = Condition.objects.create(
        task=task_4,
        action=ConditionAction.START_TASK,
        order=0,
    )
    rule_4 = Rule.objects.create(condition=condition_4)
    for parent in (task_2, task_3):
        Predicate.objects.create(
            rule=rule_4,
            operator=PredicateOperator.COMPLETED_OR_SKIPPED,
            field_type=PredicateType.TASK,
            field=parent.api_name,
            value=None,
        )
    task_1_start_events = WorkflowEvent.objects.filter(
        task=task_1,
        type=WorkflowEventType.TASK_START,
    )
    task_1_start_events_count = task_1_start_events.count()
    api_client.token_authenticate(owner)

    # act
    response = api_client.post(
        f'/v2/tasks/{task_4.id}/revert',
        data={'comment': 'text_comment'},
    )

    # assert
    assert response.status_code == 204
    task_1.refresh_from_db()
    assert task_1.status == TaskStatus.ACTIVE
    task_2.refresh_from_db()
    assert task_2.status == TaskStatus.PENDING
    task_3.refresh_from_db()
    assert task_3.status == TaskStatus.PENDING
    task_4.refresh_from_db()
    assert task_4.status == TaskStatus.PENDING
    assert task_1_start_events.count() == task_1_start_events_count + 1


def test_revert__shared_skipped_ancestor__skip_once(api_client):

    """
             task_1
               |
             task_2        (skip on return, no start condition)
             /    \\
        task_3    task_4   (skip on return)
             \\    /
             task_5        (revert from)

    A start condition on task_1 would block the second visit of task_2,
    because task_1 is already active by then
    """

    # arrange
    owner = create_test_owner()
    workflow = create_test_workflow(
        user=owner,
        tasks_count=5,
        active_task_number=5,
    )
    task_1 = workflow.tasks.get(number=1)
    task_2 = workflow.tasks.get(number=2)
    task_3 = workflow.tasks.get(number=3)
    task_4 = workflow.tasks.get(number=4)
    task_5 = workflow.tasks.get(number=5)
    workflow.tasks.filter(
        id__in=[task_2.id, task_3.id, task_4.id],
    ).update(skip_on_return=True)
    task_2.conditions.all().delete()

    # Task 4 starts after task 2
    task_4.conditions.all().delete()
    task_4.parents = [task_2.api_name]
    task_4.save(update_fields=['parents'])
    condition_4 = Condition.objects.create(
        task=task_4,
        action=ConditionAction.START_TASK,
        order=0,
    )
    rule_4 = Rule.objects.create(condition=condition_4)
    Predicate.objects.create(
        rule=rule_4,
        operator=PredicateOperator.COMPLETED_OR_SKIPPED,
        field_type=PredicateType.TASK,
        field=task_2.api_name,
        value=None,
    )

    # Task 5 starts after tasks 3 and 4
    task_5.conditions.all().delete()
    task_5.parents = [task_3.api_name, task_4.api_name]
    task_5.save(update_fields=['parents'])
    condition_5 = Condition.objects.create(
        task=task_5,
        action=ConditionAction.START_TASK,
        order=0,
    )
    rule_5 = Rule.objects.create(condition=condition_5)
    for parent in (task_3, task_4):
        Predicate.objects.create(
            rule=rule_5,
            operator=PredicateOperator.COMPLETED_OR_SKIPPED,
            field_type=PredicateType.TASK,
            field=parent.api_name,
            value=None,
        )
    task_1_start_events = WorkflowEvent.objects.filter(
        task=task_1,
        type=WorkflowEventType.TASK_START,
    )
    task_1_start_events_count = task_1_start_events.count()
    task_2_skip_events = WorkflowEvent.objects.filter(
        task=task_2,
        type=WorkflowEventType.TASK_SKIP,
    )
    task_2_skip_events_count = task_2_skip_events.count()
    api_client.token_authenticate(owner)

    # act
    response = api_client.post(
        f'/v2/tasks/{task_5.id}/revert',
        data={'comment': 'text_comment'},
    )

    # assert
    assert response.status_code == 204
    task_1.refresh_from_db()
    assert task_1.status == TaskStatus.ACTIVE
    for task in (task_3, task_4, task_5):
        task.refresh_from_db()
        assert task.status == TaskStatus.PENDING
    assert task_1_start_events.count() == task_1_start_events_count + 1
    assert task_2_skip_events.count() == task_2_skip_events_count + 1


def test_revert__skipped_branches_of_different_length__restart_both(
    api_client,
):

    """
             task_1
             /    \\
            |     task_3
            |       |
        task_2    task_4   (task_2, task_4: skip on return)
             \\    /
             task_5        (revert from)

    task_1 is restarted by skipped task_2, so the start condition
    of task_3 is not passed: task_3 and task_4 are set pending
    and passed again after task_1
    """

    # arrange
    owner = create_test_owner()
    workflow = create_test_workflow(
        user=owner,
        tasks_count=5,
        active_task_number=5,
    )
    task_1 = workflow.tasks.get(number=1)
    task_2 = workflow.tasks.get(number=2)
    task_3 = workflow.tasks.get(number=3)
    task_4 = workflow.tasks.get(number=4)
    task_5 = workflow.tasks.get(number=5)
    workflow.tasks.filter(
        id__in=[task_2.id, task_4.id],
    ).update(skip_on_return=True)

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
        operator=PredicateOperator.COMPLETED_OR_SKIPPED,
        field_type=PredicateType.TASK,
        field=task_1.api_name,
        value=None,
    )

    # Task 5 starts after tasks 2 and 4
    task_5.conditions.all().delete()
    task_5.parents = [task_2.api_name, task_4.api_name]
    task_5.save(update_fields=['parents'])
    condition_5 = Condition.objects.create(
        task=task_5,
        action=ConditionAction.START_TASK,
        order=0,
    )
    rule_5 = Rule.objects.create(condition=condition_5)
    Predicate.objects.create(
        rule=rule_5,
        operator=PredicateOperator.COMPLETED_OR_SKIPPED,
        field_type=PredicateType.TASK,
        field=task_2.api_name,
        value=None,
    )
    Predicate.objects.create(
        rule=rule_5,
        operator=PredicateOperator.COMPLETED_OR_SKIPPED,
        field_type=PredicateType.TASK,
        field=task_4.api_name,
        value=None,
    )
    api_client.token_authenticate(owner)

    # act
    response_revert = api_client.post(
        f'/v2/tasks/{task_5.id}/revert',
        data={'comment': 'text_comment'},
    )

    # assert
    assert response_revert.status_code == 204
    task_1.refresh_from_db()
    assert task_1.status == TaskStatus.ACTIVE

    task_2.refresh_from_db()
    assert task_2.status == TaskStatus.PENDING

    task_3.refresh_from_db()
    assert task_3.status == TaskStatus.PENDING

    task_4.refresh_from_db()
    assert task_4.status == TaskStatus.PENDING

    task_5.refresh_from_db()
    assert task_5.status == TaskStatus.PENDING


def test_revert__parent_condition_not_passed__start_grandparent(
    api_client,
):

    """
        task_1   (completed)
          |
        task_2   (completed, start condition: Approved=yes,
          |       the kickoff field "Approved" is "no")
        task_3   (completed, skip on return)
          |
        task_4   (active, revert from)

    Return from task_4 goes back through task_3 (skip on return)
    to task_2. The start condition of task_2 is not passed,
    so the return goes further back to task_1:
        task_1 - active, its start condition is passed
        task_2 - pending, its start condition is not passed
        task_3 - pending, skipped on return, its parent is pending
        task_4 - pending, the workflow is returned from it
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
    task_3.skip_on_return = True
    task_3.save(update_fields=['skip_on_return'])
    field = TaskField.objects.create(
        kickoff=workflow.kickoff_instance,
        name='Approved',
        api_name='field-1',
        type=FieldType.STRING,
        workflow=workflow,
        value='no',
        account=owner.account,
    )

    # Task 2 starts after task 1 if "yes" approved
    task_2.conditions.all().delete()
    condition_2 = Condition.objects.create(
        task=task_2,
        action=ConditionAction.START_TASK,
        order=0,
    )
    rule_2 = Rule.objects.create(condition=condition_2)
    Predicate.objects.create(
        rule=rule_2,
        operator=PredicateOperator.COMPLETED_OR_SKIPPED,
        field_type=PredicateType.TASK,
        field=task_1.api_name,
        value=None,
    )
    Predicate.objects.create(
        rule=rule_2,
        operator=PredicateOperator.EQUAL,
        field_type=PredicateType.STRING,
        field=field.api_name,
        value='yes',
    )
    api_client.token_authenticate(owner)

    # act
    response_revert = api_client.post(
        f'/v2/tasks/{task_4.id}/revert',
        data={'comment': 'text_comment'},
    )

    # assert
    assert response_revert.status_code == 204
    workflow.refresh_from_db()
    assert workflow.status == WorkflowStatus.RUNNING

    task_1.refresh_from_db()
    assert task_1.status == TaskStatus.ACTIVE

    task_2.refresh_from_db()
    assert task_2.status == TaskStatus.PENDING

    task_3.refresh_from_db()
    assert task_3.status == TaskStatus.PENDING

    task_4.refresh_from_db()
    assert task_4.status == TaskStatus.PENDING


def test_revert__revert_to_task_condition_not_passed__start_prev_task(
    api_client,
):

    """
        task_1   (completed)
          |
        task_2   (completed, start condition: Approved=yes,
          |       the kickoff field "Approved" is "no")
        task_3   (active, revert from)

    The start condition of task_2 is not passed,
    so the return goes further back to task_1:
        task_1 - active, its start condition is passed
        task_2 - pending, its start condition is not passed
        task_3 - pending, the workflow is returned from it
    """

    # arrange
    owner = create_test_owner()
    workflow = create_test_workflow(
        user=owner,
        tasks_count=3,
        active_task_number=3,
    )
    task_1 = workflow.tasks.get(number=1)
    task_2 = workflow.tasks.get(number=2)
    task_3 = workflow.tasks.get(number=3)
    field = TaskField.objects.create(
        kickoff=workflow.kickoff_instance,
        name='Approved',
        api_name='field-1',
        type=FieldType.STRING,
        workflow=workflow,
        value='no',
        account=owner.account,
    )
    task_2.conditions.all().delete()
    condition_2 = Condition.objects.create(
        task=task_2,
        action=ConditionAction.START_TASK,
        order=0,
    )
    rule_2 = Rule.objects.create(condition=condition_2)
    Predicate.objects.create(
        rule=rule_2,
        operator=PredicateOperator.COMPLETED_OR_SKIPPED,
        field_type=PredicateType.TASK,
        field=task_1.api_name,
        value=None,
    )
    Predicate.objects.create(
        rule=rule_2,
        operator=PredicateOperator.EQUAL,
        field_type=PredicateType.STRING,
        field=field.api_name,
        value='yes',
    )
    api_client.token_authenticate(owner)

    # act
    response = api_client.post(
        f'/v2/tasks/{task_3.id}/revert',
        data={'comment': 'text_comment'},
    )

    # assert
    assert response.status_code == 204
    workflow.refresh_from_db()
    assert workflow.status == WorkflowStatus.RUNNING
    task_1.refresh_from_db()
    assert task_1.status == TaskStatus.ACTIVE
    task_2.refresh_from_db()
    assert task_2.status == TaskStatus.PENDING
    task_3.refresh_from_db()
    assert task_3.status == TaskStatus.PENDING


def test_revert__first_task_skip_on_return__validation_error(api_client):

    # arrange
    owner = create_test_owner()
    workflow = create_test_workflow(
        user=owner,
        tasks_count=2,
        active_task_number=2,
    )
    task_1 = workflow.tasks.get(number=1)
    task_1.skip_on_return = True
    task_1.save(update_fields=['skip_on_return'])
    task_2 = workflow.tasks.get(number=2)
    api_client.token_authenticate(owner)

    # act
    response = api_client.post(
        f'/v2/tasks/{task_2.id}/revert',
        data={'comment': 'text_comment'},
    )

    # assert
    assert response.status_code == 400
    assert response.data['code'] == ErrorCode.VALIDATION_ERROR
    assert response.data['message'] == messages.MSG_PW_0092(task_1.name)
    task_1.refresh_from_db()
    assert task_1.status == TaskStatus.COMPLETED
    task_2.refresh_from_db()
    assert task_2.status == TaskStatus.ACTIVE


def test_revert__chain_skip_on_return_to_first_task__validation_error(
    api_client,
):

    # arrange
    owner = create_test_owner()
    workflow = create_test_workflow(
        user=owner,
        tasks_count=3,
        active_task_number=3,
    )
    task_1 = workflow.tasks.get(number=1)
    task_2 = workflow.tasks.get(number=2)
    workflow.tasks.filter(id__in=[task_1.id, task_2.id]).update(
        skip_on_return=True,
    )
    task_3 = workflow.tasks.get(number=3)
    api_client.token_authenticate(owner)

    # act
    response = api_client.post(
        f'/v2/tasks/{task_3.id}/revert',
        data={'comment': 'text_comment'},
    )

    # assert
    assert response.status_code == 400
    assert response.data['code'] == ErrorCode.VALIDATION_ERROR
    assert response.data['message'] == messages.MSG_PW_0092(task_1.name)
    task_1.refresh_from_db()
    assert task_1.status == TaskStatus.COMPLETED
    task_2.refresh_from_db()
    assert task_2.status == TaskStatus.COMPLETED
    task_3.refresh_from_db()
    assert task_3.status == TaskStatus.ACTIVE


def test_revert__parallel_parents_skip_on_return__validation_error(
    api_client,
):

    """
      task_1 (completed,              task_2 (completed,
              skip on return)                 skip on return)
                     \\                 /
                      task_3 (active, revert from)

    Both parents of task_3 are skipped on return
    and there are no tasks before them: the return is not possible
    """

    # arrange
    owner = create_test_owner()
    workflow = create_test_workflow(
        user=owner,
        tasks_count=3,
        active_task_number=3,
    )
    task_1 = workflow.tasks.get(number=1)
    task_2 = workflow.tasks.get(number=2)
    task_3 = workflow.tasks.get(number=3)

    # Task 2 has no parents
    task_2.conditions.all().delete()
    task_2.parents = []
    task_2.save(update_fields=['parents'])
    workflow.tasks.filter(id__in=[task_1.id, task_2.id]).update(
        skip_on_return=True,
    )

    # Task 3 starts after tasks 1 and 2
    task_3.parents = [task_1.api_name, task_2.api_name]
    task_3.save(update_fields=['parents'])
    api_client.token_authenticate(owner)

    # act
    response = api_client.post(
        f'/v2/tasks/{task_3.id}/revert',
        data={'comment': 'text_comment'},
    )

    # assert
    assert response.status_code == 400
    assert response.data['code'] == ErrorCode.VALIDATION_ERROR
    assert response.data['message'] == messages.MSG_PW_0092(task_1.name)
    workflow.refresh_from_db()
    assert workflow.status == WorkflowStatus.RUNNING
    task_1.refresh_from_db()
    assert task_1.status == TaskStatus.COMPLETED
    task_2.refresh_from_db()
    assert task_2.status == TaskStatus.COMPLETED
    task_3.refresh_from_db()
    assert task_3.status == TaskStatus.ACTIVE


def test_revert__revert_task_skip_on_return_first__validation_error(
    api_client,
):

    """
        task_1   (completed, skip on return)
          |
        task_2   (completed)
          |
        task_3   (active, revert from, revert task: task_1)

    The return goes to the revert task task_1, not to the parent
    task_2. task_1 is skipped on return and there are no tasks
    before it: the return is not possible
    """

    # arrange
    owner = create_test_owner()
    workflow = create_test_workflow(
        user=owner,
        tasks_count=3,
        active_task_number=3,
    )
    task_1 = workflow.tasks.get(number=1)
    task_2 = workflow.tasks.get(number=2)
    task_3 = workflow.tasks.get(number=3)
    task_1.skip_on_return = True
    task_1.save(update_fields=['skip_on_return'])
    task_3.revert_task = task_1.api_name
    task_3.save(update_fields=['revert_task'])
    api_client.token_authenticate(owner)

    # act
    response = api_client.post(
        f'/v2/tasks/{task_3.id}/revert',
        data={'comment': 'text_comment'},
    )

    # assert
    assert response.status_code == 400
    assert response.data['code'] == ErrorCode.VALIDATION_ERROR
    assert response.data['message'] == messages.MSG_PW_0092(task_1.name)
    workflow.refresh_from_db()
    assert workflow.status == WorkflowStatus.RUNNING
    task_1.refresh_from_db()
    assert task_1.status == TaskStatus.COMPLETED
    task_2.refresh_from_db()
    assert task_2.status == TaskStatus.COMPLETED
    task_3.refresh_from_db()
    assert task_3.status == TaskStatus.ACTIVE


def test_revert__merge_task_with_skipped_branch_2__return_to_task_3(
    api_client,
):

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
    field = TaskField.objects.create(
        task=task_1,
        name='Choice',
        api_name='field-1',
        type=FieldType.STRING,
        workflow=workflow,
        value='0',
        account=owner.account,
    )

    # Task 2 is skipped if "0" selected
    condition_2 = Condition.objects.create(
        task=task_2,
        action=ConditionAction.SKIP_TASK,
        order=1,
    )
    rule_2 = Rule.objects.create(condition=condition_2)
    Predicate.objects.create(
        rule=rule_2,
        operator=PredicateOperator.EQUAL,
        field_type=PredicateType.STRING,
        field=field.api_name,
        value='0',
    )

    # Task 3 starts after task 1 and is skipped if "1" selected
    task_3.conditions.all().delete()
    task_3.parents = [task_1.api_name]
    task_3.save(update_fields=['parents'])
    start_condition_3 = Condition.objects.create(
        task=task_3,
        action=ConditionAction.START_TASK,
        order=0,
    )
    start_rule_3 = Rule.objects.create(condition=start_condition_3)
    Predicate.objects.create(
        rule=start_rule_3,
        operator=PredicateOperator.COMPLETED_OR_SKIPPED,
        field_type=PredicateType.TASK,
        field=task_1.api_name,
        value=None,
    )
    skip_condition_3 = Condition.objects.create(
        task=task_3,
        action=ConditionAction.SKIP_TASK,
        order=1,
    )
    skip_rule_3 = Rule.objects.create(condition=skip_condition_3)
    Predicate.objects.create(
        rule=skip_rule_3,
        operator=PredicateOperator.EQUAL,
        field_type=PredicateType.STRING,
        field=field.api_name,
        value='1',
    )

    # Task 4 starts after tasks 2 and 3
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
        operator=PredicateOperator.COMPLETED_OR_SKIPPED,
        field_type=PredicateType.TASK,
        field=task_2.api_name,
        value=None,
    )
    Predicate.objects.create(
        rule=rule_4,
        operator=PredicateOperator.COMPLETED_OR_SKIPPED,
        field_type=PredicateType.TASK,
        field=task_3.api_name,
        value=None,
    )

    task_2.status = TaskStatus.SKIPPED
    task_2.save(update_fields=['status'])
    api_client.token_authenticate(owner)

    # act
    response = api_client.post(
        f'/v2/tasks/{task_4.id}/revert',
        data={'comment': 'text_comment'},
    )

    # assert
    assert response.status_code == 204
    workflow.refresh_from_db()
    assert workflow.status == WorkflowStatus.RUNNING
    task_1.refresh_from_db()
    assert task_1.status == TaskStatus.COMPLETED
    task_2.refresh_from_db()
    assert task_2.status != TaskStatus.ACTIVE
    task_3.refresh_from_db()
    assert task_3.status == TaskStatus.ACTIVE
    task_4.refresh_from_db()
    assert task_4.status == TaskStatus.PENDING


def test_revert__merge_task_with_skipped_branch_3__return_to_task_2(
    api_client,
):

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
    field = TaskField.objects.create(
        task=task_1,
        name='Choice',
        api_name='field-1',
        type=FieldType.STRING,
        workflow=workflow,
        value='1',
        account=owner.account,
    )

    # Task 2 is skipped if "0" selected
    condition_2 = Condition.objects.create(
        task=task_2,
        action=ConditionAction.SKIP_TASK,
        order=1,
    )
    rule_2 = Rule.objects.create(condition=condition_2)
    Predicate.objects.create(
        rule=rule_2,
        operator=PredicateOperator.EQUAL,
        field_type=PredicateType.STRING,
        field=field.api_name,
        value='0',
    )

    # Task 3 starts after task 1 and is skipped if "1" selected
    task_3.conditions.all().delete()
    task_3.parents = [task_1.api_name]
    task_3.save(update_fields=['parents'])
    start_condition_3 = Condition.objects.create(
        task=task_3,
        action=ConditionAction.START_TASK,
        order=0,
    )
    start_rule_3 = Rule.objects.create(condition=start_condition_3)
    Predicate.objects.create(
        rule=start_rule_3,
        operator=PredicateOperator.COMPLETED_OR_SKIPPED,
        field_type=PredicateType.TASK,
        field=task_1.api_name,
        value=None,
    )
    skip_condition_3 = Condition.objects.create(
        task=task_3,
        action=ConditionAction.SKIP_TASK,
        order=1,
    )
    skip_rule_3 = Rule.objects.create(condition=skip_condition_3)
    Predicate.objects.create(
        rule=skip_rule_3,
        operator=PredicateOperator.EQUAL,
        field_type=PredicateType.STRING,
        field=field.api_name,
        value='1',
    )

    # Task 4 starts after tasks 2 and 3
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
        operator=PredicateOperator.COMPLETED_OR_SKIPPED,
        field_type=PredicateType.TASK,
        field=task_2.api_name,
        value=None,
    )
    Predicate.objects.create(
        rule=rule_4,
        operator=PredicateOperator.COMPLETED_OR_SKIPPED,
        field_type=PredicateType.TASK,
        field=task_3.api_name,
        value=None,
    )

    task_3.status = TaskStatus.SKIPPED
    task_3.save(update_fields=['status'])
    api_client.token_authenticate(owner)

    # act
    response = api_client.post(
        f'/v2/tasks/{task_4.id}/revert',
        data={'comment': 'text_comment'},
    )

    # assert
    assert response.status_code == 204
    workflow.refresh_from_db()
    assert workflow.status == WorkflowStatus.RUNNING
    task_1.refresh_from_db()
    assert task_1.status == TaskStatus.COMPLETED
    task_2.refresh_from_db()
    assert task_2.status == TaskStatus.ACTIVE
    task_3.refresh_from_db()
    assert task_3.status != TaskStatus.ACTIVE
    task_4.refresh_from_db()
    assert task_4.status == TaskStatus.PENDING


def test_revert__skipped_branch_and_deep_branch__return_to_task_4(
    api_client,
):

    # arrange
    owner = create_test_owner()
    workflow = create_test_workflow(
        user=owner,
        tasks_count=5,
        active_task_number=5,
    )
    task_1 = workflow.tasks.get(number=1)
    task_2 = workflow.tasks.get(number=2)
    task_3 = workflow.tasks.get(number=3)
    task_4 = workflow.tasks.get(number=4)
    task_5 = workflow.tasks.get(number=5)
    field = TaskField.objects.create(
        task=task_1,
        name='Choice',
        api_name='field-1',
        type=FieldType.STRING,
        workflow=workflow,
        value='0',
        account=owner.account,
    )

    # Task 2 is skipped if "0" selected
    condition_2 = Condition.objects.create(
        task=task_2,
        action=ConditionAction.SKIP_TASK,
        order=1,
    )
    rule_2 = Rule.objects.create(condition=condition_2)
    Predicate.objects.create(
        rule=rule_2,
        operator=PredicateOperator.EQUAL,
        field_type=PredicateType.STRING,
        field=field.api_name,
        value='0',
    )

    # Task 3 starts after task 1, task 4 starts after task 3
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
        operator=PredicateOperator.COMPLETED_OR_SKIPPED,
        field_type=PredicateType.TASK,
        field=task_1.api_name,
        value=None,
    )

    # Task 5 starts after tasks 2 and 4
    task_5.conditions.all().delete()
    task_5.parents = [task_2.api_name, task_4.api_name]
    task_5.save(update_fields=['parents'])
    condition_5 = Condition.objects.create(
        task=task_5,
        action=ConditionAction.START_TASK,
        order=0,
    )
    rule_5 = Rule.objects.create(condition=condition_5)
    Predicate.objects.create(
        rule=rule_5,
        operator=PredicateOperator.COMPLETED_OR_SKIPPED,
        field_type=PredicateType.TASK,
        field=task_2.api_name,
        value=None,
    )
    Predicate.objects.create(
        rule=rule_5,
        operator=PredicateOperator.COMPLETED_OR_SKIPPED,
        field_type=PredicateType.TASK,
        field=task_4.api_name,
        value=None,
    )

    task_2.status = TaskStatus.SKIPPED
    task_2.save(update_fields=['status'])
    api_client.token_authenticate(owner)

    # act
    response = api_client.post(
        f'/v2/tasks/{task_5.id}/revert',
        data={'comment': 'text_comment'},
    )

    # assert
    assert response.status_code == 204
    workflow.refresh_from_db()
    assert workflow.status == WorkflowStatus.RUNNING
    task_1.refresh_from_db()
    assert task_1.status == TaskStatus.COMPLETED
    task_2.refresh_from_db()
    assert task_2.status == TaskStatus.SKIPPED
    task_3.refresh_from_db()
    assert task_3.status == TaskStatus.COMPLETED
    task_4.refresh_from_db()
    assert task_4.status == TaskStatus.ACTIVE
    task_5.refresh_from_db()
    assert task_5.status == TaskStatus.PENDING


def test_revert__skip_on_return_branch_2_and_active_branch__start_task_3(
    api_client,
):

    """
             task_1
             /    \\
        task_2    task_3
   (skip on return) |
             \\    /
             task_4        (revert from)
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
        operator=PredicateOperator.COMPLETED_OR_SKIPPED,
        field_type=PredicateType.TASK,
        field=task_1.api_name,
        value=None,
    )

    # Task 4 starts after tasks 2 and 3
    task_4.conditions.all().delete()
    task_4.parents = [task_2.api_name, task_3.api_name]
    task_4.save(update_fields=['parents'])
    condition_4 = Condition.objects.create(
        task=task_4,
        action=ConditionAction.START_TASK,
        order=0,
    )
    rule_4 = Rule.objects.create(condition=condition_4)
    for parent in (task_2, task_3):
        Predicate.objects.create(
            rule=rule_4,
            operator=PredicateOperator.COMPLETED_OR_SKIPPED,
            field_type=PredicateType.TASK,
            field=parent.api_name,
            value=None,
        )
    api_client.token_authenticate(owner)

    # act
    response = api_client.post(
        f'/v2/tasks/{task_4.id}/revert',
        data={'comment': 'text_comment'},
    )

    # assert
    assert response.status_code == 204
    workflow.refresh_from_db()
    assert workflow.status == WorkflowStatus.RUNNING
    task_1.refresh_from_db()
    assert task_1.status == TaskStatus.COMPLETED
    task_2.refresh_from_db()
    assert task_2.status == TaskStatus.SKIPPED
    task_3.refresh_from_db()
    assert task_3.status == TaskStatus.ACTIVE
    task_4.refresh_from_db()
    assert task_4.status == TaskStatus.PENDING


def test_revert__skip_on_return_branch_3_and_active_branch__start_task_2(
    api_client,
    mocker,
):

    """
             task_1
             /    \\
        task_2    task_3   (skip on return)
             \\    /
             task_4        (revert from)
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
    task_3.skip_on_return = True
    task_3.save(update_fields=['skip_on_return'])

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
        operator=PredicateOperator.COMPLETED_OR_SKIPPED,
        field_type=PredicateType.TASK,
        field=task_1.api_name,
        value=None,
    )

    # Task 4 starts after tasks 2 and 3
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
        operator=PredicateOperator.COMPLETED_OR_SKIPPED,
        field_type=PredicateType.TASK,
        field=task_2.api_name,
        value=None,
    )
    Predicate.objects.create(
        rule=rule_4,
        operator=PredicateOperator.COMPLETED_OR_SKIPPED,
        field_type=PredicateType.TASK,
        field=task_4.api_name,
        value=None,
    )
    send_new_task_notification_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'send_new_task_notification.delay',
    )
    api_client.token_authenticate(owner)

    # act
    response = api_client.post(
        f'/v2/tasks/{task_4.id}/revert',
        data={'comment': 'text_comment'},
    )

    # assert
    assert response.status_code == 204
    task_1.refresh_from_db()
    assert task_1.status == TaskStatus.COMPLETED
    task_2.refresh_from_db()
    assert task_2.status == TaskStatus.ACTIVE
    task_3.refresh_from_db()
    assert task_3.status == TaskStatus.SKIPPED
    task_4.refresh_from_db()
    assert task_4.status == TaskStatus.PENDING
    notified_tasks_ids = [
        call.kwargs['task_id']
        for call in send_new_task_notification_mock.call_args_list
    ]
    assert notified_tasks_ids == [task_2.id]


def test_revert__unrelated_active_branch__validation_error(api_client):

    """
                 task_1
                 /    \\
            task_2    task_4   (active, the branch is not joined)
    (skip on return)
               |
            task_3             (active, revert from)

    task_2 is skipped on return and task_1 cannot be restarted
    because its descendant task_4 is active: the return is not possible
    """

    # arrange
    owner = create_test_owner()
    workflow = create_test_workflow(
        user=owner,
        tasks_count=4,
        active_task_number=3,
    )
    task_1 = workflow.tasks.get(number=1)
    task_2 = workflow.tasks.get(number=2)
    task_3 = workflow.tasks.get(number=3)
    task_4 = workflow.tasks.get(number=4)
    task_2.skip_on_return = True
    task_2.save(update_fields=['skip_on_return'])

    # Task 4 starts after task 1 and is active
    task_4.conditions.all().delete()
    task_4.parents = [task_1.api_name]
    task_4.status = TaskStatus.ACTIVE
    task_4.date_started = task_3.date_started
    task_4.date_first_started = task_3.date_first_started
    task_4.save(
        update_fields=[
            'parents',
            'status',
            'date_started',
            'date_first_started',
        ],
    )
    condition_4 = Condition.objects.create(
        task=task_4,
        action=ConditionAction.START_TASK,
        order=0,
    )
    rule_4 = Rule.objects.create(condition=condition_4)
    Predicate.objects.create(
        rule=rule_4,
        operator=PredicateOperator.COMPLETED_OR_SKIPPED,
        field_type=PredicateType.TASK,
        field=task_1.api_name,
        value=None,
    )
    api_client.token_authenticate(owner)

    # act
    response = api_client.post(
        f'/v2/tasks/{task_3.id}/revert',
        data={'comment': 'text_comment'},
    )

    # assert
    assert response.status_code == 400
    assert response.data['message'] == messages.MSG_PW_0097(task_2.name)
    assert response.data['code'] == ErrorCode.VALIDATION_ERROR
    workflow.refresh_from_db()
    assert workflow.status == WorkflowStatus.RUNNING
    task_1.refresh_from_db()
    assert task_1.status == TaskStatus.COMPLETED
    task_2.refresh_from_db()
    assert task_2.status == TaskStatus.COMPLETED
    task_3.refresh_from_db()
    assert task_3.status == TaskStatus.ACTIVE
    task_4.refresh_from_db()
    assert task_4.status == TaskStatus.ACTIVE


def test_revert__skipped_by_condition_and_parent_blocked__validation_error(
    api_client,
):

    """
                 task_1   (completed)
                 /    \\
            task_2    task_4   (active, the branch is not joined)
    (skipped by condition)
               |
            task_3             (active, revert from)

    task_2 cannot be started because of the skip condition,
    task_1 cannot be restarted because its descendant task_4
    is active: the return is not possible
    """

    # arrange
    owner = create_test_owner()
    workflow = create_test_workflow(
        user=owner,
        tasks_count=4,
        active_task_number=3,
    )
    task_1 = workflow.tasks.get(number=1)
    task_2 = workflow.tasks.get(number=2)
    task_3 = workflow.tasks.get(number=3)
    task_4 = workflow.tasks.get(number=4)
    field = TaskField.objects.create(
        kickoff=workflow.kickoff_instance,
        name='Skip task 2',
        api_name='field-1',
        type=FieldType.STRING,
        workflow=workflow,
        value='yes',
        account=owner.account,
    )

    # Task 2 is skipped if "Skip task 2" is "yes"
    task_2.status = TaskStatus.SKIPPED
    task_2.save(update_fields=['status'])
    condition_2 = Condition.objects.create(
        task=task_2,
        action=ConditionAction.SKIP_TASK,
        order=1,
    )
    rule_2 = Rule.objects.create(condition=condition_2)
    Predicate.objects.create(
        rule=rule_2,
        operator=PredicateOperator.EQUAL,
        field_type=PredicateType.STRING,
        field=field.api_name,
        value='yes',
    )

    # Task 4 starts after task 1 and is active
    task_4.conditions.all().delete()
    task_4.parents = [task_1.api_name]
    task_4.status = TaskStatus.ACTIVE
    task_4.date_started = task_3.date_started
    task_4.date_first_started = task_3.date_first_started
    task_4.save(
        update_fields=[
            'parents',
            'status',
            'date_started',
            'date_first_started',
        ],
    )
    condition_4 = Condition.objects.create(
        task=task_4,
        action=ConditionAction.START_TASK,
        order=0,
    )
    rule_4 = Rule.objects.create(condition=condition_4)
    Predicate.objects.create(
        rule=rule_4,
        operator=PredicateOperator.COMPLETED_OR_SKIPPED,
        field_type=PredicateType.TASK,
        field=task_1.api_name,
        value=None,
    )
    api_client.token_authenticate(owner)

    # act
    response = api_client.post(
        f'/v2/tasks/{task_3.id}/revert',
        data={'comment': 'text_comment'},
    )

    # assert
    assert response.status_code == 400
    assert response.data['code'] == ErrorCode.VALIDATION_ERROR
    assert response.data['message'] == messages.MSG_PW_0097(task_2.name)
    workflow.refresh_from_db()
    assert workflow.status == WorkflowStatus.RUNNING
    task_1.refresh_from_db()
    assert task_1.status == TaskStatus.COMPLETED
    task_2.refresh_from_db()
    assert task_2.status == TaskStatus.SKIPPED
    task_3.refresh_from_db()
    assert task_3.status == TaskStatus.ACTIVE
    task_4.refresh_from_db()
    assert task_4.status == TaskStatus.ACTIVE


def test_revert__skip_on_return_root_and_blocked__validation_error(
    api_client,
):

    """
                 task_1   (completed)
                 /    \\
            task_2    task_5   (active, the branch is not joined)
    (completed,
     skip on return)       task_3   (completed, skip on return)
                \\        /
                  task_4         (active, revert from)

    task_2 is skipped on return and task_1 cannot be restarted
    because its descendant task_5 is active. task_3 is skipped
    on return and there are no tasks before it. Not all of the
    first tasks are skipped on return, so the "active tasks
    in another branch" error is returned
    """

    # arrange
    owner = create_test_owner()
    workflow = create_test_workflow(
        user=owner,
        tasks_count=5,
        active_task_number=4,
    )
    task_1 = workflow.tasks.get(number=1)
    task_2 = workflow.tasks.get(number=2)
    task_3 = workflow.tasks.get(number=3)
    task_4 = workflow.tasks.get(number=4)
    task_5 = workflow.tasks.get(number=5)

    # Task 3 has no parents
    task_3.conditions.all().delete()
    task_3.parents = []
    task_3.save(update_fields=['parents'])
    workflow.tasks.filter(id__in=[task_2.id, task_3.id]).update(
        skip_on_return=True,
    )

    # Task 4 starts after tasks 2 and 3
    task_4.parents = [task_2.api_name, task_3.api_name]
    task_4.save(update_fields=['parents'])

    # Task 5 starts after task 1 and is active
    task_5.conditions.all().delete()
    task_5.parents = [task_1.api_name]
    task_5.status = TaskStatus.ACTIVE
    task_5.date_started = task_4.date_started
    task_5.date_first_started = task_4.date_first_started
    task_5.save(
        update_fields=[
            'parents',
            'status',
            'date_started',
            'date_first_started',
        ],
    )
    condition_5 = Condition.objects.create(
        task=task_5,
        action=ConditionAction.START_TASK,
        order=0,
    )
    rule_5 = Rule.objects.create(condition=condition_5)
    Predicate.objects.create(
        rule=rule_5,
        operator=PredicateOperator.COMPLETED_OR_SKIPPED,
        field_type=PredicateType.TASK,
        field=task_1.api_name,
        value=None,
    )
    api_client.token_authenticate(owner)

    # act
    response = api_client.post(
        f'/v2/tasks/{task_4.id}/revert',
        data={'comment': 'text_comment'},
    )

    # assert
    assert response.status_code == 400
    assert response.data['code'] == ErrorCode.VALIDATION_ERROR
    assert response.data['message'] == messages.MSG_PW_0097(task_2.name)
    workflow.refresh_from_db()
    assert workflow.status == WorkflowStatus.RUNNING
    task_1.refresh_from_db()
    assert task_1.status == TaskStatus.COMPLETED
    task_2.refresh_from_db()
    assert task_2.status == TaskStatus.COMPLETED
    task_3.refresh_from_db()
    assert task_3.status == TaskStatus.COMPLETED
    task_4.refresh_from_db()
    assert task_4.status == TaskStatus.ACTIVE
    task_5.refresh_from_db()
    assert task_5.status == TaskStatus.ACTIVE


def test_revert__unrelated_active_branch__ok(api_client):

    """
     task_5 (completed)        task_1 (completed)
           //                /      \\
          ||   task_2 (completed)  task_4   (active, the branch is not joined)
          \\  (skip on return)
           \\      |
             task_3  (active, revert from)

    """

    # arrange
    owner = create_test_owner()
    workflow = create_test_workflow(
        user=owner,
        tasks_count=5,
        active_task_number=3,
    )
    task_1 = workflow.tasks.get(number=1)
    task_2 = workflow.tasks.get(number=2)
    task_3 = workflow.tasks.get(number=3)
    task_4 = workflow.tasks.get(number=4)
    task_5 = workflow.tasks.get(number=5)
    task_5.conditions.all().delete()
    task_5.status = TaskStatus.COMPLETED
    task_5.date_completed = timezone.now()
    task_5.save()
    task_5.conditions.all().delete()

    task_3.conditions.all().delete()
    task_3.parents = [task_2.api_name, task_5.api_name]
    task_3.save()
    condition_3 = Condition.objects.create(
        task=task_3,
        action=ConditionAction.START_TASK,
        order=0,
    )
    rule_3 = Rule.objects.create(condition=condition_3)
    Predicate.objects.create(
        rule=rule_3,
        operator=PredicateOperator.COMPLETED_OR_SKIPPED,
        field_type=PredicateType.TASK,
        field=task_2.api_name,
        value=None,
    )
    Predicate.objects.create(
        rule=rule_3,
        operator=PredicateOperator.COMPLETED_OR_SKIPPED,
        field_type=PredicateType.TASK,
        field=task_5.api_name,
        value=None,
    )

    task_2.skip_on_return = True
    task_2.save(update_fields=['skip_on_return'])

    # Task 4 starts after task 1 and is active
    task_4.conditions.all().delete()
    task_4.parents = [task_1.api_name]
    task_4.status = TaskStatus.ACTIVE
    task_4.date_started = task_3.date_started
    task_4.date_first_started = task_3.date_first_started
    task_4.save(
        update_fields=[
            'parents',
            'status',
            'date_started',
            'date_first_started',
        ],
    )
    condition_4 = Condition.objects.create(
        task=task_4,
        action=ConditionAction.START_TASK,
        order=0,
    )
    rule_4 = Rule.objects.create(condition=condition_4)
    Predicate.objects.create(
        rule=rule_4,
        operator=PredicateOperator.COMPLETED_OR_SKIPPED,
        field_type=PredicateType.TASK,
        field=task_1.api_name,
        value=None,
    )

    api_client.token_authenticate(owner)

    # act
    response = api_client.post(
        f'/v2/tasks/{task_3.id}/revert',
        data={'comment': 'text_comment'},
    )

    # assert
    assert response.status_code == 204
    workflow.refresh_from_db()
    assert workflow.status == WorkflowStatus.RUNNING

    task_1.refresh_from_db()
    assert task_1.status == TaskStatus.COMPLETED
    task_2.refresh_from_db()
    assert task_2.status == TaskStatus.SKIPPED
    task_3.refresh_from_db()
    assert task_3.status == TaskStatus.PENDING
    task_4.refresh_from_db()
    assert task_4.status == TaskStatus.ACTIVE
    task_5.refresh_from_db()
    assert task_5.status == TaskStatus.ACTIVE


def test_revert__skip_on_return_branch_and_deep_branch__return_to_task_4(
    api_client,
):

    """
             task_1
             /    \\
        task_2    task_3
   (skip on return) |
             \\    task_4
              \\   /
              task_5       (revert from)
    """

    # arrange
    owner = create_test_owner()
    workflow = create_test_workflow(
        user=owner,
        tasks_count=5,
        active_task_number=5,
    )
    task_1 = workflow.tasks.get(number=1)
    task_2 = workflow.tasks.get(number=2)
    task_3 = workflow.tasks.get(number=3)
    task_4 = workflow.tasks.get(number=4)
    task_5 = workflow.tasks.get(number=5)
    task_2.skip_on_return = True
    task_2.save(update_fields=['skip_on_return'])

    # Task 3 starts after task 1, task 4 starts after task 3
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
        operator=PredicateOperator.COMPLETED_OR_SKIPPED,
        field_type=PredicateType.TASK,
        field=task_1.api_name,
        value=None,
    )

    # Task 5 starts after tasks 2 and 4
    task_5.conditions.all().delete()
    task_5.parents = [task_2.api_name, task_4.api_name]
    task_5.save(update_fields=['parents'])
    condition_5 = Condition.objects.create(
        task=task_5,
        action=ConditionAction.START_TASK,
        order=0,
    )
    rule_5 = Rule.objects.create(condition=condition_5)
    Predicate.objects.create(
        rule=rule_5,
        operator=PredicateOperator.COMPLETED_OR_SKIPPED,
        field_type=PredicateType.TASK,
        field=task_2.api_name,
        value=None,
    )
    Predicate.objects.create(
        rule=rule_5,
        operator=PredicateOperator.COMPLETED_OR_SKIPPED,
        field_type=PredicateType.TASK,
        field=task_4.api_name,
        value=None,
    )
    api_client.token_authenticate(owner)

    # act
    response = api_client.post(
        f'/v2/tasks/{task_5.id}/revert',
        data={'comment': 'text_comment'},
    )

    # assert
    assert response.status_code == 204
    workflow.refresh_from_db()
    assert workflow.status == WorkflowStatus.RUNNING
    task_1.refresh_from_db()
    assert task_1.status == TaskStatus.COMPLETED
    task_2.refresh_from_db()
    assert task_2.status == TaskStatus.SKIPPED
    task_3.refresh_from_db()
    assert task_3.status == TaskStatus.COMPLETED
    task_4.refresh_from_db()
    assert task_4.status == TaskStatus.ACTIVE
    task_5.refresh_from_db()
    assert task_5.status == TaskStatus.PENDING


def test_revert__skipped_task_and_end_workflow_task__not_start_task_3(
    api_client,
    mocker,
):

    """
          task_1                 task_2
   (skip if decision = end)  (end workflow if decision = end)
               \\            /
                   task_3              (revert from)
    """

    # arrange
    owner = create_test_owner()
    workflow = create_test_workflow(
        user=owner,
        tasks_count=3,
        active_task_number=3,
    )
    task_1 = workflow.tasks.get(number=1)
    task_2 = workflow.tasks.get(number=2)
    task_3 = workflow.tasks.get(number=3)
    field = TaskField.objects.create(
        kickoff=workflow.kickoff_instance,
        name='Decision',
        api_name='field-1',
        type=FieldType.STRING,
        workflow=workflow,
        value='end',
        account=owner.account,
    )

    # Tasks 1 and 2 have no parents
    for task in (task_1, task_2):
        task.conditions.all().delete()
        task.parents = []
        task.save(update_fields=['parents'])
    for task, action in (
        (task_1, ConditionAction.SKIP_TASK),
        (task_2, ConditionAction.END_WORKFLOW),
    ):
        condition = Condition.objects.create(
            task=task,
            action=action,
            order=1,
        )
        rule = Rule.objects.create(condition=condition)
        Predicate.objects.create(
            rule=rule,
            operator=PredicateOperator.EQUAL,
            field_type=PredicateType.STRING,
            field=field.api_name,
            value='end',
        )

    # Task 3 starts after tasks 1 and 2
    task_3.conditions.all().delete()
    task_3.parents = [task_1.api_name, task_2.api_name]
    task_3.save(update_fields=['parents'])
    condition_3 = Condition.objects.create(
        task=task_3,
        action=ConditionAction.START_TASK,
        order=0,
    )
    rule_3 = Rule.objects.create(condition=condition_3)
    for parent in (task_1, task_2):
        Predicate.objects.create(
            rule=rule_3,
            operator=PredicateOperator.COMPLETED_OR_SKIPPED,
            field_type=PredicateType.TASK,
            field=parent.api_name,
            value=None,
        )
    task_3_start_events = WorkflowEvent.objects.filter(
        task=task_3,
        type=WorkflowEventType.TASK_START,
    )
    task_3_start_events_count = task_3_start_events.count()
    send_new_task_notification_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'send_new_task_notification.delay',
    )
    api_client.token_authenticate(owner)

    # act
    response = api_client.post(
        f'/v2/tasks/{task_3.id}/revert',
        data={'comment': 'text_comment'},
    )

    # assert
    assert response.status_code == 204
    workflow.refresh_from_db()
    assert workflow.status == WorkflowStatus.DONE
    task_1.refresh_from_db()
    assert task_1.status == TaskStatus.SKIPPED
    task_2.refresh_from_db()
    assert task_2.status == TaskStatus.PENDING
    task_3.refresh_from_db()
    assert task_3.status == TaskStatus.PENDING
    assert task_3_start_events.count() == task_3_start_events_count
    send_new_task_notification_mock.assert_not_called()


def test_revert__other_branch_root_not_started__validation_error(
    api_client,
):

    """
      task_1 (start condition: Approved=yes)   task_2
                       \\                       /
                        task_3 (revert from)

    task_2 is started, but the start condition of task_1
    is not passed and there are no tasks before it: task_1 would
    stay pending and task_3 would never start again
    """

    # arrange
    owner = create_test_owner()
    workflow = create_test_workflow(
        user=owner,
        tasks_count=3,
        active_task_number=3,
    )
    task_1 = workflow.tasks.get(number=1)
    task_2 = workflow.tasks.get(number=2)
    task_3 = workflow.tasks.get(number=3)
    field = TaskField.objects.create(
        kickoff=workflow.kickoff_instance,
        name='Approved',
        api_name='field-1',
        type=FieldType.STRING,
        workflow=workflow,
        value='no',
        account=owner.account,
    )

    # Task 1 starts if "yes" approved
    task_1.conditions.all().delete()
    condition_1 = Condition.objects.create(
        task=task_1,
        action=ConditionAction.START_TASK,
        order=0,
    )
    rule_1 = Rule.objects.create(condition=condition_1)
    Predicate.objects.create(
        rule=rule_1,
        operator=PredicateOperator.EQUAL,
        field_type=PredicateType.STRING,
        field=field.api_name,
        value='yes',
    )

    # Task 2 has no parents
    task_2.conditions.all().delete()
    task_2.parents = []
    task_2.save(update_fields=['parents'])

    # Task 3 starts after tasks 1 and 2
    task_3.conditions.all().delete()
    task_3.parents = [task_1.api_name, task_2.api_name]
    task_3.save(update_fields=['parents'])
    condition_3 = Condition.objects.create(
        task=task_3,
        action=ConditionAction.START_TASK,
        order=0,
    )
    rule_3 = Rule.objects.create(condition=condition_3)
    for parent in (task_1, task_2):
        Predicate.objects.create(
            rule=rule_3,
            operator=PredicateOperator.COMPLETED_OR_SKIPPED,
            field_type=PredicateType.TASK,
            field=parent.api_name,
            value=None,
        )
    api_client.token_authenticate(owner)

    # act
    response = api_client.post(
        f'/v2/tasks/{task_3.id}/revert',
        data={'comment': 'text_comment'},
    )

    # assert
    assert response.status_code == 400
    assert response.data['code'] == ErrorCode.VALIDATION_ERROR
    assert response.data['message'] == messages.MSG_PW_0098(task_1.name)
    task_1.refresh_from_db()
    assert task_1.status == TaskStatus.COMPLETED
    task_2.refresh_from_db()
    assert task_2.status == TaskStatus.COMPLETED
    task_3.refresh_from_db()
    assert task_3.status == TaskStatus.ACTIVE


def test_revert__skip_for_starter_and_skip_on_return__validation_error(
    api_client,
):

    """
        task_1   (skip on return)
          |
        task_2   (skip for starter, the starter is the only performer)
          |
        task_3   (revert from)

    task_2 is skipped instead of started, task_1 is skipped
    on return and there are no tasks before it
    """

    # arrange
    owner = create_test_owner()
    workflow = create_test_workflow(
        user=owner,
        tasks_count=3,
        active_task_number=3,
    )
    task_1 = workflow.tasks.get(number=1)
    task_2 = workflow.tasks.get(number=2)
    task_3 = workflow.tasks.get(number=3)
    task_1.skip_on_return = True
    task_1.save(update_fields=['skip_on_return'])
    task_2.skip_for_starter = True
    task_2.save(update_fields=['skip_for_starter'])
    api_client.token_authenticate(owner)

    # act
    response = api_client.post(
        f'/v2/tasks/{task_3.id}/revert',
        data={'comment': 'text_comment'},
    )

    # assert
    assert response.status_code == 400
    assert response.data['code'] == ErrorCode.VALIDATION_ERROR
    assert response.data['message'] == messages.MSG_PW_0092(task_1.name)
    task_1.refresh_from_db()
    assert task_1.status == TaskStatus.COMPLETED
    task_2.refresh_from_db()
    assert task_2.status == TaskStatus.COMPLETED
    task_3.refresh_from_db()
    assert task_3.status == TaskStatus.ACTIVE


def test_revert__no_performers_and_skip_on_return__validation_error(
    api_client,
):

    """
        task_1   (skip on return)
          |
        task_2   (no performers)
          |
        task_3   (revert from)

    task_2 is skipped instead of started, task_1 is skipped
    on return and there are no tasks before it
    """

    # arrange
    owner = create_test_owner()
    workflow = create_test_workflow(
        user=owner,
        tasks_count=3,
        active_task_number=3,
    )
    task_1 = workflow.tasks.get(number=1)
    task_2 = workflow.tasks.get(number=2)
    task_3 = workflow.tasks.get(number=3)
    task_1.skip_on_return = True
    task_1.save(update_fields=['skip_on_return'])
    task_2.raw_performers.all().delete()
    task_2.taskperformer_set.all().delete()
    api_client.token_authenticate(owner)

    # act
    response = api_client.post(
        f'/v2/tasks/{task_3.id}/revert',
        data={'comment': 'text_comment'},
    )

    # assert
    assert response.status_code == 400
    assert response.data['code'] == ErrorCode.VALIDATION_ERROR
    assert response.data['message'] == messages.MSG_PW_0092(task_1.name)
    task_1.refresh_from_db()
    assert task_1.status == TaskStatus.COMPLETED
    task_2.refresh_from_db()
    assert task_2.status == TaskStatus.COMPLETED
    task_3.refresh_from_db()
    assert task_3.status == TaskStatus.ACTIVE


def test_revert__skipped_task_with_revert_task__return_to_parent(
    api_client,
):

    """
        task_1   (skip on return)
          |
        task_2
          |
        task_3   (skip on return, revert task: task_1)
          |
        task_4   (revert from)

    The return goes back from task_3 to its parent task_2,
    not to its revert task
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
    task_1.skip_on_return = True
    task_1.save(update_fields=['skip_on_return'])
    task_3.skip_on_return = True
    task_3.revert_task = task_1.api_name
    task_3.save(update_fields=['skip_on_return', 'revert_task'])
    api_client.token_authenticate(owner)

    # act
    response = api_client.post(
        f'/v2/tasks/{task_4.id}/revert',
        data={'comment': 'text_comment'},
    )

    # assert
    assert response.status_code == 204
    task_1.refresh_from_db()
    assert task_1.status == TaskStatus.COMPLETED
    task_2.refresh_from_db()
    assert task_2.status == TaskStatus.ACTIVE
    task_3.refresh_from_db()
    assert task_3.status == TaskStatus.PENDING
    task_4.refresh_from_db()
    assert task_4.status == TaskStatus.PENDING


def test_revert__end_workflow_task_skip_on_return__end_workflow(
    api_client,
):

    """
        task_1   (skip on return)
          |
        task_2   (skip on return, end workflow if decision = end)
          |
        task_3   (revert from)

    The end workflow condition of task_2 is executed on return
    """

    # arrange
    owner = create_test_owner()
    workflow = create_test_workflow(
        user=owner,
        tasks_count=3,
        active_task_number=3,
    )
    task_1 = workflow.tasks.get(number=1)
    task_2 = workflow.tasks.get(number=2)
    task_3 = workflow.tasks.get(number=3)
    workflow.tasks.filter(id__in=[task_1.id, task_2.id]).update(
        skip_on_return=True,
    )
    field = TaskField.objects.create(
        kickoff=workflow.kickoff_instance,
        name='Decision',
        api_name='field-1',
        type=FieldType.STRING,
        workflow=workflow,
        value='end',
        account=owner.account,
    )
    condition_2 = Condition.objects.create(
        task=task_2,
        action=ConditionAction.END_WORKFLOW,
        order=1,
    )
    rule_2 = Rule.objects.create(condition=condition_2)
    Predicate.objects.create(
        rule=rule_2,
        operator=PredicateOperator.EQUAL,
        field_type=PredicateType.STRING,
        field=field.api_name,
        value='end',
    )
    api_client.token_authenticate(owner)

    # act
    response = api_client.post(
        f'/v2/tasks/{task_3.id}/revert',
        data={'comment': 'text_comment'},
    )

    # assert
    assert response.status_code == 204
    workflow.refresh_from_db()
    assert workflow.status == WorkflowStatus.DONE
    task_1.refresh_from_db()
    assert task_1.status == TaskStatus.COMPLETED
    task_3.refresh_from_db()
    assert task_3.status == TaskStatus.PENDING


def test_revert__validation_error__rollback_prepared_tasks(api_client):

    """
        task_1   (skip on return)
          |
        task_2   (skip for starter, the starter is the only performer)
          |
        task_3   (revert from)

    The validation prepares task_2 fields and performers to check
    whether it is skipped: the changes are rolled back on error
    """

    # arrange
    owner = create_test_owner()
    workflow = create_test_workflow(
        user=owner,
        tasks_count=3,
        active_task_number=3,
    )
    task_1 = workflow.tasks.get(number=1)
    task_2 = workflow.tasks.get(number=2)
    task_3 = workflow.tasks.get(number=3)
    task_1.skip_on_return = True
    task_1.save(update_fields=['skip_on_return'])
    task_2.skip_for_starter = True
    task_2.name = 'Changed name'
    task_2.save(update_fields=['skip_for_starter', 'name'])
    task_2.taskperformer_set.all().delete()
    api_client.token_authenticate(owner)

    # act
    response = api_client.post(
        f'/v2/tasks/{task_3.id}/revert',
        data={'comment': 'text_comment'},
    )

    # assert
    assert response.status_code == 400
    assert response.data['message'] == messages.MSG_PW_0092(task_1.name)
    task_2.refresh_from_db()
    assert task_2.name == 'Changed name'
    assert not TaskPerformer.objects.filter(task=task_2).exists()


def test_complete__next_task_skip_on_return__start_next_task(api_client):

    # arrange
    owner = create_test_owner()
    workflow = create_test_workflow(user=owner, tasks_count=2)
    task_1 = workflow.tasks.get(number=1)
    task_2 = workflow.tasks.get(number=2)
    task_2.skip_on_return = True
    task_2.save(update_fields=['skip_on_return'])
    api_client.token_authenticate(owner)

    # act
    response = api_client.post(f'/v2/tasks/{task_1.id}/complete')

    # assert
    assert response.status_code == 200
    task_2.refresh_from_db()
    assert task_2.status == TaskStatus.ACTIVE


@pytest.mark.django_db(transaction=True)
def test_revert__failed__nothing_sent_and_saved(mocker, api_client):

    """
        task_1   (completed, skip on return)
          |
        task_2   (active, revert from)

    The return is run and rolled back: the calls deferred until
    the commit are dropped with the changes
    """

    # arrange
    owner = create_test_owner()
    workflow = create_test_workflow(
        user=owner,
        tasks_count=2,
        active_task_number=2,
    )
    create_task_returned_webhook(user=owner)
    task_1 = workflow.tasks.get(number=1)
    task_2 = workflow.tasks.get(number=2)
    task_1.skip_on_return = True
    task_1.save(update_fields=['skip_on_return'])
    api_client.token_authenticate(owner)
    apply_async_mock = mocker.patch(
        'src.generics.on_commit.CeleryTask.apply_async',
        autospec=True,
    )
    mocker.patch(
        'src.analysis.services.AnalyticService._skip',
        return_value=False,
    )
    analytics_track_mock = mocker.patch(
        'src.analysis.services.analytics.track',
    )

    # act
    response = api_client.post(
        f'/v2/tasks/{task_2.id}/revert',
        data={'comment': 'text_comment'},
    )

    # assert
    assert response.status_code == 400
    assert response.data['message'] == messages.MSG_PW_0092(task_1.name)
    apply_async_mock.assert_not_called()
    analytics_track_mock.assert_not_called()
    assert not WorkflowEvent.objects.filter(workflow=workflow).exists()
    workflow.refresh_from_db()
    assert workflow.status == WorkflowStatus.RUNNING
    task_1.refresh_from_db()
    assert task_1.status == TaskStatus.COMPLETED
    task_2.refresh_from_db()
    assert task_2.status == TaskStatus.ACTIVE


@pytest.mark.django_db(transaction=True)
def test_revert__succeeded__sent_after_commit(mocker, api_client):

    """
        task_1   (completed)
          |
        task_2   (active, revert from)

    Notifications, webhooks and analytics are sent
    when the changes are already committed
    """

    # arrange
    owner = create_test_owner()
    workflow = create_test_workflow(
        user=owner,
        tasks_count=2,
        active_task_number=2,
    )
    create_task_returned_webhook(user=owner)
    task_1 = workflow.tasks.get(number=1)
    task_2 = workflow.tasks.get(number=2)
    api_client.token_authenticate(owner)
    sent = []
    sent_in_transaction = []

    def save_call(name):
        sent.append(name)
        if connection.in_atomic_block:
            sent_in_transaction.append(name)

    mocker.patch(
        'src.generics.on_commit.CeleryTask.apply_async',
        autospec=True,
        side_effect=lambda task, *args, **kwargs: save_call(
            task.name.split('.')[-1],
        ),
    )
    mocker.patch(
        'src.analysis.services.AnalyticService._skip',
        return_value=False,
    )
    mocker.patch(
        'src.analysis.services.analytics.track',
        side_effect=lambda **kwargs: save_call('analytics'),
    )

    # act
    response = api_client.post(
        f'/v2/tasks/{task_2.id}/revert',
        data={'comment': 'text_comment'},
    )

    # assert
    assert response.status_code == 204
    assert sent_in_transaction == []
    assert sent[:2] == ['send_event_created', 'analytics']
    assert sent.index('send_task_deleted_notification') < sent.index(
        'send_new_task_websocket',
    )
    assert sent[-1] == 'send_task_returned_webhook'
    assert WorkflowEvent.objects.filter(
        workflow=workflow,
        type=WorkflowEventType.TASK_REVERT,
    ).count() == 1
    task_1.refresh_from_db()
    assert task_1.status == TaskStatus.ACTIVE
    task_2.refresh_from_db()
    assert task_2.status == TaskStatus.PENDING
