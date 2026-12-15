from datetime import date, datetime, timedelta
from typing import List, Optional

from django.conf import settings
from django.contrib.auth import get_user_model
from django.utils import timezone

from src.accounts.enums import (
    AbsenceStatus,
    BillingPlanType,
    Language,
    LeaseLevel,
    UserDateFormat,
    UserFirstDayWeek,
    UserGroupType,
    UserInviteStatus,
    UserStatus,
)
from src.accounts.models import (
    Account,
    AccountSignupData,
    APIKey,
    UserGroup,
    UserInvite,
    UserVacation,
)
from src.accounts.services.guests import GuestService
from src.accounts.services.vacation import SUBSTITUTE_GROUP_PREFIX
from src.authentication.enums import AuthTokenType
from src.authentication.tokens import PneumaticToken
from src.payment.enums import BillingPeriod
from src.processes.enums import (
    ConditionAction,
    FieldRuleOperator,
    FieldRuleType,
    FieldSetLayout,
    FieldSetRuleOperator,
    FieldType,
    LabelPosition,
    OwnerRole,
    OwnerType,
    PerformerType,
    PredicateOperator,
    PredicateType,
    SysTemplateType,
    TaskStatus,
    TemplateType,
    WorkflowEventType,
    WorkflowStatus,
)
from src.processes.models.templates.checklist import (
    ChecklistTemplate,
    ChecklistTemplateSelection,
)
from src.processes.models.templates.conditions import (
    ConditionTemplate,
    PredicateTemplate,
    RuleTemplate,
)
from src.processes.models.templates.fieldset import (
    FieldsetTemplate,
    FieldSetTemplateRuleSet,
    FieldSetTemplateRuleGroupOr,
    FieldSetTemplateRuleGroupAnd,
)
from src.processes.models.templates.fields import (
    FieldTemplate,
    FieldTemplateRuleSet,
    FieldTemplateRuleGroupOr,
    FieldTemplateRuleGroupAnd,
    FieldTemplateSelection,
)
from src.processes.models.templates.kickoff import Kickoff
from src.processes.models.templates.owner import TemplateOwner
from src.processes.models.templates.preset import (
    TemplatePreset,
    TemplatePresetField,
)
from src.processes.models.templates.system_template import SystemTemplate
from src.processes.models.templates.task import TaskTemplate
from src.processes.models.templates.template import Template
from src.datasets.models import Dataset, DatasetItem

from src.processes.models.workflows.conditions import (
    Condition,
    Predicate,
    Rule,
)
from src.processes.models.workflows.event import WorkflowEvent
from src.processes.models.workflows.fields import (
    TaskField,
)
from src.processes.models.workflows.fieldset import (
    FieldSet,
    FieldSetRuleSet,
    FieldSetRuleGroupOr,
    FieldSetRuleGroupAnd,
)
from src.processes.models.workflows.kickoff import KickoffValue
from src.processes.models.workflows.task import Task, TaskPerformer
from src.processes.models.workflows.workflow import Workflow
from src.processes.serializers.templates.template import (
    TemplateSerializer,
)
from src.processes.serializers.workflows.events import TaskEventJsonSerializer
from src.processes.services.tasks.task import TaskService
from src.storage.models import Attachment
from src.storage.enums import SourceType, AccessType
from src.webhooks.enums import HookEvent
from src.webhooks.models import WebHook
from src.processes.services.workflow_permissions import (
    WorkflowPermissionService,
)

UserModel = get_user_model()


def create_test_account(
    name: Optional[str] = 'Test Company',
    max_users: int = settings.DEFAULT_MAX_USERS,
    lease_level: LeaseLevel.LITERALS = LeaseLevel.STANDARD,
    logo_sm: Optional[str] = None,
    logo_lg: Optional[str] = None,
    master_account: Optional[Account] = None,
    plan: Optional[BillingPlanType.LITERALS] = BillingPlanType.FREEMIUM,
    period: Optional[BillingPeriod.LITERALS] = None,
    plan_expiration: Optional[datetime] = None,
    stripe_id: Optional[str] = None,
    trial_ended: bool = False,
    trial_start: Optional[datetime] = None,
    trial_end: Optional[datetime] = None,
    tmp_subscription: bool = False,
    tenant_name: Optional[str] = None,
    is_verified: bool = True,
    billing_sync: bool = True,
    log_api_requests: bool = False,
) -> Account:

    """Creating test accounts with billing/plan config."""

    plan_expiration = plan_expiration or (
        None if plan == BillingPlanType.FREEMIUM
        else timezone.now() + timedelta(days=1)
    )

    period = period or (
        None if plan == BillingPlanType.FREEMIUM
        else BillingPeriod.MONTHLY
    )

    if lease_level == LeaseLevel.TENANT and not master_account:
        master_account = create_test_account(
            plan=BillingPlanType.PREMIUM,
            plan_expiration=plan_expiration,
            period=period,
            name='master',
            billing_sync=billing_sync,
        )
        plan = master_account.billing_plan
        plan_expiration = master_account.plan_expiration
        period = master_account.billing_period

    account = Account.objects.create(
        name=name,
        tenant_name=tenant_name,
        billing_plan=plan,
        billing_period=period,
        max_users=max_users,
        plan_expiration=plan_expiration,
        lease_level=lease_level,
        logo_sm=logo_sm,
        logo_lg=logo_lg,
        master_account=master_account,
        stripe_id=stripe_id,
        trial_ended=trial_ended,
        trial_start=trial_start,
        trial_end=trial_end,
        tmp_subscription=tmp_subscription,
        is_verified=is_verified,
        billing_sync=billing_sync,
        log_api_requests=log_api_requests,
    )
    AccountSignupData.objects.create(account=account)
    return account


def create_test_user(
    email: str = 'test@pneumatic.app',
    account: Optional[Account] = None,
    is_staff: bool = True,
    is_admin: bool = True,
    is_account_owner: bool = True,
    status: UserStatus.LITERALS = UserStatus.ACTIVE,
    first_name='John',
    last_name='Doe',
    phone: str = '79999999999',
    photo: Optional[str] = None,
    is_new_tasks_subscriber: bool = True,
    is_complete_tasks_subscriber: bool = True,
    tz: str = settings.TIME_ZONE,
    language: Language.LITERALS = settings.LANGUAGE_CODE,
    date_fmt: str = UserDateFormat.PY_USA_12,
    date_fdw: int = UserFirstDayWeek.SUNDAY,
    is_ai: bool = False,
) -> UserModel:

    """
        TODO Do not call directly!
        Creating users with custom configuration.
        Instead of this method use:
        - create_test_owner
        - create_test_admin
        - create_test_not_admin
    """

    account = account or create_test_account()
    return UserModel.objects.create(
        account=account,
        email=email,
        first_name=first_name,
        last_name=last_name,
        phone=phone,
        is_admin=is_admin,
        is_staff=is_staff,
        is_account_owner=is_account_owner,
        status=status,
        photo=photo,
        is_new_tasks_subscriber=is_new_tasks_subscriber,
        is_complete_tasks_subscriber=is_complete_tasks_subscriber,
        timezone=tz,
        language=language,
        date_fmt=date_fmt,
        date_fdw=date_fdw,
        is_ai=is_ai,
    )


def create_test_owner(**kwargs) -> UserModel:

    """Creating account owner users."""

    kwargs['is_account_owner'] = True
    kwargs['is_admin'] = True
    kwargs['email'] = kwargs.get('email', 'owner@pneumatic.app')
    return create_test_user(**kwargs)


def create_test_admin(*args, **kwargs) -> UserModel:

    """Creating admin users (non-owners)."""

    kwargs['is_account_owner'] = False
    kwargs['is_admin'] = True
    kwargs['email'] = kwargs.get('email', 'admin@pneumatic.app')
    return create_test_user(**kwargs)


def create_test_not_admin(*args, **kwargs) -> UserModel:

    """Creating regular users (non-admin)."""

    kwargs['is_account_owner'] = False
    kwargs['is_admin'] = False
    kwargs['email'] = kwargs.get('email', 'not_admin@pneumatic.app')
    return create_test_user(**kwargs)


def create_test_guest(
    email: str = 'guest@pneumatic.app',
    account: Optional[Account] = None,
) -> UserModel:

    """Creating guest users."""

    account = account or create_test_account()
    return GuestService.create(
        email=email,
        account_id=account.id,
    )


def create_test_api_key(
    user: UserModel,
    name: str = 'Test API key',
) -> APIKey:

    """ Creating API keys: the row and the token it authenticates. """

    return APIKey.objects.create(
        user=user,
        account=user.account,
        name=name,
        token=PneumaticToken.create(user=user, for_api_key=True),
    )


def create_invited_user(
    user: UserModel,
    email: str = 'test1@pneumatic.app',
    is_admin: bool = True,
    first_name='',
    last_name='',
    status: UserStatus = UserStatus.INVITED,
) -> UserModel:

    """Testing user invitations."""

    invited_user = UserModel.objects.create(
        account=user.account,
        email=email,
        phone='79999999999',
        status=status,
        is_admin=is_admin,
        first_name=first_name,
        last_name=last_name,
    )
    user_invite = UserInvite(
        email=email,
        account=user.account,
        invited_by=user,
        invited_user=invited_user,
    )
    if status == UserStatus.ACTIVE:
        user_invite.status = UserInviteStatus.ACCEPTED
    else:
        user_invite.status = UserInviteStatus.PENDING
    user_invite.save()
    return invited_user


def create_checklist_template(
    task_template: TaskTemplate,
    selections_count: int = 1,
    api_name_prefix: Optional[str] = None,
) -> ChecklistTemplate:

    """Creating checklist templates."""

    if api_name_prefix is None:
        api_name_prefix = ''
    checklist_template = ChecklistTemplate.objects.create(
        template=task_template.template,
        task=task_template,
        api_name=f'{api_name_prefix}checklist',
    )
    for num in range(1, selections_count + 1):
        ChecklistTemplateSelection.objects.create(
            checklist=checklist_template,
            template=task_template.template,
            value=f'some value {num}',
            api_name=f'{api_name_prefix}cl-selection-{num}',
        )
    return checklist_template


def create_test_template(
    user: UserModel,
    with_delay: bool = False,
    is_active: bool = False,
    is_public: bool = False,
    is_embedded: bool = False,
    finalizable: bool = False,
    kickoff: Optional[Kickoff] = None,
    tasks_count: int = 3,
    name: str = 'Test workflow',
    type_: str = TemplateType.CUSTOM,
    wf_name_template: Optional[str] = None,
    description: str = 'Test desc',
    reminder_notification: bool = False,
    completion_notification: bool = False,
    starter_can_delete: bool = False,
) -> Template:

    """Creating workflow templates."""

    account = user.account
    template = Template.objects.create(
        name=name,
        finalizable=finalizable,
        account=account,
        description=description,
        is_public=is_public,
        is_embedded=is_embedded,
        type=type_,
        wf_name_template=wf_name_template,
        reminder_notification=reminder_notification,
        completion_notification=completion_notification,
        starter_can_delete=starter_can_delete,
    )
    if kickoff is None:
        Kickoff.objects.create(
            template=template,
            account=account,
        )
    else:
        kickoff.template = template
        kickoff.save()
    TemplateOwner.objects.create(
        role=OwnerRole.OWNER,
        template=template,
        account=account,
        type=OwnerType.USER,
        user_id=user.id,
    )
    if tasks_count:
        parents = []
        for number in range(1, tasks_count + 1):
            data = {
                'name': f'Task №{number}',
                'number': number,
                'template': template,
                'account': account,
                'parents': parents,
            }
            if with_delay and number > 1:
                data['delay'] = '00:00:01'
            task_template = TaskTemplate.objects.create(**data)
            task_template.add_raw_performer(user)
            if number > 1:
                condition_template = ConditionTemplate.objects.create(
                    task=task_template,
                    action=ConditionAction.START_TASK,
                    order=0,
                    template=template,
                )
                rule = RuleTemplate.objects.create(
                    condition=condition_template,
                    template=template,
                )
                PredicateTemplate.objects.create(
                    rule=rule,
                    operator=PredicateOperator.COMPLETED_OR_SKIPPED,
                    field_type=PredicateType.TASK,
                    field=parents[0],
                    value=None,
                    template=template,
                )
            parents = [task_template.api_name]

    slz = TemplateSerializer(
        instance=template,
        context={
            'user': user,
            'account': user.account,
            'is_superuser': False,
            'auth_type': AuthTokenType.USER,
        },
    )
    slz.initial_data = slz.data
    slz.save_as_draft()
    template.is_active = is_active
    template.save()
    return template


def create_test_workflow(
    user: UserModel,
    template: Optional[Template] = None,
    with_delay: bool = False,
    tasks_count: int = 3,
    active_task_number: int = 1,
    is_external: bool = False,
    is_urgent: bool = False,
    finalizable: bool = False,
    name: Optional[str] = None,
    name_template: Optional[str] = None,
    status: int = WorkflowStatus.RUNNING,
    due_date: Optional[datetime] = None,
    ancestor_task: Optional[Task] = None,
    description: Optional[str] = None,
) -> Workflow:

    """Creating workflow instances."""

    custom_template = template is not None
    if not custom_template:
        template = create_test_template(
            user=user,
            with_delay=with_delay,
            tasks_count=tasks_count,
            is_active=True,
            is_public=is_external,
            finalizable=finalizable,
        )
    workflow_starter = None if is_external else user
    if status == WorkflowStatus.DONE:
        date_completed = timezone.now() + timedelta(hours=1)
    else:
        date_completed = None
    workflow = Workflow.objects.create(
        name=name or template.name,
        name_template=name_template,
        description=description,
        account=template.account,
        template=template,
        status=status,
        status_updated=timezone.now(),
        date_completed=date_completed,
        workflow_starter=workflow_starter,
        is_external=is_external,
        is_urgent=is_urgent,
        finalizable=template.finalizable,
        due_date=due_date,
        ancestor_task=ancestor_task,
        reminder_notification=template.reminder_notification,
        completion_notification=template.completion_notification,
        starter_can_delete=template.starter_can_delete,
    )
    if custom_template:
        template_owners_ids = Template.objects.filter(
            id=template.id,
        ).get_owners_as_users()
    else:
        template_owners_ids = list(
            template.owners.values_list('user_id', flat=True),
        )

    # Guardian: set owners for test fixture workflow
    perm_svc = WorkflowPermissionService(workflow)
    perm_svc.set_view_and_change(user_ids=template_owners_ids)

    KickoffValue.objects.create(
        workflow=workflow,
        account=workflow.account,
    )
    now_date = timezone.now()
    for task_template in template.tasks.all():
        task_service = TaskService(user=user)
        task = task_service.create(
            instance_template=task_template,
            workflow=workflow,
        )

        # emulate run workflow
        if task.number == active_task_number:
            task.date_first_started = now_date
            task.date_started = now_date
            task.status = TaskStatus.ACTIVE
            task.save(
                update_fields=['date_first_started', 'date_started', 'status'],
            )
            task.update_performers()
        elif task.number < active_task_number:
            task.date_first_started = now_date
            task.date_started = now_date
            task.date_completed = now_date + timedelta(seconds=30)
            task.status = TaskStatus.COMPLETED
            task.save(
                update_fields=[
                    'date_first_started',
                    'date_started',
                    'date_completed',
                    'status',
                ],
            )
            task.update_performers()
            task.taskperformer_set.update(
                is_completed=True,
                date_completed=timezone.now(),
            )
        else:
            task.update_performers()
        # Create conditions
        for condition_template in task_template.conditions.all():
            condition = Condition.objects.create(
                task=task,
                action=condition_template.action,
                order=condition_template.order,
                api_name=condition_template.api_name,
            )
            for rule_template in condition_template.rules.all():
                rule = Rule.objects.create(
                    condition=condition,
                    api_name=rule_template.api_name,
                )
                for predicate_template in rule_template.predicates.all():
                    Predicate.objects.create(
                        rule=rule,
                        operator=predicate_template.operator,
                        field_type=predicate_template.field_type,
                        value=predicate_template.value,
                        field=predicate_template.field,
                        api_name=predicate_template.api_name,
                    )

        now_date += timedelta(seconds=60)
    return workflow


def get_workflow_create_data(user):

    """Testing workflow creation APIs/serializers."""

    return {
        'name': 'Test workflow',
        'owners': [
            {
                'type': OwnerType.USER,
                'source_id': user.id,
                'role': OwnerRole.OWNER,
            },
        ],
        'description': 'Test workflow description',
        'kickoff': {
            'fields': [
                {
                    'type': FieldType.STRING,
                    'name': 'Test',
                    'api_name': 'string-field-1',
                    'order': 0,
                },
            ],
        },
        'tasks': [
            {
                'name': 'First {{string-field-1}}',
                'number': 1,
                'api_name': 'task-1-api-name',
                'raw_performers': [{
                    'type': PerformerType.USER,
                    'source_id': user.id,
                }],
            },
            {
                'name': 'Second',
                'number': 2,
                'api_name': 'task-2-api-name',
                'raw_performers': [{
                    'type': PerformerType.USER,
                    'source_id': user.id,
                }],
                'fields': [
                    {
                        'type': FieldType.TEXT,
                        'name': 'Test',
                        'order': 0,
                    },
                ],
                'conditions': [
                    {
                        'order': 1,
                        'action': ConditionAction.START_TASK,
                        'rules': [
                            {
                                'predicates': [
                                    {
                                      'field': 'task-1-api-name',
                                      'field_type': PredicateType.TASK,
                                      'operator': PredicateOperator.COMPLETED,
                                      'value': None,
                                    },
                                ],
                            },
                        ],
                    },
                ],
            },
            {
                'name': 'Third',
                'number': 3,
                'raw_performers': [{
                    'type': PerformerType.USER,
                    'source_id': user.id,
                }],
                'conditions': [
                    {
                        'order': 1,
                        'action': ConditionAction.START_TASK,
                        'rules': [
                            {
                                'predicates': [
                                    {
                                      'field': 'task-2-api-name',
                                      'field_type': PredicateType.TASK,
                                      'operator': PredicateOperator.COMPLETED,
                                      'value': None,
                                    },
                                ],
                            },
                        ],
                    },
                ],
            },
        ],
    }


def create_test_event(
    workflow: Workflow,
    user: UserModel,
    type_event: Optional[WorkflowEventType.LITERALS] = WorkflowEventType.RUN,
    task: Optional[Task] = None,
    data_create: Optional[datetime] = None,
) -> WorkflowEvent:

    """Creating workflow events."""

    task = task or workflow.tasks.get(number=1)
    if (
        type_event in WorkflowEventType.TASK_EVENTS
        and type_event != WorkflowEventType.SUB_WORKFLOW_RUN
    ):
        task_json = TaskEventJsonSerializer(
            instance=task,
            context={'event_type': type_event},
        ).data
    else:
        task_json = None

    event = WorkflowEvent.objects.create(
        type=type_event,
        account=workflow.account,
        workflow=workflow,
        user=user,  # For highlights
        task=task,
        task_json=task_json,
    )
    if data_create:
        event.created = data_create
        event.save()
    return event


def create_test_group(
    account: Account,
    name: str = 'Group_test',
    photo: Optional[str] = None,
    users: Optional[List[UserModel]] = None,
    type_: str = UserGroupType.REGULAR,
) -> UserGroup:

    """Creating user groups."""

    group = UserGroup.objects.create(
        name=name,
        photo=photo,
        account=account,
        type=type_,
    )
    if users:
        group.users.set(users)
    group.save()
    return group


def create_test_vacation(
    user: UserModel,
    substitutes: List[UserModel],
    absence_status: AbsenceStatus.LITERALS = AbsenceStatus.VACATION,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    substitute_group: Optional[UserGroup] = None,
) -> UserVacation:

    """ Creating a vacation the way VacationDelegationService does:
        the personal substitute group with the substitutes in it
        and the vacation row that points to it. """

    if substitute_group is None:
        substitute_group = UserGroup.include_personal.create(
            name=f'{SUBSTITUTE_GROUP_PREFIX} {user.get_full_name()}',
            type=UserGroupType.PERSONAL,
            account=user.account,
        )
        substitute_group.users.set(substitutes)
    return UserVacation.objects.create(
        user=user,
        account=user.account,
        substitute_group=substitute_group,
        start_date=start_date,
        end_date=end_date,
        absence_status=absence_status,
    )


def create_wf_created_webhook(user: UserModel) -> WebHook:

    """Testing workflow started webhooks."""

    return WebHook.objects.create(
        user_id=user.id,
        event=HookEvent.WORKFLOW_STARTED,
        account_id=user.account.id,
        target='http://test.test',
    )


def create_wf_completed_webhook(user: UserModel) -> WebHook:

    """Testing workflow completed webhooks."""

    return WebHook.objects.create(
        user_id=user.id,
        event=HookEvent.WORKFLOW_COMPLETED,
        account_id=user.account.id,
        target='http://test.test',
    )


def create_task_completed_webhook(user: UserModel) -> WebHook:

    """Testing task completed webhooks."""

    return WebHook.objects.create(
        user_id=user.id,
        event=HookEvent.TASK_COMPLETED,
        account_id=user.account.id,
        target='http://test.test',
    )


def create_task_returned_webhook(user: UserModel) -> WebHook:

    """Testing task returned webhooks."""

    return WebHook.objects.create(
        user_id=user.id,
        event=HookEvent.TASK_RETURNED,
        account_id=user.account.id,
        target='http://test.test',
    )


def create_test_template_preset(
    template: Template,
    author: UserModel,
    name: str = 'Test Preset',
    is_default: bool = False,
    type: str = 'personal',  # noqa: A002
    fields: Optional[List[dict]] = None,
) -> TemplatePreset:

    """Creating template presets."""

    preset = TemplatePreset.objects.create(
        template=template,
        author=author,
        account=author.account,
        name=name,
        is_default=is_default,
        type=type,
    )

    if fields:
        for field_data in fields:
            TemplatePresetField.objects.create(
                preset=preset,
                api_name=field_data['api_name'],
                order=field_data['order'],
                width=field_data['width'],
            )

    return preset


def create_test_attachment(
    account,
    file_id: str = 'test_file',
    task=None,
    workflow=None,
    template=None,
    output=None,
    event=None,
    access_type=AccessType.RESTRICTED,
    source_type=None,
):
    """
    Create test attachment for new storage service.

    Args:
        account: Account instance
        file_id: Unique file identifier
        task: Optional Task instance
        workflow: Optional Workflow instance
        template: Optional Template instance
        output: Optional TaskField instance (for field-level attachments)
        event: Optional WorkflowEvent instance
        access_type: AccessType (default RESTRICTED)
        source_type: SourceType (default from task/workflow/template)

    Returns:
        Attachment instance
    """
    if source_type is None:
        if task:
            source_type = SourceType.TASK
        elif template:
            source_type = SourceType.TEMPLATE
        else:
            source_type = SourceType.WORKFLOW

    return Attachment.objects.create(
        file_id=file_id,
        account=account,
        source_type=source_type,
        access_type=access_type,
        task=task,
        workflow=workflow,
        template=template,
        output=output,
        event=event,
    )


def create_test_attachment_for_event(
    account,
    event,
    file_id: str = 'event_file.png',
):
    """
    Create test attachment linked to event.

    Args:
        account: Account instance
        event: WorkflowEvent instance
        file_id: Unique file identifier

    Returns:
        Attachment instance
    """
    source_type = SourceType.TASK if event.task else SourceType.WORKFLOW

    attachment = Attachment.objects.create(
        file_id=file_id,
        account=account,
        source_type=source_type,
        access_type=AccessType.RESTRICTED,
        task=event.task,
        workflow=event.workflow,
        event=event,
    )

    event.with_attachments = True
    event.save(update_fields=['with_attachments'])

    return attachment


def create_test_dataset(
    account: Account,
    name: str = 'Test Dataset',
    description: str = '',
    items_count: int = 2,
) -> Dataset:

    """Creating datasets with a given number of items."""

    dataset = Dataset.objects.create(
        account=account,
        name=name,
        description=description,
    )
    for i in range(1, items_count + 1):
        DatasetItem.objects.create(
            account=account,
            dataset=dataset,
            value=f'Item {i}',
            order=i,
        )
    return dataset


def create_test_shared_fieldset(
    account: Account,
    name: str = 'Test Fieldset',
    title: str = '',
    description: str = '',
    order: int = 0,
    label_position: LabelPosition.LITERALS = LabelPosition.TOP,
    layout: FieldSetLayout.LITERALS = FieldSetLayout.VERTICAL,
    rule_operator: Optional[FieldSetRuleOperator.LITERALS] = None,
    rule_value: Optional[str] = None,
    rule_message: Optional[str] = None,
    api_name: Optional[str] = None,
    field_rule_type: Optional[FieldRuleType.LITERALS] = None,
    field_rule_operator: Optional[FieldRuleOperator.LITERALS] = None,
    field_rule_value: Optional[str] = None,
    field_rule_message: Optional[str] = None,
) -> FieldsetTemplate:

    """Creating fieldset templates."""

    fieldset = FieldsetTemplate.objects.create(
        account=account,
        name=name,
        title=title,
        description=description,
        order=order,
        label_position=label_position,
        layout=layout,
        api_name=api_name,
        is_shared=True,
    )
    if rule_operator:
        ruleset = FieldSetTemplateRuleSet.objects.create(
            fieldset=fieldset,
            account=account,
            api_name=f'{fieldset.api_name}-shared-rule-1',
            message=rule_message,
        )
        group_or = FieldSetTemplateRuleGroupOr.objects.create(
            ruleset=ruleset,
            account=account,
            api_name=f'{fieldset.api_name}-group-or-1',
        )
        FieldSetTemplateRuleGroupAnd.objects.create(
            group_or=group_or,
            account=account,
            api_name=f'{fieldset.api_name}-group-and-1',
            operator=rule_operator,
            value=rule_value or '100',
        )
    if rule_operator == FieldSetRuleOperator.SUM_EQUAL:
        field_type = FieldType.NUMBER
    else:
        field_type = FieldType.STRING

    field = FieldTemplate.objects.create(
        name='Fieldset field',
        type=field_type,
        fieldset=fieldset,
        order=1,
        api_name=f'{fieldset.api_name}-shared-field-1',
        account=account,
    )
    if field_rule_type:
        field_ruleset = FieldTemplateRuleSet.objects.create(
            account=account,
            field=field,
            api_name=f'{fieldset.api_name}-field-ruleset-1',
            name='Field ruleset',
            type=field_rule_type,
            message=field_rule_message,
            order=1,
        )
        field_group_or = FieldTemplateRuleGroupOr.objects.create(
            account=account,
            ruleset=field_ruleset,
            api_name=f'{fieldset.api_name}-field-group-or-1',
        )
        FieldTemplateRuleGroupAnd.objects.create(
            account=account,
            group_or=field_group_or,
            api_name=f'{fieldset.api_name}-field-group-and-1',
            field=field.api_name,
            operator=field_rule_operator or FieldRuleOperator.EQUAL,
            value=field_rule_value,
        )
    return fieldset


def create_test_fieldset_template(
    account: Account,
    template: Optional[Template] = None,
    kickoff: Optional[Kickoff] = None,
    task: Optional[TaskTemplate] = None,
    title: Optional[str] = None,
    description: Optional[str] = None,
    order: int = 0,
    api_name: Optional[str] = None,
    shared_fieldset: Optional[FieldsetTemplate] = None,
    rule_operator: Optional[FieldSetRuleOperator.LITERALS] = None,
    rule_value: Optional[str] = None,
) -> FieldsetTemplate:

    """Creating fieldset templates."""

    if shared_fieldset is None:
        shared_fieldset = create_test_shared_fieldset(
            account=account,
            rule_operator=rule_operator,
            rule_value=rule_value,
        )

    fieldset = FieldsetTemplate.objects.create(
        account=account,
        template=template,
        name=shared_fieldset.name,
        title=title or shared_fieldset.title,
        description=description or shared_fieldset.description,
        order=order,
        label_position=shared_fieldset.label_position,
        layout=shared_fieldset.layout,
        api_name=api_name,
        task=task,
        kickoff=kickoff,
        is_shared=False,
        shared_fieldset=shared_fieldset,
    )
    for shared_ruleset in shared_fieldset.rulesets.all():
        ruleset = FieldSetTemplateRuleSet.objects.create(
            fieldset=fieldset,
            account=account,
            api_name=f'{fieldset.api_name}-ruleset-1',
        )
        for shared_group_or in shared_ruleset.groups_or.all():
            group_or = FieldSetTemplateRuleGroupOr.objects.create(
                ruleset=ruleset,
                account=account,
                api_name=f'{fieldset.api_name}-group-or-1',
            )
            for shared_group_and in shared_group_or.groups_and.all():
                FieldSetTemplateRuleGroupAnd.objects.create(
                    group_or=group_or,
                    account=account,
                    api_name=f'{fieldset.api_name}-group-and-1',
                    operator=shared_group_and.operator,
                    value=shared_group_and.value,
                )

    for shared_field in shared_fieldset.fields.all():
        field_template = FieldTemplate.objects.create(
            name=shared_field.name,
            type=shared_field.type,
            fieldset=fieldset,
            template=template,
            order=shared_field.order,
            api_name=f'{fieldset.api_name}-field-1',
            account=account,
        )
        for shared_selection in shared_field.selections.all():
            FieldTemplateSelection.objects.create(
                field_template=field_template,
                template=template,
                value=shared_selection.value,
                api_name=f'{field_template.api_name}-selection-1',
            )
    return fieldset


def create_test_fieldset(
    workflow: Workflow,
    task: Optional[Task] = None,
    kickoff: Optional[KickoffValue] = None,
    name: str = 'Test Fieldset',
    description: str = '',
    order: int = 0,
    label_position: LabelPosition.LITERALS = LabelPosition.TOP,
    layout: FieldSetLayout.LITERALS = FieldSetLayout.VERTICAL,
    rule_operator: Optional[FieldSetRuleOperator.LITERALS] = None,
    rule_value: Optional[str] = None,
    rule_message: Optional[str] = None,
    api_name: Optional[str] = None,
) -> FieldSet:

    """Creating a workflow FieldSet with one TaskField."""
    account = workflow.account
    fieldset = FieldSet.objects.create(
        account=account,
        workflow=workflow,
        kickoff=kickoff,
        task=task,
        name=name,
        description=description,
        order=order,
        label_position=label_position,
        layout=layout,
        api_name=api_name,
    )
    if rule_operator:
        ruleset = FieldSetRuleSet.objects.create(
            workflow=workflow,
            fieldset=fieldset,
            account=account,
            api_name=f'{fieldset.api_name}-rule-1',
            message=rule_message,
        )
        group_or = FieldSetRuleGroupOr.objects.create(
            workflow=workflow,
            ruleset=ruleset,
            account=account,
            api_name=f'{fieldset.api_name}-group-or-1',
        )
        FieldSetRuleGroupAnd.objects.create(
            workflow=workflow,
            group_or=group_or,
            account=account,
            api_name=f'{fieldset.api_name}-group-and-1',
            operator=rule_operator,
            value=rule_value,
        )
    if rule_operator == FieldSetRuleOperator.SUM_EQUAL:
        field_type = FieldType.NUMBER
        field_value = '10'
    else:
        field_type = FieldType.STRING
        field_value = 'Some value'
    TaskField.objects.create(
        account=workflow.account,
        workflow=workflow,
        fieldset=fieldset,
        task=task,
        name='Fieldset field',
        type=field_type,
        order=1,
        api_name=f'{fieldset.api_name}-field-1',
        value=field_value,
    )
    return fieldset


def create_test_field_show_ruleset(
    account,
    template,
    field,
    source_field_api_name,
    ruleset_api_name='field-ruleset-1',
    group_or_api_name='field-group-or-1',
    group_and_api_name='field-group-and-1',
    name='Show ruleset',
    message=None,
    order=0,
    operator=FieldRuleOperator.EQUAL,
    value='yes',
):
    """Creating a SHOW field ruleset with one OR/AND group."""

    ruleset = FieldTemplateRuleSet.objects.create(
        account=account,
        template=template,
        field=field,
        api_name=ruleset_api_name,
        name=name,
        type=FieldRuleType.SHOW,
        message=message,
        order=order,
    )
    group_or = FieldTemplateRuleGroupOr.objects.create(
        account=account,
        template=template,
        ruleset=ruleset,
        api_name=group_or_api_name,
    )
    group_and = FieldTemplateRuleGroupAnd.objects.create(
        account=account,
        template=template,
        group_or=group_or,
        api_name=group_and_api_name,
        field=source_field_api_name,
        operator=operator,
        value=value,
    )
    return ruleset, group_or, group_and


def create_test_system_template(
    name: str = 'Test system template',
    type_: str = SysTemplateType.LIBRARY,
    is_active: bool = True,
    template: Optional[dict] = None,
) -> SystemTemplate:

    """Creating system (library) templates."""

    return SystemTemplate.objects.create(
        name=name,
        type=type_,
        is_active=is_active,
        template=template or {},
    )


def create_test_performer(
    task: Task,
    user: UserModel,
) -> TaskPerformer:

    """Adding a user (a guest as well) to the performers of a task."""

    return TaskPerformer.objects.create(
        task_id=task.id,
        user_id=user.id,
    )


def create_test_kickoff_field(
    workflow: Workflow,
    name: str = 'Test field',
    api_name: str = 'test-field',
    type_: str = FieldType.STRING,
    value: str = '',
) -> TaskField:

    """Creating a kickoff field of a running workflow."""

    return TaskField.objects.create(
        type=type_,
        name=name,
        api_name=api_name,
        kickoff=workflow.kickoff_instance,
        value=value,
        workflow=workflow,
        account=workflow.account,
    )
