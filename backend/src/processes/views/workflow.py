from typing import Optional, List

from drf_spectacular.utils import (
    OpenApiExample,
    OpenApiResponse,
    extend_schema,
)
from rest_framework.decorators import action
from rest_framework.generics import (
    get_object_or_404,
)
from rest_framework.mixins import ListModelMixin, UpdateModelMixin
from rest_framework.pagination import LimitOffsetPagination
from rest_framework.viewsets import GenericViewSet

from src.accounts.enums import UserType
from src.accounts.permissions import (
    AccountOwnerPermission,
    BillingPlanPermission,
    ExpiredSubscriptionPermission,
    UserIsAdminOrAccountOwner,
    UsersOverlimitedPermission,
)
from src.analysis.actions import WorkflowActions
from src.analysis.services import AnalyticService
from src.generics.filters import PneumaticFilterBackend
from src.generics.mixins.views import CustomViewSetMixin
from src.generics.paginations import DefaultPagination
from src.generics.permissions import (
    DenyAll,
    IsAuthenticated,
    UserIsAuthenticated,
)
from src.logs.events import AuditEventService
from src.openapi.permission_docs import (
    ACCESS_ACCOUNT_OWNER,
    ACCESS_AUTH,
    ACCESS_WORKFLOW_COMMENT,
    ACCESS_WORKFLOW_EVENTS,
    ACCESS_WORKFLOW_MEMBER,
    ACCESS_WORKFLOW_OWNER,
)
from src.openapi.responses import (
    EMPTY,
    FIELD_VALIDATION_ERROR,
    FORBIDDEN,
    NOT_FOUND,
    UNAUTHORIZED,
    VALIDATION_ERROR,
)
from src.openapi.parameters import (
    WORKFLOW_EVENTS_PARAMS,
    WORKFLOW_FIELDS_PARAMS,
    WORKFLOW_LIST_PARAMS,
)
from src.openapi.misc_contract_serializers import (
    WORKFLOW_WEBHOOK_EXAMPLE_PARAMS,
)
from src.openapi.serializers import WorkflowWebhookExampleSerializer
from src.openapi.helpers import access_description
from src.processes.enums import (
    WorkflowEventType,
)
from src.processes.filters import (
    WorkflowEventFilter,
    WorkflowWebhookFilterSet,
)
from src.processes.models.workflows.event import WorkflowEvent
from src.processes.models.workflows.workflow import Workflow
from src.processes.paginations import WorkflowListPagination
from src.processes.permissions import (
    GuestWorkflowEventsPermission,
    GuestWorkflowPermission,
    WorkflowCommentPermission,
    WorkflowMemberOrViewerPermission,
    WorkflowOwnerPermission,
)
from src.processes.serializers.comments import CommentCreateSerializer
from src.processes.serializers.workflows.events import WorkflowEventSerializer
from src.processes.serializers.workflows.workflow import (
    WorkflowDetailsSerializer,
    WorkflowFieldsFilterSerializer,
    WorkflowFieldsSerializer,
    WorkflowFinishSerializer,
    WorkflowListFilterSerializer,
    WorkflowListSerializer,
    WorkflowReturnToTaskSerializer,
    WorkflowSnoozeSerializer,
    WorkflowUpdateSerializer,
)
from src.processes.services.events import CommentService
from src.processes.services.exceptions import (
    CommentServiceException,
    FieldRuleCheckServiceException,
    FieldsetServiceException,
    WorkflowActionServiceException,
)


from src.processes.services.workflow_action import WorkflowActionService
from src.processes.services.workflows.workflow import WorkflowService
from src.processes.queries import (
    WorkflowPermissionQuery,
)
from src.processes.services.workflow_permissions import (
    WorkflowPermissionService,
)
from src.utils.validation import raise_validation_error
from src.webhooks.enums import HookEvent


class WorkflowViewSet(
    CustomViewSetMixin,
    ListModelMixin,
    UpdateModelMixin,
    GenericViewSet,
):

    serializer_class = WorkflowListSerializer
    filter_backends = (PneumaticFilterBackend, )
    action_serializer_classes = {
        'retrieve': WorkflowDetailsSerializer,
        'comment': CommentCreateSerializer,
        'return_to': WorkflowReturnToTaskSerializer,
        'finish': WorkflowFinishSerializer,
        'update': WorkflowUpdateSerializer,
        'partial_update': WorkflowUpdateSerializer,
        'list': WorkflowListSerializer,
        'fields': WorkflowFieldsSerializer,
        'snooze': WorkflowDetailsSerializer,
        'events': WorkflowEventSerializer,
        'resume': WorkflowDetailsSerializer,
    }
    action_filterset_classes = {
        'events': WorkflowEventFilter,
        'webhook_example': WorkflowWebhookFilterSet,
    }

    action_paginator_classes = {
        'events': LimitOffsetPagination,
        'fields': DefaultPagination,
        'list': WorkflowListPagination,
    }

    def get_serializer_context(self, **kwargs):
        context = super().get_serializer_context(**kwargs)
        if getattr(self, 'swagger_fake_view', False):
            return context
        context['user'] = self.request.user
        context['account'] = self.request.user.account
        context['is_superuser'] = self.request.is_superuser
        context['auth_type'] = self.request.token_type
        if self.request.user.is_guest:
            context['guest_task_id'] = self.request.task_id
        return context

    def get_queryset(self):
        if getattr(self, 'swagger_fake_view', False):
            return Workflow.objects.none()
        user = self.request.user
        queryset = Workflow.objects.on_account(user.account_id)
        if self.action == 'webhook_example':
            queryset = queryset.filter(
                WorkflowPermissionQuery.change_q(user.id),
            ).order_by('-date_created')
        return self.prefetch_queryset(queryset)

    def prefetch_queryset(
        self,
        queryset,
        extra_fields: Optional[List[str]] = None,
    ):
        if self.action in (
            'retrieve',
            'snooze',
            'resume',
            'partial_update',
        ):
            extra_fields = [
                'kickoff__output__selections',
                'kickoff__output__rulesets__groups_or__groups_and',
                'kickoff__fieldsets__rulesets__groups_or__groups_and',
                'kickoff__fieldsets__rulesets__fields',
                'kickoff__fieldsets__fields__rulesets__groups_or__groups_and',
            ]
        else:
            extra_fields = None
        return super().prefetch_queryset(
            queryset=queryset,
            extra_fields=extra_fields,
        )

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

    def get_permissions(self):
        if self.action == 'list':
            return (
                UserIsAuthenticated(),
                BillingPlanPermission(),
                ExpiredSubscriptionPermission(),
            )
        if self.action == 'fields':
            return (
                AccountOwnerPermission(),
                BillingPlanPermission(),
                ExpiredSubscriptionPermission(),
            )
        if self.action == 'retrieve':
            return (
                UserIsAuthenticated(),
                BillingPlanPermission(),
                ExpiredSubscriptionPermission(),
                WorkflowMemberOrViewerPermission(),
            )
        if self.action in (
            'destroy',
            'terminate',
            'resume',
            'snooze',
            'finish',
            'return_to',
        ):
            return (
                UserIsAuthenticated(),
                BillingPlanPermission(),
                ExpiredSubscriptionPermission(),
                UserIsAdminOrAccountOwner(),
                WorkflowOwnerPermission(),
                UsersOverlimitedPermission(),
            )
        if self.action in ('partial_update', 'update'):
            return (
                UserIsAuthenticated(),
                BillingPlanPermission(),
                ExpiredSubscriptionPermission(),
                WorkflowOwnerPermission(),
                UsersOverlimitedPermission(),
            )
        if self.action == 'comment':
            return (
                IsAuthenticated(),
                BillingPlanPermission(),
                ExpiredSubscriptionPermission(),
                UsersOverlimitedPermission(),
                GuestWorkflowPermission(),
                WorkflowCommentPermission(),
            )
        if self.action == 'complete':
            return (
                IsAuthenticated(),
                BillingPlanPermission(),
                ExpiredSubscriptionPermission(),
                UsersOverlimitedPermission(),
                GuestWorkflowPermission(),
            )
        if self.action == 'events':
            return (
                IsAuthenticated(),
                BillingPlanPermission(),
                ExpiredSubscriptionPermission(),
                GuestWorkflowEventsPermission(),
                WorkflowMemberOrViewerPermission(),
            )
        if self.action == 'webhook_example':
            return (
                UserIsAuthenticated(),
                ExpiredSubscriptionPermission(),
                BillingPlanPermission(),
            )
        # Safety fallthrough: any unmatched action is denied by default
        # to prevent accidental exposure of new endpoints.
        return (DenyAll(),)

    @extend_schema(
        tags=['Workflows'],
        summary='List workflows',
        description=ACCESS_AUTH,
        parameters=WORKFLOW_LIST_PARAMS,
        responses={
            200: WorkflowListSerializer,
            400: VALIDATION_ERROR,
            401: UNAUTHORIZED,
            403: FORBIDDEN,
        },
    )
    def list(self, request, *args, **kwargs):
        filter_slz = WorkflowListFilterSerializer(data=request.GET)
        filter_slz.is_valid(raise_exception=True)
        qst = Workflow.objects.raw_list_query(
            **filter_slz.validated_data,
            account_id=request.user.account_id,
            user_id=request.user.id,
        )
        page = self.paginate_queryset(qst)
        instances = page if page is not None else qst
        wf_ids = [w.id for w in instances]
        owners_map = (
            WorkflowPermissionService.get_users_with_change_map(wf_ids)
            if wf_ids else {}
        )
        serializer = self.get_serializer(
            instances,
            many=True,
            extra_fields={'owners_map': owners_map},
        )
        if page is not None:
            return self.get_paginated_response(serializer.data)
        return self.response_ok(serializer.data)

    @extend_schema(
        tags=['Workflows'],
        summary='Get workflow',
        description=ACCESS_WORKFLOW_MEMBER,
        responses={
            200: WorkflowDetailsSerializer,
            401: UNAUTHORIZED,
            403: FORBIDDEN,
            404: NOT_FOUND,
        },
    )
    def retrieve(self, request, pk=None):
        queryset = self.get_queryset()
        instance = get_object_or_404(queryset, id=pk)
        serializer = self.get_serializer(instance)
        return self.response_ok(serializer.data)

    @extend_schema(
        tags=['Workflows'],
        summary='Update workflow',
        description=access_description(
            'UserIsAuthenticated',
            'ExpiredSubscriptionPermission',
            'BillingPlanPermission',
            'WorkflowOwnerPermission',
            'UsersOverlimitedPermission',
        ),
        request=WorkflowUpdateSerializer,
        responses={
            200: WorkflowDetailsSerializer,
            400: VALIDATION_ERROR,
            401: UNAUTHORIZED,
            403: FORBIDDEN,
            404: NOT_FOUND,
        },
    )
    def partial_update(self, request, *args, **kwargs):
        queryset = self.get_queryset()
        workflow = get_object_or_404(queryset, id=kwargs.get('pk'))

        serializer = self.get_serializer(
            instance=workflow,
            data=request.data,
        )
        serializer.is_valid(raise_exception=True)
        is_urgent = serializer.validated_data.get('is_urgent')
        is_urgent_changed = (
            is_urgent is not None and is_urgent != workflow.is_urgent
        )
        service = WorkflowService(
            instance=workflow,
            user=request.user,
        )
        try:
            workflow = service.update(serializer.validated_data)
        except FieldRuleCheckServiceException as ex:
            raise_validation_error(
                message=ex.message,
                api_name=ex.field_api_name,
            )
        except FieldsetServiceException as ex:
            raise_validation_error(message=ex.message)
        AnalyticService.workflows_updated(
            workflow=workflow,
            auth_type=request.token_type,
            is_superuser=request.is_superuser,
            user=request.user,
        )
        AuditEventService.workflow_updated(
            user=request.user,
            auth_type=request.token_type,
            workflow=workflow,
            update_kwargs=serializer.validated_data,
        )
        if is_urgent_changed:
            AnalyticService.workflows_urgent(
                workflow=workflow,
                auth_type=request.token_type,
                is_superuser=request.is_superuser,
                user=request.user,
                action=(
                    WorkflowActions.marked if is_urgent else
                    WorkflowActions.unmarked
                ),
            )
        return self.response_ok(
            WorkflowDetailsSerializer(instance=workflow).data,
        )

    @extend_schema(
        tags=['Workflows'],
        summary='Update workflow (PUT alias)',
        description=(
            'Legacy alias of PATCH /workflows/{id}; omitted fields retain '
            'their current values. Requires workflow owner access, an '
            'active subscription and an account within its user limit.'
        ),
        request=WorkflowUpdateSerializer,
        responses={
            200: WorkflowDetailsSerializer,
            400: VALIDATION_ERROR,
            401: UNAUTHORIZED,
            403: FORBIDDEN,
            404: NOT_FOUND,
        },
    )
    def update(self, request, *args, **kwargs):
        return self.partial_update(request, *args, **kwargs)

    @extend_schema(
        tags=['Workflows'],
        summary='Add comment to workflow',
        description=ACCESS_WORKFLOW_COMMENT,
        request=CommentCreateSerializer,
        responses={
            200: WorkflowEventSerializer,
            400: VALIDATION_ERROR,
            401: UNAUTHORIZED,
            403: FORBIDDEN,
        },
    )
    @action(methods=['post'], detail=True)
    def comment(self, request, *args, **kwargs):
        workflow = self.get_object()
        slz = self.get_serializer(
            data=request.data,
            extra_fields={'workflow': workflow},
        )
        slz.is_valid(raise_exception=True)
        service = CommentService(
            user=request.user,
            auth_type=request.token_type,
            is_superuser=request.is_superuser,
        )
        task = workflow.tasks.active_or_delayed().order_by('-number').first()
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
        tags=['Workflows'],
        summary='Return workflow to previous task',
        description=ACCESS_WORKFLOW_OWNER,
        request=WorkflowReturnToTaskSerializer,
        responses={
            204: EMPTY,
            400: VALIDATION_ERROR,
            401: UNAUTHORIZED,
            403: FORBIDDEN,
            404: NOT_FOUND,
        },
    )
    @action(methods=['post'], detail=True, url_path='return-to')
    def return_to(self, request, **kwargs):
        workflow = self.get_object()
        serializer = self.get_serializer(
            data=request.data,
            extra_fields={'workflow': workflow},
        )
        serializer.is_valid(raise_exception=True)
        service = WorkflowActionService(
            workflow=workflow,
            user=request.user,
            auth_type=request.token_type,
            is_superuser=request.is_superuser,
        )
        try:
            service.return_to(
                revert_to_task=serializer.validated_data['task'],
            )
        except WorkflowActionServiceException as ex:
            raise_validation_error(message=ex.message)
        return self.response_ok()

    @extend_schema(
        tags=['Workflows'],
        summary='Terminate workflow',
        description=ACCESS_WORKFLOW_OWNER,
        responses={
            204: EMPTY,
            401: UNAUTHORIZED,
            403: FORBIDDEN,
            404: NOT_FOUND,
        },
    )
    def destroy(self, request, *args, **kwargs):
        service = WorkflowActionService(
            workflow=self.get_object(),
            user=request.user,
            auth_type=request.token_type,
            is_superuser=request.is_superuser,
        )
        try:
            service.terminate_workflow()
        except WorkflowActionServiceException as ex:
            raise_validation_error(message=ex.message)
        return self.response_ok()

    @extend_schema(
        tags=['Workflows'],
        summary='Resume snoozed workflow',
        description=ACCESS_WORKFLOW_OWNER,
        request=None,
        responses={
            200: WorkflowDetailsSerializer,
            401: UNAUTHORIZED,
            403: FORBIDDEN,
            404: NOT_FOUND,
        },
    )
    @action(methods=['post'], detail=True)
    def resume(self, request, *args, **kwargs):
        workflow = self.get_object()
        service = WorkflowActionService(
            workflow=workflow,
            user=request.user,
            auth_type=request.token_type,
            is_superuser=request.is_superuser,
        )
        try:
            service.force_resume_workflow()
        except WorkflowActionServiceException as ex:
            raise_validation_error(message=ex.message)
        serializer = self.get_serializer(workflow)
        return self.response_ok(serializer.data)

    @extend_schema(
        tags=['Workflows'],
        summary='Force-complete workflow',
        description=(
            'Force-completes a workflow that is not already completed '
            'and has finalizable=true. Returns 400 otherwise.\n\n'
            f'{ACCESS_WORKFLOW_OWNER}'
        ),
        request=WorkflowFinishSerializer,
        responses={
            204: EMPTY,
            400: VALIDATION_ERROR,
            401: UNAUTHORIZED,
            403: FORBIDDEN,
            404: NOT_FOUND,
        },
    )
    @action(methods=['post'], detail=True)
    def finish(self, request, *args, **kwargs):
        workflow = self.get_object()
        serializer = self.get_serializer(
            instance=workflow,
            data=request.data,
        )
        serializer.is_valid(raise_exception=True)
        service = WorkflowActionService(
            workflow=workflow,
            user=request.user,
            auth_type=request.token_type,
            is_superuser=request.is_superuser,
        )
        service.force_complete_workflow()
        AnalyticService.workflows_ended(
            user=request.user,
            workflow=workflow,
            auth_type=request.token_type,
            is_superuser=request.is_superuser,
        )
        return self.response_ok()

    @extend_schema(
        tags=['Workflows'],
        summary='List workflow fields',
        description=ACCESS_ACCOUNT_OWNER,
        parameters=WORKFLOW_FIELDS_PARAMS,
        filters=False,
        responses={
            200: WorkflowFieldsSerializer(many=True),
            400: VALIDATION_ERROR,
            401: UNAUTHORIZED,
            403: FORBIDDEN,
        },
    )
    @action(methods=['get'], detail=False)
    def fields(self, request, *args, **kwargs):
        filter_slz = WorkflowFieldsFilterSerializer(data=request.GET)
        filter_slz.is_valid(raise_exception=True)
        qst = Workflow.objects.fields_query(
            **filter_slz.validated_data,
            account_id=request.user.account_id,
        )
        return self.paginated_response(qst)

    @extend_schema(
        tags=['Workflows'],
        summary='Snooze workflow',
        description=ACCESS_WORKFLOW_OWNER,
        request=WorkflowSnoozeSerializer,
        responses={
            200: WorkflowDetailsSerializer,
            400: VALIDATION_ERROR,
            401: UNAUTHORIZED,
            403: FORBIDDEN,
            404: NOT_FOUND,
        },
    )
    @action(methods=['post'], detail=True)
    def snooze(self, request, *args, **kwargs):
        request_slz = WorkflowSnoozeSerializer(data=request.data)
        request_slz.is_valid(raise_exception=True)
        workflow = self.get_object()
        service = WorkflowActionService(
            workflow=workflow,
            user=request.user,
            auth_type=request.token_type,
            is_superuser=request.is_superuser,
        )
        try:
            service.force_delay_workflow(
                date=request_slz.validated_data['date'],
            )
        except WorkflowActionServiceException as ex:
            raise_validation_error(message=ex.message)
        serializer = self.get_serializer(workflow)
        return self.response_ok(serializer.data)

    @extend_schema(
        tags=['Workflows'],
        summary='List workflow events',
        description=ACCESS_WORKFLOW_EVENTS,
        parameters=WORKFLOW_EVENTS_PARAMS,
        filters=False,
        responses={
            200: WorkflowEventSerializer(many=True),
            400: OpenApiResponse(
                response=FIELD_VALIDATION_ERROR.response,
                description='Workflow event filter validation errors.',
                examples=[OpenApiExample(
                    'Invalid ordering',
                    value={'ordering': [
                        'Select a valid choice. invalid is not one of the '
                        'available choices.',
                    ]},
                    response_only=True,
                )],
            ),
            401: UNAUTHORIZED,
            403: FORBIDDEN,
            404: NOT_FOUND,
        },
    )
    @action(methods=['get'], detail=True)
    def events(self, request, *args, **kwargs):
        workflow = self.get_object()
        qst = WorkflowEvent.objects.select_related(
            'workflow',
        ).on_workflow(
            workflow.id,
        ).exclude_type(WorkflowEventType.RUN)
        if self.request.user.type == UserType.GUEST:
            qst = qst.by_task(
                self.request.task_id,
            ).exclude(type=WorkflowEventType.TASK_START)
        qst = self.filter_queryset(qst)
        return self.paginated_response(qst)

    @extend_schema(
        tags=['Workflows'],
        summary='Webhook payload example',
        description=ACCESS_AUTH,
        parameters=WORKFLOW_WEBHOOK_EXAMPLE_PARAMS,
        responses={
            200: WorkflowWebhookExampleSerializer,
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
        workflow = self.filter_queryset(self.get_queryset()).first()
        if not workflow:
            return self.response_not_found()
        return self.response_ok(
            {
                'hook': {
                    "event": (
                        HookEvent.WORKFLOW_COMPLETED if workflow.is_completed
                        else HookEvent.WORKFLOW_STARTED
                    ),
                    'id': 123,
                    "target": 'https://example.com/webhooks/',
                },
                **workflow.webhook_payload(),
            },
        )
