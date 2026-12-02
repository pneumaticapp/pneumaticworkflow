import re
from typing import Any, Dict, List, Optional

from django.contrib.auth import get_user_model
from django.core.exceptions import ObjectDoesNotExist
from django.core.validators import MinValueValidator
from django.db import transaction
from django.db.models import Q, Prefetch
from django.utils import timezone
from drf_spectacular.utils import (
    OpenApiExample,
    extend_schema_field,
    extend_schema_serializer,
)
from rest_framework import serializers
from rest_framework.serializers import ValidationError

from src.datasets.models import DatasetItem
from src.generics.fields import (
    AccountPrimaryKeyRelatedField,
    TimeStampField,
)
from src.generics.mixins.serializers import (
    AdditionalValidationMixin,
    CustomValidationErrorMixin,
    ValidationUtilsMixin,
)
from src.generics.paginations import DefaultPagination
from src.processes.enums import (
    OwnerRole,
    OwnerType,
    PerformerType,
    TaskStatus,
    WorkflowApiStatus,
    WorkflowOrdering,
    WorkflowStatus,
)
from src.processes.models.workflows.kickoff import KickoffValue
from src.processes.models.workflows.fields import FieldSelection, TaskField
from src.processes.models.workflows.task import Task, TaskPerformer
from src.processes.messages import workflow as messages
from src.processes.models.workflows.workflow import Workflow
from src.processes.paginations import WorkflowListPagination
from src.processes.serializers.templates.template import (
    TemplateDetailsSerializer,
    WorkflowTemplateSerializer,
)
from src.processes.serializers.workflows.field import (
    TaskFieldListSerializer,
)
from src.processes.serializers.workflows.kickoff_value import (
    KickoffValueInfoSerializer,
)
from src.processes.serializers.workflows.mixins import (
    WorkflowSerializerMixin,
)
from src.processes.serializers.workflows.task import (
    WorkflowCurrentTaskSerializer,
)
from src.processes.services.urgent import (
    UrgentService,
)
from src.processes.services.workflow_permissions import (
    WorkflowPermissionService,
)
from src.processes.utils.common import (
    contains_fields_vars,
    insert_fields_values_to_text,
)

UserModel = get_user_model()


class WorkflowOwnersMixin:
    """Shared owners resolution for list and detail serializers.

    On list endpoints the view pre-populates ``context['owners_map']``
    via ``WorkflowPermissionService.get_users_with_change_map()``
    (single query),
    so each instance just does a dict lookup instead of a DB hit.
    On detail endpoints the map is absent and we fall back to a
    per-instance query.
    """

    def get_owners(self, instance: Workflow) -> List[int]:
        owners_map = self.context.get('owners_map')
        if owners_map is not None:
            return sorted(owners_map.get(instance.id, []))
        return WorkflowPermissionService(instance).get_users_with_change()


class WorkflowListSerializer(WorkflowOwnersMixin, serializers.ModelSerializer):

    class Meta:
        model = Workflow
        fields = (
            'id',
            'name',
            'status',
            'description',
            'finalizable',
            'starter_can_delete',
            'is_external',
            'is_urgent',
            'date_created_tsp',
            'date_completed_tsp',
            'workflow_starter',
            'ancestor_task_id',
            'is_legacy_template',
            'legacy_template_name',
            'template',
            'owners',
            'tasks',
            'fields',
            'due_date_tsp',  # TODO Remove in  41258
        )

    template = WorkflowTemplateSerializer()
    tasks = serializers.SerializerMethodField()
    fields = serializers.SerializerMethodField(
        method_name='get_filtered_fields',
    )
    owners = serializers.SerializerMethodField()
    date_created_tsp = TimeStampField(source='date_created', read_only=True)
    due_date_tsp = TimeStampField(source='due_date', read_only=True)
    date_completed_tsp = TimeStampField(
        source='date_completed',
        read_only=True,
    )
    workflow_starter = serializers.IntegerField(
        read_only=True,
        source='workflow_starter_id',
    )

    @extend_schema_field(WorkflowCurrentTaskSerializer(many=True))
    def get_tasks(self, instance: Workflow):
        tasks = instance.active_tasks
        return WorkflowCurrentTaskSerializer(instance=tasks, many=True).data

    @extend_schema_field(TaskFieldListSerializer(many=True))
    def get_filtered_fields(self, instance: Workflow):
        if hasattr(instance, 'filtered_fields'):
            return TaskFieldListSerializer(
                instance=instance.filtered_fields,
                many=True,
            ).data
        return []


@extend_schema_serializer(examples=[
    OpenApiExample(
        'Run with typed kickoff fields',
        description=(
            'For a template that defines these kickoff api_name values. '
            'Replace keys and selections using the template metadata.'
        ),
        value={
            'name': 'Approve purchase',
            'kickoff': {
                'request-title': 'New equipment',
                'amount': 1250.5,
                'department': 'Engineering',
                'approvals': ['Legal', 'Finance'],
                'request-date': 1767225600,
                'requester': 'requester@example.com',
            },
        },
        request_only=True,
    ),
])
class WorkflowCreateSerializer(
    CustomValidationErrorMixin,
    WorkflowSerializerMixin,
    serializers.ModelSerializer,
):

    """ Use next context vars:
        * user - request user
        * redefined_performer - the user who will be appointed
          as the performer of the task instead of performers from task template
        * automatically_created - True for system created workflows
        """

    class Meta:
        model = Workflow
        fields = (
            'name',
            'is_urgent',
            'kickoff',
            'due_date_tsp',
            'ancestor_task_id',
        )

    name = serializers.CharField(required=False, allow_null=True)
    is_urgent = serializers.BooleanField(default=False)
    kickoff = serializers.DictField(
        required=False,
        allow_empty=True,
        allow_null=True,
        help_text=(
            'Values keyed by kickoff field api_name. Read the template '
            'kickoff fields for types, required flags and selections. '
            'string: text up to 140 characters; text/url: string; '
            'number: number or numeric string; date: Unix seconds number; '
            'radio/dropdown: selection string; checkbox: selection strings '
            'array; file: array of Markdown file-service links; user: '
            'account user email or group name. Null, an empty string or '
            'an empty array clears an '
            'optional field. Required fields cannot be empty.'
        ),
    )
    due_date_tsp = TimeStampField(required=False, allow_null=True)
    ancestor_task_id = AccountPrimaryKeyRelatedField(
        required=False,
        queryset=Task.objects.prefetch_related('performers').select_related(
            'workflow',
        ),
    )

    def validate_due_date(self, value):
        if value and value <= timezone.now():
            raise ValidationError(messages.MSG_PW_0051)
        return value

    def validate_due_date_tsp(self, value):
        if value and value <= timezone.now():
            raise ValidationError(messages.MSG_PW_0051)
        return value

    def validate_ancestor_task_id(self, value: Task):
        user = self.context['user']
        if value.workflow.status == WorkflowStatus.DELAYED:
            raise ValidationError(messages.MSG_PW_0072)
        if not value.is_active:
            raise ValidationError(messages.MSG_PW_0074)
        allowed_performer = user.is_user and (
            user.is_account_owner or
            value.taskperformer_set.by_user_or_group(
                user.id,
            ).type_user_or_group().exclude_directly_deleted().exists()
        )
        if not allowed_performer:
            raise ValidationError(messages.MSG_PW_0075)
        return value

    def validate(self, data):
        onboarding_workflow = self.context.get('automatically_created') is True
        template = self.context['template']
        if not template.is_active and not onboarding_workflow:
            raise ValidationError(messages.MSG_PW_0066)
        data['kickoff'] = data.get('kickoff', {}) or {}
        return data


class WorkflowUpdateSerializer(
    CustomValidationErrorMixin,
    WorkflowSerializerMixin,
    serializers.ModelSerializer,
):

    class Meta:
        model = Workflow
        fields = (
            'id',
            'name',
            'is_urgent',
            'kickoff',
            'due_date_tsp',
        )

    id = serializers.IntegerField(read_only=True)
    name = serializers.CharField(required=False)
    kickoff = serializers.DictField(
        required=False,
        allow_empty=True,
        help_text=(
            'Updated kickoff values keyed by field api_name. Omitted keys '
            'retain their values. Use the template kickoff field types '
            'and selections; dates are numeric Unix seconds, checkbox '
            'values are arrays of selection strings and files are arrays '
            'of Markdown file-service links. Null, an empty string or an '
            'empty array clears an optional field.'
        ),
    )
    is_urgent = serializers.BooleanField(required=False)
    due_date_tsp = TimeStampField(required=False, allow_null=True)

    def validate_due_date_tsp(self, value):
        if value and value <= timezone.now():
            raise ValidationError(messages.MSG_PW_0051)
        return value

    def update(
        self,
        instance: Workflow,
        validated_data: Dict[str, Any],
    ):
        update_kickoff_kwargs = {}
        update_tasks_kwargs = {}
        update_instance_kwargs = {}

        is_urgent = validated_data.get('is_urgent')
        is_urgent_changed = (
            is_urgent is not None and is_urgent != self.instance.is_urgent
        )
        name = validated_data.get('name')
        kickoff_fields_data = validated_data.get('kickoff')
        if name:
            update_instance_kwargs['name'] = name
            update_instance_kwargs['name_template'] = name

        if (
            'due_date_tsp' in validated_data
            and validated_data['due_date_tsp'] != self.instance.due_date
        ):
            update_instance_kwargs['due_date'] = validated_data['due_date_tsp']

        if is_urgent_changed:
            update_instance_kwargs['is_urgent'] = is_urgent
            update_tasks_kwargs['is_urgent'] = is_urgent
        if kickoff_fields_data:
            update_kickoff_kwargs['fields_data'] = kickoff_fields_data
            update_tasks_kwargs['fields_data'] = kickoff_fields_data

        with transaction.atomic():
            if update_instance_kwargs:
                self.instance = self._partial_update_workflow(
                    **update_instance_kwargs,
                )
            if update_kickoff_kwargs:
                self._update_kickoff_value(
                    **update_kickoff_kwargs,
                )
                if contains_fields_vars(self.instance.name_template):
                    fields_values = self.instance.get_kickoff_fields_values()
                    self.instance.name = insert_fields_values_to_text(
                        text=self.instance.name_template,
                        fields_values=fields_values,
                    )
                    self.instance.save(update_fields=['name'])

            if update_tasks_kwargs:
                self._update_tasks(
                    is_urgent=is_urgent,
                    update_fields_values=bool(kickoff_fields_data),
                )
            if is_urgent_changed:
                UrgentService.resolve(
                    workflow=self.instance,
                    user=self.context['user'],
                    auth_type=self.context['auth_type'],
                )
        return self.instance


class WorkflowReturnToTaskSerializer(
    CustomValidationErrorMixin,
    serializers.Serializer,
):

    task = serializers.IntegerField(required=False)
    task_api_name = serializers.CharField(required=False)

    def validate(self, data):
        workflow = self.context['workflow']
        task_id = data.get('task')
        task_api_name = data.get('task_api_name')

        if not (task_id or task_api_name):
            raise ValidationError(messages.MSG_PW_0076)
        try:
            if task_id:
                data['task'] = workflow.tasks.get(id=task_id)
            else:
                data['task'] = workflow.tasks.get(api_name=task_api_name)
        except ObjectDoesNotExist as ex:
            raise ValidationError(messages.MSG_PW_0077) from ex
        return data


class WorkflowFinishSerializer(
    CustomValidationErrorMixin,
    AdditionalValidationMixin,
    serializers.ModelSerializer,
):

    class Meta:
        model = Workflow
        fields = ()

    def validate(self, data: Dict[str, Any], **kwargs):
        if self.instance.is_completed:
            raise ValidationError(messages.MSG_PW_0008)
        if not self.instance.finalizable:
            raise ValidationError(messages.MSG_PW_0009)
        return data


class WorkflowDetailsSerializer(
    WorkflowOwnersMixin, serializers.ModelSerializer,
):

    class Meta:
        model = Workflow
        fields = (
            'id',
            'name',
            'status',
            'description',
            'finalizable',
            'starter_can_delete',
            'is_external',
            'is_urgent',
            'date_created_tsp',
            'date_completed_tsp',
            'workflow_starter',
            'ancestor_task_id',
            'is_legacy_template',
            'legacy_template_name',
            'template',
            'owners',
            'tasks',
            'kickoff',
            'due_date_tsp',
            'is_read_only_viewer',
        )

    template = TemplateDetailsSerializer()
    workflow_starter = serializers.IntegerField(
        source='workflow_starter_id',
        read_only=True,
    )
    kickoff = serializers.SerializerMethodField()
    tasks = serializers.SerializerMethodField()
    due_date_tsp = TimeStampField(source='due_date', read_only=True)
    date_created_tsp = TimeStampField(source='date_created', read_only=True)
    date_completed_tsp = TimeStampField(
        source='date_completed',
        read_only=True,
    )
    owners = serializers.SerializerMethodField()
    is_read_only_viewer = serializers.SerializerMethodField()

    @extend_schema_field(KickoffValueInfoSerializer)
    def get_kickoff(self, instance: Workflow):
        field_prefetches = [
            Prefetch(
                lookup='selections',
                queryset=FieldSelection.objects.order_by('id'),
                to_attr='selections_values',
            ),
            Prefetch(
                'dataset__items',
                queryset=DatasetItem.objects.order_by('order'),
                to_attr='dataset_values',
            ),
        ]
        kickoff = (
            KickoffValue.objects
            .filter(workflow=self.instance)
            .prefetch_related(
                Prefetch(
                    lookup='output',
                    queryset=TaskField.objects.filter(
                        fieldset__isnull=True,
                    ).prefetch_related(*field_prefetches),
                ),
                Prefetch(
                    lookup='fieldsets__fields',
                    queryset=TaskField.objects.prefetch_related(
                        *field_prefetches,
                    ),
                ),
            ).first()
        )
        if kickoff:
            return KickoffValueInfoSerializer(kickoff).data
        return None

    @extend_schema_field(WorkflowCurrentTaskSerializer(many=True))
    def get_tasks(self, instance: Workflow):
        tasks = instance.tasks.exclude(status=TaskStatus.SKIPPED)
        return WorkflowCurrentTaskSerializer(instance=tasks, many=True).data

    def get_is_read_only_viewer(self, instance: Workflow) -> bool:
        """
        Determine if user has only read-only access.
        Read-only access applies to:
        - Template viewers (regardless of admin status)
        - Template starters
        - Non-admin template owners
        - Workflow owners who are no longer template owners (were removed)

        Full access only for:
        - Account owners
        - Admin users who are CURRENTLY template owners
        - Workflow members (performers on tasks)
        """
        user = self.context.get('user')
        if not user:
            return False

        template = instance.template

        # Account owners always have full access
        if user.is_account_owner:
            return False

        # Check if user is actual performer on any task in this workflow
        # (not just workflow.members which includes template owners)
        is_performer = TaskPerformer.objects.filter(
            task__workflow=instance,
            task__account_id=user.account_id,
        ).exclude_directly_deleted().type_user_or_group().filter(
            Q(user_id=user.id, type=PerformerType.USER)
            | Q(
                type=PerformerType.GROUP,
                group__users__id=user.id,
            ),
        ).exists()
        if is_performer:
            return False

        if not template:
            return True

        # Check CURRENT template owner status (not workflow.owners)
        is_template_owner = template.owners.filter(
            Q(
                type=OwnerType.USER,
                user_id=user.id,
                role=OwnerRole.OWNER,
                is_deleted=False,
            )
            | Q(
                type=OwnerType.GROUP,
                group__users__id=user.id,
                role=OwnerRole.OWNER,
                is_deleted=False,
            ),
        ).exists()

        # Only admin template owners have full access.
        # All other cases: read-only (non-admin owners, viewers, starters).
        return not (is_template_owner and user.is_admin)


class WorkflowNotificationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Workflow
        fields = (
            'id',
            'name',
        )


class WorkflowListFilterSerializer(
    CustomValidationErrorMixin,
    ValidationUtilsMixin,
    serializers.Serializer,
):

    status = serializers.ChoiceField(
        required=False,
        choices=WorkflowApiStatus.CHOICES,
    )
    template_id = serializers.CharField(required=False)
    template_task_api_name = serializers.CharField(required=False)
    fields = serializers.CharField(required=False)
    current_performer = serializers.CharField(required=False)
    current_performer_group_ids = serializers.CharField(required=False)
    workflow_starter = serializers.CharField(required=False)
    ordering = serializers.ChoiceField(
        required=False,
        choices=WorkflowOrdering.CHOICES,
    )
    search = serializers.CharField(required=False)
    is_external = serializers.BooleanField(
        required=False,
        default=None,
        allow_null=True,
    )
    limit = serializers.IntegerField(
        required=False,
        min_value=0,
        max_value=WorkflowListPagination.max_limit,
        default=WorkflowListPagination.default_limit,
    )
    offset = serializers.IntegerField(
        required=False,
        min_value=0,
    )

    def validate_template_id(self, value):
        return self.get_valid_list_integers(value)

    def validate_template_task_api_name(self, value):
        return self.get_valid_list_strings(value)

    def validate_fields(self, value):
        return self.get_valid_list_strings(value)

    def validate_current_performer(self, value):
        return self.get_valid_list_integers(value)

    def validate_current_performer_group_ids(self, value):
        return self.get_valid_list_integers(value)

    def validate_workflow_starter(self, value):
        return self.get_valid_list_integers(value)

    def validate_search(self, value: str) -> str:
        removed_chars_regex = r'\s\s+'
        clear_text = re.sub(removed_chars_regex, '', value).strip()
        return clear_text or None

    def validate(self, data):
        status = data.get('status')
        current_performer = data.get('current_performer')
        current_performer_group_ids = data.get('current_performer_group_ids')
        if (
            (current_performer or current_performer_group_ids)
            and status in WorkflowApiStatus.NOT_RUNNING
        ):
            raise ValidationError(messages.MSG_PW_0067)
        return data


class WorkflowFieldsFilterSerializer(
    CustomValidationErrorMixin,
    ValidationUtilsMixin,
    serializers.Serializer,
):

    status = serializers.ChoiceField(
        required=False,
        allow_null=False,
        choices=WorkflowApiStatus.CHOICES,
    )
    template_id = serializers.IntegerField(
        required=False,
        allow_null=False,
        validators=[MinValueValidator(1)],
    )
    fields = serializers.CharField(required=False)
    limit = serializers.IntegerField(
        required=False,
        min_value=0,
        max_value=DefaultPagination.max_limit,
        default=DefaultPagination.default_limit,
    )
    offset = serializers.IntegerField(
        required=False,
        min_value=0,
    )

    def validate_status(self, value):
        return WorkflowApiStatus.MAP[value]

    def validate_fields(self, value):
        return self.get_valid_list_strings(value)


class WorkflowFieldsSerializer(serializers.ModelSerializer):

    class Meta:
        model = Workflow
        fields = (
            'id',
            'name',
            'status',
            'date_created_tsp',
            'date_completed_tsp',
            'fields',
        )

    fields = TaskFieldListSerializer(many=True)
    date_created_tsp = TimeStampField(source='date_created', read_only=True)
    date_completed_tsp = TimeStampField(
        source='date_completed',
        read_only=True,
    )


class WorkflowSnoozeSerializer(
    CustomValidationErrorMixin,
    serializers.Serializer,
):

    date = TimeStampField(required=True)


class WorkflowRevertSerializer(
    CustomValidationErrorMixin,
    serializers.Serializer,
):
    comment = serializers.CharField(
        required=False,
        allow_blank=True,
        allow_null=True,
    )

    def validate(self, data):
        comment = data.get('comment', '').strip()
        if not comment:
            raise ValidationError(messages.MSG_PW_0083)
        return data


class WorkflowShortInfoSerializer(serializers.ModelSerializer):

    """ Used for tasks API only """

    class Meta:
        model = Workflow
        fields = (
            'id',
            'status',
            'name',
            'template_name',
            'date_created_tsp',
            'date_completed_tsp',
        )

    template_name = serializers.SerializerMethodField()
    date_completed_tsp = TimeStampField(source='date_completed')
    date_created_tsp = TimeStampField(source='date_created')

    def get_template_name(self, instance: Workflow) -> Optional[str]:
        return instance.get_template_name()
