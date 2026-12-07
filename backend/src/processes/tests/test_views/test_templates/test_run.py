# ruff: noqa: UP031
from datetime import timedelta

import pytest
from zoneinfo import ZoneInfo
from django.utils import timezone
from django.test import override_settings

from src.accounts.enums import (
    BillingPlanType,
    SourceType,
)
from src.accounts.messages import MSG_A_0037
from src.accounts.services.user_invite import UserInviteService
from src.analysis.actions import WorkflowActions
from src.authentication.enums import AuthTokenType
from src.authentication.services.guest_auth import GuestJWTAuthService
from src.generics.messages import MSG_GE_0007
from src.processes.consts import WORKFLOW_NAME_LENGTH
from src.processes.enums import (
    ConditionAction,
    DirectlyStatus,
    DueDateRule,
    FieldType,
    OwnerRole,
    OwnerType,
    PerformerType,
    PredicateOperator,
    TaskStatus,
    WorkflowEventType,
    WorkflowStatus,
    LabelPosition,
    FieldSetLayout,
    FieldSetRuleOperator,
    FieldRuleOperator,
    FieldRuleType,
)
from src.processes.messages import workflow as messages
from src.processes.messages.fieldset import (
    MSG_FS_0002,
    MSG_FS_0003,
    MSG_FS_0017,
    MSG_FS_0018,
)
from src.processes.messages.workflow import (
    MSG_PW_0028,
    MSG_PW_0030,
    MSG_PW_0031,
    MSG_PW_0094,
)
from src.processes.models.templates.conditions import (
    ConditionTemplate,
    PredicateTemplate,
    RuleTemplate,
)
from src.processes.models.templates.fields import (
    FieldTemplate,
    FieldTemplateSelection,
    FieldTemplateRuleSet,
    FieldTemplateRuleGroupOr,
    FieldTemplateRuleGroupAnd,
)
from src.processes.models.templates.owner import TemplateOwner
from src.processes.models.templates.raw_due_date import RawDueDateTemplate
from src.processes.models.templates.template import Template
from src.processes.models.workflows.event import WorkflowEvent
from src.processes.models.workflows.fields import TaskField
from src.processes.models.workflows.kickoff import KickoffValue
from src.processes.models.workflows.task import TaskPerformer
from src.processes.models.workflows.workflow import Workflow
from src.processes.serializers.workflows.events import (
    TaskEventJsonSerializer,
)
from src.processes.services.templates.integrations import (
    TemplateIntegrationsService,
)
from src.processes.services.workflow_action import (
    WorkflowActionService,
)
from src.processes.services.workflows.workflow import (
    WorkflowService,
)
from src.processes.tests.fixtures import (
    create_test_account,
    create_test_admin,
    create_test_dataset,
    create_test_fieldset_template,
    create_test_group,
    create_test_guest,
    create_test_not_admin,
    create_test_owner,
    create_test_template,
    create_test_user,
    create_test_workflow,
    create_wf_completed_webhook,
    create_wf_created_webhook,
    create_test_shared_fieldset,
    create_test_field_show_ruleset,
)
from src.utils.dates import date_format
from src.utils.validation import ErrorCode


pytestmark = pytest.mark.django_db


@override_settings(FILE_SERVICE_HOST_PATH='example.com/files')
def test_run__all__ok(api_client, mocker):
    # arrange
    webhook_payload = mocker.Mock()
    mocker.patch(
        'src.processes.models.workflows.workflow.Workflow'
        '.webhook_payload',
        return_value=webhook_payload,
    )
    mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    user = create_test_user()
    create_wf_created_webhook(user)
    finalizable = True
    template_name = 'Some template'
    is_active = True
    template = create_test_template(
        user=user,
        name=template_name,
        is_active=is_active,
        finalizable=finalizable,
    )
    kickoff_field = FieldTemplate.objects.create(
        name='User name',
        type=FieldType.STRING,
        is_required=True,
        kickoff=template.kickoff_instance,
        template=template,
        order=4,
        account=user.account,
    )
    kickoff_field_2 = FieldTemplate.objects.create(
        name='User url',
        type=FieldType.URL,
        is_required=False,
        kickoff=template.kickoff_instance,
        template=template,
        order=3,
        account=user.account,
    )
    kickoff_field_3 = FieldTemplate.objects.create(
        name='User date',
        type=FieldType.DATE,
        is_required=False,
        kickoff=template.kickoff_instance,
        template=template,
        order=2,
        account=user.account,
    )
    kickoff_field_4 = FieldTemplate.objects.create(
        name='User file',
        type=FieldType.FILE,
        is_required=False,
        kickoff=template.kickoff_instance,
        template=template,
        order=1,
        account=user.account,
    )
    kickoff_field_5 = FieldTemplate.objects.create(
        name='Checkbox',
        type=FieldType.CHECKBOX,
        is_required=False,
        kickoff=template.kickoff_instance,
        template=template,
        order=0,
        account=user.account,
    )
    selection_1 = FieldTemplateSelection.objects.create(
        value='selection 1',
        field_template=kickoff_field_5,
        template=template,
    )
    selection_2 = FieldTemplateSelection.objects.create(
        value='selection 2',
        field_template=kickoff_field_5,
        template=template,
    )
    task = template.tasks.order_by('number').first()
    task.name = 'Test name {{ %s }}' % kickoff_field.api_name
    task.description = (
        '{{%s}}His name is... {{%s}} {{%s}} link {{%s}}.{{%s}}' %
        (
            kickoff_field_2.api_name,
            kickoff_field.api_name,
            kickoff_field_3.api_name,
            kickoff_field_4.api_name,
            kickoff_field_5.api_name,
        )
    )
    task.save()
    output_field = FieldTemplate.objects.create(
        type=FieldType.TEXT,
        name='Past name',
        description='Last description',
        task=task,
        template=template,
        account=user.account,
    )
    task_2 = template.tasks.order_by('number')[1]
    task_2_description_template = (
        '{{%s}}His name is... {{%s}}!!!' %
        (
            output_field.api_name,
            kickoff_field.api_name,
        )
    )
    task_2.description = task_2_description_template
    task_2.save()
    due_date = timezone.now() + timedelta(days=1)
    due_date_tsp = due_date.timestamp()
    analytics_mock = mocker.patch(
        'src.analysis.services.AnalyticService.'
        'workflows_started',
    )
    send_workflow_started_webhook_mock = mocker.patch(
        'src.processes.tasks.webhooks.'
        'send_workflow_started_webhook.delay',
    )
    workflow_name = 'Test name'
    api_client.token_authenticate(user)

    # act
    response = api_client.post(
        path=f'/templates/{template.id}/run',
        data={
            'is_urgent': True,
            'name': workflow_name,
            'due_date_tsp': due_date_tsp,
            'kickoff': {
                kickoff_field.api_name: 'JOHN CENA',
                kickoff_field_2.api_name: None,
                kickoff_field_3.api_name: 6351521536,
                kickoff_field_4.api_name: [
                    '[first_file.txt]'
                    '(https://example.com/files/first_template_file)',
                    '[second_file.txt]'
                    '(https://example.com/files/sec_template_file)',
                ],
                kickoff_field_5.api_name: [
                    str(selection_1.value),
                    str(selection_2.value),
                ],
            },
        },
    )

    # assert
    assert response.status_code == 200
    data = response.data
    workflow = Workflow.objects.get(id=data['id'])
    assert data['id'] == workflow.id
    assert data['name'] == workflow_name
    assert data['description'] == 'Test desc'
    assert data['date_created_tsp'] == workflow.date_created.timestamp()
    assert data['date_completed_tsp'] is None
    assert data['due_date_tsp'] == due_date.timestamp()
    assert data['is_external'] is False
    assert data['is_urgent'] is True
    assert data['finalizable'] == finalizable
    assert data['is_legacy_template'] is False
    assert data['legacy_template_name'] is None
    assert data['status'] == WorkflowStatus.RUNNING
    assert data['workflow_starter'] == user.id
    assert data['ancestor_task_id'] is None

    assert data['template']['id'] == template.id
    assert data['template']['name'] == template_name
    assert data['template']['is_active'] == is_active
    assert data['owners'] == [user.id]
    assert data['template']['wf_name_template'] is None

    task_data = data['tasks'][0]
    task = workflow.tasks.get(number=1)
    assert task_data['id'] == task.id
    assert task_data['number'] == 1
    assert task_data['name'] == 'Test name JOHN CENA'
    assert task_data['delay'] is None
    assert task_data['due_date_tsp'] is None
    assert task_data['date_started_tsp'] == task.date_started.timestamp()
    assert task_data['performers'] == [
        {
            'source_id': user.id,
            'type': 'user',
            'is_completed': False,
            'date_completed_tsp': None,
        },
    ]
    assert task_data['checklists_total'] == 0
    assert task_data['checklists_marked'] == 0

    kickoff = workflow.kickoff_instance
    assert data['kickoff']['id'] == kickoff.id
    assert len(data['kickoff']['output']) == 5
    kickoff_field_data = data['kickoff']['output'][0]
    assert kickoff_field_data['id']
    assert kickoff_field_data['type'] == kickoff_field.type
    assert kickoff_field_data['api_name'] == kickoff_field.api_name
    assert kickoff_field_data['name'] == kickoff_field.name
    assert kickoff_field_data['value'] == 'JOHN CENA'
    assert kickoff_field_data['user_id'] is None
    assert kickoff_field_data['selections'] == []

    kickoff_field_4_data = data['kickoff']['output'][3]
    # Check that file field contains Markdown formatted value
    expected_markdown = (
        '[first_file.txt](https://example.com/files/first_template_file), '
        '[second_file.txt](https://example.com/files/sec_template_file)'
    )
    assert kickoff_field_4_data['markdown_value'] == expected_markdown
    assert kickoff_field_4_data['clear_value'] == (
        'https://example.com/files/first_template_file, '
        'https://example.com/files/sec_template_file'
    )
    assert kickoff_field_4_data['value'] == (
        'https://example.com/files/first_template_file, '
        'https://example.com/files/sec_template_file'
    )

    kickoff_field_5_data = data['kickoff']['output'][4]
    assert len(kickoff_field_5_data['selections']) == 2
    assert kickoff_field_5_data['selections'][0] == selection_1.value
    assert data['id'] == workflow.id
    assert data['tasks'][0]['performers'] == [
        {
            'source_id': user.id,
            'type': 'user',
            'is_completed': False,
            'date_completed_tsp': None,
        },
    ]

    # Check created workflow
    assert workflow.name == workflow_name
    assert workflow.due_date == due_date
    task_1 = workflow.tasks.get(number=1)
    assert task_1.name == 'Test name JOHN CENA'
    expected_file_markdown = (
        '[first_file.txt]'
        '(https://example.com/files/first_template_file), '
        '[second_file.txt]'
        '(https://example.com/files/sec_template_file)'
    )
    assert task_1.description == (
        'His name is... JOHN CENA '
        'Apr 09, 2171, 11:32PM link '
        f'{expected_file_markdown}.'
        'selection 1, selection 2'
    )
    assert task_1.description_template == (
        '{{%s}}His name is... {{%s}} {{%s}} link {{%s}}.{{%s}}' %
        (
            kickoff_field_2.api_name,
            kickoff_field.api_name,
            kickoff_field_3.api_name,
            kickoff_field_4.api_name,
            kickoff_field_5.api_name,
        )
    )

    task_2 = workflow.tasks.order_by('number')[1]
    assert task_2.description == task_2_description_template
    assert task_2.description_template == (
        task_2_description_template
    )

    kickoff_value = KickoffValue.objects.get(workflow=workflow)
    assert kickoff_value.output.count() == 5
    kv_selections = kickoff_value.output.get(
        api_name=kickoff_field_5.api_name,
    ).selections

    kv_selection_1 = kv_selections.get(api_name=selection_1.api_name)
    kv_selection_2 = kv_selections.get(api_name=selection_2.api_name)
    assert kv_selection_1.value == selection_1.value
    assert kv_selection_2.value == selection_2.value

    analytics_mock.assert_called_once_with(
        workflow=workflow,
        auth_type=AuthTokenType.USER,
        is_superuser=False,
        user=user,
    )
    send_workflow_started_webhook_mock.assert_called_once_with(
        user_id=user.id,
        account_id=user.account_id,
        payload=webhook_payload,
    )


def test_run__field_with_dataset__ok(api_client, mocker):

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    create_wf_created_webhook(user)

    dataset = create_test_dataset(account=account, items_count=1)
    dataset_item = dataset.items.get(order=1)
    template = create_test_template(user=user, tasks_count=1, is_active=True)
    field = FieldTemplate.objects.create(
        name='Checkbox',
        type=FieldType.CHECKBOX,
        kickoff=template.kickoff_instance,
        template=template,
        account=account,
        dataset=dataset,
    )

    analytics_mock = mocker.patch(
        'src.analysis.services.AnalyticService.'
        'workflows_started',
    )
    send_workflow_started_webhook_mock = mocker.patch(
        'src.processes.tasks.webhooks.'
        'send_workflow_started_webhook.delay',
    )
    webhook_payload = mocker.Mock()
    mocker.patch(
        'src.processes.models.workflows.workflow.Workflow'
        '.webhook_payload',
        return_value=webhook_payload,
    )
    mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    api_client.token_authenticate(user)

    # act
    response = api_client.post(
        path=f'/templates/{template.id}/run',
        data={
            'kickoff': {
                field.api_name: [dataset_item.value],
            },
        },
    )

    # assert
    assert response.status_code == 200
    data = response.data
    workflow = Workflow.objects.get(id=data['id'])
    assert data['id'] == workflow.id

    kickoff_field_data = data['kickoff']['output'][0]
    assert kickoff_field_data['id']
    assert kickoff_field_data['type'] == FieldType.CHECKBOX
    assert kickoff_field_data['api_name'] == field.api_name
    assert kickoff_field_data['name'] == field.name
    assert kickoff_field_data['value'] == dataset_item.value
    assert kickoff_field_data['selections'] == [dataset_item.value]

    analytics_mock.assert_called_once_with(
        workflow=workflow,
        auth_type=AuthTokenType.USER,
        is_superuser=False,
        user=user,
    )
    send_workflow_started_webhook_mock.assert_called_once_with(
        user_id=user.id,
        account_id=user.account_id,
        payload=webhook_payload,
    )


def test_run__task_due_date__ok(mocker, api_client):

    # arrange

    mocker.patch(
        'src.notifications.tasks'
        '.send_new_task_notification.delay',
    )
    mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.sub_workflow_run_event',
    )
    user = create_test_user()
    api_client.token_authenticate(user)
    template = create_test_template(
        user=user,
        is_active=True,
        tasks_count=1,
    )
    template_task = template.tasks.first()
    RawDueDateTemplate.objects.create(
        task=template_task,
        template=template,
        duration=timedelta(hours=24),
        duration_months=0,
        rule=DueDateRule.AFTER_TASK_STARTED,
        source_id=template_task.api_name,
    )
    mocker.patch(
        'src.analysis.services.AnalyticService.'
        'workflows_started',
    )
    mocker.patch(
        'src.processes.services.templates.'
        'integrations.TemplateIntegrationsService.api_request',
    )

    # act
    response = api_client.post(f'/templates/{template.id}/run')

    # assert
    assert response.status_code == 200
    data = response.data
    workflow = Workflow.objects.get(id=response.data['id'])
    task = workflow.tasks.get(number=1)
    task_due_date = task.date_first_started + timedelta(hours=24)
    assert data['tasks'][0]['due_date_tsp'] == task_due_date.timestamp()
    assert task.due_date == task_due_date


def test_run__task_description_with_markdown__ok(
    mocker,
    api_client,
):

    # arrange

    mocker.patch(
        'src.notifications.tasks'
        '.send_new_task_notification.delay',
    )
    mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    user = create_test_user()
    api_client.token_authenticate(user)
    template = create_test_template(
        user=user,
        is_active=True,
        tasks_count=1,
    )
    field = FieldTemplate.objects.create(
        name='Text',
        type=FieldType.TEXT,
        is_required=False,
        kickoff=template.kickoff_instance,
        template=template,
        account=user.account,
    )
    task_template = template.tasks.get(number=1)
    task_template.description = '**Bold {{ %s }} text**' % field.api_name
    task_template.save()
    mocker.patch(
        'src.analysis.services.AnalyticService.'
        'workflows_started',
    )
    mocker.patch(
        'src.processes.services.templates.'
        'integrations.TemplateIntegrationsService.api_request',
    )

    # act
    response = api_client.post(
        path=f'/templates/{template.id}/run',
        data={
            'kickoff': {
                field.api_name: 'some **[file.here](http://google.com/) val**',
            },
        },
    )

    # assert
    assert response.status_code == 200
    workflow = Workflow.objects.get(id=response.data['id'])
    task = workflow.tasks.get(number=1)
    assert task.description == (
        '**Bold some **[file.here](http://google.com/) val** text**'
    )
    assert task.clear_description == 'Bold some file.here val text'


def test_run__not_required_task_field__ok(mocker, api_client):

    # arrange
    mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    user = create_test_user()
    template = create_test_template(
        user=user,
        is_active=True,
    )
    task_1 = template.tasks.get(number=1)
    field_template = FieldTemplate.objects.create(
        task=task_1,
        name='String field',
        description='Pass here some string',
        is_required=False,
        type=FieldType.STRING,
        template=template,
        account=user.account,
    )
    api_client.token_authenticate(user)

    # act
    response = api_client.post(f'/templates/{template.id}/run')
    assert response.status_code == 200

    workflow = Workflow.objects.get(id=response.data['id'])
    task = workflow.tasks.get(number=1)
    field = task.output.first()
    assert field.workflow_id == workflow.id
    assert field.name == field_template.name
    assert field.type == field_template.type
    assert field.description == field_template.description
    assert field.is_required is False
    assert field.is_hidden is False
    assert field.value == ''


def test_run_empty_name__ok(mocker, api_client):

    # arrange
    mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    mocker.patch(
        'src.analysis.services.AnalyticService.'
        'workflows_started',
    )
    user = create_test_user()
    template = create_test_template(
        user=user,
        is_active=True,
    )
    date = timezone.datetime(
        year=2024,
        month=8,
        day=28,
        hour=10,
        minute=41,
        tzinfo=ZoneInfo('UTC'),
    )
    mocker.patch('django.utils.timezone.now', return_value=date)

    api_client.token_authenticate(user)

    # act
    response = api_client.post(f'/templates/{template.id}/run')

    # assert
    assert response.status_code == 200
    workflow = Workflow.objects.get(id=response.data['id'])
    formatted_date = 'Aug 28, 2024, 10:41AM'
    default_workflow_name = f'{formatted_date} — {template.name}'
    assert response.data['name'] == default_workflow_name
    assert workflow.name == default_workflow_name


def test_run__users_overlimit__permission_denied(mocker, api_client):

    # arrange
    mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    account = create_test_account(plan=BillingPlanType.PREMIUM)
    user = create_test_user(account=account)
    account.active_users = account.max_users + 1
    account.save()
    template = create_test_template(
        user=user,
        is_active=True,
    )
    api_client.token_authenticate(user)

    # act
    response = api_client.post(f'/templates/{template.id}/run')

    # assert
    assert response.status_code == 403
    assert response.data['detail'] == MSG_A_0037


def test_run__performer_type_field_not_reused__ok(mocker, api_client):

    # arrange
    mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    user1 = create_test_user()
    user2 = create_test_user(
        account=user1.account,
        email="user2@pneumatic.app",
    )
    api_client.token_authenticate(user1)
    template = create_test_template(
        user=user1,
        tasks_count=1,
        is_active=True,
    )
    field_template = FieldTemplate.objects.create(
        name='Performer',
        is_required=True,
        type=FieldType.USER,
        kickoff=template.kickoff_instance,
        template=template,
        account=user1.account,
    )
    template.tasks.first().delete_raw_performers()
    template.tasks.first().add_raw_performer(
        performer_type=PerformerType.FIELD,
        field=field_template,
    )

    # act
    api_client.post(
        f'/templates/{template.id}/run',
        data={
            'name': 'Test name',
            'kickoff': {
                field_template.api_name: user1.email,
            },
        },
    )
    api_client.post(
        f'/templates/{template.id}/run',
        data={
            'name': 'Test name',
            'kickoff': {
                field_template.api_name: user2.email,
            },
        },
    )
    template.refresh_from_db()
    workflows = template.workflows.order_by('date_created')
    workflow1 = workflows.first()
    workflow2 = workflows.last()

    # assert
    assert len(workflows) == 2
    performers1 = workflow1.tasks.first().performers
    assert performers1.count() == 1
    assert performers1.first().id == user1.id
    performers2 = workflow2.tasks.first().performers
    assert performers2.count() == 1
    assert performers2.first().id == user2.id


def test_run__create_fields__ok(mocker, api_client):

    # arrange
    mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    user = create_test_user()
    api_client.token_authenticate(user)

    template = create_test_template(
        user=user,
        is_active=True,
    )

    FieldTemplate.objects.create(
        name='Task performer',
        type=FieldType.USER,
        is_required=True,
        task=template.tasks.first(),
        template=template,
        account=user.account,
    )

    # act
    response = api_client.post(
        f'/templates/{template.id}/run',
        data={
            'name': 'test workflow',
        },
    )
    # assert
    assert response.status_code == 200
    workflow = Workflow.objects.get(id=response.data['id'])
    task_1 = workflow.tasks.get(number=1)
    assert task_1.output.count() == 1


def test_run__skip_task_condition_by_two_predicates__ok(api_client, mocker):

    # arrange
    mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    user = create_test_user()
    api_client.token_authenticate(user)

    template = create_test_template(
        user=user,
        is_active=True,
    )
    kickoff_field = FieldTemplate.objects.create(
        name='User name',
        type=FieldType.STRING,
        is_required=True,
        kickoff=template.kickoff_instance,
        template=template,
        account=user.account,
    )
    second_kickoff_field = FieldTemplate.objects.create(
        name='Second name',
        type=FieldType.STRING,
        is_required=True,
        kickoff=template.kickoff_instance,
        template=template,
        account=user.account,
    )
    template_task_1 = template.tasks.get(number=1)
    condition_template = ConditionTemplate.objects.create(
        task=template_task_1,
        action=ConditionAction.SKIP_TASK,
        order=0,
        template=template,
    )
    rule = RuleTemplate.objects.create(
        condition=condition_template,
        template=template,
    )
    PredicateTemplate.objects.create(
        rule=rule,
        operator=PredicateOperator.EQUAL,
        field_type=FieldType.STRING,
        field=kickoff_field.api_name,
        value='123',
        template=template,
    )
    PredicateTemplate.objects.create(
        rule=rule,
        operator=PredicateOperator.EQUAL,
        field_type=FieldType.STRING,
        field=second_kickoff_field.api_name,
        value='456',
        template=template,
    )

    send_new_task_notification_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'send_new_task_notification.delay',
    )

    # act
    response = api_client.post(
        f'/templates/{template.id}/run',
        data={
            'name': 'test workflow',
            'kickoff': {
                kickoff_field.api_name: '123',
                second_kickoff_field.api_name: '456',
            },
        },
    )

    # assert
    assert response.status_code == 200
    workflow = Workflow.objects.get(id=response.data['id'])
    task_1 = workflow.tasks.get(number=1)
    task_2 = workflow.tasks.get(number=2)
    assert task_1.is_skipped
    assert task_2.is_active
    send_new_task_notification_mock.assert_called_once()


def test_run__conditions_end_workflow_and_skip_task__has_higher_priority(
    api_client,
    mocker,
):

    # arrange
    mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    user = create_test_user()
    api_client.token_authenticate(user)

    template = create_test_template(
        user=user,
        is_active=True,
        tasks_count=2,
    )
    kickoff_field = FieldTemplate.objects.create(
        name='Condition field',
        type=FieldType.STRING,
        is_required=True,
        kickoff=template.kickoff_instance,
        template=template,
        account=user.account,
    )
    template_task_1 = template.tasks.get(number=1)
    condition_template = ConditionTemplate.objects.create(
        task=template_task_1,
        action=ConditionAction.SKIP_TASK,
        order=0,
        template=template,
    )
    rule = RuleTemplate.objects.create(
        condition=condition_template,
        template=template,
    )
    PredicateTemplate.objects.create(
        rule=rule,
        operator=PredicateOperator.EQUAL,
        field_type=FieldType.STRING,
        field=kickoff_field.api_name,
        value='skip or end',
        template=template,
    )

    condition_template_2 = ConditionTemplate.objects.create(
        task=template_task_1,
        action=ConditionAction.END_WORKFLOW,
        order=1,
        template=template,
    )
    rule_2 = RuleTemplate.objects.create(
        condition=condition_template_2,
        template=template,
    )
    PredicateTemplate.objects.create(
        rule=rule_2,
        operator=PredicateOperator.EQUAL,
        field_type=FieldType.STRING,
        field=kickoff_field.api_name,
        value='skip or end',
        template=template,
    )

    send_new_task_notification_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'send_new_task_notification.delay',
    )

    # act
    response = api_client.post(
        f'/templates/{template.id}/run',
        data={
            'kickoff': {
                kickoff_field.api_name: 'skip or end',
            },
        },
    )

    # assert
    assert response.status_code == 200
    workflow = Workflow.objects.get(id=response.data['id'])
    task_1 = workflow.tasks.get(number=1)
    task_2 = workflow.tasks.get(number=2)
    assert workflow.status == WorkflowStatus.DONE
    assert task_1.is_pending
    assert task_2.is_pending
    send_new_task_notification_mock.assert_not_called()


def test_run__skip_task__fields_is_empty(api_client, mocker):

    """ More about the case in the https://trello.com/c/LxXWlXWl """

    # arrange
    mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    account = create_test_account(plan=BillingPlanType.PREMIUM)
    user = create_test_owner(account=account)
    api_client.token_authenticate(user)

    template = create_test_template(
        user=user,
        is_active=True,
        tasks_count=2,
    )
    template_task_1 = template.tasks.get(number=1)

    skip_field_api_name = 'skip-field'
    skip_selection_value = 'skip value'

    skip_field = FieldTemplate.objects.create(
        order=1,
        name='Skip first task',
        type=FieldType.CHECKBOX,
        kickoff=template.kickoff_instance,
        template=template,
        api_name=skip_field_api_name,
        account=account,
    )
    FieldTemplateSelection.objects.create(
        value=skip_selection_value,
        field_template=skip_field,
        template=template,
    )

    condition_template = ConditionTemplate.objects.create(
        task=template_task_1,
        action=ConditionAction.SKIP_TASK,
        order=0,
        template=template,
    )
    rule = RuleTemplate.objects.create(
        condition=condition_template,
        template=template,
    )
    PredicateTemplate.objects.create(
        rule=rule,
        operator=PredicateOperator.EQUAL,
        field_type=FieldType.CHECKBOX,
        field=skip_field_api_name,
        value=skip_selection_value,
        template=template,
    )

    # act
    response = api_client.post(
        f'/templates/{template.id}/run',
        data={
            'kickoff': {
                skip_field_api_name: [skip_selection_value],
            },
        },
    )
    workflow = Workflow.objects.get(id=response.data['id'])

    # assert
    assert response.status_code == 200
    assert workflow.tasks.get(number=1).is_skipped
    assert workflow.tasks.get(number=2).is_active


def test_skip_delayed_task__fields_is_empty(mocker, api_client):

    """ More about the case in the https://trello.com/c/LxXWlXWl """

    # arrange
    mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    account = create_test_account(plan=BillingPlanType.PREMIUM)
    user = create_test_user(account=account)
    api_client.token_authenticate(user)

    mocker.patch(
        'src.notifications.tasks'
        '.send_new_task_notification.delay',
    )
    mocker.patch(
        'src.processes.services.workflow_action.'
        'send_new_task_notification.delay',
    )

    skip_field_api_name = 'skip-field'
    skip_selection_api_name = 'skip-selection'
    api_name_file = 'file-field-1'
    api_name_url = 'url-field-1'
    api_name_str = 'str-field-1'
    api_name_text = 'text-field-1'
    api_name_checkbox = 'box-field-1'
    api_name_radio = 'radio-field-1'
    api_name_dropdown = 'drop-field-1'

    task_2_name = 'Second {{%s}}step' % api_name_str
    task_2_result_name = 'Second step'
    task_2_description = '{{%s}}{{%s}}{{%s}}{{%s}}{{%s}}{{%s}}{{%s}}' % (
        api_name_file,
        api_name_url,
        api_name_str,
        api_name_text,
        api_name_checkbox,
        api_name_radio,
        api_name_dropdown,
    )
    task_2_result_description = ''

    fields_data = [
        {
            'order': 1,
            'name': 'Attached file',
            'type': FieldType.FILE,
            'is_required': False,
            'api_name': api_name_file,
        },
        {
            'order': 2,
            'name': 'Attached URL',
            'type': FieldType.URL,
            'is_required': False,
            'api_name': api_name_url,
        },
        {
            'order': 3,
            'name': 'String field',
            'type': FieldType.STRING,
            'is_required': False,
            'api_name': api_name_str,
        },
        {
            'order': 4,
            'name': 'Text field',
            'type': FieldType.TEXT,
            'is_required': False,
            'api_name': api_name_text,
        },
        {
            'order': 5,
            'name': 'Checkbox field',
            'type': FieldType.CHECKBOX,
            'is_required': False,
            'api_name': api_name_checkbox,
            'selections': [
                {'value': 'First checkbox'},
                {'value': 'Second checkbox'},
            ],
        },
        {
            'order': 6,
            'name': 'Radio field',
            'type': FieldType.RADIO,
            'is_required': False,
            'api_name': api_name_radio,
            'selections': [
                {'value': 'First radio'},
                {'value': 'Second radio'},
            ],
        },
        {
            'order': 7,
            'type': FieldType.DROPDOWN,
            'name': 'Dropdown field',
            'is_required': False,
            'api_name': api_name_dropdown,
            'selections': [
                {'value': 'First selection'},
                {'value': 'Second selection'},
            ],
        },

    ]

    conditions_data = [
        {
            'order': 1,
            'action': 'skip_task',
            'api_name': 'condition-1',
            'rules': [
                {
                    'predicates': [
                        {
                            'field': skip_field_api_name,
                            'field_type': FieldType.CHECKBOX,
                            'operator': PredicateOperator.EQUAL,
                            'value': skip_selection_api_name,
                        },
                    ],
                },
            ],
        },
    ]

    response_create = api_client.post(
        path='/templates',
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
                        'order': 1,
                        'name': 'Skip first task',
                        'api_name': skip_field_api_name,
                        'type': FieldType.CHECKBOX,
                        'is_required': False,
                        'selections': [
                            {
                                'api_name': skip_selection_api_name,
                                'value': 'Click to skip first step',
                            },
                        ],
                    },
                ],
            },
            'tasks': [
                {
                    'number': 1,
                    'name': 'Skipped step',
                    'api_name': 'task-1',
                    'fields': fields_data,
                    'raw_performers': [
                        {
                            'type': PerformerType.USER,
                            'source_id': user.id,
                        },
                    ],
                    'conditions': conditions_data,
                },
                {
                    'number': 2,
                    'name': task_2_name,
                    'description': task_2_description,
                    'api_name': 'task-2',
                    'delay': '00:10:00',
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
    template = Template.objects.get(id=response_create.data['id'])
    selection = FieldTemplateSelection.objects.get(
        api_name=skip_selection_api_name,
    )
    response = api_client.post(
        f'/templates/{template.id}/run',
        data={
            'name': 'test workflow',
            'kickoff': {
                skip_field_api_name: [selection.value],
            },
        },
    )
    workflow = Workflow.objects.get(id=response.data['id'])
    service = WorkflowActionService(user=user, workflow=workflow)
    task_2 = workflow.tasks.get(number=2)

    # act
    service.resume_task(task_2)

    # assert
    assert response_create.status_code == 200
    assert response.status_code == 200
    assert task_2.status == TaskStatus.ACTIVE
    assert task_2.name == task_2_result_name
    assert task_2.description == task_2_result_description


def test_run__end_workflow_condition_true__end_workflow(api_client, mocker):

    # arrange
    webhook_payload = mocker.Mock()
    mocker.patch(
        'src.processes.models.workflows.workflow.Workflow'
        '.webhook_payload',
        return_value=webhook_payload,
    )
    send_workflow_started_webhook_mock = mocker.patch(
        'src.processes.tasks.webhooks.'
        'send_workflow_started_webhook.delay',
    )
    send_workflow_completed_webhook_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'send_workflow_completed_webhook.delay',
    )
    mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    user = create_test_user()
    create_wf_created_webhook(user)
    create_wf_completed_webhook(user)
    api_client.token_authenticate(user)

    template = create_test_template(
        user=user,
        is_active=True,
    )
    kickoff_field = FieldTemplate.objects.create(
        name='User name',
        type=FieldType.STRING,
        is_required=True,
        kickoff=template.kickoff_instance,
        template=template,
        account=user.account,
    )
    second_kickoff_field = FieldTemplate.objects.create(
        name='Second name',
        type=FieldType.STRING,
        is_required=True,
        kickoff=template.kickoff_instance,
        template=template,
        account=user.account,
    )

    condition_template = ConditionTemplate.objects.create(
        task=template.tasks.first(),
        action=ConditionAction.END_WORKFLOW,
        order=0,
        template=template,
    )
    rule_1 = RuleTemplate.objects.create(
        condition=condition_template,
        template=template,
    )
    PredicateTemplate.objects.create(
        rule=rule_1,
        operator=PredicateOperator.EQUAL,
        field_type=FieldType.STRING,
        field=kickoff_field.api_name,
        value='123',
        template=template,
    )
    PredicateTemplate.objects.create(
        rule=rule_1,
        operator=PredicateOperator.EQUAL,
        field_type=FieldType.STRING,
        field=second_kickoff_field.api_name,
        value='456',
        template=template,
    )

    # act
    response = api_client.post(
        f'/templates/{template.id}/run',
        data={
            'name': 'test workflow',
            'kickoff': {
                kickoff_field.api_name: '123',
                second_kickoff_field.api_name: '456',
            },
        },
    )

    # assert
    assert response.status_code == 200
    workflow = Workflow.objects.get(id=response.data['id'])
    assert workflow.status == WorkflowStatus.DONE
    send_workflow_started_webhook_mock.assert_called_once_with(
        user_id=user.id,
        account_id=user.account_id,
        payload=webhook_payload,
    )
    send_workflow_completed_webhook_mock.assert_called_once_with(
        user_id=user.id,
        account_id=user.account_id,
        payload=webhook_payload,
    )


def test_run__skip_task_condition_by_one_of_predicates__ok(
    api_client,
    mocker,
):

    # arrange
    mocker.patch(
        'src.processes.tasks.webhooks.'
        'send_workflow_started_webhook.delay',
    )
    mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    user = create_test_user()
    create_wf_created_webhook(user)
    api_client.token_authenticate(user)

    template = create_test_template(
        user=user,
        is_active=True,
    )
    template_task_1 = template.tasks.get(number=1)
    kickoff_field = FieldTemplate.objects.create(
        name='User name',
        type=FieldType.STRING,
        is_required=True,
        kickoff=template.kickoff_instance,
        template=template,
        account=user.account,
    )
    second_kickoff_field = FieldTemplate.objects.create(
        name='Second name',
        type=FieldType.STRING,
        is_required=True,
        kickoff=template.kickoff_instance,
        template=template,
        account=user.account,
    )

    condition_template = ConditionTemplate.objects.create(
        task=template_task_1,
        action=ConditionAction.SKIP_TASK,
        order=0,
        template=template,
    )
    rule_1 = RuleTemplate.objects.create(
        condition=condition_template,
        template=template,
    )
    PredicateTemplate.objects.create(
        rule=rule_1,
        operator=PredicateOperator.EQUAL,
        field_type=FieldType.STRING,
        field=kickoff_field.api_name,
        value='123',
        template=template,
    )
    rule_2 = RuleTemplate.objects.create(
        condition=condition_template,
        template=template,
    )
    PredicateTemplate.objects.create(
        rule=rule_2,
        operator=PredicateOperator.EQUAL,
        field_type=FieldType.STRING,
        field=second_kickoff_field.api_name,
        value='456',
        template=template,
    )

    # act
    response = api_client.post(
        f'/templates/{template.id}/run',
        data={
            'name': 'test workflow',
            'kickoff': {
                kickoff_field.api_name: '123',
                second_kickoff_field.api_name: 'invalid',
            },
        },
    )

    # assert
    assert response.status_code == 200
    workflow = Workflow.objects.get(id=response.data['id'])
    task_1 = workflow.tasks.get(number=1)
    task_2 = workflow.tasks.get(number=2)
    assert task_1.is_skipped
    assert task_2.is_active


def test_run__cancel_delay__ok(api_client, mocker):

    # arrange
    mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    user = create_test_user()
    api_client.token_authenticate(user)
    response = api_client.post(
        path='/templates',
        data={
            'name': 'Template',
            'description': 'Desc',
            'owners': [
                {
                    'type': OwnerType.USER,
                    'source_id': user.id,
                    'role': OwnerRole.OWNER,
                },
            ],
            'is_active': True,
            'finalizable': True,
            'kickoff': {
                'fields': [],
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
                {
                    'number': 2,
                    'name': 'Second step',
                    'delay': '10:00:00',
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
    template = Template.objects.get(id=response.data['id'])
    template_task_1 = template.tasks.get(number=1)
    template_task_2 = template.tasks.get(number=2)

    response = api_client.post(
        path=f'/templates/{template.id}/run',
        data={},
    )

    workflow = Workflow.objects.get(pk=response.data['id'])
    task = workflow.tasks.get(number=1)
    response_complete = api_client.post(f'/v2/tasks/{task.id}/complete')

    mocker.patch(
        'src.processes.services.templates.'
        'integrations.TemplateIntegrationsService.template_updated',
    )

    # act
    response = api_client.put(
        path=f'/templates/{template.id}',
        data={
            'name': 'Template',
            'description': 'Desc',
            'owners': [
                {
                    'type': OwnerType.USER,
                    'source_id': user.id,
                    'role': OwnerRole.OWNER,
                },
            ],
            'is_active': True,
            'finalizable': True,
            'kickoff': {
                'fields': [],
            },
            'tasks': [
                {
                    'id': template_task_1.id,
                    'number': 1,
                    'name': 'First step',
                    'api_name': template_task_1.api_name,
                    'raw_performers': [
                        {
                            'type': PerformerType.USER,
                            'source_id': user.id,
                        },
                    ],
                },
                {
                    'id': template_task_2.id,
                    'number': 2,
                    'name': 'Second step',
                    'api_name': template_task_2.api_name,
                    'raw_performers': [
                        {
                            'type': PerformerType.USER,
                            'source_id': user.id,
                        },
                    ],
                    'delay': '',
                },
            ],
        },
    )

    # assert
    assert response_complete.status_code == 200
    assert response.status_code == 200
    template_task_2.refresh_from_db()
    assert template_task_2.delay is None
    workflow.refresh_from_db()
    task2 = workflow.tasks.get(number=2)
    assert task2.get_active_delay() is None
    assert workflow.status == WorkflowStatus.RUNNING


@pytest.mark.parametrize(
    'value',
    [
        '192.168.0.1',
        'https://192.168.0.1',
        'https://192.168.0.1/templates?param=12;param2=',
        'https://my.pneumatic.app',
        'https://my.pneumatic.app/templates?param=12;param2=',
        'http://my.pneumatic.app',
        'my.pneumatic.app',
        'my.pneumatic.app/templates?param=12;param2=',
    ],
)
def test_run__type_url__ok(mocker, value, api_client):

    # arrange
    mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    user = create_test_user()
    api_client.token_authenticate(user)
    template = create_test_template(
        user=user,
        is_active=True,
    )
    field_template = FieldTemplate.objects.create(
        name='Absolute URL',
        type=FieldType.URL,
        is_required=True,
        kickoff=template.kickoff_instance,
        template=template,
        account=user.account,
    )

    # act
    response = api_client.post(
        path=f'/templates/{template.id}/run',
        data={
            'name': 'Test name',
            'kickoff': {
                field_template.api_name: value,
            },
        },
    )

    # assert
    assert response.status_code == 200
    workflow = Workflow.objects.get(id=response.data['id'])
    field = workflow.kickoff_instance.output.first()
    assert field.value == value


def test_run__type_number__ok(mocker, api_client):

    # arrange
    mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    user = create_test_user()
    api_client.token_authenticate(user)
    template = create_test_template(
        user=user,
        is_active=True,
    )
    field_template = FieldTemplate.objects.create(
        name='Price',
        type=FieldType.NUMBER,
        is_required=True,
        kickoff=template.kickoff_instance,
        template=template,
        account=user.account,
    )
    value = '30.01'

    # act
    response = api_client.post(
        path=f'/templates/{template.id}/run',
        data={
            'name': 'Test name',
            'kickoff': {
                field_template.api_name: value,
            },
        },
    )

    # assert
    assert response.status_code == 200
    workflow = Workflow.objects.get(id=response.data['id'])
    field = workflow.kickoff_instance.output.first()
    assert field.value == value


@pytest.mark.parametrize(
    'value',
    [
        'https://my.pneumatic.app/broken space/here',
        'my.pneumatic.app/broken space/here',
        'ssh://my.pneumatic.app',
        'my.pneumatic.app http://my.pneumatic.app',
        'relative/path/to',
        'relative/path',
        '/relative/path/',
        '://my.pneumatic.app',
    ],
)
def test_run__type_url_invalid_url__validation_error(
    mocker,
    value,
    api_client,
):
    # arrange
    workflow_run_event_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    user = create_test_user()
    api_client.token_authenticate(user)
    template = create_test_template(
        user=user,
        is_active=True,
    )
    field_template = FieldTemplate.objects.create(
        name='Absolute URL',
        type=FieldType.URL,
        is_required=True,
        kickoff=template.kickoff_instance,
        template=template,
        account=user.account,
    )

    # act
    response = api_client.post(
        path=f'/templates/{template.id}/run',
        data={
            'name': 'Test name',
            'kickoff': {
                field_template.api_name: value,
            },
        },
    )

    # assert
    assert response.status_code == 400
    workflow_run_event_mock.assert_not_called()


def test_run__skip_task_1_event__ok(
    mocker,
    api_client,
):
    # arrange
    mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    user = create_test_user()
    api_client.token_authenticate(user=user)
    template = create_test_template(
        user=user,
        is_active=True,
        tasks_count=2,
    )
    output_field = FieldTemplate.objects.create(
        type=FieldType.TEXT,
        name='Past name',
        description='Last description',
        kickoff=template.kickoff_instance,
        template=template,
        account=user.account,
    )
    task_template_1 = template.tasks.get(number=1)
    condition_template = ConditionTemplate.objects.create(
        task=task_template_1,
        action=ConditionAction.SKIP_TASK,
        order=0,
        template=template,
    )
    rule_1 = RuleTemplate.objects.create(
        condition=condition_template,
        template=template,
    )
    PredicateTemplate.objects.create(
        rule=rule_1,
        operator=PredicateOperator.EQUAL,
        field_type=FieldType.TEXT,
        field=output_field.api_name,
        value='JOHN CENA',
        template=template,
    )

    # act
    response = api_client.post(
        f'/templates/{template.id}/run',
        data={
            'kickoff': {
                output_field.api_name: 'JOHN CENA',
            },
        },
    )
    workflow = Workflow.objects.get(id=response.data['id'])

    # assert
    assert response.status_code == 200
    task_1 = workflow.tasks.get(number=1)
    assert task_1.is_skipped
    task_2 = workflow.tasks.get(number=2)
    assert task_2.is_active
    assert WorkflowEvent.objects.filter(
        workflow=workflow,
        account=user.account,
        type=WorkflowEventType.TASK_SKIP,
        task_json=TaskEventJsonSerializer(
            instance=task_1,
            context={
                'event_type': WorkflowEventType.TASK_SKIP,
            },
        ).data,
    ).count() == 1

    assert WorkflowEvent.objects.filter(
        workflow=workflow,
        account=user.account,
        type=WorkflowEventType.TASK_START,
        task_json=TaskEventJsonSerializer(
            instance=task_1,
            context={
                'event_type': WorkflowEventType.TASK_START,
            },
        ).data,
    ).count() == 0


@pytest.mark.parametrize('value', ('undefined', ['undefined']))
def test_run__field_type_radio_invalid__validation_error(
    mocker,
    value,
    api_client,
):

    # arrange
    workflow_run_event_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    user = create_test_user()
    api_client.token_authenticate(user)

    template = create_test_template(
        user=user,
        is_active=True,
        tasks_count=1,
    )

    field_template = FieldTemplate.objects.create(
        name='Radio',
        type=FieldType.RADIO,
        is_required=True,
        kickoff=template.kickoff_instance,
        template=template,
        account=user.account,
    )
    FieldTemplateSelection.objects.create(
        value='radio selection',
        field_template=field_template,
        template=template,
    )

    # act
    response = api_client.post(
        f'/templates/{template.id}/run',
        data={
            'name': 'test process',
            'kickoff': {
                field_template.api_name: value,
            },
        },
    )

    # assert
    assert response.status_code == 400
    assert response.data['code'] == ErrorCode.VALIDATION_ERROR
    assert response.data['message'] == MSG_PW_0028
    assert response.data['details']['api_name'] == field_template.api_name
    assert response.data['details']['reason'] == MSG_PW_0028
    workflow_run_event_mock.assert_not_called()


@pytest.mark.parametrize('value', ('undefined', ['undefined']))
def test_run__field_type_dropdown_invalid__validation_error(
    value,
    mocker,
    api_client,
):

    # arrange
    workflow_run_event_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    user = create_test_user()
    api_client.token_authenticate(user)

    template = create_test_template(
        user=user,
        is_active=True,
        tasks_count=1,
    )

    field_template = FieldTemplate.objects.create(
        name='Radio',
        type=FieldType.DROPDOWN,
        is_required=True,
        kickoff=template.kickoff_instance,
        template=template,
        account=user.account,
    )
    FieldTemplateSelection.objects.create(
        value='dropdown selection',
        field_template=field_template,
        template=template,
    )

    # act
    response = api_client.post(
        f'/templates/{template.id}/run',
        data={
            'name': 'test process',
            'kickoff': {
                field_template.api_name: value,
            },
        },
    )

    # assert
    assert response.status_code == 400
    assert response.data['code'] == ErrorCode.VALIDATION_ERROR
    assert response.data['message'] == MSG_PW_0028
    assert response.data['details']['reason'] == MSG_PW_0028
    assert response.data['details']['api_name'] == field_template.api_name
    workflow_run_event_mock.assert_not_called()


def test_run__field_type_checkbox_invalid__validation_error(
    mocker,
    api_client,
):

    # arrange
    value = [None]
    workflow_run_event_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    user = create_test_user()
    api_client.token_authenticate(user)

    template = create_test_template(
        user=user,
        is_active=True,
        tasks_count=1,
    )

    field_template = FieldTemplate.objects.create(
        name='Checkbox',
        type=FieldType.CHECKBOX,
        is_required=True,
        kickoff=template.kickoff_instance,
        template=template,
        account=user.account,
    )
    FieldTemplateSelection.objects.create(
        value='checkbox selection',
        field_template=field_template,
        template=template,
    )

    # act
    response = api_client.post(
        f'/templates/{template.id}/run',
        data={
            'name': 'test process',
            'kickoff': {
                field_template.api_name: value,
            },
        },
    )

    # assert
    assert response.status_code == 400
    assert response.data['code'] == ErrorCode.VALIDATION_ERROR
    assert response.data['message'] == MSG_PW_0030
    assert response.data['details']['reason'] == MSG_PW_0030
    assert response.data['details']['api_name'] == field_template.api_name
    workflow_run_event_mock.assert_not_called()


def test_run__field_type_checkbox_non_existent__validation_error(
    mocker,
    api_client,
):

    # arrange
    value = ['undefined']
    workflow_run_event_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    user = create_test_user()
    api_client.token_authenticate(user)

    template = create_test_template(
        user=user,
        is_active=True,
        tasks_count=1,
    )

    field_template = FieldTemplate.objects.create(
        name='Checkbox',
        type=FieldType.CHECKBOX,
        is_required=True,
        kickoff=template.kickoff_instance,
        template=template,
        account=user.account,
    )
    FieldTemplateSelection.objects.create(
        value='checkbox selection',
        field_template=field_template,
        template=template,
    )

    # act
    response = api_client.post(
        f'/templates/{template.id}/run',
        data={
            'name': 'test process',
            'kickoff': {
                field_template.api_name: value,
            },
        },
    )

    # assert
    assert response.status_code == 400
    assert response.data['code'] == ErrorCode.VALIDATION_ERROR
    assert response.data['message'] == MSG_PW_0031
    assert response.data['details']['reason'] == MSG_PW_0031
    assert response.data['details']['api_name'] == field_template.api_name
    workflow_run_event_mock.assert_not_called()


def test_run__is_urgent__ok(mocker, api_client):

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    user = create_test_admin(account=account)
    template = create_test_template(owner, is_active=True, tasks_count=1)
    template_task_1 = template.tasks.get(number=1)
    template_task_1.raw_performers.all().delete()
    template_task_1.add_raw_performer(user)
    send_new_task_notification_mock = mocker.patch(
        'src.notifications.tasks'
        '.send_new_task_notification.delay',
    )
    analytics_mock = mocker.patch(
        'src.analysis.services.AnalyticService.'
        'workflows_started',
    )
    analysis_urgent_mock = mocker.patch(
        'src.analysis.services.AnalyticService.'
        'workflows_urgent',
    )
    mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    api_client.token_authenticate(owner)

    # act
    response = api_client.post(
        path=f'/templates/{template.id}/run',
        data={'is_urgent': True},
    )

    # assert
    assert response.status_code == 200
    workflow = Workflow.objects.get(id=response.data['id'])
    assert workflow.is_urgent is True
    task = workflow.tasks.get(number=1)
    assert task.is_urgent is True
    analytics_mock.assert_called_once_with(
        workflow=workflow,
        auth_type=AuthTokenType.USER,
        is_superuser=False,
        user=owner,
    )
    analysis_urgent_mock.assert_called_once_with(
        workflow=workflow,
        auth_type=AuthTokenType.USER,
        is_superuser=False,
        user=owner,
        action=WorkflowActions.marked,
    )
    send_new_task_notification_mock.assert_called_once()


@pytest.mark.parametrize('value', ('', None, [], 'undefined'))
def test_run__invalid_is_urgent__validation_error(
    value,
    mocker,
    api_client,
):

    # arrange
    send_new_task_notification_mock = mocker.patch(
        'src.notifications.tasks'
        '.send_new_task_notification.delay',
    )
    mocker.patch(
        'src.processes.services.workflow_action.'
        'send_new_task_notification.delay',
    )
    mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    user = create_test_user()
    api_client.token_authenticate(user)
    template = create_test_template(
        user=user,
        is_active=True,
        tasks_count=1,
    )
    # act
    response = api_client.post(
        path=f'/templates/{template.id}/run',
        data={'is_urgent': value},
    )

    # assert
    assert response.status_code == 400
    assert response.data['code'] == ErrorCode.VALIDATION_ERROR
    send_new_task_notification_mock.assert_not_called()


def test_run__skip_task_no_performers__ok(
    mocker,
    api_client,
):
    # arrange
    user = create_test_user()
    api_client.token_authenticate(user=user)

    mocker.patch(
        'src.notifications.tasks'
        '.send_new_task_notification.delay',
    )
    mocker.patch(
        'src.processes.services.workflow_action.'
        'send_new_task_notification.delay',
    )
    mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    template = create_test_template(
        user=user,
        is_active=True,
    )
    # Create condition for skipping first task
    kickoff_field_template = FieldTemplate.objects.create(
        type=FieldType.TEXT,
        name='Skip first task',
        kickoff=template.kickoff_instance,
        template=template,
        account=user.account,
    )
    task_template_1 = template.tasks.get(number=1)
    condition_template = ConditionTemplate.objects.create(
        task=task_template_1,
        action=ConditionAction.SKIP_TASK,
        order=0,
        template=template,
    )
    rule_1 = RuleTemplate.objects.create(
        condition=condition_template,
        template=template,
    )
    PredicateTemplate.objects.create(
        rule=rule_1,
        operator=PredicateOperator.EQUAL,
        field_type=FieldType.TEXT,
        field=kickoff_field_template.api_name,
        template=template,
        value='skip',
    )

    # Create user-field for first task
    user_field_template = FieldTemplate.objects.create(
        type=FieldType.USER,
        name='Second task performer',
        description='Last description',
        task=task_template_1,
        template=template,
        account=user.account,
    )

    # Set performer from first task field for second task
    task_template_2 = template.tasks.get(number=2)
    task_template_2.delete_raw_performers()
    task_template_2.add_raw_performer(
        field=user_field_template,
        performer_type=PerformerType.FIELD,
    )

    # act
    response = api_client.post(
        f'/templates/{template.id}/run',
        data={
            'name': 'Workflow',
            'kickoff': {
                kickoff_field_template.api_name: 'skip',
            },
        },
    )

    # assert
    workflow = Workflow.objects.get(id=response.data['id'])
    task_1 = workflow.tasks.get(number=1)
    task_2 = workflow.tasks.get(number=2)
    task_3 = workflow.tasks.get(number=3)
    assert response.status_code == 200
    assert task_1.is_skipped
    assert task_2.is_skipped
    assert task_3.status == TaskStatus.ACTIVE
    assert WorkflowEvent.objects.filter(
        workflow=workflow,
        account=user.account,
        type=WorkflowEventType.TASK_SKIP,
        task_json=TaskEventJsonSerializer(
            instance=task_1,
            context={
                'event_type': WorkflowEventType.TASK_SKIP,
            },
        ).data,

    ).count() == 1
    assert WorkflowEvent.objects.filter(
        workflow=workflow,
        account=user.account,
        type=WorkflowEventType.TASK_START,
        task_json=TaskEventJsonSerializer(
            instance=task_2,
            context={
                'event_type': WorkflowEventType.TASK_START,
            },
        ).data,
    ).count() == 0
    assert WorkflowEvent.objects.filter(
        workflow=workflow,
        account=user.account,
        type=WorkflowEventType.TASK_SKIP_NO_PERFORMERS,
        task_json=TaskEventJsonSerializer(
            instance=task_2,
            context={
                'event_type': WorkflowEventType.TASK_SKIP_NO_PERFORMERS,
            },
        ).data,
    ).count() == 1
    assert WorkflowEvent.objects.filter(
        workflow=workflow,
        account=user.account,
        type=WorkflowEventType.TASK_START,
        task_json=TaskEventJsonSerializer(
            instance=task_3,
            context={
                'event_type': WorkflowEventType.TASK_SKIP_NO_PERFORMERS,
            },
        ).data,
    ).count() == 1


def test_run__user_field_invited_transfer__ok(
    mocker,
    api_client,
):

    # arrange
    mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    account_1 = create_test_account(name='transfer from')
    account_2 = create_test_account(name='transfer to')
    user_to_transfer = create_test_user(
        account=account_1,
        email='trnsfer@test.test',
        is_account_owner=False,
    )
    account_2_owner = create_test_user(
        account=account_2,
        is_account_owner=True,
    )
    current_url = 'some_url'
    service = UserInviteService(
        request_user=account_2_owner,
        current_url=current_url,
    )
    service.invite_user(
        email=user_to_transfer.email,
        invited_from=SourceType.EMAIL,
    )
    account_2_new_user = account_2.users.get(email=user_to_transfer.email)
    api_client.token_authenticate(account_2_owner)

    # act
    response_template = api_client.post(
        path='/templates',
        data={
            'name': 'Template',
            'is_active': True,
            'owners': [
                {
                    'type': OwnerType.USER,
                    'source_id': account_2_owner.id,
                    'role': OwnerRole.OWNER,
                },
                {
                    'type': OwnerType.USER,
                    'source_id': account_2_new_user.id,
                    'role': OwnerRole.OWNER,
                },
            ],
            'kickoff': {
                'fields': [
                    {
                        'type': FieldType.USER,
                        'order': 1,
                        'name': 'First task performer',
                        'is_required': True,
                        'api_name': 'user-field-1',
                    },
                ],
            },
            'tasks': [
                {
                    'number': 1,
                    'name': 'First step',
                    'raw_performers': [
                        {
                            'type': PerformerType.FIELD,
                            'source_id': 'user-field-1',
                        },
                    ],
                },
            ],
        },
    )
    template_id = response_template.data['id']

    # act
    response = api_client.post(
        path=f'/templates/{template_id}/run',
        data={
            'name': 'Wf',
            'kickoff': {
                'user-field-1': str(account_2_new_user.email),
            },
        },
    )

    # assert
    assert response_template.status_code == 200
    assert response.status_code == 200
    workflow = Workflow.objects.get(id=response.data['id'])
    task = workflow.tasks.get(number=1)
    assert TaskPerformer.objects.filter(
        user_id=account_2_new_user.id,
        task_id=task.id,
    ).exclude_directly_deleted().exists()


def test_update__user_field_with_group__ok(mocker, api_client):

    # arrange
    mocker.patch(
        'src.processes.tasks.webhooks.'
        'send_workflow_started_webhook.delay',
    )
    mocker.patch(
        'src.processes.tasks.webhooks.'
        'send_task_completed_webhook.delay',
    )
    account = create_test_account()
    user = create_test_owner(account=account)
    group = create_test_group(account=account)

    field_api_name = 'user-field-1'
    template = create_test_template(
        user=user,
        tasks_count=1,
        is_active=True,
    )
    field = FieldTemplate.objects.create(
        name='Performer',
        type=FieldType.USER,
        kickoff=template.kickoff_instance,
        template=template,
        api_name=field_api_name,
        account=user.account,
    )
    template_task_1 = template.tasks.get(number=1)
    template_task_1.raw_performers.all().delete()
    template_task_1.add_raw_performer(
        field=field,
        performer_type=PerformerType.FIELD,
    )
    api_client.token_authenticate(user)

    # act
    response_run = api_client.post(
        path=f'/templates/{template.id}/run',
        data={
            'kickoff': {
                field_api_name: group.name,
            },
        },
    )

    # assert
    assert response_run.status_code == 200
    workflow = Workflow.objects.get(pk=response_run.data['id'])
    task = workflow.tasks.get(number=1)
    assert TaskPerformer.objects.filter(
        group_id=group.id,
        task_id=task.id,
    ).exclude_directly_deleted().exists()


def test_run__not_admin__ok(
    mocker,
    api_client,
):

    # arrange

    mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    account = create_test_account()
    owner = create_test_user(
        email='owner@test.test',
        account=account,
        is_account_owner=True,
    )
    not_admin = create_test_user(
        account=account,
        is_account_owner=False,
        is_admin=False,
    )
    template = create_test_template(
        user=owner,
        is_active=True,
        tasks_count=1,
    )
    TemplateOwner.objects.create(
        template=template,
        account=account,
        type=OwnerType.USER,
        user_id=not_admin.id,
    )
    api_client.token_authenticate(not_admin)

    # act
    response = api_client.post(
        path=f'/templates/{template.id}/run',
        data={'name': 'Test name'},
    )

    # assert
    assert response.status_code == 200
    workflow = Workflow.objects.get(id=response.data['id'])
    assert workflow.workflow_starter.id == not_admin.id


def test_run__first_task_require_all_and_skip_for_starter__ok(
    mocker,
    api_client,
):

    # arrange
    mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    mocker.patch(
        'src.notifications.tasks.send_new_task_notification.delay',
    )
    mocker.patch(
        'src.analysis.services.AnalyticService.workflows_started',
    )
    account = create_test_account()
    owner = create_test_owner(account=account)
    performer = create_test_admin(account=account)
    template = create_test_template(
        user=owner,
        is_active=True,
        tasks_count=1,
    )
    template_task = template.tasks.get(number=1)
    template_task.raw_performers.all().delete()
    template_task.add_raw_performer(performer)
    template_task.skip_for_starter = True
    template_task.require_completion_by_all = True
    template_task.save(
        update_fields=['skip_for_starter', 'require_completion_by_all'],
    )
    api_client.token_authenticate(owner)

    # act
    response = api_client.post(f'/templates/{template.id}/run')

    # assert
    assert response.status_code == 200
    workflow = Workflow.objects.get(id=response.data['id'])
    task = workflow.tasks.get(number=1)
    assert workflow.workflow_starter_id == owner.id
    assert task.status == TaskStatus.ACTIVE
    assert task.require_completion_by_all is True
    assert task.skip_for_starter is True


def test_run__api_request__ok(mocker, api_client):

    # arrange
    mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    account = create_test_account()
    owner = create_test_owner(account=account)
    user = create_test_admin(account=account)
    template = create_test_template(owner, is_active=True, tasks_count=1)
    template_task_1 = template.tasks.get(number=1)
    template_task_1.raw_performers.all().delete()
    template_task_1.add_raw_performer(user)

    send_new_task_notification_mock = mocker.patch(
        'src.notifications.tasks'
        '.send_new_task_notification.delay',
    )
    user_agent = 'Mozilla'
    get_user_agent_mock = mocker.patch(
        'src.processes.views.template.get_user_agent',
        return_value=user_agent,
    )
    service_init_mock = mocker.patch.object(
        TemplateIntegrationsService,
        attribute='__init__',
        return_value=None,
    )
    api_request_mock = mocker.patch(
        'src.processes.services.templates.'
        'integrations.TemplateIntegrationsService.api_request',
    )
    analytics_mock = mocker.patch(
        'src.analysis.services.AnalyticService.'
        'workflows_started',
    )
    api_client.token_authenticate(
        user=owner,
        token_type=AuthTokenType.API,
    )

    # act
    response = api_client.post(
        path=f'/templates/{template.id}/run',
        data={'name': 'Test name'},
    )

    # assert
    assert response.status_code == 200
    workflow = Workflow.objects.get(id=response.data['id'])
    task = workflow.tasks.get(number=1)
    send_new_task_notification_mock.assert_called_once_with(
        logging=account.log_api_requests,
        account_id=account.id,
        recipients=[(
            user.id,
            user.email,
            user.is_new_tasks_subscriber,
        )],
        task_id=task.id,
        task_name=task.name,
        task_description=task.description,
        workflow_name=workflow.name,
        template_name=workflow.get_template_name(),
        workflow_starter_name=owner.name,
        workflow_starter_photo=owner.photo,
        due_date_timestamp=None,
        logo_lg=account.logo_lg,
        is_returned=False,
        task_data=task.get_data_for_list(),
    )
    get_user_agent_mock.assert_called_once()
    api_request_mock.assert_called_once_with(
        template=template,
        user_agent=user_agent,
    )
    workflow = Workflow.objects.get(id=response.data['id'])
    analytics_mock.assert_called_once_with(
        workflow=workflow,
        auth_type=AuthTokenType.API,
        is_superuser=False,
        user=owner,
    )
    service_init_mock.assert_called_once_with(
        account=user.account,
        is_superuser=False,
        user=owner,
    )


def test_run__group_performer__new_task_notification_to_group_members(
    mocker,
    api_client,
):
    """ Group as task performer: run sends new_task to all group members. """
    # arrange
    mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    account = create_test_account()
    owner = create_test_owner(account=account)
    group_member = create_test_admin(
        account=account,
        email='group_member@test.test',
    )
    group = create_test_group(account, users=[group_member.id])
    template = create_test_template(owner, is_active=True, tasks_count=1)
    template_task_1 = template.tasks.get(number=1)
    template_task_1.raw_performers.all().delete()
    template_task_1.add_raw_performer(
        performer_type=PerformerType.GROUP,
        group=group,
    )
    send_new_task_notification_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'send_new_task_notification.delay',
    )
    mocker.patch.object(
        TemplateIntegrationsService,
        attribute='__init__',
        return_value=None,
    )
    mocker.patch(
        'src.processes.services.templates.'
        'integrations.TemplateIntegrationsService.api_request',
    )
    api_client.token_authenticate(
        user=owner,
        token_type=AuthTokenType.API,
    )

    # act
    response = api_client.post(
        path=f'/templates/{template.id}/run',
        data={'name': 'Test name'},
    )

    # assert
    assert response.status_code == 200
    workflow = Workflow.objects.get(id=response.data['id'])
    task = workflow.tasks.get(number=1)
    send_new_task_notification_mock.assert_called_once()
    call_kwargs = send_new_task_notification_mock.call_args[1]
    recipients = call_kwargs['recipients']
    expected = (
        group_member.id,
        group_member.email,
        group_member.is_new_tasks_subscriber,
    )
    assert expected in recipients
    assert call_kwargs['task_id'] == task.id
    assert call_kwargs['account_id'] == account.id


def test_run__user_and_group_performers__different_users__both_receive(
    mocker,
    api_client,
):
    """ User performer and group (other users): both get new_task. """
    # arrange
    mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    account = create_test_account()
    owner = create_test_owner(account=account)
    direct_performer = create_test_admin(
        account=account,
        email='direct@test.test',
    )
    group_member = create_test_admin(
        account=account,
        email='group_member@test.test',
    )
    group = create_test_group(account, users=[group_member.id])
    template = create_test_template(owner, is_active=True, tasks_count=1)
    template_task_1 = template.tasks.get(number=1)
    template_task_1.raw_performers.all().delete()
    template_task_1.add_raw_performer(user=direct_performer)
    template_task_1.add_raw_performer(
        performer_type=PerformerType.GROUP,
        group=group,
    )
    send_new_task_notification_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'send_new_task_notification.delay',
    )
    mocker.patch.object(
        TemplateIntegrationsService,
        attribute='__init__',
        return_value=None,
    )
    mocker.patch(
        'src.processes.services.templates.'
        'integrations.TemplateIntegrationsService.api_request',
    )
    api_client.token_authenticate(
        user=owner,
        token_type=AuthTokenType.API,
    )

    # act
    response = api_client.post(
        path=f'/templates/{template.id}/run',
        data={'name': 'Test name'},
    )

    # assert
    assert response.status_code == 200
    send_new_task_notification_mock.assert_called_once()
    call_kwargs = send_new_task_notification_mock.call_args[1]
    recipients = call_kwargs['recipients']
    expected_direct = (
        direct_performer.id,
        direct_performer.email,
        direct_performer.is_new_tasks_subscriber,
    )
    expected_group_member = (
        group_member.id,
        group_member.email,
        group_member.is_new_tasks_subscriber,
    )
    assert expected_direct in recipients
    assert expected_group_member in recipients
    assert len(recipients) == 2


def test_run__user_and_group_performers__same_user__single_notification(
    mocker,
    api_client,
):
    """ User performer and group with same user: one new_task (dedupe). """
    # arrange
    mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    account = create_test_account()
    owner = create_test_owner(account=account)
    user = create_test_admin(account=account, email='performer@test.test')
    group = create_test_group(account, users=[user.id])
    template = create_test_template(owner, is_active=True, tasks_count=1)
    template_task_1 = template.tasks.get(number=1)
    template_task_1.raw_performers.all().delete()
    template_task_1.add_raw_performer(user=user)
    template_task_1.add_raw_performer(
        performer_type=PerformerType.GROUP,
        group=group,
    )
    send_new_task_notification_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'send_new_task_notification.delay',
    )
    mocker.patch.object(
        TemplateIntegrationsService,
        attribute='__init__',
        return_value=None,
    )
    mocker.patch(
        'src.processes.services.templates.'
        'integrations.TemplateIntegrationsService.api_request',
    )
    api_client.token_authenticate(
        user=owner,
        token_type=AuthTokenType.API,
    )

    # act
    response = api_client.post(
        path=f'/templates/{template.id}/run',
        data={'name': 'Test name'},
    )

    # assert
    assert response.status_code == 200
    send_new_task_notification_mock.assert_called_once()
    call_kwargs = send_new_task_notification_mock.call_args[1]
    recipients = call_kwargs['recipients']
    expected = (
        user.id,
        user.email,
        user.is_new_tasks_subscriber,
    )
    assert expected in recipients
    assert len(recipients) == 1


def test_run__due_date_more_than_current__ok(api_client, mocker):

    # arrange
    mocker.patch(
        'src.analysis.services.AnalyticService.'
        'workflows_started',
    )
    mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    user = create_test_user()
    api_client.token_authenticate(user)
    template = create_test_template(
        user=user,
        is_active=True,
    )
    due_date = timezone.now() + timedelta(days=1)

    # act
    response = api_client.post(
        path=f'/templates/{template.id}/run',
        data={
            'name': 'Test name',
            'due_date_tsp': due_date.timestamp(),
        },
    )

    # assert
    assert response.status_code == 200
    assert response.data['due_date_tsp'] == due_date.timestamp()
    workflow = Workflow.objects.get(id=response.data['id'])
    assert workflow.due_date == due_date


def test_run__due_date__is_null__remove_due_date(api_client, mocker):

    # arrange
    mocker.patch(
        'src.analysis.services.AnalyticService.'
        'workflows_started',
    )
    mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    user = create_test_user()
    api_client.token_authenticate(user)
    template = create_test_template(
        user=user,
        is_active=True,
    )

    # act
    response = api_client.post(
        path=f'/templates/{template.id}/run',
        data={
            'name': 'Test name',
            'due_date_tsp': None,
        },
    )

    # assert
    assert response.status_code == 200
    workflow = Workflow.objects.get(id=response.data['id'])
    assert workflow.due_date is None


def test_run__due_date_less_then_current__validation_error(
    mocker,
    api_client,
):

    # arrange
    send_new_task_notification_ws_mock = mocker.patch(
        'src.notifications.tasks'
        '.send_new_task_notification.delay',
    )
    send_new_task_notification_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'send_new_task_notification.delay',
    )
    mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    user = create_test_user()
    api_client.token_authenticate(user)
    template = create_test_template(
        user=user,
        is_active=True,
        tasks_count=1,
    )
    due_date = timezone.now() - timedelta(hours=1)

    # act
    response = api_client.post(
        path=f'/templates/{template.id}/run',
        data={
            'due_date_tsp': due_date.timestamp(),
        },
    )

    # assert
    assert response.status_code == 400
    assert response.data['code'] == ErrorCode.VALIDATION_ERROR
    assert response.data['message'] == messages.MSG_PW_0051
    assert response.data['details']['name'] == 'due_date_tsp'
    assert response.data['details']['reason'] == messages.MSG_PW_0051
    send_new_task_notification_ws_mock.assert_not_called()
    send_new_task_notification_mock.assert_not_called()


def test_run__due_date_tsp_less_than_current__validation_error(
    api_client,
    mocker,
):

    # arrange
    send_new_task_notification_ws_mock = mocker.patch(
        'src.notifications.tasks'
        '.send_new_task_notification.delay',
    )
    send_new_task_notification_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'send_new_task_notification.delay',
    )
    mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    user = create_test_user()
    api_client.token_authenticate(user)
    template = create_test_template(
        user=user,
        is_active=True,
    )
    due_date = timezone.now() - timedelta(days=1)
    due_date_tsp = due_date.timestamp()

    # act
    response = api_client.post(
        path=f'/templates/{template.id}/run',
        data={
            'name': 'Test name',
            'due_date_tsp': due_date_tsp,
        },
    )

    # assert
    assert response.status_code == 400
    assert response.data['code'] == ErrorCode.VALIDATION_ERROR
    assert response.data['message'] == messages.MSG_PW_0051
    assert response.data['details']['name'] == 'due_date_tsp'
    assert response.data['details']['reason'] == messages.MSG_PW_0051
    send_new_task_notification_ws_mock.assert_not_called()
    send_new_task_notification_mock.assert_not_called()


def test_run__due_date_tsp_invalid_type__validation_error(
    api_client,
    mocker,
):

    # arrange
    send_new_task_notification_ws_mock = mocker.patch(
        'src.notifications.tasks'
        '.send_new_task_notification.delay',
    )
    send_new_task_notification_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'send_new_task_notification.delay',
    )
    mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    user = create_test_user()
    api_client.token_authenticate(user)
    template = create_test_template(
        user=user,
        is_active=True,
    )
    due_date = timezone.now() + timedelta(days=1)
    due_date_str = due_date.strftime(format=date_format)

    # act
    response = api_client.post(
        path=f'/templates/{template.id}/run',
        data={
            'name': 'Test name',
            'due_date_tsp': due_date_str,
        },
    )

    # assert
    assert response.status_code == 400
    assert response.data['code'] == ErrorCode.VALIDATION_ERROR
    assert response.data['message'] == MSG_GE_0007
    assert response.data['details']['name'] == 'due_date_tsp'
    assert response.data['details']['reason'] == MSG_GE_0007
    send_new_task_notification_ws_mock.assert_not_called()
    send_new_task_notification_mock.assert_not_called()


@pytest.mark.parametrize('is_admin', (True, False))
def test_run__not_template_owner__permission_denied(
    mocker,
    is_admin,
    api_client,
):

    # arrange
    mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    account = create_test_account()
    owner = create_test_user(
        email='owner@test.test',
        account=account,
        is_account_owner=True,
    )
    template = create_test_template(
        user=owner,
        is_active=True,
        tasks_count=1,
    )
    user = create_test_user(
        account=account,
        is_account_owner=False,
        is_admin=is_admin,
    )

    api_client.token_authenticate(user)

    # act
    response = api_client.post(
        path=f'/templates/{template.id}/run',
        data={'name': 'Test name'},
    )

    # assert
    assert response.status_code == 403


def test_run__task_name_with_field__ok(mocker, api_client):

    # arrange
    mocker.patch(
        'src.notifications.tasks'
        '.send_new_task_notification.delay',
    )
    mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    user = create_test_user()
    api_client.token_authenticate(user)

    # act
    response_create = api_client.post(
        path='/templates',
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
                        'order': 1,
                        'name': 'String field',
                        'type': FieldType.STRING,
                        'is_required': True,
                        'api_name': 'string-field-1',
                    },
                    {
                        'order': 2,
                        'name': 'String field 2',
                        'type': FieldType.STRING,
                        'is_required': True,
                        'api_name': 'string-field-2',
                    },
                ],
            },
            'tasks': [
                {
                    'number': 1,
                    'name': 'Text {{string-field-1}} - {{string-field-2}}',
                    'api_name': 'task-1',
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
    template_id = response_create.data['id']

    mocker.patch(
        'src.analysis.services.AnalyticService.'
        'workflows_started',
    )
    mocker.patch(
        'src.processes.services.templates.'
        'integrations.TemplateIntegrationsService.api_request',
    )
    value_1 = 'First name'
    value_2 = 'Last'

    # act
    response = api_client.post(
        path=f'/templates/{template_id}/run',
        data={
            'kickoff': {
                'string-field-1': value_1,
                'string-field-2': value_2,
            },
        },
    )

    # assert
    assert response_create.status_code == 200
    assert response.status_code == 200
    workflow = Workflow.objects.get(id=response.data['id'])
    task = workflow.tasks.get(number=1)
    assert task.name == f'Text {value_1} - {value_2}'


def test_run__task_name_with_kickoff_data_value_int__ok(mocker, api_client):

    # arrange
    mocker.patch(
        'src.notifications.tasks'
        '.send_new_task_notification.delay',
    )
    mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    user = create_test_user()
    api_client.token_authenticate(user)
    api_name = 'date-field-1'
    kickoff_data = 1726012800
    task_name = '{{%s}} - test name' % api_name

    # act
    response_create = api_client.post(
        path='/templates',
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
                        'order': 1,
                        'name': 'Date field',
                        'type': FieldType.DATE,
                        'is_required': False,
                        'api_name': api_name,
                    },
                ],
            },
            'tasks': [
                {
                    'number': 1,
                    'name': task_name,
                    'api_name': 'task-1',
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
    template = Template.objects.get(id=response_create.data['id'])

    mocker.patch(
        'src.analysis.services.AnalyticService.'
        'workflows_started',
    )
    mocker.patch(
        'src.processes.services.templates.'
        'integrations.TemplateIntegrationsService.api_request',
    )

    # act
    response = api_client.post(
        path=f'/templates/{template.id}/run',
        data={
            'kickoff': {
                api_name: kickoff_data,
            },
        },
    )

    # assert
    assert response_create.status_code == 200
    assert response.status_code == 200
    assert response.data['kickoff']['output'][0]['value'] == str(kickoff_data)
    workflow = Workflow.objects.get(id=response.data['id'])
    task = workflow.tasks.get(number=1)
    assert task.name == 'Sep 11, 2024, 12:00AM - test name'


def test_run__task_name_with_kickoff_data_value_float__ok(mocker, api_client):

    # arrange
    mocker.patch(
        'src.notifications.tasks'
        '.send_new_task_notification.delay',
    )
    mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    user = create_test_user()
    api_client.token_authenticate(user)
    api_name = 'date-field-1'
    kickoff_data = 1726012800.21
    task_name = '{{%s}} - test name' % api_name

    # act
    response_create = api_client.post(
        path='/templates',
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
                        'order': 1,
                        'name': 'Date field',
                        'type': FieldType.DATE,
                        'is_required': False,
                        'api_name': api_name,
                    },
                ],
            },
            'tasks': [
                {
                    'number': 1,
                    'name': task_name,
                    'api_name': 'task-1',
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
    template = Template.objects.get(id=response_create.data['id'])

    mocker.patch(
        'src.analysis.services.AnalyticService.'
        'workflows_started',
    )
    mocker.patch(
        'src.processes.services.templates.'
        'integrations.TemplateIntegrationsService.api_request',
    )

    # act
    response = api_client.post(
        path=f'/templates/{template.id}/run',
        data={
            'kickoff': {
                api_name: kickoff_data,
            },
        },
    )

    # assert
    assert response_create.status_code == 200
    assert response.status_code == 200
    assert response.data['kickoff']['output'][0]['value'] == str(kickoff_data)
    workflow = Workflow.objects.get(id=response.data['id'])
    task = workflow.tasks.get(number=1)
    assert task.name == 'Sep 11, 2024, 12:00AM - test name'


@pytest.mark.parametrize('kickoff_data', (' ', '136166546'))
def test_run__task_name_with_invalid_kickoff_data_value__validation_error(
    mocker, api_client, kickoff_data,
):

    # arrange
    mocker.patch(
        'src.notifications.tasks'
        '.send_new_task_notification.delay',
    )
    mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    user = create_test_user()
    api_client.token_authenticate(user)
    api_name = 'date-field-1'
    task_name = '{{%s}} - test name' % api_name

    # act
    response_create = api_client.post(
        path='/templates',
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
                        'order': 1,
                        'name': 'Date field',
                        'type': FieldType.DATE,
                        'is_required': False,
                        'api_name': api_name,
                    },
                ],
            },
            'tasks': [
                {
                    'number': 1,
                    'name': task_name,
                    'api_name': 'task-1',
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
    template = Template.objects.get(id=response_create.data['id'])

    mocker.patch(
        'src.analysis.services.AnalyticService.'
        'workflows_started',
    )
    mocker.patch(
        'src.processes.services.templates.'
        'integrations.TemplateIntegrationsService.api_request',
    )

    # act
    response = api_client.post(
        path=f'/templates/{template.id}/run',
        data={
            'kickoff': {
                api_name: kickoff_data,
            },
        },
    )

    # assert
    assert response_create.status_code == 200
    assert response.status_code == 400
    assert response.data['code'] == ErrorCode.VALIDATION_ERROR
    assert response.data['message'] == messages.MSG_PW_0032
    assert response.data['details']['reason'] == messages.MSG_PW_0032
    assert response.data['details']['api_name'] == api_name


def test_run__task_name_with_field_2__ok(mocker, api_client):

    # arrange
    mocker.patch(
        'src.notifications.tasks'
        '.send_new_task_notification.delay',
    )
    mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    user = create_test_user()
    api_client.token_authenticate(user)
    api_name_1 = 'checkbox-field-1'
    api_name_2 = 'date-field-2'
    api_name_3 = 'user-field-3'

    task_name = '{{%s}}:{{%s}} [{{%s}}]' % (api_name_1, api_name_2, api_name_3)

    # act
    response_create = api_client.post(
        path='/templates',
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
                        'order': 1,
                        'name': 'Checkbox field',
                        'type': FieldType.CHECKBOX,
                        'is_required': True,
                        'api_name': api_name_1,
                        'selections': [
                            {
                                'api_name': 'selection-1',
                                'value': 'Frontend',
                            },
                            {
                                'api_name': 'selection-2',
                                'value': 'Fast track',
                            },
                        ],
                    },
                    {
                        'order': 2,
                        'name': 'Date field',
                        'type': FieldType.DATE,
                        'is_required': False,
                        'api_name': api_name_2,
                    },
                    {
                        'order': 3,
                        'name': 'User field',
                        'type': FieldType.USER,
                        'is_required': True,
                        'api_name': api_name_3,
                    },
                ],
            },
            'tasks': [
                {
                    'number': 1,
                    'name': task_name,
                    'api_name': 'task-1',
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
    template = Template.objects.get(id=response_create.data['id'])
    selection_1 = template.kickoff_instance.fields.get(
        api_name=api_name_1,
    ).selections.get(api_name='selection-1')
    selection_2 = template.kickoff_instance.fields.get(
        api_name=api_name_1,
    ).selections.get(api_name='selection-2')

    mocker.patch(
        'src.analysis.services.AnalyticService.'
        'workflows_started',
    )
    mocker.patch(
        'src.processes.services.templates.'
        'integrations.TemplateIntegrationsService.api_request',
    )

    # act
    response = api_client.post(
        path=f'/templates/{template.id}/run',
        data={
            'kickoff': {
                api_name_1: [
                    str(selection_1.value),
                    str(selection_2.value),
                ],
                api_name_2: 1726012800,
                api_name_3: str(user.email),
            },
        },
    )

    # assert
    assert response_create.status_code == 200
    assert response.status_code == 200
    workflow = Workflow.objects.get(id=response.data['id'])
    task = workflow.tasks.get(number=1)
    assert task.name == (
        f'Frontend, Fast track:Sep 11, 2024, 12:00AM [{user.name}]'
    )


def test_run__wf_name_template_with_system_vars__only__ok(
    mocker,
    api_client,
):

    # arrange
    mocker.patch(
        'src.notifications.tasks'
        '.send_new_task_notification.delay',
    )
    mocker.patch(
        'src.analysis.services.AnalyticService.'
        'workflows_started',
    )
    mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    user = create_test_user()
    api_client.token_authenticate(user)
    template_name = 'New'
    wf_name_template = '{{ template-name }} {{ date }}'
    template = create_test_template(
        user=user,
        is_active=True,
        tasks_count=1,
        name=template_name,
        wf_name_template=wf_name_template,
    )
    date = timezone.datetime(
        year=2024,
        month=8,
        day=28,
        hour=10,
        minute=41,
        tzinfo=ZoneInfo('UTC'),
    )
    mocker.patch('django.utils.timezone.now', return_value=date)

    # act
    response = api_client.post(
        path=f'/templates/{template.id}/run',
    )

    # assert
    assert response.status_code == 200
    workflow = Workflow.objects.get(id=response.data['id'])
    formatted_date = 'Aug 28, 2024, 10:41AM'
    assert workflow.name == f'{template_name} {formatted_date}'
    assert workflow.name_template == f'{template_name} {formatted_date}'


def test_run__wf_name_template_with_system_and_kickoff_vars__ok(
    mocker,
    api_client,
):

    # arrange
    mocker.patch(
        'src.notifications.tasks'
        '.send_new_task_notification.delay',
    )
    mocker.patch(
        'src.analysis.services.AnalyticService.'
        'workflows_started',
    )
    mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    user = create_test_user()
    api_client.token_authenticate(user)
    template = create_test_template(
        user=user,
        is_active=True,
        tasks_count=1,
    )
    field_api_name = 'field-123'
    FieldTemplate.objects.create(
        name='User',
        type=FieldType.USER,
        is_required=True,
        kickoff=template.kickoff_instance,
        template=template,
        api_name=field_api_name,
        account=user.account,
    )
    wf_name_template = 'Feedback from {{%s}} {{ date }}' % field_api_name
    template.wf_name_template = wf_name_template
    template.save()

    date = timezone.datetime(
        year=2024,
        month=8,
        day=28,
        hour=10,
        minute=41,
        tzinfo=ZoneInfo('UTC'),
    )
    mocker.patch('django.utils.timezone.now', return_value=date)

    # act
    response = api_client.post(
        path=f'/templates/{template.id}/run',
        data={
            'kickoff': {
                field_api_name: str(user.email),
            },
        },
    )

    # assert
    assert response.status_code == 200
    workflow = Workflow.objects.get(id=response.data['id'])
    formatted_date = 'Aug 28, 2024, 10:41AM'
    assert workflow.name == f'Feedback from {user.name} {formatted_date}'
    assert workflow.name_template == (
        'Feedback from {{%s}} %s'
    ) % (field_api_name, formatted_date)


def test_run__name_with_kickoff_vars_only__ok(
    mocker,
    api_client,
):

    # arrange
    mocker.patch(
        'src.notifications.tasks'
        '.send_new_task_notification.delay',
    )
    mocker.patch(
        'src.analysis.services.AnalyticService.'
        'workflows_started',
    )
    mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    user = create_test_user()
    api_client.token_authenticate(user)
    template = create_test_template(
        user=user,
        is_active=True,
        tasks_count=1,
    )
    field_api_name_1 = 'field-1'
    field_api_name_2 = 'field-2'
    field_api_name_3 = 'field-3'
    FieldTemplate.objects.create(
        name='Text',
        type=FieldType.TEXT,
        is_required=True,
        kickoff=template.kickoff_instance,
        template=template,
        api_name=field_api_name_1,
        account=user.account,
    )
    FieldTemplate.objects.create(
        name='User',
        type=FieldType.USER,
        is_required=True,
        kickoff=template.kickoff_instance,
        template=template,
        api_name=field_api_name_2,
        account=user.account,
    )
    FieldTemplate.objects.create(
        name='Url',
        type=FieldType.URL,
        is_required=False,
        kickoff=template.kickoff_instance,
        template=template,
        api_name=field_api_name_3,
        account=user.account,
    )
    wf_name_template = 'Feedback: {{%s}} from {{ %s }} Url: {{%s}}' % (
        field_api_name_1,
        field_api_name_2,
        field_api_name_3,
    )
    template.wf_name_template = wf_name_template
    template.save()

    feedback = 'Some shit!'

    # act
    response = api_client.post(
        path=f'/templates/{template.id}/run',
        data={
            'kickoff': {
                field_api_name_1: feedback,
                field_api_name_2: str(user.email),
            },
        },
    )

    # assert
    assert response.status_code == 200
    workflow = Workflow.objects.get(id=response.data['id'])
    assert workflow.name == f'Feedback: {feedback} from {user.name} Url: '
    assert workflow.name_template == wf_name_template


def test_run__string_abbreviation_after_insert_fields_vars__ok(
    mocker,
    api_client,
):

    # arrange
    mocker.patch(
        'src.notifications.tasks'
        '.send_new_task_notification.delay',
    )
    mocker.patch(
        'src.analysis.services.AnalyticService.'
        'workflows_started',
    )
    mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    user = create_test_user()
    api_client.token_authenticate(user)
    template = create_test_template(
        user=user,
        is_active=True,
        tasks_count=1,
    )
    field_api_name = 'field-1'
    FieldTemplate.objects.create(
        name='Text',
        type=FieldType.TEXT,
        is_required=True,
        kickoff=template.kickoff_instance,
        template=template,
        api_name=field_api_name,
        account=user.account,
    )
    wf_name_template = 'a' * (WORKFLOW_NAME_LENGTH - 4)
    wf_name_template += '{{%s}}' % field_api_name
    template.wf_name_template = wf_name_template
    template.save()

    # act
    response = api_client.post(
        path=f'/templates/{template.id}/run',
        data={
            'kickoff': {
                field_api_name:  'Some shit!',
            },
        },
    )

    # assert
    assert response.status_code == 200
    name = (
        'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa'
        'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaSom…'
    )
    assert response.data['name'] == name
    workflow = Workflow.objects.get(id=response.data['id'])
    assert workflow.name == name
    assert workflow.name_template == wf_name_template


def test_run__user_provided_name__ok(
    mocker,
    api_client,
):

    # arrange
    mocker.patch(
        'src.notifications.tasks'
        '.send_new_task_notification.delay',
    )
    mocker.patch(
        'src.analysis.services.AnalyticService.'
        'workflows_started',
    )
    mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    user = create_test_user()
    api_client.token_authenticate(user)
    template = create_test_template(
        user=user,
        is_active=True,
        tasks_count=1,
        wf_name_template='',
    )
    field_api_name = 'field-1'
    FieldTemplate.objects.create(
        name='Text',
        type=FieldType.TEXT,
        is_required=True,
        kickoff=template.kickoff_instance,
        template=template,
        api_name=field_api_name,
        account=user.account,
    )
    user_provided_wf_name = 'User provided workflow name'

    # act
    response = api_client.post(
        path=f'/templates/{template.id}/run',
        data={
            'name': user_provided_wf_name,
            'kickoff': {
                field_api_name: 'Some shit!',
            },
        },
    )

    # assert
    assert response.status_code == 200
    workflow = Workflow.objects.get(id=response.data['id'])
    assert workflow.name == user_provided_wf_name
    assert workflow.name_template == user_provided_wf_name


def test_run__workflow_name_is_null__use_template_name(
    mocker,
    api_client,
):

    # arrange
    mocker.patch(
        'src.notifications.tasks'
        '.send_new_task_notification.delay',
    )
    mocker.patch(
        'src.analysis.services.AnalyticService.'
        'workflows_started',
    )
    mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    user = create_test_user()
    api_client.token_authenticate(user)
    template_name = 'Template name'
    template = create_test_template(
        name=template_name,
        user=user,
        is_active=True,
        tasks_count=1,
    )
    wf_name_template = 'Feedback: {{ template-name }}'
    template.wf_name_template = wf_name_template
    template.save()

    # act
    response = api_client.post(
        path=f'/templates/{template.id}/run',
        data={
            'name': None,
        },
    )

    # assert
    assert response.status_code == 200
    workflow = Workflow.objects.get(id=response.data['id'])
    assert workflow.name == f'Feedback: {template_name}'
    assert workflow.name_template == f'Feedback: {template_name}'


def test_run__ancestor_task_id__ok(mocker, api_client):

    # arrange
    mocker.patch(
        'src.notifications.tasks'
        '.send_new_task_notification.delay',
    )
    mocker.patch(
        'src.analysis.services.AnalyticService.'
        'workflows_started',
    )
    mocker.patch(
        'src.processes.services.templates.'
        'integrations.TemplateIntegrationsService.api_request',
    )
    workflow_run_event_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    sub_workflow_run_event_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.sub_workflow_run_event',
    )
    user = create_test_user()
    template = create_test_template(
        user=user,
        is_active=True,
        tasks_count=1,
    )
    parent_workflow = create_test_workflow(
        user=user,
        tasks_count=1,
    )
    ancestor_task = parent_workflow.tasks.get(number=1)
    api_client.token_authenticate(user)

    # act
    response = api_client.post(
        path=f'/templates/{template.id}/run',
        data={
            'name': 'Test name',
            'ancestor_task_id': ancestor_task.id,
        },
    )

    # assert
    assert response.status_code == 200
    workflow = Workflow.objects.get(id=response.data['id'])
    assert workflow.ancestor_task_id == ancestor_task.id
    workflow_run_event_mock.assert_called_once_with(
        workflow=workflow,
        user=user,
    )
    sub_workflow_run_event_mock.assert_called_once_with(
        workflow=parent_workflow,
        sub_workflow=workflow,
        user=user,
    )


def test_run__ancestor_task_id_user_in_group__ok(mocker, api_client):

    # arrange
    mocker.patch(
        'src.notifications.tasks'
        '.send_new_task_notification.delay',
    )
    mocker.patch(
        'src.analysis.services.AnalyticService.'
        'workflows_started',
    )
    mocker.patch(
        'src.processes.services.templates.'
        'integrations.TemplateIntegrationsService.api_request',
    )
    workflow_run_event_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    sub_workflow_run_event_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.sub_workflow_run_event',
    )
    user = create_test_user()
    performer = create_test_user(
        account=user.account,
        email='test@test.test',
        is_account_owner=False,
    )
    group = create_test_group(user.account, users=[performer])
    template = create_test_template(
        user=user,
        is_active=True,
        tasks_count=1,
    )
    TemplateOwner.objects.create(
        template=template,
        account=performer.account,
        type=OwnerType.USER,
        user_id=performer.id,
    )
    parent_workflow = create_test_workflow(
        user=user,
        tasks_count=1,
    )
    ancestor_task = parent_workflow.tasks.get(number=1)
    TaskPerformer.objects.create(
        task_id=ancestor_task.id,
        type=PerformerType.GROUP,
        group_id=group.id,
        directly_status=DirectlyStatus.CREATED,
    )
    api_client.token_authenticate(performer)

    # act
    response = api_client.post(
        path=f'/templates/{template.id}/run',
        data={
            'name': 'Test name',
            'ancestor_task_id': ancestor_task.id,
        },
    )

    # assert
    assert response.status_code == 200
    workflow = Workflow.objects.get(id=response.data['id'])
    assert workflow.ancestor_task_id == ancestor_task.id
    workflow_run_event_mock.assert_called_once_with(
        workflow=workflow,
        user=performer,
    )
    sub_workflow_run_event_mock.assert_called_once_with(
        workflow=parent_workflow,
        sub_workflow=workflow,
        user=performer,
    )


def test_run__ancestor_task__is_null__validation_error(mocker, api_client):

    # arrange
    mocker.patch(
        'src.notifications.tasks'
        '.send_new_task_notification.delay',
    )
    mocker.patch(
        'src.analysis.services.AnalyticService.'
        'workflows_started',
    )
    mocker.patch(
        'src.processes.services.templates.'
        'integrations.TemplateIntegrationsService.api_request',
    )
    workflow_run_event_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    sub_workflow_run_event_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.sub_workflow_run_event',
    )
    user = create_test_user()
    api_client.token_authenticate(user)
    template = create_test_template(
        user=user,
        is_active=True,
        tasks_count=1,
    )

    # act
    response = api_client.post(
        path=f'/templates/{template.id}/run',
        data={
            'name': 'Test name',
            'ancestor_task_id': None,
        },
    )

    # assert
    assert response.status_code == 400
    message = 'This field may not be null.'
    assert response.data['code'] == ErrorCode.VALIDATION_ERROR
    assert response.data['message'] == message
    assert response.data['details']['name'] == 'ancestor_task_id'
    assert response.data['details']['reason'] == message
    workflow_run_event_mock.assert_not_called()
    sub_workflow_run_event_mock.assert_not_called()


def test_run__ancestor_task__is_blank__validation_error(mocker, api_client):

    # arrange
    mocker.patch(
        'src.notifications.tasks'
        '.send_new_task_notification.delay',
    )
    mocker.patch(
        'src.analysis.services.AnalyticService.'
        'workflows_started',
    )
    mocker.patch(
        'src.processes.services.templates.'
        'integrations.TemplateIntegrationsService.api_request',
    )
    workflow_run_event_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    sub_workflow_run_event_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.sub_workflow_run_event',
    )
    user = create_test_user()
    api_client.token_authenticate(user)
    template = create_test_template(
        user=user,
        is_active=True,
        tasks_count=1,
    )

    # act
    response = api_client.post(
        path=f'/templates/{template.id}/run',
        data={
            'name': 'Test name',
            'ancestor_task_id': '',
        },
    )

    # assert
    assert response.status_code == 400
    message = 'This field may not be null.'
    assert response.data['code'] == ErrorCode.VALIDATION_ERROR
    assert response.data['message'] == message
    assert response.data['details']['name'] == 'ancestor_task_id'
    assert response.data['details']['reason'] == message
    workflow_run_event_mock.assert_not_called()
    sub_workflow_run_event_mock.assert_not_called()


def test_run__ancestor_task__invalid__validation_error(mocker, api_client):

    # arrange
    mocker.patch(
        'src.notifications.tasks'
        '.send_new_task_notification.delay',
    )
    mocker.patch(
        'src.analysis.services.AnalyticService.'
        'workflows_started',
    )
    mocker.patch(
        'src.processes.services.templates.'
        'integrations.TemplateIntegrationsService.api_request',
    )
    workflow_run_event_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    sub_workflow_run_event_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.sub_workflow_run_event',
    )
    user = create_test_user()
    api_client.token_authenticate(user)
    template = create_test_template(
        user=user,
        is_active=True,
        tasks_count=1,
    )

    # act
    response = api_client.post(
        path=f'/templates/{template.id}/run',
        data={
            'name': 'Test name',
            'ancestor_task_id': 'Undefined',
        },
    )

    # assert
    assert response.status_code == 400
    message = 'Incorrect type. Expected pk value, received str.'
    assert response.data['code'] == ErrorCode.VALIDATION_ERROR
    assert response.data['message'] == message
    assert response.data['details']['name'] == 'ancestor_task_id'
    assert response.data['details']['reason'] == message
    workflow_run_event_mock.assert_not_called()
    sub_workflow_run_event_mock.assert_not_called()


def test_run__ancestor_task__another_account__validation_error(
    mocker,
    api_client,
):

    # arrange
    mocker.patch(
        'src.notifications.tasks'
        '.send_new_task_notification.delay',
    )
    mocker.patch(
        'src.analysis.services.AnalyticService.'
        'workflows_started',
    )
    mocker.patch(
        'src.processes.services.templates.'
        'integrations.TemplateIntegrationsService.api_request',
    )
    workflow_run_event_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    sub_workflow_run_event_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.sub_workflow_run_event',
    )
    another_account_user = create_test_user(
        email='another@test.test',
    )
    parent_workflow = create_test_workflow(
        user=another_account_user,
        tasks_count=1,
    )
    ancestor_task = parent_workflow.tasks.get(number=1)

    user = create_test_user()
    template = create_test_template(
        user=user,
        is_active=True,
        tasks_count=1,
    )
    api_client.token_authenticate(user)

    # act
    response = api_client.post(
        path=f'/templates/{template.id}/run',
        data={
            'name': 'Test name',
            'ancestor_task_id': ancestor_task.id,
        },
    )

    # assert
    assert response.status_code == 400
    message = f'Invalid pk "{ancestor_task.id}" - object does not exist.'
    assert response.data['code'] == ErrorCode.VALIDATION_ERROR
    assert response.data['message'] == message
    assert response.data['details']['name'] == 'ancestor_task_id'
    assert response.data['details']['reason'] == message
    workflow_run_event_mock.assert_not_called()
    sub_workflow_run_event_mock.assert_not_called()


def test_run__ancestor_task__from_snoozed_workflow__validation_error(
    mocker,
    api_client,
):

    # arrange
    mocker.patch(
        'src.notifications.tasks'
        '.send_new_task_notification.delay',
    )
    mocker.patch(
        'src.analysis.services.AnalyticService.'
        'workflows_started',
    )
    mocker.patch(
        'src.processes.services.templates.'
        'integrations.TemplateIntegrationsService.api_request',
    )
    mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.sub_workflow_run_event',
    )
    account = create_test_account()
    owner = create_test_user(account=account)
    user = create_test_user(
        account=account,
        is_account_owner=False,
        email='user2@test.test',
    )
    parent_workflow = create_test_workflow(
        user=owner,
        tasks_count=1,
        status=WorkflowStatus.DELAYED,
    )
    ancestor_task = parent_workflow.tasks.get(number=1)
    ancestor_task.performers.add(user)
    template = create_test_template(
        user=user,
        is_active=True,
        tasks_count=1,
    )
    api_client.token_authenticate(user)

    # act
    response = api_client.post(
        path=f'/templates/{template.id}/run',
        data={
            'name': 'Test name',
            'ancestor_task_id': ancestor_task.id,
        },
    )

    # assert
    assert response.status_code == 400
    message = messages.MSG_PW_0072
    assert response.data['code'] == ErrorCode.VALIDATION_ERROR
    assert response.data['message'] == message
    assert response.data['details']['name'] == 'ancestor_task_id'
    assert response.data['details']['reason'] == message


def test_run__ancestor_task_not_active__validation_error(
    mocker,
    api_client,
):

    # arrange
    mocker.patch(
        'src.notifications.tasks'
        '.send_new_task_notification.delay',
    )
    mocker.patch(
        'src.analysis.services.AnalyticService.'
        'workflows_started',
    )
    mocker.patch(
        'src.processes.services.templates.'
        'integrations.TemplateIntegrationsService.api_request',
    )
    mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.sub_workflow_run_event',
    )
    account = create_test_account()
    owner = create_test_owner(account=account)
    user = create_test_admin(account=account)
    parent_workflow = create_test_workflow(
        user=owner,
        tasks_count=2,
        active_task_number=2,
    )
    ancestor_task = parent_workflow.tasks.get(number=1)
    ancestor_task.performers.add(user)

    template = create_test_template(
        user=user,
        is_active=True,
        tasks_count=1,
    )
    api_client.token_authenticate(user)

    # act
    response = api_client.post(
        path=f'/templates/{template.id}/run',
        data={
            'name': 'Test name',
            'ancestor_task_id': ancestor_task.id,
        },
    )

    # assert
    assert response.status_code == 400
    message = messages.MSG_PW_0074
    assert response.data['code'] == ErrorCode.VALIDATION_ERROR
    assert response.data['message'] == message
    assert response.data['details']['name'] == 'ancestor_task_id'
    assert response.data['details']['reason'] == message


def test_run__not_performer_in_ancestor_task___validation_error(
    mocker,
    api_client,
):

    # arrange
    mocker.patch(
        'src.notifications.tasks'
        '.send_new_task_notification.delay',
    )
    mocker.patch(
        'src.analysis.services.AnalyticService.'
        'workflows_started',
    )
    mocker.patch(
        'src.processes.services.templates.'
        'integrations.TemplateIntegrationsService.api_request',
    )
    mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.sub_workflow_run_event',
    )
    account = create_test_account()
    owner = create_test_user(account=account)
    user = create_test_user(
        account=account,
        is_account_owner=False,
        email='user2@test.test',
    )
    parent_workflow = create_test_workflow(
        user=owner,
        tasks_count=1,
    )
    ancestor_task = parent_workflow.tasks.get(number=1)

    template = create_test_template(
        user=user,
        is_active=True,
        tasks_count=1,
    )
    api_client.token_authenticate(user)

    # act
    response = api_client.post(
        path=f'/templates/{template.id}/run',
        data={
            'name': 'Test name',
            'ancestor_task_id': ancestor_task.id,
        },
    )

    # assert
    assert response.status_code == 400
    message = messages.MSG_PW_0075
    assert response.data['code'] == ErrorCode.VALIDATION_ERROR
    assert response.data['message'] == message
    assert response.data['details']['name'] == 'ancestor_task_id'
    assert response.data['details']['reason'] == message


def test_run__deleted_performer_in_ancestor_task___validation_error(
    mocker,
    api_client,
):

    # arrange
    mocker.patch(
        'src.notifications.tasks'
        '.send_new_task_notification.delay',
    )
    mocker.patch(
        'src.analysis.services.AnalyticService.'
        'workflows_started',
    )
    mocker.patch(
        'src.processes.services.templates.'
        'integrations.TemplateIntegrationsService.api_request',
    )
    mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.sub_workflow_run_event',
    )
    account = create_test_account()
    create_test_user(account=account)
    user = create_test_user(
        account=account,
        is_account_owner=False,
        email='user2@test.test',
    )
    parent_workflow = create_test_workflow(
        user=user,
        tasks_count=1,
    )
    ancestor_task = parent_workflow.tasks.get(number=1)
    ancestor_task.taskperformer_set.update(
        directly_status=DirectlyStatus.DELETED,
    )

    template = create_test_template(
        user=user,
        is_active=True,
        tasks_count=1,
    )
    api_client.token_authenticate(user)

    # act
    response = api_client.post(
        path=f'/templates/{template.id}/run',
        data={
            'name': 'Test name',
            'ancestor_task_id': ancestor_task.id,
        },
    )

    # assert
    assert response.status_code == 400
    message = messages.MSG_PW_0075
    assert response.data['code'] == ErrorCode.VALIDATION_ERROR
    assert response.data['message'] == message
    assert response.data['details']['name'] == 'ancestor_task_id'
    assert response.data['details']['reason'] == message


def test_run__ancestor_group_user_only__validation_error(
    mocker,
    api_client,
):

    """
    Ghost GROUP_USER on ancestor task without USER/GROUP assignment
    → run with ancestor_task_id raises MSG_PW_0075
    """

    # arrange
    send_new_task_notification_mock = mocker.patch(
        'src.notifications.tasks'
        '.send_new_task_notification.delay',
    )
    workflows_started_mock = mocker.patch(
        'src.analysis.services.AnalyticService.'
        'workflows_started',
    )
    api_request_mock = mocker.patch(
        'src.processes.services.templates.'
        'integrations.TemplateIntegrationsService.api_request',
    )
    workflow_run_event_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    sub_workflow_run_event_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.sub_workflow_run_event',
    )
    account = create_test_account()
    owner = create_test_owner(account=account)
    user_1 = create_test_not_admin(account=account)
    parent_workflow = create_test_workflow(
        user=owner,
        tasks_count=1,
    )
    ancestor_task = parent_workflow.tasks.get(number=1)
    TaskPerformer.objects.filter(task_id=ancestor_task.id).delete()
    TaskPerformer.objects.create(
        task_id=ancestor_task.id,
        user_id=user_1.id,
        type=PerformerType.GROUP_USER,
        is_completed=True,
    )
    template = create_test_template(
        user=user_1,
        is_active=True,
        tasks_count=1,
    )
    api_client.token_authenticate(user_1)
    message = messages.MSG_PW_0075

    # act
    response = api_client.post(
        path=f'/templates/{template.id}/run',
        data={
            'name': 'Test name',
            'ancestor_task_id': ancestor_task.id,
        },
    )

    # assert
    assert response.status_code == 400
    assert response.data['code'] == ErrorCode.VALIDATION_ERROR
    assert response.data['message'] == message
    assert response.data['details']['name'] == 'ancestor_task_id'
    assert response.data['details']['reason'] == message
    send_new_task_notification_mock.assert_not_called()
    workflows_started_mock.assert_not_called()
    api_request_mock.assert_not_called()
    workflow_run_event_mock.assert_not_called()
    sub_workflow_run_event_mock.assert_not_called()


def test_run__account_owner_not_performer_in_ancestor_task__ok(
    mocker,
    api_client,
):

    # arrange
    mocker.patch(
        'src.notifications.tasks'
        '.send_new_task_notification.delay',
    )
    mocker.patch(
        'src.analysis.services.AnalyticService.'
        'workflows_started',
    )
    mocker.patch(
        'src.processes.services.templates.'
        'integrations.TemplateIntegrationsService.api_request',
    )
    mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.sub_workflow_run_event',
    )
    account = create_test_account()
    owner = create_test_user(account=account)
    user = create_test_user(
        account=account,
        is_account_owner=False,
        email='user2@test.test',
    )
    parent_workflow = create_test_workflow(
        user=user,
        tasks_count=1,
    )
    ancestor_task = parent_workflow.tasks.get(number=1)
    TaskPerformer.objects.create(
        user_id=owner.id,
        task_id=ancestor_task.id,
        directly_status=DirectlyStatus.DELETED,
    )

    template = create_test_template(
        user=user,
        is_active=True,
        tasks_count=1,
    )
    api_client.token_authenticate(user)

    # act
    response = api_client.post(
        path=f'/templates/{template.id}/run',
        data={
            'name': 'Test name',
            'ancestor_task_id': ancestor_task.id,
        },
    )

    # assert
    assert response.status_code == 200
    Workflow.objects.filter(
        id=response.data['id'],
        ancestor_task=ancestor_task,
    ).exists()


def test_run__guest_performer_in_ancestor_task__permission_denied(
    mocker,
    api_client,
):

    # arrange
    mocker.patch(
        'src.notifications.tasks'
        '.send_new_task_notification.delay',
    )
    mocker.patch(
        'src.analysis.services.AnalyticService.'
        'workflows_started',
    )
    mocker.patch(
        'src.processes.services.templates.'
        'integrations.TemplateIntegrationsService.api_request',
    )
    mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.sub_workflow_run_event',
    )
    account = create_test_account()
    owner = create_test_user(account=account)
    user = create_test_user(
        account=account,
        is_account_owner=False,
        email='user2@test.test',
    )
    parent_workflow = create_test_workflow(
        user=owner,
        tasks_count=2,
    )
    ancestor_task = parent_workflow.tasks.get(number=1)
    guest = create_test_guest(account=account)
    TaskPerformer.objects.create(
        task_id=ancestor_task.id,
        user_id=guest.id,
    )
    str_token = GuestJWTAuthService.get_str_token(
        task_id=ancestor_task.id,
        user_id=guest.id,
        account_id=account.id,
    )

    template = create_test_template(
        user=user,
        is_active=True,
        tasks_count=1,
    )

    # act
    response = api_client.post(
        path=f'/templates/{template.id}/run',
        data={
            'name': 'Test name',
            'ancestor_task_id': ancestor_task.id,
        },
        **{'X-Guest-Authorization': str_token},

    )

    # assert
    assert response.status_code == 403


# New style tests


def test_run__inactive_template__validation_error(
    mocker,
    api_client,
):
    # arrange
    user = create_test_user()
    template = create_test_template(user, is_active=False)
    wf_service_init_mock = mocker.patch.object(
        WorkflowService,
        attribute='__init__',
        return_value=None,
    )
    wf_service_create_mock = mocker.patch(
        'src.processes.services.workflows.workflow.'
        'WorkflowService.create',
    )
    action_service_init_mock = mocker.patch.object(
        WorkflowActionService,
        attribute='__init__',
        return_value=None,
    )
    start_workflow_mock = mocker.patch(
        'src.processes.services.'
        'workflow_action.WorkflowActionService.start_workflow',
    )
    api_client.token_authenticate(user)

    # act
    response = api_client.post(f'/templates/{template.id}/run')

    # assert
    assert response.status_code == 400
    assert response.data['code'] == ErrorCode.VALIDATION_ERROR
    assert response.data['message'] == messages.MSG_PW_0066
    wf_service_init_mock.assert_not_called()
    wf_service_create_mock.assert_not_called()
    action_service_init_mock.assert_not_called()
    start_workflow_mock.assert_not_called()


def test_run__all_fields__ok(
    mocker,
    api_client,
):
    # arrange
    user = create_test_user()
    template = create_test_template(user, is_active=True)
    kickoff_field = FieldTemplate.objects.create(
        name='User name',
        type=FieldType.STRING,
        is_required=True,
        kickoff=template.kickoff_instance,
        template=template,
        account=user.account,
    )
    kickoff_field_value = 'Some name'
    workflow = create_test_workflow(user=user, tasks_count=1)
    ancestor_workflow = create_test_workflow(user=user, tasks_count=1)
    ancestor_task = ancestor_workflow.tasks.get(number=1)
    wf_service_init_mock = mocker.patch.object(
        WorkflowService,
        attribute='__init__',
        return_value=None,
    )
    wf_service_create_mock = mocker.patch(
        'src.processes.services.workflows.workflow.'
        'WorkflowService.create',
        return_value=workflow,
    )
    action_service_init_mock = mocker.patch.object(
        WorkflowActionService,
        attribute='__init__',
        return_value=None,
    )
    start_workflow_mock = mocker.patch(
        'src.processes.services.'
        'workflow_action.WorkflowActionService.start_workflow',
    )
    user_provided_name = 'Some workflow'
    due_date = timezone.now() + timedelta(hours=1)

    api_client.token_authenticate(user)

    # act
    response = api_client.post(
        f'/templates/{template.id}/run',
        data={
            'name': user_provided_name,
            'due_date_tsp': due_date.timestamp(),
            'ancestor_task_id': ancestor_task.id,
            'is_urgent': True,
            'kickoff': {
                kickoff_field.api_name: kickoff_field_value,
            },
        },
    )

    # assert
    assert response.status_code == 200
    wf_service_init_mock.assert_called_once_with(
        user=user,
        is_superuser=False,
        auth_type=AuthTokenType.USER,
    )
    wf_service_create_mock.assert_called_once_with(
        instance_template=template,
        kickoff_fields_data={kickoff_field.api_name: kickoff_field_value},
        workflow_starter=user,
        user_provided_name=user_provided_name,
        is_external=False,
        is_urgent=True,
        due_date=due_date,
        ancestor_task=ancestor_task,
        user_agent='Firefox',
    )
    action_service_init_mock.assert_called_once_with(
        workflow=workflow,
        user=user,
        is_superuser=False,
        auth_type=AuthTokenType.USER,
    )
    start_workflow_mock.assert_called_once_with()


def test_run__not_conditions_run_all_tasks__ok(mocker, api_client):

    # arrange
    mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    mocker.patch(
        'src.analysis.services.AnalyticService.'
        'workflows_started',
    )
    user = create_test_user()
    template = create_test_template(
        user=user,
        is_active=True,
        tasks_count=2,
    )
    template_task_2 = template.tasks.get(number=2)
    template_task_2.conditions.all().delete()
    template_task_2.parents = []
    template_task_2.save()
    api_client.token_authenticate(user)

    # act
    response = api_client.post(f'/templates/{template.id}/run')

    # assert
    assert response.status_code == 200
    workflow = Workflow.objects.get(id=response.data['id'])
    task_1 = workflow.tasks.get(number=1)
    assert task_1.is_active
    task_2 = workflow.tasks.get(number=2)
    assert task_2.is_active


def test_run__skip_and_start_condition_not_passed__not_start_task(
    mocker,
    api_client,
):

    # arrange
    mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    mocker.patch(
        'src.analysis.services.AnalyticService.'
        'workflows_started',
    )
    user = create_test_owner()
    template = create_test_template(
        user=user,
        is_active=True,
        tasks_count=3,
    )
    template_task_3 = template.tasks.get(number=3)
    kickoff_field = FieldTemplate.objects.create(
        name='Skip third task',
        type=FieldType.STRING,
        is_required=True,
        kickoff=template.kickoff_instance,
        template=template,
        account=user.account,
    )
    condition_template = ConditionTemplate.objects.create(
        task=template_task_3,
        action=ConditionAction.SKIP_TASK,
        order=2,
        template=template,
    )
    rule = RuleTemplate.objects.create(
        condition=condition_template,
        template=template,
    )
    PredicateTemplate.objects.create(
        rule=rule,
        operator=PredicateOperator.EQUAL,
        field_type=FieldType.STRING,
        field=kickoff_field.api_name,
        value='Yes',
        template=template,
    )
    api_client.token_authenticate(user)

    # act
    response = api_client.post(
        f'/templates/{template.id}/run',
        data={
            'kickoff': {
                kickoff_field.api_name: 'No',
            },
        },
    )

    # assert
    assert response.status_code == 200
    workflow = Workflow.objects.get(id=response.data['id'])
    assert workflow.tasks.get(number=1).is_active
    assert workflow.tasks.get(number=2).is_pending
    assert workflow.tasks.get(number=3).is_pending


def test_run__wf_name_template_with_workflow_id__ok(
    mocker,
    api_client,
):

    # arrange
    mocker.patch(
        'src.notifications.tasks'
        '.send_new_task_notification.delay',
    )
    mocker.patch(
        'src.analysis.services.AnalyticService.'
        'workflows_started',
    )
    mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    user = create_test_user()
    api_client.token_authenticate(user)
    template_name = 'Test Template'
    wf_name_template = '{{ workflow-id }}'
    template = create_test_template(
        user=user,
        is_active=True,
        tasks_count=1,
        name=template_name,
        wf_name_template=wf_name_template,
    )

    # act
    response = api_client.post(
        path=f'/templates/{template.id}/run',
    )

    # assert
    assert response.status_code == 200
    workflow = Workflow.objects.get(id=response.data['id'])
    expected_name = str(workflow.id)
    assert workflow.name == expected_name
    assert workflow.name_template == expected_name


def test_run__wf_name_template_with_workflow_id_and_other_vars__ok(
    mocker,
    api_client,
):

    # arrange
    mocker.patch(
        'src.notifications.tasks'
        '.send_new_task_notification.delay',
    )
    mocker.patch(
        'src.analysis.services.AnalyticService.'
        'workflows_started',
    )
    mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    user = create_test_user()
    api_client.token_authenticate(user)
    template_name = 'Test Template'
    wf_name_template = '{{ template-name }} #{{ workflow-id }} - {{ date }}'
    template = create_test_template(
        user=user,
        is_active=True,
        tasks_count=1,
        name=template_name,
        wf_name_template=wf_name_template,
    )

    date = timezone.datetime(
        year=2024,
        month=8,
        day=28,
        hour=10,
        minute=41,
        tzinfo=ZoneInfo('UTC'),
    )
    mocker.patch('django.utils.timezone.now', return_value=date)

    # act
    response = api_client.post(
        path=f'/templates/{template.id}/run',
    )

    # assert
    assert response.status_code == 200
    workflow = Workflow.objects.get(id=response.data['id'])
    formatted_date = 'Aug 28, 2024, 10:41AM'
    expected_name = f'{template_name} #{workflow.id} - {formatted_date}'
    assert workflow.name == expected_name
    assert workflow.name_template == expected_name


def test_run__group_performers__ok(mocker, api_client):

    # arrange
    mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    mocker.patch(
        'src.analysis.services.AnalyticService.'
        'workflows_started',
    )
    send_new_task_websocket_mock = mocker.patch(
        'src.notifications.tasks.send_new_task_websocket.delay',
    )
    account = create_test_account()
    owner = create_test_owner(account=account)
    template = create_test_template(
        user=owner,
        is_active=True,
        tasks_count=1,

    )
    template_task = template.tasks.get(number=1)
    user_1 = create_test_admin(account=account)
    user_2 = create_test_not_admin(account=account)
    group = create_test_group(account=account, users=[user_1, user_2])
    template_task.delete_raw_performers()
    template_task.add_raw_performer(
        group=group,
        performer_type=PerformerType.GROUP,
    )

    api_client.token_authenticate(owner)

    # act
    response = api_client.post(f'/templates/{template.id}/run')

    # assert
    assert response.status_code == 200
    workflow = Workflow.objects.get(id=response.data['id'])
    task = workflow.tasks.get(number=1)
    send_new_task_websocket_mock.assert_called_once_with(
        logging=account.log_api_requests,
        task_id=task.id,
        recipients=[
            (user_1.id, user_1.email, user_1.is_new_tasks_subscriber),
            (user_2.id, user_2.email, user_2.is_new_tasks_subscriber),
        ],
        account_id=account.id,
        task_data=task.get_data_for_list(),
    )


def test_run__template_viewer_user__ok(mocker, api_client):
    """
    Template viewer (user) should be able to run workflow from template.
    """

    # arrange
    mocker.patch(
        'src.notifications.tasks'
        '.send_new_task_notification.delay',
    )
    mocker.patch(
        'src.analysis.services.AnalyticService.'
        'workflows_started',
    )
    mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    account = create_test_account()
    template_owner = create_test_user(
        email='owner@test.test',
        account=account,
        is_account_owner=True,
    )
    template = create_test_template(
        user=template_owner,
        is_active=True,
        tasks_count=1,
    )

    viewer_user = create_test_user(
        account=account,
        email='viewer@test.test',
        is_account_owner=False,
        is_admin=False,
    )
    TemplateOwner.objects.create(
        role=OwnerRole.VIEWER,
        template=template,
        type=OwnerType.USER,
        user=viewer_user,
        account=account,
    )

    api_client.token_authenticate(viewer_user)

    # act
    response = api_client.post(
        path=f'/templates/{template.id}/run',
        data={'name': 'Test workflow'},
    )

    # assert
    assert response.status_code == 200
    assert Workflow.objects.filter(id=response.data['id']).exists()


def test_run__template_viewer_group__ok(mocker, api_client):
    """
    Template viewer (via group) should be able to run workflow from template.
    """

    # arrange
    mocker.patch(
        'src.notifications.tasks'
        '.send_new_task_notification.delay',
    )
    mocker.patch(
        'src.analysis.services.AnalyticService.'
        'workflows_started',
    )
    mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    account = create_test_account()
    template_owner = create_test_user(
        email='owner@test.test',
        account=account,
        is_account_owner=True,
    )
    template = create_test_template(
        user=template_owner,
        is_active=True,
        tasks_count=1,
    )

    viewer_user = create_test_user(
        account=account,
        email='viewer@test.test',
        is_account_owner=False,
        is_admin=False,
    )
    group = create_test_group(account=account, name='Viewers Group')
    group.users.add(viewer_user)

    TemplateOwner.objects.create(
        role=OwnerRole.VIEWER,
        template=template,
        type=OwnerType.GROUP,
        group=group,
        account=account,
    )

    api_client.token_authenticate(viewer_user)

    # act
    response = api_client.post(
        path=f'/templates/{template.id}/run',
        data={'name': 'Test workflow'},
    )

    # assert
    assert response.status_code == 200
    assert Workflow.objects.filter(id=response.data['id']).exists()


def test_run__template_owner_not_admin__ok(mocker, api_client):
    """
    Template owner (non-admin) should be able to run workflow from template.
    """

    # arrange
    mocker.patch(
        'src.notifications.tasks'
        '.send_new_task_notification.delay',
    )
    mocker.patch(
        'src.analysis.services.AnalyticService.'
        'workflows_started',
    )
    mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    account = create_test_account()
    account_owner = create_test_user(
        email='account_owner@test.test',
        account=account,
        is_account_owner=True,
    )
    template = create_test_template(
        user=account_owner,
        is_active=True,
        tasks_count=1,
    )

    owner_user = create_test_user(
        account=account,
        email='owner@test.test',
        is_account_owner=False,
        is_admin=False,
    )
    TemplateOwner.objects.create(
        role=OwnerRole.OWNER,
        template=template,
        type=OwnerType.USER,
        user=owner_user,
        account=account,
    )

    api_client.token_authenticate(owner_user)

    # act
    response = api_client.post(
        path=f'/templates/{template.id}/run',
        data={'name': 'Test workflow'},
    )

    # assert
    assert response.status_code == 200
    assert Workflow.objects.filter(id=response.data['id']).exists()


def test_run__template_starter_not_admin__ok(mocker, api_client):
    """
    Template starter (non-admin) should be able to run workflow from template.
    """

    # arrange
    mocker.patch(
        'src.notifications.tasks'
        '.send_new_task_notification.delay',
    )
    mocker.patch(
        'src.analysis.services.AnalyticService.'
        'workflows_started',
    )
    mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    account = create_test_account()
    account_owner = create_test_user(
        email='account_owner@test.test',
        account=account,
        is_account_owner=True,
    )
    template = create_test_template(
        user=account_owner,
        is_active=True,
        tasks_count=1,
    )

    starter_user = create_test_user(
        account=account,
        email='starter@test.test',
        is_account_owner=False,
        is_admin=False,
    )
    TemplateOwner.objects.create(
        role=OwnerRole.STARTER,
        template=template,
        type=OwnerType.USER,
        user=starter_user,
        account=account,
    )

    api_client.token_authenticate(starter_user)

    # act
    response = api_client.post(
        path=f'/templates/{template.id}/run',
        data={'name': 'Test workflow'},
    )

    # assert
    assert response.status_code == 200
    assert Workflow.objects.filter(id=response.data['id']).exists()


def test_run__kickoff_with_one_fieldset__ok(mocker, api_client):

    """ Kickoff with one fieldset creates FieldSet. """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    template = create_test_template(
        user=user,
        is_active=True,
        tasks_count=1,
    )
    fs_title = 'Some title'
    fs_description = 'Some desc'
    fs_name = 'Some name'
    fs_order = 3
    label_position = LabelPosition.LEFT
    layout = FieldSetLayout.HORIZONTAL
    rule_operator = FieldSetRuleOperator.SUM_EQUAL
    rule_value = '100'
    shared_fieldset = create_test_shared_fieldset(
        account=account,
        title=fs_title,
        description=fs_description,
        name=fs_name,
        label_position=label_position,
        layout=layout,
        rule_operator=rule_operator,
        rule_value=rule_value,
    )
    fieldset_template = create_test_fieldset_template(
        account=user.account,
        template=template,
        kickoff=template.kickoff_instance,
        order=fs_order,
        shared_fieldset=shared_fieldset,
    )
    field_template = fieldset_template.fields.first()
    field_value = '100'
    mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    mocker.patch(
        'src.analysis.services.AnalyticService.'
        'workflows_started',
    )
    api_client.token_authenticate(user)

    # act
    response = api_client.post(
        path=f'/templates/{template.id}/run',
        data={
            'kickoff': {
                field_template.api_name: field_value,
            },
        },
    )

    # assert
    assert response.status_code == 200
    workflow = Workflow.objects.get(id=response.data['id'])
    kickoff_value = KickoffValue.objects.get(workflow=workflow)
    assert kickoff_value.fieldsets.count() == 1
    fieldset = kickoff_value.fieldsets.first()
    assert fieldset.name == fieldset_template.name
    assert fieldset.api_name == fieldset_template.api_name
    fieldsets_data = response.data['kickoff']['fieldsets']
    assert len(fieldsets_data) == 1
    fieldset_data = fieldsets_data[0]
    assert fieldset_data['id'] == fieldset.id
    assert fieldset_data['api_name'] == fieldset_template.api_name
    assert fieldset_data['name'] == fs_name
    assert fieldset_data['description'] == fs_description
    assert fieldset_data['order'] == fs_order
    assert fieldset_data['label_position'] == fieldset_template.label_position
    assert fieldset_data['layout'] == fieldset_template.layout

    assert len(fieldset_data['fields']) == 1
    field_data = fieldset_data['fields'][0]
    assert field_data['id']
    assert field_data['api_name'] == field_template.api_name
    assert field_data['name'] == field_template.name
    assert field_data['type'] == field_template.type
    assert field_data['order'] == field_template.order
    assert field_data['is_required'] == field_template.is_required
    assert field_data['is_hidden'] == field_template.is_hidden
    assert field_data['description'] == field_template.description
    assert field_data['value'] == field_value
    assert field_data['markdown_value'] == field_value
    assert field_data['clear_value'] == field_value
    assert field_data['user_id'] is None
    assert field_data['group_id'] is None
    assert field_data['selections'] == []


def test_run__kickoff_with_multiple_fieldsets__ok(mocker, api_client):

    """ Multiple fieldsets created with correct order. """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    template = create_test_template(
        user=user,
        is_active=True,
        tasks_count=1,
    )
    kickoff = template.kickoff_instance
    shared_fieldset_1 = create_test_shared_fieldset(
        account=account,
        title='First fieldset',
    )
    fieldset_1 = create_test_fieldset_template(
        account=user.account,
        template=template,
        kickoff=kickoff,
        order=0,
        shared_fieldset=shared_fieldset_1,
    )
    shared_fieldset_2 = create_test_shared_fieldset(
        account=account,
        title='Second fieldset',
    )
    fieldset_2 = create_test_fieldset_template(
        account=user.account,
        template=template,
        kickoff=kickoff,
        order=1,
        shared_fieldset=shared_fieldset_2,
    )
    field_1 = fieldset_1.fields.first()
    field_2 = fieldset_2.fields.first()
    field_value_1 = 'value 1'
    field_value_2 = 'value 2'
    mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    mocker.patch(
        'src.analysis.services.AnalyticService.'
        'workflows_started',
    )
    api_client.token_authenticate(user)

    # act
    response = api_client.post(
        path=f'/templates/{template.id}/run',
        data={
            'kickoff': {
                field_1.api_name: field_value_1,
                field_2.api_name: field_value_2,
            },
        },
    )

    # assert
    assert response.status_code == 200
    workflow = Workflow.objects.get(id=response.data['id'])
    kickoff_value = KickoffValue.objects.get(
        workflow=workflow,
    )
    assert kickoff_value.fieldsets.count() == 2
    fieldsets_data = response.data['kickoff']['fieldsets']
    assert len(fieldsets_data) == 2
    assert fieldsets_data[0]['title'] == fieldset_2.title
    assert fieldsets_data[0]['order'] == 1
    assert fieldsets_data[1]['title'] == fieldset_1.title
    assert fieldsets_data[1]['order'] == 0


def test_run__kickoff_fieldset_and_standalone__ok(
    mocker,
    api_client,
):

    """ Fieldset and standalone field both created. """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    template = create_test_template(
        user=user,
        is_active=True,
        tasks_count=1,
    )
    fieldset_template = create_test_fieldset_template(
        account=user.account,
        template=template,
        kickoff=template.kickoff_instance,
        order=0,
    )
    field_template_1 = fieldset_template.fields.first()
    field_template_2 = FieldTemplate.objects.create(
        name='Standalone field',
        type=FieldType.STRING,
        is_required=False,
        kickoff=template.kickoff_instance,
        template=template,
        account=user.account,
    )
    field_value_1 = 'fieldset field value'
    field_value_2 = 'standalone field value'
    wf_run_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    analytics_mock = mocker.patch(
        'src.analysis.services.AnalyticService.'
        'workflows_started',
    )
    api_client.token_authenticate(user)

    # act
    response = api_client.post(
        path=f'/templates/{template.id}/run',
        data={
            'kickoff': {
                field_template_1.api_name: field_value_1,
                field_template_2.api_name: field_value_2,
            },
        },
    )

    # assert
    wf_run_mock.assert_called_once()
    analytics_mock.assert_called_once()
    assert response.status_code == 200
    workflow = Workflow.objects.get(id=response.data['id'])
    kickoff_value = workflow.kickoff_instance
    assert kickoff_value.output.count() == 1
    assert kickoff_value.output.get(api_name=field_template_2.api_name)

    assert kickoff_value.fieldsets.count() == 1
    fieldset = kickoff_value.fieldsets.get(api_name=fieldset_template.api_name)
    assert fieldset.fields.get(api_name=field_template_1.api_name)

    fieldset_fields_data = response.data['kickoff']['fieldsets'][0]['fields']
    assert len(fieldset_fields_data) == 1
    assert fieldset_fields_data[0]['api_name'] == field_template_1.api_name

    fields_data = response.data['kickoff']['output']
    assert len(fields_data) == 1
    assert fields_data[0]['api_name'] == field_template_2.api_name


def test_run__kickoff_fieldset_sum_equal__ok(
    mocker,
    api_client,
):

    """ Fieldset sum_equal rule passes on correct sum. """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    template = create_test_template(
        user=user,
        is_active=True,
        tasks_count=1,
    )
    fieldset_template = create_test_fieldset_template(
        account=user.account,
        template=template,
        kickoff=template.kickoff_instance,
        order=0,
        rule_operator=FieldSetRuleOperator.SUM_EQUAL,
        rule_value='100',
    )
    field_1 = fieldset_template.fields.first()
    field_2 = FieldTemplate.objects.create(
        name='Second number',
        type=FieldType.NUMBER,
        fieldset=fieldset_template,
        template=template,
        order=2,
        api_name=(
            f'{fieldset_template.api_name}-field-2'
        ),
        account=user.account,
    )
    ruleset_template = fieldset_template.rulesets.first()
    ruleset_template.fields.add(field_1, field_2)
    wf_run_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    analytics_mock = mocker.patch(
        'src.analysis.services.AnalyticService.'
        'workflows_started',
    )
    api_client.token_authenticate(user)

    # act
    response = api_client.post(
        path=f'/templates/{template.id}/run',
        data={
            'kickoff': {
                field_1.api_name: 60,
                field_2.api_name: 40,
            },
        },
    )

    # assert
    assert response.status_code == 200
    workflow = Workflow.objects.get(id=response.data['id'])
    kickoff_value = KickoffValue.objects.get(
        workflow=workflow,
    )
    fieldset = kickoff_value.fieldsets.first()
    assert fieldset.fields.count() == 2
    assert fieldset.rulesets.count() == 1
    wf_run_mock.assert_called_once()
    analytics_mock.assert_called_once()


def test_run__kickoff_fieldset_sum_equal__validation_error(
    mocker,
    api_client,
):

    """ Fieldset sum_equal returns 400 on wrong sum. """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    template = create_test_template(
        user=user,
        is_active=True,
        tasks_count=1,
    )
    fieldset_template = create_test_fieldset_template(
        account=user.account,
        template=template,
        kickoff=template.kickoff_instance,
        order=0,
        rule_operator=FieldSetRuleOperator.SUM_EQUAL,
        rule_value='100',
    )
    field_1 = fieldset_template.fields.first()
    field_2 = FieldTemplate.objects.create(
        name='Second number',
        type=FieldType.NUMBER,
        fieldset=fieldset_template,
        template=template,
        order=2,
        api_name=(
            f'{fieldset_template.api_name}-field-2'
        ),
        account=user.account,
    )
    ruleset_template = fieldset_template.rulesets.first()
    ruleset_template.fields.add(field_1, field_2)
    wf_run_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    analytics_mock = mocker.patch(
        'src.analysis.services.AnalyticService.'
        'workflows_started',
    )
    api_client.token_authenticate(user)

    # act
    response = api_client.post(
        path=f'/templates/{template.id}/run',
        data={
            'kickoff': {
                field_1.api_name: 60,
                field_2.api_name: 50,
            },
        },
    )

    # assert
    assert response.status_code == 400
    assert response.data['code'] == ErrorCode.VALIDATION_ERROR
    assert response.data['message'] == MSG_FS_0002('100')
    wf_run_mock.assert_not_called()
    analytics_mock.assert_not_called()


def test_run__field_rulesets_copied_to_workflow_fields__ok(
    mocker,
    api_client,
):
    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    template = create_test_template(
        user=user,
        is_active=True,
        tasks_count=1,
    )
    source_field = FieldTemplate.objects.create(
        name='Source',
        type=FieldType.STRING,
        kickoff=template.kickoff_instance,
        template=template,
        order=1,
        api_name='source-field',
        account=account,
    )
    task_template = template.tasks.first()
    target_field = FieldTemplate.objects.create(
        name='Target',
        type=FieldType.STRING,
        task=task_template,
        template=template,
        order=1,
        api_name='target-field',
        account=account,
    )
    create_test_field_show_ruleset(
        account=account,
        template=template,
        field=target_field,
        source_field_api_name=source_field.api_name,
        ruleset_api_name='target-ruleset',
        group_or_api_name='target-group-or',
        group_and_api_name='target-group-and',
        name='Show target',
        operator=FieldRuleOperator.EQUAL,
        value='yes',
    )
    mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    mocker.patch(
        'src.analysis.services.AnalyticService.'
        'workflows_started',
    )
    api_client.token_authenticate(user)

    # act
    response = api_client.post(
        path=f'/templates/{template.id}/run',
        data={
            'kickoff': {
                source_field.api_name: 'yes',
            },
        },
    )

    # assert
    assert response.status_code == 200
    workflow = Workflow.objects.get(id=response.data['id'])
    target_task_field = TaskField.objects.get(
        workflow=workflow,
        api_name='target-field',
    )
    ruleset = target_task_field.rulesets.first()
    assert ruleset is not None
    assert ruleset.api_name == 'target-ruleset'
    assert ruleset.name == 'Show target'
    assert ruleset.type == FieldRuleType.SHOW
    assert ruleset.order == 0

    group_or = ruleset.groups_or.first()
    assert group_or is not None
    assert group_or.api_name == 'target-group-or'

    group_and = group_or.groups_and.first()
    assert group_and is not None
    assert group_and.api_name == 'target-group-and'
    assert group_and.field == source_field.api_name
    assert group_and.operator == FieldRuleOperator.EQUAL
    assert group_and.value == 'yes'


def test_run__field_ruleset_show_rule__updates_is_hidden(
    mocker,
    api_client,
):
    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    template = create_test_template(
        user=user,
        is_active=True,
        tasks_count=1,
    )
    source_field = FieldTemplate.objects.create(
        name='Source',
        type=FieldType.STRING,
        kickoff=template.kickoff_instance,
        template=template,
        order=1,
        api_name='source-field',
        account=account,
    )
    task_template = template.tasks.first()
    target_field = FieldTemplate.objects.create(
        name='Target',
        type=FieldType.STRING,
        task=task_template,
        template=template,
        order=1,
        api_name='target-field',
        account=account,
    )
    create_test_field_show_ruleset(
        account=account,
        template=template,
        field=target_field,
        source_field_api_name=source_field.api_name,
        ruleset_api_name='target-ruleset',
        operator=FieldRuleOperator.EQUAL,
        value='yes',
    )
    mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    mocker.patch(
        'src.analysis.services.AnalyticService.'
        'workflows_started',
    )
    api_client.token_authenticate(user)

    # act
    response = api_client.post(
        path=f'/templates/{template.id}/run',
        data={
            'kickoff': {
                source_field.api_name: 'no',
            },
        },
    )

    # assert
    assert response.status_code == 200
    workflow = Workflow.objects.get(id=response.data['id'])
    target_task_field = TaskField.objects.get(
        workflow=workflow,
        api_name='target-field',
    )
    assert target_task_field.is_hidden is True


def test_run__kickoff_field_ruleset_validator_fails__validation_error(
    mocker,
    api_client,
):
    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    template = create_test_template(
        user=user,
        is_active=True,
        tasks_count=1,
    )
    field = FieldTemplate.objects.create(
        name='Score',
        type=FieldType.NUMBER,
        kickoff=template.kickoff_instance,
        template=template,
        order=1,
        api_name='score-field',
        account=account,
    )
    ruleset = FieldTemplateRuleSet.objects.create(
        account=account,
        template=template,
        field=field,
        api_name='score-validator-ruleset',
        name='Score validator',
        type=FieldRuleType.VALIDATOR,
        message='Score must be greater than 10',
        order=0,
    )
    group_or = FieldTemplateRuleGroupOr.objects.create(
        account=account,
        template=template,
        ruleset=ruleset,
        api_name='score-val-group-or',
    )
    FieldTemplateRuleGroupAnd.objects.create(
        account=account,
        template=template,
        group_or=group_or,
        api_name='score-val-group-and',
        field=field.api_name,
        operator=FieldRuleOperator.GREATER_THAN,
        value='10',
    )
    wf_run_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    analytics_mock = mocker.patch(
        'src.analysis.services.AnalyticService.'
        'workflows_started',
    )
    api_client.token_authenticate(user)

    # act
    response = api_client.post(
        path=f'/templates/{template.id}/run',
        data={
            'kickoff': {
                field.api_name: 5,
            },
        },
    )

    # assert
    assert response.status_code == 400
    assert response.data['code'] == ErrorCode.VALIDATION_ERROR
    assert response.data['message'] == 'Score must be greater than 10'
    assert response.data['details']['api_name'] == 'score-field'
    assert not Workflow.objects.filter(template=template).exists()
    wf_run_mock.assert_not_called()
    analytics_mock.assert_not_called()


def test_run__field_ruleset_show_rule__source_yes__target_visible(
    mocker,
    api_client,
):

    """ Show rule: source='yes' matches → target visible. """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    template = create_test_template(
        user=user,
        is_active=True,
        tasks_count=1,
    )
    source_field = FieldTemplate.objects.create(
        name='Source',
        type=FieldType.STRING,
        kickoff=template.kickoff_instance,
        template=template,
        order=1,
        api_name='source-field',
        account=account,
    )
    task_template = template.tasks.first()
    target_field = FieldTemplate.objects.create(
        name='Target',
        type=FieldType.STRING,
        task=task_template,
        template=template,
        order=1,
        api_name='target-field',
        account=account,
    )
    create_test_field_show_ruleset(
        account=account,
        template=template,
        field=target_field,
        source_field_api_name=source_field.api_name,
        ruleset_api_name='target-ruleset',
        operator=FieldRuleOperator.EQUAL,
        value='yes',
    )
    wf_run_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    analytics_mock = mocker.patch(
        'src.analysis.services.AnalyticService.'
        'workflows_started',
    )
    api_client.token_authenticate(user)

    # act
    response = api_client.post(
        path=f'/templates/{template.id}/run',
        data={
            'kickoff': {
                source_field.api_name: 'yes',
            },
        },
    )

    # assert
    assert response.status_code == 200
    workflow = Workflow.objects.get(
        id=response.data['id'],
    )
    target_task_field = TaskField.objects.get(
        workflow=workflow,
        api_name='target-field',
    )
    assert target_task_field.is_hidden is False
    wf_run_mock.assert_called_once_with(
        workflow=workflow,
        user=user,
    )
    analytics_mock.assert_called_once_with(
        workflow=workflow,
        auth_type=AuthTokenType.USER,
        is_superuser=False,
        user=user,
    )


def test_run__field_without_show_rulesets__is_hidden_default_false(
    mocker,
    api_client,
):

    """ Field without show rulesets has is_hidden=False. """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    template = create_test_template(
        user=user,
        is_active=True,
        tasks_count=1,
    )
    task_template = template.tasks.first()
    FieldTemplate.objects.create(
        name='Target',
        type=FieldType.STRING,
        task=task_template,
        template=template,
        order=1,
        api_name='target-field',
        account=account,
    )
    wf_run_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    analytics_mock = mocker.patch(
        'src.analysis.services.AnalyticService.'
        'workflows_started',
    )
    api_client.token_authenticate(user)

    # act
    response = api_client.post(
        path=f'/templates/{template.id}/run',
        data={'kickoff': {}},
    )

    # assert
    assert response.status_code == 200
    workflow = Workflow.objects.get(
        id=response.data['id'],
    )
    target_task_field = TaskField.objects.get(
        workflow=workflow,
        api_name='target-field',
    )
    assert target_task_field.is_hidden is False
    wf_run_mock.assert_called_once_with(
        workflow=workflow,
        user=user,
    )
    analytics_mock.assert_called_once_with(
        workflow=workflow,
        auth_type=AuthTokenType.USER,
        is_superuser=False,
        user=user,
    )


def test_run__two_show_rulesets_one_passes__target_visible(
    mocker,
    api_client,
):

    """ Two show rulesets (OR), one passes → visible. """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    template = create_test_template(
        user=user,
        is_active=True,
        tasks_count=1,
    )
    source_field = FieldTemplate.objects.create(
        name='Source',
        type=FieldType.STRING,
        kickoff=template.kickoff_instance,
        template=template,
        order=1,
        api_name='source-field',
        account=account,
    )
    task_template = template.tasks.first()
    target_field = FieldTemplate.objects.create(
        name='Target',
        type=FieldType.STRING,
        task=task_template,
        template=template,
        order=1,
        api_name='target-field',
        account=account,
    )
    create_test_field_show_ruleset(
        account=account,
        template=template,
        field=target_field,
        source_field_api_name=source_field.api_name,
        ruleset_api_name='target-ruleset-1',
        group_or_api_name='target-group-or-1',
        group_and_api_name='target-group-and-1',
        name='Show rule 1',
        operator=FieldRuleOperator.EQUAL,
        value='yes',
        order=0,
    )
    create_test_field_show_ruleset(
        account=account,
        template=template,
        field=target_field,
        source_field_api_name=source_field.api_name,
        ruleset_api_name='target-ruleset-2',
        group_or_api_name='target-group-or-2',
        group_and_api_name='target-group-and-2',
        name='Show rule 2',
        operator=FieldRuleOperator.EQUAL,
        value='foo',
        order=1,
    )
    wf_run_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    analytics_mock = mocker.patch(
        'src.analysis.services.AnalyticService.'
        'workflows_started',
    )
    api_client.token_authenticate(user)

    # act
    response = api_client.post(
        path=f'/templates/{template.id}/run',
        data={
            'kickoff': {
                source_field.api_name: 'yes',
            },
        },
    )

    # assert
    assert response.status_code == 200
    workflow = Workflow.objects.get(
        id=response.data['id'],
    )
    target_task_field = TaskField.objects.get(
        workflow=workflow,
        api_name='target-field',
    )
    assert target_task_field.is_hidden is False
    wf_run_mock.assert_called_once_with(
        workflow=workflow,
        user=user,
    )
    analytics_mock.assert_called_once_with(
        workflow=workflow,
        auth_type=AuthTokenType.USER,
        is_superuser=False,
        user=user,
    )


def test_run__two_show_rulesets_none_passes__target_hidden(
    mocker,
    api_client,
):

    """ Two show rulesets (OR), none passes → hidden. """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    template = create_test_template(
        user=user,
        is_active=True,
        tasks_count=1,
    )
    source_field = FieldTemplate.objects.create(
        name='Source',
        type=FieldType.STRING,
        kickoff=template.kickoff_instance,
        template=template,
        order=1,
        api_name='source-field',
        account=account,
    )
    task_template = template.tasks.first()
    target_field = FieldTemplate.objects.create(
        name='Target',
        type=FieldType.STRING,
        task=task_template,
        template=template,
        order=1,
        api_name='target-field',
        account=account,
    )
    create_test_field_show_ruleset(
        account=account,
        template=template,
        field=target_field,
        source_field_api_name=source_field.api_name,
        ruleset_api_name='target-ruleset-1',
        group_or_api_name='target-group-or-1',
        group_and_api_name='target-group-and-1',
        name='Show rule 1',
        operator=FieldRuleOperator.EQUAL,
        value='foo',
        order=0,
    )
    create_test_field_show_ruleset(
        account=account,
        template=template,
        field=target_field,
        source_field_api_name=source_field.api_name,
        ruleset_api_name='target-ruleset-2',
        group_or_api_name='target-group-or-2',
        group_and_api_name='target-group-and-2',
        name='Show rule 2',
        operator=FieldRuleOperator.EQUAL,
        value='bar',
        order=1,
    )
    wf_run_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    analytics_mock = mocker.patch(
        'src.analysis.services.AnalyticService.'
        'workflows_started',
    )
    api_client.token_authenticate(user)

    # act
    response = api_client.post(
        path=f'/templates/{template.id}/run',
        data={
            'kickoff': {
                source_field.api_name: 'no',
            },
        },
    )

    # assert
    assert response.status_code == 200
    workflow = Workflow.objects.get(
        id=response.data['id'],
    )
    target_task_field = TaskField.objects.get(
        workflow=workflow,
        api_name='target-field',
    )
    assert target_task_field.is_hidden is True
    wf_run_mock.assert_called_once_with(
        workflow=workflow,
        user=user,
    )
    analytics_mock.assert_called_once_with(
        workflow=workflow,
        auth_type=AuthTokenType.USER,
        is_superuser=False,
        user=user,
    )


def test_run__kickoff_field_ruleset_validator_passes__ok(
    mocker,
    api_client,
):

    """ Validator GT 10 passes with value=15. """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    template = create_test_template(
        user=user,
        is_active=True,
        tasks_count=1,
    )
    field = FieldTemplate.objects.create(
        name='Score',
        type=FieldType.NUMBER,
        kickoff=template.kickoff_instance,
        template=template,
        order=1,
        api_name='score-field',
        account=account,
    )
    ruleset = FieldTemplateRuleSet.objects.create(
        account=account,
        template=template,
        field=field,
        api_name='score-validator-ruleset',
        name='Score validator',
        type=FieldRuleType.VALIDATOR,
        message='Score must be greater than 10',
        order=0,
    )
    group_or = FieldTemplateRuleGroupOr.objects.create(
        account=account,
        template=template,
        ruleset=ruleset,
        api_name='score-val-group-or',
    )
    FieldTemplateRuleGroupAnd.objects.create(
        account=account,
        template=template,
        group_or=group_or,
        api_name='score-val-group-and',
        field=field.api_name,
        operator=FieldRuleOperator.GREATER_THAN,
        value='10',
    )
    wf_run_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    analytics_mock = mocker.patch(
        'src.analysis.services.AnalyticService.'
        'workflows_started',
    )
    api_client.token_authenticate(user)

    # act
    response = api_client.post(
        path=f'/templates/{template.id}/run',
        data={
            'kickoff': {
                field.api_name: 15,
            },
        },
    )

    # assert
    assert response.status_code == 200
    workflow = Workflow.objects.get(
        id=response.data['id'],
    )
    wf_run_mock.assert_called_once_with(
        workflow=workflow,
        user=user,
    )
    analytics_mock.assert_called_once_with(
        workflow=workflow,
        auth_type=AuthTokenType.USER,
        is_superuser=False,
        user=user,
    )


def test_run__kickoff_field_ruleset_validator_no_message__default_msg(
    mocker,
    api_client,
):

    """ Validator without message uses default MSG_PW_0094. """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    template = create_test_template(
        user=user,
        is_active=True,
        tasks_count=1,
    )
    field = FieldTemplate.objects.create(
        name='Score',
        type=FieldType.NUMBER,
        kickoff=template.kickoff_instance,
        template=template,
        order=1,
        api_name='score-field',
        account=account,
    )
    ruleset = FieldTemplateRuleSet.objects.create(
        account=account,
        template=template,
        field=field,
        api_name='score-validator-ruleset',
        name='Score validator',
        type=FieldRuleType.VALIDATOR,
        order=0,
    )
    group_or = FieldTemplateRuleGroupOr.objects.create(
        account=account,
        template=template,
        ruleset=ruleset,
        api_name='score-val-group-or',
    )
    FieldTemplateRuleGroupAnd.objects.create(
        account=account,
        template=template,
        group_or=group_or,
        api_name='score-val-group-and',
        field=field.api_name,
        operator=FieldRuleOperator.GREATER_THAN,
        value='10',
    )
    wf_run_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    analytics_mock = mocker.patch(
        'src.analysis.services.AnalyticService.'
        'workflows_started',
    )
    api_client.token_authenticate(user)

    # act
    response = api_client.post(
        path=f'/templates/{template.id}/run',
        data={
            'kickoff': {
                field.api_name: 5,
            },
        },
    )

    # assert
    assert response.status_code == 400
    assert (
        response.data['code']
        == ErrorCode.VALIDATION_ERROR
    )
    assert (
        response.data['message'] == str(MSG_PW_0094)
    )
    assert not Workflow.objects.filter(
        template=template,
    ).exists()
    wf_run_mock.assert_not_called()
    analytics_mock.assert_not_called()


def test_run__kickoff_field_hidden_skips_validator__ok(
    mocker,
    api_client,
):

    """ Hidden kickoff field skips validator. """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    template = create_test_template(
        user=user,
        is_active=True,
        tasks_count=1,
    )
    source_field = FieldTemplate.objects.create(
        name='Source',
        type=FieldType.STRING,
        kickoff=template.kickoff_instance,
        template=template,
        order=1,
        api_name='source-field',
        account=account,
    )
    target_field = FieldTemplate.objects.create(
        name='Score',
        type=FieldType.NUMBER,
        kickoff=template.kickoff_instance,
        template=template,
        order=2,
        api_name='score-field',
        account=account,
    )
    create_test_field_show_ruleset(
        account=account,
        template=template,
        field=target_field,
        source_field_api_name=source_field.api_name,
        ruleset_api_name='show-ruleset',
        operator=FieldRuleOperator.EQUAL,
        value='yes',
    )
    val_ruleset = FieldTemplateRuleSet.objects.create(
        account=account,
        template=template,
        field=target_field,
        api_name='val-ruleset',
        name='Score validator',
        type=FieldRuleType.VALIDATOR,
        message='Score must be greater than 10',
        order=1,
    )
    val_group_or = (
        FieldTemplateRuleGroupOr.objects.create(
            account=account,
            template=template,
            ruleset=val_ruleset,
            api_name='val-group-or',
        )
    )
    FieldTemplateRuleGroupAnd.objects.create(
        account=account,
        template=template,
        group_or=val_group_or,
        api_name='val-group-and',
        field=target_field.api_name,
        operator=FieldRuleOperator.GREATER_THAN,
        value='10',
    )
    wf_run_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    analytics_mock = mocker.patch(
        'src.analysis.services.AnalyticService.'
        'workflows_started',
    )
    api_client.token_authenticate(user)

    # act
    response = api_client.post(
        path=f'/templates/{template.id}/run',
        data={
            'kickoff': {
                source_field.api_name: 'no',
                target_field.api_name: 5,
            },
        },
    )

    # assert
    assert response.status_code == 200
    workflow = Workflow.objects.get(
        id=response.data['id'],
    )
    wf_run_mock.assert_called_once_with(
        workflow=workflow,
        user=user,
    )
    analytics_mock.assert_called_once_with(
        workflow=workflow,
        auth_type=AuthTokenType.USER,
        is_superuser=False,
        user=user,
    )


def test_run__kickoff_fieldset_sum_greater_than__fail(
    mocker,
    api_client,
):

    """ Fieldset sum_greater_than 30+10=40 < 50 → 400. """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    template = create_test_template(
        user=user,
        is_active=True,
        tasks_count=1,
    )
    fieldset_template = create_test_fieldset_template(
        account=user.account,
        template=template,
        kickoff=template.kickoff_instance,
        order=0,
        rule_operator=FieldSetRuleOperator.SUM_EQUAL,
        rule_value='50',
    )
    ruleset = fieldset_template.rulesets.first()
    group_or = ruleset.groups_or.first()
    group_and = group_or.groups_and.first()
    group_and.operator = (
        FieldSetRuleOperator.SUM_GREATER_THAN
    )
    group_and.save()
    field_1 = fieldset_template.fields.first()
    field_2 = FieldTemplate.objects.create(
        name='Second number',
        type=FieldType.NUMBER,
        fieldset=fieldset_template,
        template=template,
        order=2,
        api_name=(
            f'{fieldset_template.api_name}-field-2'
        ),
        account=user.account,
    )
    ruleset.fields.add(field_1, field_2)
    wf_run_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    analytics_mock = mocker.patch(
        'src.analysis.services.AnalyticService.'
        'workflows_started',
    )
    api_client.token_authenticate(user)

    # act
    response = api_client.post(
        path=f'/templates/{template.id}/run',
        data={
            'kickoff': {
                field_1.api_name: 30,
                field_2.api_name: 10,
            },
        },
    )

    # assert
    assert response.status_code == 400
    assert (
        response.data['code']
        == ErrorCode.VALIDATION_ERROR
    )
    assert (
        response.data['message'] == MSG_FS_0017('50')
    )
    wf_run_mock.assert_not_called()
    analytics_mock.assert_not_called()


def test_run__kickoff_fieldset_sum_greater_than__ok(
    mocker,
    api_client,
):

    """ Fieldset sum_greater_than 30+30=60 > 50 → 200. """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    template = create_test_template(
        user=user,
        is_active=True,
        tasks_count=1,
    )
    fieldset_template = create_test_fieldset_template(
        account=user.account,
        template=template,
        kickoff=template.kickoff_instance,
        order=0,
        rule_operator=FieldSetRuleOperator.SUM_EQUAL,
        rule_value='50',
    )
    ruleset = fieldset_template.rulesets.first()
    group_or = ruleset.groups_or.first()
    group_and = group_or.groups_and.first()
    group_and.operator = (
        FieldSetRuleOperator.SUM_GREATER_THAN
    )
    group_and.save()
    field_1 = fieldset_template.fields.first()
    field_2 = FieldTemplate.objects.create(
        name='Second number',
        type=FieldType.NUMBER,
        fieldset=fieldset_template,
        template=template,
        order=2,
        api_name=(
            f'{fieldset_template.api_name}-field-2'
        ),
        account=user.account,
    )
    ruleset.fields.add(field_1, field_2)
    wf_run_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    analytics_mock = mocker.patch(
        'src.analysis.services.AnalyticService.'
        'workflows_started',
    )
    api_client.token_authenticate(user)

    # act
    response = api_client.post(
        path=f'/templates/{template.id}/run',
        data={
            'kickoff': {
                field_1.api_name: 30,
                field_2.api_name: 30,
            },
        },
    )

    # assert
    assert response.status_code == 200
    workflow = Workflow.objects.get(
        id=response.data['id'],
    )
    wf_run_mock.assert_called_once_with(
        workflow=workflow,
        user=user,
    )
    analytics_mock.assert_called_once_with(
        workflow=workflow,
        auth_type=AuthTokenType.USER,
        is_superuser=False,
        user=user,
    )


def test_run__kickoff_fieldset_sum_less_than__fail(
    mocker,
    api_client,
):

    """ Fieldset sum_less_than 60+50=110 > 100 → 400. """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    template = create_test_template(
        user=user,
        is_active=True,
        tasks_count=1,
    )
    fieldset_template = create_test_fieldset_template(
        account=user.account,
        template=template,
        kickoff=template.kickoff_instance,
        order=0,
        rule_operator=FieldSetRuleOperator.SUM_EQUAL,
        rule_value='100',
    )
    ruleset = fieldset_template.rulesets.first()
    group_or = ruleset.groups_or.first()
    group_and = group_or.groups_and.first()
    group_and.operator = (
        FieldSetRuleOperator.SUM_LESS_THAN
    )
    group_and.save()
    field_1 = fieldset_template.fields.first()
    field_2 = FieldTemplate.objects.create(
        name='Second number',
        type=FieldType.NUMBER,
        fieldset=fieldset_template,
        template=template,
        order=2,
        api_name=(
            f'{fieldset_template.api_name}-field-2'
        ),
        account=user.account,
    )
    ruleset.fields.add(field_1, field_2)
    wf_run_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    analytics_mock = mocker.patch(
        'src.analysis.services.AnalyticService.'
        'workflows_started',
    )
    api_client.token_authenticate(user)

    # act
    response = api_client.post(
        path=f'/templates/{template.id}/run',
        data={
            'kickoff': {
                field_1.api_name: 60,
                field_2.api_name: 50,
            },
        },
    )

    # assert
    assert response.status_code == 400
    assert (
        response.data['code']
        == ErrorCode.VALIDATION_ERROR
    )
    assert (
        response.data['message']
        == MSG_FS_0018('100')
    )
    wf_run_mock.assert_not_called()
    analytics_mock.assert_not_called()


def test_run__kickoff_fieldset_sum_all_empty_not_required__ok(
    mocker,
    api_client,
):

    """Empty non-required fields skip sum validation."""

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    template = create_test_template(
        user=user,
        is_active=True,
        tasks_count=1,
    )
    fieldset_template = create_test_fieldset_template(
        account=user.account,
        template=template,
        kickoff=template.kickoff_instance,
        order=0,
        rule_operator=FieldSetRuleOperator.SUM_EQUAL,
        rule_value='100',
    )
    field_1 = fieldset_template.fields.first()
    field_2 = FieldTemplate.objects.create(
        name='Second number',
        type=FieldType.NUMBER,
        fieldset=fieldset_template,
        template=template,
        order=2,
        api_name=(
            f'{fieldset_template.api_name}-field-2'
        ),
        account=user.account,
    )
    ruleset_template = fieldset_template.rulesets.first()
    ruleset_template.fields.add(field_1, field_2)
    wf_run_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    analytics_mock = mocker.patch(
        'src.analysis.services.AnalyticService.'
        'workflows_started',
    )
    api_client.token_authenticate(user)

    # act
    response = api_client.post(
        path=f'/templates/{template.id}/run',
        data={'kickoff': {}},
    )

    # assert
    assert response.status_code == 200
    workflow = Workflow.objects.get(
        id=response.data['id'],
    )
    wf_run_mock.assert_called_once_with(
        workflow=workflow,
        user=user,
    )
    analytics_mock.assert_called_once_with(
        workflow=workflow,
        auth_type=AuthTokenType.USER,
        is_superuser=False,
        user=user,
    )


def test_run__kickoff_fieldset_sum_non_numeric_value__validation_error(
    mocker,
    api_client,
):

    """ Non-numeric field in sum fieldset → 400. """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    template = create_test_template(
        user=user,
        is_active=True,
        tasks_count=1,
    )
    fieldset_template = create_test_fieldset_template(
        account=user.account,
        template=template,
        kickoff=template.kickoff_instance,
        order=0,
        rule_operator=FieldSetRuleOperator.SUM_EQUAL,
        rule_value='100',
    )
    field_1 = fieldset_template.fields.first()
    field_2 = FieldTemplate.objects.create(
        name='Text field',
        type=FieldType.STRING,
        fieldset=fieldset_template,
        template=template,
        order=2,
        api_name=(
            f'{fieldset_template.api_name}-field-2'
        ),
        account=user.account,
    )
    ruleset_template = fieldset_template.rulesets.first()
    ruleset_template.fields.add(field_1, field_2)
    wf_run_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    analytics_mock = mocker.patch(
        'src.analysis.services.AnalyticService.'
        'workflows_started',
    )
    api_client.token_authenticate(user)

    # act
    response = api_client.post(
        path=f'/templates/{template.id}/run',
        data={
            'kickoff': {
                field_1.api_name: 50,
                field_2.api_name: 'abc',
            },
        },
    )

    # assert
    assert response.status_code == 400
    assert (
        response.data['code']
        == ErrorCode.VALIDATION_ERROR
    )
    assert (
        response.data['message'] == str(MSG_FS_0003)
    )
    wf_run_mock.assert_not_called()
    analytics_mock.assert_not_called()


def test_run__fieldset_rulesets_copied_to_runtime__ok(
    mocker,
    api_client,
):

    """ Fieldset rulesets copied to runtime on run. """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    template = create_test_template(
        user=user,
        is_active=True,
        tasks_count=1,
    )
    fieldset_template = create_test_fieldset_template(
        account=user.account,
        template=template,
        kickoff=template.kickoff_instance,
        order=0,
        rule_operator=FieldSetRuleOperator.SUM_EQUAL,
        rule_value='100',
    )
    field_1 = fieldset_template.fields.first()
    field_2 = FieldTemplate.objects.create(
        name='Second number',
        type=FieldType.NUMBER,
        fieldset=fieldset_template,
        template=template,
        order=2,
        api_name=(
            f'{fieldset_template.api_name}-field-2'
        ),
        account=user.account,
    )
    ruleset_template = fieldset_template.rulesets.first()
    ruleset_template.fields.add(field_1, field_2)
    wf_run_mock = mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    analytics_mock = mocker.patch(
        'src.analysis.services.AnalyticService.'
        'workflows_started',
    )
    api_client.token_authenticate(user)

    # act
    response = api_client.post(
        path=f'/templates/{template.id}/run',
        data={
            'kickoff': {
                field_1.api_name: 60,
                field_2.api_name: 40,
            },
        },
    )

    # assert
    assert response.status_code == 200
    workflow = Workflow.objects.get(
        id=response.data['id'],
    )
    kickoff_value = KickoffValue.objects.get(
        workflow=workflow,
    )
    fieldset = kickoff_value.fieldsets.first()
    assert fieldset is not None
    assert fieldset.rulesets.count() == 1
    ruleset = fieldset.rulesets.first()
    assert ruleset is not None
    group_or = ruleset.groups_or.first()
    assert group_or is not None
    group_and = group_or.groups_and.first()
    assert group_and is not None
    assert group_and.operator == (
        FieldSetRuleOperator.SUM_EQUAL
    )
    assert group_and.value == '100'
    assert ruleset.fields.count() == 2
    wf_run_mock.assert_called_once_with(
        workflow=workflow,
        user=user,
    )
    analytics_mock.assert_called_once_with(
        workflow=workflow,
        auth_type=AuthTokenType.USER,
        is_superuser=False,
        user=user,
    )


def test_run__required_field_with_show_rule_hidden__ok(
    mocker,
    api_client,
):

    """ Required kickoff field hidden by Show rule does not block run. """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    template = create_test_template(
        user=user,
        is_active=True,
        tasks_count=1,
    )
    source_field = FieldTemplate.objects.create(
        name='Trigger',
        type=FieldType.STRING,
        kickoff=template.kickoff_instance,
        template=template,
        order=1,
        api_name='trigger-field',
        account=account,
    )
    required_field = FieldTemplate.objects.create(
        name='Must fill',
        type=FieldType.STRING,
        kickoff=template.kickoff_instance,
        template=template,
        order=2,
        api_name='must-field',
        account=account,
        is_required=True,
    )
    create_test_field_show_ruleset(
        account=account,
        template=template,
        field=required_field,
        source_field_api_name=source_field.api_name,
        ruleset_api_name='show-must-ruleset',
        operator=FieldRuleOperator.EQUAL,
        value='show',
    )
    mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    mocker.patch(
        'src.analysis.services.AnalyticService.'
        'workflows_started',
    )
    api_client.token_authenticate(user)

    # act — trigger != 'show', so required field stays hidden
    response = api_client.post(
        path=f'/templates/{template.id}/run',
        data={
            'kickoff': {
                source_field.api_name: 'no',
            },
        },
    )

    # assert
    assert response.status_code == 200


def test_run__required_field_with_show_rule_visible__validation_error(
    mocker,
    api_client,
):

    """ Required kickoff field revealed by Show rule blocks if empty. """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    template = create_test_template(
        user=user,
        is_active=True,
        tasks_count=1,
    )
    source_field = FieldTemplate.objects.create(
        name='Trigger',
        type=FieldType.STRING,
        kickoff=template.kickoff_instance,
        template=template,
        order=1,
        api_name='trigger-field',
        account=account,
    )
    required_field = FieldTemplate.objects.create(
        name='Must fill',
        type=FieldType.STRING,
        kickoff=template.kickoff_instance,
        template=template,
        order=2,
        api_name='must-field',
        account=account,
        is_required=True,
    )
    create_test_field_show_ruleset(
        account=account,
        template=template,
        field=required_field,
        source_field_api_name=source_field.api_name,
        ruleset_api_name='show-must-ruleset',
        operator=FieldRuleOperator.EQUAL,
        value='show',
    )
    mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    mocker.patch(
        'src.analysis.services.AnalyticService.'
        'workflows_started',
    )
    api_client.token_authenticate(user)

    # act — trigger == 'show', required field visible but empty
    response = api_client.post(
        path=f'/templates/{template.id}/run',
        data={
            'kickoff': {
                source_field.api_name: 'show',
            },
        },
    )

    # assert
    assert response.status_code == 400
    assert response.data['details']['api_name'] == 'must-field'


def test_run__required_task_field_with_kickoff_show_rule__ok(
    mocker,
    api_client,
):

    """ Required field on Step 1 does not block run when
        kickoff has a Show ruleset. """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    template = create_test_template(
        user=user,
        is_active=True,
        tasks_count=1,
    )
    kickoff_field = FieldTemplate.objects.create(
        name='Status',
        type=FieldType.STRING,
        kickoff=template.kickoff_instance,
        template=template,
        order=1,
        api_name='ko-status',
        account=account,
    )
    kickoff_hidden = FieldTemplate.objects.create(
        name='Info',
        type=FieldType.STRING,
        kickoff=template.kickoff_instance,
        template=template,
        order=2,
        api_name='ko-info',
        account=account,
        is_required=False,
    )
    create_test_field_show_ruleset(
        account=account,
        template=template,
        field=kickoff_hidden,
        source_field_api_name=kickoff_field.api_name,
        ruleset_api_name='show-info-ruleset',
        operator=FieldRuleOperator.EQUAL,
        value='yes',
    )
    task_template = template.tasks.first()
    FieldTemplate.objects.create(
        name='Step1 Required',
        type=FieldType.STRING,
        task=task_template,
        template=template,
        order=1,
        api_name='step1-req',
        account=account,
        is_required=True,
    )
    mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    mocker.patch(
        'src.analysis.services.AnalyticService.'
        'workflows_started',
    )
    api_client.token_authenticate(user)

    # act
    response = api_client.post(
        path=f'/templates/{template.id}/run',
        data={
            'kickoff': {
                kickoff_field.api_name: 'no',
            },
        },
    )

    # assert
    assert response.status_code == 200
    workflow = Workflow.objects.get(id=response.data['id'])
    step1_field = TaskField.objects.get(
        workflow=workflow,
        api_name='step1-req',
    )
    assert step1_field.is_required is True
    assert step1_field.value == ''


def test_run__required_task_field_with_show_rule__not_blocked(
    mocker,
    api_client,
):

    """ Required task field with its own Show rule does not
        block run even when show condition makes it visible. """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    template = create_test_template(
        user=user,
        is_active=True,
        tasks_count=1,
    )
    kickoff_field = FieldTemplate.objects.create(
        name='Trigger',
        type=FieldType.STRING,
        kickoff=template.kickoff_instance,
        template=template,
        order=1,
        api_name='ko-trigger',
        account=account,
    )
    task_template = template.tasks.first()
    task_field = FieldTemplate.objects.create(
        name='Task Required',
        type=FieldType.STRING,
        task=task_template,
        template=template,
        order=1,
        api_name='task-req',
        account=account,
        is_required=True,
    )
    create_test_field_show_ruleset(
        account=account,
        template=template,
        field=task_field,
        source_field_api_name=kickoff_field.api_name,
        ruleset_api_name='show-task-req',
        operator=FieldRuleOperator.EQUAL,
        value='yes',
    )
    mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    mocker.patch(
        'src.analysis.services.AnalyticService.'
        'workflows_started',
    )
    api_client.token_authenticate(user)

    # act — trigger = 'yes' makes task field visible
    response = api_client.post(
        path=f'/templates/{template.id}/run',
        data={
            'kickoff': {
                kickoff_field.api_name: 'yes',
            },
        },
    )

    # assert — run succeeds, task field not validated at kickoff
    assert response.status_code == 200
    workflow = Workflow.objects.get(id=response.data['id'])
    task_field_wf = TaskField.objects.get(
        workflow=workflow,
        api_name='task-req',
    )
    assert task_field_wf.is_required is True
    assert task_field_wf.is_hidden is False
    assert task_field_wf.value == ''


def test_run__two_steps_required_field_on_step2__ok(
    mocker,
    api_client,
):

    """ Required field on Step 2 does not block run when
        kickoff has a Show ruleset. """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    template = create_test_template(
        user=user,
        is_active=True,
        tasks_count=2,
    )
    kickoff_field = FieldTemplate.objects.create(
        name='Status',
        type=FieldType.STRING,
        kickoff=template.kickoff_instance,
        template=template,
        order=1,
        api_name='ko-status-2',
        account=account,
    )
    kickoff_hidden = FieldTemplate.objects.create(
        name='Detail',
        type=FieldType.STRING,
        kickoff=template.kickoff_instance,
        template=template,
        order=2,
        api_name='ko-detail',
        account=account,
    )
    create_test_field_show_ruleset(
        account=account,
        template=template,
        field=kickoff_hidden,
        source_field_api_name=kickoff_field.api_name,
        ruleset_api_name='show-detail-ruleset',
        operator=FieldRuleOperator.EQUAL,
        value='yes',
    )
    task_template_2 = template.tasks.get(number=2)
    FieldTemplate.objects.create(
        name='Step2 Required',
        type=FieldType.STRING,
        task=task_template_2,
        template=template,
        order=1,
        api_name='step2-req',
        account=account,
        is_required=True,
    )
    mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    mocker.patch(
        'src.analysis.services.AnalyticService.'
        'workflows_started',
    )
    api_client.token_authenticate(user)

    # act
    response = api_client.post(
        path=f'/templates/{template.id}/run',
        data={
            'kickoff': {
                kickoff_field.api_name: 'no',
            },
        },
    )

    # assert
    assert response.status_code == 200


def test_run__required_kickoff_fieldset_field_show_rule_visible__error(
    mocker,
    api_client,
):

    """ Required kickoff-fieldset field with Show rule that makes it
        visible must be validated (empty → 400). """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    template = create_test_template(
        user=user,
        is_active=True,
        tasks_count=1,
    )
    source_field = FieldTemplate.objects.create(
        name='Trigger',
        type=FieldType.STRING,
        kickoff=template.kickoff_instance,
        template=template,
        order=1,
        api_name='trigger-fs',
        account=account,
    )
    fieldset_template = create_test_fieldset_template(
        account=account,
        template=template,
        kickoff=template.kickoff_instance,
        order=1,
    )
    fs_field = fieldset_template.fields.first()
    fs_field.is_required = True
    fs_field.save(update_fields=['is_required'])
    create_test_field_show_ruleset(
        account=account,
        template=template,
        field=fs_field,
        source_field_api_name=source_field.api_name,
        ruleset_api_name='show-fs-field-ruleset',
        operator=FieldRuleOperator.EQUAL,
        value='show',
    )
    mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    mocker.patch(
        'src.analysis.services.AnalyticService.'
        'workflows_started',
    )
    api_client.token_authenticate(user)

    # act — trigger='show' makes fieldset field visible but empty
    response = api_client.post(
        path=f'/templates/{template.id}/run',
        data={
            'kickoff': {
                source_field.api_name: 'show',
            },
        },
    )

    # assert
    assert response.status_code == 400
    assert response.data['details']['api_name'] == fs_field.api_name


def test_run__required_kickoff_fieldset_field_show_rule_hidden__ok(
    mocker,
    api_client,
):

    """ Required kickoff-fieldset field with Show rule that keeps it
        hidden should not block run. """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    template = create_test_template(
        user=user,
        is_active=True,
        tasks_count=1,
    )
    source_field = FieldTemplate.objects.create(
        name='Trigger',
        type=FieldType.STRING,
        kickoff=template.kickoff_instance,
        template=template,
        order=1,
        api_name='trigger-fsh',
        account=account,
    )
    fieldset_template = create_test_fieldset_template(
        account=account,
        template=template,
        kickoff=template.kickoff_instance,
        order=1,
    )
    fs_field = fieldset_template.fields.first()
    fs_field.is_required = True
    fs_field.save(update_fields=['is_required'])
    create_test_field_show_ruleset(
        account=account,
        template=template,
        field=fs_field,
        source_field_api_name=source_field.api_name,
        ruleset_api_name='show-fsh-ruleset',
        operator=FieldRuleOperator.EQUAL,
        value='show',
    )
    mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    mocker.patch(
        'src.analysis.services.AnalyticService.'
        'workflows_started',
    )
    api_client.token_authenticate(user)

    # act — trigger != 'show' → fieldset field stays hidden
    response = api_client.post(
        path=f'/templates/{template.id}/run',
        data={
            'kickoff': {
                source_field.api_name: 'no',
            },
        },
    )

    # assert
    assert response.status_code == 200


def test_run__fieldset_sum_equal_hidden_required_field__ok(
    mocker,
    api_client,
):

    """ 5B: Kickoff fieldset with SUM_EQUAL, one required number
        field hidden by Show rule.  Hidden field excluded from sum,
        sum of visible fields matches → 200. """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    template = create_test_template(
        user=user,
        is_active=True,
        tasks_count=1,
    )
    trigger_field = FieldTemplate.objects.create(
        name='Trigger',
        type=FieldType.STRING,
        kickoff=template.kickoff_instance,
        template=template,
        order=1,
        api_name='trigger-5b',
        account=account,
    )
    fieldset_template = create_test_fieldset_template(
        account=account,
        template=template,
        kickoff=template.kickoff_instance,
        order=0,
        rule_operator=FieldSetRuleOperator.SUM_EQUAL,
        rule_value='100',
    )
    visible_field = fieldset_template.fields.first()
    visible_field.is_required = True
    visible_field.save(update_fields=['is_required'])
    hidden_field = FieldTemplate.objects.create(
        name='Hidden number',
        type=FieldType.NUMBER,
        fieldset=fieldset_template,
        template=template,
        order=2,
        api_name=f'{fieldset_template.api_name}-field-2',
        account=account,
        is_required=True,
    )
    ruleset_template = fieldset_template.rulesets.first()
    ruleset_template.fields.add(visible_field, hidden_field)
    create_test_field_show_ruleset(
        account=account,
        template=template,
        field=hidden_field,
        source_field_api_name=trigger_field.api_name,
        ruleset_api_name='show-hidden-5b',
        operator=FieldRuleOperator.EQUAL,
        value='show',
    )
    mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    mocker.patch(
        'src.analysis.services.AnalyticService.'
        'workflows_started',
    )
    api_client.token_authenticate(user)

    # act — trigger='no' → hidden_field hidden, sum = visible_field only
    response = api_client.post(
        path=f'/templates/{template.id}/run',
        data={
            'kickoff': {
                trigger_field.api_name: 'no',
                visible_field.api_name: 100,
            },
        },
    )

    # assert
    assert response.status_code == 200
    workflow = Workflow.objects.get(id=response.data['id'])
    hidden_wf_field = TaskField.objects.get(
        workflow=workflow,
        api_name=hidden_field.api_name,
    )
    assert hidden_wf_field.is_hidden is True
    assert hidden_wf_field.value == ''


def test_run__fieldset_sum_equal_show_reveals_field__validation_error(
    mocker,
    api_client,
):

    """ 5B: When Show reveals the hidden required number field,
        its value is included in sum → sum becomes 200 ≠ 100 → 400. """

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    template = create_test_template(
        user=user,
        is_active=True,
        tasks_count=1,
    )
    trigger_field = FieldTemplate.objects.create(
        name='Trigger',
        type=FieldType.STRING,
        kickoff=template.kickoff_instance,
        template=template,
        order=1,
        api_name='trigger-5b-vis',
        account=account,
    )
    fieldset_template = create_test_fieldset_template(
        account=account,
        template=template,
        kickoff=template.kickoff_instance,
        order=0,
        rule_operator=FieldSetRuleOperator.SUM_EQUAL,
        rule_value='100',
    )
    visible_field = fieldset_template.fields.first()
    hidden_field = FieldTemplate.objects.create(
        name='Hidden number',
        type=FieldType.NUMBER,
        fieldset=fieldset_template,
        template=template,
        order=2,
        api_name=f'{fieldset_template.api_name}-field-2',
        account=account,
        is_required=True,
    )
    ruleset_template = fieldset_template.rulesets.first()
    ruleset_template.fields.add(visible_field, hidden_field)
    create_test_field_show_ruleset(
        account=account,
        template=template,
        field=hidden_field,
        source_field_api_name=trigger_field.api_name,
        ruleset_api_name='show-hidden-5b-vis',
        operator=FieldRuleOperator.EQUAL,
        value='show',
    )
    mocker.patch(
        'src.processes.services.workflow_action.'
        'WorkflowEventService.workflow_run_event',
    )
    mocker.patch(
        'src.analysis.services.AnalyticService.'
        'workflows_started',
    )
    api_client.token_authenticate(user)

    # act — trigger='show' → both fields visible, 100+100=200 ≠ 100
    response = api_client.post(
        path=f'/templates/{template.id}/run',
        data={
            'kickoff': {
                trigger_field.api_name: 'show',
                visible_field.api_name: 100,
                hidden_field.api_name: 100,
            },
        },
    )

    # assert
    assert response.status_code == 400
    assert response.data['code'] == ErrorCode.VALIDATION_ERROR
    assert response.data['message'] == MSG_FS_0002('100')
