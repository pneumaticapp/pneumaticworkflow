from typing import List, Optional

from django.contrib.auth import get_user_model
from django.db.models import Prefetch
from drf_spectacular.utils import (
    OpenApiResponse,
    extend_schema,
    extend_schema_view,
)
from rest_framework.decorators import action
from rest_framework.generics import ListAPIView, get_object_or_404
from rest_framework.pagination import LimitOffsetPagination
from rest_framework.viewsets import GenericViewSet

from src.accounts.enums import UserType
from src.accounts.permissions import (
    BillingPlanPermission,
    ExpiredSubscriptionPermission,
    UserIsAdminOrAccountOwner,
    UsersOverlimitedPermission,
)
from src.accounts.serializers.user import UserSerializer
from src.analysis.mixins import BaseIdentifyMixin
from src.analysis.services import AnalyticService
from src.generics.filters import PneumaticFilterBackend
from src.generics.mixins.views import (
    CustomViewSetMixin,
)
from src.generics.permissions import (
    DenyAll,
    IsAuthenticated,
    UserIsAuthenticated,
)
from src.openapi.permission_docs import (
    ACCESS_AUTH,
    ACCESS_TASK_COMMENT,
    ACCESS_TASK_COMPLETE,
    ACCESS_TASK_PERFORMER,
    ACCESS_TASK_RETRIEVE,
    ACCESS_TASK_REVERT,
)
from src.openapi.responses import (
    EMPTY,
    FIELD_VALIDATION_ERROR,
    FIELD_VALUE_ERROR,
    FORBIDDEN,
    NOT_FOUND,
    UNAUTHORIZED,
    VALIDATION_ERROR,
)
from src.openapi.parameters import (
    TASK_LIST_PARAMS,
    WORKFLOW_EVENTS_PARAMS,
)
from src.openapi.misc_contract_serializers import (
    TASK_WEBHOOK_EXAMPLE_PARAMS,
    TaskWebhookPayloadExampleSerializer,
)
from src.openapi.examples import TASK_COMPLETE_EXAMPLES
from src.processes.enums import WorkflowEventType
from src.processes.filters import (
    TaskWebhookFilterSet,
    WorkflowEventFilter,
)
from src.datasets.models import DatasetItem
from src.processes.models.workflows.event import WorkflowEvent
from src.processes.models.workflows.fields import (
    TaskField,
    FieldSelection,
)
from src.processes.models.workflows.task import (
    Task,
    TaskForList,
)
from src.processes.permissions import (
    GuestTaskPermission,
    TaskCommentPermission,
    TaskCompletePermission,
    TaskRevertPermission,
    TaskWorkflowMemberOrViewerPermission,
    TaskWorkflowOwnerPermission,
)
from src.processes.queries import TaskListQuery
from src.processes.serializers.comments import (
    CommentCreateSerializer,
)
from src.processes.serializers.workflows.due_date import (
    DueDateSerializer,
)
from src.processes.serializers.workflows.events import (
    WorkflowEventSerializer,
)
from src.processes.serializers.workflows.task import (
    TaskCompleteSerializer,
    TaskListFilterSerializer,
    TaskListSerializer,
    TaskRevertRequestSerializer,
    TaskRevertSerializer,
    TaskSerializer,
)
from src.processes.serializers.workflows.task_performer import (
    TaskGroupPerformerSerializer,
    TaskGuestPerformerSerializer,
    TaskPerformerSerializer,
)
from src.processes.services.events import (
    CommentService,
)
from src.processes.services.exceptions import (
    CommentServiceException,
    FieldRuleCheckServiceException,
    WorkflowActionServiceException,
    FieldsetServiceException,
)
from src.processes.services.tasks.exceptions import (
    GroupPerformerServiceException,
    PerformersServiceException,
    TaskFieldException,
    TaskServiceException,
)
from src.processes.services.tasks.groups import (
    GroupPerformerService,
)
from src.processes.services.tasks.guests import (
    GuestPerformersService,
)
from src.processes.services.tasks.performers import (
    TaskPerformersService,
)
from src.processes.services.tasks.task import TaskService
from src.processes.services.workflow_action import (
    WorkflowActionService,
)
from src.processes.queries import (
    WorkflowPermissionQuery,
)
from src.processes.throttling import TaskPerformerGuestThrottle
from src.utils.validation import raise_validation_error
from src.webhooks.enums import HookEvent

UserModel = get_user_model()


@extend_schema_view(
    get=extend_schema(
        tags=['Tasks'],
        summary='List your tasks',
        description=(
            'Returns a list of tasks assigned to you or your team. '
            'Use filters to find specific tasks.\n\n'
            f'{ACCESS_AUTH}'
        ),
        parameters=TASK_LIST_PARAMS,
        responses={
            200: TaskListSerializer,
            400: VALIDATION_ERROR,
            401: UNAUTHORIZED,
            403: FORBIDDEN,
        },
    ),
)
class TasksListView(ListAPIView):

    serializer_class = TaskListSerializer
    permission_classes = (
        UserIsAuthenticated,
        ExpiredSubscriptionPermission,
        BillingPlanPermission,
    )

    def list(self, request, *args, **kwargs):
        user = request.user
        filter_slz = TaskListFilterSerializer(
            data=request.GET,
            context={'user': user},
        )
        filter_slz.is_valid(raise_exception=True)
        query = TaskListQuery(
            user=user,
            **filter_slz.validated_data,
        )
        self.queryset = TaskForList.objects.execute_raw(query)
        search_text = filter_slz.validated_data.get('search')
        if search_text:
            AnalyticService.search_search(
                user=user,
                page='tasks',
                search_text=search_text,
                is_superuser=request.is_superuser,
                auth_type=request.token_type,
            )
        return super().list(request, *args, **kwargs)


class TaskViewSet(
    CustomViewSetMixin,
    BaseIdentifyMixin,
    GenericViewSet,
):

    filter_backends = (PneumaticFilterBackend,)

    def get_permissions(self):
        if self.action in ('retrieve', 'events'):
            return (
                IsAuthenticated(),
                ExpiredSubscriptionPermission(),
                BillingPlanPermission(),
                TaskWorkflowMemberOrViewerPermission(),
                GuestTaskPermission(),
            )
        if self.action == 'comment':
            return (
                IsAuthenticated(),
                ExpiredSubscriptionPermission(),
                BillingPlanPermission(),
                GuestTaskPermission(),
                TaskCommentPermission(),
            )
        if self.action in (
            'create_performer',
            'delete_performer',
            'create_group_performer',
            'delete_group_performer',
            'create_guest_performer',
            'delete_guest_performer',
            'due_date',
        ):
            return (
                UserIsAuthenticated(),
                ExpiredSubscriptionPermission(),
                BillingPlanPermission(),
                UserIsAdminOrAccountOwner(),
                TaskWorkflowOwnerPermission(),
                UsersOverlimitedPermission(),
            )
        if self.action == 'revert':
            return (
                UserIsAuthenticated(),
                ExpiredSubscriptionPermission(),
                BillingPlanPermission(),
                UsersOverlimitedPermission(),
                TaskRevertPermission(),
            )
        if self.action == 'complete':
            return (
                IsAuthenticated(),
                ExpiredSubscriptionPermission(),
                BillingPlanPermission(),
                UsersOverlimitedPermission(),
                TaskCompletePermission(),
            )
        if self.action == 'webhook_example':
            return (
                UserIsAuthenticated(),
                ExpiredSubscriptionPermission(),
                BillingPlanPermission(),
            )
        return (DenyAll(),)

    action_serializer_classes = {
        'retrieve': TaskSerializer,
        'create_performer': TaskPerformerSerializer,
        'delete_performer': TaskPerformerSerializer,
        'create_guest_performer': TaskGuestPerformerSerializer,
        'delete_guest_performer': TaskGuestPerformerSerializer,
        'due_date': DueDateSerializer,
        'create_group_performer': TaskGroupPerformerSerializer,
        'delete_group_performer': TaskGroupPerformerSerializer,
        'events': WorkflowEventSerializer,
        'revert': TaskRevertSerializer,
        'complete': TaskCompleteSerializer,
        'comment': CommentCreateSerializer,
    }

    action_filterset_classes = {
        'events': WorkflowEventFilter,
        'webhook_example': TaskWebhookFilterSet,
    }

    action_paginator_classes = {
        'events': LimitOffsetPagination,
    }

    def get_serializer_context(self, **kwargs):
        context = super().get_serializer_context(**kwargs)
        context['user'] = self.request.user
        context['account'] = self.request.user.account
        return context

    def get_queryset(self):
        user = self.request.user
        queryset = Task.objects.on_account(user.account_id)
        if self.action == 'retrieve':
            queryset = queryset.with_date_first_started()
        elif self.action == 'webhook_example':
            queryset = queryset.filter(
                WorkflowPermissionQuery.change_q(
                    user.id, pk_field='workflow_id',
                ),
            ).order_by('-date_started')
        return self.prefetch_queryset(queryset)

    def get_object(self):

        """ Don't filter queryset by default """

        queryset = self.get_queryset()
        lookup_url_kwarg = self.lookup_url_kwarg or self.lookup_field
        assert lookup_url_kwarg in self.kwargs, (
            f'Expected view {self.__class__.__name__} '
            f'to be called with a URL keyword argument '
            f'named "{lookup_url_kwarg}". '
            f'Fix your URL conf, or set the `.lookup_field` '
            f'attribute on the view correctly.'
        )
        filter_kwargs = {self.lookup_field: self.kwargs[lookup_url_kwarg]}
        obj = get_object_or_404(queryset, **filter_kwargs)
        self.check_object_permissions(self.request, obj)
        return obj

    def prefetch_queryset(
        self,
        queryset,
        extra_fields: Optional[List[str]] = None,
    ):
        if self.action == 'retrieve':
            queryset = queryset.prefetch_related(
                'checklists__selections',
                Prefetch(
                    'output',
                    queryset=TaskField.objects.filter(
                        fieldset__isnull=True,
                    ).prefetch_related(
                        'storage_attachments',
                        'rulesets__groups_or__groups_and',
                        Prefetch(
                            'selections',
                            queryset=FieldSelection.objects.order_by('id'),
                            to_attr='selections_values',
                        ),
                        Prefetch(
                            'dataset__items',
                            queryset=DatasetItem.objects.order_by('order'),
                            to_attr='dataset_values',
                        ),
                    ),
                ),
                Prefetch(
                    'fieldsets__fields__selections',
                    queryset=FieldSelection.objects.order_by('id'),
                    to_attr='selections_values',
                ),
                Prefetch(
                    'fieldsets__fields__dataset__items',
                    queryset=DatasetItem.objects.order_by('order'),
                    to_attr='dataset_values',
                ),
                'fieldsets__rulesets__groups_or__groups_and',
                'fieldsets__rulesets__fields',
                'fieldsets__fields__rulesets__groups_or__groups_and',
            ).select_related(
                'workflow',
            )
        elif self.action in {'revert', 'complete', 'comment'}:
            queryset = queryset.select_related('workflow')
        return queryset

    @property
    def throttle_classes(self):
        if self.action == 'create_guest_performer':
            return (TaskPerformerGuestThrottle,)
        return ()

    @extend_schema(
        tags=['Tasks'],
        summary='Get task',
        description=ACCESS_TASK_RETRIEVE,
        responses={
            200: TaskSerializer,
            401: UNAUTHORIZED,
            403: FORBIDDEN,
            404: NOT_FOUND,
        },
    )
    def retrieve(self, request, *args, **kwargs):
        task = self.get_object()
        slz = self.get_serializer(task)
        if request.user.type == UserType.GUEST:
            self.identify(request.user)
            self.group(request.user)
        return self.response_ok(slz.data)

    @extend_schema(
        tags=['Tasks'],
        summary='Add performer to task',
        description=ACCESS_TASK_PERFORMER,
        request=TaskPerformerSerializer,
        responses={
            204: EMPTY,
            400: VALIDATION_ERROR,
            401: UNAUTHORIZED,
            403: FORBIDDEN,
            404: NOT_FOUND,
        },
    )
    @action(methods=('POST',), detail=True, url_path='create-performer')
    def create_performer(self, request, *args, **kwargs):
        task = self.get_object()
        request_slz = self.get_serializer(
            data=request.data,
            extra_fields={'task': task},
        )
        request_slz.is_valid(raise_exception=True)
        user_id = request_slz.validated_data['user_id']
        try:
            TaskPerformersService.create_performer(
                task=task,
                request_user=request.user,
                user_key=user_id,
                current_url=request.META.get('HTTP_X_CURRENT_URL'),
                is_superuser=request.is_superuser,
                auth_type=request.token_type,
            )
        except PerformersServiceException as ex:
            raise_validation_error(message=ex.message)
        else:
            return self.response_ok()

    @extend_schema(
        tags=['Tasks'],
        summary='Add group performer to task',
        description=ACCESS_TASK_PERFORMER,
        request=TaskGroupPerformerSerializer,
        responses={
            204: EMPTY,
            400: VALIDATION_ERROR,
            401: UNAUTHORIZED,
            403: FORBIDDEN,
            404: NOT_FOUND,
        },
    )
    @action(methods=('POST',), detail=True, url_path='create-group-performer')
    def create_group_performer(self, request, *args, **kwargs):
        task = self.get_object()
        request_slz = self.get_serializer(
            data=request.data,
            extra_fields={'task': task},
        )
        request_slz.is_valid(raise_exception=True)
        group_id = request_slz.validated_data['group_id']
        try:
            group_performer_service = GroupPerformerService(
                is_superuser=request.is_superuser,
                auth_type=request.token_type,
                task=task,
                user=request.user,
            )
            group_performer_service.create_performer(group_id=group_id)
        except GroupPerformerServiceException as ex:
            raise_validation_error(message=ex.message)
        else:
            return self.response_ok()

    @extend_schema(
        tags=['Tasks'],
        summary='Remove performer from task',
        description=ACCESS_TASK_PERFORMER,
        request=TaskPerformerSerializer,
        responses={
            204: EMPTY,
            400: VALIDATION_ERROR,
            401: UNAUTHORIZED,
            403: FORBIDDEN,
            404: NOT_FOUND,
        },
    )
    @action(methods=('POST',), detail=True, url_path='delete-performer')
    def delete_performer(self, request, *args, **kwargs):
        task = self.get_object()
        slz = self.get_serializer(
            data=request.data,
            extra_fields={'task': task},
        )
        slz.is_valid(raise_exception=True)
        user_id = slz.validated_data['user_id']
        try:
            TaskPerformersService.delete_performer(
                task=task,
                request_user=request.user,
                user_key=user_id,
                is_superuser=request.is_superuser,
                auth_type=request.token_type,
            )
        except PerformersServiceException as ex:
            raise_validation_error(message=ex.message)
        else:
            return self.response_ok()

    @extend_schema(
        tags=['Tasks'],
        summary='Remove group performer from task',
        description=ACCESS_TASK_PERFORMER,
        request=TaskGroupPerformerSerializer,
        responses={
            204: EMPTY,
            400: VALIDATION_ERROR,
            401: UNAUTHORIZED,
            403: FORBIDDEN,
            404: NOT_FOUND,
        },
    )
    @action(methods=('POST',), detail=True, url_path='delete-group-performer')
    def delete_group_performer(self, request, *args, **kwargs):
        task = self.get_object()
        request_slz = self.get_serializer(
            data=request.data,
            extra_fields={'task': task},
        )
        request_slz.is_valid(raise_exception=True)
        group_id = request_slz.validated_data['group_id']

        try:
            group_performer_service = GroupPerformerService(
                is_superuser=request.is_superuser,
                auth_type=request.token_type,
                task=task,
                user=request.user,
            )
            group_performer_service.delete_performer(group_id=group_id)
        except GroupPerformerServiceException as ex:
            raise_validation_error(message=ex.message)
        else:
            return self.response_ok()

    @extend_schema(
        tags=['Tasks'],
        summary='Add guest performer to task',
        description=ACCESS_TASK_PERFORMER,
        request=TaskGuestPerformerSerializer,
        responses={
            200: UserSerializer,
            400: VALIDATION_ERROR,
            401: UNAUTHORIZED,
            403: FORBIDDEN,
            404: NOT_FOUND,
        },
    )
    @action(methods=('POST',), detail=True, url_path='create-guest-performer')
    def create_guest_performer(self, request, *args, **kwargs):
        task = self.get_object()
        request_slz = self.get_serializer(
            data=request.data,
            extra_fields={'task': task},
        )
        request_slz.is_valid(raise_exception=True)
        email = request_slz.validated_data['email']
        try:
            user, __ = GuestPerformersService.create_performer(
                task=task,
                request_user=request.user,
                user_key=email,
                current_url=request.META.get('HTTP_X_CURRENT_URL'),
                is_superuser=request.is_superuser,
                auth_type=request.token_type,
            )
        except PerformersServiceException as ex:
            raise_validation_error(message=ex.message)
        else:
            response_slz = UserSerializer(instance=user)
            return self.response_ok(response_slz.data)

    @extend_schema(
        tags=['Tasks'],
        summary='Remove guest performer from task',
        description=ACCESS_TASK_PERFORMER,
        request=TaskGuestPerformerSerializer,
        responses={
            204: EMPTY,
            400: VALIDATION_ERROR,
            401: UNAUTHORIZED,
            403: FORBIDDEN,
            404: NOT_FOUND,
        },
    )
    @action(methods=('POST',), detail=True, url_path='delete-guest-performer')
    def delete_guest_performer(self, request, *args, **kwargs):
        task = self.get_object()
        request_slz = self.get_serializer(
            data=request.data,
            extra_fields={'task': task},
        )
        request_slz.is_valid(raise_exception=True)
        email = request_slz.validated_data['email']
        try:
            GuestPerformersService.delete_performer(
                task=task,
                request_user=request.user,
                user_key=email,
                is_superuser=request.is_superuser,
                auth_type=request.token_type,
            )
        except PerformersServiceException as ex:
            raise_validation_error(message=ex.message)
        else:
            return self.response_ok()

    @extend_schema(
        tags=['Tasks'],
        summary='Set task due date',
        description=ACCESS_TASK_PERFORMER,
        methods=['POST'],
        request=DueDateSerializer,
        responses={
            204: EMPTY,
            400: VALIDATION_ERROR,
            401: UNAUTHORIZED,
            403: FORBIDDEN,
            404: NOT_FOUND,
        },
    )
    @extend_schema(
        tags=['Tasks'],
        summary='Clear task due date',
        description=ACCESS_TASK_PERFORMER,
        methods=['DELETE'],
        request=None,
        responses={
            204: EMPTY,
            401: UNAUTHORIZED,
            403: FORBIDDEN,
            404: NOT_FOUND,
        },
    )
    @action(methods=('POST', 'DELETE'), detail=True, url_path='due-date')
    def due_date(self, request, *args, **kwargs):
        task = self.get_object()
        if request.method == 'POST':
            request_slz = self.get_serializer(
                data=request.data,
            )
            request_slz.is_valid(raise_exception=True)
            due_date = request_slz.validated_data['due_date_tsp']
        else:
            due_date = None
        service = TaskService(user=request.user, instance=task)
        try:
            service.set_due_date_directly(value=due_date)
        except TaskServiceException as ex:
            raise_validation_error(message=ex.message)
        else:
            return self.response_ok()

    @extend_schema(
        tags=['Tasks'],
        summary='List task events',
        description=ACCESS_TASK_RETRIEVE,
        parameters=WORKFLOW_EVENTS_PARAMS,
        filters=False,
        responses={
            200: WorkflowEventSerializer(many=True),
            401: UNAUTHORIZED,
            403: FORBIDDEN,
            404: NOT_FOUND,
        },
    )
    @action(methods=('GET',), detail=True, url_path='events')
    def events(self, request, *args, **kwargs):
        task = self.get_object()
        qst = (
            WorkflowEvent.objects
            .select_related('workflow')
            .prefetch_related('storage_attachments')
            .on_task(task.id)
            .type_in(WorkflowEventType.TASK_EVENTS)
        )
        qst = self.filter_queryset(qst)
        return self.paginated_response(qst)

    @extend_schema(
        tags=['Tasks'],
        summary='Revert completed task',
        description=(
            'Returns a completed task to work. A non-empty comment is '
            'required; an omitted or whitespace-only comment is invalid. '
            'The service validates the workflow and task state.\n\n'
            f'{ACCESS_TASK_REVERT}'
        ),
        request=TaskRevertRequestSerializer,
        responses={
            204: EMPTY,
            400: VALIDATION_ERROR,
            401: UNAUTHORIZED,
            403: FORBIDDEN,
            404: NOT_FOUND,
        },
    )
    @action(methods=['post'], detail=True)
    def revert(self, request, *args, **kwargs):
        task = self.get_object()
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        service = WorkflowActionService(
            workflow=task.workflow,
            user=request.user,
            auth_type=request.token_type,
            is_superuser=request.is_superuser,
        )
        try:
            service.revert(
                revert_from_task=task,
                comment=serializer.validated_data['comment'],
            )
        except WorkflowActionServiceException as ex:
            raise_validation_error(message=ex.message)
        return self.response_ok()

    @extend_schema(
        tags=['Tasks'],
        summary='Complete task',
        description=(
            'Completes the active task for the current performer. The '
            'workflow must be running; required output fields, checklist '
            'selections and child workflows must be completed. For tasks '
            'requiring all performers, each performer completes their '
            'own assignment.\n\n'
            'Build `output` keyed by field `api_name`. Read field '
            'metadata from GET /v2/tasks/{id} (`output[].api_name`, '
            '`type`, `is_required`, `selections`). Upload files first '
            'and use the returned `public_url` in Markdown links. On '
            'HTTP 400, read `details.api_name` for the failing field. '
            'Request examples below show value formats for each field '
            'type.\n\n'
            f'{ACCESS_TASK_COMPLETE}'
        ),
        request=TaskCompleteSerializer,
        examples=TASK_COMPLETE_EXAMPLES,
        responses={
            200: TaskSerializer,
            400: FIELD_VALUE_ERROR,
            401: UNAUTHORIZED,
            403: FORBIDDEN,
            404: NOT_FOUND,
        },
    )
    @action(methods=['post'], detail=True)
    def complete(self, request, *args, **kwargs):
        task = self.get_object()
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        service = WorkflowActionService(
            workflow=task.workflow,
            user=request.user,
            auth_type=request.token_type,
            is_superuser=request.is_superuser,
        )
        try:
            task = service.complete_task_for_user(
                task=task,
                fields_values=serializer.validated_data.get('output'),
            )
            service.check_delay_workflow()
        except FieldRuleCheckServiceException as ex:
            raise_validation_error(
                message=ex.message,
                api_name=ex.field_api_name,
            )
        except (
            WorkflowActionServiceException,
            FieldsetServiceException,
        ) as ex:
            raise_validation_error(message=ex.message)
        except TaskFieldException as ex:
            raise_validation_error(
                message=ex.message,
                api_name=ex.api_name,
            )
        response_slz = TaskSerializer(
            instance=Task.objects.prefetch_related(
                Prefetch(
                    lookup='output',
                    queryset=TaskField.objects.filter(
                        fieldset__isnull=True,
                    ).prefetch_related(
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
                        'storage_attachments',
                        'rulesets__groups_or__groups_and',
                    ),
                ),
                Prefetch(
                    'fieldsets__fields__selections',
                    queryset=FieldSelection.objects.order_by('id'),
                    to_attr='selections_values',
                ),
                Prefetch(
                    'fieldsets__fields__dataset__items',
                    queryset=DatasetItem.objects.order_by('order'),
                    to_attr='dataset_values',
                ),
                'fieldsets__rulesets__groups_or__groups_and',
                'fieldsets__rulesets__fields',
                'fieldsets__fields__rulesets__groups_or__groups_and',
            ).get(pk=task.pk),
            context={'user': request.user},
        )
        return self.response_ok(response_slz.data)

    @extend_schema(
        tags=['Tasks'],
        summary='Add comment to task',
        description=ACCESS_TASK_COMMENT,
        request=CommentCreateSerializer,
        responses={
            200: WorkflowEventSerializer,
            400: VALIDATION_ERROR,
            401: UNAUTHORIZED,
            403: FORBIDDEN,
            404: NOT_FOUND,
        },
    )
    @action(methods=['post'], detail=True)
    def comment(self, request, *args, **kwargs):
        task = self.get_object()
        slz = self.get_serializer(
            data=request.data,
            extra_fields={'workflow': task.workflow},
        )
        slz.is_valid(raise_exception=True)
        service = CommentService(
            user=request.user,
            auth_type=request.token_type,
            is_superuser=request.is_superuser,
        )
        try:
            event = service.create(
                task=task,
                **slz.validated_data,
            )
        except CommentServiceException as ex:
            raise_validation_error(message=ex.message)
        return self.response_ok(
            WorkflowEventSerializer(instance=event).data,
        )

    @extend_schema(
        tags=['Tasks'],
        summary='Webhook payload example',
        description=ACCESS_AUTH,
        parameters=TASK_WEBHOOK_EXAMPLE_PARAMS,
        responses={
            200: TaskWebhookPayloadExampleSerializer,
            400: FIELD_VALIDATION_ERROR,
            401: UNAUTHORIZED,
            403: FORBIDDEN,
            404: OpenApiResponse(
                description='Not found; empty response body.',
            ),
        },
    )
    @action(methods=['get'], url_path='webhook-example', detail=False)
    def webhook_example(self, request, *args, **kwargs):
        task = self.filter_queryset(self.get_queryset()).first()
        if not task:
            return self.response_not_found()
        return self.response_ok(
            {
                'hook': {
                    "event": (
                        HookEvent.TASK_COMPLETED if task.is_completed
                        else HookEvent.TASK_RETURNED
                    ),
                    'id': 123,
                    "target": 'https://example.com/webhooks/',
                },
                **task.webhook_payload(),
            },
        )
