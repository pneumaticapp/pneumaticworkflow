# ruff: noqa: UP031
import pytest
from django.contrib.auth import get_user_model

from src.authentication.enums import AuthTokenType
from src.processes.enums import (
    ConditionAction,
    FieldRuleOperator,
    FieldRuleType,
    FieldType,
    OwnerRole,
    OwnerType,
    PredicateOperator,
)
from src.processes.models.templates.conditions import (
    ConditionTemplate,
    PredicateTemplate,
    RuleTemplate,
)
from src.processes.models.templates.fields import (
    FieldTemplate,
    FieldTemplateRuleGroupAnd,
    FieldTemplateRuleGroupOr,
    FieldTemplateRuleSet,
    FieldTemplateSelection,
)
from src.processes.models.templates.owner import TemplateOwner
from src.processes.models.templates.task import TaskTemplate
from src.processes.models.workflows.checklist import (
    Checklist,
    ChecklistSelection,
)
from src.processes.models.workflows.fields import (
    FieldSelection,
    TaskField,
)
from src.processes.models.workflows.attachment import FileAttachment
from src.processes.models.workflows.task import Task
from src.processes.models.workflows.workflow import Workflow
from src.processes.services.tasks.checklist_selection import (
    ChecklistSelectionService,
)
from src.processes.services.versioning.schemas import (
    TemplateSchemaV1,
)
from src.processes.services.versioning.versioning import (
    TemplateVersioningService,
)
from src.processes.services.workflow_action import WorkflowActionService
from src.processes.services.workflows.kickoff_version import \
    KickoffUpdateVersionService
from src.processes.services.workflows.workflow import WorkflowService
from src.processes.services.workflows.workflow_version import (
    WorkflowUpdateVersionService,
)
from src.processes.tests.fixtures import (
    create_checklist_template,
    create_invited_user,
    create_test_account,
    create_test_admin,
    create_test_field_show_ruleset,
    create_test_owner,
    create_test_template,
    create_test_workflow,
)
from src.processes.services.workflow_permissions import (
    WorkflowPermissionService,
)
from src.processes.tests.guardian_helpers import (
    assert_guardian_manage,
    assert_guardian_view,
    assert_no_guardian_view,
)

UserModel = get_user_model()


pytestmark = pytest.mark.django_db


class TestWorkflowUpdateVersionService:

    def test_update_from_version__ok(self, mocker):

        # arrange
        account = create_test_account()
        account_owner = create_test_owner(account=account)
        template = create_test_template(
            user=account_owner,
            is_active=True,
            tasks_count=1,
            finalizable=False,
            description='Old desc',
            reminder_notification=False,
            completion_notification=False,
            starter_can_delete=False,
        )
        workflow = create_test_workflow(
            user=account_owner,
            template=template,
        )
        # Change template data
        template.finalizable = True
        template.description = 'New desc'
        template.reminder_notification = True
        template.completion_notification = True
        template.starter_can_delete = True
        template.save()
        user = create_test_admin(account=account)
        template.owners.all().delete()
        TemplateOwner.objects.create(
            template=template,
            account=account,
            type=OwnerType.USER,
            user_id=user.id,
        )

        template.refresh_from_db()
        template_version = TemplateVersioningService(
            TemplateSchemaV1,
        ).save(template)
        data = template_version.data

        kickoff_service_init_mock = mocker.patch.object(
            KickoffUpdateVersionService,
            attribute='__init__',
            return_value=None,
        )
        kickoff_service_update_mock = mocker.patch(
            'src.processes.services.workflows.kickoff_version.'
            'KickoffUpdateVersionService.update_from_version',
        )
        workflow_service_init_mock = mocker.patch.object(
            WorkflowService,
            attribute='__init__',
            return_value=None,
        )
        workflow_service_update_mock = mocker.patch(
            'src.processes.services.workflows.workflow.WorkflowService.'
            'partial_update',
            return_value=workflow,
        )
        update_tasks_from_version_mock = mocker.patch(
            'src.processes.services.workflows.workflow_version.'
            'WorkflowUpdateVersionService._update_tasks_from_version',
        )
        workflow_action_service_init_mock = mocker.patch.object(
            WorkflowActionService,
            attribute='__init__',
            return_value=None,
        )
        update_tasks_status_mock = mocker.patch(
            'src.processes.services.workflow_action.WorkflowActionService'
            '.update_tasks_status',
        )
        apply_field_rulesets_mock = mocker.patch(
            'src.processes.services.workflows.workflow.'
            'WorkflowService.apply_field_rulesets',
        )
        is_superuser = False
        auth_type = AuthTokenType.USER
        version_service = WorkflowUpdateVersionService(
            instance=workflow,
            user=account_owner,
            is_superuser=is_superuser,
            auth_type=auth_type,
        )

        # act
        version_service.update_from_version(
            data=data,
            version=template_version.version,
        )

        # assert
        kickoff_service_init_mock.assert_called_once_with(
            is_superuser=is_superuser,
            auth_type=auth_type,
            user=account_owner,
            instance=workflow.kickoff_instance,
        )
        kickoff_service_update_mock.assert_called_once_with(
            data={'fields': [], 'fieldsets': []},
            version=template_version.version,
        )
        workflow_service_init_mock.assert_called_once_with(
            instance=workflow,
            user=account_owner,
            is_superuser=is_superuser,
            auth_type=auth_type,
        )
        workflow_service_update_mock.assert_called_once_with(
            description=template.description,
            finalizable=template.finalizable,
            reminder_notification=template.reminder_notification,
            completion_notification=template.completion_notification,
            starter_can_delete=True,
            version=template_version.version,
            force_save=True,
        )
        update_tasks_from_version_mock.assert_called_once_with(
            version=template_version.version,
            tasks_data=data['tasks'],
        )
        workflow_action_service_init_mock.assert_called_once_with(
            workflow=workflow,
            user=account_owner,
            is_superuser=is_superuser,
            auth_type=auth_type,
            sync=False,
        )
        update_tasks_status_mock.assert_called_once_with()
        assert apply_field_rulesets_mock.call_count == 1
        assert len(
            WorkflowPermissionService(workflow).get_users_with_change(),
        ) == 1
        assert WorkflowPermissionService(workflow).has_change(user=user)
        assert len(
            WorkflowPermissionService(workflow).get_users_with_view(),
        ) == 2
        assert WorkflowPermissionService(workflow).has_view(user=user)
        assert_guardian_manage(workflow, user)
        assert_guardian_view(workflow, user)

    def test_update_from_version__without_starter_can_delete__set_default(
        self,
        mocker,
    ):

        # arrange
        account = create_test_account()
        account_owner = create_test_owner(account=account)
        template = create_test_template(
            user=account_owner,
            is_active=True,
            tasks_count=1,
            starter_can_delete=True,
        )
        workflow = create_test_workflow(
            user=account_owner,
            template=template,
        )
        template_version = TemplateVersioningService(
            TemplateSchemaV1,
        ).save(template)
        data = template_version.data
        del data['starter_can_delete']
        mocker.patch(
            'src.processes.services.workflows.kickoff_version.'
            'KickoffUpdateVersionService.update_from_version',
        )
        workflow_service_update_mock = mocker.patch(
            'src.processes.services.workflows.workflow.WorkflowService.'
            'partial_update',
            return_value=workflow,
        )
        mocker.patch(
            'src.processes.services.workflows.workflow_version.'
            'WorkflowUpdateVersionService._update_tasks_from_version',
        )
        mocker.patch(
            'src.processes.services.workflow_action.WorkflowActionService'
            '.update_tasks_status',
        )
        version_service = WorkflowUpdateVersionService(
            instance=workflow,
            user=account_owner,
            is_superuser=False,
            auth_type=AuthTokenType.USER,
        )

        # act
        version_service.update_from_version(
            data=data,
            version=template_version.version,
        )

        # assert
        call_kwargs = workflow_service_update_mock.call_args.kwargs
        assert call_kwargs['starter_can_delete'] is False

    def test_update_from_version__all_instances__ok(self):

        # arrange
        account = create_test_account()
        user = create_test_owner(account=account)
        template = create_test_template(
            user=user,
            is_active=True,
            tasks_count=1,
        )
        kickoff_template = template.kickoff_instance
        workflow = create_test_workflow(
            user=user,
            template=template,
        )
        template_task_1 = template.tasks.get(number=1)
        template_task_1.name = 'New task name'
        template_task_1.description = '**Bold [link](http://test.com)**'
        template_task_1.save()
        FieldTemplate.objects.create(
            type=FieldType.NUMBER,
            name='Number field',
            kickoff=kickoff_template,
            template=template,
            account=user.account,
        )
        field_template = FieldTemplate.objects.create(
            type=FieldType.TEXT,
            name='Text field',
            task=template_task_1,
            template=template,
            account=user.account,
        )
        condition_template = ConditionTemplate.objects.create(
            task=template_task_1,
            action=ConditionAction.SKIP_TASK,
            order=0,
            template=template,
        )
        rule_template = RuleTemplate.objects.create(
            condition=condition_template,
            template=template,
        )
        PredicateTemplate.objects.create(
            rule=rule_template,
            operator=PredicateOperator.EQUAL,
            field_type=FieldType.STRING,
            field=field_template.api_name,
            value='Skip',
            template=template,
        )
        template.refresh_from_db()
        template = TemplateVersioningService(TemplateSchemaV1).save(template)

        version_service = WorkflowUpdateVersionService(
            instance=workflow,
            user=user,
            is_superuser=False,
            auth_type=AuthTokenType.USER,
        )

        # act
        version_service.update_from_version(
            data=template.data,
            version=template.version,
        )

        # assert
        kickoff = workflow.kickoff_instance
        assert kickoff.output.filter(
            type=FieldType.NUMBER,
            name='Number field',
            value='',
        ).exists()

        task_1 = workflow.tasks.get(number=1)
        assert task_1.name == template_task_1.name
        assert task_1.description == template_task_1.description
        assert task_1.clear_description == 'Bold link'
        assert task_1.output.filter(
            type=FieldType.TEXT,
            name=field_template.name,
            task=task_1,
            value='',
        ).exists()

        assert task_1.conditions.count() == 1
        condition = task_1.conditions.get(
            action=ConditionAction.SKIP_TASK,
        )
        assert condition.rules.count() == 1
        rule = condition.rules.get()
        assert rule.predicates.count() == 1
        assert rule.predicates.get(
            operator=PredicateOperator.EQUAL,
            field_type=FieldType.STRING,
            field=field_template.api_name,
            value='Skip',
        )

    def test_update_from_version__end_workflow__ok(
        self,
        mocker,
        api_client,
    ):

        # arrange
        account = create_test_account()
        user = create_test_owner(account=account)
        template = create_test_template(
            user=user,
            is_active=True,
            tasks_count=2,
        )
        workflow = create_test_workflow(
            user=user,
            template=template,
        )
        task = workflow.tasks.get(number=1)
        mocker.patch(
            'src.processes.tasks.webhooks.'
            'send_task_completed_webhook.delay',
        )
        api_client.token_authenticate(user)
        response_complete = api_client.post(f'/v2/tasks/{task.id}/complete')
        workflow.refresh_from_db()
        template.tasks.get(number=2).delete()
        template.refresh_from_db()
        template = TemplateVersioningService(TemplateSchemaV1).save(template)
        version_service = WorkflowUpdateVersionService(
            instance=workflow,
            user=user,
            is_superuser=False,
            auth_type=AuthTokenType.USER,
        )

        # act
        version_service.update_from_version(
            data=template.data,
            version=template.version,
        )

        # assert
        assert response_complete.status_code == 200

    def test_update_from_version__existing_values(self):
        # arrange
        account = create_test_account()
        user = create_test_owner(account=account)
        template = create_test_template(
            user=user,
            is_active=True,
        )
        kickoff = template.kickoff_instance
        workflow = create_test_workflow(user, template)
        workflow_task = workflow.tasks.get(number=1)

        task_1 = template.tasks.get(number=1)
        task_1.name = 'New task name'
        task_1.save()
        field_template_1 = FieldTemplate.objects.create(
            type=FieldType.TEXT,
            name='Text field',
            task=task_1,
            template=template,
            account=user.account,
        )
        TaskField.objects.create(
            name='Some text field',
            type=FieldType.STRING,
            api_name=field_template_1.api_name,
            is_required=True,
            task=workflow_task,
            workflow=workflow,
            account=user.account,
        )
        field_template_2 = FieldTemplate.objects.create(
            type=FieldType.CHECKBOX,
            name='Checkbox field',
            task=task_1,
            template=template,
            account=user.account,
        )
        second_workflow_field = TaskField.objects.create(
            name='Some text',
            type=FieldType.CHECKBOX,
            api_name=field_template_2.api_name,
            is_required=True,
            task=workflow_task,
            workflow=workflow,
            account=user.account,
        )
        FieldTemplateSelection.objects.create(
            value='first',
            field_template=field_template_2,
            template=template,
        )
        FieldTemplateSelection.objects.create(
            value='second',
            field_template=field_template_2,
            template=template,
        )
        FieldSelection.objects.create(
            value='first',
            field=second_workflow_field,
        )
        FieldSelection.objects.create(
            value='old',
            field=second_workflow_field,
        )
        kickoff_field_template_1 = FieldTemplate.objects.create(
            type=FieldType.TEXT,
            name='Text field',
            kickoff=kickoff,
            template=template,
            account=user.account,
            is_required=False,
            is_hidden=True,
        )
        TaskField.objects.create(
            type=FieldType.TEXT,
            name='Old name',
            api_name=kickoff_field_template_1.api_name,
            kickoff=workflow.kickoff_instance,
            is_required=True,
            workflow=workflow,
            account=user.account,
        )
        kickoff_field_template_2 = FieldTemplate.objects.create(
            type=FieldType.CHECKBOX,
            name='Checkbox field',
            kickoff=kickoff,
            template=template,
            account=user.account,
            is_required=False,
            is_hidden=False,
        )
        FieldTemplateSelection.objects.create(
            value='first',
            field_template=kickoff_field_template_2,
            template=template,
        )
        FieldTemplateSelection.objects.create(
            value='second',
            field_template=kickoff_field_template_2,
            template=template,
        )

        template.refresh_from_db()
        template = TemplateVersioningService(TemplateSchemaV1).save(template)
        version_service = WorkflowUpdateVersionService(
            instance=workflow,
            user=user,
            is_superuser=False,
            auth_type=AuthTokenType.USER,
        )

        # act
        version_service.update_from_version(
            data=template.data,
            version=template.version,
        )

        # assert
        kickoff_fields = workflow.kickoff_instance.output.all()

        task_1 = workflow.tasks.get(number=1)
        task_fields = task_1.output.all()

        assert kickoff_fields.count() == 2
        assert kickoff_fields.filter(name='Old name').exists() is False
        assert kickoff_fields.filter(
            type=FieldType.TEXT,
        ).first().name == 'Text field'
        assert kickoff_fields.filter(
            type=FieldType.TEXT,
        ).first().is_required is False
        # Template has is_hidden=True → version update syncs it
        assert kickoff_fields.filter(
            type=FieldType.TEXT,
        ).first().is_hidden is True
        assert kickoff_fields.filter(
            type=FieldType.CHECKBOX,
        ).first().is_hidden is False
        assert kickoff_fields.filter(
            type=FieldType.CHECKBOX,
        ).first().selections.count() == 2
        assert kickoff_fields.filter(
            type=FieldType.CHECKBOX,
        ).first().selections.filter(value='Old name').exists() is False
        assert task_fields.count() == 2
        assert task_fields.filter(
            api_name=field_template_1.api_name,
        ).first().type == FieldType.TEXT
        assert task_fields.filter(
            api_name=field_template_1.api_name,
        ).first().name == field_template_1.name
        assert task_fields.filter(
            api_name=field_template_2.api_name,
        ).first().name == field_template_2.name
        assert task_fields.filter(
            api_name=field_template_2.api_name,
        ).first().selections.count() == 2
        assert 'old' not in task_fields.filter(
            api_name=field_template_2.api_name,
        ).first().selections.values_list('value', flat=True)
        assert 'first' in task_fields.filter(
            api_name=field_template_2.api_name,
        ).first().selections.values_list('value', flat=True)
        assert 'second' in task_fields.filter(
            api_name=field_template_2.api_name,
        ).first().selections.values_list('value', flat=True)

    def test_update_from_version__new_tasks(self):
        # arrange
        account = create_test_account()
        user = create_test_owner(account=account)
        template = create_test_template(user)
        workflow = create_test_workflow(user, template)

        last_number = 3
        new_task = TaskTemplate.objects.create(
            account=user.account,
            name='New task',
            description='New description',
            number=last_number+1,
            template=template,
            require_completion_by_all=True,
        )
        field_template_1 = FieldTemplate.objects.create(
            type=FieldType.TEXT,
            name='Text field',
            task=new_task,
            template=template,
            account=user.account,
        )
        field_template_2 = FieldTemplate.objects.create(
            type=FieldType.CHECKBOX,
            name='Checkbox field',
            task=new_task,
            template=template,
            account=user.account,
        )
        first_selection = FieldTemplateSelection.objects.create(
            value='first',
            field_template=field_template_2,
            template=template,
        )
        second_selection = FieldTemplateSelection.objects.create(
            value='second',
            field_template=field_template_2,
            template=template,
        )

        template.refresh_from_db()
        template = TemplateVersioningService(TemplateSchemaV1).save(template)
        version_service = WorkflowUpdateVersionService(
            instance=workflow,
            user=user,
            is_superuser=False,
            auth_type=AuthTokenType.USER,
        )

        # act
        version_service.update_from_version(
            data=template.data,
            version=template.version,
        )

        # assert
        workflow = Workflow.objects.get(id=workflow.id)
        last_task = workflow.tasks.filter(number=last_number+1)

        assert last_task.exists() is True
        last_task = last_task.first()
        assert last_task.name == new_task.name
        assert last_task.description == new_task.description
        assert (
            last_task.require_completion_by_all ==
            new_task.require_completion_by_all
        )
        assert last_task.output.filter(
            type=FieldType.TEXT,
        ).exists() is True
        assert last_task.output.filter(
            type=FieldType.TEXT,
        ).first().name == field_template_1.name
        assert last_task.output.filter(
            type=FieldType.CHECKBOX,
        ).exists() is True
        assert last_task.output.filter(
            type=FieldType.CHECKBOX,
        ).first().name == field_template_2.name
        assert last_task.output.filter(
            type=FieldType.CHECKBOX,
        ).first().selections.count() == 2
        assert last_task.output.filter(
            type=FieldType.CHECKBOX,
        ).first().selections.order_by(
            'value',
        ).first().value == first_selection.value
        assert last_task.output.filter(
            type=FieldType.CHECKBOX,
        ).first().selections.order_by(
            'value',
        ).last().value == second_selection.value

    def test_update_from_version__new_task_in_urgent_workflow__urgent_too(
        self,
        api_client,
    ):
        # arrange
        account = create_test_account()
        user = create_test_owner(account=account)
        template = create_test_template(user)
        workflow = create_test_workflow(user, template)
        api_client.token_authenticate(user)
        api_client.patch(
            path=f'/workflows/{workflow.id}',
            data={'is_urgent': True},
        )
        workflow.refresh_from_db()

        last_number = 3
        TaskTemplate.objects.create(
            account=user.account,
            name='New task',
            description='New description',
            number=last_number + 1,
            template=template,
            require_completion_by_all=True,
        )

        template.refresh_from_db()
        template = TemplateVersioningService(TemplateSchemaV1).save(template)
        version_service = WorkflowUpdateVersionService(
            instance=workflow,
            user=user,
            is_superuser=False,
            auth_type=AuthTokenType.USER,
        )

        # act
        version_service.update_from_version(
            data=template.data,
            version=template.version,
        )

        # assert
        workflow = Workflow.objects.get(id=workflow.id)
        last_task = workflow.tasks.filter(number=last_number + 1).first()
        assert last_task.is_urgent

    def test_update_from_version__add_attachment_to_task_description(self):
        # arrange
        account = create_test_account()
        user = create_test_owner(account=account)
        template = create_test_template(
            user=user,
            is_active=True,
        )
        markdown_value = '[attachment](http://file.png)'
        kickoff = template.kickoff_instance
        kickoff_field_template_1 = FieldTemplate.objects.create(
            type=FieldType.FILE,
            name='Screenshot',
            kickoff=kickoff,
            template=template,
            account=user.account,
        )
        workflow = create_test_workflow(user, template)
        file_field = TaskField.objects.create(
            type=FieldType.FILE,
            name='Old name',
            api_name=kickoff_field_template_1.api_name,
            kickoff=workflow.kickoff_instance,
            workflow=workflow,
            value='http://file.png',
            clear_value='http://clear-file.png',
            markdown_value=markdown_value,
            account=user.account,
        )
        FileAttachment.objects.create(
            name='attachment',
            url='http://file.png',
            workflow=workflow,
            output=file_field,
            account_id=user.account_id,
        )

        task_1 = template.tasks.get(number=1)
        task_1.description = (
            'Screenshot: {{ %s }}' % kickoff_field_template_1.api_name
        )
        task_1.save(update_fields=['description'])

        template.refresh_from_db()
        template = TemplateVersioningService(TemplateSchemaV1).save(template)
        version_service = WorkflowUpdateVersionService(
            instance=workflow,
            user=user,
            is_superuser=False,
            auth_type=AuthTokenType.USER,
        )

        # act
        version_service.update_from_version(
            data=template.data,
            version=template.version,
        )

        # assert
        task_1 = Task.objects.get(workflow=workflow, number=1)

        assert task_1.description_template == (
            'Screenshot: {{ %s }}' % kickoff_field_template_1.api_name
        )
        assert task_1.description == f'Screenshot: {markdown_value}'

    def test_update_from_version__add_user_to_current_task__ok(
        self,
        mocker,
        api_client,
    ):

        # arrange
        account = create_test_account()
        user = create_test_owner(account=account)
        template = create_test_template(
            user,
            is_active=True,
        )
        invited = create_invited_user(user)

        api_client.token_authenticate(user)
        response = api_client.post(f'/templates/{template.id}/run')
        workflow = Workflow.objects.get(id=response.data['id'])

        task_1 = template.tasks.get(number=1)
        task_1.add_raw_performer(invited)

        template.version += 1
        template.save()
        template.refresh_from_db()
        template = TemplateVersioningService(TemplateSchemaV1).save(template)

        mocker.patch(
            'src.storage.tasks.'
            'schedule_sync_workflow_attachment_permissions',
        )
        version_service = WorkflowUpdateVersionService(
            instance=workflow,
            user=user,
            is_superuser=False,
            auth_type=AuthTokenType.USER,
        )

        # act
        version_service.update_from_version(
            data=template.data,
            version=template.version,
        )

        # assert
        workflow.refresh_from_db()
        assert WorkflowPermissionService(workflow).has_view(user=invited)
        assert_guardian_view(workflow, invited)

    def test_update_from_version__remove_user_from_current_task__ok(
        self,
        mocker,
        api_client,
    ):

        # arrange
        account = create_test_account()
        owner = create_test_owner(account=account)
        user_2 = create_test_admin(account=account)
        template = create_test_template(owner, is_active=True)
        task_1 = template.tasks.get(number=1)
        task_1.add_raw_performer(user_2)

        api_client.token_authenticate(owner)
        response = api_client.post(f'/templates/{template.id}/run')
        workflow = Workflow.objects.get(id=response.data['id'])

        task_1.delete_raw_performer(user_2)
        template.version += 1
        template.save()
        template.refresh_from_db()
        template = TemplateVersioningService(TemplateSchemaV1).save(template)
        mocker.patch(
            'src.storage.tasks.'
            'schedule_sync_workflow_attachment_permissions',
        )
        version_service = WorkflowUpdateVersionService(
            instance=workflow,
            user=owner,
            is_superuser=False,
            auth_type=AuthTokenType.USER,
        )

        # act
        version_service.update_from_version(
            data=template.data,
            version=template.version,
        )

        # assert
        workflow.refresh_from_db()
        assert not WorkflowPermissionService(workflow).has_view(user=user_2)
        assert_no_guardian_view(workflow, user_2)

    def test_update_from_version__prev_task_checklist__not_changed(
        self,
        api_client,
    ):

        # arrange
        account = create_test_account()
        owner = create_test_owner(account=account)
        user_2 = create_test_admin(account=account)
        api_client.token_authenticate(user_2)
        template = create_test_template(
            user=owner,
            is_active=True,
            tasks_count=2,
        )
        field_template_1 = FieldTemplate.objects.create(
            type=FieldType.USER,
            name='user',
            kickoff=template.kickoff_instance,
            template=template,
            account=owner.account,
        )
        field_template_2 = FieldTemplate.objects.create(
            type=FieldType.STRING,
            name='text',
            kickoff=template.kickoff_instance,
            template=template,
            account=owner.account,
        )
        TemplateOwner.objects.create(
            role=OwnerRole.OWNER,
            template=template,
            account=account,
            type=OwnerType.USER,
            user_id=user_2.id,
        )
        template_task_1 = template.tasks.get(number=1)
        template_task_1.add_raw_performer(user_2)
        checklist_template_11 = create_checklist_template(
            task_template=template_task_1,
            api_name_prefix='first-',
            selections_count=2,
        )
        cl_selection_template_11 = checklist_template_11.selections.get(
            api_name='first-cl-selection-1',
        )
        cl_selection_template_11.value = (
            '+ {{%s}} +' % field_template_1.api_name
        )
        cl_selection_template_11.save(update_fields=['value'])
        cl_selection_template_12 = checklist_template_11.selections.get(
            api_name='first-cl-selection-2',
        )
        checklist_template_12 = create_checklist_template(
            task_template=template_task_1,
            api_name_prefix='second-',
        )

        # fill workflow
        response_run = api_client.post(
            f'/templates/{template.id}/run',
            data={
                'name': 'Workflow',
                'kickoff': {
                    field_template_1.api_name: str(owner.email),
                    field_template_2.api_name: 'field text',
                },
            },
        )
        workflow = Workflow.objects.get(id=response_run.data['id'])
        task_1 = workflow.tasks.get(number=1)
        checklist_1 = task_1.checklists.get(api_name='first-checklist')
        selection_11 = checklist_1.selections.get(
            api_name='first-cl-selection-1',
        )
        selection_12 = checklist_1.selections.get(
            api_name='first-cl-selection-2',
        )
        checklist_2 = task_1.checklists.get(api_name='second-checklist')
        selection_21 = checklist_2.selections.get(
            api_name='second-cl-selection-1',
        )
        selection_service = ChecklistSelectionService(
            instance=selection_11,
            user=user_2,
        )
        selection_service.mark()
        selection_service = ChecklistSelectionService(
            instance=selection_12,
            user=owner,
        )
        selection_service.mark()
        selection_service = ChecklistSelectionService(
            instance=selection_21,
            user=user_2,
        )
        selection_service.mark()

        response_complete = api_client.post(f'/v2/tasks/{task_1.id}/complete')
        workflow.refresh_from_db()

        # Change template checklists and selections
        cl_selection_template_11.value = (
            '+ {{%s}} +' % field_template_2.api_name
        )
        cl_selection_template_11.save(update_fields=['value'])
        cl_selection_template_12.delete()
        checklist_template_12.delete()

        template.refresh_from_db()
        template_version = TemplateVersioningService(
            TemplateSchemaV1,
        ).save(template)

        version_service = WorkflowUpdateVersionService(
            instance=workflow,
            user=owner,
            is_superuser=False,
            auth_type=AuthTokenType.USER,
        )

        # act
        version_service.update_from_version(
            data=template_version.data,
            version=template_version.version,
        )

        # assert
        assert response_complete.status_code == 200
        selection_11.refresh_from_db()
        assert selection_11.value == '+ field text +'
        assert selection_11.is_selected
        assert selection_11.date_selected
        assert selection_11.selected_user_id == user_2.id

        assert not ChecklistSelection.objects.filter(
            api_name=selection_12.api_name,
            checklist=checklist_1,
        ).exists()

        assert not Checklist.objects.filter(
            api_name=checklist_2.api_name,
            task=task_1,
        ).exists()

        task_1.refresh_from_db()
        assert task_1.checklists_total == 1
        assert task_1.checklists_marked == 1

    def test_update_from_version__current_task_checklist__updated(
        self,
        api_client,
    ):

        # arrange
        account = create_test_account()
        user = create_test_owner(account=account)
        user_2 = create_test_admin(account=account)
        api_client.token_authenticate(user_2)
        template = create_test_template(
            user=user,
            is_active=True,
            tasks_count=2,
        )
        field_template_1 = FieldTemplate.objects.create(
            type=FieldType.USER,
            name='user',
            kickoff=template.kickoff_instance,
            template=template,
            account=user.account,
        )
        field_template_2 = FieldTemplate.objects.create(
            type=FieldType.STRING,
            name='text',
            kickoff=template.kickoff_instance,
            template=template,
            account=user.account,
        )
        TemplateOwner.objects.create(
            role=OwnerRole.OWNER,
            template=template,
            account=user.account,
            type=OwnerType.USER,
            user_id=user_2.id,
        )
        template_task_1 = template.tasks.get(number=1)
        template_task_1.add_raw_performer(user_2)
        checklist_template_11 = create_checklist_template(
            task_template=template_task_1,
            api_name_prefix='first-',
            selections_count=2,
        )
        cl_selection_template_11 = checklist_template_11.selections.get(
            api_name='first-cl-selection-1',
        )
        cl_selection_template_12 = checklist_template_11.selections.get(
            api_name='first-cl-selection-2',
        )
        checklist_template_12 = create_checklist_template(
            task_template=template_task_1,
            api_name_prefix='second-',
        )

        # fill workflow
        response_run = api_client.post(
            f'/templates/{template.id}/run',
            data={
                'name': 'Workflow',
                'kickoff': {
                    field_template_1.api_name: str(user.email),
                    field_template_2.api_name: 'field text',
                },
            },
        )
        workflow = Workflow.objects.get(id=response_run.data['id'])

        task_1 = workflow.tasks.get(number=1)
        checklist_1 = task_1.checklists.get(api_name='first-checklist')
        selection_11 = checklist_1.selections.get(
            api_name='first-cl-selection-1',
        )
        selection_12 = checklist_1.selections.get(
            api_name='first-cl-selection-2',
        )
        checklist_2 = task_1.checklists.get(api_name='second-checklist')
        selection_service = ChecklistSelectionService(
            instance=selection_11,
            user=user_2,
        )
        selection_service.mark()

        # Change template checklists and selections
        cl_selection_template_11.value = (
            '+ {{%s}} +' % field_template_2.api_name
        )
        cl_selection_template_11.save(update_fields=['value'])
        cl_selection_template_12.delete()
        checklist_template_12.delete()

        template.refresh_from_db()
        template_version = TemplateVersioningService(
            TemplateSchemaV1,
        ).save(template)

        version_service = WorkflowUpdateVersionService(
            instance=workflow,
            user=user,
            is_superuser=False,
            auth_type=AuthTokenType.USER,
        )

        # act
        version_service.update_from_version(
            data=template_version.data,
            version=template_version.version,
        )

        # assert
        task_1.refresh_from_db()
        selection_11.refresh_from_db()
        assert selection_11.value == '+ field text +'
        assert selection_11.is_selected
        assert selection_11.date_selected
        assert selection_11.selected_user_id == user_2.id

        assert not ChecklistSelection.objects.filter(
            api_name=selection_12.api_name,
            checklist=checklist_1,
        ).exists()

        assert not Checklist.objects.filter(
            api_name=checklist_2.api_name,
            task=task_1,
        ).exists()

        assert task_1.checklists_total == 1
        assert task_1.checklists_marked == 1

    def test_update_from_version__next_task_checklist__updated(
        self,
        api_client,
    ):

        # arrange
        account = create_test_account()
        owner = create_test_owner(account=account)
        user_2 = create_test_admin(account=account)
        api_client.token_authenticate(user_2)
        template = create_test_template(
            user=owner,
            is_active=True,
            tasks_count=2,
        )
        field_template_1 = FieldTemplate.objects.create(
            type=FieldType.USER,
            name='user',
            kickoff=template.kickoff_instance,
            template=template,
            account=owner.account,
        )
        field_template_2 = FieldTemplate.objects.create(
            type=FieldType.STRING,
            name='text',
            kickoff=template.kickoff_instance,
            template=template,
            account=owner.account,
        )
        TemplateOwner.objects.create(
            role=OwnerRole.OWNER,
            template=template,
            account=account,
            type=OwnerType.USER,
            user_id=user_2.id,
        )
        template_task_2 = template.tasks.get(number=2)
        template_task_2.add_raw_performer(user_2)
        checklist_template_11 = create_checklist_template(
            task_template=template_task_2,
            api_name_prefix='first-',
            selections_count=2,
        )
        cl_selection_template_11 = checklist_template_11.selections.get(
            api_name='first-cl-selection-1',
        )
        cl_selection_template_12 = checklist_template_11.selections.get(
            api_name='first-cl-selection-2',
        )
        checklist_template_12 = create_checklist_template(
            task_template=template_task_2,
            api_name_prefix='second-',
        )

        # fill workflow
        response_run = api_client.post(
            f'/templates/{template.id}/run',
            data={
                'name': 'Workflow',
                'kickoff': {
                    field_template_1.api_name: str(owner.email),
                    field_template_2.api_name: 'field text',
                },
            },
        )
        workflow = Workflow.objects.get(id=response_run.data['id'])

        task_2 = workflow.tasks.get(number=2)
        checklist_1 = task_2.checklists.get(api_name='first-checklist')
        selection_11 = checklist_1.selections.get(
            api_name='first-cl-selection-1',
        )
        selection_12 = checklist_1.selections.get(
            api_name='first-cl-selection-2',
        )
        checklist_2 = task_2.checklists.get(api_name='second-checklist')

        # Change template checklists and selections
        cl_selection_template_11.value = (
            '+ {{%s}} +' % field_template_2.api_name
        )
        cl_selection_template_11.save(update_fields=['value'])
        cl_selection_template_12.delete()
        checklist_template_12.delete()

        template.refresh_from_db()
        template_version = TemplateVersioningService(
            TemplateSchemaV1,
        ).save(template)

        version_service = WorkflowUpdateVersionService(
            instance=workflow,
            user=owner,
            is_superuser=False,
            auth_type=AuthTokenType.USER,
        )

        # act
        version_service.update_from_version(
            data=template_version.data,
            version=template_version.version,
        )

        # assert
        task_2.refresh_from_db()
        selection_11.refresh_from_db()
        assert selection_11.value == '+ field text +'
        assert not selection_11.is_selected
        assert selection_11.date_selected is None
        assert selection_11.selected_user_id is None

        assert not ChecklistSelection.objects.filter(
            api_name=selection_12.api_name,
            checklist=checklist_1,
        ).exists()

        assert not Checklist.objects.filter(
            api_name=checklist_2.api_name,
            task=task_2,
        ).exists()

        assert task_2.checklists_total == 1
        assert task_2.checklists_marked == 0

    def test_update_from_version__disable_name_template__not_change_wf_name(
        self,
    ):

        # arrange
        account = create_test_account()
        user = create_test_owner(account=account)
        old_template_name = 'Old template name'
        wf_name_template = ''
        template = create_test_template(
            user=user,
            name=old_template_name,
            is_active=True,
            wf_name_template=wf_name_template,
        )
        old_wf_name = f'{old_template_name} Wow!'
        workflow = create_test_workflow(
            name=old_wf_name,
            user=user,
            template=template,
            name_template=wf_name_template,
        )

        template.name = 'New name'
        template.save(update_fields=['name'])
        template.refresh_from_db()
        template = TemplateVersioningService(TemplateSchemaV1).save(template)

        version_service = WorkflowUpdateVersionService(
            instance=workflow,
            user=user,
            is_superuser=False,
            auth_type=AuthTokenType.USER,
        )

        # act
        version_service.update_from_version(
            data=template.data,
            version=template.version,
        )

        # assert
        workflow.refresh_from_db()
        assert workflow.name == old_wf_name
        assert workflow.name_template == wf_name_template

    def test_update_from_version__enable_name_template__not_change_wf_name(
        self,
    ):

        # arrange
        account = create_test_account()
        user = create_test_owner(account=account)
        template = create_test_template(
            user=user,
            name='Old template name',
            is_active=True,
        )
        old_wf_name = 'Old wf name'
        workflow = create_test_workflow(
            name=old_wf_name,
            name_template=old_wf_name,
            user=user,
            template=template,
        )

        wf_name_template = '{{ template-name }} Wow!'
        new_template_name = 'New name'
        template.name = new_template_name
        template.wf_name_template = wf_name_template
        template.save()
        template.refresh_from_db()
        template = TemplateVersioningService(TemplateSchemaV1).save(template)

        version_service = WorkflowUpdateVersionService(
            instance=workflow,
            user=user,
            is_superuser=False,
            auth_type=AuthTokenType.USER,
        )

        # act
        version_service.update_from_version(
            data=template.data,
            version=template.version,
        )

        # assert
        workflow.refresh_from_db()
        assert workflow.name == old_wf_name
        assert workflow.name_template == old_wf_name

    def test_update_from_version__show_removed__unhides(
        self,
    ):

        """

        Full bug-7B reproduction: field hidden by a Show
        ruleset becomes visible after the ruleset is removed
        from the template and the version is applied.

        """

        # arrange
        account = create_test_account()
        user = create_test_owner(account=account)
        template = create_test_template(
            user=user,
            is_active=True,
            tasks_count=1,
        )
        workflow = create_test_workflow(
            user=user,
            template=template,
        )
        task_tpl = template.tasks.get(number=1)

        # Add source + target fields to the template
        source_ft = FieldTemplate.objects.create(
            type=FieldType.STRING,
            name='Source',
            task=task_tpl,
            template=template,
            account=account,
        )
        target_ft = FieldTemplate.objects.create(
            type=FieldType.STRING,
            name='Target',
            task=task_tpl,
            template=template,
            account=account,
            is_hidden=True,
        )

        # Add Show ruleset to the template field
        rs_tpl = FieldTemplateRuleSet.objects.create(
            account=account,
            template=template,
            field=target_ft,
            name='Show when yes',
            type=FieldRuleType.SHOW,
            order=1,
            api_name='rs-show-tpl',
        )
        gor_tpl = FieldTemplateRuleGroupOr.objects.create(
            account=account,
            template=template,
            ruleset=rs_tpl,
            api_name='gor-tpl',
        )
        FieldTemplateRuleGroupAnd.objects.create(
            account=account,
            template=template,
            group_or=gor_tpl,
            field=source_ft.api_name,
            operator=FieldRuleOperator.EQUAL,
            value='yes',
            api_name='gand-tpl',
        )

        # Version 1: template has the Show ruleset
        template.refresh_from_db()
        v1 = TemplateVersioningService(
            TemplateSchemaV1,
        ).save(template)

        svc_v1 = WorkflowUpdateVersionService(
            instance=workflow,
            user=user,
            is_superuser=False,
            auth_type=AuthTokenType.USER,
        )
        svc_v1.update_from_version(
            data=v1.data,
            version=v1.version,
        )

        # Verify: field is hidden (source empty → not 'yes')
        task = workflow.tasks.get(number=1)
        target = task.output.get(
            api_name=target_ft.api_name,
        )
        assert target.is_hidden is True

        # Remove the Show ruleset from the template
        rs_tpl.delete()
        target_ft.is_hidden = False
        target_ft.save(update_fields=['is_hidden'])

        # Version 2: template without the Show ruleset
        template.refresh_from_db()
        v2 = TemplateVersioningService(
            TemplateSchemaV1,
        ).save(template)

        svc_v2 = WorkflowUpdateVersionService(
            instance=workflow,
            user=user,
            is_superuser=False,
            auth_type=AuthTokenType.USER,
        )

        # act
        svc_v2.update_from_version(
            data=v2.data,
            version=v2.version,
        )

        # assert
        target.refresh_from_db()
        assert target.is_hidden is False

    def test_update_from_version__validator_on_existing_data__ok(
        self,
    ):

        """

        BUG-VU regression: version update with a new validator
        must not raise when existing kickoff data does not
        satisfy the validator. Only Show rulesets are evaluated
        during version update.

        """

        # arrange
        account = create_test_account()
        user = create_test_owner(account=account)
        template = create_test_template(
            user=user,
            is_active=True,
            tasks_count=1,
        )
        kickoff_tpl = template.kickoff_instance

        # Add a kickoff field to the template
        amount_ft = FieldTemplate.objects.create(
            type=FieldType.NUMBER,
            name='Amount',
            kickoff=kickoff_tpl,
            template=template,
            account=account,
        )

        # Version 1: no validator
        template.refresh_from_db()
        TemplateVersioningService(
            TemplateSchemaV1,
        ).save(template)

        workflow = create_test_workflow(
            user=user,
            template=template,
        )

        # Set kickoff value that would fail future validator
        kickoff = workflow.kickoff_instance
        kickoff_field = TaskField.objects.create(
            type=FieldType.NUMBER,
            name='Amount',
            api_name=amount_ft.api_name,
            kickoff=kickoff,
            workflow=workflow,
            account=account,
            value='5',
        )

        # Add a validator ruleset to the template field
        rs_tpl = FieldTemplateRuleSet.objects.create(
            account=account,
            template=template,
            field=amount_ft,
            name='Must be > 10',
            type=FieldRuleType.VALIDATOR,
            order=1,
            api_name='rs-val-tpl',
        )
        gor_tpl = FieldTemplateRuleGroupOr.objects.create(
            account=account,
            template=template,
            ruleset=rs_tpl,
            api_name='gor-val-tpl',
        )
        FieldTemplateRuleGroupAnd.objects.create(
            account=account,
            template=template,
            group_or=gor_tpl,
            field=amount_ft.api_name,
            operator=FieldRuleOperator.GREATER_THAN,
            value='10',
            api_name='gand-val-tpl',
        )

        # Version 2: with validator
        template.refresh_from_db()
        v2 = TemplateVersioningService(
            TemplateSchemaV1,
        ).save(template)

        svc = WorkflowUpdateVersionService(
            instance=workflow,
            user=user,
            is_superuser=False,
            auth_type=AuthTokenType.USER,
        )

        # act — must not raise
        svc.update_from_version(
            data=v2.data,
            version=v2.version,
        )

        # assert — workflow updated, value preserved
        kickoff_field.refresh_from_db()
        assert kickoff_field.value == '5'
        workflow.refresh_from_db()
        assert workflow.version == v2.version

    def test_update_from_version__deleted_field_show_ruleset__ok(
        self,
    ):

        """

        BUG-V1 regression: when a template field with a Show
        ruleset is removed, version update must exclude the
        soft-deleted runtime field's rulesets from evaluation.

        """

        # arrange
        account = create_test_account()
        user = create_test_owner(account=account)
        template = create_test_template(
            user=user,
            is_active=True,
            tasks_count=1,
        )
        task_tpl = template.tasks.get(number=1)

        source_ft = FieldTemplate.objects.create(
            type=FieldType.STRING,
            name='Source',
            task=task_tpl,
            template=template,
            account=account,
        )
        target_ft = FieldTemplate.objects.create(
            type=FieldType.STRING,
            name='Target',
            task=task_tpl,
            template=template,
            account=account,
            is_hidden=True,
        )

        # Show ruleset on target, depends on source
        rs_tpl = FieldTemplateRuleSet.objects.create(
            account=account,
            template=template,
            field=target_ft,
            name='Show when yes',
            type=FieldRuleType.SHOW,
            order=1,
            api_name='rs-show-tpl',
        )
        gor_tpl = FieldTemplateRuleGroupOr.objects.create(
            account=account,
            template=template,
            ruleset=rs_tpl,
            api_name='gor-tpl',
        )
        FieldTemplateRuleGroupAnd.objects.create(
            account=account,
            template=template,
            group_or=gor_tpl,
            field=source_ft.api_name,
            operator=FieldRuleOperator.EQUAL,
            value='yes',
            api_name='gand-tpl',
        )

        # Version 1 — both fields + ruleset
        template.refresh_from_db()
        v1 = TemplateVersioningService(
            TemplateSchemaV1,
        ).save(template)
        workflow = create_test_workflow(
            user=user,
            template=template,
        )
        svc_v1 = WorkflowUpdateVersionService(
            instance=workflow,
            user=user,
            is_superuser=False,
            auth_type=AuthTokenType.USER,
        )
        svc_v1.update_from_version(
            data=v1.data,
            version=v1.version,
        )

        task = workflow.tasks.get(number=1)
        assert task.output.filter(
            api_name=target_ft.api_name,
        ).exists()

        # Remove target field (and its ruleset) from template
        rs_tpl.delete()
        target_ft.delete()

        # Version 2 — only source field, no ruleset
        template.refresh_from_db()
        v2 = TemplateVersioningService(
            TemplateSchemaV1,
        ).save(template)

        svc_v2 = WorkflowUpdateVersionService(
            instance=workflow,
            user=user,
            is_superuser=False,
            auth_type=AuthTokenType.USER,
        )

        # act — must not raise
        svc_v2.update_from_version(
            data=v2.data,
            version=v2.version,
        )

        # assert
        task.refresh_from_db()
        assert not task.output.filter(
            api_name=target_ft.api_name,
            is_deleted=False,
        ).exists()
        assert task.output.filter(
            api_name=source_ft.api_name,
            is_deleted=False,
        ).exists()
        workflow.refresh_from_db()
        assert workflow.version == v2.version

    def test_update_from_version__new_required_show_field__ok(
        self,
    ):

        """

        BUG-11 regression: when a template adds a new required
        field with a Show ruleset and the Show condition is
        already satisfied by existing kickoff data, version
        update must not raise FieldRuleCheckServiceException.
        Only visibility is recalculated during version update,
        required+empty validation is skipped.

        """

        # arrange
        account = create_test_account()
        user = create_test_owner(account=account)
        template = create_test_template(
            user=user,
            is_active=True,
            tasks_count=1,
        )
        kickoff_tpl = template.kickoff_instance

        # Kickoff checkbox — the Show condition source
        flag_ft = FieldTemplate.objects.create(
            type=FieldType.CHECKBOX,
            name='Flag',
            kickoff=kickoff_tpl,
            template=template,
            account=account,
        )
        FieldTemplateSelection.objects.create(
            value='Yes',
            field_template=flag_ft,
            template=template,
        )

        # Version 1: template with flag only
        template.refresh_from_db()
        v1 = TemplateVersioningService(
            TemplateSchemaV1,
        ).save(template)

        workflow = create_test_workflow(
            user=user,
            template=template,
        )

        # Apply v1 to create kickoff fields
        svc_v1 = WorkflowUpdateVersionService(
            instance=workflow,
            user=user,
            is_superuser=False,
            auth_type=AuthTokenType.USER,
        )
        svc_v1.update_from_version(
            data=v1.data,
            version=v1.version,
        )

        # Simulate: user checked "Yes" in kickoff
        kickoff = workflow.kickoff_instance
        flag_field = kickoff.output.get(
            api_name=flag_ft.api_name,
        )
        flag_field.value = 'Yes'
        flag_field.save(update_fields=['value'])

        # Add a new required field with Show (show when Flag=Yes)
        new_ft = FieldTemplate.objects.create(
            type=FieldType.STRING,
            name='Details',
            kickoff=kickoff_tpl,
            template=template,
            account=account,
            is_required=True,
            is_hidden=True,
        )
        create_test_field_show_ruleset(
            account=account,
            template=template,
            field=new_ft,
            source_field_api_name=flag_ft.api_name,
            operator=FieldRuleOperator.EQUAL,
            value='Yes',
        )

        # Version 2: with the new required Show field
        template.refresh_from_db()
        v2 = TemplateVersioningService(
            TemplateSchemaV1,
        ).save(template)

        svc_v2 = WorkflowUpdateVersionService(
            instance=workflow,
            user=user,
            is_superuser=False,
            auth_type=AuthTokenType.USER,
        )

        # act — must not raise
        svc_v2.update_from_version(
            data=v2.data,
            version=v2.version,
        )

        # assert — field created, visible (condition met), empty
        new_field = kickoff.output.get(
            api_name=new_ft.api_name,
        )
        assert new_field.is_required is True
        assert new_field.is_hidden is False
        assert new_field.value == ''
        workflow.refresh_from_db()
        assert workflow.version == v2.version

    def test_update_from_version__new_optional_show_field__hidden(
        self,
    ):

        """

        Version update adds a new optional field with a Show
        ruleset. The Show condition is NOT met (source field
        empty) → the new field must be hidden.

        """

        # arrange
        account = create_test_account()
        user = create_test_owner(account=account)
        template = create_test_template(
            user=user,
            is_active=True,
            tasks_count=1,
        )
        kickoff_tpl = template.kickoff_instance

        flag_ft = FieldTemplate.objects.create(
            type=FieldType.STRING,
            name='Flag',
            kickoff=kickoff_tpl,
            template=template,
            account=account,
        )

        # Version 1: flag field only
        template.refresh_from_db()
        v1 = TemplateVersioningService(
            TemplateSchemaV1,
        ).save(template)

        workflow = create_test_workflow(
            user=user,
            template=template,
        )

        svc_v1 = WorkflowUpdateVersionService(
            instance=workflow,
            user=user,
            is_superuser=False,
            auth_type=AuthTokenType.USER,
        )
        svc_v1.update_from_version(
            data=v1.data,
            version=v1.version,
        )

        # Flag field left empty — Show condition won't be met

        # Add new optional field with Show (show when Flag=yes)
        new_ft = FieldTemplate.objects.create(
            type=FieldType.STRING,
            name='Details',
            kickoff=kickoff_tpl,
            template=template,
            account=account,
            is_required=False,
            is_hidden=True,
        )
        create_test_field_show_ruleset(
            account=account,
            template=template,
            field=new_ft,
            source_field_api_name=flag_ft.api_name,
        )

        # Version 2: with the new Show field
        template.refresh_from_db()
        v2 = TemplateVersioningService(
            TemplateSchemaV1,
        ).save(template)

        svc_v2 = WorkflowUpdateVersionService(
            instance=workflow,
            user=user,
            is_superuser=False,
            auth_type=AuthTokenType.USER,
        )

        # act
        svc_v2.update_from_version(
            data=v2.data,
            version=v2.version,
        )

        # assert — field hidden (condition not met)
        kickoff = workflow.kickoff_instance
        new_field = kickoff.output.get(
            api_name=new_ft.api_name,
        )
        assert new_field.is_hidden is True
        assert new_field.is_required is False
        workflow.refresh_from_db()
        assert workflow.version == v2.version

    def test_update_from_version__new_required_show_field_unmet__hidden(
        self,
    ):

        """

        Version update adds a new required field with a Show
        ruleset. The Show condition is NOT met → the field
        stays hidden and version update succeeds (hidden
        required fields are not validated).

        """

        # arrange
        account = create_test_account()
        user = create_test_owner(account=account)
        template = create_test_template(
            user=user,
            is_active=True,
            tasks_count=1,
        )
        kickoff_tpl = template.kickoff_instance

        flag_ft = FieldTemplate.objects.create(
            type=FieldType.CHECKBOX,
            name='Flag',
            kickoff=kickoff_tpl,
            template=template,
            account=account,
        )
        FieldTemplateSelection.objects.create(
            value='Yes',
            field_template=flag_ft,
            template=template,
        )

        # Version 1: flag field only
        template.refresh_from_db()
        v1 = TemplateVersioningService(
            TemplateSchemaV1,
        ).save(template)

        workflow = create_test_workflow(
            user=user,
            template=template,
        )

        svc_v1 = WorkflowUpdateVersionService(
            instance=workflow,
            user=user,
            is_superuser=False,
            auth_type=AuthTokenType.USER,
        )
        svc_v1.update_from_version(
            data=v1.data,
            version=v1.version,
        )

        # Flag left unchecked — Show condition won't be met

        # Add new required field with Show (show when Flag=Yes)
        new_ft = FieldTemplate.objects.create(
            type=FieldType.STRING,
            name='Details',
            kickoff=kickoff_tpl,
            template=template,
            account=account,
            is_required=True,
            is_hidden=True,
        )
        create_test_field_show_ruleset(
            account=account,
            template=template,
            field=new_ft,
            source_field_api_name=flag_ft.api_name,
            operator=FieldRuleOperator.EQUAL,
            value='Yes',
        )

        # Version 2: with the new required Show field
        template.refresh_from_db()
        v2 = TemplateVersioningService(
            TemplateSchemaV1,
        ).save(template)

        svc_v2 = WorkflowUpdateVersionService(
            instance=workflow,
            user=user,
            is_superuser=False,
            auth_type=AuthTokenType.USER,
        )

        # act — must not raise
        svc_v2.update_from_version(
            data=v2.data,
            version=v2.version,
        )

        # assert — field hidden (condition not met), required
        kickoff = workflow.kickoff_instance
        new_field = kickoff.output.get(
            api_name=new_ft.api_name,
        )
        assert new_field.is_hidden is True
        assert new_field.is_required is True
        assert new_field.value == ''
        workflow.refresh_from_db()
        assert workflow.version == v2.version

    def test_update_from_version__task_show_refs_kickoff__ok(
        self,
    ):

        """

        Version update adds a task field with a Show ruleset
        that references a kickoff field. The kickoff field
        has a value that satisfies the condition → the task
        field becomes visible.

        """

        # arrange
        account = create_test_account()
        user = create_test_owner(account=account)
        template = create_test_template(
            user=user,
            is_active=True,
            tasks_count=1,
        )
        kickoff_tpl = template.kickoff_instance
        task_tpl = template.tasks.get(number=1)

        # Kickoff string field — the Show condition source
        source_ft = FieldTemplate.objects.create(
            type=FieldType.STRING,
            name='Priority',
            kickoff=kickoff_tpl,
            template=template,
            account=account,
        )

        # Version 1: only kickoff field
        template.refresh_from_db()
        v1 = TemplateVersioningService(
            TemplateSchemaV1,
        ).save(template)

        workflow = create_test_workflow(
            user=user,
            template=template,
        )

        svc_v1 = WorkflowUpdateVersionService(
            instance=workflow,
            user=user,
            is_superuser=False,
            auth_type=AuthTokenType.USER,
        )
        svc_v1.update_from_version(
            data=v1.data,
            version=v1.version,
        )

        # Set kickoff value that will satisfy Show condition
        kickoff = workflow.kickoff_instance
        source_field = kickoff.output.get(
            api_name=source_ft.api_name,
        )
        source_field.value = 'high'
        source_field.save(update_fields=['value'])

        # Add task field with Show referencing kickoff field
        target_ft = FieldTemplate.objects.create(
            type=FieldType.TEXT,
            name='Justification',
            task=task_tpl,
            template=template,
            account=account,
            is_hidden=True,
        )
        create_test_field_show_ruleset(
            account=account,
            template=template,
            field=target_ft,
            source_field_api_name=source_ft.api_name,
            operator=FieldRuleOperator.EQUAL,
            value='high',
        )

        # Version 2: with task Show field
        template.refresh_from_db()
        v2 = TemplateVersioningService(
            TemplateSchemaV1,
        ).save(template)

        svc_v2 = WorkflowUpdateVersionService(
            instance=workflow,
            user=user,
            is_superuser=False,
            auth_type=AuthTokenType.USER,
        )

        # act
        svc_v2.update_from_version(
            data=v2.data,
            version=v2.version,
        )

        # assert — task field visible (kickoff value = 'high')
        task = workflow.tasks.get(number=1)
        target_field = task.output.get(
            api_name=target_ft.api_name,
        )
        assert target_field.is_hidden is False
        workflow.refresh_from_db()
        assert workflow.version == v2.version
