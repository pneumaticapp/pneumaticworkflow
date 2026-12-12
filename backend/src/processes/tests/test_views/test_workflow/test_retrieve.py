# ruff: noqa: UP031
from datetime import timedelta
from django.urls import reverse
from rest_framework import status

import pytest
from django.utils import timezone
from django.test import override_settings

from src.accounts.enums import BillingPlanType
from src.processes.enums import (
    FieldRuleOperator,
    FieldRuleType,
    FieldSetRuleOperator,
    FieldType,
    OwnerRole,
    OwnerType,
    PerformerType,
    TaskStatus,
    WorkflowStatus,
)
from src.processes.models.templates.fields import (
    FieldTemplate,
    FieldTemplateSelection,
)
from src.processes.models.templates.owner import TemplateOwner

from src.processes.models.workflows.fields import (
    FieldRuleGroupAnd,
    FieldRuleGroupOr,
    FieldRuleSet,
    TaskField,
)
from src.processes.models.workflows.task import (
    Delay,
    TaskPerformer,
)
from src.processes.models.workflows.workflow import Workflow
from src.processes.tests.fixtures import (
    create_test_account,
    create_test_admin,
    create_test_dataset,
    create_test_fieldset,
    create_test_group,
    create_test_not_admin,
    create_test_owner,
    create_test_template,
    create_test_user,
    create_test_workflow,
)
from src.permissions.enums import PermissionSource
from src.processes.services.workflow_permissions import (
    WorkflowPermissionService,
)

pytestmark = pytest.mark.django_db


def test_retrieve__workflow_data__ok(api_client):

    # arrange
    user = create_test_user()
    api_client.token_authenticate(user)
    workflow = create_test_workflow(user=user, tasks_count=1)
    task = workflow.tasks.first()

    # act
    response = api_client.get(f'/workflows/{workflow.id}')

    # assert
    assert response.status_code == 200

    assert response.data['id'] == workflow.id
    assert response.data['name'] == workflow.name
    assert response.data['is_external'] is False
    assert response.data['is_urgent'] is False
    assert response.data['due_date_tsp'] is None
    assert response.data['date_created_tsp'] == (
        workflow.date_created.timestamp()
    )
    assert response.data['date_completed_tsp'] is None
    assert response.data['workflow_starter'] == user.id
    assert response.data['is_legacy_template'] is False
    assert response.data['legacy_template_name'] is None
    assert response.data['ancestor_task_id'] is None
    assert response.data['starter_can_delete'] is False

    task_data = response.data['tasks'][0]
    assert task_data['id'] == task.id
    assert task_data['name'] == task.name
    assert task_data['api_name'] == task.api_name
    assert task_data['description'] == task.description
    assert task_data['number'] == task.number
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
    assert task_data['status'] == TaskStatus.ACTIVE

    template_data = response.data['template']
    assert template_data['id'] == workflow.template_id
    assert template_data['is_active'] == workflow.template.is_active
    assert template_data['name'] == workflow.template.name
    assert template_data['wf_name_template'] == (
        workflow.template.wf_name_template
    )
    assert response.data['owners'] == [user.id]


def test_retrieve__multiple_tasks__ok(api_client):

    # arrange
    user = create_test_user()
    api_client.token_authenticate(user)
    workflow = create_test_workflow(user=user, tasks_count=2)
    task_1 = workflow.tasks.get(number=1)
    task_2 = workflow.tasks.get(number=2)

    # act
    response = api_client.get(f'/workflows/{workflow.id}')

    # assert
    assert response.status_code == 200
    assert len(response.data['tasks']) == 2
    task_1_data = response.data['tasks'][0]
    assert task_1_data['id'] == task_1.id
    assert task_1_data['status'] == TaskStatus.ACTIVE
    task_2_data = response.data['tasks'][1]
    assert task_2_data['id'] == task_2.id
    assert task_2_data['status'] == TaskStatus.PENDING


def test_retrieve__not_return_skipped_tasks__ok(api_client):

    # arrange
    user = create_test_user()
    api_client.token_authenticate(user)
    workflow = create_test_workflow(user=user, tasks_count=2)
    task_1 = workflow.tasks.get(number=1)
    task_2 = workflow.tasks.get(number=2)
    task_2.status = TaskStatus.SKIPPED
    task_2.save()

    # act
    response = api_client.get(f'/workflows/{workflow.id}')

    # assert
    assert response.status_code == 200
    assert len(response.data['tasks']) == 1
    task_1_data = response.data['tasks'][0]
    assert task_1_data['id'] == task_1.id
    assert task_1_data['status'] == TaskStatus.ACTIVE


def test_retrieve__task_due_date__ok(api_client):

    # arrange
    user = create_test_user()
    api_client.token_authenticate(user)
    workflow = create_test_workflow(user=user, tasks_count=1)
    due_date = timezone.now() + timedelta(hours=24)
    due_date_tsp = due_date.timestamp()
    task = workflow.tasks.first()
    task.due_date = due_date
    task.save(update_fields=['due_date'])

    # act
    response = api_client.get(f'/workflows/{workflow.id}')

    # assert
    assert response.status_code == 200
    task_data = response.data['tasks'][0]
    assert task_data['id'] == task.id
    assert task_data['due_date_tsp'] == due_date_tsp


def test_retrieve__workflow_due_date__ok(api_client):

    # arrange
    user = create_test_user()
    api_client.token_authenticate(user)
    due_date = timezone.now() + timedelta(hours=1)
    due_date_tsp = due_date.timestamp()
    workflow = create_test_workflow(
        user=user,
        tasks_count=1,
        due_date=due_date,
    )

    # act
    response = api_client.get(f'/workflows/{workflow.id}')

    # assert
    assert response.status_code == 200
    assert response.data['id'] == workflow.id
    assert response.data['due_date_tsp'] == due_date_tsp
    assert response.data['date_created_tsp'] == (
        workflow.date_created.timestamp()
    )


def test_retrieve__status_completed__ok(api_client):

    # arrange
    user = create_test_user()
    api_client.token_authenticate(user)
    workflow = create_test_workflow(
        user=user,
        tasks_count=1,
        status=WorkflowStatus.DONE,
    )
    date_completed_tsp = workflow.date_completed.timestamp()

    # act
    response = api_client.get(f'/workflows/{workflow.id}')

    # assert
    assert response.status_code == 200
    assert response.data['id'] == workflow.id
    assert response.data['date_completed_tsp'] == date_completed_tsp


def test_retrieve__status_snoozed__ok(api_client):

    # arrange
    user = create_test_user()
    api_client.token_authenticate(user)
    workflow = create_test_workflow(
        user=user,
        tasks_count=1,
        status=WorkflowStatus.DELAYED,
    )
    task = workflow.tasks.first()
    delay = Delay.objects.create(
        task=task,
        start_date=timezone.now() - timedelta(hours=1),
        duration=timedelta(days=1),
        workflow=workflow,
    )

    # act
    response = api_client.get(f'/workflows/{workflow.id}')

    # assert
    assert response.status_code == 200
    delay_data = response.data['tasks'][0]['delay']
    assert delay_data['start_date_tsp'] == delay.start_date.timestamp()
    assert delay_data['end_date_tsp'] is None
    assert delay_data['duration'] == '1 00:00:00'
    assert delay_data['estimated_end_date_tsp'] == (
        delay.estimated_end_date.timestamp()
    )


def test_retrieve__kickoff_field_user__ok(api_client):

    # arrange
    user = create_test_user()
    api_client.token_authenticate(user)
    template = create_test_template(
        user=user,
        is_active=True,
        tasks_count=1,
    )
    field_template = FieldTemplate.objects.create(
        name='User',
        type=FieldType.USER,
        is_required=True,
        kickoff=template.kickoff_instance,
        order=1,
        template=template,
        account=user.account,
    )

    response = api_client.post(
        path=f'/templates/{template.id}/run',
        data={
            'name': 'Workflow',
            'kickoff': {
                field_template.api_name: user.email,
            },
        },
    )
    workflow = Workflow.objects.get(id=response.data['id'])
    field = workflow.kickoff_instance.output.first()

    # act
    response = api_client.get(f'/workflows/{workflow.id}')

    # assert
    assert response.status_code == 200
    field_data = response.data['kickoff']['output'][0]
    assert field_data['id'] == field.id
    assert field_data['type'] == field.type
    assert field_data['is_required'] == field.is_required
    assert field_data['name'] == field.name
    assert field_data['description'] == field.description
    assert field_data['api_name'] == field.api_name
    assert field_data['selections'] == []
    assert field_data['order'] == field.order
    assert field_data['user_id'] == user.id
    # TODO Replace in https://my.pneumatic.app/workflows/18137/
    assert field_data['value'] == user.get_full_name()


def test_retrieve__kickoff_field_date__ok(api_client):

    # arrange
    user = create_test_user()
    api_client.token_authenticate(user)
    template = create_test_template(
        user=user,
        is_active=True,
        tasks_count=1,
    )
    field_template = FieldTemplate.objects.create(
        name='Date',
        type=FieldType.DATE,
        is_required=True,
        kickoff=template.kickoff_instance,
        order=1,
        template=template,
        account=user.account,
    )

    response = api_client.post(
        path=f'/templates/{template.id}/run',
        data={
            'name': 'Workflow',
            'kickoff': {
                field_template.api_name: 321651,
            },
        },
    )
    workflow = Workflow.objects.get(id=response.data['id'])
    field = workflow.kickoff_instance.output.first()

    # act
    response = api_client.get(f'/workflows/{workflow.id}')

    # assert
    assert response.status_code == 200
    field_data = response.data['kickoff']['output'][0]
    assert field_data['id'] == field.id
    assert field_data['type'] == field.type
    assert field_data['is_required'] == field.is_required
    assert field_data['name'] == field.name
    assert field_data['description'] == field.description
    assert field_data['api_name'] == field.api_name
    assert field_data['selections'] == []
    assert field_data['order'] == field.order
    assert field_data['value'] == str(321651)


def test_retrieve__kickoff_field_with_selections__ok(api_client):

    # arrange
    user = create_test_user()
    api_client.token_authenticate(user)
    template = create_test_template(
        user=user,
        is_active=True,
        tasks_count=1,
    )
    field_template = FieldTemplate.objects.create(
        name='Selections',
        type=FieldType.CHECKBOX,
        is_required=True,
        kickoff=template.kickoff_instance,
        order=1,
        template=template,
        account=user.account,
    )
    selection_template = FieldTemplateSelection.objects.create(
        field_template=field_template,
        value='some value',
        template=template,
    )

    response = api_client.post(
        path=f'/templates/{template.id}/run',
        data={
            'name': 'Workflow',
            'kickoff': {
                field_template.api_name: [selection_template.value],
            },
        },
    )
    workflow = Workflow.objects.get(id=response.data['id'])
    field = workflow.kickoff_instance.output.first()
    selection = field.selections.first()

    # act
    response = api_client.get(f'/workflows/{workflow.id}')

    # assert
    assert response.status_code == 200
    field_data = response.data['kickoff']['output'][0]
    assert field_data['id'] == field.id
    assert field_data['type'] == field.type
    assert field_data['is_required'] == field.is_required
    assert field_data['name'] == field.name
    assert field_data['description'] == field.description
    assert field_data['api_name'] == field.api_name
    assert field_data['order'] == field.order
    assert field_data['user_id'] is None
    assert field_data['value'] == 'some value'
    assert len(field_data['selections']) == 1
    assert field_data['selections'][0] == selection.value


@override_settings(FILE_SERVICE_HOST_PATH='example.com/files')
def test_retrieve__kickoff_field_with_attachments__ok(api_client):

    # arrange
    user = create_test_user()
    api_client.token_authenticate(user)
    template = create_test_template(
        user=user,
        is_active=True,
        tasks_count=1,
    )
    field_template = FieldTemplate.objects.create(
        name='Selections',
        type=FieldType.FILE,
        is_required=True,
        kickoff=template.kickoff_instance,
        order=1,
        template=template,
        account=user.account,
    )

    response = api_client.post(
        path=f'/templates/{template.id}/run',
        data={
            'name': 'Workflow',
            'kickoff': {
                field_template.api_name: [
                    '[first_file.txt]'
                    '(https://example.com/files/firstfile123)',
                    '[second_file.txt]'
                    '(https://example.com/files/secfile456)',
                ],
            },
        },
    )
    workflow = Workflow.objects.get(id=response.data['id'])
    field = workflow.kickoff_instance.output.first()

    # act
    response = api_client.get(f'/workflows/{workflow.id}')

    # assert
    assert response.status_code == 200
    field_data = response.data['kickoff']['output'][0]
    assert field_data['id'] == field.id
    assert field_data['type'] == field.type
    assert field_data['is_required'] == field.is_required
    assert field_data['name'] == field.name
    assert field_data['description'] == field.description
    assert field_data['api_name'] == field.api_name
    assert field_data['selections'] == []
    assert field_data['order'] == field.order
    assert field_data['user_id'] is None


def test_retrieve__kickoff_field_with_dataset__ok(api_client):

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    dataset = create_test_dataset(account=account, items_count=1)
    dataset_item = dataset.items.get(order=1)
    workflow = create_test_workflow(user=user, tasks_count=1)
    field = TaskField.objects.create(
        type=FieldType.DROPDOWN,
        name='dropdown',
        kickoff=workflow.kickoff_instance,
        value=dataset_item.value,
        workflow=workflow,
        account=account,
        dataset=dataset,
    )
    api_client.token_authenticate(user)

    # act
    response = api_client.get(f'/workflows/{workflow.id}')

    # assert
    assert response.status_code == 200
    assert response.data['id'] == workflow.id
    field_data = response.data['kickoff']['output'][0]
    assert field_data['id'] == field.id
    assert field_data['type'] == field.type
    assert field_data['selections'] == [dataset_item.value]
    assert field_data['value'] == dataset_item.value


def test_retrieve__not_admin_user_workflow_member__ok(api_client):
    # arrange
    user = create_test_user()
    not_admin_user = create_test_user(
        account=user.account,
        email='not_admin@test.test',
        is_admin=False,
        is_account_owner=False,
    )
    workflow = create_test_workflow(user, tasks_count=1)
    WorkflowPermissionService(workflow).grant_view(
        user=not_admin_user,
        source_type=PermissionSource.PERFORMER,
        source_id=0,
    )
    api_client.token_authenticate(user=not_admin_user)

    # act
    response = api_client.get(f'/workflows/{workflow.id}')

    # assert
    assert response.status_code == 200
    assert response.data['id'] == workflow.id


def test_retrieve__with_kickoff(api_client):

    # arrange
    user = create_test_user()
    template = create_test_template(
        user=user,
        is_active=True,
    )
    kickoff_field = FieldTemplate.objects.create(
        name='User name',
        type=FieldType.STRING,
        is_required=True,
        kickoff=template.kickoff_instance,
        order=1,
        template=template,
        account=user.account,
    )
    kickoff_field_2 = FieldTemplate.objects.create(
        name='User url',
        type=FieldType.URL,
        is_required=False,
        kickoff=template.kickoff_instance,
        order=2,
        template=template,
        account=user.account,
    )
    kickoff_field_3 = FieldTemplate.objects.create(
        name='User date',
        type=FieldType.DATE,
        is_required=False,
        kickoff=template.kickoff_instance,
        order=3,
        template=template,
        account=user.account,
    )
    task = template.tasks.order_by('number').first()
    task.description = (
        '{{ %s }}His name is... {{%s}}{{%s}}!!!' %
        (
            kickoff_field_2.api_name,
            kickoff_field.api_name,
            kickoff_field_3.api_name,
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
    second_task = template.tasks.order_by('number')[1]
    second_task.description = (
        '{{ %s }}His name is... {{%s}}!!!' %
        (
            output_field.api_name,
            kickoff_field.api_name,
        )
    )
    second_task.save()
    data = {
        'name': 'Test name',
        'kickoff': {
            kickoff_field.api_name: 'JOHN CENA',
            kickoff_field_2.api_name: None,
        },
    }

    api_client.token_authenticate(user)
    response = api_client.post(
        f'/templates/{template.id}/run',
        data=data,
    )
    workflow_id = response.data['id']

    # act
    response = api_client.get(f'/workflows/{workflow_id}')

    # assert
    assert len(response.data['kickoff']['output']) == 3
    first_output = response.data['kickoff']['output'][0]
    second_output = response.data['kickoff']['output'][1]
    third_output = response.data['kickoff']['output'][2]
    assert first_output['type'] == FieldType.DATE
    assert second_output['type'] == FieldType.URL
    assert third_output['type'] == FieldType.STRING


def test_retrieve__is_external__ok(api_client):

    # arrange
    user = create_test_user()
    api_client.token_authenticate(user)

    workflow = create_test_workflow(
        user=user,
        is_external=True,
    )

    # act
    response = api_client.get(f'/workflows/{workflow.id}')

    # assert
    assert response.status_code == 200
    assert response.data['is_external'] is True
    assert response.data['workflow_starter'] is None


def test_retrieve__is_urgent__ok(api_client):

    # arrange
    user = create_test_user()
    api_client.token_authenticate(user)
    template = create_test_template(
        user=user,
        is_active=True,
        tasks_count=1,
    )
    workflow = create_test_workflow(
        user=user,
        is_urgent=True,
        template=template,
    )

    # act
    response = api_client.get(f'/workflows/{workflow.id}')

    # assert
    assert response.status_code == 200
    assert response.data['id'] == workflow.id
    assert response.data['is_urgent'] is True


def test_retrieve__subprocess__ok(api_client):

    # arrange
    user = create_test_user()
    api_client.token_authenticate(user)
    template = create_test_template(user=user, tasks_count=1)
    parent_workflow = create_test_workflow(
        user=user,
        template=template,
    )
    ancestor_task = parent_workflow.tasks.get(number=1)
    sub_workflow = create_test_workflow(
        name='Subworkflow',
        user=user,
        ancestor_task=ancestor_task,
        template=template,
    )

    # act
    response = api_client.get(f'/workflows/{sub_workflow.id}')

    # assert
    assert response.status_code == 200
    assert response.data['id'] == sub_workflow.id
    assert response.data['ancestor_task_id'] == ancestor_task.id


def test_retrieve__user_in_group_task_performer__ok(api_client):
    # arrange
    user = create_test_user()
    group_user = create_test_admin(
        account=user.account,
        email='group_user@test.test',
    )
    group = create_test_group(account=user.account, users=[group_user])
    workflow = create_test_workflow(user=user, tasks_count=1)
    task = workflow.tasks.first()
    TaskPerformer.objects.create(
        task_id=task.id,
        type=PerformerType.GROUP,
        group_id=group.id,
    )
    WorkflowPermissionService(workflow).sync_view(
        user_ids=[group_user.id],
        source_type=PermissionSource.PERFORMER_GROUP,
        source_id=group.id,
    )
    api_client.token_authenticate(group_user)

    # act
    response = api_client.get(f'/workflows/{workflow.id}')

    # assert
    assert response.status_code == 200
    assert response.data['id'] == workflow.id


def test_retrieve__not_authenticated__permission_denied(api_client):

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner, tasks_count=1)

    # act
    response = api_client.get(f'/workflows/{workflow.id}')

    # assert
    assert response.status_code == 401


def test_retrieve__expired_subscription__permission_denied(api_client):

    # arrange
    account = create_test_account(
        plan=BillingPlanType.UNLIMITED,
        plan_expiration=timezone.now() - timedelta(hours=1),
    )
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner, tasks_count=1)
    api_client.token_authenticate(owner)

    # act
    response = api_client.get(f'/workflows/{workflow.id}')

    # assert
    assert response.status_code == 403


def test_retrieve__billing_plan__permission_denied(api_client):

    # arrange
    account = create_test_account(plan=None)
    owner = create_test_owner(account=account)
    workflow = create_test_workflow(user=owner, tasks_count=1)
    api_client.token_authenticate(owner)

    # act
    response = api_client.get(f'/workflows/{workflow.id}')

    # assert
    assert response.status_code == 403


def test_retrieve__not_member__permission_denied(api_client):

    # arrange
    account = create_test_account()
    owner = create_test_owner(account=account)
    not_admin = create_test_not_admin(account=account)
    workflow = create_test_workflow(user=owner, tasks_count=1)
    api_client.token_authenticate(not_admin)

    # act
    response = api_client.get(f'/workflows/{workflow.id}')

    # assert
    assert response.status_code == 403


def test_retrieve__not_found__not_found(api_client):

    # arrange
    user = create_test_user()
    api_client.token_authenticate(user)

    # act
    response = api_client.get('/workflows/99999999')

    # assert
    assert response.status_code == 404


def test_workflow_retrieve__template_starter_own_workflow__ok(api_client):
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

    api_client.token_authenticate(starter_user)
    url = reverse('workflows-detail', args=[workflow.id])

    # act
    response = api_client.get(url)

    # assert
    assert response.status_code == status.HTTP_200_OK
    data = response.json()
    assert data['id'] == workflow.id


def test_workflow_retrieve__template_starter_other_workflow__forbidden(
    api_client,
):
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

    # Workflow started by someone else
    workflow = create_test_workflow(template=template, user=template_owner)

    api_client.token_authenticate(starter_user)
    url = reverse('workflows-detail', args=[workflow.id])

    # act
    response = api_client.get(url)

    # assert
    assert response.status_code == status.HTTP_403_FORBIDDEN


def test_workflow_retrieve__template_starter__is_read_only_viewer_true(
    api_client,
):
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

    api_client.token_authenticate(starter_user)
    url = reverse('workflows-detail', args=[workflow.id])

    # act
    response = api_client.get(url)

    # assert
    assert response.status_code == status.HTTP_200_OK
    data = response.json()
    assert data['is_read_only_viewer'] is True


def test_retrieve__kickoff_field_and_fieldset_rulesets__ok(api_client):

    # arrange
    account = create_test_account()
    user = create_test_owner(account=account)
    api_client.token_authenticate(user)
    workflow = create_test_workflow(user=user, tasks_count=1)
    kickoff = workflow.kickoff_instance

    # 1. Kickoff output field with rulesets
    field = TaskField.objects.create(
        account=account,
        workflow=workflow,
        kickoff=kickoff,
        name='Score',
        type=FieldType.NUMBER,
        api_name='score-field',
        order=1,
    )
    ruleset = FieldRuleSet.objects.create(
        account=account,
        workflow=workflow,
        field=field,
        name='Score show rule',
        type=FieldRuleType.SHOW,
        message='Score rule message',
        order=0,
        api_name='ruleset-score-1',
    )
    group_or = FieldRuleGroupOr.objects.create(
        account=account,
        workflow=workflow,
        ruleset=ruleset,
        api_name='group-or-kickoff-1',
    )
    FieldRuleGroupAnd.objects.create(
        account=account,
        workflow=workflow,
        group_or=group_or,
        field=field.api_name,
        operator=FieldRuleOperator.GREATER_THAN,
        value='5',
        api_name='group-and-kickoff-1',
    )

    # 2. Kickoff fieldset with rulesets and field with rulesets
    fieldset = create_test_fieldset(
        workflow=workflow,
        kickoff=kickoff,
        rule_operator=FieldSetRuleOperator.SUM_EQUAL,
        rule_value='50',
        rule_message='Sum must equal 50',
    )
    fieldset_field = fieldset.fields.first()
    fieldset.rulesets.first().fields.add(fieldset_field)
    fs_field_ruleset = FieldRuleSet.objects.create(
        account=account,
        workflow=workflow,
        field=fieldset_field,
        name='Kickoff fieldset field validator',
        type=FieldRuleType.VALIDATOR,
        message='Must exist',
        order=0,
        api_name='fs-ko-field-ruleset-1',
    )
    fs_group_or = FieldRuleGroupOr.objects.create(
        account=account,
        workflow=workflow,
        ruleset=fs_field_ruleset,
        api_name='fs-ko-group-or-1',
    )
    FieldRuleGroupAnd.objects.create(
        account=account,
        workflow=workflow,
        group_or=fs_group_or,
        field=fieldset_field.api_name,
        operator=FieldRuleOperator.EXIST,
        value=None,
        api_name='fs-ko-group-and-1',
    )

    # act
    response = api_client.get(f'/workflows/{workflow.id}')

    # assert
    assert response.status_code == 200
    kickoff_data = response.data['kickoff']
    assert kickoff_data is not None

    # check kickoff output field rulesets
    ko_fields = kickoff_data['output']
    task_field_data = next(
        f for f in ko_fields if f['api_name'] == field.api_name
    )
    assert len(task_field_data['rulesets']) == 1
    rs_data = task_field_data['rulesets'][0]
    assert rs_data['api_name'] == ruleset.api_name
    assert rs_data['name'] == ruleset.name
    assert rs_data['type'] == FieldRuleType.SHOW
    assert len(rs_data['groups_or']) == 1
    assert rs_data['groups_or'][0]['groups_and'][0]['operator'] == (
        FieldRuleOperator.GREATER_THAN
    )

    # check kickoff fieldsets and rulesets
    fieldsets = kickoff_data['fieldsets']
    assert len(fieldsets) == 1
    fs_data = fieldsets[0]
    assert fs_data['id'] == fieldset.id
    assert len(fs_data['rulesets']) == 1
    fs_rs_data = fs_data['rulesets'][0]
    assert fs_rs_data['api_name'] == f'{fieldset.api_name}-rule-1'
    assert fs_rs_data['fields'] == [fieldset_field.api_name]
    assert fs_rs_data['groups_or'][0]['groups_and'][0]['operator'] == (
        FieldSetRuleOperator.SUM_EQUAL
    )

    # check fieldset field rulesets
    assert len(fs_data['fields']) == 1
    fs_field_data = fs_data['fields'][0]
    assert len(fs_field_data['rulesets']) == 1
    assert fs_field_data['rulesets'][0]['api_name'] == (
        fs_field_ruleset.api_name
    )
    assert fs_field_data['rulesets'][0]['type'] == FieldRuleType.VALIDATOR
