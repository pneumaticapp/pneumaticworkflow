from typing import Dict, List

from django.contrib.auth import get_user_model

from src.notifications.tasks import (
    send_task_deleted_notification,
)
from src.processes.enums import FieldRuleType
from src.processes.models.templates.template import Template
from src.processes.models.workflows.task import Task
from src.processes.services.base import (
    BaseUpdateVersionService,
)
from src.processes.services.tasks.task_version import (
    TaskUpdateVersionService,
)
from src.processes.services.workflow_action import (
    WorkflowActionService,
)
from src.processes.services.workflows.kickoff_version import (
    KickoffUpdateVersionService,
)
from src.processes.services.workflows.workflow import (
    WorkflowService,
)
from src.processes.services.workflow_permissions import (
    WorkflowPermissionService,
)
from src.storage.tasks import (
    schedule_sync_workflow_attachment_permissions,
)

UserModel = get_user_model()


class WorkflowUpdateVersionService(BaseUpdateVersionService):

    def _before_delete_task_actions(
        self,
        task: Task,
    ):
        recipients = list(
            task
            .taskperformer_set
            .not_completed()
            .exclude_directly_deleted()
            .get_user_emails_and_ids_set(),
        )
        if recipients:
            send_task_deleted_notification.delay(
                task_id=task.id,
                task_data=task.get_data_for_list(),
                recipients=recipients,
                account_id=task.account_id,
            )

    def _delete_tasks(self, tasks_api_names: List[str]):
        deleted_tasks = (
            self.instance.tasks
            .apd_status()
            .exclude(api_name__in=tasks_api_names)
            .order_by('id')
        )
        for task in deleted_tasks:
            self._before_delete_task_actions(task)
        deleted_tasks.delete()

    def _update_tasks_from_version(
        self,
        version: int,
        tasks_data: List[Dict],
    ):
        tasks_api_names = []
        task_service = TaskUpdateVersionService(
            user=self.user,
            sync=self.sync,
            auth_type=self.auth_type,
            is_superuser=self.is_superuser,
        )
        for data in tasks_data:
            task_service.update_from_version(
                workflow=self.instance,
                version=version,
                data=data,
            )
            tasks_api_names.append(data['api_name'])
        self._delete_tasks(tasks_api_names=tasks_api_names)

    def update_from_version(
        self,
        data: dict,
        version: int,
        **kwargs,
    ):
        """
            data = {
                'description': str,
                'finalizable': bool,
                'tasks': list,
                'owners': list,
                'kickoff': dict,
            }
        """

        kickoff_service = KickoffUpdateVersionService(
            is_superuser=self.is_superuser,
            auth_type=self.auth_type,
            user=self.user,
            instance=self.instance.kickoff_instance,
        )
        kickoff_service.update_from_version(
            data=data['kickoff'],
            version=version,
        )
        workflow_service = WorkflowService(
            instance=self.instance,
            user=self.user,
            is_superuser=self.is_superuser,
            auth_type=self.auth_type,
        )
        self.instance = workflow_service.partial_update(
            description=data['description'],
            finalizable=data['finalizable'],
            reminder_notification=data['reminder_notification'],
            completion_notification=data['completion_notification'],
            starter_can_delete=data.get('starter_can_delete', False),
            version=version,
            force_save=True,
        )
        template_owners_ids = Template.objects.filter(
            id=self.instance.template_id,
        ).get_owners_as_users()
        # Guardian: set workflow owners from template
        WorkflowPermissionService(self.instance).set_view_and_change(
            user_ids=template_owners_ids,
        )
        self._update_tasks_from_version(
            tasks_data=data['tasks'],
            version=version,
        )
        # Align PERFORMER / PERFORMER_GROUP UOP with TaskPerformer
        # after raw performers were updated from the new version.
        perm_svc = WorkflowPermissionService(self.instance)
        perm_svc.sync_performer_sources()
        schedule_sync_workflow_attachment_permissions(self.instance.id)
        action_service = WorkflowActionService(
            workflow=self.instance,
            user=self.user,
            is_superuser=self.is_superuser,
            auth_type=self.auth_type,
            sync=self.sync,
        )
        action_service.update_tasks_status()
        show_rulesets = (
            self.instance.field_rulesets
            .filter(
                type=FieldRuleType.SHOW,
                field__is_deleted=False,
            )
            .with_groups()
        )
        workflow_service.apply_field_rulesets(
            rulesets=show_rulesets,
            validate_required=False,
        )
