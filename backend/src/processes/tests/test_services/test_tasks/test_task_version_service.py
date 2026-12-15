import pytest
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.utils import timezone

from src.authentication.enums import AuthTokenType
from src.processes.enums import (
    DirectlyStatus,
    DueDateRule,
    FieldRuleOperator,
    FieldRuleType,
    FieldRuleValueType,
    FieldSetRuleOperator,
    FieldType,
    PerformerType,
    PredicateOperator,
    TaskStatus,
    WorkflowStatus,
)
from src.processes.models.workflows.fieldset import FieldSet, FieldSetRuleSet
from src.processes.models.workflows.fields import (
    FieldRuleGroupOr,
    FieldRuleSet,
    FieldSelection,
    TaskField,
)
from src.processes.models.workflows.raw_due_date import RawDueDate
from src.processes.models.workflows.task import (
    Delay,
    TaskPerformer,
)
from src.processes.services.tasks.task_version import (
    TaskUpdateVersionService,
)
from src.processes.services.versioning.schemas import (
    TaskSchemaV1,
)
from src.processes.services.workflow_action import (
    WorkflowActionService,
)
from src.processes.tests.fixtures import (
    create_test_account,
    create_test_admin,
    create_test_group,
    create_test_not_admin,
    create_test_owner,
    create_test_template,
    create_test_workflow,
    create_test_fieldset,
)

from src.processes.enums import (
    FieldSetLayout,
    LabelPosition,
)


UserModel = get_user_model()
pytestmark = pytest.mark.django_db


class TestTaskUpdateVersionService:

    def test_create_or_update_instance__update_all_fields__ok(self, mocker):

        # arrange
        name = 'One of task {{ some-api_name }}'
        api_name = 'task-1'
        revert_task = 'task-0'
        description = 'Some \n {{ another-api_name }} description'

        user = create_test_owner()
        template = create_test_template(user=user, tasks_count=1)
        workflow = create_test_workflow(
            user=user,
            template=template,
            is_urgent=True,
        )
        clear_description = 'Some \n clear description'
        clear_mock = mocker.patch(
            'src.services.markdown.MarkdownService.clear',
            return_value=clear_description,
        )
        template_task = template.tasks.get(number=1)
        template_task.api_name = api_name
        template_task.name = name
        template_task.skip_on_return = True
        template_task.revert_task = revert_task
        template_task.name_template = name
        template_task.description = description
        template_task.description_template = description
        template_task.require_completion_by_all = True
        template_task.save()
        task_data = TaskSchemaV1(instance=template_task).data

        task = workflow.tasks.get(number=1)

        service = TaskUpdateVersionService(
            user=user,
            instance=task,
            auth_type=AuthTokenType.USER,
            is_superuser=False,
        )

        # act
        task = service._create_or_update_instance(
            data=task_data,
            workflow=workflow,
            fields_values={},
        )

        # assert
        assert task.api_name == api_name
        assert task.account == user.account
        assert task.workflow == workflow
        assert task.name == name
        assert task.skip_on_return is True
        assert task.revert_task == revert_task
        assert task.name_template == name
        assert task.description == description
        assert task.clear_description == clear_description
        assert task.description_template == description
        assert task.number == 1
        assert task.require_completion_by_all is True
        assert task.is_urgent is True
        clear_mock.assert_called_once_with(description)

    def test_create_or_update_instance__remove_revert_task__ok(self):

        # arrange
        user = create_test_owner()
        template = create_test_template(user=user, tasks_count=1)
        template_task = template.tasks.get(number=1)
        task_data = TaskSchemaV1(instance=template_task).data
        workflow = create_test_workflow(
            user=user,
            template=template,
        )
        task = workflow.tasks.get(number=1)
        service = TaskUpdateVersionService(
            user=user,
            instance=task,
            auth_type=AuthTokenType.USER,
            is_superuser=False,
        )

        # act
        task = service._create_or_update_instance(
            data=task_data,
            workflow=workflow,
            fields_values={},
        )

        # assert
        assert task.revert_task is None

    def test_update_from_version__only_required_fields__ok(self, mocker):

        # arrange
        user = create_test_owner()
        workflow = create_test_workflow(user, tasks_count=1)
        task = workflow.tasks.get(number=1)
        service = TaskUpdateVersionService(
            user=user,
            instance=task,
            auth_type=AuthTokenType.USER,
            is_superuser=False,
        )
        version = 1
        data = {
            'id': 27,
            'api_name': 'task-r5btf7',
            'name': 'Task #1',
            'description': None,
            'number': 1,
            'require_completion_by_all': False,
            'raw_performers': [
                {
                    'id': 55,
                    'type': 'user',
                    'user_id': 27,
                    'api_name': 'raw-performer-1',
                },
            ],
        }

        fields_values = {'key': 'value'}
        fields_values_mock = mocker.patch(
            'src.processes.models.workflows.workflow.Workflow.'
            'get_fields_markdown_values',
            return_value=fields_values,
        )
        create_or_update_instance_mock = mocker.patch(
            'src.processes.services.tasks.task_version.'
            'TaskUpdateVersionService._create_or_update_instance',
        )
        update_fields_mock = mocker.patch(
            'src.processes.services.tasks.task_version.'
            'TaskUpdateVersionService._update_fields',
        )
        update_conditions_mock = mocker.patch(
            'src.processes.services.tasks.task_version.'
            'TaskUpdateVersionService._update_conditions',
        )
        update_checklists_mock = mocker.patch(
            'src.processes.services.tasks.task_version.'
            'TaskUpdateVersionService._update_checklists',
        )
        update_raw_due_date_mock = mocker.patch(
            'src.processes.services.tasks.task_version.'
            'TaskUpdateVersionService._update_raw_due_date',
        )
        set_due_date_from_template = mocker.patch(
            'src.processes.services.tasks.task.'
            'TaskService.set_due_date_from_template',
        )
        update_raw_performers_mock = mocker.patch(
            'src.processes.models.workflows.task.Task.'
            'update_raw_performers_from_task_template',
        )
        update_performers_mock = mocker.patch(
            'src.processes.services.tasks.task_version.'
            'TaskUpdateVersionService._update_performers',
        )
        update_delay_mock = mocker.patch(
            'src.processes.services.tasks.task_version.'
            'TaskUpdateVersionService._update_delay',
        )

        # act
        service.update_from_version(
            data=data,
            version=1,
            workflow=workflow,
        )

        # assert
        fields_values_mock.assert_called_once_with()
        create_or_update_instance_mock.assert_called_once_with(
            data=data,
            workflow=workflow,
            fields_values=fields_values,
        )
        update_fields_mock.assert_called_once_with(
            data=None,
            version=version,
        )
        update_conditions_mock.assert_called_once_with(data=None)
        update_checklists_mock.assert_called_once_with(
            data=None,
            version=version,
            fields_values=fields_values,
        )
        update_raw_due_date_mock.assert_called_once_with(data=None)
        set_due_date_from_template.assert_called_once()
        task.refresh_from_db()
        assert task.due_date is None

        update_raw_performers_mock.assert_called_once_with(data)
        update_performers_mock.assert_called_once_with(data)
        update_performers_mock.assert_called_once()
        update_delay_mock.assert_called_once_with(new_duration=None)

    def test_update_from_version__all_fields__active_task__ok(self, mocker):

        # arrange
        user = create_test_owner()
        workflow = create_test_workflow(user, tasks_count=1)
        task = workflow.tasks.get(number=1)
        service = TaskUpdateVersionService(
            user=user,
            instance=task,
            auth_type=AuthTokenType.USER,
            is_superuser=False,
        )
        version = 1
        data = {
            'id': 27,
            'api_name': 'task-r5btf7',
            'name': 'Task #1',
            'description': '*Some text*',
            'clear_description': 'Some text',
            'number': 1,
            'require_completion_by_all': False,
            'fields': [
                {
                    'order': 1,
                    'name': 'First step performer',
                    'type': FieldType.USER,
                    'api_name': 'user-field-1',
                    'is_required': True,
                },
            ],
            'delay': '1 00:00:00',
            'conditions': [
                {
                    'order': 1,
                    'api_name': 'condition-1',
                    'action': 'skip_task',
                    'rules': [
                        {
                            'api_name': 'rule-1',
                            'predicates': [
                                {
                                    'operator': PredicateOperator.EQUAL,
                                    'field': 'client-name-1',
                                    'field_type': FieldType.TEXT,
                                    'value': 'Captain Marvel',
                                },
                            ],
                        },
                    ],
                },
            ],
            'raw_performers': [
                {
                    'id': 55,
                    'type': 'user',
                    'user_id': 27,
                    'api_name': None,
                },
            ],
            'raw_due_date': {
                'api_name': 'raw-due-date-bwybf0',
                'rule': 'after task started',
                'duration_months': 3,
                'duration': '1 00:00:00',
                'source_id': 'task-r5btf7',
            },
            'checklists': [
                {
                    'api_name': 'checklist-1',
                    'selections': [
                        {
                            'api_name': 'cl-selection-1',
                            'value': 'some value 1',
                        },
                    ],
                },
            ],
        }

        fields_values = {'key': 'value'}
        fields_values_mock = mocker.patch(
            'src.processes.models.workflows.workflow.Workflow.'
            'get_fields_markdown_values',
            return_value=fields_values,
        )
        create_or_update_instance_mock = mocker.patch(
            'src.processes.services.tasks.task_version.'
            'TaskUpdateVersionService._create_or_update_instance',
        )
        update_fields_mock = mocker.patch(
            'src.processes.services.tasks.task_version.'
            'TaskUpdateVersionService._update_fields',
        )
        update_conditions_mock = mocker.patch(
            'src.processes.services.tasks.task_version.'
            'TaskUpdateVersionService._update_conditions',
        )
        update_checklists_mock = mocker.patch(
            'src.processes.services.tasks.task_version.'
            'TaskUpdateVersionService._update_checklists',
        )
        update_raw_due_date_mock = mocker.patch(
            'src.processes.services.tasks.task_version.'
            'TaskUpdateVersionService._update_raw_due_date',
        )
        set_due_date_from_template = mocker.patch(
            'src.processes.services.tasks.task.'
            'TaskService.set_due_date_from_template',
        )
        update_raw_performers_mock = mocker.patch(
            'src.processes.models.workflows.task.Task.'
            'update_raw_performers_from_task_template',
        )
        update_performers_mock = mocker.patch(
            'src.processes.services.tasks.task_version.'
            'TaskUpdateVersionService._update_performers',
        )
        update_delay_mock = mocker.patch(
            'src.processes.services.tasks.task_version.'
            'TaskUpdateVersionService._update_delay',
        )

        # act
        service.update_from_version(
            data=data,
            version=1,
            workflow=workflow,
        )

        # assert
        fields_values_mock.assert_called_once_with()
        create_or_update_instance_mock.assert_called_once_with(
            data=data,
            workflow=workflow,
            fields_values=fields_values,
        )
        update_fields_mock.assert_called_once_with(
            data=data['fields'],
            version=version,
        )
        update_conditions_mock.assert_called_once_with(
            data=data['conditions'],
        )
        update_checklists_mock.assert_called_once_with(
            data=data['checklists'],
            version=version,
            fields_values=fields_values,
        )
        update_raw_due_date_mock.assert_called_once_with(
            data=data['raw_due_date'],
        )
        set_due_date_from_template.assert_called_once()
        update_raw_performers_mock.assert_called_once_with(data)
        update_performers_mock.assert_called_once_with(data)
        update_performers_mock.assert_called_once()
        update_delay_mock.assert_called_once_with(new_duration=data['delay'])

    def test_update_from_version__future_task__ok(self, mocker):

        # arrange
        user = create_test_owner()
        workflow = create_test_workflow(user, tasks_count=2)
        task = workflow.tasks.get(number=2)
        service = TaskUpdateVersionService(
            user=user,
            instance=task,
            auth_type=AuthTokenType.USER,
            is_superuser=False,
        )
        data = {
            'id': 27,
            'api_name': 'task-r5btf7',
            'name': 'Task #1',
            'description': None,
            'number': 1,
            'require_completion_by_all': False,
            'raw_performers': [
                {
                    'id': 55,
                    'type': 'user',
                    'user_id': 27,
                    'api_name': 'raw-performer-1',
                },
            ],
            'raw_due_date': {
                'api_name': 'raw-due-date-bwybf0',
                'rule': 'after task started',
                'duration': '1 00:00:00',
                'source_id': 'task-r5btf7',
            },
        }

        mocker.patch(
            'src.processes.services.tasks.task_version.'
            'TaskUpdateVersionService._create_or_update_instance',
        )
        mocker.patch(
            'src.processes.services.tasks.task_version.'
            'TaskUpdateVersionService._update_fields',
        )
        mocker.patch(
            'src.processes.services.tasks.task_version.'
            'TaskUpdateVersionService._update_conditions',
        )
        mocker.patch(
            'src.processes.services.tasks.task_version.'
            'TaskUpdateVersionService._update_checklists',
        )
        update_raw_due_date_mock = mocker.patch(
            'src.processes.services.tasks.task_version.'
            'TaskUpdateVersionService._update_raw_due_date',
        )
        set_due_date_from_template = mocker.patch(
            'src.processes.services.tasks.task.'
            'TaskService.set_due_date_from_template',
        )
        update_raw_performers_mock = mocker.patch(
            'src.processes.models.workflows.task.Task.'
            'update_raw_performers_from_task_template',
        )
        update_performers_mock = mocker.patch(
            'src.processes.models.workflows.task.Task.'
            'update_performers',
        )
        raw_performer = mocker.Mock()
        add_raw_performer_mock = mocker.patch(
            'src.processes.models.workflows.task.Task.'
            'add_raw_performer',
            return_value=raw_performer,
        )
        mocker.patch(
            'src.processes.services.tasks.task_version.'
            'TaskUpdateVersionService._update_delay',
        )

        # act
        service.update_from_version(
            data=data,
            version=1,
            workflow=workflow,
        )

        # assert
        update_raw_performers_mock.assert_called_once_with(data)
        update_performers_mock.assert_not_called()
        update_raw_due_date_mock.assert_called_once_with(
            data=data['raw_due_date'],
        )
        set_due_date_from_template.assert_not_called()
        add_raw_performer_mock.assert_not_called()

    @pytest.mark.parametrize(
        'status',
        [TaskStatus.DELAYED, TaskStatus.SKIPPED],
    )
    def test_update_from_version__inactive_task__syncs_raw_data__ok(
        self,
        mocker,
        status,
    ):

        # arrange
        user = create_test_owner()
        workflow = create_test_workflow(user=user, tasks_count=2)
        task = workflow.tasks.get(number=2)
        task.status = status
        task.save()
        service = TaskUpdateVersionService(
            user=user,
            instance=task,
            auth_type=AuthTokenType.USER,
            is_superuser=False,
        )
        data = {
            'id': 27,
            'api_name': 'task-r5btf7',
            'name': 'Task #1',
            'description': None,
            'number': 1,
            'require_completion_by_all': False,
            'raw_performers': [
                {
                    'id': 55,
                    'type': 'user',
                    'user_id': 27,
                    'api_name': 'raw-performer-1',
                },
            ],
            'raw_due_date': {
                'api_name': 'raw-due-date-bwybf0',
                'rule': 'after task started',
                'duration': '1 00:00:00',
                'source_id': 'task-r5btf7',
            },
        }

        mocker.patch(
            'src.processes.services.tasks.task_version.'
            'TaskUpdateVersionService._create_or_update_instance',
        )
        mocker.patch(
            'src.processes.services.tasks.task_version.'
            'TaskUpdateVersionService._update_fields',
        )
        mocker.patch(
            'src.processes.services.tasks.task_version.'
            'TaskUpdateVersionService._update_conditions',
        )
        mocker.patch(
            'src.processes.services.tasks.task_version.'
            'TaskUpdateVersionService._update_checklists',
        )
        update_raw_due_date_mock = mocker.patch(
            'src.processes.services.tasks.task_version.'
            'TaskUpdateVersionService._update_raw_due_date',
        )
        set_due_date_from_template = mocker.patch(
            'src.processes.services.tasks.task.'
            'TaskService.set_due_date_from_template',
        )
        update_raw_performers_mock = mocker.patch(
            'src.processes.models.workflows.task.Task.'
            'update_raw_performers_from_task_template',
        )
        update_performers_mock = mocker.patch(
            'src.processes.models.workflows.task.Task.'
            'update_performers',
        )
        mocker.patch(
            'src.processes.services.tasks.task_version.'
            'TaskUpdateVersionService._update_delay',
        )

        # act
        service.update_from_version(
            data=data,
            version=1,
            workflow=workflow,
        )

        # assert
        update_raw_performers_mock.assert_called_once_with(data)
        update_performers_mock.assert_not_called()
        update_raw_due_date_mock.assert_called_once_with(
            data=data['raw_due_date'],
        )
        set_due_date_from_template.assert_not_called()

    def test_update_from_version__completed_task__with_performer__ok(
        self,
        mocker,
    ):

        # arrange
        user = create_test_owner()
        workflow = create_test_workflow(
            user=user,
            tasks_count=2,
            active_task_number=2,
        )
        task = workflow.tasks.get(number=1)
        service = TaskUpdateVersionService(
            user=user,
            instance=task,
            auth_type=AuthTokenType.USER,
            is_superuser=False,
        )
        data = {
            'id': 27,
            'api_name': 'task-r5btf7',
            'name': 'Task #1',
            'description': None,
            'number': 1,
            'require_completion_by_all': False,
            'raw_performers': [
                {
                    'id': 55,
                    'type': 'user',
                    'user_id': 27,
                    'api_name': 'raw-performer-1',
                },
            ],
            'raw_due_date': {
                'api_name': 'raw-due-date-bwybf0',
                'rule': 'after task started',
                'duration': '1 00:00:00',
                'source_id': 'task-r5btf7',
            },
            'parents': [],
        }

        mocker.patch(
            'src.processes.services.tasks.task_version.'
            'TaskUpdateVersionService._create_or_update_instance',
        )
        mocker.patch(
            'src.processes.services.tasks.task_version.'
            'TaskUpdateVersionService._update_fields',
        )
        mocker.patch(
            'src.processes.services.tasks.task_version.'
            'TaskUpdateVersionService._update_conditions',
        )
        mocker.patch(
            'src.processes.services.tasks.task_version.'
            'TaskUpdateVersionService._update_checklists',
        )
        update_raw_due_date_mock = mocker.patch(
            'src.processes.services.tasks.task_version.'
            'TaskUpdateVersionService._update_raw_due_date',
        )
        set_due_date_from_template = mocker.patch(
            'src.processes.services.tasks.task.'
            'TaskService.set_due_date_from_template',
        )
        update_raw_performers_mock = mocker.patch(
            'src.processes.models.workflows.task.Task.'
            'update_raw_performers_from_task_template',
        )
        update_performers_mock = mocker.patch(
            'src.processes.models.workflows.task.Task.'
            'update_performers',
        )
        raw_performer = mocker.Mock()
        add_raw_performer_mock = mocker.patch(
            'src.processes.models.workflows.task.Task.'
            'add_raw_performer',
            return_value=raw_performer,
        )
        mocker.patch(
            'src.processes.services.tasks.task_version.'
            'TaskUpdateVersionService._update_delay',
        )

        # act
        service.update_from_version(
            data=data,
            version=1,
            workflow=workflow,
        )

        # assert
        update_raw_performers_mock.assert_called_once_with(data)
        update_performers_mock.assert_not_called()
        update_raw_due_date_mock.assert_called_once_with(
            data=data['raw_due_date'],
        )
        set_due_date_from_template.assert_not_called()
        add_raw_performer_mock.assert_not_called()

    def test_update_from_version__completed_task__not_performer__set_default(
        self,
        mocker,
    ):

        # arrange
        user = create_test_owner()
        workflow = create_test_workflow(
            user,
            tasks_count=2,
            active_task_number=2,
        )
        task = workflow.tasks.get(number=1)
        task.raw_performers.all().delete()
        task.taskperformer_set.all().delete()
        service = TaskUpdateVersionService(
            user=user,
            instance=task,
            auth_type=AuthTokenType.USER,
            is_superuser=False,
        )
        data = {
            'id': 27,
            'api_name': 'task-r5btf7',
            'name': 'Task #1',
            'description': None,
            'number': 1,
            'require_completion_by_all': False,
            'raw_performers': [
                {
                    'id': 55,
                    'type': 'user',
                    'user_id': 27,
                    'api_name': 'raw-performer-1',
                },
            ],
            'raw_due_date': {
                'api_name': 'raw-due-date-bwybf0',
                'rule': 'after task started',
                'duration': '1 00:00:00',
                'source_id': 'task-r5btf7',
            },
            'parents': [],
        }

        mocker.patch(
            'src.processes.services.tasks.task_version.'
            'TaskUpdateVersionService._create_or_update_instance',
        )
        mocker.patch(
            'src.processes.services.tasks.task_version.'
            'TaskUpdateVersionService._update_fields',
        )
        mocker.patch(
            'src.processes.services.tasks.task_version.'
            'TaskUpdateVersionService._update_conditions',
        )
        mocker.patch(
            'src.processes.services.tasks.task_version.'
            'TaskUpdateVersionService._update_checklists',
        )
        update_raw_due_date_mock = mocker.patch(
            'src.processes.services.tasks.task_version.'
            'TaskUpdateVersionService._update_raw_due_date',
        )
        set_due_date_from_template = mocker.patch(
            'src.processes.services.tasks.task.'
            'TaskService.set_due_date_from_template',
        )
        update_raw_performers_mock = mocker.patch(
            'src.processes.models.workflows.task.Task.'
            'update_raw_performers_from_task_template',
        )

        raw_performer = mocker.Mock()
        add_raw_performer_mock = mocker.patch(
            'src.processes.models.workflows.task.Task.'
            'add_raw_performer',
            return_value=raw_performer,
        )
        mocker.patch(
            'src.processes.services.tasks.task_version.'
            'TaskUpdateVersionService._update_delay',
        )

        # act
        service.update_from_version(
            data=data,
            version=1,
            workflow=workflow,
        )

        # assert
        update_raw_performers_mock.assert_called_once_with(data)
        update_raw_due_date_mock.assert_called_once_with(
            data=data['raw_due_date'],
        )
        set_due_date_from_template.assert_not_called()
        add_raw_performer_mock.assert_not_called()

    def test_update_delay__new_duration_and_active_delay__update(
        self,
    ):

        # arrange
        user = create_test_owner()
        workflow = create_test_workflow(user=user, tasks_count=1)
        task = workflow.tasks.get(number=1)
        delay = Delay.objects.create(
            task=task,
            start_date=timezone.now(),
            duration=timedelta(days=1),
            workflow=workflow,
        )
        service = TaskUpdateVersionService(
            user=user,
            instance=task,
            auth_type=AuthTokenType.USER,
            is_superuser=False,
        )
        new_duration_str = '14 00:00:00'
        new_duration = timedelta(days=14)

        # act
        service._update_delay(new_duration=new_duration_str)

        # assert
        delay.refresh_from_db()
        assert delay.directly_status == DirectlyStatus.NO_STATUS
        assert delay.duration == new_duration

    def test_update_delay__new_duration_and_force_delay__not_update(
        self,
    ):

        # arrange
        user = create_test_owner()
        workflow = create_test_workflow(user=user, tasks_count=1)
        task = workflow.tasks.get(number=1)
        old_duration = timedelta(days=1)
        delay = Delay.objects.create(
            task=task,
            start_date=timezone.now(),
            duration=old_duration,
            directly_status=DirectlyStatus.CREATED,
            workflow=workflow,
        )
        service = TaskUpdateVersionService(
            user=user,
            instance=task,
            auth_type=AuthTokenType.USER,
            is_superuser=False,
        )
        new_duration_str = '14 00:00:00'

        # act
        service._update_delay(new_duration=new_duration_str)

        # assert
        delay.refresh_from_db()
        assert delay.duration == old_duration

    def test_update_delay__new_duration_and_not_delay__create(
        self,
    ):

        # arrange
        user = create_test_owner()
        workflow = create_test_workflow(user=user, tasks_count=1)
        task = workflow.tasks.get(number=1)
        service = TaskUpdateVersionService(
            user=user,
            instance=task,
            auth_type=AuthTokenType.USER,
            is_superuser=False,
        )
        new_duration_str = '14 00:00:00'
        new_duration = timedelta(days=14)

        # act
        service._update_delay(new_duration=new_duration_str)

        # assert
        assert Delay.objects.filter(
            task=task,
            directly_status=DirectlyStatus.NO_STATUS,
            duration=new_duration,
            start_date=None,
            end_date=None,

        ).exists()

    def test_update_delay__not_duration_and_not_delay__not_update(
        self,
    ):
        # arrange
        user = create_test_owner()
        workflow = create_test_workflow(user=user, tasks_count=1)
        task = workflow.tasks.get(number=1)
        service = TaskUpdateVersionService(
            user=user,
            instance=task,
            auth_type=AuthTokenType.USER,
            is_superuser=False,
        )

        # act
        service._update_delay()

        # assert
        assert not Delay.objects.filter(task=task).exists()

    def test_update_delay__not_duration_and_force_delay__not_update(
        self,
        mocker,
    ):

        # arrange
        user = create_test_owner()
        workflow = create_test_workflow(user=user, tasks_count=1)
        workflow.status = WorkflowStatus.DELAYED
        workflow.save(update_fields=['status'])
        task = workflow.tasks.get(number=1)
        old_duration = timedelta(days=1)
        delay = Delay.objects.create(
            task=task,
            start_date=timezone.now(),
            duration=old_duration,
            directly_status=DirectlyStatus.CREATED,
            workflow=workflow,
        )
        service = TaskUpdateVersionService(
            user=user,
            instance=task,
            sync=False,
            auth_type=AuthTokenType.USER,
            is_superuser=False,
        )
        resume_workflow_init_mock = mocker.patch.object(
            WorkflowActionService,
            attribute='__init__',
            return_value=None,
        )
        resume_task_mock = mocker.patch(
            'src.processes.services.'
            'workflow_action.WorkflowActionService.resume_task',
        )

        # act
        service._update_delay()

        # assert
        workflow.refresh_from_db()
        delay.refresh_from_db()
        assert delay.duration == old_duration
        assert delay.end_date is None
        assert workflow.status == WorkflowStatus.DELAYED
        resume_workflow_init_mock.assert_not_called()
        resume_task_mock.assert_not_called()

    def test_update_delay__not_duration_and_active_task_delay__end_delay(
        self,
    ):

        # arrange
        user = create_test_owner()
        workflow = create_test_workflow(user=user, tasks_count=1)
        workflow.status = WorkflowStatus.DELAYED
        workflow.save(update_fields=['status'])
        task = workflow.tasks.get(number=1)
        delay = Delay.objects.create(
            task=task,
            start_date=timezone.now(),
            duration=timedelta(days=1),
            workflow=workflow,
        )
        sync = True
        service = TaskUpdateVersionService(
            user=user,
            instance=task,
            sync=sync,
            auth_type=AuthTokenType.USER,
            is_superuser=False,
        )

        # act
        service._update_delay()

        # assert
        delay.refresh_from_db()
        assert delay.end_date

    def test_update_delay__not_duration_and_future_task_delay__delete_delay(
        self,
    ):

        # arrange
        user = create_test_owner()
        workflow = create_test_workflow(user=user, tasks_count=2)
        workflow.status = WorkflowStatus.DELAYED
        workflow.save(update_fields=['status'])
        task_2 = workflow.tasks.get(number=2)
        delay = Delay.objects.create(
            task=task_2,
            start_date=timezone.now(),
            duration=timedelta(days=1),
            workflow=workflow,
        )
        service = TaskUpdateVersionService(
            user=user,
            instance=task_2,
            auth_type=AuthTokenType.USER,
            is_superuser=False,
        )

        # act
        service._update_delay()

        # assert
        assert not Delay.objects.filter(id=delay.id).exists()

    def test_update_raw_due_date__not_version_data__delete_previous(self):

        # arrange
        user = create_test_owner()
        workflow = create_test_workflow(user, tasks_count=1)
        task = workflow.tasks.get(number=1)
        raw_due_date = RawDueDate.objects.create(
            rule=DueDateRule.AFTER_WORKFLOW_STARTED,
            duration=timedelta(hours=1),
            task=task,
        )
        service = TaskUpdateVersionService(
            user=user,
            instance=task,
            auth_type=AuthTokenType.USER,
            is_superuser=False,
        )

        # act
        service._update_raw_due_date(data=None)

        # assert
        assert not RawDueDate.objects.filter(id=raw_due_date.id).exists()

    def test_update_raw_due_date__create_new__ok(self):

        # arrange
        user = create_test_owner()
        workflow = create_test_workflow(user, tasks_count=1)
        task = workflow.tasks.get(number=1)
        data = {
            'rule': DueDateRule.AFTER_TASK_STARTED,
            'api_name': 'raw-due-date-1',
            'duration': '01:00:00',
            'source_id': task.api_name,
        }
        service = TaskUpdateVersionService(
            user=user,
            instance=task,
            auth_type=AuthTokenType.USER,
            is_superuser=False,
        )

        # act
        service._update_raw_due_date(data=data)

        # assert
        assert RawDueDate.objects.get(
            task=task,
            rule=data['rule'],
            api_name=data['api_name'],
            duration=timedelta(hours=1),
            source_id=data['source_id'],
        )

    def test_update_raw_due_date__update_existent__ok(self):

        # arrange
        user = create_test_owner()
        workflow = create_test_workflow(user, tasks_count=1)
        task = workflow.tasks.get(number=1)
        raw_due_date = RawDueDate.objects.create(
            rule=DueDateRule.AFTER_WORKFLOW_STARTED,
            duration=timedelta(hours=1),
            task=task,
            api_name='raw-due-date-1',
        )
        data = {
            'rule': DueDateRule.AFTER_TASK_STARTED,
            'api_name': 'raw-due-date-2',
            'duration': '02:00:00',
            'source_id': task.api_name,
        }
        service = TaskUpdateVersionService(
            user=user,
            instance=task,
            auth_type=AuthTokenType.USER,
            is_superuser=False,
        )

        # act
        service._update_raw_due_date(data=data)

        # assert
        raw_due_date.refresh_from_db()
        assert raw_due_date.rule == data['rule']
        assert raw_due_date.api_name == data['api_name']
        assert raw_due_date.duration == timedelta(hours=2)
        assert raw_due_date.source_id == data['source_id']
        assert raw_due_date.task_id == task.id

    def test_update_performers__add_new_user_performers__ok(self, mocker):

        # arrange
        account = create_test_account()
        owner = create_test_owner(account=account)
        workflow = create_test_workflow(owner, tasks_count=1)
        task = workflow.tasks.get(number=1)
        performer = create_test_not_admin(account=account)
        created_user_ids = [performer.id]
        created_group_ids = []
        deleted_user_ids = []
        deleted_group_ids = []
        update_performers_mock = mocker.patch(
            'src.processes.models.workflows.task.Task.'
            'update_performers',
            return_value=(
                created_user_ids,
                created_group_ids,
                deleted_user_ids,
                deleted_group_ids,
            ),
        )
        add_raw_performer_mock = mocker.patch(
            'src.processes.models.workflows.task.Task.'
            'add_raw_performer',
        )
        send_new_task_notification_mock = mocker.patch(
            'src.processes.services.tasks.task_version.'
            'send_new_task_notification.delay',
        )
        send_task_deleted_notification_mock = mocker.patch(
            'src.processes.services.tasks.task_version.'
            'send_task_deleted_notification.delay',
        )
        send_new_task_websocket_mock = mocker.patch(
            'src.processes.services.tasks.task_version.'
            'send_new_task_websocket.delay',
        )
        service = TaskUpdateVersionService(
            user=owner,
            instance=task,
            auth_type=AuthTokenType.USER,
            is_superuser=False,
        )
        data_mock = mocker.Mock()
        task_data_mock = mocker.Mock()
        get_data_for_list_mock = mocker.patch(
            'src.processes.models.workflows.task.Task.'
            'get_data_for_list',
            return_value=task_data_mock,
        )

        # act
        service._update_performers(data_mock)

        # assert
        update_performers_mock.assert_called_once()
        add_raw_performer_mock.assert_not_called()
        get_data_for_list_mock.assert_called_once()
        send_new_task_notification_mock.assert_called_once_with(
            logging=account.log_api_requests,
            account_id=account.id,
            recipients=[(
                performer.id,
                performer.email,
                performer.is_new_tasks_subscriber,
            )],
            task_id=task.id,
            task_name=task.name,
            task_data=task_data_mock,
            task_description=task.description,
            workflow_name=workflow.name,
            template_name=workflow.get_template_name(),
            workflow_starter_name=owner.name,
            workflow_starter_photo=owner.photo,
            due_date_timestamp=None,
            logo_lg=account.logo_lg,
            is_returned=False,
        )
        send_task_deleted_notification_mock.assert_not_called()
        send_new_task_websocket_mock.assert_called_once_with(
            logging=account.log_api_requests,
            task_id=task.id,
            recipients=[(
                performer.id,
                performer.email,
                performer.is_new_tasks_subscriber,
            )],
            account_id=account.id,
            task_data=task_data_mock,
        )

    def test_update_performers__add_new_group_performers__ok(self, mocker):

        # arrange
        account = create_test_account()
        owner = create_test_owner(account=account)
        workflow = create_test_workflow(owner, tasks_count=1)
        task = workflow.tasks.get(number=1)
        performer = create_test_not_admin(account=account)
        group = create_test_group(account=account, users=[performer])
        created_user_ids = []
        created_group_ids = [group.id]
        deleted_user_ids = []
        deleted_group_ids = []
        update_performers_mock = mocker.patch(
            'src.processes.models.workflows.task.Task.'
            'update_performers',
            return_value=(
                created_user_ids,
                created_group_ids,
                deleted_user_ids,
                deleted_group_ids,
            ),
        )
        add_raw_performer_mock = mocker.patch(
            'src.processes.models.workflows.task.Task.'
            'add_raw_performer',
        )
        send_new_task_notification_mock = mocker.patch(
            'src.processes.services.tasks.task_version.'
            'send_new_task_notification.delay',
        )
        send_task_deleted_notification_mock = mocker.patch(
            'src.processes.services.tasks.task_version.'
            'send_task_deleted_notification.delay',
        )
        send_new_task_websocket_mock = mocker.patch(
            'src.processes.services.tasks.task_version.'
            'send_new_task_websocket.delay',
        )
        service = TaskUpdateVersionService(
            user=owner,
            instance=task,
            auth_type=AuthTokenType.USER,
            is_superuser=False,
        )
        data_mock = mocker.Mock()
        task_data_mock = mocker.Mock()
        get_data_for_list_mock = mocker.patch(
            'src.processes.models.workflows.task.Task.'
            'get_data_for_list',
            return_value=task_data_mock,
        )

        # act
        service._update_performers(data_mock)

        # assert
        update_performers_mock.assert_called_once()
        add_raw_performer_mock.assert_not_called()
        get_data_for_list_mock.assert_called_once()
        send_new_task_notification_mock.assert_called_once_with(
            logging=account.log_api_requests,
            account_id=account.id,
            recipients=[(
                performer.id,
                performer.email,
                performer.is_new_tasks_subscriber,
            )],
            task_id=task.id,
            task_name=task.name,
            task_data=task_data_mock,
            task_description=task.description,
            workflow_name=workflow.name,
            template_name=workflow.get_template_name(),
            workflow_starter_name=owner.name,
            workflow_starter_photo=owner.photo,
            due_date_timestamp=None,
            logo_lg=account.logo_lg,
            is_returned=False,
        )
        send_task_deleted_notification_mock.assert_not_called()
        send_new_task_websocket_mock.assert_called_once_with(
            logging=account.log_api_requests,
            task_id=task.id,
            recipients=[(
                performer.id,
                performer.email,
                performer.is_new_tasks_subscriber,
            )],
            account_id=account.id,
            task_data=task_data_mock,
        )

    def test_update_performers__remove_user_performers__ok(self, mocker):

        # arrange
        account = create_test_account()
        owner = create_test_owner(account=account)
        workflow = create_test_workflow(owner, tasks_count=1)
        task = workflow.tasks.get(number=1)
        performer = create_test_not_admin(account=account)
        created_user_ids = []
        created_group_ids = []
        deleted_user_ids = [performer.id]
        deleted_group_ids = []
        update_performers_mock = mocker.patch(
            'src.processes.models.workflows.task.Task.'
            'update_performers',
            return_value=(
                created_user_ids,
                created_group_ids,
                deleted_user_ids,
                deleted_group_ids,
            ),
        )
        add_raw_performer_mock = mocker.patch(
            'src.processes.models.workflows.task.Task.'
            'add_raw_performer',
        )
        send_new_task_notification_mock = mocker.patch(
            'src.processes.services.tasks.task_version.'
            'send_new_task_notification.delay',
        )
        send_task_deleted_notification_mock = mocker.patch(
            'src.processes.services.tasks.task_version.'
            'send_task_deleted_notification.delay',
        )
        service = TaskUpdateVersionService(
            user=owner,
            instance=task,
            auth_type=AuthTokenType.USER,
            is_superuser=False,
        )
        data_mock = mocker.Mock()
        task_data_mock = mocker.Mock()
        get_data_for_list_mock = mocker.patch(
            'src.processes.models.workflows.task.Task.'
            'get_data_for_list',
            return_value=task_data_mock,
        )

        # act
        service._update_performers(data_mock)

        # assert
        update_performers_mock.assert_called_once()
        add_raw_performer_mock.assert_not_called()
        get_data_for_list_mock.assert_called_once()
        send_new_task_notification_mock.assert_not_called()
        send_task_deleted_notification_mock.assert_called_once_with(
            task_id=task.id,
            recipients=[(performer.id, performer.email)],
            account_id=account.id,
            task_data=task_data_mock,
        )

    def test_update_performers__remove_group_performers__ok(self, mocker):

        # arrange
        account = create_test_account()
        owner = create_test_owner(account=account)
        workflow = create_test_workflow(owner, tasks_count=1)
        task = workflow.tasks.get(number=1)
        performer = create_test_not_admin(account=account)
        group = create_test_group(account=account, users=[performer])
        created_user_ids = []
        created_group_ids = []
        deleted_user_ids = []
        deleted_group_ids = [group.id]
        update_performers_mock = mocker.patch(
            'src.processes.models.workflows.task.Task.'
            'update_performers',
            return_value=(
                created_user_ids,
                created_group_ids,
                deleted_user_ids,
                deleted_group_ids,
            ),
        )
        add_raw_performer_mock = mocker.patch(
            'src.processes.models.workflows.task.Task.'
            'add_raw_performer',
        )
        send_new_task_notification_mock = mocker.patch(
            'src.processes.services.tasks.task_version.'
            'send_new_task_notification.delay',
        )
        send_task_deleted_notification_mock = mocker.patch(
            'src.processes.services.tasks.task_version.'
            'send_task_deleted_notification.delay',
        )
        service = TaskUpdateVersionService(
            user=owner,
            instance=task,
            auth_type=AuthTokenType.USER,
            is_superuser=False,
        )
        data_mock = mocker.Mock()
        task_data_mock = mocker.Mock()
        get_data_for_list_mock = mocker.patch(
            'src.processes.models.workflows.task.Task.'
            'get_data_for_list',
            return_value=task_data_mock,
        )

        # act
        service._update_performers(data_mock)

        # assert
        update_performers_mock.assert_called_once()
        add_raw_performer_mock.assert_not_called()
        get_data_for_list_mock.assert_called_once()
        send_new_task_notification_mock.assert_not_called()
        send_task_deleted_notification_mock.assert_called_once_with(
            task_id=task.id,
            recipients=[(performer.id, performer.email)],
            account_id=account.id,
            task_data=task_data_mock,
        )

    def test_update_performers__set_default_performer_account_owner__ok(
        self,
        mocker,
    ):

        # arrange
        account = create_test_account()
        owner = create_test_owner(account=account)
        user = create_test_admin(account=account)
        workflow = create_test_workflow(user, tasks_count=1, is_external=True)
        task = workflow.tasks.get(number=1)
        task.taskperformer_set.all().delete()
        created_user_ids = []
        created_group_ids = []
        deleted_user_ids = []
        deleted_group_ids = []
        update_performers_mock = mocker.patch(
            'src.processes.models.workflows.task.Task.'
            'update_performers',
            return_value=(
                created_user_ids,
                created_group_ids,
                deleted_user_ids,
                deleted_group_ids,
            ),
        )
        add_raw_performer_mock = mocker.patch(
            'src.processes.models.workflows.task.Task.'
            'add_raw_performer',
        )
        send_new_task_notification_mock = mocker.patch(
            'src.processes.services.tasks.task_version.'
            'send_new_task_notification.delay',
        )
        send_task_deleted_notification_mock = mocker.patch(
            'src.processes.services.tasks.task_version.'
            'send_task_deleted_notification.delay',
        )
        send_new_task_websocket_mock = mocker.patch(
            'src.processes.services.tasks.task_version.'
            'send_new_task_websocket.delay',
        )
        service = TaskUpdateVersionService(
            user=owner,
            instance=task,
            auth_type=AuthTokenType.USER,
            is_superuser=False,
        )
        data_mock = mocker.Mock()
        task_data_mock = mocker.Mock()
        get_data_for_list_mock = mocker.patch(
            'src.processes.models.workflows.task.Task.'
            'get_data_for_list',
            return_value=task_data_mock,
        )

        # act
        service._update_performers(data_mock)

        # assert
        update_performers_mock.assert_called_once()
        add_raw_performer_mock.assert_called_once_with(owner)
        task.refresh_from_db()
        assert TaskPerformer.objects.filter(task=task).count() == 1
        assert TaskPerformer.objects.get(task=task, user=owner)
        get_data_for_list_mock.assert_called_once()
        send_new_task_notification_mock.assert_called_once_with(
            logging=account.log_api_requests,
            account_id=account.id,
            recipients=[(
                owner.id,
                owner.email,
                owner.is_new_tasks_subscriber,
            )],
            task_id=task.id,
            task_name=task.name,
            task_data=task_data_mock,
            task_description=task.description,
            workflow_name=workflow.name,
            template_name=workflow.get_template_name(),
            workflow_starter_name=None,
            workflow_starter_photo=None,
            due_date_timestamp=None,
            logo_lg=account.logo_lg,
            is_returned=False,
        )
        send_task_deleted_notification_mock.assert_not_called()
        send_new_task_websocket_mock.assert_called_once_with(
            logging=account.log_api_requests,
            task_id=task.id,
            recipients=[(
                owner.id,
                owner.email,
                owner.is_new_tasks_subscriber,
            )],
            account_id=account.id,
            task_data=task_data_mock,
        )

    def test_update_performers__set_default_performer__workflow_starter__ok(
        self,
        mocker,
    ):

        # arrange
        account = create_test_account()
        create_test_owner(account=account)
        workflow_starter = create_test_not_admin(account=account)
        user = create_test_admin(account=account)
        workflow = create_test_workflow(workflow_starter, tasks_count=1)
        task = workflow.tasks.get(number=1)
        task.taskperformer_set.all().delete()
        created_user_ids = []
        created_group_ids = []
        deleted_user_ids = []
        deleted_group_ids = []
        update_performers_mock = mocker.patch(
            'src.processes.models.workflows.task.Task.'
            'update_performers',
            return_value=(
                created_user_ids,
                created_group_ids,
                deleted_user_ids,
                deleted_group_ids,
            ),
        )
        add_raw_performer_mock = mocker.patch(
            'src.processes.models.workflows.task.Task.'
            'add_raw_performer',
        )
        send_new_task_notification_mock = mocker.patch(
            'src.processes.services.tasks.task_version.'
            'send_new_task_notification.delay',
        )
        send_task_deleted_notification_mock = mocker.patch(
            'src.processes.services.tasks.task_version.'
            'send_task_deleted_notification.delay',
        )
        send_new_task_websocket_mock = mocker.patch(
            'src.processes.services.tasks.task_version.'
            'send_new_task_websocket.delay',
        )
        service = TaskUpdateVersionService(
            user=user,
            instance=task,
            auth_type=AuthTokenType.USER,
            is_superuser=False,
        )
        data_mock = mocker.Mock()
        task_data_mock = mocker.Mock()
        get_data_for_list_mock = mocker.patch(
            'src.processes.models.workflows.task.Task.'
            'get_data_for_list',
            return_value=task_data_mock,
        )

        # act
        service._update_performers(data_mock)

        # assert
        update_performers_mock.assert_called_once()
        add_raw_performer_mock.assert_called_once_with(workflow_starter)
        task.refresh_from_db()
        assert TaskPerformer.objects.filter(task=task).count() == 1
        assert TaskPerformer.objects.get(task=task, user=workflow_starter)
        get_data_for_list_mock.assert_called_once()
        send_new_task_notification_mock.assert_called_once_with(
            logging=account.log_api_requests,
            account_id=account.id,
            recipients=[(
                workflow_starter.id,
                workflow_starter.email,
                workflow_starter.is_new_tasks_subscriber,
            )],
            task_id=task.id,
            task_name=task.name,
            task_data=task_data_mock,
            task_description=task.description,
            workflow_name=workflow.name,
            template_name=workflow.get_template_name(),
            workflow_starter_name=workflow_starter.name,
            workflow_starter_photo=workflow_starter.photo,
            due_date_timestamp=None,
            logo_lg=account.logo_lg,
            is_returned=False,
        )
        send_task_deleted_notification_mock.assert_not_called()
        send_new_task_websocket_mock.assert_called_once_with(
            logging=account.log_api_requests,
            task_id=task.id,
            recipients=[(
                workflow_starter.id,
                workflow_starter.email,
                workflow_starter.is_new_tasks_subscriber,
            )],
            account_id=account.id,
            task_data=task_data_mock,
        )

    def test_update_performers__new_user_already_performer__not_sent(
        self,
        mocker,
    ):

        # arrange
        account = create_test_account()
        owner = create_test_owner(account=account)
        workflow = create_test_workflow(owner, tasks_count=1)
        performer = create_test_not_admin(account=account)
        task = workflow.tasks.get(number=1)
        task.taskperformer_set.all().delete()
        task.performers.add(performer)
        group = create_test_group(account=account, users=[performer])
        created_user_ids = []
        created_group_ids = [group.id]
        deleted_user_ids = []
        deleted_group_ids = []
        update_performers_mock = mocker.patch(
            'src.processes.models.workflows.task.Task.'
            'update_performers',
            return_value=(
                created_user_ids,
                created_group_ids,
                deleted_user_ids,
                deleted_group_ids,
            ),
        )
        add_raw_performer_mock = mocker.patch(
            'src.processes.models.workflows.task.Task.'
            'add_raw_performer',
        )
        send_new_task_notification_mock = mocker.patch(
            'src.processes.services.tasks.task_version.'
            'send_new_task_notification.delay',
        )
        send_task_deleted_notification_mock = mocker.patch(
            'src.processes.services.tasks.task_version.'
            'send_task_deleted_notification.delay',
        )
        service = TaskUpdateVersionService(
            user=owner,
            instance=task,
            auth_type=AuthTokenType.USER,
            is_superuser=False,
        )
        data_mock = mocker.Mock()
        task_data_mock = mocker.Mock()
        get_data_for_list_mock = mocker.patch(
            'src.processes.models.workflows.task.Task.'
            'get_data_for_list',
            return_value=task_data_mock,
        )

        # act
        service._update_performers(data_mock)

        # assert
        update_performers_mock.assert_called_once()
        add_raw_performer_mock.assert_not_called()
        get_data_for_list_mock.assert_not_called()
        send_new_task_notification_mock.assert_not_called()
        send_task_deleted_notification_mock.assert_not_called()

    def test_update_performers__new_group_user_already_performer__not_sent(
        self,
        mocker,
    ):

        # arrange
        account = create_test_account()
        owner = create_test_owner(account=account)
        workflow = create_test_workflow(owner, tasks_count=1)
        performer = create_test_not_admin(account=account)
        task = workflow.tasks.get(number=1)
        task.taskperformer_set.all().delete()
        group = create_test_group(account=account, users=[performer])
        TaskPerformer.objects.create(
            task_id=task.id,
            type=PerformerType.GROUP,
            group_id=group.id,
        )
        task.performers.add(performer)
        created_user_ids = [performer.id]
        created_group_ids = []
        deleted_user_ids = []
        deleted_group_ids = []
        update_performers_mock = mocker.patch(
            'src.processes.models.workflows.task.Task.'
            'update_performers',
            return_value=(
                created_user_ids,
                created_group_ids,
                deleted_user_ids,
                deleted_group_ids,
            ),
        )
        add_raw_performer_mock = mocker.patch(
            'src.processes.models.workflows.task.Task.'
            'add_raw_performer',
        )
        send_new_task_notification_mock = mocker.patch(
            'src.processes.services.tasks.task_version.'
            'send_new_task_notification.delay',
        )
        send_task_deleted_notification_mock = mocker.patch(
            'src.processes.services.tasks.task_version.'
            'send_task_deleted_notification.delay',
        )
        service = TaskUpdateVersionService(
            user=owner,
            instance=task,
            auth_type=AuthTokenType.USER,
            is_superuser=False,
        )
        data_mock = mocker.Mock()
        task_data_mock = mocker.Mock()
        get_data_for_list_mock = mocker.patch(
            'src.processes.models.workflows.task.Task.'
            'get_data_for_list',
            return_value=task_data_mock,
        )

        # act
        service._update_performers(data_mock)

        # assert
        update_performers_mock.assert_called_once()
        add_raw_performer_mock.assert_not_called()
        get_data_for_list_mock.assert_not_called()
        send_new_task_notification_mock.assert_not_called()
        send_task_deleted_notification_mock.assert_not_called()

    def test_update_performers__removed_user_already_performer__not_sent(
        self,
        mocker,
    ):

        # arrange
        account = create_test_account()
        owner = create_test_owner(account=account)
        workflow = create_test_workflow(owner, tasks_count=1)
        performer = create_test_not_admin(account=account)
        task = workflow.tasks.get(number=1)
        task.taskperformer_set.all().delete()
        group = create_test_group(account=account, users=[performer])
        TaskPerformer.objects.create(
            task_id=task.id,
            type=PerformerType.GROUP,
            group_id=group.id,
        )
        created_user_ids = []
        created_group_ids = []
        deleted_user_ids = [performer.id]
        deleted_group_ids = []
        update_performers_mock = mocker.patch(
            'src.processes.models.workflows.task.Task.'
            'update_performers',
            return_value=(
                created_user_ids,
                created_group_ids,
                deleted_user_ids,
                deleted_group_ids,
            ),
        )
        add_raw_performer_mock = mocker.patch(
            'src.processes.models.workflows.task.Task.'
            'add_raw_performer',
        )
        send_new_task_notification_mock = mocker.patch(
            'src.processes.services.tasks.task_version.'
            'send_new_task_notification.delay',
        )
        send_task_deleted_notification_mock = mocker.patch(
            'src.processes.services.tasks.task_version.'
            'send_task_deleted_notification.delay',
        )
        service = TaskUpdateVersionService(
            user=owner,
            instance=task,
            auth_type=AuthTokenType.USER,
            is_superuser=False,
        )
        data_mock = mocker.Mock()
        task_data_mock = mocker.Mock()
        get_data_for_list_mock = mocker.patch(
            'src.processes.models.workflows.task.Task.'
            'get_data_for_list',
            return_value=task_data_mock,
        )

        # act
        service._update_performers(data_mock)

        # assert
        update_performers_mock.assert_called_once()
        add_raw_performer_mock.assert_not_called()
        get_data_for_list_mock.assert_not_called()
        send_new_task_notification_mock.assert_not_called()
        send_task_deleted_notification_mock.assert_not_called()

    def test_update_performers__removed_group_user_already_performer__not_sent(
        self,
        mocker,
    ):

        # arrange
        account = create_test_account()
        owner = create_test_owner(account=account)
        workflow = create_test_workflow(owner, tasks_count=1)
        performer = create_test_not_admin(account=account)
        task = workflow.tasks.get(number=1)
        task.taskperformer_set.all().delete()
        task.performers.add(performer)
        group = create_test_group(account=account, users=[performer])
        created_user_ids = []
        created_group_ids = []
        deleted_user_ids = []
        deleted_group_ids = [group.id]
        update_performers_mock = mocker.patch(
            'src.processes.models.workflows.task.Task.'
            'update_performers',
            return_value=(
                created_user_ids,
                created_group_ids,
                deleted_user_ids,
                deleted_group_ids,
            ),
        )
        add_raw_performer_mock = mocker.patch(
            'src.processes.models.workflows.task.Task.'
            'add_raw_performer',
        )
        send_new_task_notification_mock = mocker.patch(
            'src.processes.services.tasks.task_version.'
            'send_new_task_notification.delay',
        )
        send_task_deleted_notification_mock = mocker.patch(
            'src.processes.services.tasks.task_version.'
            'send_task_deleted_notification.delay',
        )
        service = TaskUpdateVersionService(
            user=owner,
            instance=task,
            auth_type=AuthTokenType.USER,
            is_superuser=False,
        )
        data_mock = mocker.Mock()
        task_data_mock = mocker.Mock()
        get_data_for_list_mock = mocker.patch(
            'src.processes.models.workflows.task.Task.'
            'get_data_for_list',
            return_value=task_data_mock,
        )

        # act
        service._update_performers(data_mock)

        # assert
        update_performers_mock.assert_called_once()
        add_raw_performer_mock.assert_not_called()
        get_data_for_list_mock.assert_not_called()
        send_new_task_notification_mock.assert_not_called()
        send_task_deleted_notification_mock.assert_not_called()


def test__update_field__fieldset_none__ok():

    """
    Call with default `fieldset=None`
    """

    # arrange
    user = create_test_owner()
    workflow = create_test_workflow(user=user, tasks_count=1)
    task = workflow.tasks.get(number=1)
    service = TaskUpdateVersionService(
        user=user,
        instance=task,
        auth_type=AuthTokenType.USER,
        is_superuser=False,
    )
    field_data = {
        'api_name': 'field-1',
        'name': 'Test Field',
        'description': 'Test description',
        'type': FieldType.STRING,
        'is_required': False,
        'is_hidden': False,
        'order': 1,
        'dataset_id': None,
    }

    # act
    field, created = service._update_field(field_data=field_data)

    # assert
    assert created is True
    assert field.api_name == 'field-1'
    assert field.name == 'Test Field'
    assert field.description == 'Test description'
    assert field.type == FieldType.STRING
    assert field.is_required is False
    assert field.is_hidden is False
    assert field.order == 1
    assert field.fieldset is None
    assert field.task == task
    assert field.workflow == workflow
    assert field.account == user.account


def test__update_field__fieldset_provided__ok():

    """
    Call with an explicit `fieldset` instance
    """

    # arrange
    user = create_test_owner()
    workflow = create_test_workflow(user=user, tasks_count=1)
    task = workflow.tasks.get(number=1)
    fieldset = create_test_fieldset(
        workflow=workflow,
        task=task,
    )
    service = TaskUpdateVersionService(
        user=user,
        instance=task,
        auth_type=AuthTokenType.USER,
        is_superuser=False,
    )
    field_data = {
        'api_name': 'field-1',
        'name': 'Test Field',
        'description': 'Test description',
        'type': FieldType.STRING,
        'is_required': False,
        'is_hidden': False,
        'order': 1,
        'dataset_id': None,
    }

    # act
    field, created = service._update_field(
        field_data=field_data,
        fieldset=fieldset,
    )

    # assert
    assert created is True
    assert field.api_name == 'field-1'
    assert field.fieldset == fieldset
    assert field.task_id is None
    assert field.workflow == workflow
    assert field.account == user.account


def test__update_field__fieldset_existing_runtime_field__preserves_values():

    """
    Runtime fieldset fields have task=None. Lookup by fieldset+api_name
    updates metadata, sets task, and preserves field values.
    """

    # arrange
    user = create_test_owner()
    workflow = create_test_workflow(user=user, tasks_count=1)
    task = workflow.tasks.get(number=1)
    fieldset = create_test_fieldset(
        workflow=workflow,
        task=task,
        api_name='fs-1',
    )
    fieldset.fields.all().delete()
    existing_value = 'Preserved value'
    existing_markdown = 'Preserved markdown'
    existing_clear = 'Preserved clear'
    existing_field = TaskField.objects.create(
        account=user.account,
        workflow=workflow,
        fieldset=fieldset,
        task=None,
        name='Old name',
        type=FieldType.STRING,
        order=1,
        api_name='fs-1-field-1',
        value=existing_value,
        markdown_value=existing_markdown,
        clear_value=existing_clear,
    )
    service = TaskUpdateVersionService(
        user=user,
        instance=task,
        auth_type=AuthTokenType.USER,
        is_superuser=False,
    )
    field_data = {
        'api_name': 'fs-1-field-1',
        'name': 'Updated name',
        'description': 'Updated description',
        'type': FieldType.STRING,
        'is_required': True,
        'is_hidden': False,
        'order': 2,
        'dataset_id': None,
    }

    # act
    field, created = service._update_field(
        field_data=field_data,
        fieldset=fieldset,
    )

    # assert
    assert created is False
    assert field.id == existing_field.id
    assert field.fieldset == fieldset
    assert field.task_id is None
    assert field.name == 'Updated name'
    assert field.description == 'Updated description'
    assert field.is_required is True
    assert field.order == 2
    assert field.value == existing_value
    assert field.markdown_value == existing_markdown
    assert field.clear_value == existing_clear
    assert TaskField.objects.filter(
        fieldset=fieldset,
        api_name='fs-1-field-1',
    ).count() == 1


def test__update_field_selections__no_selections_key__skip():

    """
    `field_data` has no `selections` key — `if` block is skipped
    """

    # arrange
    user = create_test_owner()
    workflow = create_test_workflow(user=user, tasks_count=1)
    task = workflow.tasks.get(number=1)
    task_field = TaskField.objects.create(
        task=task,
        workflow=workflow,
        account=user.account,
        type=FieldType.DROPDOWN,
        name='Test Field',
        api_name='field-1',
        order=0,
    )
    service = TaskUpdateVersionService(
        user=user,
        instance=task,
        auth_type=AuthTokenType.USER,
        is_superuser=False,
    )
    field_data = {}

    # act
    service._update_field_selections(field=task_field, field_data=field_data)

    # assert
    assert FieldSelection.objects.filter(field=task_field).count() == 0


def test__update_field_selections__selections_empty__skip():

    """
    `field_data['selections']` is an empty list — `if` block is skipped
    """

    # arrange
    user = create_test_owner()
    workflow = create_test_workflow(user=user, tasks_count=1)
    task = workflow.tasks.get(number=1)
    task_field = TaskField.objects.create(
        task=task,
        workflow=workflow,
        account=user.account,
        type=FieldType.DROPDOWN,
        name='Test Field',
        api_name='field-1',
        order=0,
    )
    service = TaskUpdateVersionService(
        user=user,
        instance=task,
        auth_type=AuthTokenType.USER,
        is_superuser=False,
    )
    field_data = {'selections': []}

    # act
    service._update_field_selections(field=task_field, field_data=field_data)

    # assert
    assert FieldSelection.objects.filter(field=task_field).count() == 0


def test__update_field_selections__selections_exist__ok():

    """
    `field_data['selections']` has items — `if` block executes
    """

    # arrange
    user = create_test_owner()
    workflow = create_test_workflow(user=user, tasks_count=1)
    task = workflow.tasks.get(number=1)
    task_field = TaskField.objects.create(
        task=task,
        workflow=workflow,
        account=user.account,
        type=FieldType.DROPDOWN,
        name='Test Field',
        api_name='field-1',
        order=0,
    )
    old_selection = FieldSelection.objects.create(
        field=task_field,
        api_name='old-selection-1',
        value='Old Value',
    )
    service = TaskUpdateVersionService(
        user=user,
        instance=task,
        auth_type=AuthTokenType.USER,
        is_superuser=False,
    )
    field_data = {
        'selections': [
            {
                'api_name': 'selection-1',
                'value': 'New Value',
            },
        ],
    }

    # act
    service._update_field_selections(field=task_field, field_data=field_data)

    # assert
    assert not FieldSelection.objects.filter(id=old_selection.id).exists()
    assert FieldSelection.objects.filter(
        field=task_field,
        api_name='selection-1',
        value='New Value',
    ).exists()


def test__update_fields__preserves_fieldset_fields(mocker):

    """
    Deletes stale top-level fields only; fieldset fields are preserved
    for `_update_fieldsets` to handle.
    """

    # arrange
    user = create_test_owner()
    workflow = create_test_workflow(user=user, tasks_count=1)
    task = workflow.tasks.get(number=1)
    fieldset = create_test_fieldset(
        workflow=workflow,
        task=task,
    )
    field = TaskField.objects.create(
        task=task,
        workflow=workflow,
        account=user.account,
        api_name='field-1',
        name='Field 1',
        type=FieldType.STRING,
        order=1,
    )
    stale_field = TaskField.objects.create(
        task=task,
        workflow=workflow,
        account=user.account,
        api_name='field-stale',
        name='Stale',
        type=FieldType.STRING,
        order=2,
    )
    fieldset_field = TaskField.objects.create(
        task=task,
        workflow=workflow,
        account=user.account,
        api_name='fieldset-field-1',
        name='Fieldset Field',
        type=FieldType.STRING,
        order=1,
        fieldset=fieldset,
    )
    service = TaskUpdateVersionService(
        user=user,
        instance=task,
        auth_type=AuthTokenType.USER,
        is_superuser=False,
    )
    field_data = {
        'api_name': 'field-1',
        'name': 'Field 1',
        'description': '',
        'type': FieldType.STRING,
        'is_required': False,
        'is_hidden': False,
        'order': 1,
        'dataset_id': None,
    }
    update_field_mock = mocker.patch(
        'src.processes.services.tasks.task_version.'
        'TaskUpdateVersionService._update_field',
        return_value=(field, True),
    )
    update_field_selections_mock = mocker.patch(
        'src.processes.services.tasks.task_version.'
        'TaskUpdateVersionService._update_field_selections',
    )

    # act
    service._update_fields(data=[field_data], version=0)

    # assert
    update_field_mock.assert_called_once_with(field_data, fieldset=None)
    update_field_selections_mock.assert_called_once_with(field, field_data)
    assert TaskField.objects.filter(id=field.id).exists()
    assert not TaskField.objects.filter(id=stale_field.id).exists()
    assert TaskField.objects.filter(id=fieldset_field.id).exists()


def test__update_fields__rulesets_provided__created():

    """ Top-level task fields must get FieldRuleSet on version update,
        same as fields inside a fieldset. """

    # arrange
    user = create_test_owner()
    workflow = create_test_workflow(user=user, tasks_count=1)
    task = workflow.tasks.get(number=1)
    field = TaskField.objects.create(
        task=task,
        workflow=workflow,
        account=user.account,
        api_name='comment',
        name='Comment',
        type=FieldType.STRING,
        order=1,
    )
    service = TaskUpdateVersionService(
        user=user,
        instance=task,
        auth_type=AuthTokenType.USER,
        is_superuser=False,
    )
    field_data = {
        'api_name': 'comment',
        'name': 'Comment',
        'description': '',
        'type': FieldType.STRING,
        'is_required': False,
        'is_hidden': False,
        'order': 1,
        'dataset_id': None,
        'rulesets': [
            {
                'api_name': 'show-comment',
                'name': 'Show when status is yes',
                'type': FieldRuleType.SHOW,
                'message': None,
                'order': 0,
                'groups_or': [
                    {
                        'api_name': 'group-or-1',
                        'groups_and': [
                            {
                                'api_name': 'group-and-1',
                                'field': 'status',
                                'operator': FieldRuleOperator.EQUAL,
                                'value': 'yes',
                            },
                        ],
                    },
                ],
            },
        ],
    }

    # act
    service._update_fields(data=[field_data], version=2)

    # assert
    ruleset = FieldRuleSet.objects.get(field=field, api_name='show-comment')
    assert ruleset.type == FieldRuleType.SHOW
    assert ruleset.name == 'Show when status is yes'
    group_and = ruleset.groups_or.get().groups_and.get()
    assert group_and.field == 'status'
    assert group_and.value == 'yes'


def test__update_field__fieldset_polluted_task_fk__cleared():

    """ A previous version update wrote task= on a fieldset field.
        The next bump must clear it so the field stays out of output[]. """

    # arrange
    user = create_test_owner()
    workflow = create_test_workflow(user=user, tasks_count=1)
    task = workflow.tasks.get(number=1)
    fieldset = create_test_fieldset(
        workflow=workflow,
        task=task,
        api_name='fs-1',
    )
    fieldset.fields.all().delete()
    existing_field = TaskField.objects.create(
        account=user.account,
        workflow=workflow,
        fieldset=fieldset,
        task=task,
        name='Note',
        type=FieldType.STRING,
        order=1,
        api_name='note',
        value='keep me',
    )
    service = TaskUpdateVersionService(
        user=user,
        instance=task,
        auth_type=AuthTokenType.USER,
        is_superuser=False,
    )
    field_data = {
        'api_name': 'note',
        'name': 'Note',
        'description': '',
        'type': FieldType.STRING,
        'is_required': False,
        'is_hidden': False,
        'order': 1,
        'dataset_id': None,
    }

    # act
    field, created = service._update_field(
        field_data=field_data,
        fieldset=fieldset,
    )

    # assert
    assert created is False
    assert field.id == existing_field.id
    assert field.task_id is None
    assert field.value == 'keep me'


def test__update_fieldset_rulesets__data_none__clear():

    """ None clears the fieldset rulesets, same as an empty list """

    # arrange
    user = create_test_owner()
    workflow = create_test_workflow(user=user, tasks_count=1)
    task = workflow.tasks.get(number=1)
    fieldset = create_test_fieldset(
        workflow=workflow,
        task=task,
        rule_operator=FieldSetRuleOperator.SUM_EQUAL,
        rule_value='100',
    )
    existing_ruleset = fieldset.rulesets.first()
    service = TaskUpdateVersionService(
        user=user,
        instance=task,
        auth_type=AuthTokenType.USER,
        is_superuser=False,
    )

    # act
    service._update_fieldset_rulesets(
        fieldset=fieldset,
        version=1,
        rulesets_data=None,
    )

    # assert
    assert not FieldSetRuleSet.objects.filter(
        id=existing_ruleset.id,
    ).exists()


def test__update_fieldset_rulesets__data_empty__clear():

    """
    An empty list means "the fieldset has no rulesets" — clear them
    """

    # arrange
    user = create_test_owner()
    workflow = create_test_workflow(user=user, tasks_count=1)
    task = workflow.tasks.get(number=1)
    fieldset = create_test_fieldset(
        workflow=workflow,
        task=task,
        rule_operator=FieldSetRuleOperator.SUM_EQUAL,
        rule_value='100',
    )
    existing_ruleset = fieldset.rulesets.first()
    service = TaskUpdateVersionService(
        user=user,
        instance=task,
        auth_type=AuthTokenType.USER,
        is_superuser=False,
    )

    # act
    service._update_fieldset_rulesets(
        fieldset=fieldset,
        version=1,
        rulesets_data=[],
    )

    # assert
    assert not FieldSetRuleSet.objects.filter(id=existing_ruleset.id).exists()


def test__update_fieldset_rulesets__data_provided__ok():

    """
    Rulesets from the snapshot are upserted, the rest are removed
    """

    # arrange
    user = create_test_owner()
    workflow = create_test_workflow(user=user, tasks_count=1)
    task = workflow.tasks.get(number=1)
    fieldset = create_test_fieldset(
        workflow=workflow,
        task=task,
        rule_operator=FieldSetRuleOperator.SUM_EQUAL,
        rule_value='50',
    )
    old_ruleset = fieldset.rulesets.first()
    service = TaskUpdateVersionService(
        user=user,
        instance=task,
        auth_type=AuthTokenType.USER,
        is_superuser=False,
    )
    rulesets_data = [
        {
            'api_name': 'ruleset-1',
            'message': 'Sum must be 100',
            'order': 0,
            'fields': [],
            'groups_or': [
                {
                    'api_name': 'group-or-1',
                    'groups_and': [
                        {
                            'api_name': 'group-and-1',
                            'operator': FieldSetRuleOperator.SUM_EQUAL,
                            'value': '100',
                        },
                    ],
                },
            ],
        },
    ]

    # act
    service._update_fieldset_rulesets(
        fieldset=fieldset,
        version=1,
        rulesets_data=rulesets_data,
    )

    # assert
    assert not FieldSetRuleSet.objects.filter(id=old_ruleset.id).exists()
    ruleset = FieldSetRuleSet.objects.get(
        fieldset=fieldset,
        api_name='ruleset-1',
    )
    assert ruleset.message == 'Sum must be 100'
    group_or = ruleset.groups_or.get(api_name='group-or-1')
    group_and = group_or.groups_and.get(api_name='group-and-1')
    assert group_and.operator == FieldSetRuleOperator.SUM_EQUAL
    assert group_and.value == '100'


def test__update_fieldset_fields__fields_data_none__skip(mocker):

    """
    `fields_data=None` — treated as empty list, loop does not execute
    """

    # arrange
    user = create_test_owner()
    workflow = create_test_workflow(user=user, tasks_count=1)
    task = workflow.tasks.get(number=1)
    fieldset = create_test_fieldset(
        workflow=workflow,
        task=task,
    )
    old_field = TaskField.objects.create(
        workflow=workflow,
        account=user.account,
        type=FieldType.STRING,
        name='Old Field',
        api_name='old-field-1',
        fieldset=fieldset,
        order=0,
    )
    service = TaskUpdateVersionService(
        user=user,
        instance=task,
        auth_type=AuthTokenType.USER,
        is_superuser=False,
    )
    _update_field_mock = mocker.patch(
        'src.processes.services.tasks.task_version.'
        'TaskUpdateVersionService._update_field',
    )
    _update_field_selections_mock = mocker.patch(
        'src.processes.services.tasks.task_version.'
        'TaskUpdateVersionService._update_field_selections',
    )
    _update_field_rulesets_mock = mocker.patch(
        'src.processes.services.tasks.task_version.'
        'TaskUpdateVersionService._update_field_rulesets',
    )

    # act
    service._update_fieldset_fields(
        fieldset=fieldset,
        fields_data=None,
        version=1,
    )

    # assert
    assert not TaskField.objects.filter(id=old_field.id).exists()
    _update_field_mock.assert_not_called()
    _update_field_selections_mock.assert_not_called()
    _update_field_rulesets_mock.assert_not_called()


def test__update_fieldset_fields__fields_data_empty__skip(mocker):

    """
    `fields_data` is an empty list — loop does not execute
    """

    # arrange
    user = create_test_owner()
    workflow = create_test_workflow(user=user, tasks_count=1)
    task = workflow.tasks.get(number=1)
    fieldset = create_test_fieldset(
        workflow=workflow,
        task=task,
    )
    old_field = TaskField.objects.create(
        workflow=workflow,
        account=user.account,
        type=FieldType.STRING,
        name='Old Field',
        api_name='old-field-1',
        fieldset=fieldset,
        order=0,
    )
    service = TaskUpdateVersionService(
        user=user,
        instance=task,
        auth_type=AuthTokenType.USER,
        is_superuser=False,
    )
    _update_field_mock = mocker.patch(
        'src.processes.services.tasks.task_version.'
        'TaskUpdateVersionService._update_field',
    )
    _update_field_selections_mock = mocker.patch(
        'src.processes.services.tasks.task_version.'
        'TaskUpdateVersionService._update_field_selections',
    )
    _update_field_rulesets_mock = mocker.patch(
        'src.processes.services.tasks.task_version.'
        'TaskUpdateVersionService._update_field_rulesets',
    )

    # act
    service._update_fieldset_fields(
        fieldset=fieldset,
        fields_data=[],
        version=1,
    )

    # assert
    assert not TaskField.objects.filter(id=old_field.id).exists()
    _update_field_mock.assert_not_called()
    _update_field_selections_mock.assert_not_called()
    _update_field_rulesets_mock.assert_not_called()


def test__update_fieldset_fields__fields_data_provided__ok(mocker):

    """
    `fields_data` has items — loop executes for each field
    """

    # arrange
    user = create_test_owner()
    workflow = create_test_workflow(user=user, tasks_count=1)
    task = workflow.tasks.get(number=1)
    fieldset = create_test_fieldset(
        workflow=workflow,
        task=task,
    )
    old_field = TaskField.objects.create(
        workflow=workflow,
        account=user.account,
        type=FieldType.STRING,
        name='Old Field',
        api_name='old-field-1',
        fieldset=fieldset,
        order=0,
    )
    new_field = TaskField.objects.create(
        task=task,
        workflow=workflow,
        account=user.account,
        type=FieldType.STRING,
        name='New Field',
        api_name='new-field-1',
        fieldset=fieldset,
        order=1,
    )
    service = TaskUpdateVersionService(
        user=user,
        instance=task,
        auth_type=AuthTokenType.USER,
        is_superuser=False,
    )
    fields_data = [
        {
            'api_name': 'new-field-1',
            'name': 'New Field',
            'description': '',
            'type': FieldType.STRING,
            'is_required': False,
            'is_hidden': False,
            'order': 1,
            'dataset_id': None,
        },
    ]
    _update_field_mock = mocker.patch(
        'src.processes.services.tasks.task_version.'
        'TaskUpdateVersionService._update_field',
        return_value=(new_field, False),
    )
    _update_field_selections_mock = mocker.patch(
        'src.processes.services.tasks.task_version.'
        'TaskUpdateVersionService._update_field_selections',
    )
    _update_field_rulesets_mock = mocker.patch(
        'src.processes.services.tasks.task_version.'
        'TaskUpdateVersionService._update_field_rulesets',
    )

    # act
    service._update_fieldset_fields(
        fieldset=fieldset,
        fields_data=fields_data,
        version=1,
    )

    # assert
    assert not TaskField.objects.filter(id=old_field.id).exists()
    assert TaskField.objects.filter(id=new_field.id).exists()
    _update_field_mock.assert_called_once_with(
        fields_data[0],
        fieldset=fieldset,
    )
    _update_field_selections_mock.assert_called_once_with(
        new_field,
        fields_data[0],
    )
    _update_field_rulesets_mock.assert_called_once_with(
        field=new_field,
        rulesets_data=fields_data[0].get('rulesets'),
        version=1,
    )


def test__update_fieldsets__data_none__ok(mocker):

    """
    `data=None` — loop does not execute, all task fieldsets are deleted
    """

    # arrange
    user = create_test_owner()
    workflow = create_test_workflow(user=user, tasks_count=1)
    task = workflow.tasks.get(number=1)
    old_fieldset = create_test_fieldset(
        workflow=workflow,
        task=task,
    )
    service = TaskUpdateVersionService(
        user=user,
        instance=task,
        auth_type=AuthTokenType.USER,
        is_superuser=False,
    )
    _update_fieldset_rulesets_mock = mocker.patch(
        'src.processes.services.tasks.task_version.'
        'TaskUpdateVersionService._update_fieldset_rulesets',
    )
    _update_fieldset_fields_mock = mocker.patch(
        'src.processes.services.tasks.task_version.'
        'TaskUpdateVersionService._update_fieldset_fields',
    )

    # act
    service._update_fieldsets(data=None, version=1)

    # assert
    assert not FieldSet.objects.filter(id=old_fieldset.id).exists()
    _update_fieldset_rulesets_mock.assert_not_called()
    _update_fieldset_fields_mock.assert_not_called()


def test__update_fieldsets__data_empty__ok(mocker):

    """
    `data` is an empty list — loop does not execute,
    all task fieldsets are deleted
    """

    # arrange
    user = create_test_owner()
    workflow = create_test_workflow(user=user, tasks_count=1)
    task = workflow.tasks.get(number=1)
    old_fieldset = create_test_fieldset(
        workflow=workflow,
        task=task,
    )
    service = TaskUpdateVersionService(
        user=user,
        instance=task,
        auth_type=AuthTokenType.USER,
        is_superuser=False,
    )
    _update_fieldset_rulesets_mock = mocker.patch(
        'src.processes.services.tasks.task_version.'
        'TaskUpdateVersionService._update_fieldset_rulesets',
    )
    _update_fieldset_fields_mock = mocker.patch(
        'src.processes.services.tasks.task_version.'
        'TaskUpdateVersionService._update_fieldset_fields',
    )

    # act
    service._update_fieldsets(data=[], version=1)

    # assert
    assert not FieldSet.objects.filter(id=old_fieldset.id).exists()
    _update_fieldset_rulesets_mock.assert_not_called()
    _update_fieldset_fields_mock.assert_not_called()


def test__update_fieldsets__data_provided__ok(mocker):

    """
    `data` has items — loop executes for each fieldset
    """

    # arrange
    user = create_test_owner()
    workflow = create_test_workflow(user=user, tasks_count=2)
    task_1 = workflow.tasks.get(number=1)
    old_fieldset = create_test_fieldset(
        workflow=workflow,
        task=task_1,
    )
    service = TaskUpdateVersionService(
        user=user,
        instance=task_1,
        auth_type=AuthTokenType.USER,
        is_superuser=False,
    )
    data = [
        {
            'api_name': 'fieldset-1',
            'name': 'New Fieldset',
            'title': 'Test title',
            'description': 'Test description',
            'order': 2,
            'label_position': LabelPosition.TOP,
            'layout': FieldSetLayout.VERTICAL,
            'rules': [
                {
                    'api_name': 'rule-1',
                    'value': '100',
                },
            ],
            'fields': [
                {
                    'api_name': 'field-1',
                    'name': 'Test Field',
                    'description': '',
                    'type': FieldType.STRING,
                    'is_required': False,
                    'is_hidden': False,
                    'order': 1,
                    'dataset_id': None,
                },
            ],
        },
    ]
    _update_fieldset_rulesets_mock = mocker.patch(
        'src.processes.services.tasks.task_version.'
        'TaskUpdateVersionService._update_fieldset_rulesets',
    )
    _update_fieldset_fields_mock = mocker.patch(
        'src.processes.services.tasks.task_version.'
        'TaskUpdateVersionService._update_fieldset_fields',
    )

    # act
    service._update_fieldsets(data=data, version=1)

    # assert
    assert not FieldSet.objects.filter(id=old_fieldset.id).exists()
    new_fieldset = FieldSet.objects.get(
        api_name='fieldset-1',
        task=task_1,
    )
    assert new_fieldset.name == 'New Fieldset'
    assert new_fieldset.title == 'Test title'
    assert new_fieldset.description == 'Test description'
    assert new_fieldset.order == 2
    _update_fieldset_rulesets_mock.assert_called_once_with(
        fieldset=new_fieldset,
        version=1,
        rulesets_data=data[0].get('rulesets'),
    )
    _update_fieldset_fields_mock.assert_called_once_with(
        fieldset=new_fieldset,
        fields_data=data[0]['fields'],
        version=1,
    )


def test__update_field_rulesets__data_provided__ok():

    """
    Rulesets from the snapshot are created for the field
    """

    # arrange
    user = create_test_owner()
    workflow = create_test_workflow(user=user, tasks_count=1)
    task = workflow.tasks.get(number=1)
    fieldset = create_test_fieldset(
        workflow=workflow,
        task=task,
        api_name='fs-1',
    )
    field = fieldset.fields.get(api_name='fs-1-field-1')
    service = TaskUpdateVersionService(
        user=user,
        instance=task,
        auth_type=AuthTokenType.USER,
        is_superuser=False,
    )
    field_data = {
        'rulesets': [
            {
                'api_name': 'ruleset-1',
                'name': 'Show when status is done',
                'type': FieldRuleType.SHOW,
                'message': None,
                'order': 0,
                'groups_or': [
                    {
                        'api_name': 'group-or-1',
                        'groups_and': [
                            {
                                'api_name': 'group-and-1',
                                'field': 'fs-1-field-1',
                                'operator': FieldRuleOperator.EQUAL,
                                'value': 'done',
                                'value_type': FieldRuleValueType.USER,
                            },
                        ],
                    },
                ],
            },
        ],
    }

    # act
    service._update_field_rulesets(
        field=field,
        rulesets_data=field_data.get('rulesets'),
        version=1,
    )

    # assert
    ruleset = field.rulesets.get(api_name='ruleset-1')
    assert ruleset.name == 'Show when status is done'
    assert ruleset.type == FieldRuleType.SHOW
    group_or = ruleset.groups_or.get(api_name='group-or-1')
    group_and = group_or.groups_and.get(api_name='group-and-1')
    assert group_and.field == 'fs-1-field-1'
    assert group_and.operator == FieldRuleOperator.EQUAL
    assert group_and.value == 'done'
    assert group_and.value_type == FieldRuleValueType.USER


def test__update_field_rulesets__data_empty__clear():

    """
    An empty list means "the field has no rulesets" — clear them
    """

    # arrange
    user = create_test_owner()
    workflow = create_test_workflow(user=user, tasks_count=1)
    task = workflow.tasks.get(number=1)
    fieldset = create_test_fieldset(
        workflow=workflow,
        task=task,
        api_name='fs-1',
    )
    field = fieldset.fields.get(api_name='fs-1-field-1')
    existing_ruleset = FieldRuleSet.objects.create(
        account_id=user.account_id,
        workflow=workflow,
        field=field,
        api_name='ruleset-1',
        name='Stale',
        type=FieldRuleType.SHOW,
    )
    service = TaskUpdateVersionService(
        user=user,
        instance=task,
        auth_type=AuthTokenType.USER,
        is_superuser=False,
    )

    # act
    service._update_field_rulesets(field=field, rulesets_data=[], version=1)

    # assert
    assert not FieldRuleSet.objects.filter(id=existing_ruleset.id).exists()


def test__update_field_rulesets__data_none__clear():

    """ None clears the field rulesets, same as an empty list """

    # arrange
    user = create_test_owner()
    workflow = create_test_workflow(user=user, tasks_count=1)
    task = workflow.tasks.get(number=1)
    fieldset = create_test_fieldset(
        workflow=workflow,
        task=task,
        api_name='fs-1',
    )
    field = fieldset.fields.get(api_name='fs-1-field-1')
    existing_ruleset = FieldRuleSet.objects.create(
        account_id=user.account_id,
        workflow=workflow,
        field=field,
        api_name='ruleset-1',
        name='Kept',
        type=FieldRuleType.SHOW,
    )
    service = TaskUpdateVersionService(
        user=user,
        instance=task,
        auth_type=AuthTokenType.USER,
        is_superuser=False,
    )

    # act
    service._update_field_rulesets(field=field, rulesets_data=None, version=1)

    # assert
    assert not FieldRuleSet.objects.filter(id=existing_ruleset.id).exists()


def test__update_field_rulesets__multiple__ok():

    """
    Every ruleset of the snapshot is created
    """

    # arrange
    user = create_test_owner()
    workflow = create_test_workflow(user=user, tasks_count=1)
    task = workflow.tasks.get(number=1)
    fieldset = create_test_fieldset(
        workflow=workflow,
        task=task,
        api_name='fs-1',
    )
    field = fieldset.fields.get(api_name='fs-1-field-1')
    service = TaskUpdateVersionService(
        user=user,
        instance=task,
        auth_type=AuthTokenType.USER,
        is_superuser=False,
    )
    field_data = {
        'rulesets': [
            {
                'api_name': 'ruleset-1',
                'name': 'First',
                'type': FieldRuleType.SHOW,
                'order': 0,
                'groups_or': [],
            },
            {
                'api_name': 'ruleset-2',
                'name': 'Second',
                'type': FieldRuleType.VALIDATOR,
                'order': 1,
                'groups_or': [],
            },
        ],
    }

    # act
    service._update_field_rulesets(
        field=field,
        rulesets_data=field_data.get('rulesets'),
        version=1,
    )

    # assert
    assert field.rulesets.count() == 2
    assert field.rulesets.filter(api_name='ruleset-1').exists()
    assert field.rulesets.filter(api_name='ruleset-2').exists()


def test__update_field_rulesets__replaces_existing__ok():

    """
    A ruleset missing from the snapshot is removed
    """

    # arrange
    user = create_test_owner()
    workflow = create_test_workflow(user=user, tasks_count=1)
    task = workflow.tasks.get(number=1)
    fieldset = create_test_fieldset(
        workflow=workflow,
        task=task,
        api_name='fs-1',
    )
    field = fieldset.fields.get(api_name='fs-1-field-1')
    stale_ruleset = FieldRuleSet.objects.create(
        account_id=user.account_id,
        workflow=workflow,
        field=field,
        api_name='stale-ruleset',
        name='Stale',
        type=FieldRuleType.SHOW,
    )
    service = TaskUpdateVersionService(
        user=user,
        instance=task,
        auth_type=AuthTokenType.USER,
        is_superuser=False,
    )
    field_data = {
        'rulesets': [
            {
                'api_name': 'ruleset-1',
                'name': 'Fresh',
                'type': FieldRuleType.SHOW,
                'order': 0,
                'groups_or': [],
            },
        ],
    }

    # act
    service._update_field_rulesets(
        field=field,
        rulesets_data=field_data.get('rulesets'),
        version=1,
    )

    # assert
    assert not FieldRuleSet.objects.filter(id=stale_ruleset.id).exists()
    assert field.rulesets.filter(api_name='ruleset-1').exists()


def test__update_field_rulesets__groups_pruned__ok():

    """
    Groups missing from the snapshot are removed on update
    """

    # arrange
    user = create_test_owner()
    workflow = create_test_workflow(user=user, tasks_count=1)
    task = workflow.tasks.get(number=1)
    fieldset = create_test_fieldset(
        workflow=workflow,
        task=task,
        api_name='fs-1',
    )
    field = fieldset.fields.get(api_name='fs-1-field-1')
    ruleset = FieldRuleSet.objects.create(
        account_id=user.account_id,
        workflow=workflow,
        field=field,
        api_name='ruleset-1',
        name='Show',
        type=FieldRuleType.SHOW,
    )
    stale_group_or = FieldRuleGroupOr.objects.create(
        account_id=user.account_id,
        workflow=workflow,
        ruleset=ruleset,
        api_name='stale-group-or',
    )
    service = TaskUpdateVersionService(
        user=user,
        instance=task,
        auth_type=AuthTokenType.USER,
        is_superuser=False,
    )
    field_data = {
        'rulesets': [
            {
                'api_name': 'ruleset-1',
                'name': 'Show',
                'type': FieldRuleType.SHOW,
                'order': 0,
                'groups_or': [
                    {
                        'api_name': 'group-or-1',
                        'groups_and': [],
                    },
                ],
            },
        ],
    }

    # act
    service._update_field_rulesets(
        field=field,
        rulesets_data=field_data.get('rulesets'),
        version=1,
    )

    # assert
    assert not FieldRuleGroupOr.objects.filter(
        id=stale_group_or.id,
    ).exists()
    assert ruleset.groups_or.filter(api_name='group-or-1').exists()


def test_update_from_version__tasks_fields_values_include_fieldset_fields__ok(
    mocker,
):

    """
    tasks_fields_values from get_fields_markdown_values includes
    kickoff and task fieldset fields
    """

    # arrange
    user = create_test_owner()
    workflow = create_test_workflow(user=user, tasks_count=1)
    task = workflow.tasks.get(number=1)
    kickoff = workflow.kickoff_instance
    kickoff_fieldset = create_test_fieldset(
        workflow=workflow,
        kickoff=kickoff,
        api_name='kickoff-fs',
    )
    kickoff_field_markdown_value = 'Kickoff fieldset value'
    kickoff_fieldset_field = kickoff_fieldset.fields.get()
    kickoff_fieldset_field.markdown_value = kickoff_field_markdown_value
    kickoff_fieldset_field.save(update_fields=['markdown_value'])
    task_fieldset = create_test_fieldset(
        workflow=workflow,
        task=task,
        api_name='task-fs',
    )
    task_field_markdown_value = 'Task fieldset value'

    task_fieldset_field = task_fieldset.fields.get()
    task_fieldset_field.markdown_value = task_field_markdown_value
    task_fieldset_field.save(update_fields=['markdown_value'])
    service = TaskUpdateVersionService(
        user=user,
        instance=task,
        auth_type=AuthTokenType.USER,
        is_superuser=False,
    )
    data = {
        'id': 27,
        'api_name': 'task-r5btf7',
        'name': 'Task #1',
        'description': None,
        'number': 1,
        'require_completion_by_all': False,
        'raw_performers': [
            {
                'id': 55,
                'type': 'user',
                'user_id': 27,
                'api_name': 'raw-performer-1',
            },
        ],
    }
    create_or_update_instance_mock = mocker.patch(
        'src.processes.services.tasks.task_version.'
        'TaskUpdateVersionService._create_or_update_instance',
    )
    mocker.patch(
        'src.processes.services.tasks.task_version.'
        'TaskUpdateVersionService._update_fields',
    )
    mocker.patch(
        'src.processes.services.tasks.task_version.'
        'TaskUpdateVersionService._update_fieldsets',
    )
    mocker.patch(
        'src.processes.services.tasks.task_version.'
        'TaskUpdateVersionService._update_conditions',
    )
    update_checklists_mock = mocker.patch(
        'src.processes.services.tasks.task_version.'
        'TaskUpdateVersionService._update_checklists',
    )
    mocker.patch(
        'src.processes.services.tasks.task_version.'
        'TaskUpdateVersionService._update_raw_due_date',
    )
    mocker.patch(
        'src.processes.services.tasks.task.'
        'TaskService.set_due_date_from_template',
    )
    mocker.patch(
        'src.processes.models.workflows.task.Task.'
        'update_raw_performers_from_task_template',
    )
    mocker.patch(
        'src.processes.services.tasks.task_version.'
        'TaskUpdateVersionService._update_performers',
    )
    mocker.patch(
        'src.processes.services.tasks.task_version.'
        'TaskUpdateVersionService._update_delay',
    )

    # act
    service.update_from_version(
        data=data,
        version=1,
        workflow=workflow,
    )

    # assert
    create_or_update_instance_mock.assert_called_once_with(
        data=data,
        workflow=workflow,
        fields_values={
            'workflow-starter': user.name,
            kickoff_fieldset_field.api_name: kickoff_field_markdown_value,
            task_fieldset_field.api_name: task_field_markdown_value,
        },
    )
    update_checklists_mock.assert_called_once_with(
        data=None,
        version=1,
        fields_values={
            'workflow-starter': user.name,
            kickoff_fieldset_field.api_name: kickoff_field_markdown_value,
            task_fieldset_field.api_name: task_field_markdown_value,
        },
    )


def test_update_from_version__fieldsets__ok(mocker):

    """
    fieldsets provided (not None)
    """

    # arrange
    user = create_test_owner()
    workflow = create_test_workflow(user=user, tasks_count=1)
    task = workflow.tasks.get(number=1)
    service = TaskUpdateVersionService(
        user=user,
        instance=task,
        auth_type=AuthTokenType.USER,
        is_superuser=False,
    )
    fieldsets_data = [{'api_name': 'fs-1'}]
    data = {
        'id': 27,
        'api_name': 'task-r5btf7',
        'name': 'Task #1',
        'description': None,
        'number': 1,
        'require_completion_by_all': False,
        'raw_performers': [
            {
                'id': 55,
                'type': 'user',
                'user_id': 27,
                'api_name': 'raw-performer-1',
            },
        ],
        'fieldsets': fieldsets_data,
    }
    mocker.patch(
        'src.processes.models.workflows.workflow.Workflow.'
        'get_fields_markdown_values',
        return_value={},
    )
    mocker.patch(
        'src.processes.services.tasks.task_version.'
        'TaskUpdateVersionService._create_or_update_instance',
    )
    mocker.patch(
        'src.processes.services.tasks.task_version.'
        'TaskUpdateVersionService._update_fields',
    )
    update_fieldsets_mock = mocker.patch(
        'src.processes.services.tasks.task_version.'
        'TaskUpdateVersionService._update_fieldsets',
    )
    mocker.patch(
        'src.processes.services.tasks.task_version.'
        'TaskUpdateVersionService._update_conditions',
    )
    mocker.patch(
        'src.processes.services.tasks.task_version.'
        'TaskUpdateVersionService._update_checklists',
    )
    mocker.patch(
        'src.processes.services.tasks.task_version.'
        'TaskUpdateVersionService._update_raw_due_date',
    )
    mocker.patch(
        'src.processes.services.tasks.task.'
        'TaskService.set_due_date_from_template',
    )
    mocker.patch(
        'src.processes.models.workflows.task.Task.'
        'update_raw_performers_from_task_template',
    )
    mocker.patch(
        'src.processes.services.tasks.task_version.'
        'TaskUpdateVersionService._update_performers',
    )
    mocker.patch(
        'src.processes.services.tasks.task_version.'
        'TaskUpdateVersionService._update_delay',
    )

    # act
    service.update_from_version(
        data=data,
        version=1,
        workflow=workflow,
    )

    # assert
    update_fieldsets_mock.assert_called_once_with(
        data=fieldsets_data,
        version=1,
    )


def test_update_from_version__fieldsets_empty__ok(mocker):

    """
    fieldsets key present with empty list — update runs (clears fieldsets)
    """

    # arrange
    user = create_test_owner()
    workflow = create_test_workflow(user=user, tasks_count=1)
    task = workflow.tasks.get(number=1)
    service = TaskUpdateVersionService(
        user=user,
        instance=task,
        auth_type=AuthTokenType.USER,
        is_superuser=False,
    )
    fieldsets_data = []
    data = {
        'id': 27,
        'api_name': 'task-r5btf7',
        'name': 'Task #1',
        'description': None,
        'number': 1,
        'require_completion_by_all': False,
        'raw_performers': [
            {
                'id': 55,
                'type': 'user',
                'user_id': 27,
                'api_name': 'raw-performer-1',
            },
        ],
        'fieldsets': fieldsets_data,
    }
    mocker.patch(
        'src.processes.models.workflows.workflow.Workflow.'
        'get_fields_markdown_values',
        return_value={},
    )
    mocker.patch(
        'src.processes.services.tasks.task_version.'
        'TaskUpdateVersionService._create_or_update_instance',
    )
    mocker.patch(
        'src.processes.services.tasks.task_version.'
        'TaskUpdateVersionService._update_fields',
    )
    update_fieldsets_mock = mocker.patch(
        'src.processes.services.tasks.task_version.'
        'TaskUpdateVersionService._update_fieldsets',
    )
    mocker.patch(
        'src.processes.services.tasks.task_version.'
        'TaskUpdateVersionService._update_conditions',
    )
    mocker.patch(
        'src.processes.services.tasks.task_version.'
        'TaskUpdateVersionService._update_checklists',
    )
    mocker.patch(
        'src.processes.services.tasks.task_version.'
        'TaskUpdateVersionService._update_raw_due_date',
    )
    mocker.patch(
        'src.processes.services.tasks.task.'
        'TaskService.set_due_date_from_template',
    )
    mocker.patch(
        'src.processes.models.workflows.task.Task.'
        'update_raw_performers_from_task_template',
    )
    mocker.patch(
        'src.processes.services.tasks.task_version.'
        'TaskUpdateVersionService._update_performers',
    )
    mocker.patch(
        'src.processes.services.tasks.task_version.'
        'TaskUpdateVersionService._update_delay',
    )

    # act
    service.update_from_version(
        data=data,
        version=1,
        workflow=workflow,
    )

    # assert
    update_fieldsets_mock.assert_called_once_with(
        data=fieldsets_data,
        version=1,
    )


def test_update_from_version__no_fieldsets__skip(mocker):

    """
    fieldsets key missing — skip update so existing fieldsets are preserved
    """

    # arrange
    user = create_test_owner()
    workflow = create_test_workflow(user=user, tasks_count=1)
    task = workflow.tasks.get(number=1)
    service = TaskUpdateVersionService(
        user=user,
        instance=task,
        auth_type=AuthTokenType.USER,
        is_superuser=False,
    )
    data = {
        'id': 27,
        'api_name': 'task-r5btf7',
        'name': 'Task #1',
        'description': None,
        'number': 1,
        'require_completion_by_all': False,
        'raw_performers': [
            {
                'id': 55,
                'type': 'user',
                'user_id': 27,
                'api_name': 'raw-performer-1',
            },
        ],
    }
    mocker.patch(
        'src.processes.models.workflows.workflow.Workflow.'
        'get_fields_markdown_values',
        return_value={},
    )
    mocker.patch(
        'src.processes.services.tasks.task_version.'
        'TaskUpdateVersionService._create_or_update_instance',
    )
    mocker.patch(
        'src.processes.services.tasks.task_version.'
        'TaskUpdateVersionService._update_fields',
    )
    update_fieldsets_mock = mocker.patch(
        'src.processes.services.tasks.task_version.'
        'TaskUpdateVersionService._update_fieldsets',
    )
    mocker.patch(
        'src.processes.services.tasks.task_version.'
        'TaskUpdateVersionService._update_conditions',
    )
    mocker.patch(
        'src.processes.services.tasks.task_version.'
        'TaskUpdateVersionService._update_checklists',
    )
    mocker.patch(
        'src.processes.services.tasks.task_version.'
        'TaskUpdateVersionService._update_raw_due_date',
    )
    mocker.patch(
        'src.processes.services.tasks.task.'
        'TaskService.set_due_date_from_template',
    )
    mocker.patch(
        'src.processes.models.workflows.task.Task.'
        'update_raw_performers_from_task_template',
    )
    mocker.patch(
        'src.processes.services.tasks.task_version.'
        'TaskUpdateVersionService._update_performers',
    )
    mocker.patch(
        'src.processes.services.tasks.task_version.'
        'TaskUpdateVersionService._update_delay',
    )

    # act
    service.update_from_version(
        data=data,
        version=1,
        workflow=workflow,
    )

    # assert
    update_fieldsets_mock.assert_not_called()


def test__update_field__syncs_template_is_hidden():

    """ Version update syncs is_hidden from template data. """

    # arrange
    user = create_test_owner()
    workflow = create_test_workflow(user=user, tasks_count=1)
    task = workflow.tasks.get(number=1)

    # create field with is_hidden=True
    field = TaskField.objects.create(
        task=task,
        workflow=workflow,
        account=user.account,
        api_name='field-1',
        name='Test Field',
        description='Test description',
        type=FieldType.STRING,
        is_required=False,
        is_hidden=True,
        order=1,
    )

    # simulate runtime show-rule revealing the field
    field.is_hidden = False
    field.save(update_fields=['is_hidden'])

    service = TaskUpdateVersionService(
        user=user,
        instance=task,
        auth_type=AuthTokenType.USER,
        is_superuser=False,
    )
    field_data = {
        'api_name': 'field-1',
        'name': 'Test Field updated',
        'description': 'Updated description',
        'type': FieldType.STRING,
        'is_required': False,
        'is_hidden': True,
        'order': 1,
        'dataset_id': None,
    }

    # act — version update brings is_hidden=True in template
    field, created = service._update_field(field_data=field_data)

    # assert — template is_hidden synced, name updated
    assert created is False
    assert field.is_hidden is True
    assert field.name == 'Test Field updated'


def test__update_field__fieldset__syncs_template_is_hidden():

    """
    Version update with fieldset syncs is_hidden from template data.
    """

    # arrange
    user = create_test_owner()
    workflow = create_test_workflow(user=user, tasks_count=1)
    task = workflow.tasks.get(number=1)
    fieldset = create_test_fieldset(
        workflow=workflow,
        task=task,
        api_name='fs-1',
    )
    fieldset.fields.all().delete()

    field = TaskField.objects.create(
        fieldset=fieldset,
        workflow=workflow,
        account=user.account,
        api_name='field-1',
        name='Hidden field',
        description='',
        type=FieldType.STRING,
        is_required=False,
        is_hidden=True,
        order=1,
    )

    # simulate runtime show-rule revealing the field
    field.is_hidden = False
    field.save(update_fields=['is_hidden'])

    service = TaskUpdateVersionService(
        user=user,
        instance=task,
        auth_type=AuthTokenType.USER,
        is_superuser=False,
    )
    field_data = {
        'api_name': 'field-1',
        'name': 'Hidden field updated',
        'description': 'Updated desc',
        'type': FieldType.STRING,
        'is_required': False,
        'is_hidden': True,
        'order': 1,
        'dataset_id': None,
    }

    # act
    field, created = service._update_field(
        field_data=field_data,
        fieldset=fieldset,
    )

    # assert — template is_hidden synced, name updated
    assert created is False
    assert field.is_hidden is True
    assert field.name == 'Hidden field updated'


def test_update_from_version__completed_task__adds_performer__ok():
    """

    Integration: update_from_version on a completed task
    adds new raw_performers and syncs raw_due_date from template
    data, so they are current when the task is restarted.

    """

    # arrange
    user = create_test_owner()
    user_2 = create_test_not_admin(account=user.account)
    workflow = create_test_workflow(
        user=user,
        tasks_count=2,
        active_task_number=2,
    )
    task = workflow.tasks.get(number=1)
    assert task.is_completed
    existing_api_name = task.raw_performers.order_by(
        'id',
    ).values_list(
        'api_name', flat=True,
    ).first()
    assert existing_api_name is not None
    new_performer_api_name = 'raw-performer-new'
    new_due_date_api_name = 'raw-due-date-new'

    service = TaskUpdateVersionService(
        user=user,
        instance=task,
        auth_type=AuthTokenType.USER,
        is_superuser=False,
    )
    data = {
        'api_name': task.api_name,
        'name': task.name,
        'description': task.description or '',
        'clear_description': task.description or '',
        'number': task.number,
        'require_completion_by_all': False,
        'skip_for_starter': False,
        'skip_on_return': False,
        'revert_task': None,
        'parents': [],
        'raw_performers': [
            {
                'type': PerformerType.USER,
                'user_id': user.id,
                'api_name': existing_api_name,
            },
            {
                'type': PerformerType.USER,
                'user_id': user_2.id,
                'api_name': new_performer_api_name,
            },
        ],
        'raw_due_date': {
            'api_name': new_due_date_api_name,
            'rule': DueDateRule.AFTER_WORKFLOW_STARTED,
            'duration': '2 00:00:00',
            'duration_months': 0,
            'source_id': None,
        },
    }

    # act
    service.update_from_version(
        data=data,
        version=1,
        workflow=workflow,
    )

    # assert
    assert task.raw_performers.count() == 2
    assert task.raw_performers.filter(
        api_name=new_performer_api_name,
        user_id=user_2.id,
    ).exists()

    raw_due_date = RawDueDate.objects.get(task=task)
    assert raw_due_date.api_name == new_due_date_api_name
    assert raw_due_date.rule == DueDateRule.AFTER_WORKFLOW_STARTED
    assert raw_due_date.duration == timedelta(days=2)

    assert task.is_completed


def test_update_from_version__completed_task__removes_performer__ok():
    """

    Integration: update_from_version on a completed task
    removes orphaned raw_performers when template no longer
    includes them.

    """

    # arrange
    user = create_test_owner()
    workflow = create_test_workflow(
        user=user,
        tasks_count=2,
        active_task_number=2,
    )
    task = workflow.tasks.get(number=1)
    assert task.is_completed
    assert task.raw_performers.count() == 1
    removed_api_name = task.raw_performers.first().api_name

    service = TaskUpdateVersionService(
        user=user,
        instance=task,
        auth_type=AuthTokenType.USER,
        is_superuser=False,
    )
    new_api_name = 'raw-performer-replaced'
    data = {
        'api_name': task.api_name,
        'name': task.name,
        'description': task.description or '',
        'clear_description': task.description or '',
        'number': task.number,
        'require_completion_by_all': False,
        'skip_for_starter': False,
        'skip_on_return': False,
        'revert_task': None,
        'parents': [],
        'raw_performers': [
            {
                'type': PerformerType.USER,
                'user_id': user.id,
                'api_name': new_api_name,
            },
        ],
        'raw_due_date': None,
    }

    # act
    service.update_from_version(
        data=data,
        version=1,
        workflow=workflow,
    )

    # assert
    assert task.raw_performers.count() == 1
    assert not task.raw_performers.filter(
        api_name=removed_api_name,
    ).exists()
    assert task.raw_performers.filter(
        api_name=new_api_name,
    ).exists()

    assert not RawDueDate.objects.filter(task=task).exists()

    assert task.is_completed
