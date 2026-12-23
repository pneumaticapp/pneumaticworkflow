from datetime import datetime, timedelta
from typing import Callable, Dict, Iterable, List, Optional, Set, Tuple

from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone
from django.db.models import Q

from src.accounts.enums import UserGroupType, UserType
from src.accounts.models import UserVacation
from src.analysis.services import AnalyticService
from src.authentication.enums import AuthTokenType
from src.authentication.services.guest_auth import GuestJWTAuthService
from src.executor import RawSqlExecutor
from src.logs.events import AuditEventService
from src.notifications.tasks import (
    send_task_completed_notification,
    send_task_completed_websocket,
    send_delayed_workflow_notification,
    send_new_task_notification,
    send_new_task_websocket,
    send_task_deleted_notification,
    send_resumed_workflow_notification,
    send_completed_workflow_notification,
)
from src.processes.enums import (
    ConditionAction,
    DirectlyStatus,
    PerformerType,
    TaskStatus,
    WorkflowStatus,
)
from src.processes.messages import workflow as messages
from src.processes.models.workflows.fieldset import FieldSet
from src.processes.models.workflows.task import (
    Delay,
    Task,
    TaskPerformer,
)
from src.processes.models.workflows.fields import TaskField
from src.processes.models.workflows.workflow import Workflow
from src.processes.queries import (
    GetActiveDescendantQuery,
    GetTaskPerformersQuery,
)
from src.storage.utils import reassign_restricted_permissions_for_task
from src.processes.services import exceptions
from src.processes.services.condition_check.service import (
    ConditionCheckService,
)
from src.processes.services.events import (
    WorkflowEventService,
)
from src.processes.services.tasks.field import (
    TaskFieldService,
)
from src.processes.services.tasks.task import TaskService
from src.processes.services.workflows.fieldsets.fieldset import FieldSetService
from src.processes.tasks.webhooks import (
    send_task_completed_webhook,
    send_task_returned_webhook,
    send_workflow_completed_webhook,
    send_workflow_started_webhook,
)
from src.processes.services.workflow_permissions import (
    WorkflowPermissionService,
)
from src.services.markdown import MarkdownService
from src.storage.tasks import (
    schedule_sync_workflow_attachment_permissions,
)
from src.webhooks.models import WebHook

UserModel = get_user_model()


class WorkflowActionService:

    def __init__(
        self,
        user: UserModel,
        workflow: Workflow,
        is_superuser: bool = False,
        auth_type: AuthTokenType.LITERALS = AuthTokenType.USER,
        sync: bool = False,
    ):

        """ Bind the service to a workflow and an acting user """

        self.workflow = workflow
        if user is None:
            raise Exception(
                'Specify user before initialization WorkflowActionService',
            )
        self.user = user
        self.account = user.account
        self.is_superuser = is_superuser
        self.auth_type = auth_type
        self.sync = sync
        # Ids of the tasks the workflow is returned from during a return.
        # They are not considered active descendants of parent tasks.
        self._revert_from_tasks_ids = None
        # Ids of the tasks whose condition action is already run
        # during a return, so each task is processed only once.
        self._returned_tasks_ids = set()

    @staticmethod
    def _get_incompleted_performers_users(
        task: Task,
        user_type: UserType.LITERALS = None,
    ) -> list:

        """ Return all incompleted users performers for the task """

        query = GetTaskPerformersQuery(
            task_id=task.id,
            is_completed=False,
            user_type=user_type,
        )
        return list(RawSqlExecutor.fetch(*query.get_sql()))

    @staticmethod
    def _get_all_performers_users(task: Task) -> list:

        """ Return all users performers for the task """

        query = GetTaskPerformersQuery(
            task_id=task.id,
        )
        return list(RawSqlExecutor.fetch(*query.get_sql()))

    def _get_incompleted_recipients(
        self,
        task: Task,
        user_type: UserType.LITERALS = None,
    ) -> List[Tuple[int, str]]:

        """ Return (id, email) pairs of incompleted task performers """

        users = self._get_incompleted_performers_users(
            task=task,
            user_type=user_type,
        )
        return [(user['id'], user['email']) for user in users]

    def check_delay_workflow(self):

        """ Mark the running workflow as delayed
            if it has no active tasks but has delayed ones """

        if (
            self.workflow.is_running
            and not self.workflow.tasks.active().exists()
            and self.workflow.tasks.delayed().exists()
        ):
            self.workflow.status = WorkflowStatus.DELAYED
            self.workflow.save(update_fields=['status'])

    def force_delay_workflow(self, date: datetime):

        """ Create or update existent task delay with new duration """

        with transaction.atomic():
            self.workflow.status = WorkflowStatus.DELAYED
            self.workflow.save(update_fields=['status'])
            start_date = timezone.now()
            duration = date - start_date
            delay = None  # Crutch
            for task in self.workflow.tasks.active():
                delay = self._create_delay_task(
                    task=task,
                    duration=duration,
                    start_date=start_date,
                )
                recipients = self._get_incompleted_recipients(
                    task=task,
                    user_type=UserType.USER,
                )
                # notifications about event
                for (user_id, user_email) in recipients:
                    send_delayed_workflow_notification.delay(
                        logging=self.account.log_api_requests,
                        logo_lg=self.account.logo_lg,
                        author_id=self.user.id,
                        user_id=user_id,
                        user_email=user_email,
                        account_id=self.account.id,
                        task_id=task.id,
                    )
                send_task_deleted_notification.delay(
                    account_id=self.account.id,
                    task_id=task.id,
                    recipients=recipients,
                )
            WorkflowEventService.force_delay_workflow_event(
                workflow=self.workflow,
                user=self.user,
                delay=delay,
            )
            AuditEventService.workflow_snooze(
                user=self.user,
                auth_type=self.auth_type,
                workflow=self.workflow,
                snooze_until=date,
            )

            AnalyticService.workflow_delayed(
                user=self.user,
                workflow=self.workflow,
                is_superuser=self.is_superuser,
                auth_type=self.auth_type,
                duration=duration,
            )

    def resume_task(self, task: Task):

        """ Resume a delayed task and set the workflow running
            when no delayed tasks remain """

        if self.workflow.is_completed:
            raise exceptions.ResumeCompletedWorkflow

        with transaction.atomic():
            self.continue_task(task)
            if (
                not self.workflow.is_completed
                and not self.workflow.tasks.delayed().exists()
            ):
                self.workflow.status = WorkflowStatus.RUNNING
                self.workflow.save(update_fields=['status'])
            if task.is_skipped:
                self.check_delay_workflow()

    def force_resume_workflow(self):

        """Resume delayed or completed workflow.

        AnalyticService is intentionally not called here:
        DELAYED resume is a reversal, not a new user action;
        DONE resume re-opens a workflow without creating
        a new analytics event (no dedicated metric exists).
        """

        if self.workflow.is_running:
            return

        with transaction.atomic():
            update_fields = ['status']
            if self.workflow.is_completed:
                self.workflow.date_completed = None
                update_fields.append('date_completed')
            self.workflow.status = WorkflowStatus.RUNNING
            self.workflow.save(update_fields=update_fields)
            WorkflowEventService.force_resume_workflow_event(
                workflow=self.workflow,
                user=self.user,
            )
            AuditEventService.workflow_resume(
                user=self.user,
                auth_type=self.auth_type,
                workflow=self.workflow,
            )
            delayed_tasks = self.workflow.tasks.delayed()
            for task in delayed_tasks:
                send_resumed_workflow_notification.delay(
                    logging=self.account.log_api_requests,
                    logo_lg=self.account.logo_lg,
                    author_id=self.user.id,
                    account_id=self.account.id,
                    task_id=task.id,
                )
                self.continue_task(task)
                if self.workflow.is_completed:
                    break
            if any(task.is_skipped for task in delayed_tasks):
                self.check_delay_workflow()

    def terminate_workflow(self):

        """ Delete the workflow, notify performers of active tasks
            and drop guest access to its tasks """

        for task in self.workflow.tasks.active():
            recipients = self._get_incompleted_recipients(
                task=task,
                user_type=UserType.USER,
            )
            send_task_deleted_notification.delay(
                task_id=task.id,
                task_data=task.get_data_for_list(),
                recipients=recipients,
                account_id=task.account_id,
            )
        for task_id in self.workflow.tasks.only_ids():
            GuestJWTAuthService.deactivate_task_guest_cache(
                task_id=task_id,
            )
        AnalyticService.workflows_terminated(
            user=self.user,
            workflow=self.workflow,
            is_superuser=self.is_superuser,
            auth_type=self.auth_type,
        )
        self.workflow.delete()
        AuditEventService.workflow_terminated(
            user=self.user,
            auth_type=self.auth_type,
            workflow=self.workflow,
        )

    def _complete_workflow(self):

        """ Set the workflow DONE: end delays, drop guest access,
            reset urgency, remove active tasks from performers lists,
            send notification and webhook """

        for task in self.workflow.tasks.delayed():
            self._end_delay_task(task)
            task.status = TaskStatus.ACTIVE
            task.save(update_fields=['status'])

        tasks_ids = self.workflow.tasks.only_ids()
        for task_id in tasks_ids:
            GuestJWTAuthService.deactivate_task_guest_cache(
                task_id=task_id,
            )

        update_fields = ['status', 'date_completed']
        if self.workflow.is_urgent:
            self.workflow.is_urgent = False
            update_fields.append('is_urgent')
            Task.objects.filter(id__in=tasks_ids).update(is_urgent=False)
        self.workflow.status = WorkflowStatus.DONE
        self.workflow.date_completed = timezone.now()
        self.workflow.save(update_fields=update_fields)
        for task in self.workflow.tasks.active():
            recipients = self._get_incompleted_recipients(
                task=task,
                user_type=UserType.USER,
            )
            send_task_deleted_notification.delay(
                task_id=task.id,
                recipients=recipients,
                account_id=task.account_id,
            )
        if self.workflow.completion_notification:
            send_completed_workflow_notification.delay(
                logging=self.account.log_api_requests,
                workflow_id=self.workflow.id,
                logo_lg=self.account.logo_lg,
            )
        if WebHook.objects.on_account(self.account.id).wf_completed().exists():
            send_workflow_completed_webhook.delay(
                user_id=self.user.id,
                account_id=self.account.id,
                payload=self.workflow.webhook_payload(),
            )

    def force_complete_workflow(self):

        """ Complete the workflow manually regardless of task statuses """

        self._complete_workflow()
        WorkflowEventService.workflow_ended_event(
            workflow=self.workflow,
            user=self.user,
        )
        AuditEventService.workflow_finish(
            user=self.user,
            auth_type=self.auth_type,
            workflow=self.workflow,
        )

    def end_process(
        self,
        task: Task,
        by_condition: bool = False,
        by_complete_task: bool = False,
        is_returned: bool = False,
        **kwargs,
    ):

        """ Complete the workflow and write the event
            matching the reason: condition, last task or force.
            On return the task is reset to pending """

        if is_returned:
            self._reset_delay(task)
            self._reset_task_to_pending(task)
        if by_condition:
            self._complete_workflow()
            WorkflowEventService.workflow_ended_by_condition_event(
                workflow=self.workflow,
                task=task,
                user=self.user,
            )
            AuditEventService.workflow_ended_by_condition(
                user=self.user,
                auth_type=self.auth_type,
                workflow=self.workflow,
                task=task,
            )
        elif by_complete_task:
            self._complete_workflow()
            WorkflowEventService.workflow_complete_event(
                workflow=self.workflow,
                task=task,
                user=self.user,
            )
            AuditEventService.workflow_complete(
                user=self.user,
                auth_type=self.auth_type,
                workflow=self.workflow,
                task=task,
            )
            AnalyticService.workflow_completed(
                user=self.user,
                is_superuser=self.is_superuser,
                auth_type=self.auth_type,
                workflow=self.workflow,
            )
        else:
            self.force_complete_workflow()

    def skip_task(
        self,
        task: Task,
        is_returned: bool = False,
        performers: bool = True,
        task_prepared: bool = False,
        **kwargs,
    ):

        """ Skip the task. On return go back to the parent tasks
            and set the task pending if any parent is restarted,
            otherwise skipped: the parents are not restarted because
            their other branch is in progress, so the task must not
            be started by the next tasks. A returned task without
            parents is set skipped, the next tasks are started
            by "_return_workflow_to_task". Out of return set it skipped
            and start the next tasks.
            performers=False writes the "skipped, no performers" event.
            task_prepared=True means the fields values are already
            inserted by "_resolve_start_action" """

        if is_returned:
            self._end_delay_task(task)
        if not task_prepared:
            self._prepare_task_fields(task)
        if performers:
            WorkflowEventService.task_skip_event(task)
            AuditEventService.task_skip(task=task)
        else:
            WorkflowEventService.task_skip_no_performers_event(task)
            AuditEventService.task_skip_no_performers(task=task)
        if is_returned and task.parents:
            task.status = TaskStatus.PENDING
            task.save(update_fields=['status'])
            self._start_prev_tasks(task)
            # No parent is restarted or set pending: their other branch
            # is in progress, a pending task would be started
            # by the next tasks
            if not self._get_parent_tasks(task).exclude(
                status__in=(TaskStatus.COMPLETED, TaskStatus.SKIPPED),
            ).exists():
                task.status = TaskStatus.SKIPPED
                task.save(update_fields=['status'])
        else:
            task.status = TaskStatus.SKIPPED
            task.save(update_fields=['status'])
            # On return the next tasks are started by
            # "_return_workflow_to_task" after the end workflow actions
            if not is_returned:
                self._start_next_tasks(parent_task=task)

    def _execute_skip_conditions(
        self,
        task: Task,
    ) -> Optional[Callable]:

        """ Return the action of passed skip conditions:
            end workflow has priority over skip task """

        skip_task_condition_passed = False
        for condition in task.conditions.skip_task():
            condition_passed = ConditionCheckService.check(
                condition=condition,
                workflow_id=task.workflow_id,
            )
            if condition_passed:
                if condition.action == ConditionAction.END_WORKFLOW:
                    return self.end_process
                if condition.action == ConditionAction.SKIP_TASK:
                    skip_task_condition_passed = True
        if skip_task_condition_passed:
            return self.skip_task
        return None

    def execute_conditions(
        self,
        task: Task,
    ) -> Tuple[Optional[Callable], bool]:

        """ Return pair:
            - method : condition action
            - marker, that indicates if method selected by condition

            Returns the action with the highest priority. Priority order:
                1. End workflow
                2. Skip task
                3. Start task
        """

        start_condition_passed = False
        start_condition_exists = False
        for condition in task.conditions.start_task():
            start_condition_passed = ConditionCheckService.check(
                condition=condition,
                workflow_id=task.workflow_id,
            )
            start_condition_exists = True

        if not start_condition_exists:
            # If there is no start condition,
            # the task is started immediately
            # - check skip conditions before start.
            skip_action = self._execute_skip_conditions(task)
            if skip_action:
                return skip_action, True
            return self.start_task, False
        if start_condition_passed:
            # Start task condition passed
            # - check skip conditions before start
            skip_action = self._execute_skip_conditions(task)
            if skip_action:
                return skip_action, True
            return self.start_task, False
        # Start task condition not passed - task continues to wait
        return None, False

    def _task_is_skipped(
        self,
        task: Task,
        performers_users: List[dict],
        is_returned: bool,
    ) -> bool:

        """ Return True if the task must be skipped instead of started:
            "skip on return" on return, no performers
            or the "skip for starter" rule """

        if is_returned and task.skip_on_return:
            return True

        if not performers_users:
            return True

        if (  # noqa: SIM103
            task.skip_for_starter
            and not self.workflow.is_external
            and self._is_task_skipped_for_starter(
                task=task,
                performers_user_ids={user['id'] for user in performers_users},
            )
        ):
            return True
        return False

    def _resolve_start_action(
        self,
        task: Task,
        action_method: Callable,
        by_condition: bool,
        is_returned: bool = False,
    ) -> Tuple[Callable, dict]:

        """ Return the action to run and its kwargs.
            For "start_task" prepare the task and replace the action
            with "skip_task" if the task must be skipped instead
            of started (see "_task_is_skipped") """

        if action_method.__name__ != ConditionAction.START_TASK:
            return action_method, {'by_condition': by_condition}

        self._prepare_task_fields(task)
        performers_users = self._prepare_task_performers(task)
        if self._task_is_skipped(
            task=task,
            performers_users=performers_users,
            is_returned=is_returned,
        ):
            return self.skip_task, {
                'by_condition': False,
                'performers': bool(performers_users),
                'task_prepared': True,
            }
        return action_method, {'by_condition': by_condition}

    def start_workflow(self):

        """ Fill first tasks with kickoff values, write run events,
            start the first tasks and send the started webhook """

        # Duplicate start task code, need for workflow_run_event
        tasks = self.workflow.tasks.filter(parents=[])
        for task in tasks:
            task_service = TaskService(instance=task, user=self.user)
            fields_values = self.workflow.get_kickoff_fields_markdown_values()

            task_service.insert_fields_values(fields_values=fields_values)

        WorkflowEventService.workflow_run_event(
            workflow=self.workflow,
            user=self.user,
        )
        AuditEventService.workflow_run(
            user=self.user,
            auth_type=self.auth_type,
            workflow=self.workflow,
        )
        if self.workflow.ancestor_task:
            WorkflowEventService.sub_workflow_run_event(
                workflow=self.workflow.ancestor_task.workflow,
                sub_workflow=self.workflow,
                user=self.user,
            )
            AuditEventService.sub_workflow_run(
                user=self.user,
                auth_type=self.auth_type,
                sub_workflow=self.workflow,
            )
        self._start_next_tasks()
        self.check_delay_workflow()
        if WebHook.objects.on_account(
            self.account.id,
        ).wf_started().exists():
            send_workflow_started_webhook.delay(
                user_id=self.user.id,
                account_id=self.account.id,
                payload=self.workflow.webhook_payload(),
            )

    def continue_workflow(self, task: Task, is_returned: bool = False):

        """ Set the workflow running, sync permissions
            and activate the task """

        if not self.workflow.is_running:
            self.workflow.status = WorkflowStatus.RUNNING
            self.workflow.save(update_fields=['status'])
        # Align all PERFORMER / PERFORMER_GROUP sources with TaskPerformer
        # (do not stamp group members as PERFORMER:task.id).
        WorkflowPermissionService(
            self.workflow,
        ).sync_performer_sources()
        schedule_sync_workflow_attachment_permissions(self.workflow.id)
        self.continue_task(task=task, is_returned=is_returned)

    def continue_task(self, task: Task, is_returned: bool = False):

        """ Continue start task after run or workflow delay """

        if is_returned and task.is_completed:
            self._send_task_deleted(task)
        task_start_event_already_exist = (
            not is_returned and bool(task.date_started)
        )
        self._end_delay_task(task)
        task_service = TaskService(
            instance=task,
            user=self.user,
        )
        task_service.partial_update(
            is_urgent=self.workflow.is_urgent,
            date_completed=None,
            status=TaskStatus.ACTIVE,
            date_started=timezone.now(),
            force_save=True,
        )
        task_service.set_due_date_from_template()
        self._reset_performers_completion(task)
        if self._is_skipped_for_starter_on_start(task):
            self.skip_task(
                task=task,
                is_returned=is_returned,
                task_prepared=True,
            )
            return

        # if task force snoozed then start task event already exists
        # but if task returned then
        if not task_start_event_already_exist:
            WorkflowEventService.task_started_event(task)
            AuditEventService.task_start(task=task)

        # Skip any "onboarding" workflow with a template
        skip_sending_notification = (
            not self.workflow.is_legacy_template
            and self.workflow.template.is_onboarding
        )
        if not skip_sending_notification:
            incompleted_users = self._get_incompleted_performers_users(task)
            notification_recipients = [
                (
                    user['id'],
                    user['email'],
                    user['is_new_tasks_subscriber'],
                )
                for user in incompleted_users
                if user['is_new_tasks_subscriber']
            ]
            ws_recipients = [
                (
                    user['id'],
                    user['email'],
                    user['is_new_tasks_subscriber'],
                )
                for user in incompleted_users
                if user['type'] == UserType.USER
            ]
            wf_starter = self.workflow.workflow_starter
            if (
                len(task.parents) == 0
                and not is_returned
                and not self.workflow.is_external
                and (wf_starter.id, wf_starter.email, True)
                    in notification_recipients
            ):
                # Don't sent email and push for a workflow starter
                # on first tasks
                notification_recipients.remove(
                    (wf_starter.id, wf_starter.email, True),
                )

            task_data = None
            if notification_recipients:
                task_data = task.get_data_for_list()
                send_new_task_notification.delay(
                    logging=self.account.log_api_requests,
                    account_id=self.account.id,
                    recipients=notification_recipients,
                    task_id=task.id,
                    task_name=task.name,
                    task_data=task_data,
                    task_description=task.description,
                    workflow_name=self.workflow.name,
                    template_name=self.workflow.get_template_name(),
                    workflow_starter_name=(
                        None if self.workflow.is_external else wf_starter.name
                    ),
                    workflow_starter_photo=(
                        None if self.workflow.is_external else wf_starter.photo
                    ),
                    due_date_timestamp=(
                        task.due_date.timestamp() if task.due_date else None
                    ),
                    logo_lg=task.account.logo_lg,
                    is_returned=is_returned,
                )
            if ws_recipients:
                send_new_task_websocket.delay(
                    logging=self.account.log_api_requests,
                    task_id=task.id,
                    recipients=ws_recipients,
                    account_id=self.account.id,
                    task_data=task_data or task.get_data_for_list(),
                )

        for task_id in self.workflow.tasks.filter(
            parents__contains=[task.api_name],
        ).only_ids():
            GuestJWTAuthService.delete_task_guest_cache(
                task_id=task_id,
            )
        if not is_returned:
            self._start_next_tasks()

    def _reset_performers_completion(self, task: Task):

        """ Reset performers completion of the task and the tasks
            after it, delete the group users performers """

        performers_qst = (
            TaskPerformer.objects
            .by_workflow(self.workflow.id)
            .with_tasks_after(task)
        )
        (
            performers_qst
            .type_user_or_group()
            .update(is_completed=False, date_completed=None)
        )
        performers_qst.type_group_user().delete()

    def _is_skipped_for_starter_on_start(self, task: Task) -> bool:

        """ Complete the shares waived for the starter and return True
            if the started task has nobody else to wait for:
            "skip for starter" skips it """

        if not task.skip_for_starter:
            return False
        self._complete_task_for_starter(task=task)
        return (
            not self.workflow.is_external
            and task.require_completion_by_all
            and task.can_be_completed()
        )

    def _get_parent_tasks(self, task: Task):

        """ Return the task parents in the current workflow """

        return Task.objects.filter(
            api_name__in=task.parents,
            workflow_id=self.workflow.id,
        )

    def _active_descendant_exist(
        self,
        task: Task,
    ) -> bool:

        """ Return True if any task after the passed one is active
            or delayed, except the tasks the workflow is returned from """

        query = GetActiveDescendantQuery(
            workflow_id=self.workflow.id,
            task_api_name=task.api_name,
            revert_from_tasks_ids=self._revert_from_tasks_ids,
        )
        return RawSqlExecutor.exists(*query.get_sql())

    def _get_return_to_parent_tasks(self, child_task: Task) -> List[Task]:

        """ Return the parent tasks the return can go to:
            without active descendants, their other branch
            is not in progress """

        return [
            task for task in self._get_parent_tasks(child_task)
            if not self._active_descendant_exist(task)
        ]

    def _reset_not_started_task(self, task: Task):

        """ Set the task with not passed start condition pending
            and continue the return to its parent tasks """

        self._reset_delay(task)
        self._reset_task_to_pending(task)
        self._deactivate_task(parent_task=task)
        if task.parents:
            self._start_prev_tasks(task)

    def _start_prev_tasks(
        self,
        child_task: Task,
    ):

        """ Run condition actions of the parent tasks in return mode. """

        return_to_tasks = self._get_return_to_parent_tasks(child_task)
        actions, not_started_tasks = self._get_return_actions(return_to_tasks)
        for task in not_started_tasks:
            if task.id in self._returned_tasks_ids:
                continue
            self._reset_not_started_task(task)
        self._run_return_actions(actions)

    def _start_next_tasks(
        self,
        parent_task: Optional[Task] = None,
    ):

        """ Run the action of the first pending task whose conditions
            allow it, or end the workflow when nothing is left:
            by the completed parent task or force if there is none """

        by_complete_task = bool(parent_task and parent_task.is_completed)
        if self.workflow.tasks.pending().exists():
            for task in self.workflow.tasks.pending():
                action_method, by_condition = self.execute_conditions(task)
                if action_method:
                    action_method, action_kwargs = self._resolve_start_action(
                        task=task,
                        action_method=action_method,
                        by_condition=by_condition,
                    )
                    action_method(
                        task=task,
                        by_complete_task=by_complete_task,
                        **action_kwargs,
                    )
                    # Since the task status has changed,
                    # the next task in the cycle may have an outdated status.
                    # Next tasks runs in action_method
                    break
        else:  # noqa: PLR5501
            if not self.workflow.tasks.apd_status().exists():
                if by_complete_task:
                    self.end_process(task=parent_task, by_complete_task=True)
                else:
                    self.force_complete_workflow()

    def _get_return_actions(
        self,
        tasks: Iterable[Task],
    ) -> Tuple[List[Tuple[Callable, Task, dict]], List[Task]]:

        """ Return pair:
            - condition actions of the tasks in return mode, ordered as
              started tasks, skipped tasks (by condition or
              by "_task_is_skipped"), end workflow
            - the tasks whose start condition is not passed

            The tasks to start are prepared and checked for skip
            by "_resolve_start_action" """

        end_actions = []
        start_actions = []
        skip_actions = []
        not_started_tasks = []
        for task in tasks:
            action_method, by_condition = self.execute_conditions(task)
            if action_method is None:
                not_started_tasks.append(task)
            else:
                action_method, action_kwargs = self._resolve_start_action(
                    task=task,
                    action_method=action_method,
                    by_condition=by_condition,
                    is_returned=True,
                )
                action = (action_method, task, action_kwargs)
                if action_method.__name__ == ConditionAction.END_WORKFLOW:
                    end_actions.append(action)
                elif action_method.__name__ == ConditionAction.SKIP_TASK:
                    skip_actions.append(action)
                else:
                    start_actions.append(action)
        return start_actions + skip_actions + end_actions, not_started_tasks

    def _run_return_actions(
        self,
        actions: Iterable[Tuple[Callable, Task, dict]],
    ):

        """ Run the actions in return mode. Each task is processed
            once per return, the rest is not run once the workflow
            is completed """

        for action_method, task, action_kwargs in actions:
            if task.id in self._returned_tasks_ids:
                continue
            self._returned_tasks_ids.add(task.id)
            action_method(task=task, is_returned=True, **action_kwargs)
            if self.workflow.is_completed:
                break

    def update_tasks_status(self):

        """ Re-evaluate conditions of not finished tasks and
            start, resume, complete or skip them accordingly """

        for task in self.workflow.tasks.apd_status():
            action_method, _ = self.execute_conditions(task)
            if action_method is not None:
                if task.is_pending:
                    action_method, action_kwargs = self._resolve_start_action(
                        task=task,
                        action_method=action_method,
                        by_condition=False,
                    )
                    action_method(task=task, **action_kwargs)
                elif task.is_active or task.is_delayed:
                    if action_method.__name__ == ConditionAction.START_TASK:
                        if task.is_delayed:
                            delay = task.get_active_delay()
                            if not delay or (delay and delay.is_expired):
                                self.resume_task(task)
                        if task.is_active and task.can_be_completed():
                            self.complete_task(task=task)
                    else:
                        action_method(task=task)
            if self.workflow.is_completed:
                break

        if (
            not self.workflow.is_completed
            and not self.workflow.tasks.apd_status().exists()
        ):
            self._complete_workflow()

    def _start_delay_task(self, task: Task, delay: Delay):

        """ Set the task delayed and start the delay countdown """

        task.status = TaskStatus.DELAYED
        task.save(update_fields=['status'])
        delay.start_date = timezone.now()
        delay.save(update_fields=['start_date'])
        WorkflowEventService.task_delay_event(
            user=self.user,
            task=task,
            delay=delay,
        )
        AuditEventService.task_delay(task=task)

    def _create_delay_task(
        self,
        task: Task,
        duration: timedelta,
        start_date: datetime,
    ) -> Delay:

        task.status = TaskStatus.DELAYED
        task.save(update_fields=['status'])
        delay = task.get_active_delay()

        if delay:
            delay.directly_status = DirectlyStatus.CREATED
            delay.duration = duration
            delay.start_date = start_date
            delay.save(
                update_fields=[
                    'duration',
                    'start_date',
                    'directly_status',
                ],
            )
        else:
            delay = Delay.objects.create(
                task=task,
                duration=duration,
                start_date=start_date,
                directly_status=DirectlyStatus.CREATED,
                workflow=self.workflow,
            )
        return delay

    def _end_delay_task(
        self,
        task: Task,
        delay: Optional[Delay] = None,
    ):

        delay = delay or task.get_active_delay()
        if delay:
            delay.end_date = timezone.now()
            delay.save(update_fields=['end_date'])

    def _reset_delay(self, task: Task):
        if task.is_delayed:
            delay = task.get_active_delay()
            if delay:
                if delay.directly_status == DirectlyStatus.NO_STATUS:
                    # Reset delay from template
                    delay.estimated_end_date = None
                    delay.start_date = None
                    delay.end_date = None
                    delay.save()
                else:
                    # Reset directly created delay
                    self._end_delay_task(task=task, delay=delay)
        else:
            # Reset delay from template
            task.delay_set.filter(
                directly_status=DirectlyStatus.NO_STATUS,
            ).update(
                start_date=None,
                end_date=None,
                estimated_end_date=None,
            )

    def _complete_task_for_starter(
        self,
        task: Task,
    ) -> Set[UserModel]:

        """Complete waived shares and return their users."""

        if not (
            task.skip_for_starter
            and not self.workflow.is_external
            and task.require_completion_by_all
        ):
            return set()

        waived_users = self._get_starter_completion_users(task=task)

        # The starter may have completed their share before delegation.
        for user in waived_users:
            self._complete_performers_for_user(task=task, user=user)
        return waived_users

    def _get_starter_completion_users(self, task: Task) -> Set[UserModel]:

        """Get notification recipients before completing waived shares."""

        starter_id = self.workflow.workflow_starter_id
        substitute_group_ids = (
            TaskPerformer.objects
            .by_task(task_id=task.id)
            .type_group()
            .exclude_directly_deleted()
            .filter(
                group__users=starter_id,
                group__type=UserGroupType.PERSONAL,
                group__is_deleted=False,
            )
            .values_list('group_id', flat=True)
        )
        vacations = (
            UserVacation.objects
            .sick_leave_or_vacation()
            .filter(substitute_group_id__in=substitute_group_ids)
            .select_related('user')
        )
        return {
            self.workflow.workflow_starter,
            *(vacation.user for vacation in vacations),
        }

    def _is_task_skipped_for_starter(
        self,
        task: Task,
        performers_user_ids: Set[int],
    ) -> bool:

        """ The starter is a performer and there is nobody else
            to wait for: "skip for starter" skips the whole task.
            With RCBA and other performers, complete only the shares
            waived for the starter and the employees they substitute for
            (see "_complete_task_for_starter"). """

        starter_id = self.workflow.workflow_starter_id
        if starter_id not in performers_user_ids:
            return False
        return (
            not task.require_completion_by_all
            or performers_user_ids == {starter_id}
        )

    def skip_delegated_task_for_starter(
        self,
        task: Task,
        absent_user: Optional[UserModel] = None,
    ) -> bool:

        """ Apply "skip for starter" to an active or delayed task
            that the workflow starter got after the task start,
            e.g. as a vacation substitute. absent_user is the employee
            who is absent, not the substitute receiving the task.

            Example: Ivan is absent and starter Peter substitutes for
            him. With "require completion by all", waive Ivan's and
            Peter's shares, but keep waiting for independent Anna.
            If only Peter remains after excluding Ivan, skip the task.

            Returns True if the task is skipped """

        if not task.skip_for_starter:
            return False
        performers_users = self._get_all_performers_users(task=task)
        performers_user_ids = {user['id'] for user in performers_users}
        starter_id = self.workflow.workflow_starter_id
        if starter_id not in performers_user_ids:
            return False
        if absent_user:
            performers_user_ids.discard(absent_user.id)
        if not self._is_task_skipped_for_starter(
            task=task,
            performers_user_ids=performers_user_ids,
        ):
            waived_users = self._complete_task_for_starter(task=task)
            if absent_user and absent_user not in waived_users:
                self._complete_performers_for_user(
                    task=task,
                    user=absent_user,
                )
                waived_users.add(absent_user)
            self._send_waived_task_websocket(
                task=task,
                performers_users=performers_users,
                waived_user_ids={user.id for user in waived_users},
            )
            if task.is_active and task.can_be_completed():
                self.complete_task(task=task)
                self.check_delay_workflow()
            return False

        self._end_delay_task(task)
        self._send_task_deleted(task=task)
        self.skip_task(task=task, is_returned=False, task_prepared=True)
        self.check_delay_workflow()
        return True

    @staticmethod
    def _send_waived_task_websocket(
        task: Task,
        performers_users: List[dict],
        waived_user_ids: Set[int],
    ):
        """Remove auto-completed shares from users' task lists/counters.

        Use the performer snapshot taken before completion to avoid
        notifying users whose shares were already completed.
        """

        recipients = [
            (user['id'], user['email'])
            for user in performers_users
            if user['id'] in waived_user_ids
            and user['type'] == UserType.USER
            and not user['is_completed']
        ]
        if recipients:
            send_task_completed_websocket.delay(
                task_id=task.id,
                recipients=recipients,
                account_id=task.account_id,
            )

    def _prepare_task_fields(self, task: Task):

        task_service = TaskService(
            instance=task,
            user=self.user or self.workflow.account.get_owner(),
        )
        fields_values = self.workflow.get_fields_markdown_values()
        task_service.insert_fields_values(fields_values=fields_values)

    def _prepare_task_performers(self, task: Task) -> List[dict]:

        """ Restore performers, reassign restricted permissions
            and return the task performers users """

        task.update_performers(restore_performers=True)
        reassign_restricted_permissions_for_task(
            task=task,
            user=self.user or task.account.get_owner(),
        )
        return self._get_all_performers_users(task)

    def start_task(
        self,
        task: Task,
        is_returned: bool = False,
        **kwargs,
    ):

        """ Activate the task, on forward run delay it
            if it has an active delay. The task is already prepared
            and must be started: "_resolve_start_action" decides
            whether it is skipped instead """

        if is_returned:
            self.continue_workflow(task=task, is_returned=is_returned)
        else:
            delay = task.get_active_delay()
            if delay:
                self._start_delay_task(task=task, delay=delay)
                self._start_next_tasks()
            else:
                self.continue_workflow(task=task, is_returned=is_returned)

    def complete_task(self, task: Task):

        """ Complete workflow task if it <= current task
            Only for current task run complete actions """

        current_date = timezone.now()
        update_fields = {
            'status': TaskStatus.COMPLETED,
            'date_completed': current_date,
            'date_started': task.date_started or current_date,
        }
        task_service = TaskService(
            instance=task,
            is_superuser=self.is_superuser,
            auth_type=self.auth_type,
            user=self.user,
        )
        task_service.partial_update(**update_fields, force_save=True)
        # Not include guests
        incompleted_users = self._get_incompleted_performers_users(task=task)
        ws_recipients = [
            (user['id'], user['email']) for user in incompleted_users
            if user['type'] == UserType.USER
        ]
        notification_recipients = [
            (user['id'], user['email']) for user in incompleted_users
            if (
                user['id'] != self.user.id and
                user['is_complete_tasks_subscriber'] is True
            )
        ]
        send_task_completed_websocket.delay(
            task_id=task.id,
            recipients=ws_recipients,
            account_id=task.account_id,
        )
        if notification_recipients:
            send_task_completed_notification.delay(
                logging=self.account.log_api_requests,
                author_id=self.user.id,
                account_id=task.account_id,
                recipients=notification_recipients,
                task_id=task.id,
                logo_lg=task.account.logo_lg,
            )
        (
            TaskPerformer.objects
            .by_task(task.id)
            .exclude_directly_deleted()
            .not_completed()
            .update(
                date_completed=timezone.now(),
                is_completed=True,
            )
        )
        self._start_next_tasks(parent_task=task)
        if (
            WebHook.objects
            .on_account(self.account.id)
            .task_completed().exists()
        ):
            send_task_completed_webhook.delay(
                user_id=self.user.id,
                account_id=self.account.id,
                payload=task.webhook_payload(),
            )

    def _get_performers_for_user(
        self,
        task: Task,
        user: Optional[UserModel] = None,
    ) -> Optional[List[TaskPerformer]]:

        """ Return the task performers of the user (directly or via group),
            None if there are none. Raise if any is already completed """

        user = user or self.user
        performers = list(
            TaskPerformer.objects
            .by_task(task.id)
            .by_user_or_group(user.id)
            .exclude_directly_deleted()
            .select_related('group'),
        )
        task_performers = []
        for performer in performers:
            if performer.is_completed:
                raise exceptions.UserAlreadyCompleteTask
            task_performers.append(performer)
        if not task_performers:
            return None
        return task_performers

    def _complete_performers_for_user(
        self,
        task: Task,
        task_performers: Optional[Iterable[TaskPerformer]] = None,
        user: Optional[UserModel] = None,
    ):

        """ Mark the user performers as completed. For RCBA group
            performers record the user completion separately """

        user = user or self.user
        if task_performers is None:
            try:
                task_performers = self._get_performers_for_user(
                    task=task,
                    user=user,
                )
            except exceptions.UserAlreadyCompleteTask:
                return
        if not task_performers:
            return
        task_performers = list(task_performers)
        now = timezone.now()
        for performer in task_performers:
            if performer.type_group:
                if task.require_completion_by_all:
                    TaskPerformer.objects.get_or_create(
                        user_id=user.id,
                        task_id=task.id,
                        type=PerformerType.GROUP_USER,
                        defaults={
                            'date_completed': now,
                            'is_completed': True,
                        },
                    )
                elif not performer.is_completed:
                    performer.date_completed = now
                    performer.is_completed = True
                    performer.save(
                        update_fields=('date_completed', 'is_completed'),
                    )
            elif not performer.is_completed:
                performer.date_completed = now
                performer.is_completed = True
                performer.save(
                    update_fields=('date_completed', 'is_completed'),
                )

        # Complete this user's shares before following delegation links:
        # completed performers also stop circular substitutions.
        for performer in task_performers:
            if (
                performer.type_group
                and performer.group.type == UserGroupType.PERSONAL
            ):
                vacations = (
                    performer.group.vacation_owners
                    .sick_leave_or_vacation()
                    .select_related('user')
                )
                for vacation in vacations:
                    self._complete_performers_for_user(
                        task=task,
                        user=vacation.user,
                    )

    def complete_task_for_user(
        self,
        task: Task,
        fields_values: Optional[dict] = None,
    ):

        """ Validate and save the output fields, then complete the task
            for the current user or fully if it can be completed  """

        if self.workflow.is_delayed:
            raise exceptions.CompleteDelayedWorkflow
        if self.workflow.is_completed:
            raise exceptions.CompleteCompletedWorkflow
        if not task.is_active:
            raise exceptions.CompleteInactiveTask

        task_performers = self._get_performers_for_user(task)
        if task_performers is None and not self.user.is_account_owner:
            raise exceptions.UserNotPerformer

        if not task.checklists_completed:
            raise exceptions.ChecklistIncompleted
        if task.sub_workflows.running().exists():
            raise exceptions.SubWorkflowsIncompleted

        fields_values = fields_values or {}
        with transaction.atomic():
            fields = (
                TaskField.objects
                .filter(
                    Q(fieldset__task=task) | Q(task=task),
                    api_name__in=fields_values,
                )
            )
            fieldsets_ids = set()
            for field in fields:
                if field.fieldset_id:
                    fieldsets_ids.add(field.fieldset_id)
                service = TaskFieldService(
                    user=self.user,
                    instance=field,
                    is_superuser=self.is_superuser,
                    auth_type=self.auth_type,
                )
                service.partial_update(
                    value=fields_values.get(field.api_name),
                    force_save=True,
                )
            if fieldsets_ids:
                fieldsets = FieldSet.objects.filter(id__in=fieldsets_ids)
                for fieldset in fieldsets:
                    service = FieldSetService(
                        user=self.user,
                        instance=fieldset,
                        is_superuser=self.is_superuser,
                        auth_type=self.auth_type,
                    )
                    service.validate_rules()
            AnalyticService.task_completed(
                user=self.user,
                is_superuser=self.is_superuser,
                auth_type=self.auth_type,
                workflow=self.workflow,
                task=task,
            )
            # Need run after save completed task (and performers)
            # and before start next tasks
            WorkflowEventService.task_complete_event(
                task=task,
                user=self.user,
            )
            AuditEventService.task_complete(
                user=self.user,
                auth_type=self.auth_type,
                task=task,
            )
            if task_performers:
                if task.can_be_completed(by_user=self.user):
                    self.complete_task(task=task)
                else:
                    self._complete_performers_for_user(
                        task=task,
                        task_performers=task_performers,
                    )
                    if not self.user.is_guest:
                        # Websocket notification
                        send_task_completed_websocket.delay(
                            task_id=task.id,
                            recipients=[(self.user.id, self.user.email)],
                            account_id=task.account_id,
                        )
                    # A substitute may also complete the absent user's share.
                    if task.can_be_completed():
                        self.complete_task(task=task)
            elif self.user.is_account_owner:
                # account owner force completion
                # not complete performers, but send ws remove task
                self.complete_task(task=task)
        return task

    def _prev_revert_is_possible(
        self,
        task: Task,
        revert_results: Dict[int, bool],
        root_tasks: List[Task],
        blocked_tasks: List[Task],
        not_started_tasks: List[Task],
    ) -> bool:

        """ Return True if the return from the skipped or not started
            task to its parent tasks starts any task, as in
            "_start_prev_tasks" """

        return_to_tasks = self._get_return_to_parent_tasks(task)
        if not return_to_tasks:
            if task.parents:
                blocked_tasks.append(task)
            root_tasks.append(task)
            return False
        return self._revert_is_possible(
            revert_to_tasks=return_to_tasks,
            revert_results=revert_results,
            root_tasks=root_tasks,
            blocked_tasks=blocked_tasks,
            not_started_tasks=not_started_tasks,
        )

    def _revert_is_possible(
        self,
        revert_to_tasks: List[Task],
        revert_results: Dict[int, bool],
        root_tasks: List[Task],
        blocked_tasks: List[Task],
        not_started_tasks: List[Task],
    ) -> bool:

        """ Return True if the return to any of the tasks starts a task
            or ends the workflow. The actions are resolved by the return
            methods, the result of each task is saved
            into "revert_results". Collect:
            - "root_tasks": skipped or not started tasks without
              parent tasks to return to
            - "blocked_tasks": the tasks whose parents all have
              active descendants
            - "not_started_tasks": the tasks with not passed start
              condition and no started task before them: they stay
              pending and are never started
            The checked tasks are changed in the database: call it only
            inside a rolled back transaction """

        actions, tasks_not_started = self._get_return_actions(
            [
                task for task in revert_to_tasks
                if task.id not in revert_results
            ],
        )
        prev_kwargs = {
            'revert_results': revert_results,
            'root_tasks': root_tasks,
            'blocked_tasks': blocked_tasks,
            'not_started_tasks': not_started_tasks,
        }
        for action_method, task, _ in actions:
            action_name = action_method.__name__
            is_started = action_name == ConditionAction.END_WORKFLOW
            if action_name == ConditionAction.START_TASK:
                if task.skip_for_starter:
                    # "continue_task" checks the activated task
                    # with reset performers completion
                    task.status = TaskStatus.ACTIVE
                    task.save(update_fields=['status'])
                    self._reset_performers_completion(task)
                is_started = not self._is_skipped_for_starter_on_start(task)
            if is_started:
                revert_results[task.id] = True
            else:
                revert_results[task.id] = self._prev_revert_is_possible(
                    task=task,
                    **prev_kwargs,
                )
        for task in tasks_not_started:
            revert_results[task.id] = self._prev_revert_is_possible(
                task=task,
                **prev_kwargs,
            )
            if not revert_results[task.id]:
                not_started_tasks.append(task)
        return any(revert_results[task.id] for task in revert_to_tasks)

    def _validate_revert_is_possible(
        self,
        revert_to_tasks: List[Task],
        revert_from_tasks: List[Task],
    ):

        """ Raise the reason error if the return does not start any task
            or leaves a not started task pending with nothing to start it.
            The check runs the return methods, which prepare the tasks
            fields and performers: the changes are rolled back, the methods
            must not have side effects outside the database
            without "transaction.on_commit" """

        if not revert_to_tasks:
            raise exceptions.FirstTaskCannotBeReverted

        revert_results = {}
        root_tasks = []
        blocked_tasks = []
        not_started_tasks = []
        self._revert_from_tasks_ids = [e.id for e in revert_from_tasks]
        try:
            with transaction.atomic():
                revert_is_possible = self._revert_is_possible(
                    revert_to_tasks=revert_to_tasks,
                    revert_results=revert_results,
                    root_tasks=root_tasks,
                    blocked_tasks=blocked_tasks,
                    not_started_tasks=not_started_tasks,
                )
                transaction.set_rollback(True)
        finally:
            self._revert_from_tasks_ids = None
        for revert_to_task in revert_to_tasks:
            revert_to_task.refresh_from_db()

        if not_started_tasks:
            raise exceptions.RevertToSkippedTask(
                messages.MSG_PW_0097(not_started_tasks[0].name),
            )
        if revert_is_possible:
            return
        if root_tasks and all(
            root_task.skip_on_return and not root_task.parents
            for root_task in root_tasks
        ):
            raise exceptions.RevertToSkippedTask(
                messages.MSG_PW_0092(root_tasks[0].name),
            )
        root_tasks_ids = {task.id for task in root_tasks}
        if any(task.id not in root_tasks_ids for task in revert_to_tasks):
            raise exceptions.RevertToSkippedTask(
                messages.MSG_PW_0080(revert_to_tasks[0].name),
            )
        if blocked_tasks:
            raise exceptions.RevertToSkippedTask(
                messages.MSG_PW_0096(blocked_tasks[0].name),
            )
        raise exceptions.RevertToSkippedTask(
            messages.MSG_PW_0079(revert_to_tasks[0].name),
        )

    def _send_task_deleted(self, task: Task):

        """ Notify the task performers that the task is removed
            from their task list """

        task_data = task.get_data_for_list()
        query = GetTaskPerformersQuery(
            task_id=task.id,
            is_completed=False if not task.is_completed else None,
            user_type=UserType.USER,
        )
        users = list(RawSqlExecutor.fetch(*query.get_sql()))
        recipients = [(user['id'], user['email']) for user in users]
        if recipients:
            send_task_deleted_notification.delay(
                task_id=task.id,
                recipients=recipients,
                account_id=task.account_id,
                task_data=task_data,
            )

    def _reset_task_to_pending(self, task: Task):

        """ Notify performers that the started task is removed,
            set it pending and reset performers completion """

        if (
            task.is_active
            or task.is_completed
            or task.is_delayed
        ):
            self._send_task_deleted(task)
        task.date_started = None
        task.date_completed = None
        task.status = TaskStatus.PENDING
        task.save(
            update_fields=[
                'date_started',
                'date_completed',
                'status',
            ],
        )
        (
            TaskPerformer.objects
            .filter(task=task)
            .exclude_directly_deleted()
            .update(is_completed=False, date_completed=None)
        )

    def _deactivate_task(self, parent_task: Task):

        """ Recursively return started child tasks to pending,
            reset their delays and performers completion """

        dependent_tasks = Task.objects.filter(
            workflow=self.workflow,
            parents__contains=[parent_task.api_name],
        ).exclude(status=TaskStatus.PENDING)
        deactivated_tasks = []
        for task in dependent_tasks:
            action_method, _ = self.execute_conditions(task)
            if action_method is None:
                # Start task condition not completed
                self._reset_delay(task)
                self._reset_task_to_pending(task)
                deactivated_tasks.append(task)
            elif action_method.__name__ == ConditionAction.SKIP_TASK:
                # Child tasks can be active
                # because they are started after the parent task is skipped.
                deactivated_tasks.append(task)
        for task in deactivated_tasks:
            self._deactivate_task(parent_task=task)

    def _return_workflow_to_task(
        self,
        revert_from_tasks: Iterable[Task],
        revert_to_tasks: Iterable[Task],
    ):

        """ Restart the target tasks in return mode, deactivate
            their child tasks and send task returned webhooks """

        if not self.workflow.is_running:
            self.workflow.date_completed = None
            self.workflow.status = WorkflowStatus.RUNNING
            self.workflow.save(update_fields=['status', 'date_completed'])
        self._revert_from_tasks_ids = [e.id for e in revert_from_tasks]
        self._returned_tasks_ids = set()
        webhooks = WebHook.objects.on_account(self.account.id).task_returned()
        try:
            for task in revert_from_tasks:
                self._reset_delay(task)
                self._reset_task_to_pending(task)

            actions, not_started_tasks = self._get_return_actions(
                revert_to_tasks,
            )
            for task in not_started_tasks:
                self._reset_not_started_task(task)
            self._run_return_actions(actions)

            if not self.workflow.is_completed:
                for revert_to_task in revert_to_tasks:
                    self._deactivate_task(parent_task=revert_to_task)
                self._start_next_tasks()

            self.check_delay_workflow()
            if webhooks.exists():
                for revert_from_task in revert_from_tasks:
                    revert_from_task.refresh_from_db()
                    send_task_returned_webhook.delay(
                        user_id=self.user.id,
                        account_id=self.account.id,
                        payload=revert_from_task.webhook_payload(),
                    )
        finally:
            self._revert_from_tasks_ids = None
            self._returned_tasks_ids = set()

    def revert(
        self,
        comment: str,
        revert_from_task: Task,
    ) -> None:

        """ Can only be applied to a running workflow """

        if self.user.is_guest:
            raise exceptions.PermissionDenied
        if not revert_from_task.is_active:
            raise exceptions.RevertInactiveTask
        if self.workflow.is_running:
            if revert_from_task.sub_workflows.running().exists():
                raise exceptions.BlockedBySubWorkflows
        elif self.workflow.is_delayed:
            raise exceptions.DelayedWorkflowCannotBeChanged
        elif self.workflow.is_completed:
            raise exceptions.CompletedWorkflowCannotBeChanged

        try:
            task_performers = self._get_performers_for_user(
                task=revert_from_task,
            )
        except exceptions.UserAlreadyCompleteTask as ex:
            raise exceptions.CompletedTaskCannotBeReturned from ex
        if not task_performers and not self.user.is_account_owner:
            raise exceptions.UserNotPerformer

        revert_from_tasks = [revert_from_task]
        revert_to_tasks = list(revert_from_task.get_revert_tasks())
        self._validate_revert_is_possible(
            revert_to_tasks=revert_to_tasks,
            revert_from_tasks=revert_from_tasks,
        )

        with transaction.atomic():
            # Need run after update revert_to_task task (and performers)
            # and before start prev task
            clear_comment = MarkdownService.clear(comment)
            for revert_to_task in revert_to_tasks:
                WorkflowEventService.task_revert_event(
                    task=revert_to_task,
                    user=self.user,
                    text=comment,
                    clear_text=clear_comment,
                )
                AuditEventService.task_revert(
                    user=self.user,
                    auth_type=self.auth_type,
                    task=revert_to_task,
                )
            AnalyticService.task_returned(
                user=self.user,
                task=revert_from_task,
                is_superuser=self.is_superuser,
                auth_type=self.auth_type,
            )
            self._return_workflow_to_task(
                revert_from_tasks=revert_from_tasks,
                revert_to_tasks=revert_to_tasks,
            )

    def return_to(self, revert_to_task: Optional[Task] = None):

        """ Return the whole workflow to a passed task
            from all active or delayed tasks """

        # validate revert to task
        if revert_to_task.is_pending:
            raise exceptions.ReturnToFutureTask
        action_method, _ = self.execute_conditions(revert_to_task)
        if (
            action_method is None  # Need different error text
            or action_method.__name__ == ConditionAction.SKIP_TASK
        ):
            raise exceptions.WorkflowActionServiceException(
                messages.MSG_PW_0079(revert_to_task.name),
            )
        if revert_to_task.skip_on_return:
            raise exceptions.RevertToSkippedTask(
                messages.MSG_PW_0093(revert_to_task.name),
            )

        # validate revert from tasks
        revert_from_tasks = list(self.workflow.tasks.active_or_delayed())
        if self.workflow.is_running:
            for revert_from_task in revert_from_tasks:
                if revert_from_task.sub_workflows.running().exists():
                    raise exceptions.BlockedBySubWorkflows

        with transaction.atomic():
            # Need run after update revert_to_task task (and performers)
            # and before start prev task
            WorkflowEventService.workflow_revert_event(
                task=revert_to_task,
                user=self.user,
            )
            AuditEventService.workflow_return(
                user=self.user,
                auth_type=self.auth_type,
                task=revert_to_task,
            )
            AnalyticService.workflow_returned(
                user=self.user,
                task=revert_to_task,
                workflow=self.workflow,
                is_superuser=self.is_superuser,
                auth_type=self.auth_type,
            )
            self._return_workflow_to_task(
                revert_from_tasks=revert_from_tasks,
                revert_to_tasks=(revert_to_task,),
            )
