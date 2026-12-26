from datetime import date
from typing import List, Optional, Set, Tuple

from django.contrib.auth import get_user_model
from django.db import transaction

from src.accounts.enums import AbsenceStatus, UserGroupType
from src.accounts.models import UserGroup, UserVacation
from src.accounts.serializers.user import UserWebsocketSerializer
from src.authentication.enums import AuthTokenType
from src.logs.events import AuditEventService
from src.notifications.tasks import (
    send_user_updated_notification,
    send_vacation_delegation_notification,
)
from src.permissions.enums import PermissionSource
from src.processes.enums import PerformerType, TaskStatus, WorkflowStatus
from src.processes.models.workflows.task import Task, TaskPerformer
from src.processes.models.workflows.workflow import Workflow
from src.processes.services.events import WorkflowEventService
from src.processes.services.workflow_action import WorkflowActionService
from src.processes.services.workflow_permissions import (
    WorkflowPermissionService,
)
from src.storage.tasks import schedule_sync_workflow_attachment_permissions

UserModel = get_user_model()

SUBSTITUTE_GROUP_PREFIX = 'Substitutes'


class VacationDelegationService:

    """Manage delegation for self.user, the absent employee.

    Task substitutes are the users in that employee's substitute group.
    request_user turns the vacation on or off: the employee, an admin,
    or nobody when a scheduled task or cleanup does it.
    """

    def __init__(
        self,
        user: 'UserModel',
        request_user: Optional['UserModel'] = None,
        auth_type: AuthTokenType.LITERALS = AuthTokenType.USER,
    ) -> None:
        self.user = user
        self.request_user = request_user
        self.auth_type = auth_type

    @classmethod
    def clear_substitute_groups(
        cls,
        user: 'UserModel',
        request_user: Optional['UserModel'] = None,
        auth_type: AuthTokenType.LITERALS = AuthTokenType.USER,
    ) -> None:
        """Remove user from all personal (vacation substitute)
        groups. If the group becomes empty after removal,
        auto-deactivate vacation for the group owner.

        request_user is whoever caused it: the vacation of the owner
        goes off in their request, and the journal names them.
        """
        with transaction.atomic():
            personal_groups = (
                UserGroup.include_personal
                .filter(
                    users=user,
                    type=UserGroupType.PERSONAL,
                )
                .prefetch_related('vacation_owners')
            )
            owners_to_deactivate = []
            for group in personal_groups:
                group.users.remove(user)
                if not group.users.exists():
                    owners_to_deactivate.extend(
                        [v.user for v in group.vacation_owners.all()],
                    )
            for owner in owners_to_deactivate:
                cls(
                    owner,
                    request_user=request_user,
                    auth_type=auth_type,
                ).deactivate()

    def _notify_substitutes(
        self,
        substitute_user_ids: List[int],
        task_ids: Set[int],
    ) -> None:
        """Send delegation notification to each substitute."""
        if not task_ids:
            return
        substitutes = (
            UserModel.objects
            .filter(id__in=substitute_user_ids)
            .only('id', 'email', 'first_name')
        )
        for sub in substitutes:
            send_vacation_delegation_notification.delay(
                user_id=sub.id,
                user_email=sub.email,
                user_first_name=sub.first_name,
                account_id=self.user.account_id,
                tasks_count=len(task_ids),
                vacation_owner_name=self.user.get_full_name(),
            )

    def activate(
        self,
        substitute_user_ids: List[int],
        absence_status: AbsenceStatus.LITERALS = AbsenceStatus.VACATION,
        vacation_start_date: Optional[date] = None,
        vacation_end_date: Optional[date] = None,
    ) -> 'UserModel':
        with transaction.atomic():
            vacation = (
                UserVacation.objects
                .filter(user=self.user)
                .select_related('substitute_group')
                .first()
            )

            is_update = bool(vacation and vacation.substitute_group_id)
            if is_update:
                task_ids = self._update_existing(
                    vacation=vacation,
                    substitute_user_ids=substitute_user_ids,
                    absence_status=absence_status,
                    vacation_start_date=vacation_start_date,
                    vacation_end_date=vacation_end_date,
                )
            else:
                task_ids = self._activate_new(
                    substitute_user_ids=substitute_user_ids,
                    absence_status=absence_status,
                    vacation_start_date=vacation_start_date,
                    vacation_end_date=vacation_end_date,
                )
            AuditEventService.vacation_activated(
                user=self.request_user,
                auth_type=self.auth_type,
                target=self.user,
                substitute_users=UserModel.objects.filter(
                    account_id=self.user.account_id,
                    id__in=substitute_user_ids,
                ),
                absence_status=absence_status,
                start_date=vacation_start_date,
                end_date=vacation_end_date,
                delegated_tasks_count=len(task_ids),
                is_update=is_update,
            )

        # Notify after transaction commits successfully.
        # If the transaction rolls back, the exception propagates
        # and this code is never reached.
        self._notify_substitutes(
            substitute_user_ids=substitute_user_ids,
            task_ids=task_ids,
        )
        send_user_updated_notification.delay(
            logging=self.user.account.log_api_requests,
            account_id=self.user.account_id,
            user_data=UserWebsocketSerializer(self.user).data,
        )

        return self.user

    def delegate_tasks(
        self,
        group: 'UserGroup',
        existing_task_ids: Optional[Set[int]] = None,
    ) -> Tuple[Set[int], Set[int]]:
        """Shared delegation logic: create group performers
        for user's direct tasks and regular group tasks.

        Returns (task_ids, wf_ids) — the full set of
        delegated task IDs and their workflow IDs. Tasks finished
        because the workflow starter became a performer
        are not included in task_ids.
        """
        task_ids = set(existing_task_ids or ())
        new_task_ids: Set[int] = set()
        wf_ids: Set[int] = set()

        # 1. Create group performers for user's direct tasks
        user_performers = list(
            TaskPerformer.objects
            .filter(
                user_id=self.user.id,
                type=PerformerType.USER,
                is_completed=False,
                task__status__in=[
                    TaskStatus.ACTIVE,
                    TaskStatus.DELAYED,
                ],
                task__workflow__status=WorkflowStatus.RUNNING,
            )
            .exclude_directly_deleted()
            .exclude(task_id__in=task_ids)
            .select_related('task'),
        )
        new_direct_task_ids = {p.task_id for p in user_performers}
        if new_direct_task_ids:
            TaskPerformer.objects.bulk_create(
                [
                    TaskPerformer(
                        task_id=tid,
                        type=PerformerType.GROUP,
                        group=group,
                    )
                    for tid in new_direct_task_ids
                ],
                ignore_conflicts=True,
            )
            task_ids |= new_direct_task_ids
            new_task_ids |= new_direct_task_ids
            wf_ids |= {p.task.workflow_id for p in user_performers}
            for p in user_performers:
                WorkflowEventService.task_delegation_event(
                    task=p.task,
                    user=self.user,
                    substitute_group=group,
                )
                AuditEventService.task_delegation(
                    task=p.task,
                    target=self.user,
                    substitute_group=group,
                )

        # 2. Create group performers for user's regular
        # group tasks
        user_group_ids = list(
            self.user.user_groups
            .filter(type=UserGroupType.REGULAR)
            .values_list('id', flat=True),
        )
        if user_group_ids:
            new_group_task_ids = set(
                TaskPerformer.objects
                .filter(
                    group_id__in=user_group_ids,
                    type=PerformerType.GROUP,
                    is_completed=False,
                    task__status__in=[
                        TaskStatus.ACTIVE,
                        TaskStatus.DELAYED,
                    ],
                    task__workflow__status=(
                        WorkflowStatus.RUNNING
                    ),
                )
                .exclude_directly_deleted()
                .exclude(task_id__in=task_ids)
                .values_list('task_id', flat=True)
                .distinct(),
            )
            if new_group_task_ids:
                TaskPerformer.objects.bulk_create(
                    [
                        TaskPerformer(
                            task_id=tid,
                            type=PerformerType.GROUP,
                            group=group,
                        )
                        for tid in new_group_task_ids
                    ],
                    ignore_conflicts=True,
                )
                task_ids |= new_group_task_ids
                new_task_ids |= new_group_task_ids
                new_group_tasks = list(
                    Task.objects.filter(
                        id__in=new_group_task_ids,
                    ),
                )
                wf_ids |= {
                    t.workflow_id for t in new_group_tasks
                }
                for task in new_group_tasks:
                    WorkflowEventService.task_delegation_event(
                        task=task,
                        user=self.user,
                        substitute_group=group,
                    )
                    AuditEventService.task_delegation(
                        task=task,
                        target=self.user,
                        substitute_group=group,
                    )

        task_ids -= self._skip_tasks_for_starter(
            group=group,
            task_ids=new_task_ids,
        )
        return task_ids, wf_ids

    def _skip_tasks_for_starter(
        self,
        group: 'UserGroup',
        task_ids: Set[int],
    ) -> Set[int]:
        """Apply the "skip for starter" rule to delegated tasks
        whose workflow starter is a member of the substitute group.
        The delegation adds performers after the task start,
        so the check in WorkflowActionService._resolve_start_action
        does not see them.

        task_ids must contain only active or delayed tasks,
        as the callers select them.

        Returns IDs of skipped or completed tasks.
        """
        if not task_ids:
            return set()
        tasks = (
            Task.objects
            .filter(
                id__in=task_ids,
                skip_for_starter=True,
                workflow__workflow_starter__in=group.users.all(),
            )
            .order_by('id')
        )
        finished_task_ids: Set[int] = set()
        account_owner = self.user.account.get_owner()
        for task in tasks:
            if task.is_completed:
                finished_task_ids.add(task.id)
                continue
            # The workflow is loaded here, not by select_related:
            # the skip of the previous task of the same workflow
            # may delay the workflow or complete it by a condition
            if task.workflow.is_completed:
                continue
            service = WorkflowActionService(
                user=account_owner,
                workflow=task.workflow,
            )
            is_skipped = service.skip_delegated_task_for_starter(
                task=task,
                absent_user=self.user,
            )
            # Delegation may complete an RCBA task without skipping it.
            if is_skipped or task.is_completed:
                finished_task_ids.add(task.id)
        return finished_task_ids

    def _update_existing(
        self,
        vacation: 'UserVacation',
        substitute_user_ids: List[int],
        absence_status: str,
        vacation_start_date: Optional[date] = None,
        vacation_end_date: Optional[date] = None,
    ) -> Set[int]:
        group = vacation.substitute_group
        group.users.set(substitute_user_ids)

        # Collect already-delegated task/workflow IDs
        pairs = (
            TaskPerformer.objects
            .filter(
                group=group,
                is_completed=False,
                task__status__in=[
                    TaskStatus.ACTIVE,
                    TaskStatus.DELAYED,
                ],
                task__workflow__status=(
                    WorkflowStatus.RUNNING
                ),
            )
            .exclude_directly_deleted()
            .values_list('task_id', 'task__workflow_id')
        )
        existing_task_ids = set()
        existing_wf_ids = set()
        for task_id, wf_id in pairs:
            existing_task_ids.add(task_id)
            existing_wf_ids.add(wf_id)

        # Substitutes may have changed: the workflow starter
        # can be a new substitute for already delegated tasks
        existing_task_ids = existing_task_ids - self._skip_tasks_for_starter(
            group=group,
            task_ids=existing_task_ids,
        )
        task_ids, new_wf_ids = self.delegate_tasks(
            group=group,
            existing_task_ids=existing_task_ids,
        )
        wf_ids = existing_wf_ids | new_wf_ids

        self.sync_members(
            wf_ids=wf_ids,
            substitute_user_ids=substitute_user_ids,
            user_id=self.user.id,
        )

        vacation.start_date = vacation_start_date
        vacation.end_date = vacation_end_date
        vacation.absence_status = absence_status
        vacation.save(
            update_fields=[
                'start_date',
                'end_date',
                'absence_status',
            ],
        )

        return task_ids

    def _get_unique_group_name(
        self,
        base_name: str,
    ) -> str:
        """Return a unique group name, appending (N)
        on collision."""
        existing = set(
            UserGroup.include_personal.filter(
                account=self.user.account,
                name__startswith=base_name,
                type=UserGroupType.PERSONAL,
            ).values_list('name', flat=True),
        )
        if base_name not in existing:
            return base_name
        for suffix in range(2, 100):
            candidate = f'{base_name} ({suffix})'
            if candidate not in existing:
                return candidate
        raise ValueError(
            'Cannot generate unique group name '
            f'for "{base_name}"',
        )

    def _activate_new(
        self,
        substitute_user_ids: List[int],
        absence_status: str,
        vacation_start_date: Optional[date] = None,
        vacation_end_date: Optional[date] = None,
    ) -> Set[int]:
        base_name = (
            f'{SUBSTITUTE_GROUP_PREFIX}'
            f' {self.user.get_full_name()}'
        )
        group = UserGroup.include_personal.create(
            name=self._get_unique_group_name(base_name),
            type=UserGroupType.PERSONAL,
            account=self.user.account,
        )
        group.users.set(substitute_user_ids)

        task_ids, wf_ids = self.delegate_tasks(group=group)

        self.sync_members(
            wf_ids=wf_ids,
            substitute_user_ids=substitute_user_ids,
            user_id=self.user.id,
        )

        UserVacation.objects.update_or_create(
            user=self.user,
            defaults={
                'account': self.user.account,
                'substitute_group': group,
                'start_date': vacation_start_date,
                'end_date': vacation_end_date,
                'absence_status': absence_status,
            },
        )

        return task_ids

    def deactivate(self) -> 'UserModel':
        with transaction.atomic():
            vacation = (
                UserVacation.objects
                .filter(user=self.user)
                .select_related('substitute_group')
                .first()
            )
            if not vacation:
                return self.user

            # Delete substitute group performers and group.
            substitute_group = vacation.substitute_group
            if substitute_group:
                substitute_group_id = substitute_group.id
                # Collect affected workflow IDs before deleting performers
                affected_wf_ids = set(
                    TaskPerformer.objects.filter(
                        group=substitute_group,
                    ).values_list(
                        'task__workflow_id', flat=True,
                    ),
                )

                TaskPerformer.objects.filter(
                    group=substitute_group,
                ).delete()
                substitute_group.delete()

                # Revoke VACATION view and any PERFORMER_GROUP rows
                # that may have been synced from substitute TaskPerformers.
                for wf in Workflow.objects.filter(id__in=affected_wf_ids):
                    svc = WorkflowPermissionService(wf)
                    svc.revoke_view(
                        source_type=PermissionSource.VACATION,
                        source_id=self.user.id,
                    )
                    svc.revoke_view(
                        source_type=PermissionSource.PERFORMER_GROUP,
                        source_id=substitute_group_id,
                    )
                    schedule_sync_workflow_attachment_permissions(wf.id)

            vacation.delete()
            AuditEventService.vacation_deactivated(
                user=self.request_user,
                auth_type=self.auth_type,
                target=self.user,
            )

        send_user_updated_notification.delay(
            logging=self.user.account.log_api_requests,
            account_id=self.user.account_id,
            user_data=UserWebsocketSerializer(self.user).data,
        )
        return self.user

    def sync_members(
        self,
        wf_ids: Set[int],
        substitute_user_ids: List[int],
        user_id: int,
    ) -> None:
        """Diff-sync VACATION view for substitutes on workflows.

        Grants view to current substitutes and revokes it from users
        no longer in the list. Schedules attachment ACL sync.
        """
        if not wf_ids:
            return

        workflows = Workflow.objects.filter(
            id__in=wf_ids,
            account_id=self.user.account_id,
        )
        for workflow in workflows:
            WorkflowPermissionService(workflow).sync_view(
                user_ids=substitute_user_ids,
                source_type=PermissionSource.VACATION,
                source_id=user_id,
            )
            schedule_sync_workflow_attachment_permissions(workflow.id)
