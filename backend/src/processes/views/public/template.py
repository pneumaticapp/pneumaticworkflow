from django.conf import settings
from drf_spectacular.utils import extend_schema
from rest_framework.decorators import action
from rest_framework.viewsets import GenericViewSet

from src.authentication.enums import AuthTokenType
from src.generics.mixins.views import (
    AnonymousWorkflowMixin,
    CustomViewSetMixin,
)
from src.openapi.examples import TEMPLATE_PUBLIC_RUN_EXAMPLES
from src.openapi.permission_docs import ACCESS_PUBLIC_TEMPLATE
from src.openapi.public_contract_serializers import (
    PublicTemplateRunRequestSerializer,
)
from src.openapi.responses import (
    EMPTY,
    FORBIDDEN,
    UNAUTHORIZED,
    VALIDATION_ERROR,
)
from src.processes.models.templates.template import Template
from src.processes.permissions import PublicTemplatePermission
from src.processes.serializers.templates.public.template import (
    PublicTemplateResponseSerializer,
    PublicTemplateRunResponseSerializer,
    PublicTemplateSerializer,
)
from src.processes.serializers.workflows.external.workflow import (
    ExternalWorkflowCreateSerializer,
    SecuredExternalWorkflowCreateSerializer,
)
from src.processes.services.exceptions import (
    FieldRuleCheckServiceException,
    FieldsetServiceException,
    WorkflowServiceException,
)
from src.processes.services.workflow_action import (
    WorkflowActionService,
)
from src.processes.services.workflows.workflow import (
    WorkflowService,
)
from src.processes.utils.common import get_user_agent
from src.utils.validation import raise_validation_error


class PublicTemplateViewSet(
    CustomViewSetMixin,
    AnonymousWorkflowMixin,
    GenericViewSet,
):
    permission_classes = (PublicTemplatePermission,)
    queryset = Template.objects.all()
    action_serializer_classes = {
        'retrieve': PublicTemplateSerializer,
    }

    def get_object(self):
        obj = self.request.public_template
        self.check_object_permissions(self.request, obj)
        return obj

    @extend_schema(
        tags=['Templates Public'],
        summary='Get public template',
        description=ACCESS_PUBLIC_TEMPLATE,
        auth=[{'publicTemplateAuth': []}],
        responses={
            200: PublicTemplateResponseSerializer,
            401: UNAUTHORIZED,
            403: FORBIDDEN,
        },
    )
    def retrieve(self, request, *args, **kwargs):
        template = self.get_object()
        if not settings.PROJECT_CONF['CAPTCHA']:
            show_captcha = False
        else:
            workflow_exists = self.anonymous_user_workflow_exists(
                request=request,
                template=template,
            )
            show_captcha = workflow_exists in {True, None}
        serializer = self.get_serializer(instance=template)
        response_data = serializer.data
        response_data['show_captcha'] = show_captcha
        return self.response_ok(response_data)

    @extend_schema(
        tags=['Templates Public'],
        summary='Run public template',
        description=(
            f'{ACCESS_PUBLIC_TEMPLATE}\n\n'
            'Check GET /templates/public for this visitor first. captcha is '
            'required only when show_captcha=true. Otherwise it is ignored '
            'and may be omitted, empty or null. Public tokens return 200 '
            'with redirect_url; embedded tokens return an empty 204.'
        ),
        auth=[{'publicTemplateAuth': []}],
        request=PublicTemplateRunRequestSerializer,
        examples=TEMPLATE_PUBLIC_RUN_EXAMPLES,
        responses={
            200: PublicTemplateRunResponseSerializer,
            204: EMPTY,
            400: VALIDATION_ERROR,
            401: UNAUTHORIZED,
            403: FORBIDDEN,
        },
    )
    @action(methods=['post'], detail=False)
    def run(self, request, *args, **kwargs):
        template = self.get_object()
        account = template.account
        user = account.get_owner()
        workflow_exists = self.anonymous_user_workflow_exists(
            request=request,
            template=template,
        )
        captcha_required = workflow_exists in {True, None}
        if settings.PROJECT_CONF['CAPTCHA'] and captcha_required:
            serializer_cls = SecuredExternalWorkflowCreateSerializer
        else:
            request.data.pop('captcha', None)
            serializer_cls = ExternalWorkflowCreateSerializer
        serializer = serializer_cls(
            data=request.data,
            context={'request': request},  # for ReCaptchaV2Field
        )
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        service = WorkflowService(
            user=user,
            is_superuser=request.is_superuser,
            auth_type=request.token_type,
        )
        anonymous_id = self.request.data.get(
            'anonymous_id', self.get_user_ip(request),
        )
        try:
            workflow = service.create(
                instance_template=template,
                kickoff_fields_data=data['fields'],
                is_external=True,
                user_agent=get_user_agent(request),
                anonymous_id=anonymous_id,
            )
        except WorkflowServiceException as ex:
            raise_validation_error(ex.message)
        except FieldRuleCheckServiceException as ex:
            raise_validation_error(
                message=ex.message,
                api_name=ex.field_api_name,
            )
        except FieldsetServiceException as ex:
            raise_validation_error(message=ex.message)

        workflow_action_service = WorkflowActionService(
            workflow=workflow,
            user=user,
            is_superuser=request.is_superuser,
            auth_type=request.token_type,
        )
        workflow_action_service.start_workflow()

        self.inc_anonymous_user_workflow_counter(request, template)
        if request.token_type == AuthTokenType.PUBLIC:
            redirect_url = None
            if account.is_subscribed and template.public_success_url:
                redirect_url = template.public_success_url
            return self.response_ok(data={'redirect_url': redirect_url})
        return self.response_ok()
