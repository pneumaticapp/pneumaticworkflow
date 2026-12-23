from datetime import datetime, timedelta, timezone as datetime_timezone

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from pytest_mock import MockerFixture

from src.accounts.enums import (
    AbsenceStatus,
    UserGroupType,
    UserStatus,
    UserType,
)
from src.accounts.models import UserVacation
from src.authentication.enums import AuthTokenType
from src.processes.enums import (
    ConditionAction,
    DirectlyStatus,
    PerformerType,
    TaskStatus,
    WorkflowEventType,
    WorkflowStatus,
    TemplateType,
    FieldType,
)
from src.processes.models.workflows.conditions import Condition
from src.processes.models.workflows.event import WorkflowEvent
from src.processes.models.workflows.task import Delay, TaskPerformer
from src.processes.models.workflows.workflow import Workflow
from src.processes.models.workflows.fields import TaskField
from src.processes.queries import GetActiveDescendantQuery
from src.processes.services import exceptions
from src.processes.services.tasks.field import TaskFieldService
from src.processes.services.tasks.task import TaskService
from src.processes.services.workflow_action import WorkflowActionService
from src.processes.tests.fixtures import (
    create_test_account,
    create_test_group,
    create_test_guest,
    create_test_admin,
    create_test_not_admin,
    create_test_owner,
    create_test_workflow,
    create_wf_completed_webhook,
    create_wf_created_webhook,
    create_task_completed_webhook,
    create_task_returned_webhook,
    create_test_template,
)
from src.processes.messages import workflow as messages

pytestmark = pytest.mark.django_db

# TODO Test coverage incomplete, more cases need to be tested


def test___init____user_is_none__raise_exception():

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)

    # act / assert
    with pytest.raises(Exception) as exc_info:
        WorkflowActionService(
            user=None,
            workflow=workflow,
        )
    assert exc_info.value.args[0] == (
        'Specify user before initialization WorkflowActionService'
    )


def test___init____valid_user__set_attrs():

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    is_superuser = False
    auth_type = AuthTokenType.USER

    # act
    service = WorkflowActionService(
        user=owner,
        workflow=workflow,
        is_superuser=is_superuser,
        auth_type=auth_type,
    )

    # assert
    assert service.workflow == workflow
    assert service.user == owner
    assert service.account == account
    assert service.is_superuser == is_superuser
    assert service.auth_type == auth_type
    assert service.sync is False


def test_check_delay_workflow__running_no_active_has_delayed__set_delayed():

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner, active_task_number=0)
    task = workflow.tasks.get(number=1)
    task.status = TaskStatus.DELAYED
    task.save(update_fields=['status'])
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    service.check_delay_workflow()

    # assert
    workflow.refresh_from_db()
    assert workflow.status == WorkflowStatus.DELAYED


def test_check_delay_workflow__not_running__skip():

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner, status=WorkflowStatus.DONE)
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    service.check_delay_workflow()

    # assert
    workflow.refresh_from_db()
    assert workflow.status == WorkflowStatus.DONE


def test_check_delay_workflow__running_has_active_tasks__skip():

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    service.check_delay_workflow()

    # assert
    workflow.refresh_from_db()
    assert workflow.status == WorkflowStatus.RUNNING


def test_check_delay_workflow__running_no_delayed_tasks__skip():

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner, active_task_number=0)
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    service.check_delay_workflow()

    # assert
    workflow.refresh_from_db()
    assert workflow.status == WorkflowStatus.RUNNING


def test_force_delay_workflow__one_task_recipients__ok(mocker):

    """One active task with recipients"""

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    user_2 = create_test_admin(account=account)
    workflow = create_test_workflow(user=owner, tasks_count=1)
    task = workflow.tasks.get(number=1)
    now = timezone.now()
    date = now + timedelta(hours=2)
    duration = date - now
    delay = Delay.objects.create(
        task=task,
        workflow=workflow,
        duration=duration,
    )
    recipients = [(owner.id, owner.email), (user_2.id, user_2.email)]
    mocker.patch(
        'src.processes.services.workflow_action.timezone.now',
        return_value=now,
    )
    create_delay_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._create_delay_task',
        return_value=delay,
    )
    get_incompleted_recipients_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._get_incompleted_recipients',
        return_value=recipients,
    )
    send_delayed_notification_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'send_delayed_workflow_notification.delay',
    )
    send_deleted_notification_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'send_task_deleted_notification.delay',
    )
    force_delay_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.force_delay_workflow_event',
    )
    workflow_snooze_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.workflow_snooze',
    )
    workflow_delayed_mock = mocker.patch(
        'src.processes.services.workflow_action.AnalyticService'
        '.workflow_delayed',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    service.force_delay_workflow(date=date)

    # assert
    workflow.refresh_from_db()
    assert workflow.status == WorkflowStatus.DELAYED
    create_delay_task_mock.assert_called_once_with(
        task=task,
        duration=duration,
        start_date=now,
    )
    get_incompleted_recipients_mock.assert_called_once_with(
        task=task,
        user_type=UserType.USER,
    )
    assert send_delayed_notification_mock.call_count == 2
    send_delayed_notification_mock.assert_has_calls(
        [
            mocker.call(
                logging=account.log_api_requests,
                logo_lg=account.logo_lg,
                author_id=owner.id,
                user_id=owner.id,
                user_email=owner.email,
                account_id=account.id,
                task_id=task.id,
            ),
            mocker.call(
                logging=account.log_api_requests,
                logo_lg=account.logo_lg,
                author_id=owner.id,
                user_id=user_2.id,
                user_email=user_2.email,
                account_id=account.id,
                task_id=task.id,
            ),
        ],
        any_order=True,
    )
    send_deleted_notification_mock.assert_called_once_with(
        account_id=account.id,
        task_id=task.id,
        recipients=recipients,
    )
    force_delay_event_mock.assert_called_once_with(
        workflow=workflow,
        user=owner,
        delay=delay,
    )
    workflow_snooze_mock.assert_called_once_with(
        user=owner,
        auth_type=AuthTokenType.USER,
        workflow=workflow,
        snooze_until=date,
    )
    workflow_delayed_mock.assert_called_once_with(
        user=owner,
        workflow=workflow,
        is_superuser=False,
        auth_type=AuthTokenType.USER,
        duration=duration,
    )


def test_force_delay_workflow__users_only_recipients__ok(mocker):

    """Recipients requested for users only"""

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner, tasks_count=1)
    task = workflow.tasks.get(number=1)
    now = timezone.now()
    date = now + timedelta(hours=2)
    duration = date - now
    delay = Delay.objects.create(
        task=task,
        workflow=workflow,
        duration=duration,
    )
    mocker.patch(
        'src.processes.services.workflow_action.timezone.now',
        return_value=now,
    )
    create_delay_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._create_delay_task',
        return_value=delay,
    )
    get_incompleted_recipients_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._get_incompleted_recipients',
        return_value=[],
    )
    send_delayed_notification_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'send_delayed_workflow_notification.delay',
    )
    send_deleted_notification_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'send_task_deleted_notification.delay',
    )
    force_delay_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.force_delay_workflow_event',
    )
    workflow_snooze_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.workflow_snooze',
    )
    workflow_delayed_mock = mocker.patch(
        'src.processes.services.workflow_action.AnalyticService'
        '.workflow_delayed',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    service.force_delay_workflow(date=date)

    # assert
    get_incompleted_recipients_mock.assert_called_once_with(
        task=task,
        user_type=UserType.USER,
    )
    create_delay_task_mock.assert_called_once_with(
        task=task,
        duration=duration,
        start_date=now,
    )
    send_delayed_notification_mock.assert_not_called()
    send_deleted_notification_mock.assert_called_once_with(
        account_id=account.id,
        task_id=task.id,
        recipients=[],
    )
    force_delay_event_mock.assert_called_once_with(
        workflow=workflow,
        user=owner,
        delay=delay,
    )
    workflow_snooze_mock.assert_called_once_with(
        user=owner,
        auth_type=AuthTokenType.USER,
        workflow=workflow,
        snooze_until=date,
    )
    workflow_delayed_mock.assert_called_once_with(
        user=owner,
        workflow=workflow,
        is_superuser=False,
        auth_type=AuthTokenType.USER,
        duration=duration,
    )


def test_force_delay_workflow__no_recipients__skip_delayed_notification(
    mocker,
):

    """No recipients"""

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner, tasks_count=1)
    task = workflow.tasks.get(number=1)
    now = timezone.now()
    date = now + timedelta(hours=2)
    duration = date - now
    delay = Delay.objects.create(
        task=task,
        workflow=workflow,
        duration=duration,
    )
    mocker.patch(
        'src.processes.services.workflow_action.timezone.now',
        return_value=now,
    )
    create_delay_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._create_delay_task',
        return_value=delay,
    )
    get_incompleted_recipients_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._get_incompleted_recipients',
        return_value=[],
    )
    send_delayed_notification_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'send_delayed_workflow_notification.delay',
    )
    send_deleted_notification_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'send_task_deleted_notification.delay',
    )
    force_delay_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.force_delay_workflow_event',
    )
    workflow_snooze_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.workflow_snooze',
    )
    workflow_delayed_mock = mocker.patch(
        'src.processes.services.workflow_action.AnalyticService'
        '.workflow_delayed',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    service.force_delay_workflow(date=date)

    # assert
    create_delay_task_mock.assert_called_once_with(
        task=task,
        duration=duration,
        start_date=now,
    )
    get_incompleted_recipients_mock.assert_called_once_with(
        task=task,
        user_type=UserType.USER,
    )
    send_delayed_notification_mock.assert_not_called()
    send_deleted_notification_mock.assert_called_once_with(
        account_id=account.id,
        task_id=task.id,
        recipients=[],
    )
    force_delay_event_mock.assert_called_once_with(
        workflow=workflow,
        user=owner,
        delay=delay,
    )
    workflow_snooze_mock.assert_called_once_with(
        user=owner,
        auth_type=AuthTokenType.USER,
        workflow=workflow,
        snooze_until=date,
    )
    workflow_delayed_mock.assert_called_once_with(
        user=owner,
        workflow=workflow,
        is_superuser=False,
        auth_type=AuthTokenType.USER,
        duration=duration,
    )


def test_force_delay_workflow__several_active_tasks__ok(mocker):

    """Several active tasks"""

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner, tasks_count=2)
    task_1 = workflow.tasks.get(number=1)
    task_2 = workflow.tasks.get(number=2)
    task_2.status = TaskStatus.ACTIVE
    task_2.save(update_fields=['status'])
    now = timezone.now()
    date = now + timedelta(hours=2)
    duration = date - now
    delay_1 = Delay.objects.create(
        task=task_1,
        workflow=workflow,
        duration=duration,
    )
    delay_2 = Delay.objects.create(
        task=task_2,
        workflow=workflow,
        duration=duration,
    )
    recipients = [(owner.id, owner.email)]
    mocker.patch(
        'src.processes.services.workflow_action.timezone.now',
        return_value=now,
    )
    create_delay_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._create_delay_task',
        side_effect=[delay_1, delay_2],
    )
    get_incompleted_recipients_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._get_incompleted_recipients',
        return_value=recipients,
    )
    send_delayed_notification_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'send_delayed_workflow_notification.delay',
    )
    send_deleted_notification_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'send_task_deleted_notification.delay',
    )
    force_delay_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.force_delay_workflow_event',
    )
    workflow_snooze_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.workflow_snooze',
    )
    workflow_delayed_mock = mocker.patch(
        'src.processes.services.workflow_action.AnalyticService'
        '.workflow_delayed',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    service.force_delay_workflow(date=date)

    # assert
    assert create_delay_task_mock.call_count == 2
    create_delay_task_mock.assert_has_calls(
        [
            mocker.call(task=task_1, duration=duration, start_date=now),
            mocker.call(task=task_2, duration=duration, start_date=now),
        ],
        any_order=True,
    )
    assert get_incompleted_recipients_mock.call_count == 2
    get_incompleted_recipients_mock.assert_has_calls(
        [
            mocker.call(task=task_1, user_type=UserType.USER),
            mocker.call(task=task_2, user_type=UserType.USER),
        ],
        any_order=True,
    )
    assert send_delayed_notification_mock.call_count == 2
    send_delayed_notification_mock.assert_has_calls(
        [
            mocker.call(
                logging=account.log_api_requests,
                logo_lg=account.logo_lg,
                author_id=owner.id,
                user_id=owner.id,
                user_email=owner.email,
                account_id=account.id,
                task_id=task_1.id,
            ),
            mocker.call(
                logging=account.log_api_requests,
                logo_lg=account.logo_lg,
                author_id=owner.id,
                user_id=owner.id,
                user_email=owner.email,
                account_id=account.id,
                task_id=task_2.id,
            ),
        ],
        any_order=True,
    )
    assert send_deleted_notification_mock.call_count == 2
    send_deleted_notification_mock.assert_has_calls(
        [
            mocker.call(
                account_id=account.id,
                task_id=task_1.id,
                recipients=recipients,
            ),
            mocker.call(
                account_id=account.id,
                task_id=task_2.id,
                recipients=recipients,
            ),
        ],
        any_order=True,
    )
    force_delay_event_mock.assert_called_once_with(
        workflow=workflow,
        user=owner,
        delay=delay_2,
    )
    workflow_snooze_mock.assert_called_once_with(
        user=owner,
        auth_type=AuthTokenType.USER,
        workflow=workflow,
        snooze_until=date,
    )
    workflow_delayed_mock.assert_called_once_with(
        user=owner,
        workflow=workflow,
        is_superuser=False,
        auth_type=AuthTokenType.USER,
        duration=duration,
    )


def test_force_delay_workflow__no_active_tasks__event_without_delay(mocker):

    """No active tasks"""

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(
        user=owner,
        tasks_count=1,
        active_task_number=0,
    )
    now = timezone.now()
    date = now + timedelta(hours=2)
    duration = date - now
    mocker.patch(
        'src.processes.services.workflow_action.timezone.now',
        return_value=now,
    )
    create_delay_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._create_delay_task',
    )
    get_incompleted_recipients_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._get_incompleted_recipients',
    )
    send_delayed_notification_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'send_delayed_workflow_notification.delay',
    )
    send_deleted_notification_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'send_task_deleted_notification.delay',
    )
    force_delay_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.force_delay_workflow_event',
    )
    workflow_snooze_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.workflow_snooze',
    )
    workflow_delayed_mock = mocker.patch(
        'src.processes.services.workflow_action.AnalyticService'
        '.workflow_delayed',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    service.force_delay_workflow(date=date)

    # assert
    workflow.refresh_from_db()
    assert workflow.status == WorkflowStatus.DELAYED
    create_delay_task_mock.assert_not_called()
    get_incompleted_recipients_mock.assert_not_called()
    send_delayed_notification_mock.assert_not_called()
    send_deleted_notification_mock.assert_not_called()
    force_delay_event_mock.assert_called_once_with(
        workflow=workflow,
        user=owner,
        delay=None,
    )
    workflow_snooze_mock.assert_called_once_with(
        user=owner,
        auth_type=AuthTokenType.USER,
        workflow=workflow,
        snooze_until=date,
    )
    workflow_delayed_mock.assert_called_once_with(
        user=owner,
        workflow=workflow,
        is_superuser=False,
        auth_type=AuthTokenType.USER,
        duration=duration,
    )


def test_force_delay_workflow__audit_analytics_args__ok(mocker):

    """Audit and analytics arguments"""

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner, tasks_count=1)
    task = workflow.tasks.get(number=1)
    now = timezone.now()
    date = now + timedelta(hours=3)
    duration = date - now
    delay = Delay.objects.create(
        task=task,
        workflow=workflow,
        duration=duration,
    )
    mocker.patch(
        'src.processes.services.workflow_action.timezone.now',
        return_value=now,
    )
    create_delay_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._create_delay_task',
        return_value=delay,
    )
    get_incompleted_recipients_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._get_incompleted_recipients',
        return_value=[],
    )
    send_delayed_notification_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'send_delayed_workflow_notification.delay',
    )
    send_deleted_notification_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'send_task_deleted_notification.delay',
    )
    force_delay_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.force_delay_workflow_event',
    )
    workflow_snooze_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.workflow_snooze',
    )
    workflow_delayed_mock = mocker.patch(
        'src.processes.services.workflow_action.AnalyticService'
        '.workflow_delayed',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    service.force_delay_workflow(date=date)

    # assert
    create_delay_task_mock.assert_called_once_with(
        task=task,
        duration=duration,
        start_date=now,
    )
    get_incompleted_recipients_mock.assert_called_once_with(
        task=task,
        user_type=UserType.USER,
    )
    send_delayed_notification_mock.assert_not_called()
    send_deleted_notification_mock.assert_called_once_with(
        account_id=account.id,
        task_id=task.id,
        recipients=[],
    )
    force_delay_event_mock.assert_called_once_with(
        workflow=workflow,
        user=owner,
        delay=delay,
    )
    workflow_snooze_mock.assert_called_once_with(
        user=owner,
        auth_type=AuthTokenType.USER,
        workflow=workflow,
        snooze_until=date,
    )
    workflow_delayed_mock.assert_called_once_with(
        user=owner,
        workflow=workflow,
        is_superuser=False,
        auth_type=AuthTokenType.USER,
        duration=duration,
    )


def test_force_delay_workflow__superuser_api_auth__ok(mocker):

    """Superuser and auth type passed"""

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner, tasks_count=1)
    task = workflow.tasks.get(number=1)
    now = timezone.now()
    date = now + timedelta(hours=2)
    duration = date - now
    delay = Delay.objects.create(
        task=task,
        workflow=workflow,
        duration=duration,
    )
    mocker.patch(
        'src.processes.services.workflow_action.timezone.now',
        return_value=now,
    )
    create_delay_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._create_delay_task',
        return_value=delay,
    )
    get_incompleted_recipients_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._get_incompleted_recipients',
        return_value=[],
    )
    send_delayed_notification_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'send_delayed_workflow_notification.delay',
    )
    send_deleted_notification_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'send_task_deleted_notification.delay',
    )
    force_delay_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.force_delay_workflow_event',
    )
    workflow_snooze_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.workflow_snooze',
    )
    workflow_delayed_mock = mocker.patch(
        'src.processes.services.workflow_action.AnalyticService'
        '.workflow_delayed',
    )
    service = WorkflowActionService(
        user=owner,
        workflow=workflow,
        is_superuser=True,
        auth_type=AuthTokenType.API,
    )

    # act
    service.force_delay_workflow(date=date)

    # assert
    create_delay_task_mock.assert_called_once_with(
        task=task,
        duration=duration,
        start_date=now,
    )
    get_incompleted_recipients_mock.assert_called_once_with(
        task=task,
        user_type=UserType.USER,
    )
    send_delayed_notification_mock.assert_not_called()
    send_deleted_notification_mock.assert_called_once_with(
        account_id=account.id,
        task_id=task.id,
        recipients=[],
    )
    force_delay_event_mock.assert_called_once_with(
        workflow=workflow,
        user=owner,
        delay=delay,
    )
    workflow_snooze_mock.assert_called_once_with(
        user=owner,
        auth_type=AuthTokenType.API,
        workflow=workflow,
        snooze_until=date,
    )
    workflow_delayed_mock.assert_called_once_with(
        user=owner,
        workflow=workflow,
        is_superuser=True,
        auth_type=AuthTokenType.API,
        duration=duration,
    )


def test_terminate_workflow__has_active_tasks__send_removed_notification(
    mocker,
):

    """ Active task performers are notified that the task is removed """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    send_removed_mock = mocker.patch(
        'src.processes.services.workflow_action'
        '.send_task_deleted_notification.delay',
    )
    deactivate_task_guest_cache_mock = mocker.patch(
        'src.processes.services.workflow_action.GuestJWTAuthService'
        '.deactivate_task_guest_cache',
    )
    workflows_terminated_mock = mocker.patch(
        'src.processes.services.workflow_action.AnalyticService'
        '.workflows_terminated',
    )
    workflow_terminated_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.workflow_terminated',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)
    task = workflow.tasks.filter(status=TaskStatus.ACTIVE).first()
    task_1, task_2, task_3 = workflow.tasks.order_by('number')

    # act
    service.terminate_workflow()

    # assert
    send_removed_mock.assert_called_once_with(
        task_id=task.id,
        task_data=task.get_data_for_list(),
        recipients=mocker.ANY,
        account_id=task.account_id,
    )
    assert deactivate_task_guest_cache_mock.call_count == 3
    deactivate_task_guest_cache_mock.assert_has_calls(
        [
            mocker.call(task_id=task_1.id),
            mocker.call(task_id=task_2.id),
            mocker.call(task_id=task_3.id),
        ],
        any_order=True,
    )
    workflows_terminated_mock.assert_called_once_with(
        user=owner,
        workflow=workflow,
        is_superuser=False,
        auth_type=AuthTokenType.USER,
    )
    assert not Workflow.objects.filter(id=workflow.id).exists()
    workflow_terminated_mock.assert_called_once_with(
        user=owner,
        auth_type=AuthTokenType.USER,
        workflow=workflow,
    )


def test_terminate_workflow__no_active_tasks__ok(mocker):

    """ No active tasks: workflow deleted without removed notification """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    workflow.tasks.update(status=TaskStatus.PENDING)
    send_removed_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'send_task_deleted_notification.delay',
    )
    deactivate_mock = mocker.patch(
        'src.processes.services.workflow_action.GuestJWTAuthService'
        '.deactivate_task_guest_cache',
    )
    analytics_mock = mocker.patch(
        'src.processes.services.workflow_action.AnalyticService'
        '.workflows_terminated',
    )
    workflow_terminated_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.workflow_terminated',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)
    wf_id = workflow.id
    tasks_count = workflow.tasks.count()

    # act
    service.terminate_workflow()

    # assert
    assert send_removed_mock.call_count == 0
    assert deactivate_mock.call_count == tasks_count
    analytics_mock.assert_called_once_with(
        user=owner,
        workflow=workflow,
        is_superuser=False,
        auth_type=AuthTokenType.USER,
    )
    assert not Workflow.objects.filter(id=wf_id).exists()
    workflow_terminated_mock.assert_called_once_with(
        user=owner,
        auth_type=AuthTokenType.USER,
        workflow=workflow,
    )


def test_terminate_workflow__api_key_auth__emit_api_auth_type(mocker):

    """ API auth type is passed to analytics and audit events """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(
        user=owner,
        tasks_count=1,
    )
    task = workflow.tasks.get(number=1)
    task_data = task.get_data_for_list()
    send_task_deleted_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'send_task_deleted_notification.delay',
    )
    deactivate_task_guest_cache_mock = mocker.patch(
        'src.processes.services.workflow_action.GuestJWTAuthService'
        '.deactivate_task_guest_cache',
    )
    workflows_terminated_mock = mocker.patch(
        'src.processes.services.workflow_action.AnalyticService'
        '.workflows_terminated',
    )
    workflow_terminated_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.workflow_terminated',
    )
    service = WorkflowActionService(
        user=owner,
        workflow=workflow,
        auth_type=AuthTokenType.API,
    )

    # act
    service.terminate_workflow()

    # assert
    assert not Workflow.objects.filter(id=workflow.id).exists()
    send_task_deleted_mock.assert_called_once_with(
        task_id=task.id,
        task_data=task_data,
        recipients=[(owner.id, owner.email)],
        account_id=account.id,
    )
    deactivate_task_guest_cache_mock.assert_called_once_with(
        task_id=task.id,
    )
    workflows_terminated_mock.assert_called_once_with(
        user=owner,
        workflow=workflow,
        is_superuser=False,
        auth_type=AuthTokenType.API,
    )
    workflow_terminated_mock.assert_called_once_with(
        user=owner,
        auth_type=AuthTokenType.API,
        workflow=workflow,
    )


def test__complete_workflow__ok(mocker):

    """ Workflow set done, active task performers notified of removal """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner, tasks_count=1)
    task = workflow.tasks.get(number=1)
    current_date = timezone.now()
    mocker.patch(
        'src.processes.services.workflow_action.timezone.now',
        return_value=current_date,
    )
    deactivate_task_guest_cache_mock = mocker.patch(
        'src.processes.services.workflow_action.GuestJWTAuthService'
        '.deactivate_task_guest_cache',
    )
    send_workflow_completed_webhook_mock = mocker.patch(
        'src.processes.services.workflow_action'
        '.send_workflow_completed_webhook.delay',
    )
    recipients = [(owner.id, owner.email)]
    get_incompleted_recipients_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._get_incompleted_recipients',
        return_value=recipients,
    )
    send_removed_mock = mocker.patch(
        'src.processes.services.workflow_action'
        '.send_task_deleted_notification.delay',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    service._complete_workflow()

    # assert
    task.refresh_from_db()
    assert task.is_active
    workflow.refresh_from_db()
    assert workflow.status == WorkflowStatus.DONE
    assert workflow.date_completed == current_date
    deactivate_task_guest_cache_mock.assert_called_once_with(task_id=task.id)
    get_incompleted_recipients_mock.assert_called_once_with(
        task=task,
        user_type=UserType.USER,
    )
    send_removed_mock.assert_called_once_with(
        task_id=task.id,
        recipients=recipients,
        account_id=account.id,
    )
    send_workflow_completed_webhook_mock.assert_not_called()


def test__complete_workflow__no_active_tasks__not_send_removed(mocker):

    """ No active tasks: removed notification is not sent """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner, tasks_count=1)
    workflow.tasks.update(status=TaskStatus.COMPLETED)
    task = workflow.tasks.get(number=1)
    deactivate_task_guest_cache_mock = mocker.patch(
        'src.processes.services.workflow_action.GuestJWTAuthService'
        '.deactivate_task_guest_cache',
    )
    send_workflow_completed_webhook_mock = mocker.patch(
        'src.processes.services.workflow_action'
        '.send_workflow_completed_webhook.delay',
    )
    send_removed_mock = mocker.patch(
        'src.processes.services.workflow_action'
        '.send_task_deleted_notification.delay',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    service._complete_workflow()

    # assert
    send_removed_mock.assert_not_called()
    deactivate_task_guest_cache_mock.assert_called_once_with(task_id=task.id)
    send_workflow_completed_webhook_mock.assert_not_called()


def test__complete_workflow__has_delayed_tasks__end_delay(mocker):

    """ Delayed tasks: delay ended and task set active """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner, tasks_count=1)
    task = workflow.tasks.get(number=1)
    task.status = TaskStatus.DELAYED
    task.save()
    end_delay_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._end_delay_task',
    )
    deactivate_task_guest_cache_mock = mocker.patch(
        'src.processes.services.workflow_action.GuestJWTAuthService'
        '.deactivate_task_guest_cache',
    )
    send_workflow_completed_webhook_mock = mocker.patch(
        'src.processes.services.workflow_action'
        '.send_workflow_completed_webhook.delay',
    )
    send_task_deleted_notification_mock = mocker.patch(
        'src.processes.services.workflow_action'
        '.send_task_deleted_notification.delay',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    service._complete_workflow()

    # assert
    end_delay_task_mock.assert_called_once_with(task)
    task.refresh_from_db()
    assert task.is_active
    deactivate_task_guest_cache_mock.assert_called_once_with(task_id=task.id)
    send_workflow_completed_webhook_mock.assert_not_called()
    send_task_deleted_notification_mock.assert_called_once_with(
        task_id=task.id,
        recipients=[(owner.id, owner.email)],
        account_id=account.id,
    )


def test__complete_workflow__is_urgent__clear_urgent_flag(mocker):

    """ Urgent flag is cleared on the workflow and its tasks """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner, tasks_count=1, is_urgent=True)
    task = workflow.tasks.get(number=1)
    task.is_urgent = True
    task.save()
    deactivate_task_guest_cache_mock = mocker.patch(
        'src.processes.services.workflow_action.GuestJWTAuthService'
        '.deactivate_task_guest_cache',
    )
    send_workflow_completed_webhook_mock = mocker.patch(
        'src.processes.services.workflow_action'
        '.send_workflow_completed_webhook.delay',
    )
    send_task_deleted_notification_mock = mocker.patch(
        'src.processes.services.workflow_action'
        '.send_task_deleted_notification.delay',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    service._complete_workflow()

    # assert
    workflow.refresh_from_db()
    assert workflow.is_urgent is False
    task.refresh_from_db()
    assert task.is_urgent is False
    deactivate_task_guest_cache_mock.assert_called_once_with(task_id=task.id)
    send_workflow_completed_webhook_mock.assert_not_called()
    send_task_deleted_notification_mock.assert_called_once_with(
        task_id=task.id,
        recipients=[(owner.id, owner.email)],
        account_id=account.id,
    )


def test__complete_workflow__webhook_exists__send_webhook(mocker):

    """ Workflow completed webhook is sent """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    create_wf_completed_webhook(owner)
    task_1, task_2, task_3 = workflow.tasks.order_by('number')
    deactivate_task_guest_cache_mock = mocker.patch(
        'src.processes.services.workflow_action.GuestJWTAuthService'
        '.deactivate_task_guest_cache',
    )
    wf_completed_mock = mocker.patch(
        'src.processes.services.workflow_action'
        '.send_workflow_completed_webhook.delay',
    )
    send_task_deleted_notification_mock = mocker.patch(
        'src.processes.services.workflow_action'
        '.send_task_deleted_notification.delay',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    service._complete_workflow()

    # assert
    wf_completed_mock.assert_called_once_with(
        user_id=owner.id,
        account_id=account.id,
        payload=workflow.webhook_payload(),
    )
    assert deactivate_task_guest_cache_mock.call_count == 3
    deactivate_task_guest_cache_mock.assert_has_calls(
        [
            mocker.call(task_id=task_1.id),
            mocker.call(task_id=task_2.id),
            mocker.call(task_id=task_3.id),
        ],
        any_order=True,
    )
    send_task_deleted_notification_mock.assert_called_once_with(
        task_id=task_1.id,
        recipients=[(owner.id, owner.email)],
        account_id=account.id,
    )


def test_start_delay_task__set_delayed_save_fire_event(mocker):

    """ Task set delayed and delay event created """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=1)
    delay = Delay.objects.create(
        task=task,
        workflow=workflow,
        duration=timedelta(hours=1),
        start_date=timezone.now(),
    )
    event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.task_delay_event',
    )
    task_delay_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.task_delay',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    service._start_delay_task(task=task, delay=delay)

    # assert
    task.refresh_from_db()
    assert task.status == TaskStatus.DELAYED
    delay.refresh_from_db()
    assert delay.start_date is not None
    event_mock.assert_called_once_with(
        user=owner,
        task=task,
        delay=delay,
    )
    task_delay_mock.assert_called_once_with(task=task)


def test__create_delay_task__no_active_delay__create_delay():

    """Create delay for task without delay"""

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=1)
    duration = timedelta(hours=2)
    start_date = timezone.now()
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    result = service._create_delay_task(
        task=task,
        duration=duration,
        start_date=start_date,
    )

    # assert
    delays = Delay.objects.filter(task=task)
    assert delays.count() == 1
    assert result == delays.get()
    assert result.workflow_id == workflow.id
    assert result.duration == duration
    assert result.start_date == start_date
    assert result.directly_status == DirectlyStatus.CREATED


def test__create_delay_task__active_delay__update_delay():

    """Update existing active delay"""

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=1)
    delay = Delay.objects.create(
        task=task,
        workflow=workflow,
        duration=timedelta(hours=1),
        start_date=timezone.now() - timedelta(hours=1),
        directly_status=DirectlyStatus.NO_STATUS,
    )
    duration = timedelta(hours=2)
    start_date = timezone.now()
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    result = service._create_delay_task(
        task=task,
        duration=duration,
        start_date=start_date,
    )

    # assert
    assert Delay.objects.filter(task=task).count() == 1
    assert result == delay
    delay.refresh_from_db()
    assert delay.duration == duration
    assert delay.start_date == start_date
    assert delay.directly_status == DirectlyStatus.CREATED


def test__create_delay_task__active_task__status_delayed():

    """Set task status delayed"""

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=1)
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    service._create_delay_task(
        task=task,
        duration=timedelta(hours=2),
        start_date=timezone.now(),
    )

    # assert
    task.refresh_from_db()
    assert task.status == TaskStatus.DELAYED


def test_end_delay_task__has_active_delay__set_end_date(mocker):

    """ Active delay gets the end date """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=1)
    delay = Delay.objects.create(
        task=task,
        workflow=workflow,
        duration=timedelta(hours=1),
        start_date=timezone.now(),
    )
    current_date = timezone.now()
    mocker.patch(
        'src.processes.services.workflow_action.timezone.now',
        return_value=current_date,
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    service._end_delay_task(task)

    # assert
    delay.refresh_from_db()
    assert delay.end_date == current_date


def test_end_delay_task__no_active_delay__ok(mocker):

    """ No active delay: nothing to end """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=1)
    timezone_now_mock = mocker.patch(
        'src.processes.services.workflow_action.timezone.now',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    service._end_delay_task(task)

    # assert
    timezone_now_mock.assert_not_called()


def test_end_delay_task__already_ended_delay__skip(mocker):

    """ Already ended delay is not changed """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=1)
    ended_at = timezone.now() - timedelta(hours=1)
    delay = Delay.objects.create(
        task=task,
        workflow=workflow,
        duration=timedelta(hours=1),
        start_date=timezone.now() - timedelta(hours=2),
        end_date=ended_at,
    )
    timezone_now_mock = mocker.patch(
        'src.processes.services.workflow_action.timezone.now',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    service._end_delay_task(task)

    # assert
    timezone_now_mock.assert_not_called()
    delay.refresh_from_db()
    assert delay.end_date == ended_at


def test_force_complete_workflow__ok__call_complete_wf_and_event(mocker):

    """ Workflow completed and force complete event created """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    complete_wf_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService.'
        '_complete_workflow',
    )
    event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.workflow_ended_event',
    )
    workflow_finish_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.workflow_finish',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    service.force_complete_workflow()

    # assert
    complete_wf_mock.assert_called_once_with()
    event_mock.assert_called_once_with(
        workflow=workflow,
        user=owner,
    )
    workflow_finish_mock.assert_called_once_with(
        user=owner,
        auth_type=AuthTokenType.USER,
        workflow=workflow,
    )


def test__execute_skip_conditions__no_conditions__return_none(mocker):

    """ No skip conditions: return None """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=1)
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    result = service._execute_skip_conditions(task)

    # assert
    assert result is None


def test__execute_skip_conditions__end_wf_cond_passed__return_end_proc(
    mocker,
):

    """ End workflow condition passed: return end process action """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=1)
    condition = Condition.objects.create(
        task=task,
        action=ConditionAction.END_WORKFLOW,
        order=0,
        api_name='cond-end-wf',
    )
    check_mock = mocker.patch(
        'src.processes.services.workflow_action.ConditionCheckService.check',
        return_value=True,
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    result = service._execute_skip_conditions(task)

    # assert
    assert result == service.end_process
    check_mock.assert_called_once_with(
        condition=condition,
        workflow_id=workflow.id,
    )


def test__execute_skip_conditions__skip_task_cond_passed__return_skip(
    mocker,
):

    """ Skip task condition passed: return skip task action """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=1)
    condition = Condition.objects.create(
        task=task,
        action=ConditionAction.SKIP_TASK,
        order=0,
        api_name='cond-skip',
    )
    check_mock = mocker.patch(
        'src.processes.services.workflow_action.ConditionCheckService.check',
        return_value=True,
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    result = service._execute_skip_conditions(task)

    # assert
    assert result == service.skip_task
    check_mock.assert_called_once_with(
        condition=condition,
        workflow_id=workflow.id,
    )


def test__execute_skip_conditions__condition_not_passed__return_none(
    mocker,
):

    """ Skip condition not passed: return None """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=1)
    condition = Condition.objects.create(
        task=task,
        action=ConditionAction.SKIP_TASK,
        order=0,
        api_name='cond-skip-not-passed',
    )
    check_mock = mocker.patch(
        'src.processes.services.workflow_action.ConditionCheckService.check',
        return_value=False,
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    result = service._execute_skip_conditions(task)

    # assert
    assert result is None
    check_mock.assert_called_once_with(
        condition=condition,
        workflow_id=workflow.id,
    )


def test_execute_conditions__no_start_cond_skip_action__return_skip(mocker):

    """ No start condition and skip action: return skip action """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=1)
    skip_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._execute_skip_conditions',
        return_value=WorkflowActionService.skip_task,
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    action, by_condition = service.execute_conditions(task)

    # assert
    skip_mock.assert_called_once_with(task)
    assert action == WorkflowActionService.skip_task
    assert by_condition is True


def test_execute_conditions__no_start_cond_no_skip__return_start_task(mocker):

    """ No start condition and no skip action: return start action """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=1)
    skip_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._execute_skip_conditions',
        return_value=None,
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    action, by_condition = service.execute_conditions(task)

    # assert
    skip_mock.assert_called_once_with(task)
    assert action == service.start_task
    assert by_condition is False


def test_execute_conditions__start_passed_skip_action__return_skip(mocker):

    """ Start condition passed and skip action: return skip action """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=1)
    condition = Condition.objects.create(
        task=task,
        action=ConditionAction.START_TASK,
        order=0,
        api_name='cond-start',
    )
    check_mock = mocker.patch(
        'src.processes.services.workflow_action.ConditionCheckService.check',
        return_value=True,
    )
    skip_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._execute_skip_conditions',
        return_value=WorkflowActionService.skip_task,
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    action, by_condition = service.execute_conditions(task)

    # assert
    skip_mock.assert_called_once_with(task)
    assert action == WorkflowActionService.skip_task
    assert by_condition is True
    check_mock.assert_called_once_with(
        condition=condition,
        workflow_id=workflow.id,
    )


def test_execute_conditions__start_passed_no_skip__return_start_task(mocker):

    """ Start condition passed and no skip action: return start action """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=1)
    condition = Condition.objects.create(
        task=task,
        action=ConditionAction.START_TASK,
        order=0,
        api_name='cond-start-no-skip',
    )
    check_mock = mocker.patch(
        'src.processes.services.workflow_action.ConditionCheckService.check',
        return_value=True,
    )
    skip_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService.'
        '_execute_skip_conditions',
        return_value=None,
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    action, by_condition = service.execute_conditions(task)

    # assert
    skip_mock.assert_called_once_with(task)
    assert action == service.start_task
    assert by_condition is False
    check_mock.assert_called_once_with(
        condition=condition,
        workflow_id=workflow.id,
    )


def test_execute_conditions__start_cond_not_passed__return_none(mocker):

    """ Start condition not passed: return None """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=1)
    condition = Condition.objects.create(
        task=task,
        action=ConditionAction.START_TASK,
        order=0,
        api_name='cond-start-not-passed',
    )
    check_mock = mocker.patch(
        'src.processes.services.workflow_action.ConditionCheckService.check',
        return_value=False,
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    action, by_condition = service.execute_conditions(task)

    # assert
    assert action is None
    assert by_condition is False
    check_mock.assert_called_once_with(
        condition=condition,
        workflow_id=workflow.id,
    )


def test_end_process__by_condition__call_by_condition_event(mocker):

    """ Ended by condition: by condition event created """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=1)
    complete_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._complete_workflow',
    )
    event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.workflow_ended_by_condition_event',
    )
    workflow_ended_by_condition_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.workflow_ended_by_condition',
    )
    reset_delay_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._reset_delay',
    )
    reset_task_to_pending_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._reset_task_to_pending',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)
    by_condition = True

    # act
    service.end_process(task=task, by_condition=by_condition)

    # assert
    reset_delay_mock.assert_not_called()
    reset_task_to_pending_mock.assert_not_called()
    complete_mock.assert_called_once_with()
    event_mock.assert_called_once_with(
        workflow=workflow,
        task=task,
        user=owner,
    )
    workflow_ended_by_condition_mock.assert_called_once_with(
        user=owner,
        auth_type=AuthTokenType.USER,
        workflow=workflow,
        task=task,
    )


def test_end_process__by_complete_task__call_complete_event_analytics(mocker):

    """ Ended by task completion: complete event and analytics sent """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=1)
    complete_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._complete_workflow',
    )
    event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.workflow_complete_event',
    )
    analytics_mock = mocker.patch(
        'src.processes.services.workflow_action.AnalyticService'
        '.workflow_completed',
    )
    workflow_complete_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.workflow_complete',
    )
    reset_delay_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._reset_delay',
    )
    reset_task_to_pending_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._reset_task_to_pending',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)
    by_complete_task = True

    # act
    service.end_process(task=task, by_complete_task=by_complete_task)

    # assert
    reset_delay_mock.assert_not_called()
    reset_task_to_pending_mock.assert_not_called()
    complete_mock.assert_called_once_with()
    event_mock.assert_called_once_with(
        workflow=workflow,
        task=task,
        user=owner,
    )
    analytics_mock.assert_called_once_with(
        user=owner,
        is_superuser=False,
        auth_type=AuthTokenType.USER,
        workflow=workflow,
    )
    workflow_complete_mock.assert_called_once_with(
        user=owner,
        auth_type=AuthTokenType.USER,
        workflow=workflow,
        task=task,
    )


def test_end_process__default__call_force_complete_workflow(mocker):

    """ Without reason: workflow force completed """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=1)
    force_complete_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.force_complete_workflow',
    )
    reset_delay_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._reset_delay',
    )
    reset_task_to_pending_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._reset_task_to_pending',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    service.end_process(task=task)

    # assert
    reset_delay_mock.assert_not_called()
    reset_task_to_pending_mock.assert_not_called()
    force_complete_mock.assert_called_once_with()


def test_end_process__is_returned__reset_task_to_pending(mocker):

    """ Returned task: delay reset and task set pending """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=1)
    reset_delay_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._reset_delay',
    )
    reset_task_to_pending_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._reset_task_to_pending',
    )
    complete_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._complete_workflow',
    )
    event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.workflow_ended_by_condition_event',
    )
    workflow_ended_by_condition_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.workflow_ended_by_condition',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    service.end_process(task=task, by_condition=True, is_returned=True)

    # assert
    reset_delay_mock.assert_called_once_with(task)
    reset_task_to_pending_mock.assert_called_once_with(task)
    complete_mock.assert_called_once_with()
    event_mock.assert_called_once_with(
        workflow=workflow,
        task=task,
        user=owner,
    )
    workflow_ended_by_condition_mock.assert_called_once_with(
        user=owner,
        auth_type=AuthTokenType.USER,
        workflow=workflow,
        task=task,
    )


def test__start_next_tasks__pending_tasks_exist__run_first_action(mocker):

    """ Called without a parent task, tasks 2 and 3 are pending
        and the first one has a condition action: the action
        is resolved and run only for task 2 with
        by_complete_task=False, the loop stops after it
        and the workflow is not ended """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task_2 = workflow.tasks.get(number=2)
    action_method = mocker.Mock()
    by_condition = True
    execute_conditions_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.execute_conditions',
        return_value=(action_method, by_condition),
    )
    resolved_action_mock = mocker.Mock()
    resolve_start_action_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._resolve_start_action',
        return_value=(resolved_action_mock, {'by_condition': by_condition}),
    )
    end_process_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.end_process',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    service._start_next_tasks()

    # assert
    execute_conditions_mock.assert_called_once_with(task_2)
    resolve_start_action_mock.assert_called_once_with(
        task=task_2,
        action_method=action_method,
        by_condition=by_condition,
    )
    resolved_action_mock.assert_called_once_with(
        task=task_2,
        by_complete_task=False,
        by_condition=by_condition,
    )
    end_process_mock.assert_not_called()


def test__start_next_tasks__first_pending_no_action__run_next_action(mocker):

    """ Tasks 2 and 3 are pending, task 2 conditions give
        no action: task 2 is passed over, the action of task 3
        is resolved and run """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task_2 = workflow.tasks.get(number=2)
    task_3 = workflow.tasks.get(number=3)
    action_method = mocker.Mock()
    by_condition = False
    execute_conditions_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.execute_conditions',
        side_effect=[(None, False), (action_method, by_condition)],
    )
    resolved_action_mock = mocker.Mock()
    resolve_start_action_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._resolve_start_action',
        return_value=(resolved_action_mock, {'by_condition': by_condition}),
    )
    end_process_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.end_process',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    service._start_next_tasks()

    # assert
    assert execute_conditions_mock.call_count == 2
    execute_conditions_mock.assert_has_calls(
        [
            mocker.call(task_2),
            mocker.call(task_3),
        ],
        any_order=True,
    )
    resolve_start_action_mock.assert_called_once_with(
        task=task_3,
        action_method=action_method,
        by_condition=by_condition,
    )
    resolved_action_mock.assert_called_once_with(
        task=task_3,
        by_complete_task=False,
        by_condition=by_condition,
    )
    end_process_mock.assert_not_called()


def test__start_next_tasks__pending_no_actions__not_run(mocker):

    """ Tasks 2 and 3 are pending, conditions of both give
        no action: nothing is run and the workflow is not ended
        because pending tasks exist """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task_2 = workflow.tasks.get(number=2)
    task_3 = workflow.tasks.get(number=3)
    execute_conditions_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.execute_conditions',
        return_value=(None, False),
    )
    resolve_start_action_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._resolve_start_action',
    )
    end_process_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.end_process',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    service._start_next_tasks()

    # assert
    assert execute_conditions_mock.call_count == 2
    execute_conditions_mock.assert_has_calls(
        [
            mocker.call(task_2),
            mocker.call(task_3),
        ],
        any_order=True,
    )
    resolve_start_action_mock.assert_not_called()
    end_process_mock.assert_not_called()


def test__start_next_tasks__parent_completed__by_complete_task(mocker):

    """ Called after the parent task 1 is completed, task 3
        is pending: its action is run with by_complete_task=True """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner, active_task_number=2)
    task_1 = workflow.tasks.get(number=1)
    task_3 = workflow.tasks.get(number=3)
    action_method = mocker.Mock()
    by_condition = True
    execute_conditions_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.execute_conditions',
        return_value=(action_method, by_condition),
    )
    resolved_action_mock = mocker.Mock()
    resolve_start_action_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._resolve_start_action',
        return_value=(resolved_action_mock, {'by_condition': by_condition}),
    )
    end_process_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.end_process',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    service._start_next_tasks(parent_task=task_1)

    # assert
    execute_conditions_mock.assert_called_once_with(task_3)
    resolve_start_action_mock.assert_called_once_with(
        task=task_3,
        action_method=action_method,
        by_condition=by_condition,
    )
    resolved_action_mock.assert_called_once_with(
        task=task_3,
        by_complete_task=True,
        by_condition=by_condition,
    )
    end_process_mock.assert_not_called()


def test__start_next_tasks__no_pending_apd_exists__no_end_process(mocker):

    """ No pending tasks, but task 1 is still active:
        conditions are not checked and the workflow
        is not ended """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    workflow.tasks.exclude(number=1).update(status=TaskStatus.COMPLETED)
    execute_conditions_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.execute_conditions',
    )
    end_process_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.end_process',
    )
    force_complete_workflow_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.force_complete_workflow',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    service._start_next_tasks()

    # assert
    execute_conditions_mock.assert_not_called()
    end_process_mock.assert_not_called()
    force_complete_workflow_mock.assert_not_called()


def test__start_next_tasks__no_pending_no_apd__force_complete(mocker):

    """ All tasks are completed, called without a parent task
        (e.g. after a return): there is no task the workflow
        is completed by, so it is force completed """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    workflow.tasks.update(status=TaskStatus.COMPLETED)
    execute_conditions_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.execute_conditions',
    )
    end_process_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.end_process',
    )
    force_complete_workflow_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.force_complete_workflow',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    service._start_next_tasks()

    # assert
    execute_conditions_mock.assert_not_called()
    end_process_mock.assert_not_called()
    force_complete_workflow_mock.assert_called_once_with()


def test__start_next_tasks__parent_skipped_no_apd__force_complete(mocker):

    """ No tasks are left, called after the last task
        is skipped: the skipped task does not complete
        the workflow, so it is force completed """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    workflow.tasks.exclude(number=3).update(status=TaskStatus.COMPLETED)
    workflow.tasks.filter(number=3).update(status=TaskStatus.SKIPPED)
    task_3 = workflow.tasks.get(number=3)
    execute_conditions_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.execute_conditions',
    )
    end_process_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.end_process',
    )
    force_complete_workflow_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.force_complete_workflow',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    service._start_next_tasks(parent_task=task_3)

    # assert
    execute_conditions_mock.assert_not_called()
    end_process_mock.assert_not_called()
    force_complete_workflow_mock.assert_called_once_with()


def test__start_next_tasks__parent_completed_no_apd__end_by_complete_task(
    mocker,
):

    """ All tasks are completed, called after the last task
        is completed: the workflow is ended by this task
        with by_complete_task=True """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    workflow.tasks.update(status=TaskStatus.COMPLETED)
    task_3 = workflow.tasks.get(number=3)
    execute_conditions_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.execute_conditions',
    )
    end_process_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.end_process',
    )
    force_complete_workflow_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.force_complete_workflow',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    service._start_next_tasks(parent_task=task_3)

    # assert
    execute_conditions_mock.assert_not_called()
    end_process_mock.assert_called_once_with(
        task=task_3,
        by_complete_task=True,
    )
    force_complete_workflow_mock.assert_not_called()


def test__start_prev_tasks__parent_without_active_descendant__run_action(
    mocker,
):

    """ One parent task without active descendants: the action
        of the parent is computed and run, nothing is set pending """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    parent_task = workflow.tasks.get(number=1)
    child_task = workflow.tasks.get(number=2)
    get_parent_tasks_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._get_parent_tasks',
        return_value=[parent_task],
    )
    active_descendant_exist_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._active_descendant_exist',
        return_value=False,
    )
    actions = [(mocker.Mock(), parent_task, {'by_condition': False})]
    get_return_actions_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._get_return_actions',
        return_value=(actions, []),
    )
    reset_delay_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._reset_delay',
    )
    reset_task_to_pending_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._reset_task_to_pending',
    )
    deactivate_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._deactivate_task',
    )
    run_return_actions_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._run_return_actions',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    service._start_prev_tasks(child_task=child_task)

    # assert
    get_parent_tasks_mock.assert_called_once_with(child_task)
    active_descendant_exist_mock.assert_called_once_with(parent_task)
    get_return_actions_mock.assert_called_once_with([parent_task])
    reset_delay_mock.assert_not_called()
    reset_task_to_pending_mock.assert_not_called()
    deactivate_task_mock.assert_not_called()
    run_return_actions_mock.assert_called_once_with(actions)


def test__start_prev_tasks__parent_with_active_descendant__not_return(
    mocker,
):

    """ The parent task has an active descendant (its other branch
        is in progress): the parent is not returned to,
        no actions are run and nothing is set pending """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    parent_task = workflow.tasks.get(number=1)
    child_task = workflow.tasks.get(number=2)
    get_parent_tasks_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._get_parent_tasks',
        return_value=[parent_task],
    )
    active_descendant_exist_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._active_descendant_exist',
        return_value=True,
    )
    get_return_actions_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._get_return_actions',
        return_value=([], []),
    )
    reset_delay_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._reset_delay',
    )
    reset_task_to_pending_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._reset_task_to_pending',
    )
    deactivate_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._deactivate_task',
    )
    run_return_actions_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._run_return_actions',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    service._start_prev_tasks(child_task=child_task)

    # assert
    get_parent_tasks_mock.assert_called_once_with(child_task)
    active_descendant_exist_mock.assert_called_once_with(parent_task)
    get_return_actions_mock.assert_called_once_with([])
    reset_delay_mock.assert_not_called()
    reset_task_to_pending_mock.assert_not_called()
    deactivate_task_mock.assert_not_called()
    run_return_actions_mock.assert_called_once_with([])


def test__start_prev_tasks__many_parents__return_to_without_active_descendant(
    mocker,
):

    """ Three parent tasks, task 2 has an active descendant:
        the actions are computed only for tasks 1 and 3
        in the parents order """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner, tasks_count=4)
    task_1 = workflow.tasks.get(number=1)
    task_2 = workflow.tasks.get(number=2)
    task_3 = workflow.tasks.get(number=3)
    child_task = workflow.tasks.get(number=4)
    get_parent_tasks_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._get_parent_tasks',
        return_value=[task_1, task_2, task_3],
    )
    active_descendant_exist_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._active_descendant_exist',
        side_effect=[False, True, False],
    )
    actions = [
        (mocker.Mock(), task_1, {'by_condition': False}),
        (mocker.Mock(), task_3, {'by_condition': False}),
    ]
    get_return_actions_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._get_return_actions',
        return_value=(actions, []),
    )
    reset_delay_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._reset_delay',
    )
    reset_task_to_pending_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._reset_task_to_pending',
    )
    deactivate_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._deactivate_task',
    )
    run_return_actions_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._run_return_actions',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    service._start_prev_tasks(child_task=child_task)

    # assert
    get_parent_tasks_mock.assert_called_once_with(child_task)
    assert active_descendant_exist_mock.call_count == 3
    active_descendant_exist_mock.assert_has_calls(
        [
            mocker.call(task_1),
            mocker.call(task_2),
            mocker.call(task_3),
        ],
        any_order=True,
    )
    get_return_actions_mock.assert_called_once_with([task_1, task_3])
    reset_delay_mock.assert_not_called()
    reset_task_to_pending_mock.assert_not_called()
    deactivate_task_mock.assert_not_called()
    run_return_actions_mock.assert_called_once_with(actions)


def test__start_prev_tasks__no_parents__run_no_actions(mocker):

    """ The child task has no parents: active descendants
        are not checked, no actions are run """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    child_task = workflow.tasks.get(number=1)
    get_parent_tasks_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._get_parent_tasks',
        return_value=[],
    )
    active_descendant_exist_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._active_descendant_exist',
    )
    get_return_actions_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._get_return_actions',
        return_value=([], []),
    )
    reset_delay_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._reset_delay',
    )
    reset_task_to_pending_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._reset_task_to_pending',
    )
    deactivate_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._deactivate_task',
    )
    run_return_actions_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._run_return_actions',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    service._start_prev_tasks(child_task=child_task)

    # assert
    get_parent_tasks_mock.assert_called_once_with(child_task)
    active_descendant_exist_mock.assert_not_called()
    get_return_actions_mock.assert_called_once_with([])
    reset_delay_mock.assert_not_called()
    reset_task_to_pending_mock.assert_not_called()
    deactivate_task_mock.assert_not_called()
    run_return_actions_mock.assert_called_once_with([])


def test__start_prev_tasks__start_condition_not_passed__reset_parent(mocker):

    """ Two parent tasks, the start condition of task 2 is not passed
        (its own ancestor is restarted): task 2 is reset as not started,
        the action of task 1 is run """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner, tasks_count=3)
    task_1 = workflow.tasks.get(number=1)
    task_2 = workflow.tasks.get(number=2)
    child_task = workflow.tasks.get(number=3)
    get_parent_tasks_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._get_parent_tasks',
        return_value=[task_1, task_2],
    )
    active_descendant_exist_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._active_descendant_exist',
        return_value=False,
    )
    actions = [(mocker.Mock(), task_1, {'by_condition': False})]
    get_return_actions_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._get_return_actions',
        return_value=(actions, [task_2]),
    )
    reset_not_started_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._reset_not_started_task',
    )
    run_return_actions_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._run_return_actions',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    service._start_prev_tasks(child_task=child_task)

    # assert
    get_parent_tasks_mock.assert_called_once_with(child_task)
    assert active_descendant_exist_mock.call_count == 2
    active_descendant_exist_mock.assert_has_calls(
        [
            mocker.call(task_1),
            mocker.call(task_2),
        ],
        any_order=True,
    )
    get_return_actions_mock.assert_called_once_with([task_1, task_2])
    reset_not_started_task_mock.assert_called_once_with(task_2)
    run_return_actions_mock.assert_called_once_with(actions)


def test__start_prev_tasks__not_started_tasks__reset_only_not_returned(
    mocker,
):

    """ The start conditions of both parent tasks are not passed,
        task 1 is already processed in the current return:
        only task 2 is set pending """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner, tasks_count=3)
    task_1 = workflow.tasks.get(number=1)
    task_2 = workflow.tasks.get(number=2)
    child_task = workflow.tasks.get(number=3)
    get_parent_tasks_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._get_parent_tasks',
        return_value=[task_1, task_2],
    )
    active_descendant_exist_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._active_descendant_exist',
        return_value=False,
    )
    get_return_actions_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._get_return_actions',
        return_value=([], [task_1, task_2]),
    )
    reset_not_started_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._reset_not_started_task',
    )
    run_return_actions_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._run_return_actions',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)
    service._returned_tasks_ids = {task_1.id}

    # act
    service._start_prev_tasks(child_task=child_task)

    # assert
    get_parent_tasks_mock.assert_called_once_with(child_task)
    assert active_descendant_exist_mock.call_count == 2
    active_descendant_exist_mock.assert_has_calls(
        [
            mocker.call(task_1),
            mocker.call(task_2),
        ],
        any_order=True,
    )
    get_return_actions_mock.assert_called_once_with([task_1, task_2])
    reset_not_started_task_mock.assert_called_once_with(task_2)
    run_return_actions_mock.assert_called_once_with([])
    assert service._returned_tasks_ids == {task_1.id}


def test__reset_not_started_task__with_parents__start_prev_tasks(mocker):

    """ The task is set pending, its child tasks are deactivated
        and the return continues to its parent tasks """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner, tasks_count=2)
    task = workflow.tasks.get(number=2)
    reset_delay_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._reset_delay',
    )
    reset_task_to_pending_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._reset_task_to_pending',
    )
    deactivate_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._deactivate_task',
    )
    start_prev_tasks_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._start_prev_tasks',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    service._reset_not_started_task(task)

    # assert
    reset_delay_mock.assert_called_once_with(task)
    reset_task_to_pending_mock.assert_called_once_with(task)
    deactivate_task_mock.assert_called_once_with(parent_task=task)
    start_prev_tasks_mock.assert_called_once_with(task)


def test__reset_not_started_task__no_parents__not_start_prev_tasks(mocker):

    """ The task without parents is set pending, its child tasks
        are deactivated, the return does not go further """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner, tasks_count=2)
    task = workflow.tasks.get(number=1)
    reset_delay_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._reset_delay',
    )
    reset_task_to_pending_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._reset_task_to_pending',
    )
    deactivate_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._deactivate_task',
    )
    start_prev_tasks_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._start_prev_tasks',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    service._reset_not_started_task(task)

    # assert
    reset_delay_mock.assert_called_once_with(task)
    reset_task_to_pending_mock.assert_called_once_with(task)
    deactivate_task_mock.assert_called_once_with(parent_task=task)
    start_prev_tasks_mock.assert_not_called()


def test__active_descendant_exist__default_revert_from_tasks_ids__true():

    """ Default revert from tasks ids, active descendant """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner, active_task_number=2)
    task_1 = workflow.tasks.get(number=1)
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    result = service._active_descendant_exist(task=task_1)

    # assert
    assert result is True


def test__active_descendant_exist__use_the_passed_revert_from_tasks_ids__ok(
    mocker,
):

    """ The passed revert from tasks ids are used
        instead of the current return ones """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner, active_task_number=3)
    task_1 = workflow.tasks.get(number=1)
    task_2 = workflow.tasks.get(number=2)
    task_3 = workflow.tasks.get(number=3)
    service = WorkflowActionService(user=owner, workflow=workflow)
    service._revert_from_tasks_ids = [task_2.id]
    get_active_descendant_query_init_mock = mocker.patch.object(
        GetActiveDescendantQuery,
        attribute='__init__',
        return_value=None,
    )
    sql = 'sql'
    params = {'param': 'value'}
    get_sql_mock = mocker.patch.object(
        GetActiveDescendantQuery,
        attribute='get_sql',
        return_value=(sql, params),
    )
    exists_mock = mocker.patch(
        'src.processes.services.workflow_action.RawSqlExecutor.exists',
        return_value=True,
    )
    revert_from_tasks_ids = [task_1.id]

    # act
    result = service._active_descendant_exist(
        task=task_3,
        revert_from_tasks_ids=revert_from_tasks_ids,
    )

    # assert
    assert result is True
    get_active_descendant_query_init_mock.assert_called_once_with(
        workflow_id=workflow.id,
        task_api_name=task_3.api_name,
        revert_from_tasks_ids=revert_from_tasks_ids,
    )
    get_sql_mock.assert_called_once_with()
    exists_mock.assert_called_once_with(sql, params)


def test__active_descendant_exist__pending_descendants__false():

    """ All descendants are pending """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner, active_task_number=1)
    task_1 = workflow.tasks.get(number=1)
    task_3 = workflow.tasks.get(number=3)
    service = WorkflowActionService(user=owner, workflow=workflow)
    service._revert_from_tasks_ids = [task_3.id]

    # act
    result = service._active_descendant_exist(task=task_1)

    # assert
    assert result is False


def test__active_descendant_exist__active_direct_child__true():

    """ Active direct child """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner, active_task_number=2)
    task_1 = workflow.tasks.get(number=1)
    task_3 = workflow.tasks.get(number=3)
    service = WorkflowActionService(user=owner, workflow=workflow)
    service._revert_from_tasks_ids = [task_3.id]

    # act
    result = service._active_descendant_exist(task=task_1)

    # assert
    assert result is True


def test__active_descendant_exist__delayed_direct_child__true():

    """ Delayed direct child """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner, active_task_number=2)
    task_1 = workflow.tasks.get(number=1)
    task_2 = workflow.tasks.get(number=2)
    task_2.status = TaskStatus.DELAYED
    task_2.save(update_fields=['status'])
    task_3 = workflow.tasks.get(number=3)
    service = WorkflowActionService(user=owner, workflow=workflow)
    service._revert_from_tasks_ids = [task_3.id]

    # act
    result = service._active_descendant_exist(task=task_1)

    # assert
    assert result is True


def test__active_descendant_exist__completed_and_skipped_descendants__false():

    """ Descendants are completed or skipped """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner, active_task_number=1)
    task_1 = workflow.tasks.get(number=1)
    task_2 = workflow.tasks.get(number=2)
    task_2.status = TaskStatus.COMPLETED
    task_2.save(update_fields=['status'])
    task_3 = workflow.tasks.get(number=3)
    task_3.status = TaskStatus.SKIPPED
    task_3.save(update_fields=['status'])
    service = WorkflowActionService(user=owner, workflow=workflow)
    service._revert_from_tasks_ids = [task_3.id]

    # act
    result = service._active_descendant_exist(task=task_1)

    # assert
    assert result is False


def test__active_descendant_exist__active_deep_descendant__true():

    """ Active deep descendant after completed task """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(
        user=owner,
        tasks_count=4,
        active_task_number=3,
    )
    task_1 = workflow.tasks.get(number=1)
    task_4 = workflow.tasks.get(number=4)
    service = WorkflowActionService(user=owner, workflow=workflow)
    service._revert_from_tasks_ids = [task_4.id]

    # act
    result = service._active_descendant_exist(task=task_1)

    # assert
    assert result is True


def test__active_descendant_exist__active_descendant_in_revert_from__false():

    """ The only active descendant is the task returned from """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner, active_task_number=2)
    task_1 = workflow.tasks.get(number=1)
    task_2 = workflow.tasks.get(number=2)
    service = WorkflowActionService(user=owner, workflow=workflow)
    service._revert_from_tasks_ids = [task_2.id]

    # act
    result = service._active_descendant_exist(task=task_1)

    # assert
    assert result is False


def test__active_descendant_exist__passed_revert_from_tasks_ids__false():

    """ The passed revert from tasks ids are used
        instead of the current return ones """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner, active_task_number=2)
    task_1 = workflow.tasks.get(number=1)
    task_2 = workflow.tasks.get(number=2)
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    result = service._active_descendant_exist(
        task=task_1,
        revert_from_tasks_ids=[task_2.id],
    )

    # assert
    assert result is False


def test__active_descendant_exist__other_active_descendant__true():

    """ Another active descendant besides the task returned from """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner, active_task_number=2)
    task_1 = workflow.tasks.get(number=1)
    task_2 = workflow.tasks.get(number=2)
    task_3 = workflow.tasks.get(number=3)
    task_3.parents = [task_1.api_name]
    task_3.status = TaskStatus.ACTIVE
    task_3.save(update_fields=['parents', 'status'])
    service = WorkflowActionService(user=owner, workflow=workflow)
    service._revert_from_tasks_ids = [task_2.id]

    # act
    result = service._active_descendant_exist(task=task_1)

    # assert
    assert result is True


def test__active_descendant_exist__active_descendant_through_merge__true():

    """ Active descendant through merge """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(
        user=owner,
        tasks_count=4,
        active_task_number=4,
    )
    task_1 = workflow.tasks.get(number=1)
    task_2 = workflow.tasks.get(number=2)
    task_3 = workflow.tasks.get(number=3)
    task_3.parents = [task_1.api_name]
    task_3.save(update_fields=['parents'])
    task_4 = workflow.tasks.get(number=4)
    task_4.parents = [task_2.api_name, task_3.api_name]
    task_4.save(update_fields=['parents'])
    service = WorkflowActionService(user=owner, workflow=workflow)
    service._revert_from_tasks_ids = [task_2.id]

    # act
    result = service._active_descendant_exist(task=task_3)

    # assert
    assert result is True


def test__active_descendant_exist__only_ancestors_active__false():

    """ Only ancestors are active """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner, active_task_number=1)
    task_2 = workflow.tasks.get(number=2)
    task_3 = workflow.tasks.get(number=3)
    service = WorkflowActionService(user=owner, workflow=workflow)
    service._revert_from_tasks_ids = [task_3.id]

    # act
    result = service._active_descendant_exist(task=task_2)

    # assert
    assert result is False


def test__active_descendant_exist__only_sibling_branch_active__false():

    """ Only sibling branch is active """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner, active_task_number=1)
    task_1 = workflow.tasks.get(number=1)
    task_2 = workflow.tasks.get(number=2)
    task_3 = workflow.tasks.get(number=3)
    task_3.parents = [task_1.api_name]
    task_3.status = TaskStatus.ACTIVE
    task_3.save(update_fields=['parents', 'status'])
    service = WorkflowActionService(user=owner, workflow=workflow)
    service._revert_from_tasks_ids = [task_1.id]

    # act
    result = service._active_descendant_exist(task=task_2)

    # assert
    assert result is False


def test__active_descendant_exist__passed_task_active__false():

    """ Only the passed task itself is active """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner, active_task_number=1)
    task_1 = workflow.tasks.get(number=1)
    task_3 = workflow.tasks.get(number=3)
    service = WorkflowActionService(user=owner, workflow=workflow)
    service._revert_from_tasks_ids = [task_3.id]

    # act
    result = service._active_descendant_exist(task=task_1)

    # assert
    assert result is False


def test__active_descendant_exist__task_without_children__false():

    """ Task without children """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner, active_task_number=1)
    task_1 = workflow.tasks.get(number=1)
    task_2 = workflow.tasks.get(number=2)
    task_2.status = TaskStatus.ACTIVE
    task_2.save(update_fields=['status'])
    task_3 = workflow.tasks.get(number=3)
    service = WorkflowActionService(user=owner, workflow=workflow)
    service._revert_from_tasks_ids = [task_1.id]

    # act
    result = service._active_descendant_exist(task=task_3)

    # assert
    assert result is False


def test__active_descendant_exist__deleted_descendant__false():

    """ Deleted active descendant """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner, active_task_number=2)
    task_1 = workflow.tasks.get(number=1)
    task_2 = workflow.tasks.get(number=2)
    task_2.delete()
    task_3 = workflow.tasks.get(number=3)
    service = WorkflowActionService(user=owner, workflow=workflow)
    service._revert_from_tasks_ids = [task_3.id]

    # act
    result = service._active_descendant_exist(task=task_1)

    # assert
    assert result is False


def test__active_descendant_exist__another_workflow_descendant__false():

    """ Active descendant of another workflow """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow_1 = create_test_workflow(user=owner, active_task_number=1)
    workflow_2 = create_test_workflow(
        user=owner,
        template=workflow_1.template,
        active_task_number=2,
    )
    task_1 = workflow_1.tasks.get(number=1)
    task_2 = workflow_1.tasks.get(number=2)
    task_3 = workflow_1.tasks.get(number=3)
    workflow_2_task_2 = workflow_2.tasks.get(number=2)
    service = WorkflowActionService(user=owner, workflow=workflow_1)
    service._revert_from_tasks_ids = [task_3.id]

    # act
    result = service._active_descendant_exist(task=task_1)

    # assert
    assert workflow_2_task_2.api_name == task_2.api_name
    assert result is False


def test__get_parent_tasks__has_parents__return_parent_tasks():

    """ Return tasks from the parents list """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner, tasks_count=2)
    create_test_workflow(user=owner, tasks_count=2)
    parent_task = workflow.tasks.get(number=1)
    task = workflow.tasks.get(number=2)
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    result = service._get_parent_tasks(task)

    # assert
    assert list(result) == [parent_task]


def test__get_parent_tasks__no_parents__return_empty():

    """ No parents: return empty list """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner, tasks_count=2)
    task = workflow.tasks.get(number=1)
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    result = service._get_parent_tasks(task)

    # assert
    assert list(result) == []


def test_skip_task__default_params__skip_and_start_next(mocker):

    """ Called with the task only (not returned, performers exist,
        fields not prepared): the fields are prepared, the skip events
        are written, the task becomes skipped and the next tasks
        are started; the delay is not ended """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=2)
    end_delay_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._end_delay_task',
    )
    prepare_task_fields_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._prepare_task_fields',
    )
    task_skip_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.task_skip_event',
    )
    task_skip_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.task_skip',
    )
    task_skip_no_performers_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.task_skip_no_performers_event',
    )
    task_skip_no_performers_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.task_skip_no_performers',
    )
    start_prev_tasks_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._start_prev_tasks',
    )
    start_next_tasks_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._start_next_tasks',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    service.skip_task(task=task)

    # assert
    task.refresh_from_db()
    assert task.status == TaskStatus.SKIPPED
    end_delay_task_mock.assert_not_called()
    prepare_task_fields_mock.assert_called_once_with(task)
    task_skip_event_mock.assert_called_once_with(task)
    task_skip_mock.assert_called_once_with(task=task)
    task_skip_no_performers_event_mock.assert_not_called()
    task_skip_no_performers_mock.assert_not_called()
    start_prev_tasks_mock.assert_not_called()
    start_next_tasks_mock.assert_called_once_with(parent_task=task)


def test_skip_task__task_prepared__not_prepare_fields(mocker):

    """ The fields values are already inserted by the caller
        (task_prepared=True): the fields are not prepared again,
        the task becomes skipped and the next tasks are started """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=2)
    end_delay_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._end_delay_task',
    )
    prepare_task_fields_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._prepare_task_fields',
    )
    task_skip_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.task_skip_event',
    )
    task_skip_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.task_skip',
    )
    task_skip_no_performers_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.task_skip_no_performers_event',
    )
    task_skip_no_performers_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.task_skip_no_performers',
    )
    start_prev_tasks_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._start_prev_tasks',
    )
    start_next_tasks_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._start_next_tasks',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)
    task_prepared = True

    # act
    service.skip_task(task=task, task_prepared=task_prepared)

    # assert
    task.refresh_from_db()
    assert task.status == TaskStatus.SKIPPED
    end_delay_task_mock.assert_not_called()
    prepare_task_fields_mock.assert_not_called()
    task_skip_event_mock.assert_called_once_with(task)
    task_skip_mock.assert_called_once_with(task=task)
    task_skip_no_performers_event_mock.assert_not_called()
    task_skip_no_performers_mock.assert_not_called()
    start_prev_tasks_mock.assert_not_called()
    start_next_tasks_mock.assert_called_once_with(parent_task=task)


def test_skip_task__no_performers__skip_no_performers_events(mocker):

    """ The task is skipped because it has no performers
        (performers=False): the "skipped, no performers" events
        are written instead of the skip events, the task becomes
        skipped and the next tasks are started """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=2)
    end_delay_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._end_delay_task',
    )
    prepare_task_fields_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._prepare_task_fields',
    )
    task_skip_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.task_skip_event',
    )
    task_skip_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.task_skip',
    )
    task_skip_no_performers_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.task_skip_no_performers_event',
    )
    task_skip_no_performers_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.task_skip_no_performers',
    )
    start_prev_tasks_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._start_prev_tasks',
    )
    start_next_tasks_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._start_next_tasks',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)
    performers = False

    # act
    service.skip_task(task=task, performers=performers)

    # assert
    task.refresh_from_db()
    assert task.status == TaskStatus.SKIPPED
    end_delay_task_mock.assert_not_called()
    prepare_task_fields_mock.assert_called_once_with(task)
    task_skip_event_mock.assert_not_called()
    task_skip_mock.assert_not_called()
    task_skip_no_performers_event_mock.assert_called_once_with(task)
    task_skip_no_performers_mock.assert_called_once_with(task=task)
    start_prev_tasks_mock.assert_not_called()
    start_next_tasks_mock.assert_called_once_with(parent_task=task)


def test_skip_task__not_returned__set_skipped_start_next(mocker):

    """ Normal workflow run, the task has parents: the parents
        are not restarted, the task becomes skipped
        and the next tasks are started """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=2)
    end_delay_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._end_delay_task',
    )
    prepare_task_fields_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._prepare_task_fields',
    )
    task_skip_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.task_skip_event',
    )
    task_skip_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.task_skip',
    )
    task_skip_no_performers_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.task_skip_no_performers_event',
    )
    task_skip_no_performers_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.task_skip_no_performers',
    )
    start_prev_tasks_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._start_prev_tasks',
    )
    start_next_tasks_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._start_next_tasks',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)
    is_returned = False

    # act
    service.skip_task(task=task, is_returned=is_returned)

    # assert
    task.refresh_from_db()
    assert task.status == TaskStatus.SKIPPED
    end_delay_task_mock.assert_not_called()
    prepare_task_fields_mock.assert_called_once_with(task)
    task_skip_event_mock.assert_called_once_with(task)
    task_skip_mock.assert_called_once_with(task=task)
    task_skip_no_performers_event_mock.assert_not_called()
    task_skip_no_performers_mock.assert_not_called()
    start_prev_tasks_mock.assert_not_called()
    start_next_tasks_mock.assert_called_once_with(parent_task=task)


def test_skip_task__returned_no_parents__skip_not_start_next(mocker):

    """ Return to the first task (no parents): the delay is ended,
        the task becomes skipped, the next tasks are not started
        here because the return process starts them after
        the end workflow actions """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=1)
    end_delay_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._end_delay_task',
    )
    prepare_task_fields_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._prepare_task_fields',
    )
    task_skip_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.task_skip_event',
    )
    task_skip_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.task_skip',
    )
    task_skip_no_performers_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.task_skip_no_performers_event',
    )
    task_skip_no_performers_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.task_skip_no_performers',
    )
    start_prev_tasks_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._start_prev_tasks',
    )
    start_next_tasks_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._start_next_tasks',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)
    is_returned = True

    # act
    service.skip_task(task=task, is_returned=is_returned)

    # assert
    task.refresh_from_db()
    assert task.status == TaskStatus.SKIPPED
    end_delay_task_mock.assert_called_once_with(task)
    prepare_task_fields_mock.assert_called_once_with(task)
    task_skip_event_mock.assert_called_once_with(task)
    task_skip_mock.assert_called_once_with(task=task)
    task_skip_no_performers_event_mock.assert_not_called()
    task_skip_no_performers_mock.assert_not_called()
    start_prev_tasks_mock.assert_not_called()
    start_next_tasks_mock.assert_not_called()


def test_skip_task__is_returned_has_parents__set_pending_start_prev(mocker):

    """ Return to the task, the return goes on to the parent
        and the parent becomes active again: the task stays pending
        to be started after the parent, the next tasks
        are not started """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=2)
    end_delay_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._end_delay_task',
    )
    prepare_task_fields_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._prepare_task_fields',
    )
    task_skip_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.task_skip_event',
    )
    task_skip_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.task_skip',
    )
    task_skip_no_performers_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.task_skip_no_performers_event',
    )
    task_skip_no_performers_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.task_skip_no_performers',
    )
    start_prev_tasks_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._start_prev_tasks',
    )
    start_next_tasks_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._start_next_tasks',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)
    is_returned = True

    # act
    service.skip_task(task=task, is_returned=is_returned)

    # assert
    task.refresh_from_db()
    assert task.status == TaskStatus.PENDING
    end_delay_task_mock.assert_called_once_with(task)
    prepare_task_fields_mock.assert_called_once_with(task)
    task_skip_event_mock.assert_called_once_with(task)
    task_skip_mock.assert_called_once_with(task=task)
    task_skip_no_performers_event_mock.assert_not_called()
    task_skip_no_performers_mock.assert_not_called()
    start_prev_tasks_mock.assert_called_once_with(task)
    start_next_tasks_mock.assert_not_called()


def test_skip_task__returned_parents_not_restarted__skip(mocker):

    """ Return to the task, the return goes on to the parent
        but the parent stays completed (its other branch
        is in progress): the task becomes skipped so the next
        tasks do not start it, the next tasks are not started """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner, active_task_number=2)
    task = workflow.tasks.get(number=2)
    end_delay_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._end_delay_task',
    )
    prepare_task_fields_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._prepare_task_fields',
    )
    task_skip_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.task_skip_event',
    )
    task_skip_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.task_skip',
    )
    task_skip_no_performers_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.task_skip_no_performers_event',
    )
    task_skip_no_performers_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.task_skip_no_performers',
    )
    start_prev_tasks_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._start_prev_tasks',
    )
    start_next_tasks_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._start_next_tasks',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)
    is_returned = True

    # act
    service.skip_task(task=task, is_returned=is_returned)

    # assert
    task.refresh_from_db()
    assert task.status == TaskStatus.SKIPPED
    end_delay_task_mock.assert_called_once_with(task)
    prepare_task_fields_mock.assert_called_once_with(task)
    task_skip_event_mock.assert_called_once_with(task)
    task_skip_mock.assert_called_once_with(task=task)
    task_skip_no_performers_event_mock.assert_not_called()
    task_skip_no_performers_mock.assert_not_called()
    start_prev_tasks_mock.assert_called_once_with(task)
    start_next_tasks_mock.assert_not_called()


def test__task_is_skipped__returned_skip_on_return__true(mocker):

    """ Return to the task with "skip on return" enabled
        and performers: the task is skipped, the "skip for starter"
        rule is not checked """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=1)
    task.skip_on_return = True
    task.save(update_fields=['skip_on_return'])
    performers_users = [{'id': owner.id}]
    is_returned = True
    is_task_skipped_for_starter_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._is_task_skipped_for_starter',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    result = service._task_is_skipped(
        task=task,
        performers_users=performers_users,
        is_returned=is_returned,
    )

    # assert
    assert result is True
    is_task_skipped_for_starter_mock.assert_not_called()


def test__task_is_skipped__returned_no_performers_skip_on_return__true(
    mocker,
):

    """ Return to the task with "skip on return" enabled
        and without performers: the task is skipped by "skip on
        return" first, the "skip for starter" rule is not checked """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=1)
    task.skip_on_return = True
    task.save(update_fields=['skip_on_return'])
    performers_users = []
    is_returned = True
    is_task_skipped_for_starter_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._is_task_skipped_for_starter',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    result = service._task_is_skipped(
        task=task,
        performers_users=performers_users,
        is_returned=is_returned,
    )

    # assert
    assert result is True
    is_task_skipped_for_starter_mock.assert_not_called()


def test__task_is_skipped__not_returned_skip_on_return__false(mocker):

    """ Normal workflow run, the task has "skip on return" enabled
        and performers: "skip on return" applies only on return,
        so the task is not skipped """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=1)
    task.skip_on_return = True
    task.save(update_fields=['skip_on_return'])
    performers_users = [{'id': owner.id}]
    is_returned = False
    is_task_skipped_for_starter_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._is_task_skipped_for_starter',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    result = service._task_is_skipped(
        task=task,
        performers_users=performers_users,
        is_returned=is_returned,
    )

    # assert
    assert result is False
    is_task_skipped_for_starter_mock.assert_not_called()


def test__task_is_skipped__returned_not_skip_on_return__false(mocker):

    """ Return to the task without "skip on return" and
        "skip for starter", the task has performers:
        the task is not skipped """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=1)
    performers_users = [{'id': owner.id}]
    is_returned = True
    is_task_skipped_for_starter_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._is_task_skipped_for_starter',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    result = service._task_is_skipped(
        task=task,
        performers_users=performers_users,
        is_returned=is_returned,
    )

    # assert
    assert result is False
    is_task_skipped_for_starter_mock.assert_not_called()


def test__task_is_skipped__no_performers__true(mocker):

    """ Normal workflow run, the task has no performers
        and "skip for starter" enabled: the task is skipped because
        of no performers, the "skip for starter" rule is not checked """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=1)
    task.skip_for_starter = True
    task.save(update_fields=['skip_for_starter'])
    performers_users = []
    is_returned = False
    is_task_skipped_for_starter_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._is_task_skipped_for_starter',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    result = service._task_is_skipped(
        task=task,
        performers_users=performers_users,
        is_returned=is_returned,
    )

    # assert
    assert result is True
    is_task_skipped_for_starter_mock.assert_not_called()


def test__task_is_skipped__skip_for_starter__true(mocker):

    """ Normal workflow run, the task has "skip for starter"
        enabled and the workflow starter is its only performer:
        the starter rule is checked with the performers ids
        and the task is skipped """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=1)
    task.skip_for_starter = True
    task.save(update_fields=['skip_for_starter'])
    performers_users = [{'id': owner.id}]
    is_returned = False
    is_task_skipped_for_starter_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._is_task_skipped_for_starter',
        return_value=True,
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    result = service._task_is_skipped(
        task=task,
        performers_users=performers_users,
        is_returned=is_returned,
    )

    # assert
    assert result is True
    is_task_skipped_for_starter_mock.assert_called_once_with(
        task=task,
        performers_user_ids={owner.id},
    )


def test__task_is_skipped__skip_for_starter_not_skipped__false(mocker):

    """ Normal workflow run, the task has "skip for starter"
        enabled, besides the starter there is another performer:
        the starter rule is checked with all performers ids,
        it does not pass and the task is not skipped """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    user = create_test_not_admin(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=1)
    task.skip_for_starter = True
    task.save(update_fields=['skip_for_starter'])
    performers_users = [{'id': owner.id}, {'id': user.id}]
    is_returned = False
    is_task_skipped_for_starter_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._is_task_skipped_for_starter',
        return_value=False,
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    result = service._task_is_skipped(
        task=task,
        performers_users=performers_users,
        is_returned=is_returned,
    )

    # assert
    assert result is False
    is_task_skipped_for_starter_mock.assert_called_once_with(
        task=task,
        performers_user_ids={owner.id, user.id},
    )


def test__task_is_skipped__skip_for_starter_external__false(mocker):

    """ External workflow (started by a guest), the task has
        "skip for starter" enabled: the rule does not apply
        to external workflows, it is not checked
        and the task is not skipped """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner, is_external=True)
    task = workflow.tasks.get(number=1)
    task.skip_for_starter = True
    task.save(update_fields=['skip_for_starter'])
    performers_users = [{'id': owner.id}]
    is_returned = False
    is_task_skipped_for_starter_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._is_task_skipped_for_starter',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    result = service._task_is_skipped(
        task=task,
        performers_users=performers_users,
        is_returned=is_returned,
    )

    # assert
    assert result is False
    is_task_skipped_for_starter_mock.assert_not_called()


def test__resolve_start_action__not_start_action__return_action(mocker):

    """ The condition action is not "start task" (end workflow):
        the action is returned as is with the passed by_condition,
        the task is not prepared and not checked for skip """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=1)
    prepare_task_fields_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._prepare_task_fields',
    )
    prepare_task_performers_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._prepare_task_performers',
    )
    task_is_skipped_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._task_is_skipped',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)
    action_method = service.end_process
    by_condition = True

    # act
    result = service._resolve_start_action(
        task=task,
        action_method=action_method,
        by_condition=by_condition,
    )

    # assert
    assert result == (action_method, {'by_condition': by_condition})
    prepare_task_fields_mock.assert_not_called()
    prepare_task_performers_mock.assert_not_called()
    task_is_skipped_mock.assert_not_called()


def test__resolve_start_action__start_not_skipped__return_start(mocker):

    """ The condition action is "start task" out of return
        and no skip reason is found: the fields and performers
        are prepared, the skip check gets is_returned=False,
        "start task" is returned with the passed by_condition """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=1)
    performers_users = [{'id': owner.id}]
    prepare_task_fields_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._prepare_task_fields',
    )
    prepare_task_performers_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._prepare_task_performers',
        return_value=performers_users,
    )
    task_is_skipped_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._task_is_skipped',
        return_value=False,
    )
    service = WorkflowActionService(user=owner, workflow=workflow)
    action_method = service.start_task
    by_condition = True

    # act
    result = service._resolve_start_action(
        task=task,
        action_method=action_method,
        by_condition=by_condition,
    )

    # assert
    assert result == (action_method, {'by_condition': by_condition})
    prepare_task_fields_mock.assert_called_once_with(task)
    prepare_task_performers_mock.assert_called_once_with(task)
    task_is_skipped_mock.assert_called_once_with(
        task=task,
        performers_users=performers_users,
        is_returned=False,
    )


def test__resolve_start_action__returned__pass_is_returned(mocker):

    """ The condition action is "start task" on return
        and no skip reason is found: the skip check gets
        is_returned=True, "start task" is returned
        with the passed by_condition """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=1)
    performers_users = [{'id': owner.id}]
    prepare_task_fields_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._prepare_task_fields',
    )
    prepare_task_performers_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._prepare_task_performers',
        return_value=performers_users,
    )
    task_is_skipped_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._task_is_skipped',
        return_value=False,
    )
    service = WorkflowActionService(user=owner, workflow=workflow)
    action_method = service.start_task
    by_condition = False
    is_returned = True

    # act
    result = service._resolve_start_action(
        task=task,
        action_method=action_method,
        by_condition=by_condition,
        is_returned=is_returned,
    )

    # assert
    assert result == (action_method, {'by_condition': by_condition})
    prepare_task_fields_mock.assert_called_once_with(task)
    prepare_task_performers_mock.assert_called_once_with(task)
    task_is_skipped_mock.assert_called_once_with(
        task=task,
        performers_users=performers_users,
        is_returned=is_returned,
    )


def test__resolve_start_action__start_skipped__return_skip(mocker):

    """ The condition action is "start task", the task has
        performers but a skip reason is found: "skip task"
        is returned instead with by_condition=False,
        performers=True and task_prepared=True """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=1)
    performers_users = [{'id': owner.id}]
    prepare_task_fields_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._prepare_task_fields',
    )
    prepare_task_performers_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._prepare_task_performers',
        return_value=performers_users,
    )
    task_is_skipped_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._task_is_skipped',
        return_value=True,
    )
    service = WorkflowActionService(user=owner, workflow=workflow)
    action_method = service.start_task
    by_condition = True

    # act
    result = service._resolve_start_action(
        task=task,
        action_method=action_method,
        by_condition=by_condition,
    )

    # assert
    assert result == (
        service.skip_task,
        {
            'by_condition': False,
            'performers': True,
            'task_prepared': True,
        },
    )
    prepare_task_fields_mock.assert_called_once_with(task)
    prepare_task_performers_mock.assert_called_once_with(task)
    task_is_skipped_mock.assert_called_once_with(
        task=task,
        performers_users=performers_users,
        is_returned=False,
    )


def test__resolve_start_action__skipped_no_performers__performers_false(
    mocker,
):

    """ The condition action is "start task", the task has
        no performers and is skipped: "skip task" is returned
        with performers=False to write the "skipped, no performers"
        event, by_condition=False and task_prepared=True """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=1)
    performers_users = []
    prepare_task_fields_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._prepare_task_fields',
    )
    prepare_task_performers_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._prepare_task_performers',
        return_value=performers_users,
    )
    task_is_skipped_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._task_is_skipped',
        return_value=True,
    )
    service = WorkflowActionService(user=owner, workflow=workflow)
    action_method = service.start_task
    by_condition = True

    # act
    result = service._resolve_start_action(
        task=task,
        action_method=action_method,
        by_condition=by_condition,
    )

    # assert
    assert result == (
        service.skip_task,
        {
            'by_condition': False,
            'performers': False,
            'task_prepared': True,
        },
    )
    prepare_task_fields_mock.assert_called_once_with(task)
    prepare_task_performers_mock.assert_called_once_with(task)
    task_is_skipped_mock.assert_called_once_with(
        task=task,
        performers_users=performers_users,
        is_returned=False,
    )


def test__prepare_task_fields__user__insert_fields_values(mocker):

    """ The service has a user: the workflow fields values
        are inserted into the task on behalf of the user """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=2)
    fields_values = {'field-1': 'value'}
    get_fields_markdown_values_mock = mocker.patch(
        'src.processes.models.workflows.workflow.Workflow'
        '.get_fields_markdown_values',
        return_value=fields_values,
    )
    task_service_init_mock = mocker.patch.object(
        TaskService,
        attribute='__init__',
        return_value=None,
    )
    insert_fields_values_mock = mocker.patch(
        'src.processes.services.tasks.task.TaskService.insert_fields_values',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    service._prepare_task_fields(task)

    # assert
    get_fields_markdown_values_mock.assert_called_once_with()
    task_service_init_mock.assert_called_once_with(instance=task, user=owner)
    insert_fields_values_mock.assert_called_once_with(
        fields_values=fields_values,
    )


def test__prepare_task_fields__no_user__insert_by_account_owner(mocker):

    """ The service user is unset: the workflow fields values
        are inserted on behalf of the account owner """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    user = create_test_admin(account=account)
    workflow = create_test_workflow(user=user)
    task = workflow.tasks.get(number=2)
    fields_values = {'field-1': 'value'}
    get_fields_markdown_values_mock = mocker.patch(
        'src.processes.models.workflows.workflow.Workflow'
        '.get_fields_markdown_values',
        return_value=fields_values,
    )
    task_service_init_mock = mocker.patch.object(
        TaskService,
        attribute='__init__',
        return_value=None,
    )
    insert_fields_values_mock = mocker.patch(
        'src.processes.services.tasks.task.TaskService.insert_fields_values',
    )
    service = WorkflowActionService(user=user, workflow=workflow)
    service.user = None

    # act
    service._prepare_task_fields(task)

    # assert
    get_fields_markdown_values_mock.assert_called_once_with()
    task_service_init_mock.assert_called_once_with(instance=task, user=owner)
    insert_fields_values_mock.assert_called_once_with(
        fields_values=fields_values,
    )


def test__prepare_task_performers__user__return_performers(mocker):

    """ The service has a user: the task performers are restored,
        restricted permissions are reassigned on behalf of the user
        and the task performers users are returned """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=2)
    performers_users = [{'id': owner.id}]
    update_performers_mock = mocker.patch(
        'src.processes.models.workflows.task.Task.update_performers',
    )
    reassign_restricted_permissions_for_task_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'reassign_restricted_permissions_for_task',
    )
    get_all_performers_users_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._get_all_performers_users',
        return_value=performers_users,
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    result = service._prepare_task_performers(task)

    # assert
    assert result == performers_users
    update_performers_mock.assert_called_once_with(restore_performers=True)
    reassign_restricted_permissions_for_task_mock.assert_called_once_with(
        task=task,
        user=owner,
    )
    get_all_performers_users_mock.assert_called_once_with(task)


def test__prepare_task_performers__no_user__reassign_by_account_owner(
    mocker,
):

    """ The service user is unset: restricted permissions
        are reassigned on behalf of the account owner
        and the task performers users are returned """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    user = create_test_admin(account=account)
    workflow = create_test_workflow(user=user)
    task = workflow.tasks.get(number=2)
    performers_users = [{'id': user.id}]
    update_performers_mock = mocker.patch(
        'src.processes.models.workflows.task.Task.update_performers',
    )
    reassign_restricted_permissions_for_task_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'reassign_restricted_permissions_for_task',
    )
    get_all_performers_users_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._get_all_performers_users',
        return_value=performers_users,
    )
    service = WorkflowActionService(user=user, workflow=workflow)
    service.user = None

    # act
    result = service._prepare_task_performers(task)

    # assert
    assert result == performers_users
    update_performers_mock.assert_called_once_with(restore_performers=True)
    reassign_restricted_permissions_for_task_mock.assert_called_once_with(
        task=task,
        user=owner,
    )
    get_all_performers_users_mock.assert_called_once_with(task)


def test_continue_task__ok(mocker):

    """ Task started, performers notified about the new task """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    user = create_test_not_admin(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=1)
    TaskPerformer.objects.create(
        task_id=task.id,
        user_id=user.id,
    )
    current_date = timezone.now()
    mocker.patch(
        'src.processes.services.workflow_action.timezone.now',
        return_value=current_date,
    )
    task_service_init_mock = mocker.patch.object(
        TaskService,
        attribute='__init__',
        return_value=None,
    )
    partial_update_mock = mocker.patch(
        'src.processes.services.tasks.task.TaskService.partial_update',
    )
    set_due_date_from_template_mock = mocker.patch(
        'src.processes.services.tasks.task.TaskService'
        '.set_due_date_from_template',
    )
    task_started_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.task_started_event',
    )
    task_start_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.task_start',
    )
    send_new_task_notification_mock = mocker.patch(
        'src.notifications.tasks.send_new_task_notification.delay',
    )
    send_new_task_websocket_mock = mocker.patch(
        'src.notifications.tasks.send_new_task_websocket.delay',
    )
    delete_task_guest_cache_mock = mocker.patch(
        'src.processes.services.workflow_action.GuestJWTAuthService'
        '.delete_task_guest_cache',
    )
    start_next_tasks_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._start_next_tasks',
    )
    end_delay_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._end_delay_task',
    )
    complete_task_for_starter_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._complete_task_for_starter',
    )
    skip_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.skip_task',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)
    is_returned = False

    # act
    service.continue_task(task=task)

    # assert
    end_delay_task_mock.assert_called_once_with(task)
    complete_task_for_starter_mock.assert_not_called()
    skip_task_mock.assert_not_called()
    task_service_init_mock.assert_called_once_with(instance=task, user=owner)
    partial_update_mock.assert_called_once_with(
        is_urgent=False,
        date_completed=None,
        status=TaskStatus.ACTIVE,
        date_started=current_date,
        force_save=True,
    )
    set_due_date_from_template_mock.assert_called_once_with()
    task_started_event_mock.assert_not_called()
    task_start_mock.assert_not_called()
    send_new_task_notification_mock.assert_called_once_with(
        logging=account.log_api_requests,
        account_id=account.id,
        recipients=[
            (user.id, user.email, True),
        ],
        task_id=task.id,
        task_name=task.name,
        task_data=task.get_data_for_list(),
        task_description=task.description,
        workflow_name=workflow.name,
        template_name=workflow.get_template_name(),
        workflow_starter_name=owner.name,
        workflow_starter_photo=owner.photo,
        due_date_timestamp=None,
        logo_lg=account.logo_lg,
        is_returned=is_returned,
    )
    send_new_task_websocket_mock.assert_called_once_with(
        logging=account.log_api_requests,
        task_id=task.id,
        recipients=[
            (owner.id, owner.email, True),
            (user.id, user.email, True),
        ],
        account_id=account.id,
        task_data=task.get_data_for_list(),
    )
    delete_task_guest_cache_mock.assert_called_once_with(
        task_id=workflow.tasks.get(number=2).id,
    )
    start_next_tasks_mock.assert_called_once_with()


def test_continue_task__skip_require_all__autocomplete(mocker):

    """ Skip for starter with completion by all: completed for starter """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    user = create_test_not_admin(account=account)
    workflow = create_test_workflow(user=owner)
    workflow.workflow_starter = owner
    workflow.save(update_fields=['workflow_starter'])
    task = workflow.tasks.get(number=1)
    task.skip_for_starter = True
    task.require_completion_by_all = True
    task.save(update_fields=['skip_for_starter', 'require_completion_by_all'])
    TaskPerformer.objects.create(
        task_id=task.id,
        user_id=user.id,
    )

    current_date = timezone.now()
    mocker.patch(
        'src.processes.services.workflow_action.timezone.now',
        return_value=current_date,
    )
    task_service_init_mock = mocker.patch.object(
        TaskService,
        attribute='__init__',
        return_value=None,
    )
    partial_update_mock = mocker.patch(
        'src.processes.services.tasks.task.TaskService.partial_update',
    )
    set_due_date_from_template_mock = mocker.patch(
        'src.processes.services.tasks.task.TaskService'
        '.set_due_date_from_template',
    )
    task_started_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.task_started_event',
    )
    task_start_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.task_start',
    )
    send_new_task_notification_mock = mocker.patch(
        'src.notifications.tasks.send_new_task_notification.delay',
    )
    send_new_task_websocket_mock = mocker.patch(
        'src.notifications.tasks.send_new_task_websocket.delay',
    )
    delete_task_guest_cache_mock = mocker.patch(
        'src.processes.services.workflow_action.GuestJWTAuthService'
        '.delete_task_guest_cache',
    )
    start_next_tasks_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._start_next_tasks',
    )
    complete_task_for_starter_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._complete_task_for_starter',
    )
    end_delay_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._end_delay_task',
    )
    skip_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.skip_task',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)
    is_returned = False
    ws_recipient_owner = (owner.id, owner.email, True)
    ws_recipient_user = (user.id, user.email, True)
    if owner.id < user.id:
        ws_recipients = [ws_recipient_owner, ws_recipient_user]
    else:
        ws_recipients = [ws_recipient_user, ws_recipient_owner]

    # act
    service.continue_task(task=task)

    # assert
    end_delay_task_mock.assert_called_once_with(task)
    skip_task_mock.assert_not_called()
    task_service_init_mock.assert_called_once_with(instance=task, user=owner)
    partial_update_mock.assert_called_once_with(
        is_urgent=False,
        date_completed=None,
        status=TaskStatus.ACTIVE,
        date_started=current_date,
        force_save=True,
    )
    set_due_date_from_template_mock.assert_called_once_with()
    task_started_event_mock.assert_not_called()
    task_start_mock.assert_not_called()
    complete_task_for_starter_mock.assert_called_once_with(task=task)

    send_new_task_notification_mock.assert_called_once_with(
        logging=account.log_api_requests,
        account_id=account.id,
        recipients=[
            (user.id, user.email, True),
        ],
        task_id=task.id,
        task_name=task.name,
        task_data=task.get_data_for_list(),
        task_description=task.description,
        workflow_name=workflow.name,
        template_name=workflow.get_template_name(),
        workflow_starter_name=owner.name,
        workflow_starter_photo=owner.photo,
        due_date_timestamp=None,
        logo_lg=account.logo_lg,
        is_returned=is_returned,
    )
    send_new_task_websocket_mock.assert_called_once_with(
        logging=account.log_api_requests,
        task_id=task.id,
        recipients=ws_recipients,
        account_id=account.id,
        task_data=task.get_data_for_list(),
    )
    delete_task_guest_cache_mock.assert_called_once_with(
        task_id=workflow.tasks.get(number=2).id,
    )
    start_next_tasks_mock.assert_called_once_with()


def test_continue_task__skip_for_starter_can_be_completed__skip_task(mocker):

    """ Normal workflow run, the task has "skip for starter"
        and "require completion by all", after the starter
        completion the task can be completed: the task is skipped
        as already prepared, it is not announced to the performers
        and the next tasks are not started here """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=1)
    task.skip_for_starter = True
    task.require_completion_by_all = True
    task.save(update_fields=['skip_for_starter', 'require_completion_by_all'])
    current_date = timezone.now()
    mocker.patch(
        'src.processes.services.workflow_action.timezone.now',
        return_value=current_date,
    )
    task_service_init_mock = mocker.patch.object(
        TaskService,
        attribute='__init__',
        return_value=None,
    )
    partial_update_mock = mocker.patch(
        'src.processes.services.tasks.task.TaskService.partial_update',
    )
    set_due_date_from_template_mock = mocker.patch(
        'src.processes.services.tasks.task.TaskService'
        '.set_due_date_from_template',
    )
    end_delay_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._end_delay_task',
    )
    complete_task_for_starter_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._complete_task_for_starter',
    )
    can_be_completed_mock = mocker.patch(
        'src.processes.models.workflows.task.Task.can_be_completed',
        return_value=True,
    )
    skip_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.skip_task',
    )
    task_started_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.task_started_event',
    )
    task_start_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.task_start',
    )
    send_new_task_notification_mock = mocker.patch(
        'src.processes.services.workflow_action.send_new_task_notification'
        '.delay',
    )
    send_new_task_websocket_mock = mocker.patch(
        'src.processes.services.workflow_action.send_new_task_websocket'
        '.delay',
    )
    delete_task_guest_cache_mock = mocker.patch(
        'src.processes.services.workflow_action.GuestJWTAuthService'
        '.delete_task_guest_cache',
    )
    start_next_tasks_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._start_next_tasks',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)
    is_returned = False

    # act
    service.continue_task(task=task, is_returned=is_returned)

    # assert
    end_delay_task_mock.assert_called_once_with(task)
    task_service_init_mock.assert_called_once_with(instance=task, user=owner)
    partial_update_mock.assert_called_once_with(
        is_urgent=False,
        date_completed=None,
        status=TaskStatus.ACTIVE,
        date_started=current_date,
        force_save=True,
    )
    set_due_date_from_template_mock.assert_called_once_with()
    complete_task_for_starter_mock.assert_called_once_with(task=task)
    can_be_completed_mock.assert_called_once_with()
    skip_task_mock.assert_called_once_with(
        task=task,
        is_returned=is_returned,
        task_prepared=True,
    )
    task_started_event_mock.assert_not_called()
    task_start_mock.assert_not_called()
    send_new_task_notification_mock.assert_not_called()
    send_new_task_websocket_mock.assert_not_called()
    delete_task_guest_cache_mock.assert_not_called()
    start_next_tasks_mock.assert_not_called()


def test_continue_task__returned_skip_for_starter__skip_task_returned(
    mocker,
):

    """ Return to the task with "skip for starter"
        and "require completion by all", after the starter
        completion the task can be completed: the task is skipped
        in return mode as already prepared, it is not announced
        to the performers """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=1)
    task.skip_for_starter = True
    task.require_completion_by_all = True
    task.save(update_fields=['skip_for_starter', 'require_completion_by_all'])
    current_date = timezone.now()
    mocker.patch(
        'src.processes.services.workflow_action.timezone.now',
        return_value=current_date,
    )
    task_service_init_mock = mocker.patch.object(
        TaskService,
        attribute='__init__',
        return_value=None,
    )
    partial_update_mock = mocker.patch(
        'src.processes.services.tasks.task.TaskService.partial_update',
    )
    set_due_date_from_template_mock = mocker.patch(
        'src.processes.services.tasks.task.TaskService'
        '.set_due_date_from_template',
    )
    end_delay_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._end_delay_task',
    )
    complete_task_for_starter_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._complete_task_for_starter',
    )
    can_be_completed_mock = mocker.patch(
        'src.processes.models.workflows.task.Task.can_be_completed',
        return_value=True,
    )
    skip_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.skip_task',
    )
    task_started_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.task_started_event',
    )
    task_start_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.task_start',
    )
    send_new_task_notification_mock = mocker.patch(
        'src.processes.services.workflow_action.send_new_task_notification'
        '.delay',
    )
    send_new_task_websocket_mock = mocker.patch(
        'src.processes.services.workflow_action.send_new_task_websocket'
        '.delay',
    )
    delete_task_guest_cache_mock = mocker.patch(
        'src.processes.services.workflow_action.GuestJWTAuthService'
        '.delete_task_guest_cache',
    )
    start_next_tasks_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._start_next_tasks',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)
    is_returned = True

    # act
    service.continue_task(task=task, is_returned=is_returned)

    # assert
    end_delay_task_mock.assert_called_once_with(task)
    task_service_init_mock.assert_called_once_with(instance=task, user=owner)
    partial_update_mock.assert_called_once_with(
        is_urgent=False,
        date_completed=None,
        status=TaskStatus.ACTIVE,
        date_started=current_date,
        force_save=True,
    )
    set_due_date_from_template_mock.assert_called_once_with()
    complete_task_for_starter_mock.assert_called_once_with(task=task)
    can_be_completed_mock.assert_called_once_with()
    skip_task_mock.assert_called_once_with(
        task=task,
        is_returned=is_returned,
        task_prepared=True,
    )
    task_started_event_mock.assert_not_called()
    task_start_mock.assert_not_called()
    send_new_task_notification_mock.assert_not_called()
    send_new_task_websocket_mock.assert_not_called()
    delete_task_guest_cache_mock.assert_not_called()
    start_next_tasks_mock.assert_not_called()


def test_continue_task__skip_for_starter_external__not_skip(mocker):

    """ External workflow, the task has "skip for starter"
        and "require completion by all" and can be completed:
        the starter is completed, but the task is not skipped
        because the rule does not apply to external workflows,
        the next tasks are started """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner, is_external=True)
    task = workflow.tasks.get(number=1)
    task.skip_for_starter = True
    task.require_completion_by_all = True
    task.save(update_fields=['skip_for_starter', 'require_completion_by_all'])
    current_date = timezone.now()
    mocker.patch(
        'src.processes.services.workflow_action.timezone.now',
        return_value=current_date,
    )
    task_service_init_mock = mocker.patch.object(
        TaskService,
        attribute='__init__',
        return_value=None,
    )
    partial_update_mock = mocker.patch(
        'src.processes.services.tasks.task.TaskService.partial_update',
    )
    set_due_date_from_template_mock = mocker.patch(
        'src.processes.services.tasks.task.TaskService'
        '.set_due_date_from_template',
    )
    end_delay_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._end_delay_task',
    )
    task_started_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.task_started_event',
    )
    task_start_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.task_start',
    )
    complete_task_for_starter_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._complete_task_for_starter',
    )
    can_be_completed_mock = mocker.patch(
        'src.processes.models.workflows.task.Task.can_be_completed',
        return_value=True,
    )
    skip_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.skip_task',
    )
    get_incompleted_performers_users_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._get_incompleted_performers_users',
        return_value=[],
    )
    send_new_task_notification_mock = mocker.patch(
        'src.processes.services.workflow_action.send_new_task_notification'
        '.delay',
    )
    send_new_task_websocket_mock = mocker.patch(
        'src.processes.services.workflow_action.send_new_task_websocket'
        '.delay',
    )
    delete_task_guest_cache_mock = mocker.patch(
        'src.processes.services.workflow_action.GuestJWTAuthService'
        '.delete_task_guest_cache',
    )
    start_next_tasks_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._start_next_tasks',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)
    is_returned = False

    # act
    service.continue_task(task=task, is_returned=is_returned)

    # assert
    end_delay_task_mock.assert_called_once_with(task)
    task_started_event_mock.assert_not_called()
    task_start_mock.assert_not_called()
    task_service_init_mock.assert_called_once_with(instance=task, user=owner)
    partial_update_mock.assert_called_once_with(
        is_urgent=False,
        date_completed=None,
        status=TaskStatus.ACTIVE,
        date_started=current_date,
        force_save=True,
    )
    set_due_date_from_template_mock.assert_called_once_with()
    complete_task_for_starter_mock.assert_called_once_with(task=task)
    can_be_completed_mock.assert_not_called()
    skip_task_mock.assert_not_called()
    get_incompleted_performers_users_mock.assert_called_once_with(task)
    send_new_task_notification_mock.assert_not_called()
    send_new_task_websocket_mock.assert_not_called()
    delete_task_guest_cache_mock.assert_called_once_with(
        task_id=workflow.tasks.get(number=2).id,
    )
    start_next_tasks_mock.assert_called_once_with()


def test_continue_task__skip_for_starter_not_rcba__not_skip(mocker):

    """ Normal workflow run, the task has "skip for starter"
        without "require completion by all": the starter
        is completed, but the task is not skipped,
        the next tasks are started """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=1)
    task.skip_for_starter = True
    task.require_completion_by_all = False
    task.save(update_fields=['skip_for_starter', 'require_completion_by_all'])
    current_date = timezone.now()
    mocker.patch(
        'src.processes.services.workflow_action.timezone.now',
        return_value=current_date,
    )
    task_service_init_mock = mocker.patch.object(
        TaskService,
        attribute='__init__',
        return_value=None,
    )
    partial_update_mock = mocker.patch(
        'src.processes.services.tasks.task.TaskService.partial_update',
    )
    set_due_date_from_template_mock = mocker.patch(
        'src.processes.services.tasks.task.TaskService'
        '.set_due_date_from_template',
    )
    end_delay_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._end_delay_task',
    )
    task_started_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.task_started_event',
    )
    task_start_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.task_start',
    )
    complete_task_for_starter_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._complete_task_for_starter',
    )
    can_be_completed_mock = mocker.patch(
        'src.processes.models.workflows.task.Task.can_be_completed',
        return_value=True,
    )
    skip_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.skip_task',
    )
    get_incompleted_performers_users_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._get_incompleted_performers_users',
        return_value=[],
    )
    send_new_task_notification_mock = mocker.patch(
        'src.processes.services.workflow_action.send_new_task_notification'
        '.delay',
    )
    send_new_task_websocket_mock = mocker.patch(
        'src.processes.services.workflow_action.send_new_task_websocket'
        '.delay',
    )
    delete_task_guest_cache_mock = mocker.patch(
        'src.processes.services.workflow_action.GuestJWTAuthService'
        '.delete_task_guest_cache',
    )
    start_next_tasks_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._start_next_tasks',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)
    is_returned = False

    # act
    service.continue_task(task=task, is_returned=is_returned)

    # assert
    end_delay_task_mock.assert_called_once_with(task)
    task_started_event_mock.assert_not_called()
    task_start_mock.assert_not_called()
    task_service_init_mock.assert_called_once_with(instance=task, user=owner)
    partial_update_mock.assert_called_once_with(
        is_urgent=False,
        date_completed=None,
        status=TaskStatus.ACTIVE,
        date_started=current_date,
        force_save=True,
    )
    set_due_date_from_template_mock.assert_called_once_with()
    complete_task_for_starter_mock.assert_called_once_with(task=task)
    can_be_completed_mock.assert_not_called()
    skip_task_mock.assert_not_called()
    get_incompleted_performers_users_mock.assert_called_once_with(task)
    send_new_task_notification_mock.assert_not_called()
    send_new_task_websocket_mock.assert_not_called()
    delete_task_guest_cache_mock.assert_called_once_with(
        task_id=workflow.tasks.get(number=2).id,
    )
    start_next_tasks_mock.assert_called_once_with()


def test_continue_task__delayed__end_delay(mocker):

    """ Delayed task: delay ended and task started """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=1)
    current_date = timezone.now()
    mocker.patch(
        'src.processes.services.workflow_action.timezone.now',
        return_value=current_date,
    )
    end_delay_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._end_delay_task',
    )
    complete_task_for_starter_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._complete_task_for_starter',
    )
    skip_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.skip_task',
    )
    task_service_init_mock = mocker.patch.object(
        TaskService,
        attribute='__init__',
        return_value=None,
    )
    partial_update_mock = mocker.patch(
        'src.processes.services.tasks.task.TaskService.partial_update',
    )
    set_due_date_from_template_mock = mocker.patch(
        'src.processes.services.tasks.task.TaskService'
        '.set_due_date_from_template',
    )
    task_started_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.task_started_event',
    )
    task_start_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.task_start',
    )
    send_new_task_notification_mock = mocker.patch(
        'src.notifications.tasks.send_new_task_notification.delay',
    )
    send_new_task_websocket_mock = mocker.patch(
        'src.notifications.tasks.send_new_task_websocket.delay',
    )
    delete_task_guest_cache_mock = mocker.patch(
        'src.processes.services.workflow_action.GuestJWTAuthService'
        '.delete_task_guest_cache',
    )
    start_next_tasks_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._start_next_tasks',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)
    is_returned = False

    # act
    service.continue_task(task=task, is_returned=is_returned)

    # assert
    end_delay_task_mock.assert_called_once_with(task)
    complete_task_for_starter_mock.assert_not_called()
    skip_task_mock.assert_not_called()
    task_started_event_mock.assert_not_called()
    task_start_mock.assert_not_called()
    task_service_init_mock.assert_called_once_with(instance=task, user=owner)
    partial_update_mock.assert_called_once_with(
        is_urgent=False,
        date_completed=None,
        status=TaskStatus.ACTIVE,
        date_started=current_date,
        force_save=True,
    )
    set_due_date_from_template_mock.assert_called_once_with()
    send_new_task_notification_mock.assert_not_called()
    send_new_task_websocket_mock.assert_called_once_with(
        logging=account.log_api_requests,
        task_id=task.id,
        recipients=[(owner.id, owner.email, True)],
        account_id=account.id,
        task_data=task.get_data_for_list(),
    )
    delete_task_guest_cache_mock.assert_called_once_with(
        task_id=workflow.tasks.get(number=2).id,
    )
    start_next_tasks_mock.assert_called_once_with()


def test_continue_task__second_start_task__not_create_started_event(mocker):

    """ Task started again: started event is not created """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=1)
    current_date = timezone.now()
    mocker.patch(
        'src.processes.services.workflow_action.timezone.now',
        return_value=current_date,
    )
    task_service_init_mock = mocker.patch.object(
        TaskService,
        attribute='__init__',
        return_value=None,
    )
    partial_update_mock = mocker.patch(
        'src.processes.services.tasks.task.TaskService.partial_update',
    )
    current_date = timezone.now()
    mocker.patch(
        'src.processes.services.workflow_action.timezone.now',
        return_value=current_date,
    )
    set_due_date_from_template_mock = mocker.patch(
        'src.processes.services.tasks.task.TaskService'
        '.set_due_date_from_template',
    )
    task_started_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.task_started_event',
    )
    task_start_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.task_start',
    )
    send_new_task_notification_mock = mocker.patch(
        'src.notifications.tasks.send_new_task_notification.delay',
    )
    send_new_task_websocket_mock = mocker.patch(
        'src.notifications.tasks.send_new_task_websocket.delay',
    )
    delete_task_guest_cache_mock = mocker.patch(
        'src.processes.services.workflow_action.GuestJWTAuthService'
        '.delete_task_guest_cache',
    )
    start_next_tasks_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._start_next_tasks',
    )
    end_delay_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._end_delay_task',
    )
    complete_task_for_starter_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._complete_task_for_starter',
    )
    skip_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.skip_task',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)
    is_returned = False

    # act
    service.continue_task(task=task, is_returned=is_returned)

    # assert
    end_delay_task_mock.assert_called_once_with(task)
    complete_task_for_starter_mock.assert_not_called()
    skip_task_mock.assert_not_called()
    task_started_event_mock.assert_not_called()
    task_start_mock.assert_not_called()
    task_service_init_mock.assert_called_once_with(instance=task, user=owner)
    partial_update_mock.assert_called_once_with(
        is_urgent=False,
        date_completed=None,
        status=TaskStatus.ACTIVE,
        date_started=current_date,
        force_save=True,
    )
    set_due_date_from_template_mock.assert_called_once_with()
    send_new_task_notification_mock.assert_not_called()
    send_new_task_websocket_mock.assert_called_once_with(
        logging=account.log_api_requests,
        task_id=task.id,
        recipients=[(owner.id, owner.email, True)],
        account_id=account.id,
        task_data=task.get_data_for_list(),
    )
    delete_task_guest_cache_mock.assert_called_once_with(
        task_id=workflow.tasks.get(number=2).id,
    )
    start_next_tasks_mock.assert_called_once_with()


def test_continue_task__first_start_task__create_started_event(mocker):

    """ Task started first time: started event is created """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner, tasks_count=2)
    task = workflow.tasks.get(number=2)
    task_service_init_mock = mocker.patch.object(
        TaskService,
        attribute='__init__',
        return_value=None,
    )
    partial_update_mock = mocker.patch(
        'src.processes.services.tasks.task.TaskService.partial_update',
    )
    current_date = timezone.now()
    mocker.patch(
        'src.processes.services.workflow_action.timezone.now',
        return_value=current_date,
    )
    set_due_date_from_template_mock = mocker.patch(
        'src.processes.services.tasks.task.TaskService'
        '.set_due_date_from_template',
    )
    task_started_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.task_started_event',
    )
    task_start_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.task_start',
    )
    send_new_task_notification_mock = mocker.patch(
        'src.notifications.tasks.send_new_task_notification.delay',
    )
    send_new_task_websocket_mock = mocker.patch(
        'src.notifications.tasks.send_new_task_websocket.delay',
    )
    delete_task_guest_cache_mock = mocker.patch(
        'src.processes.services.workflow_action.GuestJWTAuthService'
        '.delete_task_guest_cache',
    )
    start_next_tasks_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._start_next_tasks',
    )
    end_delay_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._end_delay_task',
    )
    complete_task_for_starter_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._complete_task_for_starter',
    )
    skip_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.skip_task',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)
    is_returned = False

    # act
    service.continue_task(task=task, is_returned=is_returned)

    # assert
    end_delay_task_mock.assert_called_once_with(task)
    complete_task_for_starter_mock.assert_not_called()
    skip_task_mock.assert_not_called()
    task_started_event_mock.assert_called_once_with(task)
    task_start_mock.assert_called_once_with(task=task)
    task_service_init_mock.assert_called_once_with(instance=task, user=owner)
    partial_update_mock.assert_called_once_with(
        is_urgent=False,
        date_completed=None,
        status=TaskStatus.ACTIVE,
        date_started=current_date,
        force_save=True,
    )
    set_due_date_from_template_mock.assert_called_once_with()
    task_data = task.get_data_for_list()
    send_new_task_notification_mock.assert_called_once_with(
        logging=account.log_api_requests,
        account_id=account.id,
        recipients=[(owner.id, owner.email, True)],
        task_id=task.id,
        task_name=task.name,
        task_data=task_data,
        task_description=task.description,
        workflow_name=workflow.name,
        template_name=workflow.get_template_name(),
        workflow_starter_name=owner.name,
        workflow_starter_photo=owner.photo,
        due_date_timestamp=None,
        logo_lg=account.logo_lg,
        is_returned=is_returned,
    )
    send_new_task_websocket_mock.assert_called_once_with(
        logging=account.log_api_requests,
        task_id=task.id,
        recipients=[(owner.id, owner.email, True)],
        account_id=account.id,
        task_data=task_data,
    )
    delete_task_guest_cache_mock.assert_not_called()
    start_next_tasks_mock.assert_called_once_with()


def test_continue_task__is_returned_completed__send_removed_sync(
    mocker,
):

    """ Returned completed task: removed notification sent """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=1)
    task.status = TaskStatus.COMPLETED
    task.date_completed = timezone.now()
    task.save()
    TaskPerformer.objects.filter(task=task).update(
        is_completed=True,
        date_completed=timezone.now(),
    )
    current_date = timezone.now()
    mocker.patch(
        'src.processes.services.workflow_action.timezone.now',
        return_value=current_date,
    )
    task_service_init_mock = mocker.patch.object(
        TaskService,
        attribute='__init__',
        return_value=None,
    )
    partial_update_mock = mocker.patch(
        'src.processes.services.tasks.task.TaskService.partial_update',
    )
    set_due_date_mock = mocker.patch(
        'src.processes.services.tasks.task.TaskService'
        '.set_due_date_from_template',
    )
    task_started_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.task_started_event',
    )
    task_start_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.task_start',
    )
    send_new_task_notification_mock = mocker.patch(
        'src.notifications.tasks.send_new_task_notification.delay',
    )
    send_new_task_websocket_mock = mocker.patch(
        'src.notifications.tasks.send_new_task_websocket.delay',
    )
    delete_task_guest_cache_mock = mocker.patch(
        'src.processes.services.workflow_action.GuestJWTAuthService'
        '.delete_task_guest_cache',
    )
    start_next_tasks_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._start_next_tasks',
    )
    send_deleted_mock = mocker.patch.object(
        WorkflowActionService,
        '_send_task_deleted',
    )
    end_delay_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._end_delay_task',
    )
    complete_task_for_starter_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._complete_task_for_starter',
    )
    skip_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.skip_task',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    service.continue_task(task=task, is_returned=True)

    # assert
    end_delay_task_mock.assert_called_once_with(task)
    complete_task_for_starter_mock.assert_not_called()
    skip_task_mock.assert_not_called()
    task_service_init_mock.assert_called_once_with(instance=task, user=owner)
    partial_update_mock.assert_called_once_with(
        is_urgent=False,
        date_completed=None,
        status=TaskStatus.ACTIVE,
        date_started=current_date,
        force_save=True,
    )
    set_due_date_mock.assert_called_once_with()
    task_started_event_mock.assert_called_once_with(task)
    task_start_mock.assert_called_once_with(task=task)
    assert send_new_task_notification_mock.call_count == 1
    assert send_new_task_websocket_mock.call_count == 1
    delete_task_guest_cache_mock.assert_called_once_with(
        task_id=workflow.tasks.get(number=2).id,
    )
    start_next_tasks_mock.assert_not_called()
    send_deleted_mock.assert_called_once_with(task)


def test_continue_task__completed_not_returned__no_removed_notification(
    mocker,
):

    """ Completed task not returned: removed notification is not sent """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=1)
    task.status = TaskStatus.COMPLETED
    task.date_completed = timezone.now()
    task.save()
    current_date = timezone.now()
    mocker.patch(
        'src.processes.services.workflow_action.timezone.now',
        return_value=current_date,
    )
    task_service_init_mock = mocker.patch.object(
        TaskService,
        attribute='__init__',
        return_value=None,
    )
    partial_update_mock = mocker.patch(
        'src.processes.services.tasks.task.TaskService.partial_update',
    )
    set_due_date_mock = mocker.patch(
        'src.processes.services.tasks.task.TaskService'
        '.set_due_date_from_template',
    )
    task_started_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.task_started_event',
    )
    task_start_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.task_start',
    )
    send_new_task_notification_mock = mocker.patch(
        'src.notifications.tasks.send_new_task_notification.delay',
    )
    send_new_task_websocket_mock = mocker.patch(
        'src.notifications.tasks.send_new_task_websocket.delay',
    )
    delete_task_guest_cache_mock = mocker.patch(
        'src.processes.services.workflow_action.GuestJWTAuthService'
        '.delete_task_guest_cache',
    )
    start_next_tasks_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._start_next_tasks',
    )
    send_removed_mock = mocker.patch(
        'src.processes.services.workflow_action'
        '.send_task_deleted_notification.delay',
    )
    end_delay_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._end_delay_task',
    )
    complete_task_for_starter_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._complete_task_for_starter',
    )
    skip_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.skip_task',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    service.continue_task(task=task, is_returned=False)

    # assert
    end_delay_task_mock.assert_called_once_with(task)
    complete_task_for_starter_mock.assert_not_called()
    skip_task_mock.assert_not_called()
    task_service_init_mock.assert_called_once_with(instance=task, user=owner)
    partial_update_mock.assert_called_once_with(
        is_urgent=False,
        date_completed=None,
        status=TaskStatus.ACTIVE,
        date_started=current_date,
        force_save=True,
    )
    set_due_date_mock.assert_called_once_with()
    task_started_event_mock.assert_not_called()
    task_start_mock.assert_not_called()
    assert send_new_task_notification_mock.call_count == 0
    assert send_new_task_websocket_mock.call_count == 1
    delete_task_guest_cache_mock.assert_called_once_with(
        task_id=workflow.tasks.get(number=2).id,
    )
    start_next_tasks_mock.assert_called_once_with()
    send_removed_mock.assert_not_called()


def test_continue_task__is_returned_delayed__no_removed_notification(
    mocker,
):

    """ Returned delayed task: removed notification is not sent """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=1)
    task.status = TaskStatus.DELAYED
    task.save()
    current_date = timezone.now()
    mocker.patch(
        'src.processes.services.workflow_action.timezone.now',
        return_value=current_date,
    )
    task_service_init_mock = mocker.patch.object(
        TaskService,
        attribute='__init__',
        return_value=None,
    )
    partial_update_mock = mocker.patch(
        'src.processes.services.tasks.task.TaskService.partial_update',
    )
    set_due_date_mock = mocker.patch(
        'src.processes.services.tasks.task.TaskService'
        '.set_due_date_from_template',
    )
    task_started_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.task_started_event',
    )
    task_start_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.task_start',
    )
    send_new_task_notification_mock = mocker.patch(
        'src.notifications.tasks.send_new_task_notification.delay',
    )
    send_new_task_websocket_mock = mocker.patch(
        'src.notifications.tasks.send_new_task_websocket.delay',
    )
    delete_task_guest_cache_mock = mocker.patch(
        'src.processes.services.workflow_action.GuestJWTAuthService'
        '.delete_task_guest_cache',
    )
    start_next_tasks_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._start_next_tasks',
    )
    send_removed_mock = mocker.patch(
        'src.processes.services.workflow_action'
        '.send_task_deleted_notification.delay',
    )
    end_delay_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._end_delay_task',
    )
    complete_task_for_starter_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._complete_task_for_starter',
    )
    skip_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.skip_task',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    service.continue_task(task=task, is_returned=True)

    # assert
    end_delay_task_mock.assert_called_once_with(task)
    complete_task_for_starter_mock.assert_not_called()
    skip_task_mock.assert_not_called()
    task_service_init_mock.assert_called_once_with(instance=task, user=owner)
    partial_update_mock.assert_called_once_with(
        is_urgent=False,
        date_completed=None,
        status=TaskStatus.ACTIVE,
        date_started=current_date,
        force_save=True,
    )
    set_due_date_mock.assert_called_once_with()
    task_started_event_mock.assert_called_once_with(task)
    task_start_mock.assert_called_once_with(task=task)
    assert send_new_task_notification_mock.call_count == 1
    assert send_new_task_websocket_mock.call_count == 1
    delete_task_guest_cache_mock.assert_called_once_with(
        task_id=workflow.tasks.get(number=2).id,
    )
    start_next_tasks_mock.assert_not_called()
    send_removed_mock.assert_not_called()


def test_continue_task__root_task_wf_starter_and_user_performers__ok(mocker):

    """ Workflow starter can't receive email and push for a root tasks """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    user = create_test_admin(account=account)
    workflow = create_test_workflow(user=owner, tasks_count=2)
    task = workflow.tasks.get(number=1)
    TaskPerformer.objects.create(
        task_id=task.id,
        user_id=user.id,
    )
    task_service_init_mock = mocker.patch.object(
        TaskService,
        attribute='__init__',
        return_value=None,
    )
    partial_update_mock = mocker.patch(
        'src.processes.services.tasks.task.TaskService.partial_update',
    )
    current_date = timezone.now()
    mocker.patch(
        'src.processes.services.workflow_action.timezone.now',
        return_value=current_date,
    )
    set_due_date_from_template_mock = mocker.patch(
        'src.processes.services.tasks.task.TaskService'
        '.set_due_date_from_template',
    )
    task_started_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.task_started_event',
    )
    task_start_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.task_start',
    )
    send_new_task_notification_mock = mocker.patch(
        'src.notifications.tasks.send_new_task_notification.delay',
    )
    send_new_task_websocket_mock = mocker.patch(
        'src.notifications.tasks.send_new_task_websocket.delay',
    )
    delete_task_guest_cache_mock = mocker.patch(
        'src.processes.services.workflow_action.GuestJWTAuthService'
        '.delete_task_guest_cache',
    )
    start_next_tasks_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._start_next_tasks',
    )
    end_delay_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._end_delay_task',
    )
    complete_task_for_starter_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._complete_task_for_starter',
    )
    skip_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.skip_task',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)
    is_returned = False

    # act
    service.continue_task(task=task, is_returned=is_returned)

    # assert
    end_delay_task_mock.assert_called_once_with(task)
    complete_task_for_starter_mock.assert_not_called()
    skip_task_mock.assert_not_called()
    send_new_task_notification_mock.assert_called_once_with(
        logging=account.log_api_requests,
        account_id=account.id,
        recipients=[
            (user.id, user.email, True),
        ],
        task_id=task.id,
        task_name=task.name,
        task_data=task.get_data_for_list(),
        task_description=task.description,
        workflow_name=workflow.name,
        template_name=workflow.get_template_name(),
        workflow_starter_name=owner.name,
        workflow_starter_photo=owner.photo,
        due_date_timestamp=None,
        logo_lg=account.logo_lg,
        is_returned=is_returned,
    )
    send_new_task_websocket_mock.assert_called_once_with(
        logging=account.log_api_requests,
        task_id=task.id,
        recipients=[
            (owner.id, owner.email, True),
            (user.id, user.email, True),
        ],
        account_id=account.id,
        task_data=task.get_data_for_list(),
    )
    task_started_event_mock.assert_not_called()
    task_start_mock.assert_not_called()
    task_service_init_mock.assert_called_once_with(instance=task, user=owner)
    partial_update_mock.assert_called_once_with(
        is_urgent=False,
        date_completed=None,
        status=TaskStatus.ACTIVE,
        date_started=current_date,
        force_save=True,
    )
    set_due_date_from_template_mock.assert_called_once_with()
    delete_task_guest_cache_mock.assert_called_once_with(
        task_id=workflow.tasks.get(number=2).id,
    )
    start_next_tasks_mock.assert_called_once_with()


def test_continue_task__not_root_task_wf_starter_and_user_performers__ok(
    mocker,
):

    """ Workflow starter can't receive email and push for a root tasks """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    user = create_test_admin(account=account)
    workflow = create_test_workflow(
        user=owner,
        tasks_count=3,
        active_task_number=2,
    )
    task = workflow.tasks.get(number=2)
    TaskPerformer.objects.create(
        task_id=task.id,
        user_id=user.id,
    )
    task_service_init_mock = mocker.patch.object(
        TaskService,
        attribute='__init__',
        return_value=None,
    )
    partial_update_mock = mocker.patch(
        'src.processes.services.tasks.task.TaskService.partial_update',
    )
    current_date = timezone.now()
    mocker.patch(
        'src.processes.services.workflow_action.timezone.now',
        return_value=current_date,
    )
    set_due_date_from_template_mock = mocker.patch(
        'src.processes.services.tasks.task.TaskService'
        '.set_due_date_from_template',
    )
    task_started_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.task_started_event',
    )
    task_start_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.task_start',
    )
    send_new_task_notification_mock = mocker.patch(
        'src.notifications.tasks.send_new_task_notification.delay',
    )
    send_new_task_websocket_mock = mocker.patch(
        'src.notifications.tasks.send_new_task_websocket.delay',
    )
    delete_task_guest_cache_mock = mocker.patch(
        'src.processes.services.workflow_action.GuestJWTAuthService'
        '.delete_task_guest_cache',
    )
    start_next_tasks_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._start_next_tasks',
    )
    end_delay_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._end_delay_task',
    )
    complete_task_for_starter_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._complete_task_for_starter',
    )
    skip_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.skip_task',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)
    is_returned = False

    # act
    service.continue_task(task=task, is_returned=is_returned)

    # assert
    end_delay_task_mock.assert_called_once_with(task)
    complete_task_for_starter_mock.assert_not_called()
    skip_task_mock.assert_not_called()
    send_new_task_notification_mock.assert_called_once_with(
        logging=account.log_api_requests,
        account_id=account.id,
        recipients=[
            (owner.id, owner.email, True),
            (user.id, user.email, True),
        ],
        task_id=task.id,
        task_name=task.name,
        task_data=task.get_data_for_list(),
        task_description=task.description,
        workflow_name=workflow.name,
        template_name=workflow.get_template_name(),
        workflow_starter_name=owner.name,
        workflow_starter_photo=owner.photo,
        due_date_timestamp=None,
        logo_lg=account.logo_lg,
        is_returned=is_returned,
    )
    send_new_task_websocket_mock.assert_called_once_with(
        logging=account.log_api_requests,
        task_id=task.id,
        recipients=[
            (owner.id, owner.email, True),
            (user.id, user.email, True),
        ],
        account_id=account.id,
        task_data=task.get_data_for_list(),
    )
    task_started_event_mock.assert_not_called()
    task_start_mock.assert_not_called()
    task_service_init_mock.assert_called_once_with(instance=task, user=owner)
    partial_update_mock.assert_called_once_with(
        is_urgent=False,
        date_completed=None,
        status=TaskStatus.ACTIVE,
        date_started=current_date,
        force_save=True,
    )
    set_due_date_from_template_mock.assert_called_once_with()
    delete_task_guest_cache_mock.assert_called_once_with(
        task_id=workflow.tasks.get(number=3).id,
    )
    start_next_tasks_mock.assert_called_once_with()


@pytest.mark.parametrize('template_type', TemplateType.TYPES_ONBOARDING)
def test_continue_task__onboarding_template__not_send_notifications(
    mocker,
    template_type,
):

    """ Onboarding template: new task notifications are not sent """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    template = create_test_template(user=owner, type_=template_type)
    workflow = create_test_workflow(user=owner, template=template)
    task = workflow.tasks.get(number=1)
    task_service_init_mock = mocker.patch.object(
        TaskService,
        attribute='__init__',
        return_value=None,
    )
    partial_update_mock = mocker.patch(
        'src.processes.services.tasks.task.TaskService.partial_update',
    )
    current_date = timezone.now()
    mocker.patch(
        'src.processes.services.workflow_action.timezone.now',
        return_value=current_date,
    )
    set_due_date_from_template_mock = mocker.patch(
        'src.processes.services.tasks.task.TaskService'
        '.set_due_date_from_template',
    )
    task_started_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.task_started_event',
    )
    task_start_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.task_start',
    )
    send_new_task_notification_mock = mocker.patch(
        'src.notifications.tasks.send_new_task_notification.delay',
    )
    send_new_task_websocket_mock = mocker.patch(
        'src.notifications.tasks.send_new_task_websocket.delay',
    )
    delete_task_guest_cache_mock = mocker.patch(
        'src.processes.services.workflow_action.GuestJWTAuthService'
        '.delete_task_guest_cache',
    )
    start_next_tasks_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._start_next_tasks',
    )
    end_delay_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._end_delay_task',
    )
    complete_task_for_starter_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._complete_task_for_starter',
    )
    skip_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.skip_task',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)
    is_returned = False

    # act
    service.continue_task(task=task, is_returned=is_returned)

    # assert
    end_delay_task_mock.assert_called_once_with(task)
    complete_task_for_starter_mock.assert_not_called()
    skip_task_mock.assert_not_called()
    send_new_task_notification_mock.assert_not_called()
    send_new_task_websocket_mock.assert_not_called()
    task_started_event_mock.assert_not_called()
    task_start_mock.assert_not_called()
    task_service_init_mock.assert_called_once_with(instance=task, user=owner)
    partial_update_mock.assert_called_once_with(
        is_urgent=False,
        date_completed=None,
        status=TaskStatus.ACTIVE,
        date_started=current_date,
        force_save=True,
    )
    set_due_date_from_template_mock.assert_called_once_with()
    delete_task_guest_cache_mock.assert_called_once_with(
        task_id=workflow.tasks.get(number=2).id,
    )
    start_next_tasks_mock.assert_called_once_with()


def test_continue_task__external_workflow__skip_wf_starter_notification(
    mocker,
):

    """ External workflow: starter is not notified """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    user = create_test_not_admin(account=account)
    workflow = create_test_workflow(user=owner, is_external=True)
    workflow.workflow_starter = None
    workflow.save()
    task = workflow.tasks.get(number=1)
    task.taskperformer_set.all().delete()
    TaskPerformer.objects.create(
        task_id=task.id,
        user_id=user.id,
    )
    task_service_init_mock = mocker.patch.object(
        TaskService,
        attribute='__init__',
        return_value=None,
    )
    partial_update_mock = mocker.patch(
        'src.processes.services.tasks.task.TaskService.partial_update',
    )
    current_date = timezone.now()
    mocker.patch(
        'src.processes.services.workflow_action.timezone.now',
        return_value=current_date,
    )
    set_due_date_from_template_mock = mocker.patch(
        'src.processes.services.tasks.task.TaskService'
        '.set_due_date_from_template',
    )
    task_started_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.task_started_event',
    )
    task_start_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.task_start',
    )
    send_new_task_notification_mock = mocker.patch(
        'src.notifications.tasks.send_new_task_notification.delay',
    )
    send_new_task_websocket_mock = mocker.patch(
        'src.notifications.tasks.send_new_task_websocket.delay',
    )
    delete_task_guest_cache_mock = mocker.patch(
        'src.processes.services.workflow_action.GuestJWTAuthService'
        '.delete_task_guest_cache',
    )
    start_next_tasks_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._start_next_tasks',
    )
    end_delay_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._end_delay_task',
    )
    complete_task_for_starter_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._complete_task_for_starter',
    )
    skip_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.skip_task',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)
    is_returned = False

    # act
    service.continue_task(task=task, is_returned=is_returned)

    # assert
    end_delay_task_mock.assert_called_once_with(task)
    complete_task_for_starter_mock.assert_not_called()
    skip_task_mock.assert_not_called()
    send_new_task_notification_mock.assert_called_once_with(
        logging=account.log_api_requests,
        account_id=account.id,
        recipients=[
            (user.id, user.email, True),
        ],
        task_id=task.id,
        task_name=task.name,
        task_data=task.get_data_for_list(),
        task_description=task.description,
        workflow_name=workflow.name,
        template_name=workflow.get_template_name(),
        workflow_starter_name=None,
        workflow_starter_photo=None,
        due_date_timestamp=None,
        logo_lg=account.logo_lg,
        is_returned=is_returned,
    )
    send_new_task_websocket_mock.assert_called_once_with(
        logging=account.log_api_requests,
        task_id=task.id,
        recipients=[
            (user.id, user.email, True),
        ],
        account_id=account.id,
        task_data=task.get_data_for_list(),
    )
    task_started_event_mock.assert_not_called()
    task_start_mock.assert_not_called()
    task_service_init_mock.assert_called_once_with(instance=task, user=owner)
    partial_update_mock.assert_called_once_with(
        is_urgent=False,
        date_completed=None,
        status=TaskStatus.ACTIVE,
        date_started=current_date,
        force_save=True,
    )
    set_due_date_from_template_mock.assert_called_once_with()
    delete_task_guest_cache_mock.assert_called_once_with(
        task_id=workflow.tasks.get(number=2).id,
    )
    start_next_tasks_mock.assert_called_once_with()


def test_continue_task__notifications_filters__ok(mocker):

    """ Recipients filtered by the subscriber flags and user type """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    user = create_test_not_admin(
        account=account,
        is_new_tasks_subscriber=False,
    )
    guest = create_test_guest(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=1)
    task.taskperformer_set.all().delete()
    TaskPerformer.objects.create(
        task_id=task.id,
        user_id=user.id,
    )
    TaskPerformer.objects.create(
        task_id=task.id,
        user_id=guest.id,
    )
    current_date = timezone.now()
    mocker.patch(
        'src.processes.services.workflow_action.timezone.now',
        return_value=current_date,
    )
    task_service_init_mock = mocker.patch.object(
        TaskService,
        attribute='__init__',
        return_value=None,
    )
    partial_update_mock = mocker.patch(
        'src.processes.services.tasks.task.TaskService.partial_update',
    )
    set_due_date_from_template_mock = mocker.patch(
        'src.processes.services.tasks.task.TaskService'
        '.set_due_date_from_template',
    )
    task_started_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.task_started_event',
    )
    task_start_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.task_start',
    )
    send_new_task_notification_mock = mocker.patch(
        'src.notifications.tasks.send_new_task_notification.delay',
    )
    send_new_task_websocket_mock = mocker.patch(
        'src.notifications.tasks.send_new_task_websocket.delay',
    )
    delete_task_guest_cache_mock = mocker.patch(
        'src.processes.services.workflow_action.GuestJWTAuthService'
        '.delete_task_guest_cache',
    )
    start_next_tasks_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._start_next_tasks',
    )
    end_delay_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._end_delay_task',
    )
    complete_task_for_starter_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._complete_task_for_starter',
    )
    skip_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.skip_task',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)
    is_returned = False

    # act
    service.continue_task(task=task)

    # assert
    end_delay_task_mock.assert_called_once_with(task)
    complete_task_for_starter_mock.assert_not_called()
    skip_task_mock.assert_not_called()
    task_service_init_mock.assert_called_once_with(instance=task, user=owner)
    partial_update_mock.assert_called_once_with(
        is_urgent=False,
        date_completed=None,
        status=TaskStatus.ACTIVE,
        date_started=current_date,
        force_save=True,
    )
    set_due_date_from_template_mock.assert_called_once_with()
    task_started_event_mock.assert_not_called()
    task_start_mock.assert_not_called()
    send_new_task_notification_mock.assert_called_once_with(
        logging=account.log_api_requests,
        account_id=account.id,
        recipients=[
            (guest.id, guest.email, True),
        ],
        task_id=task.id,
        task_name=task.name,
        task_data=task.get_data_for_list(),
        task_description=task.description,
        workflow_name=workflow.name,
        template_name=workflow.get_template_name(),
        workflow_starter_name=owner.name,
        workflow_starter_photo=owner.photo,
        due_date_timestamp=None,
        logo_lg=account.logo_lg,
        is_returned=is_returned,
    )
    send_new_task_websocket_mock.assert_called_once_with(
        logging=account.log_api_requests,
        task_id=task.id,
        recipients=[
            (user.id, user.email, False),
        ],
        account_id=account.id,
        task_data=task.get_data_for_list(),
    )
    delete_task_guest_cache_mock.assert_called_once_with(
        task_id=workflow.tasks.get(number=2).id,
    )
    start_next_tasks_mock.assert_called_once_with()


def test_continue_task__completed_performers__reset_completion(mocker):

    """ Completed performers are reset to not completed """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    admin = create_test_admin(account=account)
    user = create_test_not_admin(account=account)
    guest = create_test_guest(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=1)
    TaskPerformer.objects.create(
        task_id=task.id,
        user=user,
        is_completed=True,
    )
    TaskPerformer.objects.create(
        task_id=task.id,
        user=guest,
        is_completed=True,
    )
    group = create_test_group(account=account, users=[admin])
    TaskPerformer.objects.create(
        task_id=task.id,
        group=group,
        type=PerformerType.GROUP,
        is_completed=False,
    )
    TaskPerformer.objects.create(
        task_id=task.id,
        user=user,
        type=PerformerType.GROUP_USER,
        is_completed=True,
    )
    current_date = timezone.now()
    mocker.patch(
        'src.processes.services.workflow_action.timezone.now',
        return_value=current_date,
    )
    task_service_init_mock = mocker.patch.object(
        TaskService,
        attribute='__init__',
        return_value=None,
    )
    partial_update_mock = mocker.patch(
        'src.processes.services.tasks.task.TaskService.partial_update',
    )
    set_due_date_from_template_mock = mocker.patch(
        'src.processes.services.tasks.task.TaskService'
        '.set_due_date_from_template',
    )
    task_started_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.task_started_event',
    )
    task_start_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.task_start',
    )
    send_new_task_notification_mock = mocker.patch(
        'src.notifications.tasks.send_new_task_notification.delay',
    )
    send_new_task_websocket_mock = mocker.patch(
        'src.notifications.tasks.send_new_task_websocket.delay',
    )
    delete_task_guest_cache_mock = mocker.patch(
        'src.processes.services.workflow_action.GuestJWTAuthService'
        '.delete_task_guest_cache',
    )
    start_next_tasks_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._start_next_tasks',
    )
    is_returned = False
    end_delay_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._end_delay_task',
    )
    complete_task_for_starter_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._complete_task_for_starter',
    )
    skip_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.skip_task',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)
    # act
    service.continue_task(task=task, is_returned=is_returned)

    # assert
    end_delay_task_mock.assert_called_once_with(task)
    complete_task_for_starter_mock.assert_not_called()
    skip_task_mock.assert_not_called()
    task_service_init_mock.assert_called_once_with(instance=task, user=owner)
    partial_update_mock.assert_called_once_with(
        is_urgent=False,
        date_completed=None,
        status=TaskStatus.ACTIVE,
        date_started=current_date,
        force_save=True,
    )
    set_due_date_from_template_mock.assert_called_once_with()
    task_started_event_mock.assert_not_called()
    task_start_mock.assert_not_called()
    send_new_task_notification_mock.assert_called_once_with(
        logging=account.log_api_requests,
        account_id=account.id,
        recipients=[
            # workflow starter for a first task can't receive email and push
            (admin.id, admin.email, True),
            (user.id, user.email, True),
            (guest.id, guest.email, True),
        ],
        task_id=task.id,
        task_name=task.name,
        task_data=task.get_data_for_list(),
        task_description=task.description,
        workflow_name=workflow.name,
        template_name=workflow.get_template_name(),
        workflow_starter_name=owner.name,
        workflow_starter_photo=owner.photo,
        due_date_timestamp=None,
        logo_lg=account.logo_lg,
        is_returned=is_returned,
    )
    send_new_task_websocket_mock.assert_called_once_with(
        logging=account.log_api_requests,
        task_id=task.id,
        recipients=[
            (owner.id, owner.email, True),
            (admin.id, admin.email, True),
            (user.id, user.email, True),
        ],
        account_id=account.id,
        task_data=task.get_data_for_list(),
    )
    delete_task_guest_cache_mock.assert_called_once_with(
        task_id=workflow.tasks.get(number=2).id,
    )
    start_next_tasks_mock.assert_called_once_with()


def test_complete_task__user_performer__ok(mocker):

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    user = create_test_not_admin(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=1)
    task.taskperformer_set.all().delete()
    task_performer = TaskPerformer.objects.create(
        task_id=task.id,
        user_id=user.id,
    )
    current_date = timezone.now()
    mocker.patch(
        'src.processes.services.workflow_action.timezone.now',
        return_value=current_date,
    )
    task_service_init_mock = mocker.patch.object(
        TaskService,
        attribute='__init__',
        return_value=None,
    )
    partial_update_mock = mocker.patch(
        'src.processes.services.tasks.task.TaskService.partial_update',
    )
    send_task_completed_websocket_mock = mocker.patch(
        'src.processes.services.workflow_action'
        '.send_task_completed_websocket.delay',
    )
    send_task_completed_notification_mock = mocker.patch(
        'src.processes.services.workflow_action'
        '.send_task_completed_notification.delay',
    )
    start_next_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._start_next_tasks',
    )
    send_task_completed_webhook_mock = mocker.patch(
        'src.processes.services.workflow_action'
        '.send_task_completed_webhook.delay',
    )
    is_superuser = True
    auth_type = AuthTokenType.API
    service = WorkflowActionService(
        user=owner,
        workflow=workflow,
        is_superuser=is_superuser,
        auth_type=auth_type,
    )

    # act
    service.complete_task(task=task)

    # assert
    task_service_init_mock.assert_called_once_with(
        instance=task,
        is_superuser=is_superuser,
        auth_type=auth_type,
        user=owner,
    )
    partial_update_mock.assert_called_once_with(
        status=TaskStatus.COMPLETED,
        date_completed=current_date,
        date_started=task.date_started,
        force_save=True,
    )
    send_task_completed_websocket_mock.assert_called_once_with(
        task_id=task.id,
        recipients=[(user.id, user.email)],
        account_id=task.account_id,
    )
    send_task_completed_notification_mock.assert_called_once_with(
        logging=account.log_api_requests,
        author_id=owner.id,
        account_id=account.id,
        recipients=[(user.id, user.email)],
        task_id=task.id,
        logo_lg=account.logo_lg,
    )
    task_performer.refresh_from_db()
    assert task_performer.date_completed == current_date
    assert task_performer.is_completed is True

    start_next_mock.assert_called_once_with(parent_task=task)
    send_task_completed_webhook_mock.assert_not_called()


def test_complete_task__user_performer_unsubscribed__ok(mocker):

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    user = create_test_admin(account=account)
    user.is_complete_tasks_subscriber = False
    user.save()
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=1)
    task.taskperformer_set.all().delete()
    task_performer = TaskPerformer.objects.create(
        task_id=task.id,
        user_id=user.id,
        type=PerformerType.USER,
    )
    current_date = timezone.now()
    mocker.patch(
        'src.processes.services.workflow_action.timezone.now',
        return_value=current_date,
    )
    task_service_init_mock = mocker.patch.object(
        TaskService,
        attribute='__init__',
        return_value=None,
    )
    partial_update_mock = mocker.patch(
        'src.processes.services.tasks.task.TaskService.partial_update',
    )
    send_task_completed_websocket_mock = mocker.patch(
        'src.processes.services.workflow_action'
        '.send_task_completed_websocket.delay',
    )
    send_task_completed_notification_mock = mocker.patch(
        'src.processes.services.workflow_action'
        '.send_task_completed_notification.delay',
    )
    start_next_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._start_next_tasks',
    )
    send_task_completed_webhook_mock = mocker.patch(
        'src.processes.services.workflow_action'
        '.send_task_completed_webhook.delay',
    )
    is_superuser = True
    auth_type = AuthTokenType.API
    service = WorkflowActionService(
        user=user,
        workflow=workflow,
        is_superuser=is_superuser,
        auth_type=auth_type,
    )

    # act
    service.complete_task(task=task)

    # assert
    task_service_init_mock.assert_called_once_with(
        instance=task,
        is_superuser=is_superuser,
        auth_type=auth_type,
        user=user,
    )
    partial_update_mock.assert_called_once_with(
        status=TaskStatus.COMPLETED,
        date_completed=current_date,
        date_started=task.date_started,
        force_save=True,
    )
    send_task_completed_websocket_mock.assert_called_once_with(
        task_id=task.id,
        recipients=[(user.id, user.email)],
        account_id=account.id,
    )
    send_task_completed_notification_mock.assert_not_called()
    task_performer.refresh_from_db()
    assert task_performer.date_completed == current_date
    assert task_performer.is_completed is True

    start_next_mock.assert_called_once_with(parent_task=task)
    send_task_completed_webhook_mock.assert_not_called()


def test_complete_task__exist_webhook_subscription__send_webhook(mocker):

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    user = create_test_not_admin(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=1)
    task.taskperformer_set.all().delete()
    TaskPerformer.objects.create(
        task_id=task.id,
        user_id=user.id,
    )
    create_task_completed_webhook(user=owner)
    mocker.patch(
        'src.processes.services.tasks.task.TaskService.partial_update',
    )
    mocker.patch(
        'src.processes.services.workflow_action'
        '.send_task_deleted_notification.delay',
    )
    mocker.patch(
        'src.processes.services.workflow_action'
        '.send_task_completed_notification.delay',
    )
    task_complete_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.task_complete_event',
    )
    task_complete_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.task_complete',
    )
    mocker.patch(
        'src.processes.services.workflow_action.AnalyticService'
        '.task_completed',
    )
    mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._start_next_tasks',
    )
    send_task_completed_webhook_mock = mocker.patch(
        'src.processes.services.workflow_action'
        '.send_task_completed_webhook.delay',
    )
    is_superuser = True
    auth_type = AuthTokenType.API
    service = WorkflowActionService(
        user=owner,
        workflow=workflow,
        is_superuser=is_superuser,
        auth_type=auth_type,
    )

    # act
    service.complete_task(task=task)

    # assert
    send_task_completed_webhook_mock.assert_called_once_with(
        user_id=owner.id,
        account_id=account.id,
        payload=task.webhook_payload(),
    )
    task_complete_event_mock.assert_not_called()
    task_complete_mock.assert_not_called()


@pytest.mark.parametrize('rcba', (True, False))
def test_complete_task__user_performer_directly_and_from_group__ok(
    rcba,
    mocker,
):

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    user = create_test_not_admin(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=1)
    task.require_completion_by_all = rcba
    task.save()
    task.taskperformer_set.all().delete()
    task_performer = TaskPerformer.objects.create(
        task_id=task.id,
        user=user,
        type=PerformerType.USER,
    )
    group = create_test_group(account=account, users=[user])
    TaskPerformer.objects.create(
        task_id=task.id,
        group=group,
        type=PerformerType.GROUP,
    )
    current_date = timezone.now()
    mocker.patch(
        'src.processes.services.workflow_action.timezone.now',
        return_value=current_date,
    )
    task_service_init_mock = mocker.patch.object(
        TaskService,
        attribute='__init__',
        return_value=None,
    )
    partial_update_mock = mocker.patch(
        'src.processes.services.tasks.task.TaskService.partial_update',
    )
    send_task_completed_websocket_mock = mocker.patch(
        'src.processes.services.workflow_action'
        '.send_task_completed_websocket.delay',
    )
    send_task_completed_notification_mock = mocker.patch(
        'src.processes.services.workflow_action'
        '.send_task_completed_notification.delay',
    )
    start_next_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._start_next_tasks',
    )
    send_task_completed_webhook_mock = mocker.patch(
        'src.processes.services.workflow_action'
        '.send_task_completed_webhook.delay',
    )
    is_superuser = True
    auth_type = AuthTokenType.API
    service = WorkflowActionService(
        user=user,
        workflow=workflow,
        is_superuser=is_superuser,
        auth_type=auth_type,
    )

    # act
    service.complete_task(task=task)

    # assert
    task_service_init_mock.assert_called_once_with(
        instance=task,
        is_superuser=is_superuser,
        auth_type=auth_type,
        user=user,
    )
    partial_update_mock.assert_called_once_with(
        status=TaskStatus.COMPLETED,
        date_completed=current_date,
        date_started=task.date_started,
        force_save=True,
    )
    send_task_completed_websocket_mock.assert_called_once_with(
        task_id=task.id,
        recipients=[(user.id, user.email)],
        account_id=task.account_id,
    )
    send_task_completed_notification_mock.assert_not_called()
    task_performer.refresh_from_db()
    assert task_performer.date_completed == current_date
    assert task_performer.is_completed is True

    start_next_mock.assert_called_once_with(parent_task=task)
    send_task_completed_webhook_mock.assert_not_called()


def test_complete_task__rcba_and_last_completion__ok(mocker):

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    user = create_test_admin(account=account)
    user_2 = create_test_not_admin(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=1)
    task.require_completion_by_all = True
    task.save()
    task.taskperformer_set.all().delete()
    TaskPerformer.objects.create(
        task_id=task.id,
        user=user,
        type=PerformerType.USER,
        is_completed=True,
    )
    group = create_test_group(account=account, users=[user, user_2])
    group_performer = TaskPerformer.objects.create(
        task_id=task.id,
        group=group,
        type=PerformerType.GROUP,
    )
    TaskPerformer.objects.create(
        task_id=task.id,
        user=user,
        type=PerformerType.GROUP_USER,
        is_completed=True,
    )

    current_date = timezone.now()
    mocker.patch(
        'src.processes.services.workflow_action.timezone.now',
        return_value=current_date,
    )
    task_service_init_mock = mocker.patch.object(
        TaskService,
        attribute='__init__',
        return_value=None,
    )
    partial_update_mock = mocker.patch(
        'src.processes.services.tasks.task.TaskService.partial_update',
    )
    send_task_completed_websocket_mock = mocker.patch(
        'src.processes.services.workflow_action'
        '.send_task_completed_websocket.delay',
    )
    send_task_completed_notification_mock = mocker.patch(
        'src.processes.services.workflow_action'
        '.send_task_completed_notification.delay',
    )
    start_next_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._start_next_tasks',
    )
    send_task_completed_webhook_mock = mocker.patch(
        'src.processes.services.workflow_action'
        '.send_task_completed_webhook.delay',
    )
    is_superuser = True
    auth_type = AuthTokenType.API
    service = WorkflowActionService(
        user=user_2,
        workflow=workflow,
        is_superuser=is_superuser,
        auth_type=auth_type,
    )

    # act
    service.complete_task(task=task)

    # assert
    task_service_init_mock.assert_called_once_with(
        instance=task,
        is_superuser=is_superuser,
        auth_type=auth_type,
        user=user_2,
    )
    partial_update_mock.assert_called_once_with(
        status=TaskStatus.COMPLETED,
        date_completed=current_date,
        date_started=task.date_started,
        force_save=True,
    )
    send_task_completed_websocket_mock.assert_called_once_with(
        task_id=task.id,
        recipients=[(user_2.id, user_2.email)],
        account_id=task.account_id,
    )
    send_task_completed_notification_mock.assert_not_called()
    group_performer.refresh_from_db()
    assert group_performer.date_completed == current_date
    assert group_performer.is_completed is True

    start_next_mock.assert_called_once_with(parent_task=task)
    send_task_completed_webhook_mock.assert_not_called()


def test_continue_workflow__not_running__set_running_and_members(mocker):

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    workflow.status = WorkflowStatus.DONE
    workflow.save()
    task = workflow.tasks.get(number=1)
    continue_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.continue_task',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    service.continue_workflow(task=task)

    # assert
    workflow.refresh_from_db()
    assert workflow.status == WorkflowStatus.RUNNING
    continue_task_mock.assert_called_once_with(task=task, is_returned=False)


def test_continue_workflow__is_running__keep_status(mocker):

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=1)
    continue_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.continue_task',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)
    prev_status = workflow.status

    # act
    service.continue_workflow(task=task)

    # assert
    workflow.refresh_from_db()
    assert workflow.status == prev_status
    continue_task_mock.assert_called_once_with(task=task, is_returned=False)


def test_resume_task__workflow_completed__raise_exception(mocker):

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    workflow.status = WorkflowStatus.DONE
    workflow.save()
    task = workflow.tasks.get(number=1)
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act / assert
    with pytest.raises(exceptions.ResumeCompletedWorkflow):
        service.resume_task(task=task)


def test_resume_task__no_delayed_tasks__set_running(mocker):

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    workflow.tasks.filter(status=TaskStatus.DELAYED).update(
        status=TaskStatus.PENDING,
    )
    task = workflow.tasks.get(number=1)
    task.status = TaskStatus.DELAYED
    task.save()
    continue_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.continue_task',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    service.resume_task(task=task)

    # assert
    workflow.refresh_from_db()
    assert workflow.status == WorkflowStatus.RUNNING
    continue_task_mock.assert_called_once_with(task)


def test_resume_task__has_delayed_tasks__keep_status(mocker):

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    workflow.status = WorkflowStatus.DELAYED
    workflow.save()
    task = workflow.tasks.get(number=1)
    task.status = TaskStatus.DELAYED
    task.save()
    other_task = workflow.tasks.get(number=2)
    other_task.status = TaskStatus.DELAYED
    other_task.save()
    Delay.objects.create(
        task=task,
        workflow=workflow,
        duration=timedelta(hours=1),
        start_date=timezone.now(),
    )
    continue_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.continue_task',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    service.resume_task(task=task)

    # assert
    workflow.refresh_from_db()
    assert workflow.status == WorkflowStatus.DELAYED
    continue_task_mock.assert_called_once_with(task)


def test_force_resume_workflow__workflow_running__return_early(mocker):

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    workflow.status = WorkflowStatus.RUNNING
    workflow.save()
    continue_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.continue_task',
    )
    workflow_resume_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.workflow_resume',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    service.force_resume_workflow()

    # assert
    continue_task_mock.assert_not_called()
    workflow_resume_mock.assert_not_called()


def test_force_resume_workflow__workflow_done__resume_ok(mocker):

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner, status=WorkflowStatus.DONE)
    force_resume_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.force_resume_workflow_event',
    )
    workflow_resume_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.workflow_resume',
    )
    send_resumed_notification_mock = mocker.patch(
        'src.processes.services.workflow_action'
        '.send_resumed_workflow_notification.delay',
    )
    continue_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.continue_task',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    service.force_resume_workflow()

    # assert
    workflow.refresh_from_db()
    assert workflow.status == WorkflowStatus.RUNNING
    assert workflow.date_completed is None
    force_resume_event_mock.assert_called_once_with(
        workflow=workflow,
        user=owner,
    )
    workflow_resume_mock.assert_called_once_with(
        user=owner,
        auth_type=AuthTokenType.USER,
        workflow=workflow,
    )
    send_resumed_notification_mock.assert_not_called()
    continue_task_mock.assert_not_called()


def test_force_resume_workflow__workflow_done__active_task_unchanged(mocker):

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(
        user=owner,
        status=WorkflowStatus.DONE,
        tasks_count=3,
    )
    task = workflow.tasks.get(number=1)
    date_started = task.date_started
    date_completed = task.date_completed
    due_date = task.due_date
    force_resume_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.force_resume_workflow_event',
    )
    workflow_resume_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.workflow_resume',
    )
    send_resumed_notification_mock = mocker.patch(
        'src.processes.services.workflow_action'
        '.send_resumed_workflow_notification.delay',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    service.force_resume_workflow()

    # assert
    workflow.refresh_from_db()
    task.refresh_from_db()
    assert workflow.status == WorkflowStatus.RUNNING
    assert workflow.date_completed is None
    assert task.status == TaskStatus.ACTIVE
    assert task.date_started == date_started
    assert task.date_completed == date_completed
    assert task.due_date == due_date
    force_resume_event_mock.assert_called_once_with(
        workflow=workflow,
        user=owner,
    )
    workflow_resume_mock.assert_called_once_with(
        user=owner,
        auth_type=AuthTokenType.USER,
        workflow=workflow,
    )
    send_resumed_notification_mock.assert_not_called()


def test_force_resume_workflow__workflow_done__completed_tasks_unchanged(
    mocker,
):

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(
        user=owner,
        status=WorkflowStatus.DONE,
        tasks_count=3,
    )
    workflow.tasks.update(status=TaskStatus.COMPLETED)
    force_resume_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.force_resume_workflow_event',
    )
    workflow_resume_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.workflow_resume',
    )
    send_resumed_notification_mock = mocker.patch(
        'src.processes.services.workflow_action'
        '.send_resumed_workflow_notification.delay',
    )
    continue_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.continue_task',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    service.force_resume_workflow()

    # assert
    workflow.refresh_from_db()
    assert workflow.status == WorkflowStatus.RUNNING
    assert workflow.date_completed is None
    assert workflow.tasks.active().exists() is False
    assert workflow.tasks.delayed().exists() is False
    assert workflow.tasks.completed().count() == 3
    force_resume_event_mock.assert_called_once_with(
        workflow=workflow,
        user=owner,
    )
    workflow_resume_mock.assert_called_once_with(
        user=owner,
        auth_type=AuthTokenType.USER,
        workflow=workflow,
    )
    send_resumed_notification_mock.assert_not_called()
    continue_task_mock.assert_not_called()


def test_force_resume_workflow__workflow_delayed__resume_and_notify(mocker):

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    workflow.status = WorkflowStatus.DELAYED
    workflow.save()
    task = workflow.tasks.get(number=1)
    task.status = TaskStatus.DELAYED
    task.save()
    continue_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.continue_task',
    )
    mocker.patch(
        'src.processes.services.workflow_action'
        '.send_resumed_workflow_notification.delay',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    service.force_resume_workflow()

    # assert
    workflow.refresh_from_db()
    assert workflow.status == WorkflowStatus.RUNNING
    continue_task_mock.assert_called_once_with(task)


def test_start_workflow__ok(mocker):

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    root_task = workflow.tasks.get(number=1)
    task_service_init_mock = mocker.patch.object(
        TaskService,
        attribute='__init__',
        return_value=None,
    )
    insert_fields_values_mock = mocker.patch(
        'src.processes.services.tasks.task.TaskService.insert_fields_values',
    )
    workflow_run_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.workflow_run_event',
    )
    sub_workflow_run_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.sub_workflow_run_event',
    )
    workflow_run_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.workflow_run',
    )
    sub_workflow_run_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.sub_workflow_run',
    )
    start_next_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._start_next_tasks',
    )
    check_delay_workflow_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.check_delay_workflow',
    )
    send_workflow_started_webhook_mock = mocker.patch(
        'src.processes.services.workflow_action'
        '.send_workflow_started_webhook.delay',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    service.start_workflow()

    # assert
    task_service_init_mock.assert_called_once_with(
        instance=root_task,
        user=owner,
    )
    insert_fields_values_mock.assert_called_once_with(
        fields_values={'workflow-starter': owner.name},
    )
    workflow_run_event_mock.assert_called_once_with(
        workflow=workflow,
        user=owner,
    )
    sub_workflow_run_event_mock.assert_not_called()
    workflow_run_mock.assert_called_once_with(
        user=owner,
        auth_type=AuthTokenType.USER,
        workflow=workflow,
    )
    sub_workflow_run_mock.assert_not_called()
    start_next_mock.assert_called_once_with()
    check_delay_workflow_mock.assert_called_once_with()
    send_workflow_started_webhook_mock.assert_not_called()


def test_start_workflow__with_ancestor_task__fire_sub_wf_event(mocker):

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    ancestor_workflow = create_test_workflow(owner)
    ancestor_task = ancestor_workflow.tasks.get(number=1)

    user = create_test_admin(account=account)
    workflow = create_test_workflow(user=user, ancestor_task=ancestor_task)
    task = workflow.tasks.get(number=1)
    task_service_init_mock = mocker.patch.object(
        TaskService,
        attribute='__init__',
        return_value=None,
    )
    insert_fields_values_mock = mocker.patch(
        'src.processes.services.tasks.task.TaskService.insert_fields_values',
    )
    workflow_run_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.workflow_run_event',
    )
    sub_workflow_run_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.sub_workflow_run_event',
    )
    workflow_run_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.workflow_run',
    )
    sub_workflow_run_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.sub_workflow_run',
    )
    start_next_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._start_next_tasks',
    )
    check_delay_workflow_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.check_delay_workflow',
    )
    send_workflow_started_webhook_mock = mocker.patch(
        'src.processes.services.workflow_action'
        '.send_workflow_started_webhook.delay',
    )
    service = WorkflowActionService(user=user, workflow=workflow)

    # act
    service.start_workflow()

    # assert
    task_service_init_mock.assert_called_once_with(
        instance=task,
        user=user,
    )
    insert_fields_values_mock.assert_called_once_with(
        fields_values={'workflow-starter': owner.name},
    )
    workflow_run_event_mock.assert_called_once_with(
        workflow=workflow,
        user=user,
    )
    sub_workflow_run_event_mock.assert_called_once_with(
        workflow=ancestor_workflow,
        sub_workflow=workflow,
        user=user,
    )
    workflow_run_mock.assert_called_once_with(
        user=user,
        auth_type=AuthTokenType.USER,
        workflow=workflow,
    )
    sub_workflow_run_mock.assert_called_once_with(
        user=user,
        auth_type=AuthTokenType.USER,
        sub_workflow=workflow,
    )
    start_next_mock.assert_called_once_with()
    check_delay_workflow_mock.assert_called_once_with()
    send_workflow_started_webhook_mock.assert_not_called()


def test_start_workflow__webhook_exists__send_webhook(mocker):

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    create_wf_created_webhook(user=owner)
    task = workflow.tasks.get(number=1)
    task_service_init_mock = mocker.patch.object(
        TaskService,
        attribute='__init__',
        return_value=None,
    )
    insert_fields_values_mock = mocker.patch(
        'src.processes.services.tasks.task.TaskService.insert_fields_values',
    )
    workflow_run_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.workflow_run_event',
    )
    workflow_run_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.workflow_run',
    )
    sub_workflow_run_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.sub_workflow_run_event',
    )
    sub_workflow_run_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.sub_workflow_run',
    )
    start_next_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._start_next_tasks',
    )
    check_delay_workflow_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.check_delay_workflow',
    )
    send_workflow_started_webhook_mock = mocker.patch(
        'src.processes.services.workflow_action'
        '.send_workflow_started_webhook.delay',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    service.start_workflow()

    # assert
    task_service_init_mock.assert_called_once_with(
        instance=task,
        user=owner,
    )
    insert_fields_values_mock.assert_called_once_with(
        fields_values={'workflow-starter': owner.name},
    )
    workflow_run_event_mock.assert_called_once_with(
        workflow=workflow,
        user=owner,
    )
    workflow_run_mock.assert_called_once_with(
        user=owner,
        auth_type=AuthTokenType.USER,
        workflow=workflow,
    )
    sub_workflow_run_event_mock.assert_not_called()
    sub_workflow_run_mock.assert_not_called()
    start_next_mock.assert_called_once_with()
    check_delay_workflow_mock.assert_called_once_with()
    send_workflow_started_webhook_mock.assert_called_once_with(
        user_id=owner.id,
        account_id=account.id,
        payload=workflow.webhook_payload(),
    )


def test_start_workflow__external__guest_workflow_starter(mocker):

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner, is_external=True)
    root_task = workflow.tasks.get(number=1)
    task_service_init_mock = mocker.patch.object(
        TaskService,
        attribute='__init__',
        return_value=None,
    )
    insert_fields_values_mock = mocker.patch(
        'src.processes.services.tasks.task.TaskService.insert_fields_values',
    )
    workflow_run_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.workflow_run_event',
    )
    workflow_run_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.workflow_run',
    )
    sub_workflow_run_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.sub_workflow_run_event',
    )
    sub_workflow_run_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.sub_workflow_run',
    )
    start_next_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._start_next_tasks',
    )
    check_delay_workflow_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.check_delay_workflow',
    )
    send_workflow_started_webhook_mock = mocker.patch(
        'src.processes.services.workflow_action'
        '.send_workflow_started_webhook.delay',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    service.start_workflow()

    # assert
    task_service_init_mock.assert_called_once_with(
        instance=root_task,
        user=owner,
    )
    insert_fields_values_mock.assert_called_once_with(
        fields_values={'workflow-starter': 'Guest'},
    )
    workflow_run_event_mock.assert_called_once_with(
        workflow=workflow,
        user=owner,
    )
    workflow_run_mock.assert_called_once_with(
        user=owner,
        auth_type=AuthTokenType.USER,
        workflow=workflow,
    )
    sub_workflow_run_event_mock.assert_not_called()
    sub_workflow_run_mock.assert_not_called()
    start_next_mock.assert_called_once_with()
    check_delay_workflow_mock.assert_called_once_with()
    send_workflow_started_webhook_mock.assert_not_called()


def test_update_tasks_status__task_pending__call_action_method(mocker):

    """ Task 2 is pending and its conditions give an action:
        the action is resolved with by_condition=False
        (the condition result is not reported on the update)
        and the resolved action is run with its kwargs,
        the workflow is not completed """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    workflow.tasks.filter(
        number__in=(1, 3),
    ).update(status=TaskStatus.COMPLETED)
    task_2 = workflow.tasks.get(number=2)
    action_method = mocker.Mock(__name__=ConditionAction.START_TASK)
    execute_conditions_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.execute_conditions',
        return_value=(action_method, True),
    )
    start_task_mock = mocker.Mock(__name__=ConditionAction.START_TASK)
    resolve_start_action_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._resolve_start_action',
        return_value=(start_task_mock, {'by_condition': False}),
    )
    resume_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.resume_task',
    )
    complete_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.complete_task',
    )
    complete_workflow_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._complete_workflow',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    service.update_tasks_status()

    # assert
    execute_conditions_mock.assert_called_once_with(task_2)
    resolve_start_action_mock.assert_called_once_with(
        task=task_2,
        action_method=action_method,
        by_condition=False,
    )
    start_task_mock.assert_called_once_with(task=task_2, by_condition=False)
    resume_task_mock.assert_not_called()
    complete_task_mock.assert_not_called()
    complete_workflow_mock.assert_not_called()


def test_update_tasks_status__pending_resolved_to_skip__call_skip(mocker):

    """ Task 2 is pending, its start action is resolved
        to skip task (e.g. no performers): the skip action is run
        with the kwargs from the resolving """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    workflow.tasks.filter(
        number__in=(1, 3),
    ).update(status=TaskStatus.COMPLETED)
    task_2 = workflow.tasks.get(number=2)
    action_method = mocker.Mock(__name__=ConditionAction.START_TASK)
    execute_conditions_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.execute_conditions',
        return_value=(action_method, True),
    )
    skip_task_mock = mocker.Mock(__name__=ConditionAction.SKIP_TASK)
    skip_kwargs = {
        'by_condition': False,
        'performers': False,
        'task_prepared': True,
    }
    resolve_start_action_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._resolve_start_action',
        return_value=(skip_task_mock, skip_kwargs),
    )
    resume_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.resume_task',
    )
    complete_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.complete_task',
    )
    complete_workflow_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._complete_workflow',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    service.update_tasks_status()

    # assert
    execute_conditions_mock.assert_called_once_with(task_2)
    resolve_start_action_mock.assert_called_once_with(
        task=task_2,
        action_method=action_method,
        by_condition=False,
    )
    skip_task_mock.assert_called_once_with(
        task=task_2,
        by_condition=False,
        performers=False,
        task_prepared=True,
    )
    resume_task_mock.assert_not_called()
    complete_task_mock.assert_not_called()
    complete_workflow_mock.assert_not_called()


def test_update_tasks_status__task_pending_no_action__not_call(mocker):

    """ Task 2 is pending and its conditions give no action:
        nothing is resolved or run, the workflow is not completed
        because the pending task remains """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    workflow.tasks.filter(
        number__in=(1, 3),
    ).update(status=TaskStatus.COMPLETED)
    task_2 = workflow.tasks.get(number=2)
    execute_conditions_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.execute_conditions',
        return_value=(None, False),
    )
    resolve_start_action_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._resolve_start_action',
    )
    resume_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.resume_task',
    )
    complete_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.complete_task',
    )
    complete_workflow_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._complete_workflow',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    service.update_tasks_status()

    # assert
    execute_conditions_mock.assert_called_once_with(task_2)
    resolve_start_action_mock.assert_not_called()
    resume_task_mock.assert_not_called()
    complete_task_mock.assert_not_called()
    complete_workflow_mock.assert_not_called()


def test_update_tasks_status__active_start_task_expired__resume(mocker):

    """ Task 1 is delayed, its delay is expired and the start
        condition still passes: the task is resumed,
        it is not completed because it is not active yet """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    workflow.tasks.filter(
        number__in=(2, 3),
    ).update(status=TaskStatus.COMPLETED)
    task = workflow.tasks.get(number=1)
    task.status = TaskStatus.DELAYED
    task.save(update_fields=['status'])
    Delay.objects.create(
        task=task,
        workflow=workflow,
        duration=timedelta(seconds=-1),
        start_date=timezone.now(),
    )
    action_method = mocker.Mock(__name__=ConditionAction.START_TASK)
    execute_conditions_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.execute_conditions',
        return_value=(action_method, False),
    )
    resolve_start_action_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._resolve_start_action',
    )
    resume_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.resume_task',
    )
    complete_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.complete_task',
    )
    complete_workflow_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._complete_workflow',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    service.update_tasks_status()

    # assert
    execute_conditions_mock.assert_called_once_with(task)
    resolve_start_action_mock.assert_not_called()
    action_method.assert_not_called()
    resume_task_mock.assert_called_once_with(task)
    complete_task_mock.assert_not_called()
    complete_workflow_mock.assert_not_called()


def test_update_tasks_status__delayed_not_expired__not_resume(mocker):

    """ Task 1 is delayed, its delay is not expired yet
        and the start condition passes: the task stays delayed,
        it is not resumed and not completed """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    workflow.tasks.filter(
        number__in=(2, 3),
    ).update(status=TaskStatus.COMPLETED)
    task = workflow.tasks.get(number=1)
    task.status = TaskStatus.DELAYED
    task.save(update_fields=['status'])
    Delay.objects.create(
        task=task,
        workflow=workflow,
        duration=timedelta(hours=1),
        start_date=timezone.now(),
    )
    action_method = mocker.Mock(__name__=ConditionAction.START_TASK)
    execute_conditions_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.execute_conditions',
        return_value=(action_method, False),
    )
    resolve_start_action_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._resolve_start_action',
    )
    resume_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.resume_task',
    )
    complete_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.complete_task',
    )
    complete_workflow_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._complete_workflow',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    service.update_tasks_status()

    # assert
    execute_conditions_mock.assert_called_once_with(task)
    resolve_start_action_mock.assert_not_called()
    action_method.assert_not_called()
    resume_task_mock.assert_not_called()
    complete_task_mock.assert_not_called()
    complete_workflow_mock.assert_not_called()


def test_update_tasks_status__delayed_without_delay__resume(mocker):

    """ Task 1 is delayed but has no active delay
        and the start condition passes: the task is resumed """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    workflow.tasks.filter(
        number__in=(2, 3),
    ).update(status=TaskStatus.COMPLETED)
    task = workflow.tasks.get(number=1)
    task.status = TaskStatus.DELAYED
    task.save(update_fields=['status'])
    action_method = mocker.Mock(__name__=ConditionAction.START_TASK)
    execute_conditions_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.execute_conditions',
        return_value=(action_method, False),
    )
    resolve_start_action_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._resolve_start_action',
    )
    resume_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.resume_task',
    )
    complete_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.complete_task',
    )
    complete_workflow_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._complete_workflow',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    service.update_tasks_status()

    # assert
    execute_conditions_mock.assert_called_once_with(task)
    resolve_start_action_mock.assert_not_called()
    action_method.assert_not_called()
    resume_task_mock.assert_called_once_with(task)
    complete_task_mock.assert_not_called()
    complete_workflow_mock.assert_not_called()


def test_update_tasks_status__active_start_task_completable__complete(mocker):

    """ Task 1 is active, all its performers have completed it
        and the start condition still passes: the task
        is completed """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    workflow.tasks.filter(
        number__in=(2, 3),
    ).update(status=TaskStatus.COMPLETED)
    task = workflow.tasks.get(number=1)
    task.taskperformer_set.update(
        is_completed=True,
        date_completed=timezone.now(),
    )
    action_method = mocker.Mock(__name__=ConditionAction.START_TASK)
    execute_conditions_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.execute_conditions',
        return_value=(action_method, False),
    )
    resolve_start_action_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._resolve_start_action',
    )
    resume_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.resume_task',
    )
    complete_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.complete_task',
    )
    complete_workflow_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._complete_workflow',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    service.update_tasks_status()

    # assert
    execute_conditions_mock.assert_called_once_with(task)
    resolve_start_action_mock.assert_not_called()
    action_method.assert_not_called()
    resume_task_mock.assert_not_called()
    complete_task_mock.assert_called_once_with(task=task)
    complete_workflow_mock.assert_not_called()


def test_update_tasks_status__active_not_completable__not_complete(mocker):

    """ Task 1 is active, its performer has not completed it
        and the start condition still passes: the task stays
        active, it is not completed """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    workflow.tasks.filter(
        number__in=(2, 3),
    ).update(status=TaskStatus.COMPLETED)
    task = workflow.tasks.get(number=1)
    action_method = mocker.Mock(__name__=ConditionAction.START_TASK)
    execute_conditions_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.execute_conditions',
        return_value=(action_method, False),
    )
    resolve_start_action_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._resolve_start_action',
    )
    resume_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.resume_task',
    )
    complete_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.complete_task',
    )
    complete_workflow_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._complete_workflow',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    service.update_tasks_status()

    # assert
    execute_conditions_mock.assert_called_once_with(task)
    resolve_start_action_mock.assert_not_called()
    action_method.assert_not_called()
    resume_task_mock.assert_not_called()
    complete_task_mock.assert_not_called()
    complete_workflow_mock.assert_not_called()


def test_update_tasks_status__active_other_action__call_action_method(mocker):

    """ Task 1 is active and its conditions now give the skip
        action: the action is run directly without resolving,
        the task is not resumed or completed """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    workflow.tasks.filter(
        number__in=(2, 3),
    ).update(status=TaskStatus.COMPLETED)
    task = workflow.tasks.get(number=1)
    action_method = mocker.Mock(__name__=ConditionAction.SKIP_TASK)
    execute_conditions_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.execute_conditions',
        return_value=(action_method, True),
    )
    resolve_start_action_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._resolve_start_action',
    )
    resume_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.resume_task',
    )
    complete_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.complete_task',
    )
    complete_workflow_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._complete_workflow',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    service.update_tasks_status()

    # assert
    execute_conditions_mock.assert_called_once_with(task)
    resolve_start_action_mock.assert_not_called()
    action_method.assert_called_once_with(task=task)
    resume_task_mock.assert_not_called()
    complete_task_mock.assert_not_called()
    complete_workflow_mock.assert_not_called()


def test_update_tasks_status__workflow_completed__stop_updating(mocker):

    """ Tasks 2 and 3 are pending, the workflow is completed
        after the action of task 2 (e.g. end workflow):
        task 3 is not evaluated and the workflow
        is not completed again """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    workflow.tasks.filter(number=1).update(status=TaskStatus.COMPLETED)
    workflow.status = WorkflowStatus.DONE
    workflow.save(update_fields=['status'])
    task_2 = workflow.tasks.get(number=2)
    action_method = mocker.Mock(__name__=ConditionAction.END_WORKFLOW)
    execute_conditions_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.execute_conditions',
        return_value=(action_method, True),
    )
    end_process_mock = mocker.Mock(__name__=ConditionAction.END_WORKFLOW)
    resolve_start_action_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._resolve_start_action',
        return_value=(end_process_mock, {'by_condition': False}),
    )
    resume_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.resume_task',
    )
    complete_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.complete_task',
    )
    complete_workflow_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._complete_workflow',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    service.update_tasks_status()

    # assert
    execute_conditions_mock.assert_called_once_with(task_2)
    resolve_start_action_mock.assert_called_once_with(
        task=task_2,
        action_method=action_method,
        by_condition=False,
    )
    end_process_mock.assert_called_once_with(task=task_2, by_condition=False)
    resume_task_mock.assert_not_called()
    complete_task_mock.assert_not_called()
    complete_workflow_mock.assert_not_called()


def test_update_tasks_status__no_apd_after_loop__call_complete_wf(mocker):

    """ All tasks are completed: no conditions are evaluated
        and the running workflow is completed """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    workflow.tasks.update(status=TaskStatus.COMPLETED)
    execute_conditions_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.execute_conditions',
    )
    resolve_start_action_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._resolve_start_action',
    )
    resume_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.resume_task',
    )
    complete_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.complete_task',
    )
    complete_workflow_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._complete_workflow',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    service.update_tasks_status()

    # assert
    execute_conditions_mock.assert_not_called()
    resolve_start_action_mock.assert_not_called()
    resume_task_mock.assert_not_called()
    complete_task_mock.assert_not_called()
    complete_workflow_mock.assert_called_once_with()


def test_complete_task_for_user__one_user_performer__ok(mocker):

    """Completing a task with a single direct user performer and no
    output field values provided.

    The task is completed successfully, field updates are skipped,
    and the task transitions to a fully completed state.
    """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    user = create_test_admin(account=account)
    workflow = create_test_workflow(user=owner, tasks_count=1)
    task = workflow.tasks.get(number=1)
    task.taskperformer_set.all().delete()
    TaskPerformer.objects.create(
        task_id=task.id,
        user_id=user.id,
    )
    is_superuser = False
    auth_type = AuthTokenType.USER

    task_field_service_init_mock = mocker.patch.object(
        TaskFieldService,
        attribute='__init__',
        return_value=None,
    )
    partial_update_field_mock = mocker.patch(
        'src.processes.services.tasks.field.TaskFieldService'
        '.partial_update',
    )
    send_task_completed_websocket_mock = mocker.patch(
        'src.processes.services.workflow_action'
        '.send_task_completed_websocket.delay',
    )
    can_be_completed_mock = mocker.patch(
        'src.processes.services.workflow_action.Task.can_be_completed',
        return_value=True,
    )
    complete_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.complete_task',
    )
    task_completed_analytics_mock = mocker.patch(
        'src.processes.services.workflow_action.AnalyticService'
        '.task_completed',
    )
    task_complete_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.task_complete_event',
    )
    task_complete_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.task_complete',
    )
    service = WorkflowActionService(
        user=user,
        workflow=workflow,
        auth_type=auth_type,
        is_superuser=is_superuser,
    )

    # act
    result = service.complete_task_for_user(task=task)

    # assert
    assert result.id == task.id
    task_field_service_init_mock.assert_not_called()
    partial_update_field_mock.assert_not_called()
    send_task_completed_websocket_mock.assert_not_called()
    can_be_completed_mock.assert_called_once_with(by_user=user)
    complete_task_mock.assert_called_once_with(task=task)
    task_completed_analytics_mock.assert_called_once_with(
        user=user,
        is_superuser=is_superuser,
        auth_type=auth_type,
        workflow=workflow,
        task=task,
    )
    task_complete_event_mock.assert_called_once_with(
        task=task,
        user=user,
    )
    task_complete_mock.assert_called_once_with(
        user=user,
        auth_type=auth_type,
        task=task,
    )


def test_complete_task_for_user__with_fields_values__ok(mocker):

    """Completing a task with explicit output field values provided.

    When a group performer completes a task and passes field values,
    the output fields are updated with the provided values and the
    task is completed successfully.
    """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    user = create_test_admin(account=account)
    workflow = create_test_workflow(user=owner, tasks_count=1)
    task = workflow.tasks.get(number=1)
    group = create_test_group(account=account, users=[user])
    task.taskperformer_set.all().delete()
    TaskPerformer.objects.create(
        task_id=task.id,
        group=group,
        type=PerformerType.GROUP,
    )
    task_field = TaskField.objects.create(
        task=task,
        workflow=workflow,
        account=account,
        name='Output field',
        type=FieldType.STRING,
        api_name='output-field-1',
        order=0,
    )
    is_superuser = False
    auth_type = AuthTokenType.USER

    task_field_service_init_mock = mocker.patch.object(
        TaskFieldService,
        attribute='__init__',
        return_value=None,
    )
    partial_update_field_mock = mocker.patch(
        'src.processes.services.tasks.field.TaskFieldService'
        '.partial_update',
    )
    send_task_completed_websocket_mock = mocker.patch(
        'src.processes.services.workflow_action'
        '.send_task_completed_websocket.delay',
    )
    can_be_completed_mock = mocker.patch(
        'src.processes.services.workflow_action.Task.can_be_completed',
        return_value=True,
    )
    complete_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.complete_task',
    )
    task_completed_analytics_mock = mocker.patch(
        'src.processes.services.workflow_action.AnalyticService'
        '.task_completed',
    )
    task_complete_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.task_complete_event',
    )
    task_complete_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.task_complete',
    )
    service = WorkflowActionService(
        user=user,
        workflow=workflow,
        auth_type=auth_type,
        is_superuser=is_superuser,
    )

    # act
    result = service.complete_task_for_user(
        task=task,
        fields_values={'output-field-1': 'test value'},
    )

    # assert
    assert result.id == task.id
    task_field_service_init_mock.assert_called_once_with(
        user=user,
        instance=task_field,
        is_superuser=is_superuser,
        auth_type=auth_type,
    )
    partial_update_field_mock.assert_called_once_with(
        value='test value',
        force_save=True,
    )
    send_task_completed_websocket_mock.assert_not_called()
    can_be_completed_mock.assert_called_once_with(by_user=user)
    complete_task_mock.assert_called_once_with(task=task)
    task_completed_analytics_mock.assert_called_once_with(
        user=user,
        is_superuser=is_superuser,
        auth_type=auth_type,
        workflow=workflow,
        task=task,
    )
    task_complete_event_mock.assert_called_once_with(
        task=task,
        user=user,
    )
    task_complete_mock.assert_called_once_with(
        user=user,
        auth_type=auth_type,
        task=task,
    )


def test_complete_task_for_user__workflow_delayed__raise_exception(mocker):

    """Attempting to complete a task on a delayed workflow.

    Raises CompleteDelayedWorkflow since tasks cannot be completed
    while the workflow is in a delayed state.
    """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner, status=WorkflowStatus.DELAYED)
    task = workflow.tasks.get(number=1)
    task_field_service_init_mock = mocker.patch.object(
        TaskFieldService,
        attribute='__init__',
        return_value=None,
    )
    partial_update_field_mock = mocker.patch(
        'src.processes.services.tasks.field.TaskFieldService'
        '.partial_update',
    )
    complete_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.complete_task',
    )
    send_task_deleted_notification_mock = mocker.patch(
        'src.processes.services.workflow_action'
        '.send_task_deleted_notification.delay',
    )
    send_task_completed_websocket_mock = mocker.patch(
        'src.processes.services.workflow_action'
        '.send_task_completed_websocket.delay',
    )
    can_be_completed_mock = mocker.patch(
        'src.processes.services.workflow_action.Task.can_be_completed',
        return_value=True,
    )
    task_complete_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.task_complete_event',
    )
    task_complete_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.task_complete',
    )
    task_completed_analytics_mock = mocker.patch(
        'src.processes.services.workflow_action.AnalyticService'
        '.task_completed',
    )
    is_superuser = False
    auth_type = AuthTokenType.USER
    service = WorkflowActionService(
        user=owner,
        workflow=workflow,
        auth_type=auth_type,
        is_superuser=is_superuser,
    )

    # act
    with pytest.raises(exceptions.CompleteDelayedWorkflow) as ex:
        service.complete_task_for_user(task=task)

    # assert
    assert ex.value.message == str(messages.MSG_PW_0004)
    task_field_service_init_mock.assert_not_called()
    partial_update_field_mock.assert_not_called()
    can_be_completed_mock.assert_not_called()
    send_task_completed_websocket_mock.assert_not_called()
    task_completed_analytics_mock.assert_not_called()
    task_complete_event_mock.assert_not_called()
    task_complete_mock.assert_not_called()
    complete_task_mock.assert_not_called()
    send_task_deleted_notification_mock.assert_not_called()


def test_complete_task_for_user__workflow_completed__raise_exception(mocker):

    """Attempting to complete a task on an already-finished workflow.

    Raises CompleteCompletedWorkflow since the workflow has already
    reached its final state.
    """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner, status=WorkflowStatus.DONE)
    task = workflow.tasks.get(number=1)
    task_field_service_init_mock = mocker.patch.object(
        TaskFieldService,
        attribute='__init__',
        return_value=None,
    )
    partial_update_field_mock = mocker.patch(
        'src.processes.services.tasks.field.TaskFieldService'
        '.partial_update',
    )
    complete_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.complete_task',
    )
    send_task_deleted_notification_mock = mocker.patch(
        'src.processes.services.workflow_action'
        '.send_task_deleted_notification.delay',
    )
    send_task_completed_websocket_mock = mocker.patch(
        'src.processes.services.workflow_action'
        '.send_task_completed_websocket.delay',
    )
    can_be_completed_mock = mocker.patch(
        'src.processes.services.workflow_action.Task.can_be_completed',
        return_value=True,
    )
    task_complete_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.task_complete_event',
    )
    task_complete_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.task_complete',
    )
    task_completed_analytics_mock = mocker.patch(
        'src.processes.services.workflow_action.AnalyticService'
        '.task_completed',
    )
    is_superuser = False
    auth_type = AuthTokenType.USER
    service = WorkflowActionService(
        user=owner,
        workflow=workflow,
        auth_type=auth_type,
        is_superuser=is_superuser,
    )

    # act
    with pytest.raises(exceptions.CompleteCompletedWorkflow) as ex:
        service.complete_task_for_user(task=task)

    # assert
    assert ex.value.message == str(messages.MSG_PW_0008)
    task_field_service_init_mock.assert_not_called()
    partial_update_field_mock.assert_not_called()
    can_be_completed_mock.assert_not_called()
    send_task_completed_websocket_mock.assert_not_called()
    task_completed_analytics_mock.assert_not_called()
    task_complete_event_mock.assert_not_called()
    task_complete_mock.assert_not_called()
    complete_task_mock.assert_not_called()
    send_task_deleted_notification_mock.assert_not_called()


@pytest.mark.parametrize('status', TaskStatus.INACTIVE_STATUS)
def test_complete_task_for_user__task_inactive__raise_exception(
    mocker,
    status,
):

    """Attempting to complete a task that has an inactive status.

    Parametrized over all TaskStatus.INACTIVE_STATUS values.
    Raises CompleteInactiveTask since only active tasks can be completed.
    """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=1)
    task.status = status
    task.save()

    create_test_workflow(
        user=owner,
        tasks_count=1,
        ancestor_task=task,
    )
    task_field_service_init_mock = mocker.patch.object(
        TaskFieldService,
        attribute='__init__',
        return_value=None,
    )
    partial_update_field_mock = mocker.patch(
        'src.processes.services.tasks.field.TaskFieldService'
        '.partial_update',
    )
    complete_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.complete_task',
    )
    send_task_deleted_notification_mock = mocker.patch(
        'src.processes.services.workflow_action'
        '.send_task_deleted_notification.delay',
    )
    send_task_completed_websocket_mock = mocker.patch(
        'src.processes.services.workflow_action'
        '.send_task_completed_websocket.delay',
    )
    can_be_completed_mock = mocker.patch(
        'src.processes.services.workflow_action.Task.can_be_completed',
        return_value=True,
    )
    task_complete_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.task_complete_event',
    )
    task_complete_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.task_complete',
    )
    task_completed_analytics_mock = mocker.patch(
        'src.processes.services.workflow_action.AnalyticService'
        '.task_completed',
    )
    is_superuser = False
    auth_type = AuthTokenType.USER
    service = WorkflowActionService(
        user=owner,
        workflow=workflow,
        auth_type=auth_type,
        is_superuser=is_superuser,
    )

    # act
    with pytest.raises(exceptions.CompleteInactiveTask) as ex:
        service.complete_task_for_user(task=task)

    # assert
    assert ex.value.message == str(messages.MSG_PW_0086)
    task_field_service_init_mock.assert_not_called()
    partial_update_field_mock.assert_not_called()
    can_be_completed_mock.assert_not_called()
    send_task_completed_websocket_mock.assert_not_called()
    task_completed_analytics_mock.assert_not_called()
    task_complete_event_mock.assert_not_called()
    task_complete_mock.assert_not_called()
    complete_task_mock.assert_not_called()
    send_task_deleted_notification_mock.assert_not_called()


def test_complete_task_for_user__user_not_performer__raise(mocker):

    """Attempting to complete a task by a user who is not a performer.

    Raises UserNotPerformer when _get_performers_for_user returns None
    and the user is not an account owner.
    """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    user = create_test_admin(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=1)
    create_test_workflow(
        user=owner,
        tasks_count=1,
        ancestor_task=task,
    )
    task_field_service_init_mock = mocker.patch.object(
        TaskFieldService,
        attribute='__init__',
        return_value=None,
    )
    partial_update_field_mock = mocker.patch(
        'src.processes.services.tasks.field.TaskFieldService'
        '.partial_update',
    )
    complete_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.complete_task',
    )
    send_task_deleted_notification_mock = mocker.patch(
        'src.processes.services.workflow_action'
        '.send_task_deleted_notification.delay',
    )
    send_task_completed_websocket_mock = mocker.patch(
        'src.processes.services.workflow_action'
        '.send_task_completed_websocket.delay',
    )
    can_be_completed_mock = mocker.patch(
        'src.processes.services.workflow_action.Task.can_be_completed',
        return_value=True,
    )
    task_complete_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.task_complete_event',
    )
    task_complete_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.task_complete',
    )
    task_completed_analytics_mock = mocker.patch(
        'src.processes.services.workflow_action.AnalyticService'
        '.task_completed',
    )
    is_superuser = False
    auth_type = AuthTokenType.USER
    service = WorkflowActionService(
        user=user,
        workflow=workflow,
        auth_type=auth_type,
        is_superuser=is_superuser,
    )
    get_performers_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService.'
        '_get_performers_for_user',
        return_value=None,
    )
    complete_performers_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService.'
        '_complete_performers_for_user',
    )

    # act
    with pytest.raises(exceptions.UserNotPerformer) as ex:
        service.complete_task_for_user(task=task)

    # assert
    assert ex.value.message == str(messages.MSG_PW_0087)
    get_performers_mock.assert_called_once_with(task)
    complete_performers_mock.assert_not_called()
    task_field_service_init_mock.assert_not_called()
    partial_update_field_mock.assert_not_called()
    can_be_completed_mock.assert_not_called()
    send_task_completed_websocket_mock.assert_not_called()
    task_completed_analytics_mock.assert_not_called()
    task_complete_event_mock.assert_not_called()
    task_complete_mock.assert_not_called()
    complete_task_mock.assert_not_called()
    send_task_deleted_notification_mock.assert_not_called()


def test_complete_task_for_user__checklist_incomplete__raise_exception(
    mocker,
):

    """Attempting to complete a task with incomplete checklists.

    Raises ChecklistIncompleted since all checklists must be marked
    as done before the task can be completed.
    """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=1)
    task_field_service_init_mock = mocker.patch.object(
        TaskFieldService,
        attribute='__init__',
        return_value=None,
    )
    partial_update_field_mock = mocker.patch(
        'src.processes.services.tasks.field.TaskFieldService'
        '.partial_update',
    )
    complete_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.complete_task',
    )
    send_task_deleted_notification_mock = mocker.patch(
        'src.processes.services.workflow_action'
        '.send_task_deleted_notification.delay',
    )
    send_task_completed_websocket_mock = mocker.patch(
        'src.processes.services.workflow_action'
        '.send_task_completed_websocket.delay',
    )
    can_be_completed_mock = mocker.patch(
        'src.processes.services.workflow_action.Task.can_be_completed',
        return_value=True,
    )
    checklists_completed_mock = mocker.patch(
        'src.processes.services.workflow_action.Task.checklists_completed',
        mocker.PropertyMock(return_value=False),
    )
    task_complete_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.task_complete_event',
    )
    task_complete_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.task_complete',
    )
    task_completed_analytics_mock = mocker.patch(
        'src.processes.services.workflow_action.AnalyticService'
        '.task_completed',
    )
    is_superuser = False
    auth_type = AuthTokenType.USER
    service = WorkflowActionService(
        user=owner,
        workflow=workflow,
        auth_type=auth_type,
        is_superuser=is_superuser,
    )

    # act
    with pytest.raises(exceptions.ChecklistIncompleted) as ex:
        service.complete_task_for_user(task=task)

    # assert
    assert ex.value.message == str(messages.MSG_PW_0006)
    checklists_completed_mock.assert_called_once_with()
    task_field_service_init_mock.assert_not_called()
    partial_update_field_mock.assert_not_called()
    can_be_completed_mock.assert_not_called()
    send_task_completed_websocket_mock.assert_not_called()
    task_completed_analytics_mock.assert_not_called()
    task_complete_event_mock.assert_not_called()
    task_complete_mock.assert_not_called()
    complete_task_mock.assert_not_called()
    send_task_deleted_notification_mock.assert_not_called()


def test_complete_task_for_user__sub_wf_running__raise_exception(mocker):

    """Attempting to complete a task that has a running sub-workflow.

    Raises SubWorkflowsIncompleted since all child sub-workflows
    must finish before the parent task can be completed.
    """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=1)
    create_test_workflow(
        user=owner,
        tasks_count=1,
        ancestor_task=task,
    )
    task_field_service_init_mock = mocker.patch.object(
        TaskFieldService,
        attribute='__init__',
        return_value=None,
    )
    partial_update_field_mock = mocker.patch(
        'src.processes.services.tasks.field.TaskFieldService'
        '.partial_update',
    )
    complete_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.complete_task',
    )
    send_task_deleted_notification_mock = mocker.patch(
        'src.processes.services.workflow_action'
        '.send_task_deleted_notification.delay',
    )
    send_task_completed_websocket_mock = mocker.patch(
        'src.processes.services.workflow_action'
        '.send_task_completed_websocket.delay',
    )
    can_be_completed_mock = mocker.patch(
        'src.processes.services.workflow_action.Task.can_be_completed',
        return_value=True,
    )
    task_complete_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.task_complete_event',
    )
    task_complete_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.task_complete',
    )
    task_completed_analytics_mock = mocker.patch(
        'src.processes.services.workflow_action.AnalyticService'
        '.task_completed',
    )
    is_superuser = False
    auth_type = AuthTokenType.USER
    service = WorkflowActionService(
        user=owner,
        workflow=workflow,
        auth_type=auth_type,
        is_superuser=is_superuser,
    )

    # act
    with pytest.raises(exceptions.SubWorkflowsIncompleted) as ex:
        service.complete_task_for_user(task=task)

    # assert
    assert ex.value.message == str(messages.MSG_PW_0070)
    task_field_service_init_mock.assert_not_called()
    partial_update_field_mock.assert_not_called()
    can_be_completed_mock.assert_not_called()
    send_task_completed_websocket_mock.assert_not_called()
    task_completed_analytics_mock.assert_not_called()
    task_complete_event_mock.assert_not_called()
    task_complete_mock.assert_not_called()
    complete_task_mock.assert_not_called()
    send_task_deleted_notification_mock.assert_not_called()


def test_complete_task_for_user__account_owner_no_performer__force_complete(
    mocker,
):

    """Account owner who is not a direct performer force-completes
    the task.

    The owner bypasses performer and can_be_completed checks and
    directly completes the task.
    """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    user = create_test_admin(account=account)
    workflow = create_test_workflow(user=user)
    task = workflow.tasks.get(number=1)
    task_field_service_init_mock = mocker.patch.object(
        TaskFieldService,
        attribute='__init__',
        return_value=None,
    )
    partial_update_field_mock = mocker.patch(
        'src.processes.services.tasks.field.TaskFieldService'
        '.partial_update',
    )
    complete_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.complete_task',
    )
    send_task_deleted_notification_mock = mocker.patch(
        'src.processes.services.workflow_action'
        '.send_task_deleted_notification.delay',
    )
    send_task_completed_websocket_mock = mocker.patch(
        'src.processes.services.workflow_action'
        '.send_task_completed_websocket.delay',
    )
    can_be_completed_mock = mocker.patch(
        'src.processes.services.workflow_action.Task.can_be_completed',
        return_value=True,
    )
    task_complete_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.task_complete_event',
    )
    task_complete_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.task_complete',
    )
    task_completed_analytics_mock = mocker.patch(
        'src.processes.services.workflow_action.AnalyticService'
        '.task_completed',
    )
    is_superuser = False
    auth_type = AuthTokenType.USER
    service = WorkflowActionService(
        user=owner,
        workflow=workflow,
        auth_type=auth_type,
        is_superuser=is_superuser,
    )

    # act
    result = service.complete_task_for_user(task=task)

    # assert
    assert result.id == task.id
    task_field_service_init_mock.assert_not_called()
    partial_update_field_mock.assert_not_called()
    can_be_completed_mock.assert_not_called()
    send_task_completed_websocket_mock.assert_not_called()
    task_completed_analytics_mock.assert_called_once_with(
        user=owner,
        is_superuser=is_superuser,
        auth_type=auth_type,
        workflow=workflow,
        task=task,
    )
    task_complete_event_mock.assert_called_once_with(task=task, user=owner)
    task_complete_mock.assert_called_once_with(
        user=owner,
        auth_type=auth_type,
        task=task,
    )
    complete_task_mock.assert_called_once_with(task=task)
    send_task_deleted_notification_mock.assert_not_called()


def test_complete_task_for_user__user_performer_last_completion__ok(
    mocker,
):

    """Direct user performer completes the task as the last (or only)
    required performer.

    Since can_be_completed returns True, the task transitions to a
    fully completed state.
    """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    user = create_test_admin(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=1)
    task.taskperformer_set.all().delete()
    TaskPerformer.objects.create(
        task_id=task.id,
        user_id=user.id,
    )
    task_field_service_init_mock = mocker.patch.object(
        TaskFieldService,
        attribute='__init__',
        return_value=None,
    )
    partial_update_field_mock = mocker.patch(
        'src.processes.services.tasks.field.TaskFieldService'
        '.partial_update',
    )
    task_can_be_completed_mock = mocker.patch(
        'src.processes.services.workflow_action.Task.can_be_completed',
        return_value=True,
    )
    complete_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.complete_task',
    )
    send_task_completed_websocket_mock = mocker.patch(
        'src.processes.services.workflow_action'
        '.send_task_completed_websocket.delay',
    )
    send_task_deleted_notification_mock = mocker.patch(
        'src.processes.services.workflow_action'
        '.send_task_deleted_notification.delay',
    )
    task_complete_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.task_complete_event',
    )
    task_complete_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.task_complete',
    )
    task_completed_analytics_mock = mocker.patch(
        'src.processes.services.workflow_action.AnalyticService'
        '.task_completed',
    )
    is_superuser = False
    auth_type = AuthTokenType.USER
    service = WorkflowActionService(
        user=user,
        workflow=workflow,
        auth_type=auth_type,
        is_superuser=is_superuser,
    )

    # act
    result = service.complete_task_for_user(task=task)

    # assert
    assert result.id == task.id
    task_field_service_init_mock.assert_not_called()
    partial_update_field_mock.assert_not_called()
    send_task_completed_websocket_mock.assert_not_called()
    task_can_be_completed_mock.assert_called_once_with(by_user=user)
    task_completed_analytics_mock.assert_called_once_with(
        user=user,
        is_superuser=is_superuser,
        auth_type=auth_type,
        workflow=workflow,
        task=task,
    )
    task_complete_event_mock.assert_called_once_with(task=task, user=user)
    task_complete_mock.assert_called_once_with(
        user=user,
        auth_type=auth_type,
        task=task,
    )
    complete_task_mock.assert_called_once_with(task=task)
    send_task_deleted_notification_mock.assert_not_called()


def test_complete_task_for_user__user_performer_first_completion__ok(
    mocker,
):

    """Direct user performer completes the task as the first of multiple
    required performers (can_be_completed=False).

    _complete_performers_for_user is called and a websocket notification
    is sent, but the task itself remains active.
    """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    user = create_test_admin(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=1)
    task.taskperformer_set.all().delete()
    task_performer = TaskPerformer.objects.create(
        task_id=task.id,
        user_id=user.id,
    )
    performers = [task_performer]
    task_field_service_init_mock = mocker.patch.object(
        TaskFieldService,
        attribute='__init__',
        return_value=None,
    )
    partial_update_field_mock = mocker.patch(
        'src.processes.services.tasks.field.TaskFieldService'
        '.partial_update',
    )
    task_can_be_completed_mock = mocker.patch(
        'src.processes.services.workflow_action.Task.can_be_completed',
        return_value=False,
    )
    complete_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.complete_task',
    )
    send_task_completed_websocket_mock = mocker.patch(
        'src.processes.services.workflow_action'
        '.send_task_completed_websocket.delay',
    )
    task_complete_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.task_complete_event',
    )
    task_complete_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.task_complete',
    )
    task_completed_analytics_mock = mocker.patch(
        'src.processes.services.workflow_action.AnalyticService'
        '.task_completed',
    )
    is_superuser = False
    auth_type = AuthTokenType.USER
    service = WorkflowActionService(
        user=user,
        workflow=workflow,
        auth_type=auth_type,
        is_superuser=is_superuser,
    )
    get_performers_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService.'
        '_get_performers_for_user',
        return_value=performers,
    )
    complete_performers_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService.'
        '_complete_performers_for_user',
    )

    # act
    result = service.complete_task_for_user(task=task)

    # assert
    assert result.id == task.id
    get_performers_mock.assert_called_once_with(task)
    complete_performers_mock.assert_called_once_with(
        task=task,
        task_performers=performers,
    )
    task_field_service_init_mock.assert_not_called()
    partial_update_field_mock.assert_not_called()
    assert task_can_be_completed_mock.call_args_list == [
        mocker.call(by_user=user),
        mocker.call(),
    ]
    task_completed_analytics_mock.assert_called_once_with(
        user=user,
        is_superuser=is_superuser,
        auth_type=auth_type,
        workflow=workflow,
        task=task,
    )
    task_complete_event_mock.assert_called_once_with(task=task, user=user)
    task_complete_mock.assert_called_once_with(
        user=user,
        auth_type=auth_type,
        task=task,
    )
    send_task_completed_websocket_mock.assert_called_once_with(
        task_id=task.id,
        recipients=[(user.id, user.email)],
        account_id=task.account_id,
    )
    complete_task_mock.assert_not_called()


def test_complete_task_for_user__guest_performer_first_completion__ok(
    mocker,
):

    """Guest performer completes the task as the first of multiple
    required performers (can_be_completed=False).

    _complete_performers_for_user is called, but websocket notification
    is not sent since guests do not receive websockets.
    """

    # arrange
    account = create_test_account()
    create_test_owner(account=account)
    user = create_test_admin(account=account)
    guest = create_test_guest(account=account)
    workflow = create_test_workflow(user=user)
    task = workflow.tasks.get(number=1)
    task_performer = TaskPerformer.objects.create(
        task_id=task.id,
        user_id=guest.id,
    )
    performers = [task_performer]
    task_field_service_init_mock = mocker.patch.object(
        TaskFieldService,
        attribute='__init__',
        return_value=None,
    )
    partial_update_field_mock = mocker.patch(
        'src.processes.services.tasks.field.TaskFieldService'
        '.partial_update',
    )
    task_can_be_completed_mock = mocker.patch(
        'src.processes.services.workflow_action.Task.can_be_completed',
        return_value=False,
    )
    complete_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.complete_task',
    )
    send_task_completed_websocket_mock = mocker.patch(
        'src.processes.services.workflow_action'
        '.send_task_completed_websocket.delay',
    )
    send_task_deleted_notification_mock = mocker.patch(
        'src.processes.services.workflow_action'
        '.send_task_deleted_notification.delay',
    )
    task_complete_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.task_complete_event',
    )
    task_complete_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.task_complete',
    )
    task_completed_analytics_mock = mocker.patch(
        'src.processes.services.workflow_action.AnalyticService'
        '.task_completed',
    )
    is_superuser = False
    auth_type = AuthTokenType.USER
    service = WorkflowActionService(
        user=guest,
        workflow=workflow,
        auth_type=auth_type,
        is_superuser=is_superuser,
    )
    get_performers_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService.'
        '_get_performers_for_user',
        return_value=performers,
    )
    complete_performers_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService.'
        '_complete_performers_for_user',
    )

    # act
    result = service.complete_task_for_user(task=task)

    # assert
    assert result.id == task.id
    get_performers_mock.assert_called_once_with(task)
    complete_performers_mock.assert_called_once_with(
        task=task,
        task_performers=performers,
    )
    task_field_service_init_mock.assert_not_called()
    partial_update_field_mock.assert_not_called()
    assert task_can_be_completed_mock.call_args_list == [
        mocker.call(by_user=guest),
        mocker.call(),
    ]
    task_completed_analytics_mock.assert_called_once_with(
        user=guest,
        is_superuser=is_superuser,
        auth_type=auth_type,
        workflow=workflow,
        task=task,
    )
    task_complete_event_mock.assert_called_once_with(task=task, user=guest)
    task_complete_mock.assert_called_once_with(
        user=guest,
        auth_type=auth_type,
        task=task,
    )
    send_task_completed_websocket_mock.assert_not_called()
    send_task_deleted_notification_mock.assert_not_called()
    complete_task_mock.assert_not_called()


def test_complete_task_for_user__group_performer_one_user__ok(mocker):

    """Group performer with a single user member completes the task.

    The task is completed successfully without creating a GROUP_USER
    marker (can_be_completed returns True).
    """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    user = create_test_admin(account=account)
    workflow = create_test_workflow(user=owner, tasks_count=1)
    task = workflow.tasks.get(number=1)
    group = create_test_group(account=account, users=[user])
    task.taskperformer_set.all().delete()
    group_performer = TaskPerformer.objects.create(
        task_id=task.id,
        group=group,
        type=PerformerType.GROUP,
    )
    is_superuser = False
    auth_type = AuthTokenType.USER

    task_field_service_init_mock = mocker.patch.object(
        TaskFieldService,
        attribute='__init__',
        return_value=None,
    )
    partial_update_field_mock = mocker.patch(
        'src.processes.services.tasks.field.TaskFieldService'
        '.partial_update',
    )
    send_task_completed_websocket_mock = mocker.patch(
        'src.processes.services.workflow_action'
        '.send_task_completed_websocket.delay',
    )
    can_be_completed_mock = mocker.patch(
        'src.processes.services.workflow_action.Task.can_be_completed',
        return_value=True,
    )
    complete_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.complete_task',
    )
    task_completed_analytics_mock = mocker.patch(
        'src.processes.services.workflow_action.AnalyticService'
        '.task_completed',
    )
    task_complete_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.task_complete_event',
    )
    task_complete_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.task_complete',
    )
    service = WorkflowActionService(
        user=user,
        workflow=workflow,
        auth_type=auth_type,
        is_superuser=is_superuser,
    )

    # act
    result = service.complete_task_for_user(task=task)

    # assert
    assert result.id == task.id
    group_performer.refresh_from_db()
    assert not TaskPerformer.objects.filter(
        task_id=task.id,
        user_id=user.id,
        type=PerformerType.GROUP_USER,
    ).exists()
    task_field_service_init_mock.assert_not_called()
    partial_update_field_mock.assert_not_called()
    send_task_completed_websocket_mock.assert_not_called()
    can_be_completed_mock.assert_called_once_with(by_user=user)
    complete_task_mock.assert_called_once_with(task=task)
    task_completed_analytics_mock.assert_called_once_with(
        user=user,
        is_superuser=is_superuser,
        auth_type=auth_type,
        workflow=workflow,
        task=task,
    )
    task_complete_event_mock.assert_called_once_with(
        task=task,
        user=user,
    )
    task_complete_mock.assert_called_once_with(
        user=user,
        auth_type=auth_type,
        task=task,
    )


def test_complete_task_for_user__group_user__checklist_incomplete__raise(
    mocker,
):

    """Group performer attempting to complete a task with incomplete
    checklists.

    ChecklistIncompleted is raised before _complete_performers_for_user.
    """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    user = create_test_admin(account=account)
    workflow = create_test_workflow(user=owner, tasks_count=1)
    task = workflow.tasks.get(number=1)
    group = create_test_group(account=account, users=[user])
    task.taskperformer_set.all().delete()
    group_performer = TaskPerformer.objects.create(
        task_id=task.id,
        group=group,
        type=PerformerType.GROUP,
    )
    performers = [group_performer]
    task_field_service_init_mock = mocker.patch.object(
        TaskFieldService,
        attribute='__init__',
        return_value=None,
    )
    partial_update_field_mock = mocker.patch(
        'src.processes.services.tasks.field.TaskFieldService'
        '.partial_update',
    )
    complete_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.complete_task',
    )
    send_task_completed_websocket_mock = mocker.patch(
        'src.processes.services.workflow_action'
        '.send_task_completed_websocket.delay',
    )
    can_be_completed_mock = mocker.patch(
        'src.processes.services.workflow_action.Task.can_be_completed',
        return_value=True,
    )
    send_task_deleted_notification_mock = mocker.patch(
        'src.processes.services.workflow_action'
        '.send_task_deleted_notification.delay',
    )
    checklists_completed_mock = mocker.patch(
        'src.processes.services.workflow_action.Task.checklists_completed',
        mocker.PropertyMock(return_value=False),
    )
    task_complete_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.task_complete_event',
    )
    task_complete_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.task_complete',
    )
    task_completed_analytics_mock = mocker.patch(
        'src.processes.services.workflow_action.AnalyticService'
        '.task_completed',
    )
    is_superuser = False
    auth_type = AuthTokenType.USER
    service = WorkflowActionService(
        user=user,
        workflow=workflow,
        auth_type=auth_type,
        is_superuser=is_superuser,
    )
    get_performers_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService.'
        '_get_performers_for_user',
        return_value=performers,
    )
    complete_performers_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService.'
        '_complete_performers_for_user',
    )

    # act
    with pytest.raises(exceptions.ChecklistIncompleted) as ex:
        service.complete_task_for_user(task=task)

    # assert
    assert ex.value.message == str(messages.MSG_PW_0006)
    get_performers_mock.assert_called_once_with(task)
    complete_performers_mock.assert_not_called()
    checklists_completed_mock.assert_called_once_with()
    task_field_service_init_mock.assert_not_called()
    partial_update_field_mock.assert_not_called()
    can_be_completed_mock.assert_not_called()
    send_task_completed_websocket_mock.assert_not_called()
    task_completed_analytics_mock.assert_not_called()
    task_complete_event_mock.assert_not_called()
    task_complete_mock.assert_not_called()
    complete_task_mock.assert_not_called()
    send_task_deleted_notification_mock.assert_not_called()


def test_complete_task_for_user__group_with_output__ok(mocker):

    """Group performer completes a task that has output fields with
    provided field values.

    The output fields are updated with the provided values and the
    task is completed successfully.
    """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    user = create_test_admin(account=account)
    workflow = create_test_workflow(user=owner, tasks_count=1)
    task = workflow.tasks.get(number=1)
    group = create_test_group(account=account, users=[user])
    task.taskperformer_set.all().delete()
    TaskPerformer.objects.create(
        task_id=task.id,
        group=group,
        type=PerformerType.GROUP,
    )
    task_field = TaskField.objects.create(
        task=task,
        workflow=workflow,
        account=account,
        name='Output field',
        type=FieldType.STRING,
        api_name='output-field-1',
        order=0,
    )
    is_superuser = False
    auth_type = AuthTokenType.USER

    task_field_service_init_mock = mocker.patch.object(
        TaskFieldService,
        attribute='__init__',
        return_value=None,
    )
    partial_update_field_mock = mocker.patch(
        'src.processes.services.tasks.field.TaskFieldService'
        '.partial_update',
    )
    send_task_completed_websocket_mock = mocker.patch(
        'src.processes.services.workflow_action'
        '.send_task_completed_websocket.delay',
    )
    can_be_completed_mock = mocker.patch(
        'src.processes.services.workflow_action.Task.can_be_completed',
        return_value=True,
    )
    complete_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.complete_task',
    )
    task_completed_analytics_mock = mocker.patch(
        'src.processes.services.workflow_action.AnalyticService'
        '.task_completed',
    )
    task_complete_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.task_complete_event',
    )
    task_complete_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.task_complete',
    )
    service = WorkflowActionService(
        user=user,
        workflow=workflow,
        auth_type=auth_type,
        is_superuser=is_superuser,
    )

    # act
    result = service.complete_task_for_user(
        task=task,
        fields_values={'output-field-1': 'some value'},
    )

    # assert
    assert result.id == task.id
    task_field_service_init_mock.assert_called_once_with(
        user=user,
        instance=task_field,
        is_superuser=is_superuser,
        auth_type=auth_type,
    )
    partial_update_field_mock.assert_called_once_with(
        value='some value',
        force_save=True,
    )
    send_task_completed_websocket_mock.assert_not_called()
    complete_task_mock.assert_called_once_with(task=task)
    can_be_completed_mock.assert_called_once_with(by_user=user)
    task_completed_analytics_mock.assert_called_once_with(
        user=user,
        is_superuser=is_superuser,
        auth_type=auth_type,
        workflow=workflow,
        task=task,
    )
    task_complete_event_mock.assert_called_once_with(
        task=task,
        user=user,
    )
    task_complete_mock.assert_called_once_with(
        user=user,
        auth_type=auth_type,
        task=task,
    )


def test_complete_task_for_user__group_can_complete__ok(mocker):

    """Group performer completes the task and can_be_completed
    returns True, triggering full task completion.

    GROUP_USER is not created here — complete_task handles
    full task completion.
    """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    user = create_test_admin(account=account)
    workflow = create_test_workflow(user=owner, tasks_count=1)
    task = workflow.tasks.get(number=1)
    group = create_test_group(account=account, users=[user])
    task.taskperformer_set.all().delete()
    group_performer = TaskPerformer.objects.create(
        task_id=task.id,
        group=group,
        type=PerformerType.GROUP,
    )
    is_superuser = False
    auth_type = AuthTokenType.USER

    task_field_service_init_mock = mocker.patch.object(
        TaskFieldService,
        attribute='__init__',
        return_value=None,
    )
    partial_update_field_mock = mocker.patch(
        'src.processes.services.tasks.field.TaskFieldService'
        '.partial_update',
    )
    send_task_completed_websocket_mock = mocker.patch(
        'src.processes.services.workflow_action'
        '.send_task_completed_websocket.delay',
    )
    can_be_completed_mock = mocker.patch(
        'src.processes.services.workflow_action.Task.can_be_completed',
        return_value=True,
    )
    complete_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.complete_task',
    )
    task_completed_analytics_mock = mocker.patch(
        'src.processes.services.workflow_action.AnalyticService'
        '.task_completed',
    )
    task_complete_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.task_complete_event',
    )
    task_complete_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.task_complete',
    )
    service = WorkflowActionService(
        user=user,
        workflow=workflow,
        auth_type=auth_type,
        is_superuser=is_superuser,
    )

    # act
    result = service.complete_task_for_user(task=task)

    # assert
    assert result.id == task.id
    group_performer.refresh_from_db()
    assert not TaskPerformer.objects.filter(
        task_id=task.id,
        user_id=user.id,
        type=PerformerType.GROUP_USER,
    ).exists()
    task_field_service_init_mock.assert_not_called()
    partial_update_field_mock.assert_not_called()
    send_task_completed_websocket_mock.assert_not_called()
    can_be_completed_mock.assert_called_once_with(by_user=user)
    complete_task_mock.assert_called_once_with(task=task)
    task_completed_analytics_mock.assert_called_once_with(
        user=user,
        is_superuser=is_superuser,
        auth_type=auth_type,
        workflow=workflow,
        task=task,
    )
    task_complete_event_mock.assert_called_once_with(
        task=task,
        user=user,
    )
    task_complete_mock.assert_called_once_with(
        user=user,
        auth_type=auth_type,
        task=task,
    )


def test_complete_task_for_user__rcba_and_guest_first_completion__ok(
    mocker,
):

    """Guest USER performer completes the task with
    can_be_completed=False (first completion).

    _complete_performers_for_user is called; websocket notification is
    not sent since guests are excluded from websocket delivery.
    """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner, tasks_count=1)
    task = workflow.tasks.get(number=1)
    guest = create_test_guest(account=account)
    user_1 = create_test_admin(account=account)
    user_2 = create_test_not_admin(account=account)
    group = create_test_group(account=account, users=[user_1, user_2])
    TaskPerformer.objects.create(
        task_id=task.id,
        group=group,
        type=PerformerType.GROUP,
    )
    guest_performer = TaskPerformer.objects.create(
        task_id=task.id,
        user=guest,
        type=PerformerType.USER,
    )
    performers = [guest_performer]
    is_superuser = False
    auth_type = AuthTokenType.USER

    task_field_service_init_mock = mocker.patch.object(
        TaskFieldService,
        attribute='__init__',
        return_value=None,
    )
    partial_update_field_mock = mocker.patch(
        'src.processes.services.tasks.field.TaskFieldService'
        '.partial_update',
    )
    can_be_completed_mock = mocker.patch(
        'src.processes.services.workflow_action.Task.can_be_completed',
        return_value=False,
    )
    complete_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.complete_task',
    )
    send_task_completed_websocket_mock = mocker.patch(
        'src.processes.services.workflow_action'
        '.send_task_completed_websocket.delay',
    )
    task_completed_analytics_mock = mocker.patch(
        'src.processes.services.workflow_action.AnalyticService'
        '.task_completed',
    )
    task_complete_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.task_complete_event',
    )
    task_complete_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.task_complete',
    )
    service = WorkflowActionService(
        user=guest,
        workflow=workflow,
        auth_type=auth_type,
        is_superuser=is_superuser,
    )
    get_performers_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService.'
        '_get_performers_for_user',
        return_value=performers,
    )
    complete_performers_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService.'
        '_complete_performers_for_user',
    )

    # act
    result = service.complete_task_for_user(task=task)

    # assert
    assert result.id == task.id
    get_performers_mock.assert_called_once_with(task)
    complete_performers_mock.assert_called_once_with(
        task=task,
        task_performers=performers,
    )
    task_field_service_init_mock.assert_not_called()
    partial_update_field_mock.assert_not_called()
    assert can_be_completed_mock.call_args_list == [
        mocker.call(by_user=guest),
        mocker.call(),
    ]
    complete_task_mock.assert_not_called()
    send_task_completed_websocket_mock.assert_not_called()
    task_completed_analytics_mock.assert_called_once_with(
        user=guest,
        is_superuser=is_superuser,
        auth_type=auth_type,
        workflow=workflow,
        task=task,
    )
    task_complete_event_mock.assert_called_once_with(
        task=task,
        user=guest,
    )
    task_complete_mock.assert_called_once_with(
        user=guest,
        auth_type=auth_type,
        task=task,
    )


def test_complete_task_for_user__account_owner_not_performer__ok(mocker):

    """Account owner force-completes a task where another user is the
    direct performer.

    The owner bypasses performer and can_be_completed checks and
    directly completes the task.
    """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    user = create_test_admin(account=account)
    workflow = create_test_workflow(user=owner, tasks_count=1)
    task = workflow.tasks.get(number=1)
    task.taskperformer_set.all().delete()
    TaskPerformer.objects.create(
        task_id=task.id,
        user_id=user.id,
        type=PerformerType.USER,
    )
    is_superuser = False
    auth_type = AuthTokenType.USER

    task_field_service_init_mock = mocker.patch.object(
        TaskFieldService,
        attribute='__init__',
        return_value=None,
    )
    partial_update_field_mock = mocker.patch(
        'src.processes.services.tasks.field.TaskFieldService'
        '.partial_update',
    )
    send_task_completed_websocket_mock = mocker.patch(
        'src.processes.services.workflow_action'
        '.send_task_completed_websocket.delay',
    )
    can_be_completed_mock = mocker.patch(
        'src.processes.services.workflow_action.Task.can_be_completed',
        return_value=True,
    )
    complete_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.complete_task',
    )
    task_completed_analytics_mock = mocker.patch(
        'src.processes.services.workflow_action.AnalyticService'
        '.task_completed',
    )
    task_complete_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.task_complete_event',
    )
    task_complete_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.task_complete',
    )
    service = WorkflowActionService(
        user=owner,
        workflow=workflow,
        auth_type=auth_type,
        is_superuser=is_superuser,
    )

    # act
    result = service.complete_task_for_user(task=task)

    # assert
    assert result.id == task.id
    task_field_service_init_mock.assert_not_called()
    partial_update_field_mock.assert_not_called()
    send_task_completed_websocket_mock.assert_not_called()
    can_be_completed_mock.assert_not_called()
    complete_task_mock.assert_called_once_with(task=task)
    task_completed_analytics_mock.assert_called_once_with(
        user=owner,
        is_superuser=is_superuser,
        auth_type=auth_type,
        workflow=workflow,
        task=task,
    )
    task_complete_event_mock.assert_called_once_with(
        task=task,
        user=owner,
    )
    task_complete_mock.assert_called_once_with(
        user=owner,
        auth_type=auth_type,
        task=task,
    )


def test_complete_task_for_user__user_and_group_performer__ok(mocker):

    """Task has both a direct USER performer and a GROUP performer
    for the same user.

    The user is recognized through their direct performer record and
    the task is completed successfully.
    """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    user = create_test_admin(account=account)
    workflow = create_test_workflow(user=owner, tasks_count=1)
    task = workflow.tasks.get(number=1)
    group = create_test_group(account=account, users=[user])
    task.taskperformer_set.all().delete()
    TaskPerformer.objects.create(
        task_id=task.id,
        user_id=user.id,
        type=PerformerType.USER,
    )
    group_performer = TaskPerformer.objects.create(
        task_id=task.id,
        group=group,
        type=PerformerType.GROUP,
    )
    is_superuser = False
    auth_type = AuthTokenType.USER

    task_field_service_init_mock = mocker.patch.object(
        TaskFieldService,
        attribute='__init__',
        return_value=None,
    )
    partial_update_field_mock = mocker.patch(
        'src.processes.services.tasks.field.TaskFieldService'
        '.partial_update',
    )
    send_task_completed_websocket_mock = mocker.patch(
        'src.processes.services.workflow_action'
        '.send_task_completed_websocket.delay',
    )
    can_be_completed_mock = mocker.patch(
        'src.processes.services.workflow_action.Task.can_be_completed',
        return_value=True,
    )
    complete_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.complete_task',
    )
    task_completed_analytics_mock = mocker.patch(
        'src.processes.services.workflow_action.AnalyticService'
        '.task_completed',
    )
    task_complete_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.task_complete_event',
    )
    task_complete_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.task_complete',
    )
    service = WorkflowActionService(
        user=user,
        workflow=workflow,
        auth_type=auth_type,
        is_superuser=is_superuser,
    )

    # act
    result = service.complete_task_for_user(task=task)

    # assert
    assert result.id == task.id
    group_performer.refresh_from_db()
    assert not TaskPerformer.objects.filter(
        task_id=task.id,
        user_id=user.id,
        type=PerformerType.GROUP_USER,
    ).exists()
    task_field_service_init_mock.assert_not_called()
    partial_update_field_mock.assert_not_called()
    send_task_completed_websocket_mock.assert_not_called()
    can_be_completed_mock.assert_called_once_with(by_user=user)
    complete_task_mock.assert_called_once_with(task=task)
    task_completed_analytics_mock.assert_called_once_with(
        user=user,
        is_superuser=is_superuser,
        auth_type=auth_type,
        workflow=workflow,
        task=task,
    )
    task_complete_event_mock.assert_called_once_with(
        task=task,
        user=user,
    )
    task_complete_mock.assert_called_once_with(
        user=user,
        auth_type=auth_type,
        task=task,
    )


def test_complete_task_for_user__rcba_user_and_group_performer__ok(mocker):

    """RCBA: user is both GROUP and USER performer, neither completed.

    _get_performers_for_user returns 2 performers; complete_task_for_user
    passes them to _complete_performers_for_user.
    """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    user = create_test_admin(account=account)
    user_2 = create_test_not_admin(account=account)
    workflow = create_test_workflow(user=owner, tasks_count=1)
    task = workflow.tasks.get(number=1)
    task.require_completion_by_all = True
    task.save()
    group = create_test_group(account=account, users=[user, user_2])
    task.taskperformer_set.all().delete()
    group_performer = TaskPerformer.objects.create(
        task_id=task.id,
        group=group,
        type=PerformerType.GROUP,
    )
    user_performer = TaskPerformer.objects.create(
        task_id=task.id,
        user_id=user.id,
        type=PerformerType.USER,
    )
    performers = [group_performer, user_performer]
    is_superuser = False
    auth_type = AuthTokenType.USER

    task_field_service_init_mock = mocker.patch.object(
        TaskFieldService,
        attribute='__init__',
        return_value=None,
    )
    partial_update_mock = mocker.patch(
        'src.processes.services.tasks.field.TaskFieldService'
        '.partial_update',
    )
    can_be_completed_mock = mocker.patch(
        'src.processes.services.workflow_action.Task.can_be_completed',
        return_value=False,
    )
    complete_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.complete_task',
    )
    send_task_completed_websocket_mock = mocker.patch(
        'src.processes.services.workflow_action'
        '.send_task_completed_websocket.delay',
    )
    task_completed_mock = mocker.patch(
        'src.processes.services.workflow_action.AnalyticService'
        '.task_completed',
    )
    task_complete_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.task_complete_event',
    )
    task_complete_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.task_complete',
    )
    service = WorkflowActionService(
        user=user,
        workflow=workflow,
        auth_type=auth_type,
        is_superuser=is_superuser,
    )
    get_performers_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService.'
        '_get_performers_for_user',
        return_value=performers,
    )
    complete_performers_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService.'
        '_complete_performers_for_user',
    )

    # act
    result = service.complete_task_for_user(task=task)

    # assert
    assert result.id == task.id
    get_performers_mock.assert_called_once_with(task)
    complete_performers_mock.assert_called_once_with(
        task=task,
        task_performers=performers,
    )
    assert can_be_completed_mock.call_args_list == [
        mocker.call(by_user=user),
        mocker.call(),
    ]
    complete_task_mock.assert_not_called()
    send_task_completed_websocket_mock.assert_called_once_with(
        task_id=task.id,
        recipients=[(user.id, user.email)],
        account_id=task.account_id,
    )
    task_complete_event_mock.assert_called_once_with(
        task=task,
        user=user,
    )
    task_complete_mock.assert_called_once_with(
        user=user,
        auth_type=auth_type,
        task=task,
    )
    task_field_service_init_mock.assert_not_called()
    partial_update_mock.assert_not_called()
    task_completed_mock.assert_called_once_with(
        user=user,
        is_superuser=is_superuser,
        auth_type=auth_type,
        workflow=workflow,
        task=task,
    )


def test_complete_task_for_user__rcba_user_and_group_already_completed__raise(
    mocker,
):

    """RCBA: user is GROUP and USER performer; already completed via group.

    _get_performers_for_user raises UserAlreadyCompleteTask;
    _complete_performers_for_user is not called.
    """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    user = create_test_admin(account=account)
    user_2 = create_test_not_admin(account=account)
    workflow = create_test_workflow(user=owner, tasks_count=1)
    task = workflow.tasks.get(number=1)
    task.require_completion_by_all = True
    task.save()
    group = create_test_group(account=account, users=[user, user_2])
    task.taskperformer_set.all().delete()
    TaskPerformer.objects.create(
        task_id=task.id,
        group=group,
        type=PerformerType.GROUP,
    )
    TaskPerformer.objects.create(
        task_id=task.id,
        user_id=user.id,
        type=PerformerType.GROUP_USER,
        is_completed=True,
    )
    TaskPerformer.objects.create(
        task_id=task.id,
        user_id=user.id,
        type=PerformerType.USER,
        is_completed=False,
    )
    is_superuser = False
    auth_type = AuthTokenType.USER

    task_field_service_init_mock = mocker.patch.object(
        TaskFieldService,
        attribute='__init__',
        return_value=None,
    )
    partial_update_field_mock = mocker.patch(
        'src.processes.services.tasks.field.TaskFieldService'
        '.partial_update',
    )
    can_be_completed_mock = mocker.patch(
        'src.processes.services.workflow_action.Task.can_be_completed',
        return_value=False,
    )
    complete_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.complete_task',
    )
    send_task_completed_websocket_mock = mocker.patch(
        'src.processes.services.workflow_action'
        '.send_task_completed_websocket.delay',
    )
    task_completed_analytics_mock = mocker.patch(
        'src.processes.services.workflow_action.AnalyticService'
        '.task_completed',
    )
    task_complete_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.task_complete_event',
    )
    task_complete_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.task_complete',
    )
    service = WorkflowActionService(
        user=user,
        workflow=workflow,
        auth_type=auth_type,
        is_superuser=is_superuser,
    )
    get_performers_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService.'
        '_get_performers_for_user',
        side_effect=exceptions.UserAlreadyCompleteTask(),
    )
    complete_performers_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService.'
        '_complete_performers_for_user',
    )

    # act
    with pytest.raises(exceptions.UserAlreadyCompleteTask) as ex:
        service.complete_task_for_user(task=task)

    # assert
    assert ex.value.message == str(messages.MSG_PW_0007)
    get_performers_mock.assert_called_once_with(task)
    complete_performers_mock.assert_not_called()
    task_field_service_init_mock.assert_not_called()
    partial_update_field_mock.assert_not_called()
    can_be_completed_mock.assert_not_called()
    complete_task_mock.assert_not_called()
    send_task_completed_websocket_mock.assert_not_called()
    task_completed_analytics_mock.assert_not_called()
    task_complete_event_mock.assert_not_called()
    task_complete_mock.assert_not_called()


def test_complete_task_for_user__account_owner_in_group__ok(mocker):

    """Account owner is a member of the group performer and completes
    the task as a regular group participant (not force-completing).

    The task is completed successfully without creating a GROUP_USER
    marker.
    """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner, tasks_count=1)
    task = workflow.tasks.get(number=1)
    task.taskperformer_set.all().delete()
    group = create_test_group(account=account, users=[owner])
    group_performer = TaskPerformer.objects.create(
        task_id=task.id,
        group=group,
        type=PerformerType.GROUP,
    )
    is_superuser = False
    auth_type = AuthTokenType.USER

    task_field_service_init_mock = mocker.patch.object(
        TaskFieldService,
        attribute='__init__',
        return_value=None,
    )
    partial_update_field_mock = mocker.patch(
        'src.processes.services.tasks.field.TaskFieldService'
        '.partial_update',
    )
    send_task_completed_websocket_mock = mocker.patch(
        'src.processes.services.workflow_action'
        '.send_task_completed_websocket.delay',
    )
    can_be_completed_mock = mocker.patch(
        'src.processes.services.workflow_action.Task.can_be_completed',
        return_value=True,
    )
    complete_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.complete_task',
    )
    task_completed_analytics_mock = mocker.patch(
        'src.processes.services.workflow_action.AnalyticService'
        '.task_completed',
    )
    task_complete_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.task_complete_event',
    )
    task_complete_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.task_complete',
    )
    service = WorkflowActionService(
        user=owner,
        workflow=workflow,
        auth_type=auth_type,
        is_superuser=is_superuser,
    )

    # act
    result = service.complete_task_for_user(task=task)

    # assert
    assert result.id == task.id
    group_performer.refresh_from_db()
    assert not TaskPerformer.objects.filter(
        task_id=task.id,
        user_id=owner.id,
        type=PerformerType.GROUP_USER,
    ).exists()
    task_field_service_init_mock.assert_not_called()
    partial_update_field_mock.assert_not_called()
    send_task_completed_websocket_mock.assert_not_called()
    can_be_completed_mock.assert_called_once_with(by_user=owner)
    complete_task_mock.assert_called_once_with(task=task)
    task_completed_analytics_mock.assert_called_once_with(
        user=owner,
        is_superuser=is_superuser,
        auth_type=auth_type,
        workflow=workflow,
        task=task,
    )
    task_complete_event_mock.assert_called_once_with(
        task=task,
        user=owner,
    )
    task_complete_mock.assert_called_once_with(
        user=owner,
        auth_type=auth_type,
        task=task,
    )


def test_start_task__default_params__continue_workflow(mocker):

    """ Called with the task only (normal workflow run),
        the task has no active delay: the workflow is continued
        from the task, the task is not delayed """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=2)
    get_active_delay_mock = mocker.patch(
        'src.processes.services.workflow_action.Task.get_active_delay',
        return_value=None,
    )
    start_delay_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._start_delay_task',
    )
    start_next_tasks_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._start_next_tasks',
    )
    continue_workflow_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.continue_workflow',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    service.start_task(task=task)

    # assert
    get_active_delay_mock.assert_called_once_with()
    start_delay_task_mock.assert_not_called()
    start_next_tasks_mock.assert_not_called()
    continue_workflow_mock.assert_called_once_with(
        task=task,
        is_returned=False,
    )


def test_start_task__active_delay__delay_task_and_start_next(mocker):

    """ Normal workflow run, the task has an active delay:
        the task is delayed with this delay and the next tasks
        are started, the workflow is not continued
        from the task """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=2)
    delay = Delay.objects.create(
        task=task,
        workflow=workflow,
        duration=timedelta(hours=1),
    )
    get_active_delay_mock = mocker.patch(
        'src.processes.services.workflow_action.Task.get_active_delay',
        return_value=delay,
    )
    start_delay_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._start_delay_task',
    )
    start_next_tasks_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._start_next_tasks',
    )
    continue_workflow_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.continue_workflow',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)
    is_returned = False

    # act
    service.start_task(task=task, is_returned=is_returned)

    # assert
    get_active_delay_mock.assert_called_once_with()
    start_delay_task_mock.assert_called_once_with(task=task, delay=delay)
    start_next_tasks_mock.assert_called_once_with()
    continue_workflow_mock.assert_not_called()


def test_start_task__no_delay__continue_workflow(mocker):

    """ Normal workflow run (is_returned=False), the task
        has no active delay: the workflow is continued
        from the task with is_returned=False """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=2)
    get_active_delay_mock = mocker.patch(
        'src.processes.services.workflow_action.Task.get_active_delay',
        return_value=None,
    )
    start_delay_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._start_delay_task',
    )
    start_next_tasks_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._start_next_tasks',
    )
    continue_workflow_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.continue_workflow',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)
    is_returned = False

    # act
    service.start_task(task=task, is_returned=is_returned)

    # assert
    get_active_delay_mock.assert_called_once_with()
    start_delay_task_mock.assert_not_called()
    start_next_tasks_mock.assert_not_called()
    continue_workflow_mock.assert_called_once_with(
        task=task,
        is_returned=is_returned,
    )


def test_start_task__is_returned__continue_workflow_returned(mocker):

    """ Return to the task: the delay is not checked,
        the workflow is continued from the task
        with is_returned=True """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=2)
    get_active_delay_mock = mocker.patch(
        'src.processes.services.workflow_action.Task.get_active_delay',
    )
    start_delay_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._start_delay_task',
    )
    start_next_tasks_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._start_next_tasks',
    )
    continue_workflow_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.continue_workflow',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)
    is_returned = True

    # act
    service.start_task(task=task, is_returned=is_returned)

    # assert
    get_active_delay_mock.assert_not_called()
    start_delay_task_mock.assert_not_called()
    start_next_tasks_mock.assert_not_called()
    continue_workflow_mock.assert_called_once_with(
        task=task,
        is_returned=is_returned,
    )


def test_start_task__is_returned_active_delay__not_delay_task(mocker):

    """ Return to the task that has a delay in the template:
        the task is not delayed on return, the workflow
        is continued from the task with is_returned=True """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=2)
    Delay.objects.create(
        task=task,
        workflow=workflow,
        duration=timedelta(hours=1),
    )
    start_delay_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._start_delay_task',
    )
    start_next_tasks_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._start_next_tasks',
    )
    continue_workflow_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.continue_workflow',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)
    is_returned = True

    # act
    service.start_task(task=task, is_returned=is_returned)

    # assert
    start_delay_task_mock.assert_not_called()
    start_next_tasks_mock.assert_not_called()
    continue_workflow_mock.assert_called_once_with(
        task=task,
        is_returned=is_returned,
    )


def test_start_task__action_kwargs__ignored(mocker):

    """ Called as a condition action with by_condition
        and by_complete_task: the extra kwargs are accepted
        and do not affect the start """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=2)
    get_active_delay_mock = mocker.patch(
        'src.processes.services.workflow_action.Task.get_active_delay',
        return_value=None,
    )
    start_delay_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._start_delay_task',
    )
    start_next_tasks_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._start_next_tasks',
    )
    continue_workflow_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.continue_workflow',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)
    by_condition = True
    by_complete_task = True

    # act
    service.start_task(
        task=task,
        by_condition=by_condition,
        by_complete_task=by_complete_task,
    )

    # assert
    get_active_delay_mock.assert_called_once_with()
    start_delay_task_mock.assert_not_called()
    start_next_tasks_mock.assert_not_called()
    continue_workflow_mock.assert_called_once_with(
        task=task,
        is_returned=False,
    )


def test__get_not_skipped_revert_task__start_action__return_task(mocker):

    """ Revert task has start action: return it """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=1)
    execute_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.execute_conditions',
        return_value=(
            mocker.Mock(__name__=ConditionAction.START_TASK), False,
        ),
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    result = service._get_not_skipped_revert_task(task)

    # assert
    execute_mock.assert_called_once_with(task)
    assert result == task


def test__get_not_skipped_revert_task__no_revert_tasks__return_none(mocker):

    """ Task skipped and has no revert tasks: return None """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=1)
    execute_conditions_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.execute_conditions',
        return_value=(
            mocker.Mock(__name__=ConditionAction.SKIP_TASK), True,
        ),
    )
    get_revert_tasks_mock = mocker.patch(
        'src.processes.services.workflow_action.Task.get_revert_tasks',
        return_value=[],
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    result = service._get_not_skipped_revert_task(task)

    # assert
    assert result is None
    execute_conditions_mock.assert_called_once_with(task)
    get_revert_tasks_mock.assert_called_once_with()


def test__get_not_skipped_revert_task__recursive_found__return_task(mocker):

    """ Task skipped: return the not skipped previous task """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=1)
    revert_task = workflow.tasks.get(number=2)
    execute_conditions_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.execute_conditions',
        side_effect=[
            (mocker.Mock(__name__=ConditionAction.SKIP_TASK), True),
            (mocker.Mock(__name__=ConditionAction.START_TASK), False),
        ],
    )
    get_revert_tasks_mock = mocker.patch(
        'src.processes.services.workflow_action.Task.get_revert_tasks',
        side_effect=[[revert_task], []],
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    result = service._get_not_skipped_revert_task(task)

    # assert
    assert result == revert_task
    assert execute_conditions_mock.call_count == 2
    execute_conditions_mock.assert_has_calls(
        [
            mocker.call(task),
            mocker.call(revert_task),
        ],
        any_order=True,
    )
    get_revert_tasks_mock.assert_called_once_with()


def test__revert_is_possible__start_action__return_true(mocker):

    """ Revert task has start action: return True """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=1)
    revert_from_task = workflow.tasks.get(number=3)
    revert_to_tasks = [task]
    execute_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.execute_conditions',
        return_value=(
            mocker.Mock(__name__=ConditionAction.START_TASK), False,
        ),
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    result = service._revert_is_possible(
        revert_to_tasks=revert_to_tasks,
        revert_from_tasks_ids=[revert_from_task.id],
    )

    # assert
    execute_mock.assert_called_once_with(task)
    assert result is True


def test__revert_is_possible__no_valid_tasks__return_false(mocker):

    """ No revert tasks with start action: return False """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=1)
    revert_from_task = workflow.tasks.get(number=3)
    revert_to_tasks = [task]
    execute_conditions_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.execute_conditions',
        return_value=(None, False),
    )
    get_revert_tasks_mock = mocker.patch(
        'src.processes.services.workflow_action.Task.get_revert_tasks',
        return_value=[],
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    result = service._revert_is_possible(
        revert_to_tasks=revert_to_tasks,
        revert_from_tasks_ids=[revert_from_task.id],
    )

    # assert
    assert result is False
    execute_conditions_mock.assert_called_once_with(task)
    get_revert_tasks_mock.assert_called_once_with()


def test__revert_is_possible__recursive_valid__return_true(mocker):

    """ Previous task has start action: return True """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=1)
    child_task = workflow.tasks.get(number=2)
    revert_from_task = workflow.tasks.get(number=3)
    revert_from_tasks_ids = [revert_from_task.id]
    start_action = mocker.Mock(__name__=ConditionAction.START_TASK)
    execute_conditions_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.execute_conditions',
        side_effect=[(None, False), (start_action, False)],
    )
    get_revert_tasks_mock = mocker.patch(
        'src.processes.services.workflow_action.Task.get_revert_tasks',
        return_value=[child_task],
    )
    active_descendant_exist_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._active_descendant_exist',
        return_value=False,
    )
    revert_possible_spy = mocker.spy(
        WorkflowActionService,
        '_revert_is_possible',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)
    revert_to_tasks = [task]

    # act
    result = service._revert_is_possible(
        revert_to_tasks=revert_to_tasks,
        revert_from_tasks_ids=revert_from_tasks_ids,
    )

    # assert
    assert result is True
    revert_possible_spy.assert_has_calls([
        mocker.call(
            service,
            revert_to_tasks=[task],
            revert_from_tasks_ids=revert_from_tasks_ids,
        ),
        mocker.call(
            service,
            revert_to_tasks=[child_task],
            revert_from_tasks_ids=revert_from_tasks_ids,
            root_tasks=[],
            blocked_tasks=[],
        ),
    ])
    active_descendant_exist_mock.assert_called_once_with(
        child_task,
        revert_from_tasks_ids=revert_from_tasks_ids,
    )
    assert execute_conditions_mock.call_count == 2
    execute_conditions_mock.assert_has_calls(
        [
            mocker.call(task),
            mocker.call(child_task),
        ],
        any_order=True,
    )
    get_revert_tasks_mock.assert_called_once_with()


def test__get_available_revert_tasks__no_prev_tasks__empty_not_blocked(
    mocker,
):

    """ Task without previous tasks: no tasks, not blocked """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=1)
    get_revert_tasks_mock = mocker.patch(
        'src.processes.services.workflow_action.Task.get_revert_tasks',
        return_value=[],
    )
    active_descendant_exist_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._active_descendant_exist',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    available_tasks, is_blocked = service._get_available_revert_tasks(
        task=task,
        revert_from_tasks_ids=[1],
    )

    # assert
    assert available_tasks == []
    assert is_blocked is False
    get_revert_tasks_mock.assert_called_once_with()
    active_descendant_exist_mock.assert_not_called()


def test__get_available_revert_tasks__some_with_active_descendant__exclude(
    mocker,
):

    """ Previous tasks with active descendants are excluded,
        the rest are available: not blocked """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task_1 = workflow.tasks.get(number=1)
    task_2 = workflow.tasks.get(number=2)
    task_3 = workflow.tasks.get(number=3)
    mocker.patch(
        'src.processes.services.workflow_action.Task.get_revert_tasks',
        return_value=[task_1, task_2],
    )
    active_descendant_exist_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._active_descendant_exist',
        side_effect=[True, False],
    )
    service = WorkflowActionService(user=owner, workflow=workflow)
    revert_from_tasks_ids = [task_3.id]

    # act
    available_tasks, is_blocked = service._get_available_revert_tasks(
        task=task_3,
        revert_from_tasks_ids=revert_from_tasks_ids,
    )

    # assert
    assert available_tasks == [task_2]
    assert is_blocked is False
    assert active_descendant_exist_mock.call_count == 2
    active_descendant_exist_mock.assert_has_calls([
        mocker.call(task_1, revert_from_tasks_ids=revert_from_tasks_ids),
        mocker.call(task_2, revert_from_tasks_ids=revert_from_tasks_ids),
    ])


def test__get_available_revert_tasks__all_with_active_descendant__blocked(
    mocker,
):

    """ All previous tasks have active descendants: no tasks, blocked """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task_1 = workflow.tasks.get(number=1)
    task_2 = workflow.tasks.get(number=2)
    mocker.patch(
        'src.processes.services.workflow_action.Task.get_revert_tasks',
        return_value=[task_1],
    )
    active_descendant_exist_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._active_descendant_exist',
        return_value=True,
    )
    service = WorkflowActionService(user=owner, workflow=workflow)
    revert_from_tasks_ids = [task_2.id]

    # act
    available_tasks, is_blocked = service._get_available_revert_tasks(
        task=task_2,
        revert_from_tasks_ids=revert_from_tasks_ids,
    )

    # assert
    assert available_tasks == []
    assert is_blocked is True
    active_descendant_exist_mock.assert_called_once_with(
        task_1,
        revert_from_tasks_ids=revert_from_tasks_ids,
    )


def test__get_available_revert_tasks__no_active_descendants__all_available(
    mocker,
):

    """ No previous task has active descendants: all are available,
        not blocked """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task_1 = workflow.tasks.get(number=1)
    task_2 = workflow.tasks.get(number=2)
    task_3 = workflow.tasks.get(number=3)
    get_revert_tasks_mock = mocker.patch(
        'src.processes.services.workflow_action.Task.get_revert_tasks',
        return_value=[task_1, task_2],
    )
    active_descendant_exist_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._active_descendant_exist',
        return_value=False,
    )
    service = WorkflowActionService(user=owner, workflow=workflow)
    revert_from_tasks_ids = [task_3.id]

    # act
    available_tasks, is_blocked = service._get_available_revert_tasks(
        task=task_3,
        revert_from_tasks_ids=revert_from_tasks_ids,
    )

    # assert
    assert available_tasks == [task_1, task_2]
    assert is_blocked is False
    get_revert_tasks_mock.assert_called_once_with()
    assert active_descendant_exist_mock.call_count == 2
    active_descendant_exist_mock.assert_has_calls([
        mocker.call(task_1, revert_from_tasks_ids=revert_from_tasks_ids),
        mocker.call(task_2, revert_from_tasks_ids=revert_from_tasks_ids),
    ])


def test__get_available_revert_tasks__only_revert_from_active__available():

    """
        task_1   (completed)
          |
        task_2   (completed)
          |
        task_3   (active, revert from)

    The only active descendant of task_1 is the task returned from:
    task_1 is available, not blocked
    """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner, active_task_number=3)
    task_1 = workflow.tasks.get(number=1)
    task_2 = workflow.tasks.get(number=2)
    task_3 = workflow.tasks.get(number=3)
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    available_tasks, is_blocked = service._get_available_revert_tasks(
        task=task_2,
        revert_from_tasks_ids=[task_3.id],
    )

    # assert
    assert available_tasks == [task_1]
    assert is_blocked is False


def test__get_available_revert_tasks__unrelated_active_branch__blocked():

    """
             task_1
             /    \\
        task_2    task_4   (active, the branch is not joined)
          |
        task_3             (active, revert from)

    task_1 has the active descendant task_4 besides the task
    returned from: no tasks, blocked
    """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(
        user=owner,
        tasks_count=4,
        active_task_number=3,
    )
    task_1 = workflow.tasks.get(number=1)
    task_2 = workflow.tasks.get(number=2)
    task_3 = workflow.tasks.get(number=3)
    task_4 = workflow.tasks.get(number=4)
    task_4.parents = [task_1.api_name]
    task_4.status = TaskStatus.ACTIVE
    task_4.save(update_fields=['parents', 'status'])
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    available_tasks, is_blocked = service._get_available_revert_tasks(
        task=task_2,
        revert_from_tasks_ids=[task_3.id],
    )

    # assert
    assert available_tasks == []
    assert is_blocked is True


def test__get_available_revert_tasks__revert_task__use_instead_of_parents():

    """
        task_1   (completed)
          |
        task_2   (completed)
          |
        task_3   (completed, revert task: task_1)
          |
        task_4   (active, revert from)

    The revert task is used instead of the parent task
    """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(
        user=owner,
        tasks_count=4,
        active_task_number=4,
    )
    task_1 = workflow.tasks.get(number=1)
    task_3 = workflow.tasks.get(number=3)
    task_4 = workflow.tasks.get(number=4)
    task_3.revert_task = task_1.api_name
    task_3.save(update_fields=['revert_task'])
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    available_tasks, is_blocked = service._get_available_revert_tasks(
        task=task_3,
        revert_from_tasks_ids=[task_4.id],
    )

    # assert
    assert available_tasks == [task_1]
    assert is_blocked is False


def test__revert_is_possible__prev_tasks_blocked__add_to_blocked_and_root(
    mocker,
):

    """ All previous tasks have active descendants: the task is added
        to blocked tasks and, as it has no available previous tasks,
        to root tasks, return False """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task_2 = workflow.tasks.get(number=2)
    revert_from_task = workflow.tasks.get(number=3)
    revert_from_tasks_ids = [revert_from_task.id]
    mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.execute_conditions',
        return_value=(None, False),
    )
    get_available_revert_tasks_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._get_available_revert_tasks',
        return_value=([], True),
    )
    service = WorkflowActionService(user=owner, workflow=workflow)
    root_tasks = []
    blocked_tasks = []

    # act
    result = service._revert_is_possible(
        revert_to_tasks=[task_2],
        revert_from_tasks_ids=revert_from_tasks_ids,
        root_tasks=root_tasks,
        blocked_tasks=blocked_tasks,
    )

    # assert
    assert result is False
    assert root_tasks == [task_2]
    assert blocked_tasks == [task_2]
    get_available_revert_tasks_mock.assert_called_once_with(
        task=task_2,
        revert_from_tasks_ids=revert_from_tasks_ids,
    )


def test__revert_is_possible__next_depth_blocked__add_to_passed_lists(
    mocker,
):

    """ The previous task is blocked by active descendants:
        it is added to the root and blocked tasks
        passed through the recursive call, return False """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task_1 = workflow.tasks.get(number=1)
    task_2 = workflow.tasks.get(number=2)
    revert_from_task = workflow.tasks.get(number=3)
    revert_from_tasks_ids = [revert_from_task.id]
    execute_conditions_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.execute_conditions',
        return_value=(None, False),
    )
    get_available_revert_tasks_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._get_available_revert_tasks',
        side_effect=[([task_1], False), ([], True)],
    )
    service = WorkflowActionService(user=owner, workflow=workflow)
    root_tasks = []
    blocked_tasks = []

    # act
    result = service._revert_is_possible(
        revert_to_tasks=[task_2],
        revert_from_tasks_ids=revert_from_tasks_ids,
        root_tasks=root_tasks,
        blocked_tasks=blocked_tasks,
    )

    # assert
    assert result is False
    assert root_tasks == [task_1]
    assert blocked_tasks == [task_1]
    assert execute_conditions_mock.call_count == 2
    execute_conditions_mock.assert_has_calls([
        mocker.call(task_2),
        mocker.call(task_1),
    ])
    assert get_available_revert_tasks_mock.call_count == 2
    get_available_revert_tasks_mock.assert_has_calls([
        mocker.call(
            task=task_2,
            revert_from_tasks_ids=revert_from_tasks_ids,
        ),
        mocker.call(
            task=task_1,
            revert_from_tasks_ids=revert_from_tasks_ids,
        ),
    ])


def test__validate_revert_is_possible__prev_tasks_blocked__raise(mocker):

    """ Skipped on return task, all its previous tasks have
        active descendants: raise MSG_PW_0096 """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task_2 = workflow.tasks.get(number=2)
    task_2.skip_on_return = True
    task_2.save(update_fields=['skip_on_return'])
    revert_from_task = workflow.tasks.get(number=3)
    execute_conditions_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.execute_conditions',
        return_value=(
            mocker.Mock(__name__=ConditionAction.START_TASK), False,
        ),
    )
    get_available_revert_tasks_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._get_available_revert_tasks',
        return_value=([], True),
    )
    revert_is_possible_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._revert_is_possible',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    with pytest.raises(exceptions.RevertToSkippedTask) as ex:
        service._validate_revert_is_possible(
            revert_to_tasks=[task_2],
            revert_from_tasks=[revert_from_task],
        )

    # assert
    assert ex.value.message == messages.MSG_PW_0096(task_2.name)
    execute_conditions_mock.assert_called_once_with(task_2)
    get_available_revert_tasks_mock.assert_called_once_with(
        task=task_2,
        revert_from_tasks_ids=[revert_from_task.id],
    )
    revert_is_possible_mock.assert_not_called()


def test__validate_revert_is_possible__next_depth_blocked__raise(mocker):

    """ A previous task deeper in the chain is blocked
        by active descendants: the next depth tasks exist,
        raise MSG_PW_0080 with the revert to task name """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner, tasks_count=4)
    task_2 = workflow.tasks.get(number=2)
    task_3 = workflow.tasks.get(number=3)
    revert_from_task = workflow.tasks.get(number=4)
    mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.execute_conditions',
        return_value=(None, False),
    )
    mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._get_available_revert_tasks',
        return_value=([task_2], False),
    )

    def revert_is_possible(root_tasks, blocked_tasks, **kwargs):
        root_tasks.append(task_2)
        blocked_tasks.append(task_2)
        return False

    revert_is_possible_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._revert_is_possible',
        side_effect=revert_is_possible,
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    with pytest.raises(exceptions.RevertToSkippedTask) as ex:
        service._validate_revert_is_possible(
            revert_to_tasks=[task_3],
            revert_from_tasks=[revert_from_task],
        )

    # assert
    assert ex.value.message == messages.MSG_PW_0080(task_3.name)
    revert_is_possible_mock.assert_called_once_with(
        revert_to_tasks=[task_2],
        revert_from_tasks_ids=[revert_from_task.id],
        root_tasks=[task_2],
        blocked_tasks=[task_2],
    )


def test__validate_revert_is_possible__no_tasks__raise_first_task(mocker):

    """ No revert tasks: raise first task cannot be reverted """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    revert_from_task = workflow.tasks.get(number=1)
    service = WorkflowActionService(user=owner, workflow=workflow)
    revert_to_tasks = []

    # act
    with pytest.raises(exceptions.FirstTaskCannotBeReverted) as ex:
        service._validate_revert_is_possible(
            revert_to_tasks=revert_to_tasks,
            revert_from_tasks=[revert_from_task],
        )

    # assert
    assert ex.value.message == messages.MSG_PW_0078


def test__validate_revert_is_possible__start_action__return_true(mocker):

    """ Revert task has start action: return True """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=1)
    revert_from_task = workflow.tasks.get(number=2)
    revert_to_tasks = [task]
    execute_conditions_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.execute_conditions',
        return_value=(
            mocker.Mock(__name__=ConditionAction.START_TASK),
            False,
        ),
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    result = service._validate_revert_is_possible(
        revert_to_tasks=revert_to_tasks,
        revert_from_tasks=[revert_from_task],
    )

    # assert
    assert result is True
    execute_conditions_mock.assert_called_once_with(task)


def test__validate_revert_is_possible__next_depth_possible__true(mocker):

    """ Previous task has start action: return True """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=1)
    child_task = workflow.tasks.get(number=2)
    revert_from_task = workflow.tasks.get(number=3)
    execute_conditions_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.execute_conditions',
        return_value=(None, False),
    )
    get_revert_tasks_mock = mocker.patch(
        'src.processes.services.workflow_action.Task.get_revert_tasks',
        return_value=[child_task],
    )
    active_descendant_exist_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._active_descendant_exist',
        return_value=False,
    )
    revert_possible_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._revert_is_possible',
        return_value=True,
    )
    service = WorkflowActionService(user=owner, workflow=workflow)
    revert_to_tasks = [task]

    # act
    result = service._validate_revert_is_possible(
        revert_to_tasks=revert_to_tasks,
        revert_from_tasks=[revert_from_task],
    )

    # assert
    assert result is True
    active_descendant_exist_mock.assert_called_once_with(
        child_task,
        revert_from_tasks_ids=[revert_from_task.id],
    )
    revert_possible_mock.assert_called_once_with(
        revert_to_tasks=[child_task],
        revert_from_tasks_ids=[revert_from_task.id],
        root_tasks=[],
        blocked_tasks=[],
    )
    execute_conditions_mock.assert_called_once_with(task)
    get_revert_tasks_mock.assert_called_once_with()


def test__validate_revert_is_possible__next_depth_not_possible__raise(
    mocker,
):

    """ Previous tasks cannot be started: raise MSG_PW_0080 """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=1)
    child_task = workflow.tasks.get(number=2)
    revert_from_task = workflow.tasks.get(number=3)
    execute_conditions_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.execute_conditions',
        return_value=(None, False),
    )
    get_revert_tasks_mock = mocker.patch(
        'src.processes.services.workflow_action.Task.get_revert_tasks',
        return_value=[child_task],
    )
    mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._active_descendant_exist',
        return_value=False,
    )
    revert_is_possible_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._revert_is_possible',
        return_value=False,
    )
    service = WorkflowActionService(user=owner, workflow=workflow)
    revert_to_tasks = [task]

    # act
    with pytest.raises(exceptions.RevertToSkippedTask) as ex:
        service._validate_revert_is_possible(
            revert_to_tasks=revert_to_tasks,
            revert_from_tasks=[revert_from_task],
        )

    # assert
    assert ex.value.message == messages.MSG_PW_0080(task.name)
    execute_conditions_mock.assert_called_once_with(task)
    get_revert_tasks_mock.assert_called_once_with()
    revert_is_possible_mock.assert_called_once_with(
        revert_to_tasks=[child_task],
        revert_from_tasks_ids=[revert_from_task.id],
        root_tasks=[],
        blocked_tasks=[],
    )


def test__validate_revert_is_possible__no_depth_not_possible__raise(
    mocker,
):

    """ Root task without start action: raise MSG_PW_0079 """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=1)
    revert_from_task = workflow.tasks.get(number=2)
    execute_conditions_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.execute_conditions',
        return_value=(None, False),
    )
    get_revert_tasks_mock = mocker.patch(
        'src.processes.services.workflow_action.Task.get_revert_tasks',
        return_value=[],
    )
    service = WorkflowActionService(user=owner, workflow=workflow)
    revert_to_tasks = [task]

    # act
    with pytest.raises(exceptions.RevertToSkippedTask) as ex:
        service._validate_revert_is_possible(
            revert_to_tasks=revert_to_tasks,
            revert_from_tasks=[revert_from_task],
        )

    # assert
    assert ex.value.message == messages.MSG_PW_0079(task.name)
    execute_conditions_mock.assert_called_once_with(task)
    get_revert_tasks_mock.assert_called_once_with()


def test__revert_is_possible__start_action_skip_on_return__return_false(
    mocker,
):

    """ Start action but skip on return: return False """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=1)
    task.skip_on_return = True
    task.save(update_fields=['skip_on_return'])
    execute_conditions_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.execute_conditions',
        return_value=(
            mocker.Mock(__name__=ConditionAction.START_TASK), False,
        ),
    )
    get_revert_tasks_mock = mocker.patch(
        'src.processes.services.workflow_action.Task.get_revert_tasks',
        return_value=[],
    )
    revert_from_task = workflow.tasks.get(number=2)
    service = WorkflowActionService(user=owner, workflow=workflow)
    root_tasks = []

    # act
    result = service._revert_is_possible(
        revert_to_tasks=[task],
        revert_from_tasks_ids=[revert_from_task.id],
        root_tasks=root_tasks,
    )

    # assert
    assert result is False
    assert root_tasks == [task]
    execute_conditions_mock.assert_called_once_with(task)
    get_revert_tasks_mock.assert_called_once_with()


def test__revert_is_possible__no_revert_tasks__add_to_root_tasks(mocker):

    """ Task without revert tasks is added to root tasks """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task_1 = workflow.tasks.get(number=1)
    task_2 = workflow.tasks.get(number=2)
    execute_conditions_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.execute_conditions',
        return_value=(None, False),
    )
    get_revert_tasks_mock = mocker.patch(
        'src.processes.services.workflow_action.Task.get_revert_tasks',
        side_effect=[[task_1], []],
    )
    mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._active_descendant_exist',
        return_value=False,
    )
    revert_from_task = workflow.tasks.get(number=3)
    service = WorkflowActionService(user=owner, workflow=workflow)
    root_tasks = []

    # act
    result = service._revert_is_possible(
        revert_to_tasks=[task_2],
        revert_from_tasks_ids=[revert_from_task.id],
        root_tasks=root_tasks,
    )

    # assert
    assert result is False
    assert root_tasks == [task_1]
    assert execute_conditions_mock.call_count == 2
    execute_conditions_mock.assert_has_calls(
        [
            mocker.call(task_2),
            mocker.call(task_1),
        ],
        any_order=True,
    )
    assert get_revert_tasks_mock.call_count == 2
    get_revert_tasks_mock.assert_has_calls(
        [
            mocker.call(),
            mocker.call(),
        ],
        any_order=True,
    )


def test__validate_revert_is_possible__start_action_skip_on_return__raise(
    mocker,
):

    """ First task skipped on return: raise MSG_PW_0092 """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=1)
    task.skip_on_return = True
    task.save(update_fields=['skip_on_return'])
    execute_conditions_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.execute_conditions',
        return_value=(
            mocker.Mock(__name__=ConditionAction.START_TASK), False,
        ),
    )
    get_revert_tasks_mock = mocker.patch(
        'src.processes.services.workflow_action.Task.get_revert_tasks',
        return_value=[],
    )
    revert_from_task = workflow.tasks.get(number=2)
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    with pytest.raises(exceptions.RevertToSkippedTask) as ex:
        service._validate_revert_is_possible(
            revert_to_tasks=[task],
            revert_from_tasks=[revert_from_task],
        )

    # assert
    assert ex.value.message == messages.MSG_PW_0092(task.name)
    execute_conditions_mock.assert_called_once_with(task)
    get_revert_tasks_mock.assert_called_once_with()


def test__validate_revert_is_possible__root_skip_on_return_with_parents__raise(
    mocker,
):

    """ Skipped on return task has parents: raise MSG_PW_0079 """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=2)
    task.skip_on_return = True
    task.save(update_fields=['skip_on_return'])
    execute_conditions_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.execute_conditions',
        return_value=(None, False),
    )
    get_revert_tasks_mock = mocker.patch(
        'src.processes.services.workflow_action.Task.get_revert_tasks',
        return_value=[],
    )
    revert_from_task = workflow.tasks.get(number=3)
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    with pytest.raises(exceptions.RevertToSkippedTask) as ex:
        service._validate_revert_is_possible(
            revert_to_tasks=[task],
            revert_from_tasks=[revert_from_task],
        )

    # assert
    assert ex.value.message == messages.MSG_PW_0079(task.name)
    execute_conditions_mock.assert_called_once_with(task)
    get_revert_tasks_mock.assert_called_once_with()


def test__validate_revert_is_possible__next_depth_root_skipped__raise(mocker):

    """ Previous root task skipped on return: raise MSG_PW_0092 """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner, tasks_count=3)
    task_1 = workflow.tasks.get(number=1)
    task_1.skip_on_return = True
    task_1.save(update_fields=['skip_on_return'])
    task_2 = workflow.tasks.get(number=2)
    execute_conditions_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.execute_conditions',
        return_value=(None, False),
    )
    get_revert_tasks_mock = mocker.patch(
        'src.processes.services.workflow_action.Task.get_revert_tasks',
        side_effect=[[task_1], []],
    )
    mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._active_descendant_exist',
        return_value=False,
    )
    revert_from_task = workflow.tasks.get(number=3)
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    with pytest.raises(exceptions.RevertToSkippedTask) as ex:
        service._validate_revert_is_possible(
            revert_to_tasks=[task_2],
            revert_from_tasks=[revert_from_task],
        )

    # assert
    assert ex.value.message == messages.MSG_PW_0092(task_1.name)
    assert execute_conditions_mock.call_count == 2
    execute_conditions_mock.assert_has_calls(
        [
            mocker.call(task_2),
            mocker.call(task_1),
        ],
        any_order=True,
    )
    assert get_revert_tasks_mock.call_count == 2
    get_revert_tasks_mock.assert_has_calls(
        [
            mocker.call(),
            mocker.call(),
        ],
        any_order=True,
    )


def test__validate_revert_is_possible__next_depth_root_not_skipped__raise(
    mocker,
):

    """ Previous root task cannot be started: raise MSG_PW_0080 """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner, tasks_count=3)
    task_1 = workflow.tasks.get(number=1)
    task_2 = workflow.tasks.get(number=2)
    execute_conditions_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.execute_conditions',
        return_value=(None, False),
    )
    get_revert_tasks_mock = mocker.patch(
        'src.processes.services.workflow_action.Task.get_revert_tasks',
        side_effect=[[task_1], []],
    )
    mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._active_descendant_exist',
        return_value=False,
    )
    revert_from_task = workflow.tasks.get(number=3)
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    with pytest.raises(exceptions.RevertToSkippedTask) as ex:
        service._validate_revert_is_possible(
            revert_to_tasks=[task_2],
            revert_from_tasks=[revert_from_task],
        )

    # assert
    assert ex.value.message == messages.MSG_PW_0080(task_2.name)
    assert execute_conditions_mock.call_count == 2
    execute_conditions_mock.assert_has_calls(
        [
            mocker.call(task_2),
            mocker.call(task_1),
        ],
        any_order=True,
    )
    assert get_revert_tasks_mock.call_count == 2
    get_revert_tasks_mock.assert_has_calls(
        [
            mocker.call(),
            mocker.call(),
        ],
        any_order=True,
    )


def test__revert_is_possible__empty_revert_to_tasks__return_false(mocker):

    """ Empty revert to tasks """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    revert_from_task = workflow.tasks.get(number=2)
    execute_conditions_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.execute_conditions',
    )
    get_available_revert_tasks_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._get_available_revert_tasks',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    result = service._revert_is_possible(
        revert_to_tasks=[],
        revert_from_tasks_ids=[revert_from_task.id],
    )

    # assert
    assert result is False
    execute_conditions_mock.assert_not_called()
    get_available_revert_tasks_mock.assert_not_called()


def test__revert_is_possible__end_workflow_action__return_true(mocker):

    """ End workflow action """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=1)
    revert_from_task = workflow.tasks.get(number=2)
    execute_conditions_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.execute_conditions',
        return_value=(
            mocker.Mock(__name__=ConditionAction.END_WORKFLOW), True,
        ),
    )
    get_available_revert_tasks_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._get_available_revert_tasks',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    result = service._revert_is_possible(
        revert_to_tasks=[task],
        revert_from_tasks_ids=[revert_from_task.id],
    )

    # assert
    assert result is True
    execute_conditions_mock.assert_called_once_with(task)
    get_available_revert_tasks_mock.assert_not_called()


def test__revert_is_possible__skip_task_action__add_to_root_tasks(mocker):

    """ Skip task action """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=1)
    revert_from_task = workflow.tasks.get(number=2)
    revert_from_tasks_ids = [revert_from_task.id]
    execute_conditions_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.execute_conditions',
        return_value=(
            mocker.Mock(__name__=ConditionAction.SKIP_TASK), True,
        ),
    )
    get_available_revert_tasks_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._get_available_revert_tasks',
        return_value=([], False),
    )
    service = WorkflowActionService(user=owner, workflow=workflow)
    root_tasks = []
    blocked_tasks = []

    # act
    result = service._revert_is_possible(
        revert_to_tasks=[task],
        revert_from_tasks_ids=revert_from_tasks_ids,
        root_tasks=root_tasks,
        blocked_tasks=blocked_tasks,
    )

    # assert
    assert result is False
    assert root_tasks == [task]
    assert blocked_tasks == []
    execute_conditions_mock.assert_called_once_with(task)
    get_available_revert_tasks_mock.assert_called_once_with(
        task=task,
        revert_from_tasks_ids=revert_from_tasks_ids,
    )


def test__revert_is_possible__second_task_possible__return_true(mocker):

    """ Second task possible """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task_1 = workflow.tasks.get(number=1)
    task_2 = workflow.tasks.get(number=2)
    revert_from_task = workflow.tasks.get(number=3)
    revert_from_tasks_ids = [revert_from_task.id]
    start_action = mocker.Mock(__name__=ConditionAction.START_TASK)
    execute_conditions_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.execute_conditions',
        side_effect=[(None, False), (start_action, False)],
    )
    get_available_revert_tasks_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._get_available_revert_tasks',
        return_value=([], False),
    )
    service = WorkflowActionService(user=owner, workflow=workflow)
    root_tasks = []

    # act
    result = service._revert_is_possible(
        revert_to_tasks=[task_1, task_2],
        revert_from_tasks_ids=revert_from_tasks_ids,
        root_tasks=root_tasks,
    )

    # assert
    assert result is True
    assert root_tasks == [task_1]
    assert execute_conditions_mock.call_count == 2
    execute_conditions_mock.assert_has_calls(
        [
            mocker.call(task_1),
            mocker.call(task_2),
        ],
        any_order=True,
    )
    get_available_revert_tasks_mock.assert_called_once_with(
        task=task_1,
        revert_from_tasks_ids=revert_from_tasks_ids,
    )


def test__validate_revert_is_possible__end_workflow_action__return_true(
    mocker,
):

    """ End workflow action """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=1)
    revert_from_task = workflow.tasks.get(number=2)
    execute_conditions_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.execute_conditions',
        return_value=(
            mocker.Mock(__name__=ConditionAction.END_WORKFLOW), True,
        ),
    )
    get_available_revert_tasks_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._get_available_revert_tasks',
    )
    revert_is_possible_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._revert_is_possible',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    result = service._validate_revert_is_possible(
        revert_to_tasks=[task],
        revert_from_tasks=[revert_from_task],
    )

    # assert
    assert result is True
    execute_conditions_mock.assert_called_once_with(task)
    get_available_revert_tasks_mock.assert_not_called()
    revert_is_possible_mock.assert_not_called()


def test__validate_revert_is_possible__many_revert_from_tasks__pass_ids(
    mocker,
):

    """ Many revert from tasks """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner, tasks_count=4)
    task_1 = workflow.tasks.get(number=1)
    task_2 = workflow.tasks.get(number=2)
    revert_from_task_1 = workflow.tasks.get(number=3)
    revert_from_task_2 = workflow.tasks.get(number=4)
    revert_from_tasks_ids = [revert_from_task_1.id, revert_from_task_2.id]
    execute_conditions_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.execute_conditions',
        return_value=(None, False),
    )
    get_available_revert_tasks_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._get_available_revert_tasks',
        return_value=([task_1], False),
    )
    revert_is_possible_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._revert_is_possible',
        return_value=True,
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    result = service._validate_revert_is_possible(
        revert_to_tasks=[task_2],
        revert_from_tasks=[revert_from_task_1, revert_from_task_2],
    )

    # assert
    assert result is True
    execute_conditions_mock.assert_called_once_with(task_2)
    get_available_revert_tasks_mock.assert_called_once_with(
        task=task_2,
        revert_from_tasks_ids=revert_from_tasks_ids,
    )
    revert_is_possible_mock.assert_called_once_with(
        revert_to_tasks=[task_1],
        revert_from_tasks_ids=revert_from_tasks_ids,
        root_tasks=[],
        blocked_tasks=[],
    )


def test__validate_revert_is_possible__second_revert_to_task__return_true(
    mocker,
):

    """ Second revert to task possible """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task_1 = workflow.tasks.get(number=1)
    task_2 = workflow.tasks.get(number=2)
    revert_from_task = workflow.tasks.get(number=3)
    start_action = mocker.Mock(__name__=ConditionAction.START_TASK)
    execute_conditions_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.execute_conditions',
        side_effect=[(None, False), (start_action, False)],
    )
    get_available_revert_tasks_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._get_available_revert_tasks',
        return_value=([], False),
    )
    revert_is_possible_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._revert_is_possible',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    result = service._validate_revert_is_possible(
        revert_to_tasks=[task_1, task_2],
        revert_from_tasks=[revert_from_task],
    )

    # assert
    assert result is True
    assert execute_conditions_mock.call_count == 2
    execute_conditions_mock.assert_has_calls(
        [
            mocker.call(task_1),
            mocker.call(task_2),
        ],
        any_order=True,
    )
    get_available_revert_tasks_mock.assert_called_once_with(
        task=task_1,
        revert_from_tasks_ids=[revert_from_task.id],
    )
    revert_is_possible_mock.assert_not_called()


def test__validate_revert_is_possible__not_all_root_skipped__raise_0079(
    mocker,
):

    """ Not all root tasks skipped """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task_1 = workflow.tasks.get(number=1)
    task_1.skip_on_return = True
    task_1.save(update_fields=['skip_on_return'])
    task_2 = workflow.tasks.get(number=2)
    revert_from_task = workflow.tasks.get(number=3)
    revert_from_tasks_ids = [revert_from_task.id]
    execute_conditions_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.execute_conditions',
        return_value=(None, False),
    )
    get_available_revert_tasks_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._get_available_revert_tasks',
        return_value=([], False),
    )
    revert_is_possible_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._revert_is_possible',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    with pytest.raises(exceptions.RevertToSkippedTask) as ex:
        service._validate_revert_is_possible(
            revert_to_tasks=[task_1, task_2],
            revert_from_tasks=[revert_from_task],
        )

    # assert
    assert ex.value.message == messages.MSG_PW_0079(task_1.name)
    assert execute_conditions_mock.call_count == 2
    execute_conditions_mock.assert_has_calls(
        [
            mocker.call(task_1),
            mocker.call(task_2),
        ],
        any_order=True,
    )
    assert get_available_revert_tasks_mock.call_count == 2
    get_available_revert_tasks_mock.assert_has_calls(
        [
            mocker.call(
                task=task_1,
                revert_from_tasks_ids=revert_from_tasks_ids,
            ),
            mocker.call(
                task=task_2,
                revert_from_tasks_ids=revert_from_tasks_ids,
            ),
        ],
        any_order=True,
    )
    revert_is_possible_mock.assert_not_called()


def test__validate_revert_is_possible__skip_task_action__raise_0079(mocker):

    """ Skip task action """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=2)
    revert_from_task = workflow.tasks.get(number=3)
    execute_conditions_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.execute_conditions',
        return_value=(
            mocker.Mock(__name__=ConditionAction.SKIP_TASK), True,
        ),
    )
    get_available_revert_tasks_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._get_available_revert_tasks',
        return_value=([], False),
    )
    revert_is_possible_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._revert_is_possible',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    with pytest.raises(exceptions.RevertToSkippedTask) as ex:
        service._validate_revert_is_possible(
            revert_to_tasks=[task],
            revert_from_tasks=[revert_from_task],
        )

    # assert
    assert ex.value.message == messages.MSG_PW_0079(task.name)
    execute_conditions_mock.assert_called_once_with(task)
    get_available_revert_tasks_mock.assert_called_once_with(
        task=task,
        revert_from_tasks_ids=[revert_from_task.id],
    )
    revert_is_possible_mock.assert_not_called()


def test__deactivate_task__no_action_delayed_direct_status__end_delay(mocker):

    """ Delayed child task: delay ended and task set pending """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    parent_task = workflow.tasks.get(number=1)
    task = workflow.tasks.get(number=2)
    task.status = TaskStatus.DELAYED
    task.save()
    delay = Delay.objects.create(
        task=task,
        workflow=workflow,
        duration=timedelta(hours=1),
        start_date=timezone.now(),
        directly_status=DirectlyStatus.CREATED,
    )
    task_data = task.get_data_for_list()
    execute_conditions_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.execute_conditions',
        return_value=(None, False),
    )
    send_removed_mock = mocker.patch(
        'src.processes.services.workflow_action'
        '.send_task_deleted_notification.delay',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    service._deactivate_task(parent_task=parent_task)

    # assert
    execute_conditions_mock.assert_called_once_with(task)
    delay.refresh_from_db()
    assert delay.end_date is not None
    task.refresh_from_db()
    assert task.status == TaskStatus.PENDING
    assert task.date_started is None
    assert task.date_completed is None
    send_removed_mock.assert_called_once_with(
        task_id=task.id,
        recipients=[(owner.id, owner.email)],
        account_id=task.account_id,
        task_data=task_data,
    )


def test__deactivate_task__no_action_active__send_removed_notification(
    mocker,
):

    """ Active child task set pending, performers notified """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    parent_task = workflow.tasks.get(number=1)
    task = workflow.tasks.get(number=2)
    task.status = TaskStatus.ACTIVE
    task.save()
    task_data = task.get_data_for_list()
    execute_conditions_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.execute_conditions',
        return_value=(None, False),
    )
    send_removed_mock = mocker.patch(
        'src.processes.services.workflow_action'
        '.send_task_deleted_notification.delay',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    service._deactivate_task(parent_task=parent_task)

    # assert
    execute_conditions_mock.assert_called_once_with(task)
    send_removed_mock.assert_called_once_with(
        task_id=task.id,
        recipients=[(owner.id, owner.email)],
        account_id=task.account_id,
        task_data=task_data,
    )
    assert task_data['status'] == TaskStatus.ACTIVE
    task.refresh_from_db()
    assert task.status == TaskStatus.PENDING
    assert task.date_started is None
    assert task.date_completed is None


def test__deactivate_task__no_action_completed_performer__no_notification(
    mocker,
):

    """ Performers completed the active task: no removed notification """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    parent_task = workflow.tasks.get(number=1)
    task = workflow.tasks.get(number=2)
    task.status = TaskStatus.ACTIVE
    task.save()
    TaskPerformer.objects.filter(task=task).update(
        is_completed=True,
        date_completed=timezone.now(),
    )
    execute_conditions_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.execute_conditions',
        return_value=(None, False),
    )
    send_removed_mock = mocker.patch(
        'src.processes.services.workflow_action'
        '.send_task_deleted_notification.delay',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    service._deactivate_task(parent_task=parent_task)

    # assert
    execute_conditions_mock.assert_called_once_with(task)
    send_removed_mock.assert_not_called()
    task.refresh_from_db()
    assert task.status == TaskStatus.PENDING


def test__deactivate_task__no_action_completed__send_removed_notification(
    mocker,
):

    """ Completed child task set pending, performers notified """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    parent_task = workflow.tasks.get(number=1)
    task = workflow.tasks.get(number=2)
    task.status = TaskStatus.COMPLETED
    task.date_completed = timezone.now()
    task.save()
    TaskPerformer.objects.filter(task=task).update(
        is_completed=True,
        date_completed=timezone.now(),
    )
    task_data = task.get_data_for_list()
    execute_conditions_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.execute_conditions',
        return_value=(None, False),
    )
    send_removed_mock = mocker.patch(
        'src.processes.services.workflow_action'
        '.send_task_deleted_notification.delay',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    service._deactivate_task(parent_task=parent_task)

    # assert
    execute_conditions_mock.assert_called_once_with(task)
    send_removed_mock.assert_called_once_with(
        task_id=task.id,
        recipients=[(owner.id, owner.email)],
        account_id=task.account_id,
        task_data=task_data,
    )
    assert task_data['status'] == TaskStatus.COMPLETED
    task.refresh_from_db()
    assert task.status == TaskStatus.PENDING
    assert task.date_started is None
    assert task.date_completed is None


def test__deactivate_task__no_action_delayed__send_removed_notification(
    mocker,
):

    """ Delayed child task set pending, performers notified """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    parent_task = workflow.tasks.get(number=1)
    task = workflow.tasks.get(number=2)
    task.status = TaskStatus.DELAYED
    task.save()
    Delay.objects.create(
        task=task,
        workflow=workflow,
        duration=timedelta(hours=1),
        start_date=timezone.now(),
    )
    task_data = task.get_data_for_list()
    execute_conditions_mock = mocker.patch(
        'src.processes.services.workflow_action'
        '.WorkflowActionService.execute_conditions',
        return_value=(None, False),
    )
    send_removed_mock = mocker.patch(
        'src.processes.services.workflow_action'
        '.send_task_deleted_notification.delay',
    )
    service = WorkflowActionService(
        user=owner,
        workflow=workflow,
    )

    # act
    service._deactivate_task(parent_task=parent_task)

    # assert
    execute_conditions_mock.assert_called_once_with(task)
    send_removed_mock.assert_called_once_with(
        task_id=task.id,
        recipients=[(owner.id, owner.email)],
        account_id=task.account_id,
        task_data=task_data,
    )
    assert task_data['status'] == TaskStatus.DELAYED
    task.refresh_from_db()
    assert task.status == TaskStatus.PENDING


def test_continue_task__returned_completed__sync_deleted_before_created(
    mocker,
):

    """ Returned completed task: removed sent before new task """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=1)
    task.status = TaskStatus.COMPLETED
    task.date_completed = timezone.now()
    task.save()
    TaskPerformer.objects.filter(task=task).update(
        is_completed=True,
        date_completed=timezone.now(),
    )
    current_date = timezone.now()
    mocker.patch(
        'src.processes.services.workflow_action.timezone.now',
        return_value=current_date,
    )
    task_service_init_mock = mocker.patch.object(
        TaskService,
        attribute='__init__',
        return_value=None,
    )
    partial_update_mock = mocker.patch(
        'src.processes.services.tasks.task'
        '.TaskService.partial_update',
    )
    set_due_date_from_template_mock = mocker.patch(
        'src.processes.services.tasks.task'
        '.TaskService.set_due_date_from_template',
    )
    task_started_event_mock = mocker.patch(
        'src.processes.services.workflow_action'
        '.WorkflowEventService.task_started_event',
    )
    task_start_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.task_start',
    )
    send_new_task_notification_mock = mocker.patch(
        'src.notifications.tasks'
        '.send_new_task_notification.delay',
    )
    send_new_task_websocket_mock = mocker.patch(
        'src.notifications.tasks'
        '.send_new_task_websocket.delay',
    )
    delete_task_guest_cache_mock = mocker.patch(
        'src.processes.services.workflow_action'
        '.GuestJWTAuthService.delete_task_guest_cache',
    )
    start_next_tasks_mock = mocker.patch(
        'src.processes.services.workflow_action'
        '.WorkflowActionService._start_next_tasks',
    )
    send_deleted_mock = mocker.patch.object(
        WorkflowActionService,
        '_send_task_deleted',
    )
    end_delay_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._end_delay_task',
    )
    complete_task_for_starter_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._complete_task_for_starter',
    )
    skip_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.skip_task',
    )
    service = WorkflowActionService(
        user=owner,
        workflow=workflow,
    )

    # act
    service.continue_task(task=task, is_returned=True)

    # assert
    end_delay_task_mock.assert_called_once_with(task)
    complete_task_for_starter_mock.assert_not_called()
    skip_task_mock.assert_not_called()
    send_deleted_mock.assert_called_once_with(task)
    task_data = task.get_data_for_list()
    send_new_task_notification_mock.assert_called_once_with(
        logging=account.log_api_requests,
        account_id=account.id,
        recipients=[(owner.id, owner.email, True)],
        task_id=task.id,
        task_name=task.name,
        task_data=task_data,
        task_description=task.description,
        workflow_name=workflow.name,
        template_name=workflow.get_template_name(),
        workflow_starter_name=owner.name,
        workflow_starter_photo=owner.photo,
        due_date_timestamp=None,
        logo_lg=account.logo_lg,
        is_returned=True,
    )
    send_new_task_websocket_mock.assert_called_once_with(
        logging=account.log_api_requests,
        task_id=task.id,
        recipients=[(owner.id, owner.email, True)],
        account_id=account.id,
        task_data=task_data,
    )
    task_started_event_mock.assert_called_once_with(task)
    task_start_mock.assert_called_once_with(task=task)
    start_next_tasks_mock.assert_not_called()
    task_service_init_mock.assert_called_once_with(instance=task, user=owner)
    partial_update_mock.assert_called_once_with(
        is_urgent=False,
        date_completed=None,
        status=TaskStatus.ACTIVE,
        date_started=current_date,
        force_save=True,
    )
    set_due_date_from_template_mock.assert_called_once_with()
    delete_task_guest_cache_mock.assert_called_once_with(
        task_id=workflow.tasks.get(number=2).id,
    )


def test__deactivate_task__mixed_statuses__all_notified(
    mocker,
):

    """ Child tasks in any started status are set pending and notified """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(
        user=owner,
        tasks_count=4,
    )
    parent_task = workflow.tasks.get(number=1)
    task_active = workflow.tasks.get(number=2)
    task_active.status = TaskStatus.ACTIVE
    task_active.date_started = timezone.now()
    task_active.save()
    task_completed = workflow.tasks.get(number=3)
    task_completed.status = TaskStatus.COMPLETED
    task_completed.date_completed = timezone.now()
    task_completed.save()
    TaskPerformer.objects.filter(
        task=task_completed,
    ).update(
        is_completed=True,
        date_completed=timezone.now(),
    )
    task_delayed = workflow.tasks.get(number=4)
    task_delayed.status = TaskStatus.DELAYED
    task_delayed.save()
    Delay.objects.create(
        task=task_delayed,
        workflow=workflow,
        duration=timedelta(hours=1),
        start_date=timezone.now(),
    )
    task_active_data = task_active.get_data_for_list()
    task_completed_data = task_completed.get_data_for_list()
    task_delayed_data = task_delayed.get_data_for_list()
    execute_conditions_mock = mocker.patch(
        'src.processes.services.workflow_action'
        '.WorkflowActionService.execute_conditions',
        return_value=(None, False),
    )
    send_removed_mock = mocker.patch(
        'src.processes.services.workflow_action'
        '.send_task_deleted_notification.delay',
    )
    service = WorkflowActionService(
        user=owner,
        workflow=workflow,
    )

    # act
    service._deactivate_task(parent_task=parent_task)

    # assert
    assert execute_conditions_mock.call_count == 3
    execute_conditions_mock.assert_has_calls(
        [
            mocker.call(task_active),
            mocker.call(task_completed),
            mocker.call(task_delayed),
        ],
        any_order=True,
    )
    assert send_removed_mock.call_count == 3
    send_removed_mock.assert_has_calls(
        [
            mocker.call(
                task_id=task_active.id,
                recipients=[(owner.id, owner.email)],
                account_id=account.id,
                task_data=task_active_data,
            ),
            mocker.call(
                task_id=task_completed.id,
                recipients=[(owner.id, owner.email)],
                account_id=account.id,
                task_data=task_completed_data,
            ),
            mocker.call(
                task_id=task_delayed.id,
                recipients=[(owner.id, owner.email)],
                account_id=account.id,
                task_data=task_delayed_data,
            ),
        ],
        any_order=True,
    )
    task_active.refresh_from_db()
    assert task_active.status == TaskStatus.PENDING
    task_completed.refresh_from_db()
    assert task_completed.status == TaskStatus.PENDING
    task_delayed.refresh_from_db()
    assert task_delayed.status == TaskStatus.PENDING


def test__deactivate_task__action_skip_task__mark_deactivated(mocker):

    """ Skipped child task: its children are deactivated """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    parent_task = workflow.tasks.get(number=1)
    task = workflow.tasks.get(number=2)
    task.status = TaskStatus.SKIPPED
    task.save()
    execute_conditions_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.execute_conditions',
        return_value=(mocker.Mock(__name__=ConditionAction.SKIP_TASK), True),
    )
    deactivate_spy = mocker.spy(
        WorkflowActionService,
        '_deactivate_task',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    service._deactivate_task(parent_task=parent_task)

    # assert
    assert deactivate_spy.call_count == 2
    deactivate_spy.assert_has_calls([
        mocker.call(service, parent_task=parent_task),
        mocker.call(service, parent_task=task),
    ])
    execute_conditions_mock.assert_called_once_with(task)


def test__return_workflow_to_task__not_running__set_running(mocker):

    """ Not running workflow is set running before the return actions,
        so the child tasks are deactivated and next tasks started """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    workflow.status = WorkflowStatus.DONE
    workflow.save()
    revert_from_task = workflow.tasks.get(number=2)
    revert_to_task = workflow.tasks.get(number=1)
    reset_delay_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._reset_delay',
    )
    reset_task_to_pending_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._reset_task_to_pending',
    )
    get_return_actions_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._get_return_actions',
        return_value=([], []),
    )
    reset_not_started_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._reset_not_started_task',
    )
    run_return_actions_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._run_return_actions',
    )
    deactivate_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._deactivate_task',
    )
    start_next_tasks_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._start_next_tasks',
    )
    check_delay_workflow_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.check_delay_workflow',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    service._return_workflow_to_task(
        revert_from_tasks=(revert_from_task,),
        revert_to_tasks=(revert_to_task,),
    )

    # assert
    workflow.refresh_from_db()
    assert workflow.status == WorkflowStatus.RUNNING
    assert workflow.date_completed is None
    reset_delay_mock.assert_called_once_with(revert_from_task)
    reset_task_to_pending_mock.assert_called_once_with(revert_from_task)
    get_return_actions_mock.assert_called_once_with((revert_to_task,))
    reset_not_started_task_mock.assert_not_called()
    run_return_actions_mock.assert_called_once_with([])
    deactivate_task_mock.assert_called_once_with(parent_task=revert_to_task)
    start_next_tasks_mock.assert_called_once_with()
    check_delay_workflow_mock.assert_called_once_with()


def test__return_workflow_to_task__ok(mocker):

    """ Revert from tasks reset, return actions run, workflow
        is not completed: child tasks deactivated, next tasks started """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner, tasks_count=4)
    task_1 = workflow.tasks.get(number=1)
    task_2 = workflow.tasks.get(number=2)
    task_3 = workflow.tasks.get(number=3)
    task_4 = workflow.tasks.get(number=4)
    reset_delay_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._reset_delay',
    )
    reset_task_to_pending_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._reset_task_to_pending',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)
    service._returned_tasks_ids = {task_4.id}
    returned_tasks_ids_on_run = []
    actions = [(mocker.Mock(), task_1, {'by_condition': False})]
    get_return_actions_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._get_return_actions',
        return_value=(actions, [task_2]),
    )
    reset_not_started_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._reset_not_started_task',
    )

    def run_return_actions(return_actions):
        returned_tasks_ids_on_run.append(set(service._returned_tasks_ids))
        service._returned_tasks_ids.add(task_1.id)

    run_return_actions_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._run_return_actions',
        side_effect=run_return_actions,
    )
    deactivate_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._deactivate_task',
    )
    start_next_tasks_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._start_next_tasks',
    )
    check_delay_workflow_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.check_delay_workflow',
    )
    webhook_send_mock = mocker.patch(
        'src.processes.services.workflow_action'
        '.send_task_returned_webhook.delay',
    )
    revert_from_tasks = (task_3, task_4)
    revert_to_tasks = (task_1, task_2)

    # act
    service._return_workflow_to_task(
        revert_from_tasks=revert_from_tasks,
        revert_to_tasks=revert_to_tasks,
    )

    # assert
    assert reset_delay_mock.call_count == 2
    reset_delay_mock.assert_has_calls(
        [
            mocker.call(task_3),
            mocker.call(task_4),
        ],
    )
    assert reset_task_to_pending_mock.call_count == 2
    reset_task_to_pending_mock.assert_has_calls(
        [
            mocker.call(task_3),
            mocker.call(task_4),
        ],
    )
    get_return_actions_mock.assert_called_once_with(revert_to_tasks)
    reset_not_started_task_mock.assert_called_once_with(task_2)
    run_return_actions_mock.assert_called_once_with(actions)
    assert deactivate_task_mock.call_count == 2
    deactivate_task_mock.assert_has_calls(
        [
            mocker.call(parent_task=task_1),
            mocker.call(parent_task=task_2),
        ],
    )
    start_next_tasks_mock.assert_called_once_with()
    check_delay_workflow_mock.assert_called_once_with()
    webhook_send_mock.assert_not_called()
    assert service._revert_from_tasks_ids is None
    assert returned_tasks_ids_on_run == [set()]
    assert service._returned_tasks_ids == set()


def test__return_workflow_to_task__completed__not_deactivate_and_start_next(
    mocker,
):

    """ Workflow completed by return actions: child tasks
        are not deactivated and next tasks are not started """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    revert_from_task = workflow.tasks.get(number=2)
    revert_to_task = workflow.tasks.get(number=1)
    reset_delay_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._reset_delay',
    )
    reset_task_to_pending_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._reset_task_to_pending',
    )
    actions = [(mocker.Mock(), revert_to_task, {'by_condition': True})]
    get_return_actions_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._get_return_actions',
        return_value=(actions, []),
    )

    def complete_workflow(*args, **kwargs):
        workflow.status = WorkflowStatus.DONE

    run_return_actions_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._run_return_actions',
        side_effect=complete_workflow,
    )
    deactivate_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._deactivate_task',
    )
    start_next_tasks_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._start_next_tasks',
    )
    check_delay_workflow_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.check_delay_workflow',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)
    revert_to_tasks = (revert_to_task,)

    # act
    service._return_workflow_to_task(
        revert_from_tasks=(revert_from_task,),
        revert_to_tasks=revert_to_tasks,
    )

    # assert
    reset_delay_mock.assert_called_once_with(revert_from_task)
    reset_task_to_pending_mock.assert_called_once_with(revert_from_task)
    get_return_actions_mock.assert_called_once_with(revert_to_tasks)
    run_return_actions_mock.assert_called_once_with(actions)
    deactivate_task_mock.assert_not_called()
    start_next_tasks_mock.assert_not_called()
    check_delay_workflow_mock.assert_called_once_with()


def test__return_workflow_to_task__webhook_exists__send_webhook(mocker):

    """ Task returned webhook is sent """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    create_task_returned_webhook(user=owner)
    revert_from_task = workflow.tasks.get(number=2)
    revert_to_task = workflow.tasks.get(number=1)
    reset_delay_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._reset_delay',
    )
    reset_task_to_pending_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._reset_task_to_pending',
    )
    get_return_actions_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._get_return_actions',
        return_value=([], []),
    )
    run_return_actions_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._run_return_actions',
    )
    deactivate_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._deactivate_task',
    )
    start_next_tasks_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._start_next_tasks',
    )
    check_delay_workflow_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.check_delay_workflow',
    )
    webhook_send_mock = mocker.patch(
        'src.processes.services.workflow_action'
        '.send_task_returned_webhook.delay',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    service._return_workflow_to_task(
        revert_from_tasks=(revert_from_task,),
        revert_to_tasks=(revert_to_task,),
    )

    # assert
    webhook_send_mock.assert_called_once_with(
        user_id=owner.id,
        account_id=account.id,
        payload=revert_from_task.webhook_payload(),
    )
    reset_delay_mock.assert_called_once_with(revert_from_task)
    reset_task_to_pending_mock.assert_called_once_with(revert_from_task)
    get_return_actions_mock.assert_called_once_with((revert_to_task,))
    run_return_actions_mock.assert_called_once_with([])
    deactivate_task_mock.assert_called_once_with(parent_task=revert_to_task)
    start_next_tasks_mock.assert_called_once_with()
    check_delay_workflow_mock.assert_called_once_with()


def test__return_workflow_to_task__completed__send_webhook(mocker):

    """ Workflow completed by return actions: task returned webhook
        is sent, child tasks are not deactivated """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    create_task_returned_webhook(user=owner)
    revert_from_task = workflow.tasks.get(number=2)
    revert_to_task = workflow.tasks.get(number=1)
    reset_delay_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._reset_delay',
    )
    reset_task_to_pending_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._reset_task_to_pending',
    )
    actions = [(mocker.Mock(), revert_to_task, {'by_condition': True})]
    get_return_actions_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._get_return_actions',
        return_value=(actions, []),
    )

    def complete_workflow(*args, **kwargs):
        workflow.status = WorkflowStatus.DONE

    run_return_actions_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._run_return_actions',
        side_effect=complete_workflow,
    )
    deactivate_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._deactivate_task',
    )
    start_next_tasks_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._start_next_tasks',
    )
    check_delay_workflow_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.check_delay_workflow',
    )
    webhook_send_mock = mocker.patch(
        'src.processes.services.workflow_action'
        '.send_task_returned_webhook.delay',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)
    revert_to_tasks = (revert_to_task,)

    # act
    service._return_workflow_to_task(
        revert_from_tasks=(revert_from_task,),
        revert_to_tasks=revert_to_tasks,
    )

    # assert
    reset_delay_mock.assert_called_once_with(revert_from_task)
    reset_task_to_pending_mock.assert_called_once_with(revert_from_task)
    get_return_actions_mock.assert_called_once_with(revert_to_tasks)
    run_return_actions_mock.assert_called_once_with(actions)
    deactivate_task_mock.assert_not_called()
    start_next_tasks_mock.assert_not_called()
    check_delay_workflow_mock.assert_called_once_with()
    webhook_send_mock.assert_called_once_with(
        user_id=owner.id,
        account_id=account.id,
        payload=revert_from_task.webhook_payload(),
    )


def test__get_return_actions__start_action__resolve_in_return_mode(mocker):

    """ One task with the start action: the action is resolved
        in return mode and returned with the task and the kwargs
        from the resolving, the action is not run """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=1)
    action_method = mocker.Mock(__name__=ConditionAction.START_TASK)
    by_condition = True
    execute_conditions_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.execute_conditions',
        return_value=(action_method, by_condition),
    )
    start_task_mock = mocker.Mock(__name__=ConditionAction.START_TASK)
    action_kwargs = {'by_condition': by_condition}
    resolve_start_action_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._resolve_start_action',
        return_value=(start_task_mock, action_kwargs),
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    actions, not_started_tasks = service._get_return_actions([task])

    # assert
    execute_conditions_mock.assert_called_once_with(task)
    resolve_start_action_mock.assert_called_once_with(
        task=task,
        action_method=action_method,
        by_condition=by_condition,
        is_returned=True,
    )
    assert actions == [(start_task_mock, task, action_kwargs)]
    assert not_started_tasks == []
    action_method.assert_not_called()
    start_task_mock.assert_not_called()
    assert service._returned_tasks_ids == set()


def test__get_return_actions__action_method_none__return_not_started(mocker):

    """ The start condition of the task is not passed: the task
        is returned as not started, the action is not resolved """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=1)
    execute_conditions_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.execute_conditions',
        return_value=(None, False),
    )
    resolve_start_action_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._resolve_start_action',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    actions, not_started_tasks = service._get_return_actions([task])

    # assert
    execute_conditions_mock.assert_called_once_with(task)
    resolve_start_action_mock.assert_not_called()
    assert actions == []
    assert not_started_tasks == [task]
    assert service._returned_tasks_ids == set()


def test__get_return_actions__actions__order_start_skip_end(mocker):

    """ The tasks resolve to end workflow (task 1),
        skip task (task 2) and start task (task 3): the actions
        are returned in order start, skip, end regardless
        of the tasks order, the actions are not run """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task_1 = workflow.tasks.get(number=1)
    task_2 = workflow.tasks.get(number=2)
    task_3 = workflow.tasks.get(number=3)
    end_process_mock = mocker.Mock(__name__=ConditionAction.END_WORKFLOW)
    skip_task_mock = mocker.Mock(__name__=ConditionAction.SKIP_TASK)
    start_task_mock = mocker.Mock(__name__=ConditionAction.START_TASK)
    execute_conditions_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.execute_conditions',
        side_effect=[
            (end_process_mock, True),
            (skip_task_mock, True),
            (start_task_mock, False),
        ],
    )
    resolve_start_action_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._resolve_start_action',
        side_effect=[
            (end_process_mock, {'by_condition': True}),
            (skip_task_mock, {'by_condition': True}),
            (start_task_mock, {'by_condition': False}),
        ],
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    actions, not_started_tasks = service._get_return_actions(
        [task_1, task_2, task_3],
    )

    # assert
    assert execute_conditions_mock.call_count == 3
    execute_conditions_mock.assert_has_calls(
        [
            mocker.call(task_1),
            mocker.call(task_2),
            mocker.call(task_3),
        ],
        any_order=True,
    )
    assert resolve_start_action_mock.call_count == 3
    resolve_start_action_mock.assert_has_calls(
        [
            mocker.call(
                task=task_1,
                action_method=end_process_mock,
                by_condition=True,
                is_returned=True,
            ),
            mocker.call(
                task=task_2,
                action_method=skip_task_mock,
                by_condition=True,
                is_returned=True,
            ),
            mocker.call(
                task=task_3,
                action_method=start_task_mock,
                by_condition=False,
                is_returned=True,
            ),
        ],
        any_order=True,
    )
    assert actions == [
        (start_task_mock, task_3, {'by_condition': False}),
        (skip_task_mock, task_2, {'by_condition': True}),
        (end_process_mock, task_1, {'by_condition': True}),
    ]
    assert not_started_tasks == []
    end_process_mock.assert_not_called()
    skip_task_mock.assert_not_called()
    start_task_mock.assert_not_called()


def test__get_return_actions__start_resolved_to_skip__order_as_skip(mocker):

    """ Both tasks have the start action, task 1 must be skipped
        (e.g. "skip on return") and is resolved to skip task:
        the start of task 2 is returned first, then the skip
        of task 1 with the kwargs from the resolving """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task_1 = workflow.tasks.get(number=1)
    task_2 = workflow.tasks.get(number=2)
    action_method = mocker.Mock(__name__=ConditionAction.START_TASK)
    execute_conditions_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.execute_conditions',
        return_value=(action_method, True),
    )
    skip_task_mock = mocker.Mock(__name__=ConditionAction.SKIP_TASK)
    start_task_mock = mocker.Mock(__name__=ConditionAction.START_TASK)
    skip_kwargs = {
        'by_condition': False,
        'performers': True,
        'task_prepared': True,
    }
    resolve_start_action_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._resolve_start_action',
        side_effect=[
            (skip_task_mock, skip_kwargs),
            (start_task_mock, {'by_condition': True}),
        ],
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    actions, not_started_tasks = service._get_return_actions(
        [task_1, task_2],
    )

    # assert
    assert execute_conditions_mock.call_count == 2
    execute_conditions_mock.assert_has_calls(
        [
            mocker.call(task_1),
            mocker.call(task_2),
        ],
        any_order=True,
    )
    assert resolve_start_action_mock.call_count == 2
    resolve_start_action_mock.assert_has_calls(
        [
            mocker.call(
                task=task_1,
                action_method=action_method,
                by_condition=True,
                is_returned=True,
            ),
            mocker.call(
                task=task_2,
                action_method=action_method,
                by_condition=True,
                is_returned=True,
            ),
        ],
        any_order=True,
    )
    assert actions == [
        (start_task_mock, task_2, {'by_condition': True}),
        (skip_task_mock, task_1, skip_kwargs),
    ]
    assert not_started_tasks == []


def test__get_return_actions__many_tasks__keep_tasks_order(mocker):

    """ Tasks 1 and 3 are not started, tasks 2 and 4 have the start
        action: the actions and the not started tasks keep
        the tasks order """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner, tasks_count=4)
    task_1 = workflow.tasks.get(number=1)
    task_2 = workflow.tasks.get(number=2)
    task_3 = workflow.tasks.get(number=3)
    task_4 = workflow.tasks.get(number=4)
    action_method = mocker.Mock(__name__=ConditionAction.START_TASK)
    execute_conditions_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.execute_conditions',
        side_effect=[
            (None, False),
            (action_method, False),
            (None, False),
            (action_method, False),
        ],
    )
    start_task_mock = mocker.Mock(__name__=ConditionAction.START_TASK)
    action_kwargs = {'by_condition': False}
    resolve_start_action_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._resolve_start_action',
        return_value=(start_task_mock, action_kwargs),
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    actions, not_started_tasks = service._get_return_actions(
        [task_1, task_2, task_3, task_4],
    )

    # assert
    assert execute_conditions_mock.call_count == 4
    execute_conditions_mock.assert_has_calls(
        [
            mocker.call(task_1),
            mocker.call(task_2),
            mocker.call(task_3),
            mocker.call(task_4),
        ],
        any_order=True,
    )
    assert resolve_start_action_mock.call_count == 2
    resolve_start_action_mock.assert_has_calls(
        [
            mocker.call(
                task=task_2,
                action_method=action_method,
                by_condition=False,
                is_returned=True,
            ),
            mocker.call(
                task=task_4,
                action_method=action_method,
                by_condition=False,
                is_returned=True,
            ),
        ],
        any_order=True,
    )
    assert actions == [
        (start_task_mock, task_2, action_kwargs),
        (start_task_mock, task_4, action_kwargs),
    ]
    assert not_started_tasks == [task_1, task_3]


def test__get_return_actions__no_tasks__return_empty(mocker):

    """ No tasks: conditions are not checked,
        no actions and no not started tasks are returned """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    execute_conditions_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.execute_conditions',
    )
    resolve_start_action_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._resolve_start_action',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    actions, not_started_tasks = service._get_return_actions([])

    # assert
    execute_conditions_mock.assert_not_called()
    resolve_start_action_mock.assert_not_called()
    assert actions == []
    assert not_started_tasks == []


def test__run_return_actions__one_action__call_with_is_returned(mocker):

    """ One action: it is run with the task, is_returned=True
        and its kwargs, the task is marked as returned """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=1)
    action_method = mocker.Mock()
    action_kwargs = {
        'by_condition': False,
        'performers': True,
        'task_prepared': True,
    }
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    service._run_return_actions([(action_method, task, action_kwargs)])

    # assert
    action_method.assert_called_once_with(
        task=task,
        is_returned=True,
        by_condition=False,
        performers=True,
        task_prepared=True,
    )
    assert service._returned_tasks_ids == {task.id}


def test__run_return_actions__many_actions__run_all(mocker):

    """ Three actions of different tasks: each action is run
        with its task, all the tasks are marked as returned """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task_1 = workflow.tasks.get(number=1)
    task_2 = workflow.tasks.get(number=2)
    task_3 = workflow.tasks.get(number=3)
    start_task_mock = mocker.Mock()
    skip_task_mock = mocker.Mock()
    end_process_mock = mocker.Mock()
    actions = [
        (start_task_mock, task_3, {'by_condition': False}),
        (skip_task_mock, task_2, {'by_condition': True}),
        (end_process_mock, task_1, {'by_condition': True}),
    ]
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    service._run_return_actions(actions)

    # assert
    start_task_mock.assert_called_once_with(
        task=task_3,
        is_returned=True,
        by_condition=False,
    )
    skip_task_mock.assert_called_once_with(
        task=task_2,
        is_returned=True,
        by_condition=True,
    )
    end_process_mock.assert_called_once_with(
        task=task_1,
        is_returned=True,
        by_condition=True,
    )
    assert service._returned_tasks_ids == {task_1.id, task_2.id, task_3.id}


def test__run_return_actions__task_already_returned__skip_action(mocker):

    """ Task 1 is already processed in the current return:
        its action is not run, the action of task 2 is run """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task_1 = workflow.tasks.get(number=1)
    task_2 = workflow.tasks.get(number=2)
    action_1_mock = mocker.Mock()
    action_2_mock = mocker.Mock()
    actions = [
        (action_1_mock, task_1, {'by_condition': False}),
        (action_2_mock, task_2, {'by_condition': False}),
    ]
    service = WorkflowActionService(user=owner, workflow=workflow)
    service._returned_tasks_ids = {task_1.id}

    # act
    service._run_return_actions(actions)

    # assert
    action_1_mock.assert_not_called()
    action_2_mock.assert_called_once_with(
        task=task_2,
        is_returned=True,
        by_condition=False,
    )
    assert service._returned_tasks_ids == {task_1.id, task_2.id}


def test__run_return_actions__same_task_twice__run_first_action_once(mocker):

    """ Two actions of the same task: only the first one is run """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=1)
    action_1_mock = mocker.Mock()
    action_2_mock = mocker.Mock()
    actions = [
        (action_1_mock, task, {'by_condition': False}),
        (action_2_mock, task, {'by_condition': True}),
    ]
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    service._run_return_actions(actions)

    # assert
    action_1_mock.assert_called_once_with(
        task=task,
        is_returned=True,
        by_condition=False,
    )
    action_2_mock.assert_not_called()
    assert service._returned_tasks_ids == {task.id}


def test__run_return_actions__workflow_completed__skip_next_actions(mocker):

    """ The first action completes the workflow (e.g. end workflow):
        the rest actions are not run and their tasks
        are not marked as returned """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task_1 = workflow.tasks.get(number=1)
    task_2 = workflow.tasks.get(number=2)
    service = WorkflowActionService(user=owner, workflow=workflow)

    def complete_workflow(**kwargs):
        service.workflow.status = WorkflowStatus.DONE

    action_1_mock = mocker.Mock(side_effect=complete_workflow)
    action_2_mock = mocker.Mock()
    actions = [
        (action_1_mock, task_1, {'by_condition': True}),
        (action_2_mock, task_2, {'by_condition': False}),
    ]

    # act
    service._run_return_actions(actions)

    # assert
    action_1_mock.assert_called_once_with(
        task=task_1,
        is_returned=True,
        by_condition=True,
    )
    action_2_mock.assert_not_called()
    assert service._returned_tasks_ids == {task_1.id}


def test__run_return_actions__skipped_action__not_stop_on_completed(mocker):

    """ The workflow is already completed, the action of task 1
        is skipped as already returned: the completion is checked
        only after a run action, so the action of task 2 is run
        and the rest are not. The return sets the workflow running
        before the actions, so only a run action can complete it """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    workflow.status = WorkflowStatus.DONE
    workflow.save(update_fields=['status'])
    task_1 = workflow.tasks.get(number=1)
    task_2 = workflow.tasks.get(number=2)
    task_3 = workflow.tasks.get(number=3)
    action_1_mock = mocker.Mock()
    action_2_mock = mocker.Mock()
    action_3_mock = mocker.Mock()
    actions = [
        (action_1_mock, task_1, {'by_condition': False}),
        (action_2_mock, task_2, {'by_condition': False}),
        (action_3_mock, task_3, {'by_condition': False}),
    ]
    service = WorkflowActionService(user=owner, workflow=workflow)
    service._returned_tasks_ids = {task_1.id}

    # act
    service._run_return_actions(actions)

    # assert
    action_1_mock.assert_not_called()
    action_2_mock.assert_called_once_with(
        task=task_2,
        is_returned=True,
        by_condition=False,
    )
    action_3_mock.assert_not_called()
    assert service._returned_tasks_ids == {task_1.id, task_2.id}


def test__run_return_actions__no_actions__nothing_returned():

    """ No actions: no tasks are marked as returned """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    service._run_return_actions([])

    # assert
    assert service._returned_tasks_ids == set()


def test_revert__user_is_guest__raise_permission_denied(mocker):

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner, active_task_number=2)
    task = workflow.tasks.get(number=2)
    guest = create_test_guest(account=account)

    validate_revert_is_possible_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._validate_revert_is_possible',
    )
    clear_mock = mocker.patch(
        'src.processes.services.workflow_action.MarkdownService.clear',
    )
    task_revert_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.task_revert_event',
    )
    task_revert_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.task_revert',
    )
    task_returned_analytics_mock = mocker.patch(
        'src.processes.services.workflow_action.AnalyticService'
        '.task_returned',
    )
    return_workflow_to_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._return_workflow_to_task',
    )
    service = WorkflowActionService(user=guest, workflow=workflow)
    comment = 'comment'

    # act
    with pytest.raises(exceptions.PermissionDenied) as ex:
        service.revert(
            comment=comment,
            revert_from_task=task,
        )

    # assert
    assert ex.value.message == str(messages.MSG_PW_0011)
    validate_revert_is_possible_mock.assert_not_called()
    clear_mock.assert_not_called()
    task_revert_event_mock.assert_not_called()
    task_revert_mock.assert_not_called()
    task_returned_analytics_mock.assert_not_called()
    return_workflow_to_task_mock.assert_not_called()


@pytest.mark.parametrize('status', TaskStatus.INACTIVE_STATUS)
def test_revert__task_not_active__raise_exception(mocker, status):

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner, active_task_number=2)
    task = workflow.tasks.get(number=2)
    task.status = status
    task.save()

    validate_revert_is_possible_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._validate_revert_is_possible',
    )
    clear_mock = mocker.patch(
        'src.processes.services.workflow_action.MarkdownService.clear',
    )
    task_revert_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.task_revert_event',
    )
    task_revert_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.task_revert',
    )
    task_returned_analytics_mock = mocker.patch(
        'src.processes.services.workflow_action.AnalyticService'
        '.task_returned',
    )
    return_workflow_to_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._return_workflow_to_task',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)
    comment = 'comment'

    # act
    with pytest.raises(exceptions.RevertInactiveTask) as ex:
        service.revert(comment=comment, revert_from_task=task)

    # assert
    assert ex.value.message == str(messages.MSG_PW_0086)
    validate_revert_is_possible_mock.assert_not_called()
    clear_mock.assert_not_called()
    task_revert_event_mock.assert_not_called()
    task_revert_mock.assert_not_called()
    task_returned_analytics_mock.assert_not_called()
    return_workflow_to_task_mock.assert_not_called()


def test_revert__running_sub_workflow__raise_exception(mocker):

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    ancestor_workflow = create_test_workflow(owner, active_task_number=2)
    ancestor_task = ancestor_workflow.tasks.get(number=2)
    workflow = create_test_workflow(user=owner, ancestor_task=ancestor_task)

    validate_revert_is_possible_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._validate_revert_is_possible',
    )
    clear_mock = mocker.patch(
        'src.processes.services.workflow_action.MarkdownService.clear',
    )
    task_revert_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.task_revert_event',
    )
    task_revert_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.task_revert',
    )
    task_returned_analytics_mock = mocker.patch(
        'src.processes.services.workflow_action.AnalyticService'
        '.task_returned',
    )
    return_workflow_to_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._return_workflow_to_task',
    )
    service = WorkflowActionService(user=owner, workflow=workflow)
    comment = 'comment'

    # act
    with pytest.raises(exceptions.BlockedBySubWorkflows) as ex:
        service.revert(
            comment=comment,
            revert_from_task=ancestor_task,
        )

    # assert
    assert ex.value.message == str(messages.MSG_PW_0071)
    validate_revert_is_possible_mock.assert_not_called()
    clear_mock.assert_not_called()
    task_revert_event_mock.assert_not_called()
    task_revert_mock.assert_not_called()
    task_returned_analytics_mock.assert_not_called()
    return_workflow_to_task_mock.assert_not_called()


def test_revert__workflow_snoozed__raise_exception(mocker):

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(
        user=owner,
        status=WorkflowStatus.DELAYED,
        active_task_number=2,
    )
    task = workflow.tasks.get(number=2)
    validate_revert_is_possible_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._validate_revert_is_possible',
    )
    clear_mock = mocker.patch(
        'src.processes.services.workflow_action.MarkdownService.clear',
    )
    task_revert_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.task_revert_event',
    )
    task_revert_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.task_revert',
    )
    task_returned_analytics_mock = mocker.patch(
        'src.processes.services.workflow_action.AnalyticService'
        '.task_returned',
    )
    return_workflow_to_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._return_workflow_to_task',
    )

    service = WorkflowActionService(user=owner, workflow=workflow)
    comment = 'comment'

    # act
    with pytest.raises(exceptions.DelayedWorkflowCannotBeChanged) as ex:
        service.revert(comment=comment, revert_from_task=task)

    # assert
    assert ex.value.message == str(messages.MSG_PW_0072)
    validate_revert_is_possible_mock.assert_not_called()
    clear_mock.assert_not_called()
    task_revert_event_mock.assert_not_called()
    task_revert_mock.assert_not_called()
    task_returned_analytics_mock.assert_not_called()
    return_workflow_to_task_mock.assert_not_called()


def test_revert__workflow_completed__raise_exception(mocker):

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(
        user=owner,
        status=WorkflowStatus.DONE,
        active_task_number=2,
    )
    task = workflow.tasks.get(number=2)
    validate_revert_is_possible_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._validate_revert_is_possible',
    )
    clear_comment = 'clear'
    clear_mock = mocker.patch(
        'src.processes.services.workflow_action.MarkdownService.clear',
        return_value=clear_comment,
    )
    task_revert_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.task_revert_event',
    )
    task_revert_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.task_revert',
    )
    task_returned_analytics_mock = mocker.patch(
        'src.processes.services.workflow_action.AnalyticService'
        '.task_returned',
    )
    return_workflow_to_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._return_workflow_to_task',
    )

    service = WorkflowActionService(user=owner, workflow=workflow)
    comment = 'comment'

    # act
    with pytest.raises(exceptions.CompletedWorkflowCannotBeChanged) as ex:
        service.revert(comment=comment, revert_from_task=task)

    # assert
    assert ex.value.message == str(messages.MSG_PW_0017)
    validate_revert_is_possible_mock.assert_not_called()
    clear_mock.assert_not_called()
    task_revert_event_mock.assert_not_called()
    task_revert_mock.assert_not_called()
    task_returned_analytics_mock.assert_not_called()
    return_workflow_to_task_mock.assert_not_called()


def test_revert__no_performer_not_account_owner__raise_not_performer(mocker):

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner)
    task = workflow.tasks.get(number=1)
    TaskPerformer.objects.filter(task=task).delete()
    user = create_test_not_admin(account=account)
    validate_revert_is_possible_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._validate_revert_is_possible',
    )
    clear_mock = mocker.patch(
        'src.processes.services.workflow_action.MarkdownService.clear',
    )
    task_revert_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.task_revert_event',
    )
    task_revert_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.task_revert',
    )
    task_returned_analytics_mock = mocker.patch(
        'src.processes.services.workflow_action.AnalyticService'
        '.task_returned',
    )
    return_workflow_to_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._return_workflow_to_task',
    )
    get_performers_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService.'
        '_get_performers_for_user',
        return_value=None,
    )
    service = WorkflowActionService(user=user, workflow=workflow)
    comment = 'comment'

    # act
    with pytest.raises(exceptions.UserNotPerformer) as ex:
        service.revert(comment=comment, revert_from_task=task)

    # assert
    assert ex.value.message == str(messages.MSG_PW_0087)
    get_performers_mock.assert_called_once_with(task=task)
    validate_revert_is_possible_mock.assert_not_called()
    clear_mock.assert_not_called()
    task_revert_event_mock.assert_not_called()
    task_revert_mock.assert_not_called()
    task_returned_analytics_mock.assert_not_called()
    return_workflow_to_task_mock.assert_not_called()


def test_revert__user_performer__ok(mocker):

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    user = create_test_admin(account=account)
    workflow = create_test_workflow(user=owner, active_task_number=2)
    revert_from_task = workflow.tasks.get(number=2)
    revert_from_task.taskperformer_set.all().delete()
    TaskPerformer.objects.create(
        task_id=revert_from_task.id,
        user_id=user.id,
    )
    revert_to_task = workflow.tasks.get(number=1)
    validate_revert_is_possible_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._validate_revert_is_possible',
    )
    clear_comment = 'clear'
    clear_mock = mocker.patch(
        'src.processes.services.workflow_action.MarkdownService.clear',
        return_value=clear_comment,
    )
    task_revert_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.task_revert_event',
    )
    task_revert_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.task_revert',
    )
    task_returned_analytics_mock = mocker.patch(
        'src.processes.services.workflow_action.AnalyticService'
        '.task_returned',
    )
    return_workflow_to_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._return_workflow_to_task',
    )
    comment = 'comment'
    is_superuser = True
    auth_type = AuthTokenType.API
    service = WorkflowActionService(
        user=user,
        workflow=workflow,
        is_superuser=is_superuser,
        auth_type=auth_type,
    )

    # act
    service.revert(comment=comment, revert_from_task=revert_from_task)

    # assert
    validate_revert_is_possible_mock.assert_called_once_with(
        revert_to_tasks=[revert_to_task],
        revert_from_tasks=[revert_from_task],
    )
    clear_mock.assert_called_once_with(comment)
    task_revert_event_mock.assert_called_once_with(
        task=revert_to_task,
        user=user,
        text=comment,
        clear_text=clear_comment,
    )
    task_revert_mock.assert_called_once_with(
        user=user,
        auth_type=auth_type,
        task=revert_to_task,
    )
    task_returned_analytics_mock.assert_called_once_with(
        user=user,
        task=revert_from_task,
        is_superuser=is_superuser,
        auth_type=auth_type,
    )
    return_workflow_to_task_mock.assert_called_once_with(
        revert_from_tasks=[revert_from_task],
        revert_to_tasks=[revert_to_task],
    )


def test_return_to__ok(mocker):

    # arrange
    account = create_test_account()
    create_test_owner(account=account)
    user = create_test_admin(account=account)
    workflow = create_test_workflow(user, active_task_number=2)
    revert_to_task = workflow.tasks.get(number=1)
    revert_from_task = workflow.tasks.get(number=2)

    execute_conditions_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.execute_conditions',
        return_value=(WorkflowActionService.start_task, False),
    )
    workflow_revert_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.workflow_revert_event',
    )
    workflow_return_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.workflow_return',
    )
    workflow_returned_mock = mocker.patch(
        'src.processes.services.workflow_action.AnalyticService'
        '.workflow_returned',
    )
    return_workflow_to_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._return_workflow_to_task',
    )
    is_superuser = True
    auth_type = AuthTokenType.API
    service = WorkflowActionService(
        user=user,
        workflow=workflow,
        is_superuser=is_superuser,
        auth_type=auth_type,
    )

    # act
    service.return_to(revert_to_task=revert_to_task)

    # assert
    execute_conditions_mock.assert_called_once_with(revert_to_task)
    workflow_revert_event_mock.assert_called_once_with(
        task=revert_to_task,
        user=user,
    )
    workflow_return_mock.assert_called_once_with(
        user=user,
        auth_type=auth_type,
        task=revert_to_task,
    )
    workflow_returned_mock.assert_called_once_with(
        user=user,
        task=revert_to_task,
        workflow=workflow,
        is_superuser=is_superuser,
        auth_type=auth_type,
    )
    return_workflow_to_task_mock.assert_called_once_with(
        revert_from_tasks=[revert_from_task],
        revert_to_tasks=(revert_to_task,),
    )


def test_return_to__task_pending__raise_future_task(mocker):

    # arrange
    account = create_test_account()
    create_test_owner(account=account)
    user = create_test_admin(account=account)
    workflow = create_test_workflow(user, active_task_number=2)
    revert_to_task = workflow.tasks.get(number=1)
    revert_to_task.status = TaskStatus.PENDING
    revert_to_task.save()
    execute_conditions_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.execute_conditions',
        return_value=(WorkflowActionService.start_task, False),
    )
    workflow_revert_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.workflow_revert_event',
    )
    workflow_return_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.workflow_return',
    )
    workflow_returned_mock = mocker.patch(
        'src.processes.services.workflow_action.AnalyticService'
        '.workflow_returned',
    )
    return_workflow_to_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._return_workflow_to_task',
    )
    service = WorkflowActionService(user=user, workflow=workflow)

    # act
    with pytest.raises(exceptions.ReturnToFutureTask) as ex:
        service.return_to(revert_to_task=revert_to_task)

    # assert
    assert ex.value.message == str(messages.MSG_PW_0081)
    execute_conditions_mock.assert_not_called()
    workflow_revert_event_mock.assert_not_called()
    workflow_return_mock.assert_not_called()
    workflow_returned_mock.assert_not_called()
    return_workflow_to_task_mock.assert_not_called()


@pytest.mark.parametrize('action', (WorkflowActionService.skip_task, None))
def test_return_to__action_skip_task__raise_exception(mocker, action):

    # arrange
    account = create_test_account()
    create_test_owner(account=account)
    user = create_test_admin(account=account)
    workflow = create_test_workflow(user, active_task_number=2)
    revert_to_task = workflow.tasks.get(number=1)

    execute_conditions_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.execute_conditions',
        return_value=(action, False),
    )
    workflow_revert_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.workflow_revert_event',
    )
    workflow_return_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.workflow_return',
    )
    workflow_returned_mock = mocker.patch(
        'src.processes.services.workflow_action.AnalyticService'
        '.workflow_returned',
    )
    return_workflow_to_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._return_workflow_to_task',
    )
    service = WorkflowActionService(user=user, workflow=workflow)

    # act
    with pytest.raises(exceptions.WorkflowActionServiceException) as ex:
        service.return_to(revert_to_task=revert_to_task)

    # assert
    assert ex.value.message == str(messages.MSG_PW_0079(revert_to_task.name))
    execute_conditions_mock.assert_called_once_with(revert_to_task)
    workflow_revert_event_mock.assert_not_called()
    workflow_return_mock.assert_not_called()
    workflow_returned_mock.assert_not_called()
    return_workflow_to_task_mock.assert_not_called()


def test_return_to__skip_on_return__raise_exception(mocker):

    # arrange
    account = create_test_account()
    create_test_owner(account=account)
    user = create_test_admin(account=account)
    workflow = create_test_workflow(user, active_task_number=2)
    revert_to_task = workflow.tasks.get(number=1)
    revert_to_task.skip_on_return = True
    revert_to_task.save(update_fields=['skip_on_return'])

    mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.execute_conditions',
        return_value=(WorkflowActionService.start_task, False),
    )
    validate_revert_is_possible_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._validate_revert_is_possible',
    )
    workflow_revert_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.workflow_revert_event',
    )
    workflow_returned_mock = mocker.patch(
        'src.processes.services.workflow_action.AnalyticService'
        '.workflow_returned',
    )
    return_workflow_to_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._return_workflow_to_task',
    )
    service = WorkflowActionService(user=user, workflow=workflow)

    # act
    with pytest.raises(exceptions.RevertToSkippedTask) as ex:
        service.return_to(revert_to_task=revert_to_task)

    # assert
    assert ex.value.message == str(messages.MSG_PW_0093(revert_to_task.name))
    validate_revert_is_possible_mock.assert_not_called()
    workflow_revert_event_mock.assert_not_called()
    workflow_returned_mock.assert_not_called()
    return_workflow_to_task_mock.assert_not_called()


def test_return_to__running_sub_wf_running__raise_blocked(mocker):

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    user = create_test_admin(account=account)
    ancestor_workflow = create_test_workflow(user, active_task_number=2)

    revert_from_task = ancestor_workflow.tasks.get(number=2)
    create_test_workflow(
        user=owner,
        ancestor_task=revert_from_task,
    )

    revert_to_task = ancestor_workflow.tasks.get(number=1)
    execute_conditions_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.execute_conditions',
        return_value=(WorkflowActionService.start_task, False),
    )
    workflow_revert_event_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowEventService'
        '.workflow_revert_event',
    )
    workflow_return_mock = mocker.patch(
        'src.processes.services.workflow_action.AuditEventService'
        '.workflow_return',
    )
    workflow_returned_mock = mocker.patch(
        'src.processes.services.workflow_action.AnalyticService'
        '.workflow_returned',
    )
    return_workflow_to_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._return_workflow_to_task',
    )
    service = WorkflowActionService(user=user, workflow=ancestor_workflow)

    # act
    with pytest.raises(exceptions.BlockedBySubWorkflows) as ex:
        service.return_to(revert_to_task=revert_to_task)

    # assert
    assert ex.value.message == str(messages.MSG_PW_0071)
    execute_conditions_mock.assert_called_once_with(revert_to_task)
    workflow_revert_event_mock.assert_not_called()
    workflow_return_mock.assert_not_called()
    workflow_returned_mock.assert_not_called()
    return_workflow_to_task_mock.assert_not_called()


def test_get_performers_for_user__explicit_user__ok():

    """Explicit user parameter"""

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    user_1 = create_test_admin(account=account)
    workflow = create_test_workflow(user=owner, tasks_count=1)
    task = workflow.tasks.get(number=1)
    task.taskperformer_set.all().delete()
    performer_1 = TaskPerformer.objects.create(
        task_id=task.id,
        user_id=user_1.id,
        type=PerformerType.USER,
    )
    service = WorkflowActionService(
        user=owner,
        workflow=workflow,
    )

    # act
    result = service._get_performers_for_user(
        task=task,
        user=user_1,
    )

    # assert
    assert result[0].id == performer_1.id
    assert len(result) == 1


def test_get_performers_for_user__user_completed__raise_exception():

    """Completed user performer"""

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    user_1 = create_test_admin(account=account)
    workflow = create_test_workflow(user=owner, tasks_count=1)
    task = workflow.tasks.get(number=1)
    task.taskperformer_set.all().delete()
    TaskPerformer.objects.create(
        task_id=task.id,
        user_id=user_1.id,
        type=PerformerType.USER,
        is_completed=True,
        date_completed=timezone.now(),
    )
    service = WorkflowActionService(
        user=user_1,
        workflow=workflow,
    )

    # act
    with pytest.raises(exceptions.UserAlreadyCompleteTask) as ex:
        service._get_performers_for_user(task=task)

    # assert
    assert ex.value.message == str(messages.MSG_PW_0007)


def test_get_performers_for_user__group_completed__raise_exception():

    """Completed group performer"""

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    user_1 = create_test_admin(account=account)
    workflow = create_test_workflow(user=owner, tasks_count=1)
    task = workflow.tasks.get(number=1)
    task.taskperformer_set.all().delete()
    group_1 = create_test_group(account=account, users=[user_1])
    TaskPerformer.objects.create(
        task_id=task.id,
        group_id=group_1.id,
        type=PerformerType.GROUP,
        is_completed=True,
        date_completed=timezone.now(),
    )
    service = WorkflowActionService(
        user=user_1,
        workflow=workflow,
    )

    # act
    with pytest.raises(exceptions.UserAlreadyCompleteTask) as ex:
        service._get_performers_for_user(task=task)

    # assert
    assert ex.value.message == str(messages.MSG_PW_0007)


def test_get_performers_for_user__group_user_completed__raise_exception():

    """Completed group_user performer"""

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    user_1 = create_test_admin(account=account)
    user_2 = create_test_not_admin(account=account)
    workflow = create_test_workflow(user=owner, tasks_count=1)
    task = workflow.tasks.get(number=1)
    task.taskperformer_set.all().delete()
    group_1 = create_test_group(account=account, users=[user_1, user_2])
    TaskPerformer.objects.create(
        task_id=task.id,
        group_id=group_1.id,
        type=PerformerType.GROUP,
        is_completed=False,
    )
    TaskPerformer.objects.create(
        task_id=task.id,
        user_id=user_1.id,
        type=PerformerType.GROUP_USER,
        is_completed=True,
        date_completed=timezone.now(),
    )
    service = WorkflowActionService(
        user=user_1,
        workflow=workflow,
    )

    # act
    with pytest.raises(exceptions.UserAlreadyCompleteTask) as ex:
        service._get_performers_for_user(task=task)

    # assert
    assert ex.value.message == str(messages.MSG_PW_0007)


def test_get_performers_for_user__directly_deleted__none():

    """Directly deleted performer"""

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    user_1 = create_test_admin(account=account)
    workflow = create_test_workflow(user=owner, tasks_count=1)
    task = workflow.tasks.get(number=1)
    task.taskperformer_set.all().delete()
    TaskPerformer.objects.create(
        task_id=task.id,
        user_id=user_1.id,
        type=PerformerType.USER,
        directly_status=DirectlyStatus.DELETED,
    )
    service = WorkflowActionService(
        user=user_1,
        workflow=workflow,
    )

    # act
    result = service._get_performers_for_user(task=task)

    # assert
    assert result is None


def test_complete_performers_for_user__user_incomplete__ok(mocker):

    """Incomplete user performer"""

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    user_1 = create_test_admin(account=account)
    workflow = create_test_workflow(user=owner, tasks_count=1)
    task = workflow.tasks.get(number=1)
    task.taskperformer_set.all().delete()
    performer_1 = TaskPerformer.objects.create(
        task_id=task.id,
        user_id=user_1.id,
        type=PerformerType.USER,
    )
    task_performers = [performer_1]
    current_date = timezone.now()
    timezone_now_mock = mocker.patch(
        target='src.processes.services.workflow_action.timezone.now',
        return_value=current_date,
    )
    service = WorkflowActionService(
        user=user_1,
        workflow=workflow,
    )

    # act
    service._complete_performers_for_user(
        task=task,
        task_performers=task_performers,
    )

    # assert
    performer_1.refresh_from_db()
    assert performer_1.is_completed is True
    assert performer_1.date_completed == current_date
    timezone_now_mock.assert_called_once_with()


def test_complete_performers_for_user__user_already_completed__skip(mocker):

    """Already completed user"""

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    user_1 = create_test_admin(account=account)
    workflow = create_test_workflow(user=owner, tasks_count=1)
    task = workflow.tasks.get(number=1)
    task.taskperformer_set.all().delete()
    completed_date = timezone.now() - timedelta(hours=1)
    performer_1 = TaskPerformer.objects.create(
        task_id=task.id,
        user_id=user_1.id,
        type=PerformerType.USER,
        is_completed=True,
        date_completed=completed_date,
    )
    task_performers = [performer_1]
    current_date = timezone.now()
    timezone_now_mock = mocker.patch(
        target='src.processes.services.workflow_action.timezone.now',
        return_value=current_date,
    )
    service = WorkflowActionService(
        user=user_1,
        workflow=workflow,
    )

    # act
    service._complete_performers_for_user(
        task=task,
        task_performers=task_performers,
    )

    # assert
    performer_1.refresh_from_db()
    assert performer_1.is_completed is True
    assert performer_1.date_completed == completed_date
    timezone_now_mock.assert_called_once_with()


def test_complete_performers_for_user__group_incomplete__ok(mocker):

    """Incomplete group without RCBA"""

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    user_1 = create_test_admin(account=account)
    workflow = create_test_workflow(user=owner, tasks_count=1)
    task = workflow.tasks.get(number=1)
    task.require_completion_by_all = False
    task.save(update_fields=['require_completion_by_all'])
    task.taskperformer_set.all().delete()
    group_1 = create_test_group(account=account, users=[user_1])
    performer_1 = TaskPerformer.objects.create(
        task_id=task.id,
        group_id=group_1.id,
        type=PerformerType.GROUP,
    )
    task_performers = [performer_1]
    current_date = timezone.now()
    timezone_now_mock = mocker.patch(
        target='src.processes.services.workflow_action.timezone.now',
        return_value=current_date,
    )
    service = WorkflowActionService(
        user=user_1,
        workflow=workflow,
    )

    # act
    service._complete_performers_for_user(
        task=task,
        task_performers=task_performers,
    )

    # assert
    performer_1.refresh_from_db()
    assert performer_1.is_completed is True
    assert performer_1.date_completed == current_date
    assert not TaskPerformer.objects.filter(
        task_id=task.id,
        user_id=user_1.id,
        type=PerformerType.GROUP_USER,
    ).exists()
    timezone_now_mock.assert_called_once_with()


def test_complete_performers_for_user__group_already_completed__skip(mocker):

    """Already completed group without RCBA"""

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    user_1 = create_test_admin(account=account)
    workflow = create_test_workflow(user=owner, tasks_count=1)
    task = workflow.tasks.get(number=1)
    task.require_completion_by_all = False
    task.save(update_fields=['require_completion_by_all'])
    task.taskperformer_set.all().delete()
    group_1 = create_test_group(account=account, users=[user_1])
    completed_date = timezone.now() - timedelta(hours=1)
    performer_1 = TaskPerformer.objects.create(
        task_id=task.id,
        group_id=group_1.id,
        type=PerformerType.GROUP,
        is_completed=True,
        date_completed=completed_date,
    )
    task_performers = [performer_1]
    current_date = timezone.now()
    timezone_now_mock = mocker.patch(
        target='src.processes.services.workflow_action.timezone.now',
        return_value=current_date,
    )
    service = WorkflowActionService(
        user=user_1,
        workflow=workflow,
    )

    # act
    service._complete_performers_for_user(
        task=task,
        task_performers=task_performers,
    )

    # assert
    performer_1.refresh_from_db()
    assert performer_1.is_completed is True
    assert performer_1.date_completed == completed_date
    assert not TaskPerformer.objects.filter(
        task_id=task.id,
        user_id=user_1.id,
        type=PerformerType.GROUP_USER,
    ).exists()
    timezone_now_mock.assert_called_once_with()


def test_complete_performers_for_user__group_rcba__create_group_user(mocker):

    """Group with RCBA creates group_user"""

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    user_1 = create_test_admin(account=account)
    user_2 = create_test_not_admin(account=account)
    workflow = create_test_workflow(user=owner, tasks_count=1)
    task = workflow.tasks.get(number=1)
    task.require_completion_by_all = True
    task.save(update_fields=['require_completion_by_all'])
    task.taskperformer_set.all().delete()
    group_1 = create_test_group(account=account, users=[user_1, user_2])
    performer_1 = TaskPerformer.objects.create(
        task_id=task.id,
        group_id=group_1.id,
        type=PerformerType.GROUP,
    )
    task_performers = [performer_1]
    current_date = timezone.now()
    timezone_now_mock = mocker.patch(
        target='src.processes.services.workflow_action.timezone.now',
        return_value=current_date,
    )
    service = WorkflowActionService(
        user=user_1,
        workflow=workflow,
    )

    # act
    service._complete_performers_for_user(
        task=task,
        task_performers=task_performers,
    )

    # assert
    performer_1.refresh_from_db()
    assert performer_1.is_completed is False
    group_user_1 = TaskPerformer.objects.get(
        task_id=task.id,
        user_id=user_1.id,
        type=PerformerType.GROUP_USER,
    )
    assert group_user_1.is_completed is True
    assert group_user_1.date_completed == current_date
    timezone_now_mock.assert_called_once_with()


def test_complete_performers_for_user__group_rcba__explicit_user__ok(mocker):

    """Group with RCBA creates group_user for explicit user"""

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    user_1 = create_test_admin(account=account)
    user_2 = create_test_not_admin(account=account)
    workflow = create_test_workflow(user=owner, tasks_count=1)
    task = workflow.tasks.get(number=1)
    task.require_completion_by_all = True
    task.save(update_fields=['require_completion_by_all'])
    task.taskperformer_set.all().delete()
    group_1 = create_test_group(account=account, users=[user_1, user_2])
    performer_1 = TaskPerformer.objects.create(
        task_id=task.id,
        group_id=group_1.id,
        type=PerformerType.GROUP,
    )
    task_performers = [performer_1]
    current_date = timezone.now()
    timezone_now_mock = mocker.patch(
        target='src.processes.services.workflow_action.timezone.now',
        return_value=current_date,
    )
    service = WorkflowActionService(
        user=user_1,
        workflow=workflow,
    )

    # act
    service._complete_performers_for_user(
        task=task,
        task_performers=task_performers,
        user=user_2,
    )

    # assert
    performer_1.refresh_from_db()
    assert performer_1.is_completed is False
    assert not TaskPerformer.objects.filter(
        task_id=task.id,
        user_id=user_1.id,
        type=PerformerType.GROUP_USER,
    ).exists()
    group_user_2 = TaskPerformer.objects.get(
        task_id=task.id,
        user_id=user_2.id,
        type=PerformerType.GROUP_USER,
    )
    assert group_user_2.is_completed is True
    assert group_user_2.date_completed == current_date
    timezone_now_mock.assert_called_once_with()


def test_complete_performers_for_user__group_rcba_exists__ok(mocker):

    """Group with RCBA existing group_user"""

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    user_1 = create_test_admin(account=account)
    user_2 = create_test_not_admin(account=account)
    workflow = create_test_workflow(user=owner, tasks_count=1)
    task = workflow.tasks.get(number=1)
    task.require_completion_by_all = True
    task.save(update_fields=['require_completion_by_all'])
    task.taskperformer_set.all().delete()
    group_1 = create_test_group(account=account, users=[user_1, user_2])
    performer_1 = TaskPerformer.objects.create(
        task_id=task.id,
        group_id=group_1.id,
        type=PerformerType.GROUP,
    )
    completed_date = timezone.now() - timedelta(hours=1)
    group_user_1 = TaskPerformer.objects.create(
        task_id=task.id,
        user_id=user_1.id,
        type=PerformerType.GROUP_USER,
        is_completed=True,
        date_completed=completed_date,
    )
    task_performers = [performer_1]
    current_date = timezone.now()
    timezone_now_mock = mocker.patch(
        target='src.processes.services.workflow_action.timezone.now',
        return_value=current_date,
    )
    service = WorkflowActionService(
        user=user_1,
        workflow=workflow,
    )

    # act
    service._complete_performers_for_user(
        task=task,
        task_performers=task_performers,
    )

    # assert
    performer_1.refresh_from_db()
    group_user_1.refresh_from_db()
    assert performer_1.is_completed is False
    assert group_user_1.is_completed is True
    assert group_user_1.date_completed == completed_date
    assert TaskPerformer.objects.filter(
        task_id=task.id,
        user_id=user_1.id,
        type=PerformerType.GROUP_USER,
    ).count() == 1
    timezone_now_mock.assert_called_once_with()


def test_complete_performers_for_user__user_and_group_rcba__ok(mocker):

    """User and group with RCBA"""

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    user_1 = create_test_admin(account=account)
    user_2 = create_test_not_admin(account=account)
    workflow = create_test_workflow(user=owner, tasks_count=1)
    task = workflow.tasks.get(number=1)
    task.require_completion_by_all = True
    task.save(update_fields=['require_completion_by_all'])
    task.taskperformer_set.all().delete()
    group_1 = create_test_group(account=account, users=[user_1, user_2])
    performer_1 = TaskPerformer.objects.create(
        task_id=task.id,
        group_id=group_1.id,
        type=PerformerType.GROUP,
    )
    performer_2 = TaskPerformer.objects.create(
        task_id=task.id,
        user_id=user_1.id,
        type=PerformerType.USER,
    )
    task_performers = [performer_1, performer_2]
    current_date = timezone.now()
    timezone_now_mock = mocker.patch(
        target='src.processes.services.workflow_action.timezone.now',
        return_value=current_date,
    )
    service = WorkflowActionService(
        user=user_1,
        workflow=workflow,
    )

    # act
    service._complete_performers_for_user(
        task=task,
        task_performers=task_performers,
    )

    # assert
    performer_1.refresh_from_db()
    performer_2.refresh_from_db()
    assert performer_1.is_completed is False
    assert performer_2.is_completed is True
    assert performer_2.date_completed == current_date
    group_user_1 = TaskPerformer.objects.get(
        task_id=task.id,
        user_id=user_1.id,
        type=PerformerType.GROUP_USER,
    )
    assert group_user_1.is_completed is True
    assert group_user_1.date_completed == current_date
    timezone_now_mock.assert_called_once_with()


def test_complete_task_for_starter__rcba__ok(mocker):

    """Skip starter with RCBA"""

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner, tasks_count=1)
    workflow.workflow_starter = owner
    workflow.is_external = False
    workflow.save(update_fields=['workflow_starter', 'is_external'])
    task = workflow.tasks.get(number=1)
    task.skip_for_starter = True
    task.require_completion_by_all = True
    task.save(update_fields=['skip_for_starter', 'require_completion_by_all'])
    performer_1 = TaskPerformer.objects.get(
        task_id=task.id,
        user_id=owner.id,
    )
    task_performers = [performer_1]
    get_performers_for_user_mock = mocker.patch(
        target=(
            'src.processes.services.workflow_action.WorkflowActionService.'
            '_get_performers_for_user'
        ),
        return_value=task_performers,
    )
    service = WorkflowActionService(
        user=owner,
        workflow=workflow,
    )

    # act
    service._complete_task_for_starter(task=task)

    # assert
    get_performers_for_user_mock.assert_called_once_with(
        task=task,
        user=workflow.workflow_starter,
    )
    performer_1.refresh_from_db()
    assert performer_1.is_completed is True


def test_complete_task_for_starter__starter_not_performer__noop(mocker):

    """Starter is not a task performer — do not complete anyone"""

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    starter = create_test_admin(account=account)
    workflow = create_test_workflow(user=owner, tasks_count=1)
    workflow.workflow_starter = starter
    workflow.is_external = False
    workflow.save(update_fields=['workflow_starter', 'is_external'])
    task = workflow.tasks.get(number=1)
    task.skip_for_starter = True
    task.require_completion_by_all = True
    task.save(update_fields=['skip_for_starter', 'require_completion_by_all'])
    get_performers_for_user_mock = mocker.patch(
        target=(
            'src.processes.services.workflow_action.WorkflowActionService.'
            '_get_performers_for_user'
        ),
        return_value=None,
    )
    service = WorkflowActionService(
        user=owner,
        workflow=workflow,
    )

    # act
    service._complete_task_for_starter(task=task)

    # assert
    get_performers_for_user_mock.assert_called_once_with(
        task=task,
        user=workflow.workflow_starter,
    )
    assert task.taskperformer_set.get(user=owner).is_completed is False


def test_complete_task_for_starter__rcba_group__different_service_user__ok(
    mocker,
):

    """RCBA group progress is recorded for starter, not service user"""

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    starter = create_test_admin(account=account)
    other_user = create_test_not_admin(account=account)
    workflow = create_test_workflow(user=owner, tasks_count=1)
    workflow.workflow_starter = starter
    workflow.is_external = False
    workflow.save(update_fields=['workflow_starter', 'is_external'])
    task = workflow.tasks.get(number=1)
    task.skip_for_starter = True
    task.require_completion_by_all = True
    task.save(update_fields=['skip_for_starter', 'require_completion_by_all'])
    task.taskperformer_set.all().delete()
    group = create_test_group(account=account, users=[starter, other_user])
    TaskPerformer.objects.create(
        task_id=task.id,
        group_id=group.id,
        type=PerformerType.GROUP,
    )
    current_date = timezone.now()
    mocker.patch(
        target='src.processes.services.workflow_action.timezone.now',
        return_value=current_date,
    )
    service = WorkflowActionService(
        user=other_user,
        workflow=workflow,
    )

    # act
    service._complete_task_for_starter(task=task)

    # assert
    assert TaskPerformer.objects.filter(
        task_id=task.id,
        user_id=starter.id,
        type=PerformerType.GROUP_USER,
        is_completed=True,
        date_completed=current_date,
    ).exists()
    assert not TaskPerformer.objects.filter(
        task_id=task.id,
        user_id=other_user.id,
        type=PerformerType.GROUP_USER,
    ).exists()


def test_complete_task_for_starter__already_completed__ok(mocker):

    """Starter already completed"""

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner, tasks_count=1)
    workflow.workflow_starter = owner
    workflow.is_external = False
    workflow.save(update_fields=['workflow_starter', 'is_external'])
    task = workflow.tasks.get(number=1)
    task.skip_for_starter = True
    task.require_completion_by_all = True
    task.save(update_fields=['skip_for_starter', 'require_completion_by_all'])
    get_performers_for_user_mock = mocker.patch(
        target=(
            'src.processes.services.workflow_action.WorkflowActionService.'
            '_get_performers_for_user'
        ),
        side_effect=exceptions.UserAlreadyCompleteTask(),
    )
    service = WorkflowActionService(
        user=owner,
        workflow=workflow,
    )

    # act
    service._complete_task_for_starter(task=task)

    # assert
    get_performers_for_user_mock.assert_called_once_with(
        task=task,
        user=workflow.workflow_starter,
    )


def test_complete_task_for_starter__not_skip__noop(mocker):

    """Skip flag disabled"""

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner, tasks_count=1)
    workflow.workflow_starter = owner
    workflow.is_external = False
    workflow.save(update_fields=['workflow_starter', 'is_external'])
    task = workflow.tasks.get(number=1)
    task.skip_for_starter = False
    task.require_completion_by_all = True
    task.save(update_fields=['skip_for_starter', 'require_completion_by_all'])
    get_performers_for_user_mock = mocker.patch(
        target=(
            'src.processes.services.workflow_action.WorkflowActionService.'
            '_get_performers_for_user'
        ),
    )
    complete_performers_for_user_mock = mocker.patch(
        target=(
            'src.processes.services.workflow_action.WorkflowActionService.'
            '_complete_performers_for_user'
        ),
    )
    service = WorkflowActionService(
        user=owner,
        workflow=workflow,
    )

    # act
    service._complete_task_for_starter(task=task)

    # assert
    get_performers_for_user_mock.assert_not_called()
    complete_performers_for_user_mock.assert_not_called()


def test_complete_task_for_starter__not_rcba__noop(mocker):

    """RCBA disabled"""

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner, tasks_count=1)
    workflow.workflow_starter = owner
    workflow.is_external = False
    workflow.save(update_fields=['workflow_starter', 'is_external'])
    task = workflow.tasks.get(number=1)
    task.skip_for_starter = True
    task.require_completion_by_all = False
    task.save(update_fields=['skip_for_starter', 'require_completion_by_all'])
    get_performers_for_user_mock = mocker.patch(
        target=(
            'src.processes.services.workflow_action.WorkflowActionService.'
            '_get_performers_for_user'
        ),
    )
    complete_performers_for_user_mock = mocker.patch(
        target=(
            'src.processes.services.workflow_action.WorkflowActionService.'
            '_complete_performers_for_user'
        ),
    )
    service = WorkflowActionService(
        user=owner,
        workflow=workflow,
    )

    # act
    service._complete_task_for_starter(task=task)

    # assert
    get_performers_for_user_mock.assert_not_called()
    complete_performers_for_user_mock.assert_not_called()


def test_complete_task_for_starter__external__noop(mocker):

    """External workflow"""

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner, tasks_count=1)
    workflow.workflow_starter = owner
    workflow.is_external = True
    workflow.save(update_fields=['workflow_starter', 'is_external'])
    task = workflow.tasks.get(number=1)
    task.skip_for_starter = True
    task.require_completion_by_all = True
    task.save(update_fields=['skip_for_starter', 'require_completion_by_all'])
    get_performers_for_user_mock = mocker.patch(
        target=(
            'src.processes.services.workflow_action.WorkflowActionService.'
            '_get_performers_for_user'
        ),
    )
    complete_performers_for_user_mock = mocker.patch(
        target=(
            'src.processes.services.workflow_action.WorkflowActionService.'
            '_complete_performers_for_user'
        ),
    )
    service = WorkflowActionService(
        user=owner,
        workflow=workflow,
    )

    # act
    service._complete_task_for_starter(task=task)

    # assert
    get_performers_for_user_mock.assert_not_called()
    complete_performers_for_user_mock.assert_not_called()


def test_is_task_skipped_for_starter__starter_not_performer__false():

    # arrange
    account = create_test_account()
    starter = create_test_owner(account=account)
    user = create_test_admin(account=account)
    workflow = create_test_workflow(
        user=starter,
        tasks_count=1,
    )
    task = workflow.tasks.get(number=1)
    service = WorkflowActionService(
        user=starter,
        workflow=workflow,
    )

    # act
    result = service._is_task_skipped_for_starter(
        task=task,
        performers_user_ids={user.id},
    )

    # assert
    assert result is False


def test_is_task_skipped_for_starter__not_rcba__true():

    # arrange
    account = create_test_account()
    starter = create_test_owner(account=account)
    user = create_test_admin(account=account)
    workflow = create_test_workflow(
        user=starter,
        tasks_count=1,
    )
    task = workflow.tasks.get(number=1)
    service = WorkflowActionService(
        user=starter,
        workflow=workflow,
    )

    # act
    result = service._is_task_skipped_for_starter(
        task=task,
        performers_user_ids={starter.id, user.id},
    )

    # assert
    assert result is True


def test_is_task_skipped_for_starter__rcba_only_starter__true():

    # arrange
    account = create_test_account()
    starter = create_test_owner(account=account)
    workflow = create_test_workflow(
        user=starter,
        tasks_count=1,
    )
    task = workflow.tasks.get(number=1)
    task.require_completion_by_all = True
    task.save(update_fields=['require_completion_by_all'])
    service = WorkflowActionService(
        user=starter,
        workflow=workflow,
    )

    # act
    result = service._is_task_skipped_for_starter(
        task=task,
        performers_user_ids={starter.id},
    )

    # assert
    assert result is True


def test_is_task_skipped_for_starter__rcba_other_performers__false():

    # arrange
    account = create_test_account()
    starter = create_test_owner(account=account)
    user = create_test_admin(account=account)
    workflow = create_test_workflow(
        user=starter,
        tasks_count=1,
    )
    task = workflow.tasks.get(number=1)
    task.require_completion_by_all = True
    task.save(update_fields=['require_completion_by_all'])
    service = WorkflowActionService(
        user=starter,
        workflow=workflow,
    )

    # act
    result = service._is_task_skipped_for_starter(
        task=task,
        performers_user_ids={starter.id, user.id},
    )

    # assert
    assert result is False


def test_is_task_skipped_for_starter__no_starter__false():

    """Workflow starter is deleted"""

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(
        user=owner,
        tasks_count=1,
    )
    workflow.workflow_starter = None
    workflow.save(update_fields=['workflow_starter'])
    task = workflow.tasks.get(number=1)
    service = WorkflowActionService(
        user=owner,
        workflow=workflow,
    )

    # act
    result = service._is_task_skipped_for_starter(
        task=task,
        performers_user_ids={owner.id},
    )

    # assert
    assert result is False


def test_skip_delegated_task_for_starter__not_rcba__skip(mocker):

    """Starter got the task through a substitute group"""

    # arrange
    account = create_test_account()
    starter = create_test_owner(account=account)
    vacation_user = create_test_admin(account=account)
    workflow = create_test_workflow(
        user=starter,
        tasks_count=1,
    )
    task = workflow.tasks.get(number=1)
    task.skip_for_starter = True
    task.save(update_fields=['skip_for_starter'])
    task.taskperformer_set.all().delete()
    TaskPerformer.objects.create(
        task_id=task.id,
        user_id=vacation_user.id,
    )
    substitute_group = create_test_group(
        account=account,
        users=[starter],
    )
    TaskPerformer.objects.create(
        task_id=task.id,
        group_id=substitute_group.id,
        type=PerformerType.GROUP,
    )
    end_delay_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._end_delay_task',
    )
    send_task_deleted_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._send_task_deleted',
    )
    skip_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.skip_task',
    )
    check_delay_workflow_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.check_delay_workflow',
    )
    complete_task_for_starter_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._complete_task_for_starter',
    )
    complete_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.complete_task',
    )
    service = WorkflowActionService(
        user=starter,
        workflow=workflow,
    )

    # act
    result = service.skip_delegated_task_for_starter(task=task)

    # assert
    assert result is True
    end_delay_task_mock.assert_called_once_with(task)
    send_task_deleted_mock.assert_called_once_with(task=task)
    skip_task_mock.assert_called_once_with(
        task=task,
        is_returned=False,
        task_prepared=True,
    )
    check_delay_workflow_mock.assert_called_once_with()
    complete_task_for_starter_mock.assert_not_called()
    complete_task_mock.assert_not_called()


def test_skip_delegated_task_for_starter__rcba_only_starter__skip(mocker):

    """With RCBA the task is skipped if the starter is the only
    performer, same as in the "start_task" method"""

    # arrange
    account = create_test_account()
    starter = create_test_owner(account=account)
    workflow = create_test_workflow(
        user=starter,
        tasks_count=1,
    )
    task = workflow.tasks.get(number=1)
    task.skip_for_starter = True
    task.require_completion_by_all = True
    task.save(update_fields=['skip_for_starter', 'require_completion_by_all'])
    task.taskperformer_set.all().delete()
    substitute_group = create_test_group(
        account=account,
        users=[starter],
    )
    TaskPerformer.objects.create(
        task_id=task.id,
        group_id=substitute_group.id,
        type=PerformerType.GROUP,
    )
    end_delay_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._end_delay_task',
    )
    send_task_deleted_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._send_task_deleted',
    )
    skip_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.skip_task',
    )
    check_delay_workflow_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.check_delay_workflow',
    )
    complete_task_for_starter_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._complete_task_for_starter',
    )
    complete_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.complete_task',
    )
    service = WorkflowActionService(
        user=starter,
        workflow=workflow,
    )

    # act
    result = service.skip_delegated_task_for_starter(task=task)

    # assert
    assert result is True
    end_delay_task_mock.assert_called_once_with(task)
    send_task_deleted_mock.assert_called_once_with(task=task)
    skip_task_mock.assert_called_once_with(
        task=task,
        is_returned=False,
        task_prepared=True,
    )
    check_delay_workflow_mock.assert_called_once_with()
    complete_task_for_starter_mock.assert_not_called()
    complete_task_mock.assert_not_called()


def test_skip_delegated_task_for_starter__rcba_other_perfs__complete_starter(
    mocker,
):

    """With RCBA and other performers only the starter part
    is completed, same as in the "start_task" method"""

    # arrange
    account = create_test_account()
    starter = create_test_owner(account=account)
    vacation_user = create_test_admin(account=account)
    workflow = create_test_workflow(
        user=starter,
        tasks_count=1,
    )
    task = workflow.tasks.get(number=1)
    task.skip_for_starter = True
    task.require_completion_by_all = True
    task.save(update_fields=['skip_for_starter', 'require_completion_by_all'])
    task.taskperformer_set.all().delete()
    TaskPerformer.objects.create(
        task_id=task.id,
        user_id=vacation_user.id,
    )
    substitute_group = create_test_group(
        account=account,
        users=[starter],
    )
    TaskPerformer.objects.create(
        task_id=task.id,
        group_id=substitute_group.id,
        type=PerformerType.GROUP,
    )
    send_task_deleted_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._send_task_deleted',
    )
    skip_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.skip_task',
    )
    check_delay_workflow_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.check_delay_workflow',
    )
    complete_task_for_starter_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._complete_task_for_starter',
    )
    complete_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.complete_task',
    )
    service = WorkflowActionService(
        user=starter,
        workflow=workflow,
    )

    # act
    result = service.skip_delegated_task_for_starter(task=task)

    # assert
    assert result is False
    complete_task_for_starter_mock.assert_called_once_with(task=task)
    complete_task_mock.assert_not_called()
    send_task_deleted_mock.assert_not_called()
    skip_task_mock.assert_not_called()
    check_delay_workflow_mock.assert_not_called()


def test_skip_delegated_task_for_starter__rcba_last_starter__complete_task(
    mocker,
):

    """With RCBA the task is completed if the others
    have already completed it"""

    # arrange
    account = create_test_account()
    starter = create_test_owner(account=account)
    vacation_user = create_test_admin(account=account)
    workflow = create_test_workflow(
        user=starter,
        tasks_count=1,
    )
    task = workflow.tasks.get(number=1)
    task.skip_for_starter = True
    task.require_completion_by_all = True
    task.save(update_fields=['skip_for_starter', 'require_completion_by_all'])
    task.taskperformer_set.all().delete()
    TaskPerformer.objects.create(
        task_id=task.id,
        user_id=vacation_user.id,
        is_completed=True,
    )
    substitute_group = create_test_group(
        account=account,
        users=[starter],
    )
    TaskPerformer.objects.create(
        task_id=task.id,
        group_id=substitute_group.id,
        type=PerformerType.GROUP,
    )
    send_task_deleted_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._send_task_deleted',
    )
    skip_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.skip_task',
    )
    check_delay_workflow_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.check_delay_workflow',
    )
    complete_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.complete_task',
    )
    service = WorkflowActionService(
        user=starter,
        workflow=workflow,
    )

    # act
    result = service.skip_delegated_task_for_starter(task=task)

    # assert
    assert result is False
    assert TaskPerformer.objects.filter(
        task_id=task.id,
        user_id=starter.id,
        type=PerformerType.GROUP_USER,
        is_completed=True,
    ).exists()
    complete_task_mock.assert_called_once_with(task=task)
    send_task_deleted_mock.assert_not_called()
    skip_task_mock.assert_not_called()
    check_delay_workflow_mock.assert_called_once_with()


def test_skip_delegated_task_for_starter__rcba_delayed__not_complete_task(
    mocker,
):

    """Delayed task is not completed, it waits for the resume"""

    # arrange
    account = create_test_account()
    starter = create_test_owner(account=account)
    vacation_user = create_test_admin(account=account)
    workflow = create_test_workflow(
        user=starter,
        tasks_count=1,
    )
    task = workflow.tasks.get(number=1)
    task.skip_for_starter = True
    task.require_completion_by_all = True
    task.status = TaskStatus.DELAYED
    task.save(
        update_fields=[
            'skip_for_starter',
            'require_completion_by_all',
            'status',
        ],
    )
    task.taskperformer_set.all().delete()
    TaskPerformer.objects.create(
        task_id=task.id,
        user_id=vacation_user.id,
        is_completed=True,
    )
    substitute_group = create_test_group(
        account=account,
        users=[starter],
    )
    TaskPerformer.objects.create(
        task_id=task.id,
        group_id=substitute_group.id,
        type=PerformerType.GROUP,
    )
    send_task_deleted_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._send_task_deleted',
    )
    skip_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.skip_task',
    )
    check_delay_workflow_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.check_delay_workflow',
    )
    complete_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.complete_task',
    )
    service = WorkflowActionService(
        user=starter,
        workflow=workflow,
    )

    # act
    result = service.skip_delegated_task_for_starter(task=task)

    # assert
    assert result is False
    assert TaskPerformer.objects.filter(
        task_id=task.id,
        user_id=starter.id,
        type=PerformerType.GROUP_USER,
        is_completed=True,
    ).exists()
    complete_task_mock.assert_not_called()
    send_task_deleted_mock.assert_not_called()
    skip_task_mock.assert_not_called()
    check_delay_workflow_mock.assert_not_called()


def test_skip_delegated_task_for_starter__delayed__end_delay_and_skip(
    mocker,
):

    """Skip happens before the delay, as in the "start_task" method,
    so the active delay is ended"""

    # arrange
    account = create_test_account()
    starter = create_test_owner(account=account)
    vacation_user = create_test_admin(account=account)
    workflow = create_test_workflow(
        user=starter,
        tasks_count=1,
    )
    task = workflow.tasks.get(number=1)
    task.skip_for_starter = True
    task.status = TaskStatus.DELAYED
    task.save(update_fields=['skip_for_starter', 'status'])
    task.taskperformer_set.all().delete()
    TaskPerformer.objects.create(
        task_id=task.id,
        user_id=vacation_user.id,
    )
    substitute_group = create_test_group(
        account=account,
        users=[starter],
    )
    TaskPerformer.objects.create(
        task_id=task.id,
        group_id=substitute_group.id,
        type=PerformerType.GROUP,
    )
    end_delay_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._end_delay_task',
    )
    send_task_deleted_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._send_task_deleted',
    )
    skip_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.skip_task',
    )
    check_delay_workflow_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.check_delay_workflow',
    )
    service = WorkflowActionService(
        user=starter,
        workflow=workflow,
    )

    # act
    result = service.skip_delegated_task_for_starter(task=task)

    # assert
    assert result is True
    end_delay_task_mock.assert_called_once_with(task)
    send_task_deleted_mock.assert_called_once_with(task=task)
    skip_task_mock.assert_called_once_with(
        task=task,
        is_returned=False,
        task_prepared=True,
    )
    check_delay_workflow_mock.assert_called_once_with()


def test_skip_delegated_task_for_starter__next_task_delayed__workflow_delayed(
    mocker,
):

    """The next task starts with a delay after the skip,
    no active tasks left: the workflow becomes delayed"""

    # arrange
    account = create_test_account()
    starter = create_test_owner(account=account)
    vacation_user = create_test_admin(account=account)
    workflow = create_test_workflow(
        user=starter,
        tasks_count=2,
        with_delay=True,
    )
    task_1 = workflow.tasks.get(number=1)
    task_1.skip_for_starter = True
    task_1.save(update_fields=['skip_for_starter'])
    task_1.taskperformer_set.all().delete()
    TaskPerformer.objects.create(
        task_id=task_1.id,
        user_id=vacation_user.id,
    )
    substitute_group = create_test_group(
        account=account,
        users=[starter],
    )
    TaskPerformer.objects.create(
        task_id=task_1.id,
        group_id=substitute_group.id,
        type=PerformerType.GROUP,
    )
    task_1_data = task_1.get_data_for_list()
    task_2 = workflow.tasks.get(number=2)
    after_create_actions_mock = mocker.patch(
        'src.processes.services.events.'
        'WorkflowEventService._after_create_actions',
    )
    send_task_deleted_notification_mock = mocker.patch(
        'src.notifications.tasks.send_task_deleted_notification.delay',
    )
    service = WorkflowActionService(
        user=starter,
        workflow=workflow,
    )

    # act
    result = service.skip_delegated_task_for_starter(task=task_1)

    # assert
    assert result is True
    task_1.refresh_from_db()
    task_2.refresh_from_db()
    workflow.refresh_from_db()
    assert task_1.status == TaskStatus.SKIPPED
    assert task_2.status == TaskStatus.DELAYED
    assert workflow.status == WorkflowStatus.DELAYED
    skip_event = WorkflowEvent.objects.get(
        task=task_1,
        type=WorkflowEventType.TASK_SKIP,
    )
    delay_event = WorkflowEvent.objects.get(
        task=task_2,
        type=WorkflowEventType.TASK_DELAY,
    )
    assert after_create_actions_mock.call_count == 2
    after_create_actions_mock.assert_has_calls(
        [
            mocker.call(skip_event),
            mocker.call(delay_event),
        ],
    )
    send_task_deleted_notification_mock.assert_called_once_with(
        task_id=task_1.id,
        recipients=[
            (starter.id, starter.email),
            (vacation_user.id, vacation_user.email),
        ],
        account_id=account.id,
        task_data=task_1_data,
    )


def test_skip_delegated_task_for_starter__starter_not_performer__false(
    mocker,
):

    """ Starter is not a performer: return False """

    # arrange
    account = create_test_account()
    starter = create_test_owner(account=account)
    vacation_user = create_test_admin(account=account)
    substitute = create_test_not_admin(account=account)
    workflow = create_test_workflow(
        user=starter,
        tasks_count=1,
    )
    task = workflow.tasks.get(number=1)
    task.skip_for_starter = True
    task.save(update_fields=['skip_for_starter'])
    task.taskperformer_set.all().delete()
    TaskPerformer.objects.create(
        task_id=task.id,
        user_id=vacation_user.id,
    )
    substitute_group = create_test_group(
        account=account,
        users=[substitute],
    )
    TaskPerformer.objects.create(
        task_id=task.id,
        group_id=substitute_group.id,
        type=PerformerType.GROUP,
    )
    send_task_deleted_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._send_task_deleted',
    )
    skip_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.skip_task',
    )
    check_delay_workflow_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.check_delay_workflow',
    )
    complete_task_for_starter_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._complete_task_for_starter',
    )
    service = WorkflowActionService(
        user=starter,
        workflow=workflow,
    )

    # act
    result = service.skip_delegated_task_for_starter(task=task)

    # assert
    assert result is False
    send_task_deleted_mock.assert_not_called()
    skip_task_mock.assert_not_called()
    check_delay_workflow_mock.assert_not_called()
    complete_task_for_starter_mock.assert_not_called()


def test_skip_delegated_task_for_starter__no_starter__false(mocker):

    """Workflow starter is deleted"""

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(
        user=owner,
        tasks_count=1,
    )
    workflow.workflow_starter = None
    workflow.save(update_fields=['workflow_starter'])
    task = workflow.tasks.get(number=1)
    task.skip_for_starter = True
    task.save(update_fields=['skip_for_starter'])
    send_task_deleted_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._send_task_deleted',
    )
    skip_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.skip_task',
    )
    check_delay_workflow_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.check_delay_workflow',
    )
    complete_task_for_starter_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._complete_task_for_starter',
    )
    service = WorkflowActionService(
        user=owner,
        workflow=workflow,
    )

    # act
    result = service.skip_delegated_task_for_starter(task=task)

    # assert
    assert result is False
    send_task_deleted_mock.assert_not_called()
    skip_task_mock.assert_not_called()
    check_delay_workflow_mock.assert_not_called()
    complete_task_for_starter_mock.assert_not_called()


def test_skip_delegated_task_for_starter__not_skip_flag__false(mocker):

    """ Task is not skipped for starter: return False """

    # arrange
    account = create_test_account()
    starter = create_test_owner(account=account)
    workflow = create_test_workflow(
        user=starter,
        tasks_count=1,
    )
    task = workflow.tasks.get(number=1)
    get_all_performers_users_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._get_all_performers_users',
    )
    send_task_deleted_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._send_task_deleted',
    )
    skip_task_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.skip_task',
    )
    check_delay_workflow_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '.check_delay_workflow',
    )
    complete_task_for_starter_mock = mocker.patch(
        'src.processes.services.workflow_action.WorkflowActionService'
        '._complete_task_for_starter',
    )
    service = WorkflowActionService(
        user=starter,
        workflow=workflow,
    )

    # act
    result = service.skip_delegated_task_for_starter(task=task)

    # assert
    assert result is False
    get_all_performers_users_mock.assert_not_called()
    send_task_deleted_mock.assert_not_called()
    skip_task_mock.assert_not_called()
    check_delay_workflow_mock.assert_not_called()
    complete_task_for_starter_mock.assert_not_called()


def test__get_incompleted_performers_users__no_performers__empty():

    """No performers"""

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner, tasks_count=1)
    task = workflow.tasks.get(number=1)
    task.taskperformer_set.all().delete()

    # act
    result = WorkflowActionService._get_incompleted_performers_users(
        task=task,
    )

    # assert
    assert result == []


def test__get_incompleted_performers_users__incomplete_user__ok():

    """Incomplete user performer"""

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    user_1 = create_test_admin(account=account)
    workflow = create_test_workflow(user=owner, tasks_count=1)
    task = workflow.tasks.get(number=1)
    task.taskperformer_set.all().delete()
    TaskPerformer.objects.create(
        task_id=task.id,
        user_id=user_1.id,
        type=PerformerType.USER,
    )

    # act
    result = WorkflowActionService._get_incompleted_performers_users(
        task=task,
    )

    # assert
    assert len(result) == 1
    assert result[0]['id'] == user_1.id
    assert result[0]['email'] == user_1.email
    assert result[0]['type'] == UserType.USER
    assert result[0]['is_new_tasks_subscriber'] == (
        user_1.is_new_tasks_subscriber
    )
    assert result[0]['is_complete_tasks_subscriber'] == (
        user_1.is_complete_tasks_subscriber
    )


def test__get_incompleted_performers_users__completed_user__empty():

    """Completed user performer excluded"""

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    user_1 = create_test_admin(account=account)
    workflow = create_test_workflow(user=owner, tasks_count=1)
    task = workflow.tasks.get(number=1)
    task.taskperformer_set.all().delete()
    TaskPerformer.objects.create(
        task_id=task.id,
        user_id=user_1.id,
        type=PerformerType.USER,
        is_completed=True,
        date_completed=timezone.now(),
    )

    # act
    result = WorkflowActionService._get_incompleted_performers_users(
        task=task,
    )

    # assert
    assert result == []


def test__get_incompleted_performers_users__mix_completed__incomplete_only():

    """Incomplete and completed mix"""

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    user_1 = create_test_admin(account=account)
    user_2 = create_test_not_admin(account=account)
    workflow = create_test_workflow(user=owner, tasks_count=1)
    task = workflow.tasks.get(number=1)
    task.taskperformer_set.all().delete()
    TaskPerformer.objects.create(
        task_id=task.id,
        user_id=user_1.id,
        type=PerformerType.USER,
        is_completed=True,
        date_completed=timezone.now(),
    )
    TaskPerformer.objects.create(
        task_id=task.id,
        user_id=user_2.id,
        type=PerformerType.USER,
    )

    # act
    result = WorkflowActionService._get_incompleted_performers_users(
        task=task,
    )

    # assert
    assert len(result) == 1
    assert result[0]['id'] == user_2.id
    assert result[0]['email'] == user_2.email
    assert result[0]['type'] == UserType.USER


def test__get_incompleted_performers_users__incomplete_group__ok():

    """Incomplete group member"""

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    user_1 = create_test_admin(account=account)
    workflow = create_test_workflow(user=owner, tasks_count=1)
    task = workflow.tasks.get(number=1)
    task.taskperformer_set.all().delete()
    group_1 = create_test_group(account=account, users=[user_1])
    TaskPerformer.objects.create(
        task_id=task.id,
        group_id=group_1.id,
        type=PerformerType.GROUP,
    )

    # act
    result = WorkflowActionService._get_incompleted_performers_users(
        task=task,
    )

    # assert
    assert len(result) == 1
    assert result[0]['id'] == user_1.id
    assert result[0]['email'] == user_1.email
    assert result[0]['type'] == UserType.USER


def test__get_incompleted_performers_users__completed_group__empty():

    """Completed group member excluded"""

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    user_1 = create_test_admin(account=account)
    workflow = create_test_workflow(user=owner, tasks_count=1)
    task = workflow.tasks.get(number=1)
    task.taskperformer_set.all().delete()
    group_1 = create_test_group(account=account, users=[user_1])
    TaskPerformer.objects.create(
        task_id=task.id,
        group_id=group_1.id,
        type=PerformerType.GROUP,
    )
    TaskPerformer.objects.create(
        task_id=task.id,
        user_id=user_1.id,
        type=PerformerType.GROUP_USER,
        is_completed=True,
        date_completed=timezone.now(),
    )

    # act
    result = WorkflowActionService._get_incompleted_performers_users(
        task=task,
    )

    # assert
    assert result == []


def test__get_incompleted_performers_users__user_and_guest__all():

    """User and guest without user_type filter"""

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    user = create_test_admin(account=account)
    guest = create_test_guest(account=account)
    workflow = create_test_workflow(user=owner, tasks_count=1)
    task = workflow.tasks.get(number=1)
    task.taskperformer_set.all().delete()
    TaskPerformer.objects.create(
        task_id=task.id,
        user_id=user.id,
        type=PerformerType.USER,
    )
    TaskPerformer.objects.create(
        task_id=task.id,
        user_id=guest.id,
        type=PerformerType.USER,
    )

    # act
    result = WorkflowActionService._get_incompleted_performers_users(
        task=task,
    )

    # assert
    assert len(result) == 2

    user_data = result[0]
    assert user_data['id'] == user.id
    assert user_data['email'] == user.email
    assert user_data['is_new_tasks_subscriber'] is True
    assert user_data['is_complete_tasks_subscriber'] is True
    assert user_data['type'] == UserType.USER

    guest_data = result[1]
    assert guest_data['id'] == guest.id
    assert guest_data['email'] == guest.email
    assert guest_data['is_new_tasks_subscriber'] is True
    assert guest_data['is_complete_tasks_subscriber'] is True
    assert guest_data['type'] == UserType.GUEST


def test__get_incompleted_performers_users__filter_user_type__users_only():

    """Filter by user_type USER"""

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    user = create_test_admin(account=account)
    guest = create_test_guest(account=account)
    workflow = create_test_workflow(user=owner, tasks_count=1)
    task = workflow.tasks.get(number=1)
    task.taskperformer_set.all().delete()
    TaskPerformer.objects.create(
        task_id=task.id,
        user_id=user.id,
        type=PerformerType.USER,
    )
    TaskPerformer.objects.create(
        task_id=task.id,
        user_id=guest.id,
        type=PerformerType.USER,
    )

    # act
    result = WorkflowActionService._get_incompleted_performers_users(
        task=task,
        user_type=UserType.USER,
    )

    # assert
    assert len(result) == 1
    assert result[0]['id'] == user.id
    assert result[0]['email'] == user.email
    assert result[0]['type'] == UserType.USER


def test__get_incompleted_performers_users__filter_guest_type__guests_only():

    """Filter by user_type GUEST"""

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    user = create_test_admin(account=account)
    guest = create_test_guest(account=account)
    workflow = create_test_workflow(user=owner, tasks_count=1)
    task = workflow.tasks.get(number=1)
    task.taskperformer_set.all().delete()
    TaskPerformer.objects.create(
        task_id=task.id,
        user_id=user.id,
        type=PerformerType.USER,
    )
    TaskPerformer.objects.create(
        task_id=task.id,
        user_id=guest.id,
        type=PerformerType.USER,
    )

    # act
    result = WorkflowActionService._get_incompleted_performers_users(
        task=task,
        user_type=UserType.GUEST,
    )

    # assert
    assert len(result) == 1
    assert result[0]['id'] == guest.id
    assert result[0]['email'] == guest.email
    assert result[0]['type'] == UserType.GUEST


def test__get_all_performers_users__no_performers__empty():

    """No performers"""

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner, tasks_count=1)
    task = workflow.tasks.get(number=1)
    task.taskperformer_set.all().delete()

    # act
    result = WorkflowActionService._get_all_performers_users(task=task)

    # assert
    assert result == []


def test__get_all_performers_users__user_incl_completed__ok():

    """User performers including completed"""

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    user_1 = create_test_admin(account=account)
    user_2 = create_test_not_admin(account=account)
    workflow = create_test_workflow(user=owner, tasks_count=1)
    task = workflow.tasks.get(number=1)
    task.taskperformer_set.all().delete()
    TaskPerformer.objects.create(
        task_id=task.id,
        user_id=user_1.id,
        type=PerformerType.USER,
        is_completed=True,
        date_completed=timezone.now(),
    )
    TaskPerformer.objects.create(
        task_id=task.id,
        user_id=user_2.id,
        type=PerformerType.USER,
    )

    # act
    result = WorkflowActionService._get_all_performers_users(task=task)

    # assert
    assert len(result) == 2
    assert result[0]['id'] in (user_1.id, user_2.id)
    assert result[1]['id'] in (user_1.id, user_2.id)
    assert result[0]['id'] != result[1]['id']


def test__get_all_performers_users__group_member__ok():

    """Group member performers"""

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    user_1 = create_test_admin(account=account)
    workflow = create_test_workflow(user=owner, tasks_count=1)
    task = workflow.tasks.get(number=1)
    task.taskperformer_set.all().delete()
    group_1 = create_test_group(account=account, users=[user_1])
    TaskPerformer.objects.create(
        task_id=task.id,
        group_id=group_1.id,
        type=PerformerType.GROUP,
    )

    # act
    result = WorkflowActionService._get_all_performers_users(task=task)

    # assert
    assert len(result) == 1
    assert result[0]['id'] == user_1.id
    assert result[0]['email'] == user_1.email
    assert result[0]['type'] == UserType.USER


def test__get_all_performers_users__user_and_group_mix__ok():

    """User and group mix"""

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    user_1 = create_test_admin(account=account)
    user_2 = create_test_not_admin(account=account)
    workflow = create_test_workflow(user=owner, tasks_count=1)
    task = workflow.tasks.get(number=1)
    task.taskperformer_set.all().delete()
    TaskPerformer.objects.create(
        task_id=task.id,
        user_id=user_1.id,
        type=PerformerType.USER,
    )
    group_1 = create_test_group(account=account, users=[user_2])
    TaskPerformer.objects.create(
        task_id=task.id,
        group_id=group_1.id,
        type=PerformerType.GROUP,
    )

    # act
    result = WorkflowActionService._get_all_performers_users(task=task)

    # assert
    assert len(result) == 2
    assert result[0]['id'] == user_1.id
    assert result[1]['id'] == user_2.id


def test__get_incompleted_recipients__ok(mocker):

    """Map performers to recipients"""

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    user_1 = create_test_admin(account=account)
    guest_1 = create_test_guest(account=account)
    workflow = create_test_workflow(user=owner, tasks_count=1)
    task = workflow.tasks.get(number=1)
    service = WorkflowActionService(user=owner, workflow=workflow)
    performers_users = [
        {
            'id': user_1.id,
            'email': user_1.email,
            'type': UserType.USER,
            'is_new_tasks_subscriber': True,
            'is_complete_tasks_subscriber': True,
        },
        {
            'id': guest_1.id,
            'email': guest_1.email,
            'type': UserType.GUEST,
            'is_new_tasks_subscriber': False,
            'is_complete_tasks_subscriber': False,
        },
    ]
    get_incompleted_performers_users_mock = mocker.patch(
        target=(
            'src.processes.services.workflow_action.WorkflowActionService.'
            '_get_incompleted_performers_users'
        ),
        return_value=performers_users,
    )

    # act
    result = service._get_incompleted_recipients(task=task)

    # assert
    assert result == [
        (user_1.id, user_1.email),
        (guest_1.id, guest_1.email),
    ]
    get_incompleted_performers_users_mock.assert_called_once_with(
        task=task,
        user_type=None,
    )


def test__get_incompleted_recipients__filter_user_type__users_only(mocker):

    """Pass user_type to performers query"""

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    user = create_test_admin(account=account)
    workflow = create_test_workflow(user=owner, tasks_count=1)
    task = workflow.tasks.get(number=1)
    service = WorkflowActionService(user=owner, workflow=workflow)
    performers_users = [
        {
            'id': user.id,
            'email': user.email,
            'type': UserType.USER,
        },
    ]
    get_incompleted_performers_users_mock = mocker.patch(
        target=(
            'src.processes.services.workflow_action.WorkflowActionService.'
            '_get_incompleted_performers_users'
        ),
        return_value=performers_users,
    )
    user_type = UserType.USER

    # act
    result = service._get_incompleted_recipients(
        task=task,
        user_type=user_type,
    )

    # assert
    assert result == [(user.id, user.email)]
    get_incompleted_performers_users_mock.assert_called_once_with(
        task=task,
        user_type=user_type,
    )


def test__get_incompleted_recipients__empty_performers__empty(mocker):

    """Empty performers"""

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner, tasks_count=1)
    task = workflow.tasks.get(number=1)
    service = WorkflowActionService(user=owner, workflow=workflow)
    get_incompleted_performers_users_mock = mocker.patch(
        target=(
            'src.processes.services.workflow_action.WorkflowActionService.'
            '_get_incompleted_performers_users'
        ),
        return_value=[],
    )

    # act
    result = service._get_incompleted_recipients(task=task)

    # assert
    assert result == []
    get_incompleted_performers_users_mock.assert_called_once_with(
        task=task,
        user_type=None,
    )


@pytest.mark.parametrize(
    'performer_type, is_completed',
    (
        (PerformerType.USER, False),
        (PerformerType.USER, True),
        (PerformerType.GROUP, False),
        (PerformerType.GROUP, True),
    ),
)
def test_complete_performers_for_user__default__assigned__share_completed(
    performer_type: str,
    is_completed: bool,
):

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    performer = create_test_admin(account=account)
    workflow = create_test_workflow(
        user=owner,
        tasks_count=1,
    )
    task = workflow.tasks.get(number=1)
    task.require_completion_by_all = True
    task.save(update_fields=['require_completion_by_all'])
    if performer_type == PerformerType.USER:
        task_performer = TaskPerformer.objects.create(
            task=task,
            user=performer,
            type=performer_type,
            is_completed=is_completed,
        )
    else:
        group = create_test_group(
            account=account,
            users=[performer, owner],
        )
        task_performer = TaskPerformer.objects.create(
            task=task,
            group=group,
            type=performer_type,
        )
        if is_completed:
            TaskPerformer.objects.create(
                task=task,
                user=performer,
                type=PerformerType.GROUP_USER,
                is_completed=True,
            )
    service = WorkflowActionService(
        user=owner,
        workflow=workflow,
    )

    # act
    service._complete_performers_for_user(
        task=task,
        user=performer,
    )

    # assert
    task_performer.refresh_from_db()
    if performer_type == PerformerType.USER:
        assert task_performer.is_completed is True
    else:
        assert task_performer.is_completed is False
        assert TaskPerformer.objects.get(
            task=task,
            user=performer,
            type=PerformerType.GROUP_USER,
        ).is_completed is True
    assert TaskPerformer.objects.get(
        task=task,
        user=owner,
        type=PerformerType.USER,
    ).is_completed is False


def test_complete_performers_for_user__default__not_assigned__no_changes():

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    other_user = create_test_admin(account=account)
    workflow = create_test_workflow(
        user=owner,
        tasks_count=1,
    )
    task = workflow.tasks.get(number=1)
    service = WorkflowActionService(
        user=owner,
        workflow=workflow,
    )

    # act
    service._complete_performers_for_user(
        task=task,
        user=other_user,
    )

    # assert
    assert task.taskperformer_set.count() == 1
    assert task.taskperformer_set.get().is_completed is False


def test_complete_performers_for_user__save_error__propagated(
    mocker: MockerFixture,
):

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner, tasks_count=1)
    task = workflow.tasks.get(number=1)
    performer = task.taskperformer_set.get(user=owner)
    save_mock = mocker.patch.object(
        performer,
        'save',
        side_effect=exceptions.UserAlreadyCompleteTask,
    )
    service = WorkflowActionService(user=owner, workflow=workflow)

    # act
    with pytest.raises(exceptions.UserAlreadyCompleteTask):
        service._complete_performers_for_user(
            task=task,
            task_performers=[performer],
        )

    # assert
    save_mock.assert_called_once_with(
        update_fields=('date_completed', 'is_completed'),
    )


@pytest.mark.parametrize(
    'absence_status, directly_status, is_deleted, starter_is_member',
    (
        (AbsenceStatus.ACTIVE, DirectlyStatus.CREATED, False, True),
        (AbsenceStatus.VACATION, DirectlyStatus.DELETED, False, True),
        (AbsenceStatus.VACATION, DirectlyStatus.CREATED, True, True),
        (AbsenceStatus.VACATION, DirectlyStatus.CREATED, False, False),
    ),
)
def test_complete_task_for_starter__inactive_delegate__only_starter_waived(
    absence_status: AbsenceStatus.LITERALS,
    directly_status: int,
    is_deleted: bool,
    starter_is_member: bool,
):

    # arrange
    account = create_test_account()
    starter = create_test_owner(account=account)
    vacation_user = create_test_admin(account=account)
    workflow = create_test_workflow(
        user=starter,
        tasks_count=1,
    )
    task = workflow.tasks.get(number=1)
    task.skip_for_starter = True
    task.require_completion_by_all = True
    task.save(update_fields=['skip_for_starter', 'require_completion_by_all'])
    vacation_performer = TaskPerformer.objects.create(
        task=task,
        user=vacation_user,
        type=PerformerType.USER,
    )
    group = create_test_group(
        account=account,
        name='Substitutes',
        users=[starter] if starter_is_member else [],
        type_=UserGroupType.PERSONAL,
    )
    UserVacation.objects.create(
        user=vacation_user,
        account=account,
        substitute_group=group,
        absence_status=absence_status,
        is_deleted=is_deleted,
    )
    TaskPerformer.objects.create(
        task=task,
        group=group,
        type=PerformerType.GROUP,
        directly_status=directly_status,
    )
    service = WorkflowActionService(
        user=starter,
        workflow=workflow,
    )

    # act
    service._complete_task_for_starter(task=task)

    # assert
    vacation_performer.refresh_from_db()
    assert vacation_performer.is_completed is False
    assert TaskPerformer.objects.get(
        task=task,
        user=starter,
        type=PerformerType.USER,
    ).is_completed is True


@pytest.mark.parametrize(
    'skip_for_starter, require_all, is_external',
    ((False, True, False), (True, False, False), (True, True, True)),
)
def test_complete_task_for_starter__rule_disabled__no_waiver(
    skip_for_starter: bool,
    require_all: bool,
    is_external: bool,
):

    # arrange
    account = create_test_account()
    starter = create_test_owner(account=account)
    vacation_user = create_test_admin(account=account)
    workflow = create_test_workflow(
        user=starter,
        tasks_count=1,
        is_external=is_external,
    )
    task = workflow.tasks.get(number=1)
    task.skip_for_starter = skip_for_starter
    task.require_completion_by_all = require_all
    task.save(update_fields=['skip_for_starter', 'require_completion_by_all'])
    vacation_performer = TaskPerformer.objects.create(
        task=task,
        user=vacation_user,
        type=PerformerType.USER,
    )
    group = create_test_group(
        account=account,
        name='Substitutes',
        users=[starter],
        type_=UserGroupType.PERSONAL,
    )
    UserVacation.objects.create(
        user=vacation_user,
        account=account,
        substitute_group=group,
        absence_status=AbsenceStatus.VACATION,
    )
    TaskPerformer.objects.create(
        task=task,
        group=group,
        type=PerformerType.GROUP,
    )
    service = WorkflowActionService(
        user=starter,
        workflow=workflow,
    )

    # act
    service._complete_task_for_starter(task=task)

    # assert
    vacation_performer.refresh_from_db()
    assert vacation_performer.is_completed is False
    assert not TaskPerformer.objects.filter(
        task=task,
        type=PerformerType.GROUP_USER,
    ).exists()


@pytest.mark.parametrize(
    'task_status',
    (TaskStatus.ACTIVE, TaskStatus.DELAYED),
)
@pytest.mark.parametrize('completed_user', ('', 'owner', 'starter'))
def test_skip_delegated_task_for_starter__rcba_group__wait_for_other(
    mocker: MockerFixture,
    task_status: TaskStatus.LITERALS,
    completed_user: str,
):

    """ Completion by all with group: wait for other performers """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    starter = create_test_admin(account=account)
    other_user = create_test_not_admin(account=account)
    workflow = create_test_workflow(
        user=starter,
        tasks_count=1,
    )
    task = workflow.tasks.get(number=1)
    task.skip_for_starter = True
    task.require_completion_by_all = True
    task.status = task_status
    task.save(
        update_fields=[
            'skip_for_starter',
            'require_completion_by_all',
            'status',
        ],
    )
    task.taskperformer_set.all().delete()
    group = create_test_group(
        account=account,
        name='Approvers',
        users=[owner, other_user],
    )
    substitute_group = create_test_group(
        account=account,
        name='Substitutes',
        users=[starter],
        type_=UserGroupType.PERSONAL,
    )
    group_performer = TaskPerformer.objects.create(
        task=task,
        group=group,
        type=PerformerType.GROUP,
    )
    completed_user_id = None
    if completed_user:
        completed_user_id = (
            owner.id if completed_user == 'owner' else starter.id
        )
        TaskPerformer.objects.create(
            task=task,
            user_id=completed_user_id,
            type=PerformerType.GROUP_USER,
            is_completed=True,
        )
    TaskPerformer.objects.create(
        task=task,
        group=substitute_group,
        type=PerformerType.GROUP,
    )
    send_task_completed_websocket_mock = mocker.patch(
        target='src.processes.services.workflow_action.'
        'send_task_completed_websocket.delay',
    )
    complete_task_mock = mocker.patch(
        target='src.processes.services.workflow_action.'
        'WorkflowActionService.complete_task',
    )
    skip_task_mock = mocker.patch(
        target='src.processes.services.workflow_action.'
        'WorkflowActionService.skip_task',
    )
    service = WorkflowActionService(
        user=owner,
        workflow=workflow,
    )

    # act
    result = service.skip_delegated_task_for_starter(
        task=task,
        absent_user=owner,
    )

    # assert
    task.refresh_from_db()
    group_performer.refresh_from_db()
    assert result is False
    assert task.status == task_status
    assert group_performer.is_completed is False
    assert TaskPerformer.objects.get(
        task=task,
        user=owner,
        type=PerformerType.GROUP_USER,
    ).is_completed is True
    assert TaskPerformer.objects.get(
        task=task,
        user=starter,
        type=PerformerType.GROUP_USER,
    ).is_completed is True
    assert not TaskPerformer.objects.filter(
        task=task,
        user=other_user,
        type=PerformerType.GROUP_USER,
    ).exists()
    assert task.can_be_completed(by_user=other_user) is True
    send_task_completed_websocket_mock.assert_called_once_with(
        task_id=task.id,
        recipients=[
            (user.id, user.email)
            for user in (owner, starter)
            if user.id != completed_user_id
        ],
        account_id=account.id,
    )
    complete_task_mock.assert_not_called()
    skip_task_mock.assert_not_called()


def test_get_starter_completion_users__no_delegates__only_starter():

    # arrange
    account = create_test_account()
    starter = create_test_owner(account=account)
    workflow = create_test_workflow(
        user=starter,
        tasks_count=1,
    )
    task = workflow.tasks.get(number=1)
    service = WorkflowActionService(
        user=starter,
        workflow=workflow,
    )

    # act
    result = service._get_starter_completion_users(task=task)

    # assert
    assert result == {starter}


def test_get_starter_completion_users__several_absences__all_users():

    # arrange
    account = create_test_account()
    starter = create_test_owner(account=account)
    vacation_user = create_test_admin(account=account)
    sick_user = create_test_not_admin(account=account)
    workflow = create_test_workflow(
        user=starter,
        tasks_count=1,
    )
    task = workflow.tasks.get(number=1)
    group = create_test_group(
        account=account,
        users=[starter],
        type_=UserGroupType.PERSONAL,
    )
    TaskPerformer.objects.create(
        task=task,
        group=group,
        type=PerformerType.GROUP,
    )
    UserVacation.objects.create(
        user=vacation_user,
        account=account,
        substitute_group=group,
        absence_status=AbsenceStatus.VACATION,
    )
    UserVacation.objects.create(
        user=sick_user,
        account=account,
        substitute_group=group,
        absence_status=AbsenceStatus.SICK_LEAVE,
    )
    service = WorkflowActionService(
        user=starter,
        workflow=workflow,
    )
    queries = CaptureQueriesContext(connection=connection)

    # act
    with queries:
        result = service._get_starter_completion_users(task=task)

    # assert
    assert result == {starter, vacation_user, sick_user}
    assert len(queries) == 1


@pytest.mark.parametrize(
    'absence_status, vacation_deleted, group_deleted, directly_status, '
    'starter_is_member, group_is_assigned',
    (
        (AbsenceStatus.ACTIVE, False, False,
         DirectlyStatus.CREATED, True, True),
        (AbsenceStatus.VACATION, True, False,
         DirectlyStatus.CREATED, True, True),
        (AbsenceStatus.VACATION, False, True,
         DirectlyStatus.CREATED, True, True),
        (AbsenceStatus.VACATION, False, False,
         DirectlyStatus.DELETED, True, True),
        (AbsenceStatus.VACATION, False, False,
         DirectlyStatus.CREATED, False, True),
        (AbsenceStatus.VACATION, False, False,
         DirectlyStatus.CREATED, True, False),
    ),
)
def test_get_starter_completion_users__ineligible_absence__excluded(
    absence_status: AbsenceStatus.LITERALS,
    vacation_deleted: bool,
    group_deleted: bool,
    directly_status: int,
    starter_is_member: bool,
    group_is_assigned: bool,
):

    # arrange
    account = create_test_account()
    starter = create_test_owner(account=account)
    absent_user = create_test_admin(account=account)
    workflow = create_test_workflow(
        user=starter,
        tasks_count=1,
    )
    task = workflow.tasks.get(number=1)
    group = create_test_group(
        account=account,
        users=[starter] if starter_is_member else [],
        type_=UserGroupType.PERSONAL,
    )
    group.is_deleted = group_deleted
    group.save(update_fields=['is_deleted'])
    UserVacation.objects.create(
        user=absent_user,
        account=account,
        substitute_group=group,
        absence_status=absence_status,
        is_deleted=vacation_deleted,
    )
    if group_is_assigned:
        TaskPerformer.objects.create(
            task=task,
            group=group,
            type=PerformerType.GROUP,
            directly_status=directly_status,
        )
    service = WorkflowActionService(
        user=starter,
        workflow=workflow,
    )

    # act
    result = service._get_starter_completion_users(task=task)

    # assert
    assert result == {starter}


def test_send_waived_task_websocket__multiple_users__notify(
    mocker: MockerFixture,
):

    # arrange
    account = create_test_account()
    starter = create_test_owner(account=account)
    absent_user = create_test_admin(account=account)
    workflow = create_test_workflow(
        user=starter,
        tasks_count=1,
    )
    task = workflow.tasks.get(number=1)
    performers_users = [
        {
            'id': starter.id,
            'email': starter.email,
            'type': UserType.USER,
            'is_completed': False,
        },
        {
            'id': absent_user.id,
            'email': absent_user.email,
            'type': UserType.USER,
            'is_completed': False,
        },
    ]
    waived_user_ids = {starter.id, absent_user.id}
    send_task_completed_websocket_mock = mocker.patch(
        target='src.processes.services.workflow_action.'
        'send_task_completed_websocket.delay',
    )

    # act
    WorkflowActionService._send_waived_task_websocket(
        task=task,
        performers_users=performers_users,
        waived_user_ids=waived_user_ids,
    )

    # assert
    send_task_completed_websocket_mock.assert_called_once_with(
        task_id=task.id,
        recipients=[
            (starter.id, starter.email),
            (absent_user.id, absent_user.email),
        ],
        account_id=account.id,
    )


def test_send_waived_task_websocket__empty_snapshot__no_notification(
    mocker: MockerFixture,
):

    # arrange
    account = create_test_account()
    starter = create_test_owner(account=account)
    workflow = create_test_workflow(
        user=starter,
        tasks_count=1,
    )
    task = workflow.tasks.get(number=1)
    performers_users = []
    waived_user_ids = {starter.id}
    send_task_completed_websocket_mock = mocker.patch(
        target='src.processes.services.workflow_action.'
        'send_task_completed_websocket.delay',
    )

    # act
    WorkflowActionService._send_waived_task_websocket(
        task=task,
        performers_users=performers_users,
        waived_user_ids=waived_user_ids,
    )

    # assert
    send_task_completed_websocket_mock.assert_not_called()


@pytest.mark.parametrize(
    'user_type, is_completed, is_waived',
    (
        (UserType.GUEST, False, True),
        (UserType.USER, True, True),
        (UserType.USER, False, False),
    ),
)
def test_send_waived_task_websocket__ineligible_user__no_notification(
    mocker: MockerFixture,
    user_type: UserType.LITERALS,
    is_completed: bool,
    is_waived: bool,
):

    # arrange
    account = create_test_account()
    starter = create_test_owner(account=account)
    workflow = create_test_workflow(
        user=starter,
        tasks_count=1,
    )
    task = workflow.tasks.get(number=1)
    performers_users = [
        {
            'id': starter.id,
            'email': starter.email,
            'type': user_type,
            'is_completed': is_completed,
        },
    ]
    waived_user_ids = {starter.id} if is_waived else set()
    send_task_completed_websocket_mock = mocker.patch(
        target='src.processes.services.workflow_action.'
        'send_task_completed_websocket.delay',
    )

    # act
    WorkflowActionService._send_waived_task_websocket(
        task=task,
        performers_users=performers_users,
        waived_user_ids=waived_user_ids,
    )

    # assert
    send_task_completed_websocket_mock.assert_not_called()


def test_skip_delegated_task_for_starter__default_absent_user__notify(
    mocker: MockerFixture,
):

    """ Absent user completed for starter, completed websocket sent """

    # arrange
    account = create_test_account()
    starter = create_test_owner(account=account)
    absent_user = create_test_admin(account=account)
    independent_user = create_test_not_admin(account=account)
    workflow = create_test_workflow(
        user=starter,
        tasks_count=1,
    )
    task = workflow.tasks.get(number=1)
    task.skip_for_starter = True
    task.require_completion_by_all = True
    task.save(update_fields=['skip_for_starter', 'require_completion_by_all'])
    group = create_test_group(
        account=account,
        users=[starter],
        type_=UserGroupType.PERSONAL,
    )
    UserVacation.objects.create(
        user=absent_user,
        account=account,
        substitute_group=group,
        absence_status=AbsenceStatus.VACATION,
    )
    TaskPerformer.objects.create(
        task=task,
        group=group,
        type=PerformerType.GROUP,
    )
    absent_performer = TaskPerformer.objects.create(
        task=task,
        user=absent_user,
        type=PerformerType.USER,
    )
    independent_performer = TaskPerformer.objects.create(
        task=task,
        user=independent_user,
        type=PerformerType.USER,
    )
    completed_date = datetime(
        year=2026,
        month=10,
        day=6,
        tzinfo=datetime_timezone.utc,
    )
    timezone_now_mock = mocker.patch(
        target='src.processes.services.workflow_action.timezone.now',
        return_value=completed_date,
    )
    send_task_completed_websocket_mock = mocker.patch(
        target='src.processes.services.workflow_action.'
        'send_task_completed_websocket.delay',
    )
    complete_task_mock = mocker.patch(
        target='src.processes.services.workflow_action.'
        'WorkflowActionService.complete_task',
    )
    skip_task_mock = mocker.patch(
        target='src.processes.services.workflow_action.'
        'WorkflowActionService.skip_task',
    )
    send_task_deleted_mock = mocker.patch(
        target='src.processes.services.workflow_action.'
        'WorkflowActionService._send_task_deleted',
    )
    check_delay_workflow_mock = mocker.patch(
        target='src.processes.services.workflow_action.'
        'WorkflowActionService.check_delay_workflow',
    )
    service = WorkflowActionService(
        user=starter,
        workflow=workflow,
    )

    # act
    result = service.skip_delegated_task_for_starter(task=task)

    # assert
    task.refresh_from_db()
    absent_performer.refresh_from_db()
    independent_performer.refresh_from_db()
    assert result is False
    assert task.status == TaskStatus.ACTIVE
    assert absent_performer.is_completed is True
    assert absent_performer.date_completed == completed_date
    assert independent_performer.is_completed is False
    assert independent_performer.date_completed is None
    starter_performer = TaskPerformer.objects.get(
        task=task,
        user=starter,
        type=PerformerType.USER,
    )
    assert starter_performer.is_completed is True
    assert starter_performer.date_completed == completed_date
    send_task_completed_websocket_mock.assert_called_once_with(
        task_id=task.id,
        recipients=[
            (starter.id, starter.email),
            (absent_user.id, absent_user.email),
        ],
        account_id=account.id,
    )
    complete_task_mock.assert_not_called()
    skip_task_mock.assert_not_called()
    send_task_deleted_mock.assert_not_called()
    check_delay_workflow_mock.assert_not_called()
    assert timezone_now_mock.call_count == 2
    timezone_now_mock.assert_has_calls(calls=[mocker.call(), mocker.call()])


@pytest.mark.parametrize(
    'absence_status',
    (AbsenceStatus.VACATION, AbsenceStatus.SICK_LEAVE),
)
def test_skip_delegated_task_for_starter__multiple_absent_users__waived(
    mocker: MockerFixture,
    absence_status: AbsenceStatus.LITERALS,
):

    """ All absent users completed for starter """

    # arrange
    account = create_test_account()
    starter = create_test_owner(account=account)
    absent_user = create_test_admin(
        account=account,
        email='absent@test.test',
    )
    second_absent_user = create_test_admin(
        account=account,
        email='second-absent@test.test',
    )
    independent_user = create_test_not_admin(account=account)
    workflow = create_test_workflow(
        user=starter,
        tasks_count=1,
    )
    task = workflow.tasks.get(number=1)
    task.skip_for_starter = True
    task.require_completion_by_all = True
    task.save(update_fields=['skip_for_starter', 'require_completion_by_all'])
    substitute_group = create_test_group(
        account=account,
        users=[starter],
        type_=UserGroupType.PERSONAL,
    )
    TaskPerformer.objects.create(
        task=task,
        group=substitute_group,
        type=PerformerType.GROUP,
    )
    for user in (absent_user, second_absent_user):
        UserVacation.objects.create(
            user=user,
            account=account,
            substitute_group=substitute_group,
            absence_status=absence_status,
        )
        TaskPerformer.objects.create(
            task=task,
            user=user,
            type=PerformerType.USER,
        )
    independent_performer = TaskPerformer.objects.create(
        task=task,
        user=independent_user,
        type=PerformerType.USER,
    )
    completed_date = datetime(
        year=2026,
        month=10,
        day=6,
        tzinfo=datetime_timezone.utc,
    )
    timezone_now_mock = mocker.patch(
        target='src.processes.services.workflow_action.timezone.now',
        return_value=completed_date,
    )
    send_task_completed_websocket_mock = mocker.patch(
        target='src.processes.services.workflow_action.'
        'send_task_completed_websocket.delay',
    )
    complete_task_mock = mocker.patch(
        target='src.processes.services.workflow_action.'
        'WorkflowActionService.complete_task',
    )
    skip_task_mock = mocker.patch(
        target='src.processes.services.workflow_action.'
        'WorkflowActionService.skip_task',
    )
    send_task_deleted_mock = mocker.patch(
        target='src.processes.services.workflow_action.'
        'WorkflowActionService._send_task_deleted',
    )
    check_delay_workflow_mock = mocker.patch(
        target='src.processes.services.workflow_action.'
        'WorkflowActionService.check_delay_workflow',
    )
    service = WorkflowActionService(
        user=starter,
        workflow=workflow,
    )

    # act
    result = service.skip_delegated_task_for_starter(
        task=task,
        absent_user=absent_user,
    )

    # assert
    task.refresh_from_db()
    independent_performer.refresh_from_db()
    starter_performer = TaskPerformer.objects.get(
        task=task,
        user=starter,
        type=PerformerType.USER,
    )
    assert result is False
    assert task.status == TaskStatus.ACTIVE
    assert independent_performer.is_completed is False
    assert independent_performer.date_completed is None
    assert starter_performer.is_completed is True
    assert starter_performer.date_completed == completed_date
    absent_performer = TaskPerformer.objects.get(
        task=task,
        user=absent_user,
        type=PerformerType.USER,
    )
    second_absent_performer = TaskPerformer.objects.get(
        task=task,
        user=second_absent_user,
        type=PerformerType.USER,
    )
    assert absent_performer.is_completed is True
    assert absent_performer.date_completed == completed_date
    assert second_absent_performer.is_completed is True
    assert second_absent_performer.date_completed == completed_date
    send_task_completed_websocket_mock.assert_called_once_with(
        task_id=task.id,
        recipients=[
            (starter.id, starter.email),
            (absent_user.id, absent_user.email),
            (second_absent_user.id, second_absent_user.email),
        ],
        account_id=account.id,
    )
    complete_task_mock.assert_not_called()
    skip_task_mock.assert_not_called()
    send_task_deleted_mock.assert_not_called()
    check_delay_workflow_mock.assert_not_called()
    assert timezone_now_mock.call_count == 3
    timezone_now_mock.assert_has_calls(
        calls=[mocker.call(), mocker.call(), mocker.call()],
    )


def test_complete_task_for_starter__uncached_starter__four_queries(
    mocker: MockerFixture,
):

    # arrange
    account = create_test_account()
    starter = create_test_owner(account=account)
    workflow = create_test_workflow(
        user=starter,
        tasks_count=1,
    )
    task = workflow.tasks.get(number=1)
    task.skip_for_starter = True
    task.require_completion_by_all = True
    task.save(update_fields=['skip_for_starter', 'require_completion_by_all'])
    workflow.refresh_from_db()
    completed_date = datetime(
        year=2026,
        month=10,
        day=6,
        tzinfo=datetime_timezone.utc,
    )
    timezone_now_mock = mocker.patch(
        target='src.processes.services.workflow_action.timezone.now',
        return_value=completed_date,
    )
    service = WorkflowActionService(
        user=starter,
        workflow=workflow,
    )
    queries = CaptureQueriesContext(connection=connection)

    # act
    with queries:
        result = service._complete_task_for_starter(task=task)

    # assert
    starter_performer = task.taskperformer_set.get(user=starter)
    assert result == {starter}
    assert starter_performer.is_completed is True
    assert starter_performer.date_completed == completed_date
    assert len(queries) == 4
    timezone_now_mock.assert_called_once_with()


def test_complete_task_for_starter__inactive_starter__share_waived(
    mocker: MockerFixture,
):

    # arrange
    account = create_test_account()
    starter = create_test_owner(account=account)
    workflow = create_test_workflow(
        user=starter,
        tasks_count=1,
    )
    task = workflow.tasks.get(number=1)
    task.skip_for_starter = True
    task.require_completion_by_all = True
    task.save(update_fields=['skip_for_starter', 'require_completion_by_all'])
    starter.status = UserStatus.INACTIVE
    starter.save(update_fields=['status'])
    completed_date = datetime(
        year=2026,
        month=10,
        day=6,
        tzinfo=datetime_timezone.utc,
    )
    timezone_now_mock = mocker.patch(
        target='src.processes.services.workflow_action.timezone.now',
        return_value=completed_date,
    )
    service = WorkflowActionService(
        user=starter,
        workflow=workflow,
    )

    # act
    result = service._complete_task_for_starter(task=task)

    # assert
    starter_performer = TaskPerformer.objects.get(
        task=task,
        user=starter,
        type=PerformerType.USER,
    )
    assert result == {starter}
    assert starter_performer.is_completed is True
    assert starter_performer.date_completed == completed_date
    timezone_now_mock.assert_called_once_with()


def test_skip_delegated_task_for_starter__absent_starter__one_websocket(
    mocker: MockerFixture,
):

    """ Absent starter: one completed websocket sent """

    # arrange
    account = create_test_account()
    starter = create_test_owner(account=account)
    independent_user = create_test_not_admin(account=account)
    workflow = create_test_workflow(
        user=starter,
        tasks_count=1,
    )
    task = workflow.tasks.get(number=1)
    task.skip_for_starter = True
    task.require_completion_by_all = True
    task.save(update_fields=['skip_for_starter', 'require_completion_by_all'])
    independent_performer = TaskPerformer.objects.create(
        task=task,
        user=independent_user,
        type=PerformerType.USER,
    )
    completed_date = datetime(
        year=2026,
        month=10,
        day=6,
        tzinfo=datetime_timezone.utc,
    )
    timezone_now_mock = mocker.patch(
        target='src.processes.services.workflow_action.timezone.now',
        return_value=completed_date,
    )
    send_task_completed_websocket_mock = mocker.patch(
        target='src.processes.services.workflow_action.'
        'send_task_completed_websocket.delay',
    )
    complete_task_mock = mocker.patch(
        target='src.processes.services.workflow_action.'
        'WorkflowActionService.complete_task',
    )
    skip_task_mock = mocker.patch(
        target='src.processes.services.workflow_action.'
        'WorkflowActionService.skip_task',
    )
    send_task_deleted_mock = mocker.patch(
        target='src.processes.services.workflow_action.'
        'WorkflowActionService._send_task_deleted',
    )
    check_delay_workflow_mock = mocker.patch(
        target='src.processes.services.workflow_action.'
        'WorkflowActionService.check_delay_workflow',
    )
    service = WorkflowActionService(
        user=starter,
        workflow=workflow,
    )

    # act
    result = service.skip_delegated_task_for_starter(
        task=task,
        absent_user=starter,
    )

    # assert
    independent_performer.refresh_from_db()
    starter_performer = TaskPerformer.objects.get(
        task=task,
        user=starter,
        type=PerformerType.USER,
    )
    assert result is False
    assert independent_performer.is_completed is False
    assert independent_performer.date_completed is None
    assert starter_performer.is_completed is True
    assert starter_performer.date_completed == completed_date
    send_task_completed_websocket_mock.assert_called_once_with(
        task_id=task.id,
        recipients=[(starter.id, starter.email)],
        account_id=account.id,
    )
    complete_task_mock.assert_not_called()
    skip_task_mock.assert_not_called()
    send_task_deleted_mock.assert_not_called()
    check_delay_workflow_mock.assert_not_called()
    timezone_now_mock.assert_called_once_with()


@pytest.mark.parametrize(
    'performer_type',
    (PerformerType.USER, PerformerType.GROUP),
)
def test_resume_task__rcba_delegated_to_starter__other_can_complete(
    mocker: MockerFixture,
    performer_type: str,
):

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    starter = create_test_admin(account=account)
    other_user = create_test_not_admin(account=account)
    workflow = create_test_workflow(
        user=starter,
        tasks_count=1,
        status=WorkflowStatus.DELAYED,
    )
    task = workflow.tasks.get(number=1)
    task.skip_for_starter = True
    task.require_completion_by_all = True
    task.status = TaskStatus.DELAYED
    task.save(
        update_fields=[
            'skip_for_starter',
            'require_completion_by_all',
            'status',
        ],
    )
    task.taskperformer_set.all().delete()
    if performer_type == PerformerType.USER:
        TaskPerformer.objects.create(
            task=task,
            user=owner,
            type=performer_type,
            is_completed=True,
        )
        TaskPerformer.objects.create(
            task=task,
            user=other_user,
            type=performer_type,
        )
    else:
        group = create_test_group(
            account=account,
            users=[owner, other_user],
        )
        TaskPerformer.objects.create(
            task=task,
            group=group,
            type=performer_type,
        )
        TaskPerformer.objects.create(
            task=task,
            user=owner,
            type=PerformerType.GROUP_USER,
            is_completed=True,
        )
    substitute_group = create_test_group(
        account=account,
        name='Substitutes',
        users=[starter],
        type_=UserGroupType.PERSONAL,
    )
    UserVacation.objects.create(
        user=owner,
        account=account,
        substitute_group=substitute_group,
        absence_status=AbsenceStatus.VACATION,
    )
    TaskPerformer.objects.create(
        task=task,
        group=substitute_group,
        type=PerformerType.GROUP,
    )
    TaskPerformer.objects.create(
        task=task,
        user=starter,
        type=PerformerType.GROUP_USER,
        is_completed=True,
    )
    send_new_task_notification_mock = mocker.patch(
        target='src.processes.services.workflow_action.'
        'send_new_task_notification.delay',
    )
    send_new_task_websocket_mock = mocker.patch(
        target=(
            'src.processes.services.workflow_action.'
            'send_new_task_websocket.delay'
        ),
    )
    send_task_completed_websocket_mock = mocker.patch(
        target='src.processes.services.workflow_action.'
        'send_task_completed_websocket.delay',
    )
    send_task_completed_notification_mock = mocker.patch(
        target='src.processes.services.workflow_action.'
        'send_task_completed_notification.delay',
    )
    task_completed_mock = mocker.patch(
        target=(
            'src.processes.services.workflow_action.'
            'AnalyticService.task_completed'
        ),
    )
    task_complete_event_mock = mocker.patch(
        target='src.processes.services.workflow_action.'
        'WorkflowEventService.task_complete_event',
    )
    task_started_event_mock = mocker.patch(
        target='src.processes.services.workflow_action.'
        'WorkflowEventService.task_started_event',
    )
    start_next_tasks_mock = mocker.patch(
        target='src.processes.services.workflow_action.'
        'WorkflowActionService._start_next_tasks',
    )
    service = WorkflowActionService(
        user=other_user,
        workflow=workflow,
    )

    # act
    service.resume_task(task=task)
    service.complete_task_for_user(task=task)

    # assert
    task.refresh_from_db()
    workflow.refresh_from_db()
    assert workflow.status == WorkflowStatus.RUNNING
    assert task.status == TaskStatus.COMPLETED
    assert task.date_completed is not None
    assert not TaskPerformer.objects.filter(
        task=task,
        is_completed=False,
    ).exists()
    send_new_task_notification_mock.assert_called_once_with(
        logging=account.log_api_requests,
        account_id=account.id,
        recipients=[(other_user.id, other_user.email, True)],
        task_id=task.id,
        task_name=task.name,
        task_data=mocker.ANY,
        task_description=task.description,
        workflow_name=workflow.name,
        template_name=workflow.get_template_name(),
        workflow_starter_name=starter.name,
        workflow_starter_photo=starter.photo,
        due_date_timestamp=None,
        logo_lg=account.logo_lg,
        is_returned=False,
    )
    send_new_task_websocket_mock.assert_called_once_with(
        logging=account.log_api_requests,
        task_id=task.id,
        recipients=[(other_user.id, other_user.email, True)],
        account_id=account.id,
        task_data=mocker.ANY,
    )
    send_task_completed_websocket_mock.assert_called_once_with(
        task_id=task.id,
        recipients=[(other_user.id, other_user.email)],
        account_id=account.id,
    )
    send_task_completed_notification_mock.assert_not_called()
    task_completed_mock.assert_called_once_with(
        user=other_user,
        is_superuser=False,
        auth_type=AuthTokenType.USER,
        workflow=workflow,
        task=task,
    )
    task_complete_event_mock.assert_called_once_with(
        task=task,
        user=other_user,
    )
    task_started_event_mock.assert_not_called()
    assert start_next_tasks_mock.call_count == 2
    start_next_tasks_mock.assert_has_calls(
        [mocker.call(), mocker.call(parent_task=task)],
    )


def test_force_resume_workflow__skip_then_resume__running(
    mocker: MockerFixture,
):

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(
        user=owner,
        tasks_count=2,
        status=WorkflowStatus.DELAYED,
    )
    task_1 = workflow.tasks.get(number=1)
    task_2 = workflow.tasks.get(number=2)
    task_1.skip_for_starter = True
    task_1.require_completion_by_all = True
    task_1.status = TaskStatus.DELAYED
    task_1.save(
        update_fields=[
            'skip_for_starter',
            'require_completion_by_all',
            'status',
        ],
    )
    task_2.status = TaskStatus.DELAYED
    task_2.save(update_fields=['status'])
    delay_1 = Delay.objects.create(
        task=task_1,
        workflow=workflow,
        duration=timedelta(hours=1),
        start_date=timezone.now(),
    )
    delay_2 = Delay.objects.create(
        task=task_2,
        workflow=workflow,
        duration=timedelta(hours=1),
        start_date=timezone.now(),
    )
    after_create_actions_mock = mocker.patch(
        target='src.processes.services.events.'
        'WorkflowEventService._after_create_actions',
    )
    send_resumed_workflow_notification_mock = mocker.patch(
        target='src.processes.services.workflow_action.'
        'send_resumed_workflow_notification.delay',
    )
    send_new_task_notification_mock = mocker.patch(
        target='src.processes.services.workflow_action.'
        'send_new_task_notification.delay',
    )
    send_new_task_websocket_mock = mocker.patch(
        target='src.processes.services.workflow_action.'
        'send_new_task_websocket.delay',
    )
    service = WorkflowActionService(
        user=owner,
        workflow=workflow,
    )

    # act
    service.force_resume_workflow()

    # assert
    task_1.refresh_from_db()
    task_2.refresh_from_db()
    delay_1.refresh_from_db()
    delay_2.refresh_from_db()
    workflow.refresh_from_db()
    assert task_1.status == TaskStatus.SKIPPED
    assert task_2.status == TaskStatus.ACTIVE
    assert task_2.date_started is not None
    assert delay_1.end_date is not None
    assert delay_2.end_date is not None
    assert workflow.status == WorkflowStatus.RUNNING
    assert workflow.date_completed is None
    force_resume_event = WorkflowEvent.objects.get(
        workflow=workflow,
        type=WorkflowEventType.FORCE_RESUME,
    )
    skip_event = WorkflowEvent.objects.get(
        task=task_1,
        type=WorkflowEventType.TASK_SKIP,
    )
    started_event = WorkflowEvent.objects.get(
        task=task_2,
        type=WorkflowEventType.TASK_START,
    )
    assert after_create_actions_mock.call_count == 3
    after_create_actions_mock.assert_has_calls(
        [
            mocker.call(force_resume_event),
            mocker.call(skip_event),
            mocker.call(started_event),
        ],
    )
    assert send_resumed_workflow_notification_mock.call_count == 2
    send_resumed_workflow_notification_mock.assert_has_calls(
        [
            mocker.call(
                logging=account.log_api_requests,
                logo_lg=account.logo_lg,
                author_id=owner.id,
                account_id=account.id,
                task_id=task_1.id,
            ),
            mocker.call(
                logging=account.log_api_requests,
                logo_lg=account.logo_lg,
                author_id=owner.id,
                account_id=account.id,
                task_id=task_2.id,
            ),
        ],
    )
    send_new_task_notification_mock.assert_called_once_with(
        logging=account.log_api_requests,
        account_id=account.id,
        recipients=[(owner.id, owner.email, True)],
        task_id=task_2.id,
        task_name=task_2.name,
        task_data=task_2.get_data_for_list(),
        task_description=task_2.description,
        workflow_name=workflow.name,
        template_name=workflow.get_template_name(),
        workflow_starter_name=owner.name,
        workflow_starter_photo=owner.photo,
        due_date_timestamp=None,
        logo_lg=account.logo_lg,
        is_returned=False,
    )
    send_new_task_websocket_mock.assert_called_once_with(
        logging=account.log_api_requests,
        task_id=task_2.id,
        recipients=[(owner.id, owner.email, True)],
        account_id=account.id,
        task_data=task_2.get_data_for_list(),
    )


def test_force_resume_workflow__end_condition__stop_resuming(
    mocker: MockerFixture,
):

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    template = create_test_template(
        user=owner,
        tasks_count=3,
        is_active=True,
    )
    template.tasks.get(number=2).conditions.update(
        action=ConditionAction.END_WORKFLOW,
    )
    workflow = create_test_workflow(
        user=owner,
        template=template,
        status=WorkflowStatus.DELAYED,
    )
    task_1 = workflow.tasks.get(number=1)
    task_2 = workflow.tasks.get(number=2)
    task_3 = workflow.tasks.get(number=3)
    task_1.skip_for_starter = True
    task_1.require_completion_by_all = True
    task_1.status = TaskStatus.DELAYED
    task_1.save(
        update_fields=[
            'skip_for_starter',
            'require_completion_by_all',
            'status',
        ],
    )
    task_3.status = TaskStatus.DELAYED
    task_3.save(update_fields=['status'])
    Delay.objects.create(
        task=task_1,
        workflow=workflow,
        duration=timedelta(hours=1),
        start_date=timezone.now(),
    )
    delay_3 = Delay.objects.create(
        task=task_3,
        workflow=workflow,
        duration=timedelta(hours=1),
        start_date=timezone.now(),
    )
    after_create_actions_mock = mocker.patch(
        target='src.processes.services.events.'
        'WorkflowEventService._after_create_actions',
    )
    send_resumed_workflow_notification_mock = mocker.patch(
        target='src.processes.services.workflow_action.'
        'send_resumed_workflow_notification.delay',
    )
    send_new_task_notification_mock = mocker.patch(
        target='src.processes.services.workflow_action.'
        'send_new_task_notification.delay',
    )
    send_new_task_websocket_mock = mocker.patch(
        target='src.processes.services.workflow_action.'
        'send_new_task_websocket.delay',
    )
    deactivate_task_guest_cache_mock = mocker.patch(
        target='src.processes.services.workflow_action.'
        'GuestJWTAuthService.deactivate_task_guest_cache',
    )
    service = WorkflowActionService(
        user=owner,
        workflow=workflow,
    )

    # act
    service.force_resume_workflow()

    # assert
    task_1.refresh_from_db()
    task_2.refresh_from_db()
    task_3.refresh_from_db()
    delay_3.refresh_from_db()
    workflow.refresh_from_db()
    assert task_1.status == TaskStatus.SKIPPED
    assert task_2.status == TaskStatus.PENDING
    assert task_3.status == TaskStatus.ACTIVE
    assert task_3.date_started is None
    assert delay_3.end_date is not None
    assert workflow.status == WorkflowStatus.DONE
    assert workflow.date_completed is not None
    assert not WorkflowEvent.objects.filter(
        task=task_3,
        type=WorkflowEventType.TASK_START,
    ).exists()
    force_resume_event = WorkflowEvent.objects.get(
        workflow=workflow,
        type=WorkflowEventType.FORCE_RESUME,
    )
    skip_event = WorkflowEvent.objects.get(
        task=task_1,
        type=WorkflowEventType.TASK_SKIP,
    )
    ended_event = WorkflowEvent.objects.get(
        task=task_2,
        type=WorkflowEventType.ENDED_BY_CONDITION,
    )
    assert after_create_actions_mock.call_count == 3
    after_create_actions_mock.assert_has_calls(
        [
            mocker.call(force_resume_event),
            mocker.call(skip_event),
            mocker.call(ended_event),
        ],
    )
    send_resumed_workflow_notification_mock.assert_called_once_with(
        logging=account.log_api_requests,
        logo_lg=account.logo_lg,
        author_id=owner.id,
        account_id=account.id,
        task_id=task_1.id,
    )
    send_new_task_notification_mock.assert_not_called()
    send_new_task_websocket_mock.assert_not_called()
    assert deactivate_task_guest_cache_mock.call_count == 3
    deactivate_task_guest_cache_mock.assert_has_calls(
        [
            mocker.call(task_id=task_1.id),
            mocker.call(task_id=task_2.id),
            mocker.call(task_id=task_3.id),
        ],
        any_order=True,
    )


def test_update_tasks_status__end_condition__stop_updating(
    mocker: MockerFixture,
):

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    template = create_test_template(
        user=owner,
        tasks_count=3,
        is_active=True,
    )
    template.tasks.get(number=2).conditions.update(
        action=ConditionAction.END_WORKFLOW,
    )
    workflow = create_test_workflow(
        user=owner,
        template=template,
        status=WorkflowStatus.DELAYED,
    )
    task_1 = workflow.tasks.get(number=1)
    task_2 = workflow.tasks.get(number=2)
    task_3 = workflow.tasks.get(number=3)
    task_1.skip_for_starter = True
    task_1.require_completion_by_all = True
    task_1.status = TaskStatus.DELAYED
    task_1.save(
        update_fields=[
            'skip_for_starter',
            'require_completion_by_all',
            'status',
        ],
    )
    task_3.status = TaskStatus.DELAYED
    task_3.save(update_fields=['status'])
    Delay.objects.create(
        task=task_1,
        workflow=workflow,
        duration=timedelta(seconds=-1),
        start_date=timezone.now(),
    )
    delay_3 = Delay.objects.create(
        task=task_3,
        workflow=workflow,
        duration=timedelta(seconds=-1),
        start_date=timezone.now(),
    )
    after_create_actions_mock = mocker.patch(
        target='src.processes.services.events.'
        'WorkflowEventService._after_create_actions',
    )
    send_resumed_workflow_notification_mock = mocker.patch(
        target='src.processes.services.workflow_action.'
        'send_resumed_workflow_notification.delay',
    )
    send_new_task_notification_mock = mocker.patch(
        target='src.processes.services.workflow_action.'
        'send_new_task_notification.delay',
    )
    send_new_task_websocket_mock = mocker.patch(
        target='src.processes.services.workflow_action.'
        'send_new_task_websocket.delay',
    )
    deactivate_task_guest_cache_mock = mocker.patch(
        target='src.processes.services.workflow_action.'
        'GuestJWTAuthService.deactivate_task_guest_cache',
    )
    service = WorkflowActionService(
        user=owner,
        workflow=workflow,
    )

    # act
    service.update_tasks_status()

    # assert
    task_1.refresh_from_db()
    task_2.refresh_from_db()
    task_3.refresh_from_db()
    delay_3.refresh_from_db()
    workflow.refresh_from_db()
    assert task_1.status == TaskStatus.SKIPPED
    assert task_2.status == TaskStatus.PENDING
    assert task_3.status == TaskStatus.ACTIVE
    assert task_3.date_started is None
    assert delay_3.end_date is not None
    assert workflow.status == WorkflowStatus.DONE
    assert workflow.date_completed is not None
    assert not WorkflowEvent.objects.filter(
        task=task_3,
        type=WorkflowEventType.TASK_START,
    ).exists()
    skip_event = WorkflowEvent.objects.get(
        task=task_1,
        type=WorkflowEventType.TASK_SKIP,
    )
    ended_event = WorkflowEvent.objects.get(
        task=task_2,
        type=WorkflowEventType.ENDED_BY_CONDITION,
    )
    assert after_create_actions_mock.call_count == 2
    after_create_actions_mock.assert_has_calls(
        [
            mocker.call(skip_event),
            mocker.call(ended_event),
        ],
    )
    send_resumed_workflow_notification_mock.assert_not_called()
    send_new_task_notification_mock.assert_not_called()
    send_new_task_websocket_mock.assert_not_called()
    assert deactivate_task_guest_cache_mock.call_count == 3
    deactivate_task_guest_cache_mock.assert_has_calls(
        [
            mocker.call(task_id=task_1.id),
            mocker.call(task_id=task_2.id),
            mocker.call(task_id=task_3.id),
        ],
        any_order=True,
    )


def test_update_tasks_status__restored_waivers__skip_last_task(
    mocker: MockerFixture,
):

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    starter = create_test_admin(account=account)
    other_user = create_test_not_admin(account=account)
    template = create_test_template(
        user=owner,
        tasks_count=1,
        is_active=True,
    )
    workflow = create_test_workflow(
        user=starter,
        template=template,
        status=WorkflowStatus.DELAYED,
    )
    task = workflow.tasks.get(number=1)
    task.skip_for_starter = True
    task.require_completion_by_all = True
    task.status = TaskStatus.DELAYED
    task.save(
        update_fields=[
            'skip_for_starter',
            'require_completion_by_all',
            'status',
        ],
    )
    task.taskperformer_set.update(is_completed=True)
    delay = Delay.objects.create(
        task=task,
        workflow=workflow,
        duration=timedelta(seconds=-1),
        start_date=timezone.now(),
    )
    group = create_test_group(
        account=account,
        users=[other_user],
    )
    TaskPerformer.objects.create(
        task=task,
        group=group,
        type=PerformerType.GROUP,
    )
    substitute_group = create_test_group(
        account=account,
        name='Substitutes',
        users=[starter],
        type_=UserGroupType.PERSONAL,
    )
    UserVacation.objects.create(
        user=owner,
        account=account,
        substitute_group=substitute_group,
        absence_status=AbsenceStatus.VACATION,
    )
    TaskPerformer.objects.create(
        task=task,
        group=substitute_group,
        type=PerformerType.GROUP,
    )
    TaskPerformer.objects.create(
        task=task,
        user=starter,
        type=PerformerType.GROUP_USER,
        is_completed=True,
    )
    group.users.remove(other_user)
    after_create_actions_mock = mocker.patch(
        target='src.processes.services.events.'
        'WorkflowEventService._after_create_actions',
    )
    send_new_task_notification_mock = mocker.patch(
        target='src.processes.services.workflow_action.'
        'send_new_task_notification.delay',
    )
    send_new_task_websocket_mock = mocker.patch(
        target='src.processes.services.workflow_action.'
        'send_new_task_websocket.delay',
    )
    send_task_completed_websocket_mock = mocker.patch(
        target='src.processes.services.workflow_action.'
        'send_task_completed_websocket.delay',
    )
    deactivate_task_guest_cache_mock = mocker.patch(
        target='src.processes.services.workflow_action.'
        'GuestJWTAuthService.deactivate_task_guest_cache',
    )
    service = WorkflowActionService(
        user=owner,
        workflow=workflow,
    )

    # act
    service.update_tasks_status()

    # assert
    task.refresh_from_db()
    workflow.refresh_from_db()
    delay.refresh_from_db()
    assert task.status == TaskStatus.SKIPPED
    assert task.date_completed is None
    assert workflow.status == WorkflowStatus.DONE
    assert workflow.date_completed is not None
    assert delay.end_date is not None
    skip_event = WorkflowEvent.objects.get(
        task=task,
        type=WorkflowEventType.TASK_SKIP,
    )
    ended_event = WorkflowEvent.objects.get(
        workflow=workflow,
        type=WorkflowEventType.ENDED,
    )
    assert after_create_actions_mock.call_count == 2
    after_create_actions_mock.assert_has_calls(
        [mocker.call(skip_event), mocker.call(ended_event)],
    )
    send_new_task_notification_mock.assert_not_called()
    send_new_task_websocket_mock.assert_not_called()
    send_task_completed_websocket_mock.assert_not_called()
    deactivate_task_guest_cache_mock.assert_called_once_with(task_id=task.id)


@pytest.mark.parametrize(
    'tasks_count, absence_status, with_delay',
    (
        (1, AbsenceStatus.VACATION, False),
        (2, AbsenceStatus.SICK_LEAVE, False),
        (2, AbsenceStatus.VACATION, True),
    ),
)
def test_resume_task__last_group_member_left__skip_and_advance(
    mocker: MockerFixture,
    tasks_count: int,
    absence_status: AbsenceStatus.LITERALS,
    with_delay: bool,
):

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    starter = create_test_admin(account=account)
    other_user = create_test_not_admin(account=account)
    group = create_test_group(
        account=account,
        users=[owner, other_user],
    )
    template = create_test_template(
        user=owner,
        tasks_count=tasks_count,
        with_delay=with_delay,
        is_active=True,
    )
    task_template = template.tasks.get(number=1)
    task_template.delete_raw_performers()
    task_template.add_raw_performer(
        group=group,
        performer_type=PerformerType.GROUP,
    )
    workflow = create_test_workflow(
        user=starter,
        template=template,
        status=WorkflowStatus.DELAYED,
    )
    task = workflow.tasks.get(number=1)
    task.skip_for_starter = True
    task.require_completion_by_all = True
    task.status = TaskStatus.DELAYED
    task.save(
        update_fields=[
            'skip_for_starter',
            'require_completion_by_all',
            'status',
        ],
    )
    delay = Delay.objects.create(
        task=task,
        workflow=workflow,
        duration=timedelta(hours=1),
        start_date=timezone.now(),
    )
    substitute_group = create_test_group(
        account=account,
        name='Substitutes',
        users=[starter],
        type_=UserGroupType.PERSONAL,
    )
    UserVacation.objects.create(
        user=owner,
        account=account,
        substitute_group=substitute_group,
        absence_status=absence_status,
    )
    TaskPerformer.objects.create(
        task=task,
        group=substitute_group,
        type=PerformerType.GROUP,
    )
    TaskPerformer.objects.create(
        task=task,
        user=owner,
        type=PerformerType.GROUP_USER,
        is_completed=True,
    )
    TaskPerformer.objects.create(
        task=task,
        user=starter,
        type=PerformerType.GROUP_USER,
        is_completed=True,
    )
    group.users.remove(other_user)
    after_create_actions_mock = mocker.patch(
        target='src.processes.services.events.'
        'WorkflowEventService._after_create_actions',
    )
    send_new_task_notification_mock = mocker.patch(
        target='src.processes.services.workflow_action.'
        'send_new_task_notification.delay',
    )
    send_new_task_websocket_mock = mocker.patch(
        target='src.processes.services.workflow_action.'
        'send_new_task_websocket.delay',
    )
    deactivate_task_guest_cache_mock = mocker.patch(
        target='src.processes.services.workflow_action.'
        'GuestJWTAuthService.deactivate_task_guest_cache',
    )
    schedule_sync_workflow_attachment_permissions_mock = mocker.patch(
        target='src.processes.services.workflow_action.'
        'schedule_sync_workflow_attachment_permissions',
    )
    reassign_restricted_permissions_for_task_mock = mocker.patch(
        target='src.processes.services.workflow_action.'
        'reassign_restricted_permissions_for_task',
    )
    service = WorkflowActionService(
        user=owner,
        workflow=workflow,
    )

    # act
    service.resume_task(task=task)

    # assert
    task.refresh_from_db()
    workflow.refresh_from_db()
    delay.refresh_from_db()
    assert task.status == TaskStatus.SKIPPED
    assert delay.end_date is not None
    assert TaskPerformer.objects.get(
        task=task,
        user=owner,
        type=PerformerType.GROUP_USER,
    ).is_completed is True
    assert TaskPerformer.objects.get(
        task=task,
        user=starter,
        type=PerformerType.GROUP_USER,
    ).is_completed is True
    assert not WorkflowEvent.objects.filter(
        task=task,
        type=WorkflowEventType.TASK_START,
    ).exists()
    skip_event = WorkflowEvent.objects.get(
        task=task,
        type=WorkflowEventType.TASK_SKIP,
    )
    if tasks_count == 1:
        assert workflow.status == WorkflowStatus.DONE
        assert workflow.date_completed is not None
        ended_event = WorkflowEvent.objects.get(
            workflow=workflow,
            type=WorkflowEventType.ENDED,
        )
        assert after_create_actions_mock.call_count == 2
        after_create_actions_mock.assert_has_calls(
            [mocker.call(skip_event), mocker.call(ended_event)],
        )
        send_new_task_notification_mock.assert_not_called()
        send_new_task_websocket_mock.assert_not_called()
        deactivate_task_guest_cache_mock.assert_called_once_with(
            task_id=task.id,
        )
        schedule_sync_workflow_attachment_permissions_mock.assert_not_called()
        reassign_restricted_permissions_for_task_mock.assert_not_called()
    else:
        next_task = workflow.tasks.get(number=2)
        if with_delay:
            assert next_task.status == TaskStatus.DELAYED
            assert next_task.date_started is None
            assert next_task.get_active_delay().start_date is not None
            assert workflow.status == WorkflowStatus.DELAYED
        else:
            assert next_task.status == TaskStatus.ACTIVE
            assert next_task.date_started is not None
            assert workflow.status == WorkflowStatus.RUNNING
        assert workflow.date_completed is None
        next_event = WorkflowEvent.objects.get(
            task=next_task,
            type=(
                WorkflowEventType.TASK_DELAY if with_delay
                else WorkflowEventType.TASK_START
            ),
        )
        assert after_create_actions_mock.call_count == 2
        after_create_actions_mock.assert_has_calls(
            [mocker.call(skip_event), mocker.call(next_event)],
        )
        deactivate_task_guest_cache_mock.assert_not_called()
        if with_delay:
            send_new_task_notification_mock.assert_not_called()
            send_new_task_websocket_mock.assert_not_called()
            (
                schedule_sync_workflow_attachment_permissions_mock
                .assert_not_called()
            )
        else:
            send_new_task_notification_mock.assert_called_once_with(
                logging=account.log_api_requests,
                account_id=account.id,
                recipients=[(owner.id, owner.email, True)],
                task_id=next_task.id,
                task_name=next_task.name,
                task_data=next_task.get_data_for_list(),
                task_description=next_task.description,
                workflow_name=workflow.name,
                template_name=workflow.get_template_name(),
                workflow_starter_name=starter.name,
                workflow_starter_photo=starter.photo,
                due_date_timestamp=None,
                logo_lg=account.logo_lg,
                is_returned=False,
            )
            send_new_task_websocket_mock.assert_called_once_with(
                logging=account.log_api_requests,
                task_id=next_task.id,
                recipients=[(owner.id, owner.email, True)],
                account_id=account.id,
                task_data=next_task.get_data_for_list(),
            )
            (
                schedule_sync_workflow_attachment_permissions_mock
                .assert_called_once_with(workflow.id)
            )
        reassign_restricted_permissions_for_task_mock.assert_called_once_with(
            task=next_task,
            user=owner,
        )


def test_skip_delegated_task_for_starter__next_delay__workflow_delayed(
    mocker: MockerFixture,
):

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    starter = create_test_admin(account=account)
    other_user = create_test_not_admin(account=account)
    template = create_test_template(
        user=owner,
        tasks_count=2,
        with_delay=True,
        is_active=True,
    )
    workflow = create_test_workflow(
        user=starter,
        template=template,
    )
    task = workflow.tasks.get(number=1)
    task.skip_for_starter = True
    task.require_completion_by_all = True
    task.save(update_fields=['skip_for_starter', 'require_completion_by_all'])
    TaskPerformer.objects.create(
        task=task,
        user=other_user,
        type=PerformerType.USER,
        is_completed=True,
    )
    substitute_group = create_test_group(
        account=account,
        users=[starter],
        type_=UserGroupType.PERSONAL,
    )
    TaskPerformer.objects.create(
        task=task,
        group=substitute_group,
        type=PerformerType.GROUP,
    )
    next_task = workflow.tasks.get(number=2)
    current_date = timezone.now()
    timezone_mock = mocker.patch(
        target='src.processes.services.workflow_action.timezone',
    )
    timezone_mock.now.return_value = current_date
    after_create_actions_mock = mocker.patch(
        target='src.processes.services.events.'
        'WorkflowEventService._after_create_actions',
    )
    send_task_completed_websocket_mock = mocker.patch(
        target='src.processes.services.workflow_action.'
        'send_task_completed_websocket.delay',
    )
    send_task_completed_notification_mock = mocker.patch(
        target='src.processes.services.workflow_action.'
        'send_task_completed_notification.delay',
    )
    send_new_task_notification_mock = mocker.patch(
        target='src.processes.services.workflow_action.'
        'send_new_task_notification.delay',
    )
    send_new_task_websocket_mock = mocker.patch(
        target='src.processes.services.workflow_action.'
        'send_new_task_websocket.delay',
    )
    reassign_restricted_permissions_for_task_mock = mocker.patch(
        target='src.processes.services.workflow_action.'
        'reassign_restricted_permissions_for_task',
    )
    service = WorkflowActionService(
        user=owner,
        workflow=workflow,
    )

    # act
    result = service.skip_delegated_task_for_starter(
        task=task,
        absent_user=owner,
    )

    # assert
    task.refresh_from_db()
    next_task.refresh_from_db()
    workflow.refresh_from_db()
    assert result is False
    assert task.status == TaskStatus.COMPLETED
    assert task.date_completed == current_date
    assert next_task.status == TaskStatus.DELAYED
    assert next_task.date_started is None
    assert next_task.get_active_delay().start_date == current_date
    assert workflow.status == WorkflowStatus.DELAYED
    assert workflow.date_completed is None
    assert not workflow.tasks.active().exists()
    delay_event = WorkflowEvent.objects.get(
        task=next_task,
        type=WorkflowEventType.TASK_DELAY,
    )
    after_create_actions_mock.assert_called_once_with(delay_event)
    assert send_task_completed_websocket_mock.call_count == 2
    send_task_completed_websocket_mock.assert_has_calls(
        [
            mocker.call(
                task_id=task.id,
                recipients=[
                    (owner.id, owner.email),
                    (starter.id, starter.email),
                ],
                account_id=account.id,
            ),
            mocker.call(
                task_id=task.id,
                recipients=[],
                account_id=account.id,
            ),
        ],
    )
    send_task_completed_notification_mock.assert_not_called()
    send_new_task_notification_mock.assert_not_called()
    send_new_task_websocket_mock.assert_not_called()
    reassign_restricted_permissions_for_task_mock.assert_called_once_with(
        task=next_task,
        user=owner,
    )
    assert timezone_mock.now.call_count == 5
    timezone_mock.now.assert_has_calls(
        [
            mocker.call(),
            mocker.call(),
            mocker.call(),
            mocker.call(),
            mocker.call(),
        ],
    )


@pytest.mark.parametrize('performer_type', (
    PerformerType.USER,
    PerformerType.GROUP,
))
@pytest.mark.parametrize('absence_status', (
    AbsenceStatus.VACATION,
    AbsenceStatus.SICK_LEAVE,
))
def test_return_to__starter_substitute__delegation_restored(
    mocker: MockerFixture,
    performer_type: str,
    absence_status: AbsenceStatus.LITERALS,
):

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    starter = create_test_admin(account=account)
    other_user = create_test_not_admin(account=account)
    template = create_test_template(
        user=owner,
        tasks_count=1,
        is_active=True,
    )
    task_template = template.tasks.get(number=1)
    task_template.skip_for_starter = True
    task_template.require_completion_by_all = True
    task_template.save(
        update_fields=['skip_for_starter', 'require_completion_by_all'],
    )
    if performer_type == PerformerType.USER:
        task_template.add_raw_performer(user=other_user)
    else:
        task_template.delete_raw_performers()
        group = create_test_group(
            account=account,
            users=[owner, other_user],
        )
        task_template.add_raw_performer(
            group=group,
            performer_type=performer_type,
        )
    workflow = create_test_workflow(
        user=starter,
        template=template,
        active_task_number=2,
        status=WorkflowStatus.DONE,
    )
    task = workflow.tasks.get(number=1)
    substitute_group = create_test_group(
        account=account,
        name='Substitutes',
        users=[starter],
        type_=UserGroupType.PERSONAL,
    )
    UserVacation.objects.create(
        account=account,
        user=owner,
        substitute_group=substitute_group,
        absence_status=absence_status,
    )
    substitute_performer = TaskPerformer.objects.create(
        task=task,
        group=substitute_group,
        type=PerformerType.GROUP,
        is_completed=True,
    )
    TaskPerformer.objects.create(
        task=task,
        user=starter,
        type=PerformerType.GROUP_USER,
        is_completed=True,
    )
    task_data = task.get_data_for_list()
    current_date = timezone.now()
    timezone_mock = mocker.patch(
        target='src.processes.services.workflow_action.timezone',
    )
    timezone_mock.now.return_value = current_date
    after_create_actions_mock = mocker.patch(
        target='src.processes.services.events.'
        'WorkflowEventService._after_create_actions',
    )
    workflow_returned_mock = mocker.patch(
        target='src.processes.services.workflow_action.'
        'AnalyticService.workflow_returned',
    )
    send_task_deleted_notification_mock = mocker.patch(
        target='src.processes.services.workflow_action.'
        'send_task_deleted_notification.delay',
    )
    send_new_task_notification_mock = mocker.patch(
        target='src.processes.services.workflow_action.'
        'send_new_task_notification.delay',
    )
    send_new_task_websocket_mock = mocker.patch(
        target='src.processes.services.workflow_action.'
        'send_new_task_websocket.delay',
    )
    reassign_restricted_permissions_for_task_mock = mocker.patch(
        target='src.processes.services.workflow_action.'
        'reassign_restricted_permissions_for_task',
    )
    schedule_sync_workflow_attachment_permissions_mock = mocker.patch(
        target='src.processes.services.workflow_action.'
        'schedule_sync_workflow_attachment_permissions',
    )
    service = WorkflowActionService(
        user=owner,
        workflow=workflow,
    )

    # act
    service.return_to(
        revert_to_task=task,
    )

    # assert
    task.refresh_from_db()
    workflow.refresh_from_db()
    substitute_performer.refresh_from_db()
    assert task.status == TaskStatus.ACTIVE
    assert task.date_completed is None
    assert task.date_started == current_date
    assert workflow.status == WorkflowStatus.RUNNING
    assert workflow.date_completed is None
    assert substitute_performer.is_deleted is False
    assert substitute_performer.is_completed is False
    assert TaskPerformer.objects.get(
        task=task,
        user=owner,
        type=(
            PerformerType.USER if performer_type == PerformerType.USER
            else PerformerType.GROUP_USER
        ),
    ).is_completed is True
    assert TaskPerformer.objects.get(
        task=task,
        user=starter,
        type=PerformerType.GROUP_USER,
    ).is_completed is True
    assert task.can_be_completed(by_user=other_user) is True
    assert WorkflowActionService._get_incompleted_performers_users(
        task=task,
    ) == [{
        'id': other_user.id,
        'email': other_user.email,
        'type': UserType.USER,
        'is_completed': False,
        'is_new_tasks_subscriber': True,
        'is_complete_tasks_subscriber': True,
    }]
    returned_event = WorkflowEvent.objects.get(
        task=task,
        type=WorkflowEventType.REVERT,
    )
    started_event = WorkflowEvent.objects.get(
        task=task,
        type=WorkflowEventType.TASK_START,
    )
    assert after_create_actions_mock.call_count == 2
    after_create_actions_mock.assert_has_calls(
        [mocker.call(returned_event), mocker.call(started_event)],
    )
    workflow_returned_mock.assert_called_once_with(
        user=owner,
        task=task,
        workflow=workflow,
        is_superuser=False,
        auth_type=AuthTokenType.USER,
    )
    send_task_deleted_notification_mock.assert_called_once_with(
        task_id=task.id,
        recipients=[
            (owner.id, owner.email),
            (starter.id, starter.email),
            (other_user.id, other_user.email),
        ],
        account_id=account.id,
        task_data=task_data,
    )
    send_new_task_notification_mock.assert_called_once_with(
        logging=account.log_api_requests,
        account_id=account.id,
        recipients=[(other_user.id, other_user.email, True)],
        task_id=task.id,
        task_name=task.name,
        task_data=task.get_data_for_list(),
        task_description=task.description,
        workflow_name=workflow.name,
        template_name=workflow.get_template_name(),
        workflow_starter_name=starter.name,
        workflow_starter_photo=starter.photo,
        due_date_timestamp=None,
        logo_lg=account.logo_lg,
        is_returned=True,
    )
    send_new_task_websocket_mock.assert_called_once_with(
        logging=account.log_api_requests,
        task_id=task.id,
        recipients=[(other_user.id, other_user.email, True)],
        account_id=account.id,
        task_data=task.get_data_for_list(),
    )
    reassign_restricted_permissions_for_task_mock.assert_called_once_with(
        task=task,
        user=owner,
    )
    schedule_sync_workflow_attachment_permissions_mock.assert_called_once_with(
        workflow.id,
    )
    assert timezone_mock.now.call_count == 3
    timezone_mock.now.assert_has_calls(
        [mocker.call(), mocker.call(), mocker.call()],
    )


@pytest.mark.parametrize('performer_type', (
    PerformerType.USER,
    PerformerType.GROUP,
))
@pytest.mark.parametrize('absence_status', (
    AbsenceStatus.VACATION,
    AbsenceStatus.SICK_LEAVE,
))
def test_revert__starter_substitute__delegation_restored(
    mocker: MockerFixture,
    performer_type: str,
    absence_status: AbsenceStatus.LITERALS,
):

    """ Return restores the starter substitute delegation """

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    starter = create_test_admin(account=account)
    other_user = create_test_not_admin(account=account)
    template = create_test_template(
        user=owner,
        tasks_count=2,
        is_active=True,
    )
    task_template = template.tasks.get(number=1)
    task_template.skip_for_starter = True
    task_template.require_completion_by_all = True
    task_template.save(
        update_fields=['skip_for_starter', 'require_completion_by_all'],
    )
    if performer_type == PerformerType.USER:
        task_template.add_raw_performer(user=other_user)
    else:
        task_template.delete_raw_performers()
        group = create_test_group(
            account=account,
            users=[owner, other_user],
        )
        task_template.add_raw_performer(
            group=group,
            performer_type=performer_type,
        )
    next_task_template = template.tasks.get(number=2)
    next_task_template.delete_raw_performers()
    next_task_template.add_raw_performer(user=other_user)
    workflow = create_test_workflow(
        user=starter,
        template=template,
        active_task_number=2,
        status=WorkflowStatus.RUNNING,
    )
    task = workflow.tasks.get(number=1)
    next_task = workflow.tasks.get(number=2)
    next_task_data = next_task.get_data_for_list()
    comment = 'Please check again'
    substitute_group = create_test_group(
        account=account,
        name='Substitutes',
        users=[starter],
        type_=UserGroupType.PERSONAL,
    )
    UserVacation.objects.create(
        account=account,
        user=owner,
        substitute_group=substitute_group,
        absence_status=absence_status,
    )
    substitute_performer = TaskPerformer.objects.create(
        task=task,
        group=substitute_group,
        type=PerformerType.GROUP,
        is_completed=True,
    )
    TaskPerformer.objects.create(
        task=task,
        user=starter,
        type=PerformerType.GROUP_USER,
        is_completed=True,
    )
    task_data = task.get_data_for_list()
    current_date = timezone.now()
    timezone_mock = mocker.patch(
        target='src.processes.services.workflow_action.timezone',
    )
    timezone_mock.now.return_value = current_date
    after_create_actions_mock = mocker.patch(
        target='src.processes.services.events.'
        'WorkflowEventService._after_create_actions',
    )
    task_returned_mock = mocker.patch(
        target='src.processes.services.workflow_action.'
        'AnalyticService.task_returned',
    )
    send_task_deleted_notification_mock = mocker.patch(
        target='src.processes.services.workflow_action.'
        'send_task_deleted_notification.delay',
    )
    send_new_task_notification_mock = mocker.patch(
        target='src.processes.services.workflow_action.'
        'send_new_task_notification.delay',
    )
    send_new_task_websocket_mock = mocker.patch(
        target='src.processes.services.workflow_action.'
        'send_new_task_websocket.delay',
    )
    reassign_restricted_permissions_for_task_mock = mocker.patch(
        target='src.processes.services.workflow_action.'
        'reassign_restricted_permissions_for_task',
    )
    schedule_sync_workflow_attachment_permissions_mock = mocker.patch(
        target='src.processes.services.workflow_action.'
        'schedule_sync_workflow_attachment_permissions',
    )
    delete_task_guest_cache_mock = mocker.patch(
        target='src.processes.services.workflow_action.'
        'GuestJWTAuthService.delete_task_guest_cache',
    )
    service = WorkflowActionService(
        user=other_user,
        workflow=workflow,
    )

    # act
    service.revert(
        comment=comment,
        revert_from_task=next_task,
    )

    # assert
    task.refresh_from_db()
    workflow.refresh_from_db()
    substitute_performer.refresh_from_db()
    assert task.status == TaskStatus.ACTIVE
    assert task.date_completed is None
    assert task.date_started == current_date
    assert workflow.status == WorkflowStatus.RUNNING
    assert workflow.date_completed is None
    assert substitute_performer.is_deleted is False
    assert substitute_performer.is_completed is False
    assert TaskPerformer.objects.get(
        task=task,
        user=owner,
        type=(
            PerformerType.USER if performer_type == PerformerType.USER
            else PerformerType.GROUP_USER
        ),
    ).is_completed is True
    assert TaskPerformer.objects.get(
        task=task,
        user=starter,
        type=PerformerType.GROUP_USER,
    ).is_completed is True
    assert task.can_be_completed(by_user=other_user) is True
    assert WorkflowActionService._get_incompleted_performers_users(
        task=task,
    ) == [{
        'id': other_user.id,
        'email': other_user.email,
        'type': UserType.USER,
        'is_completed': False,
        'is_new_tasks_subscriber': True,
        'is_complete_tasks_subscriber': True,
    }]
    next_task.refresh_from_db()
    assert next_task.status == TaskStatus.PENDING
    assert next_task.date_started is None
    delete_task_guest_cache_mock.assert_called_once_with(
        task_id=next_task.id,
    )
    returned_event = WorkflowEvent.objects.get(
        task=task,
        type=WorkflowEventType.TASK_REVERT,
    )
    started_event = WorkflowEvent.objects.get(
        task=task,
        type=WorkflowEventType.TASK_START,
    )
    assert after_create_actions_mock.call_count == 2
    after_create_actions_mock.assert_has_calls(
        [mocker.call(returned_event), mocker.call(started_event)],
    )
    task_returned_mock.assert_called_once_with(
        user=other_user,
        task=next_task,
        is_superuser=False,
        auth_type=AuthTokenType.USER,
    )
    assert send_task_deleted_notification_mock.call_count == 2
    send_task_deleted_notification_mock.assert_has_calls(
        [
            mocker.call(
                task_id=task.id,
                recipients=[
                    (owner.id, owner.email),
                    (starter.id, starter.email),
                    (other_user.id, other_user.email),
                ],
                account_id=account.id,
                task_data=task_data,
            ),
            mocker.call(
                task_id=next_task.id,
                recipients=[(other_user.id, other_user.email)],
                account_id=account.id,
                task_data=next_task_data,
            ),
        ],
        any_order=True,
    )
    send_new_task_notification_mock.assert_called_once_with(
        logging=account.log_api_requests,
        account_id=account.id,
        recipients=[(other_user.id, other_user.email, True)],
        task_id=task.id,
        task_name=task.name,
        task_data=task.get_data_for_list(),
        task_description=task.description,
        workflow_name=workflow.name,
        template_name=workflow.get_template_name(),
        workflow_starter_name=starter.name,
        workflow_starter_photo=starter.photo,
        due_date_timestamp=None,
        logo_lg=account.logo_lg,
        is_returned=True,
    )
    send_new_task_websocket_mock.assert_called_once_with(
        logging=account.log_api_requests,
        task_id=task.id,
        recipients=[(other_user.id, other_user.email, True)],
        account_id=account.id,
        task_data=task.get_data_for_list(),
    )
    reassign_restricted_permissions_for_task_mock.assert_called_once_with(
        task=task,
        user=other_user,
    )
    schedule_sync_workflow_attachment_permissions_mock.assert_called_once_with(
        workflow.id,
    )
    assert timezone_mock.now.call_count == 3
    timezone_mock.now.assert_has_calls(
        [mocker.call(), mocker.call(), mocker.call()],
    )


@pytest.mark.parametrize(
    'tasks_count, absence_status, with_delay',
    (
        (1, AbsenceStatus.VACATION, False),
        (2, AbsenceStatus.SICK_LEAVE, False),
        (2, AbsenceStatus.VACATION, True),
    ),
)
def test_force_resume_workflow__last_member_left__skip_and_advance(
    mocker: MockerFixture,
    tasks_count: int,
    absence_status: AbsenceStatus.LITERALS,
    with_delay: bool,
):

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    starter = create_test_admin(account=account)
    other_user = create_test_not_admin(account=account)
    group = create_test_group(
        account=account,
        users=[owner, other_user],
    )
    template = create_test_template(
        user=owner,
        tasks_count=tasks_count,
        with_delay=with_delay,
        is_active=True,
    )
    task_template = template.tasks.get(number=1)
    task_template.delete_raw_performers()
    task_template.add_raw_performer(
        group=group,
        performer_type=PerformerType.GROUP,
    )
    workflow = create_test_workflow(
        user=starter,
        template=template,
        status=WorkflowStatus.DELAYED,
    )
    task = workflow.tasks.get(number=1)
    task.skip_for_starter = True
    task.require_completion_by_all = True
    task.status = TaskStatus.DELAYED
    task.save(
        update_fields=[
            'skip_for_starter',
            'require_completion_by_all',
            'status',
        ],
    )
    delay = Delay.objects.create(
        task=task,
        workflow=workflow,
        duration=timedelta(hours=1),
        start_date=timezone.now(),
    )
    substitute_group = create_test_group(
        account=account,
        name='Substitutes',
        users=[starter],
        type_=UserGroupType.PERSONAL,
    )
    UserVacation.objects.create(
        user=owner,
        account=account,
        substitute_group=substitute_group,
        absence_status=absence_status,
    )
    TaskPerformer.objects.create(
        task=task,
        group=substitute_group,
        type=PerformerType.GROUP,
    )
    TaskPerformer.objects.create(
        task=task,
        user=owner,
        type=PerformerType.GROUP_USER,
        is_completed=True,
    )
    TaskPerformer.objects.create(
        task=task,
        user=starter,
        type=PerformerType.GROUP_USER,
        is_completed=True,
    )
    group.users.remove(other_user)
    after_create_actions_mock = mocker.patch(
        target='src.processes.services.events.'
        'WorkflowEventService._after_create_actions',
    )
    send_new_task_notification_mock = mocker.patch(
        target='src.processes.services.workflow_action.'
        'send_new_task_notification.delay',
    )
    send_new_task_websocket_mock = mocker.patch(
        target='src.processes.services.workflow_action.'
        'send_new_task_websocket.delay',
    )
    deactivate_task_guest_cache_mock = mocker.patch(
        target='src.processes.services.workflow_action.'
        'GuestJWTAuthService.deactivate_task_guest_cache',
    )
    schedule_sync_workflow_attachment_permissions_mock = mocker.patch(
        target='src.processes.services.workflow_action.'
        'schedule_sync_workflow_attachment_permissions',
    )
    reassign_restricted_permissions_for_task_mock = mocker.patch(
        target='src.processes.services.workflow_action.'
        'reassign_restricted_permissions_for_task',
    )
    send_resumed_workflow_notification_mock = mocker.patch(
        target='src.processes.services.workflow_action.'
        'send_resumed_workflow_notification.delay',
    )
    service = WorkflowActionService(
        user=owner,
        workflow=workflow,
    )

    # act
    service.force_resume_workflow()

    # assert
    task.refresh_from_db()
    workflow.refresh_from_db()
    delay.refresh_from_db()
    assert task.status == TaskStatus.SKIPPED
    assert delay.end_date is not None
    assert TaskPerformer.objects.get(
        task=task,
        user=owner,
        type=PerformerType.GROUP_USER,
    ).is_completed is True
    assert TaskPerformer.objects.get(
        task=task,
        user=starter,
        type=PerformerType.GROUP_USER,
    ).is_completed is True
    assert not WorkflowEvent.objects.filter(
        task=task,
        type=WorkflowEventType.TASK_START,
    ).exists()
    skip_event = WorkflowEvent.objects.get(
        task=task,
        type=WorkflowEventType.TASK_SKIP,
    )
    force_resume_event = WorkflowEvent.objects.get(
        workflow=workflow,
        type=WorkflowEventType.FORCE_RESUME,
    )
    send_resumed_workflow_notification_mock.assert_called_once_with(
        logging=account.log_api_requests,
        logo_lg=account.logo_lg,
        author_id=owner.id,
        account_id=account.id,
        task_id=task.id,
    )
    if tasks_count == 1:
        assert workflow.status == WorkflowStatus.DONE
        assert workflow.date_completed is not None
        ended_event = WorkflowEvent.objects.get(
            workflow=workflow,
            type=WorkflowEventType.ENDED,
        )
        assert after_create_actions_mock.call_count == 3
        after_create_actions_mock.assert_has_calls(
            [
                mocker.call(force_resume_event),
                mocker.call(skip_event),
                mocker.call(ended_event),
            ],
        )
        send_new_task_notification_mock.assert_not_called()
        send_new_task_websocket_mock.assert_not_called()
        deactivate_task_guest_cache_mock.assert_called_once_with(
            task_id=task.id,
        )
        schedule_sync_workflow_attachment_permissions_mock.assert_not_called()
        reassign_restricted_permissions_for_task_mock.assert_not_called()
    else:
        next_task = workflow.tasks.get(number=2)
        if with_delay:
            assert next_task.status == TaskStatus.DELAYED
            assert next_task.date_started is None
            assert next_task.get_active_delay().start_date is not None
            assert workflow.status == WorkflowStatus.DELAYED
        else:
            assert next_task.status == TaskStatus.ACTIVE
            assert next_task.date_started is not None
            assert workflow.status == WorkflowStatus.RUNNING
        assert workflow.date_completed is None
        next_event = WorkflowEvent.objects.get(
            task=next_task,
            type=(
                WorkflowEventType.TASK_DELAY if with_delay
                else WorkflowEventType.TASK_START
            ),
        )
        assert after_create_actions_mock.call_count == 3
        after_create_actions_mock.assert_has_calls(
            [
                mocker.call(force_resume_event),
                mocker.call(skip_event),
                mocker.call(next_event),
            ],
        )
        deactivate_task_guest_cache_mock.assert_not_called()
        if with_delay:
            send_new_task_notification_mock.assert_not_called()
            send_new_task_websocket_mock.assert_not_called()
            (
                schedule_sync_workflow_attachment_permissions_mock
                .assert_not_called()
            )
        else:
            send_new_task_notification_mock.assert_called_once_with(
                logging=account.log_api_requests,
                account_id=account.id,
                recipients=[(owner.id, owner.email, True)],
                task_id=next_task.id,
                task_name=next_task.name,
                task_data=next_task.get_data_for_list(),
                task_description=next_task.description,
                workflow_name=workflow.name,
                template_name=workflow.get_template_name(),
                workflow_starter_name=starter.name,
                workflow_starter_photo=starter.photo,
                due_date_timestamp=None,
                logo_lg=account.logo_lg,
                is_returned=False,
            )
            send_new_task_websocket_mock.assert_called_once_with(
                logging=account.log_api_requests,
                task_id=next_task.id,
                recipients=[(owner.id, owner.email, True)],
                account_id=account.id,
                task_data=next_task.get_data_for_list(),
            )
            (
                schedule_sync_workflow_attachment_permissions_mock
                .assert_called_once_with(workflow.id)
            )
        reassign_restricted_permissions_for_task_mock.assert_called_once_with(
            task=next_task,
            user=owner,
        )
