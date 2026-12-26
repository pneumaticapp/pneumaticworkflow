from django.conf import settings
from django.contrib.auth import get_user_model
from django.http import Http404
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import (
    OpenApiParameter,
    OpenApiResponse,
    extend_schema,
    extend_schema_view,
)
from rest_framework.decorators import action
from rest_framework.mixins import ListModelMixin, RetrieveModelMixin
from rest_framework.pagination import LimitOffsetPagination
from rest_framework.permissions import AllowAny
from rest_framework.serializers import ValidationError
from rest_framework.viewsets import GenericViewSet

from src.accounts.enums import (
    UserInviteStatus,
)
from src.accounts.filters import UsersListFilterSet
from src.accounts.models import UserInvite
from src.accounts.permissions import (
    AccountOwnerPermission,
    BillingPlanPermission,
    ExpiredSubscriptionPermission,
    UserIsAdminOrAccountOwner,
)
from src.accounts.queries import CountTemplatesByUserQuery
from src.accounts.messages import MSG_A_0052
from src.accounts.serializers.accounts import AccountCacheSerializer
from src.accounts.serializers.user import (
    UserCreateSerializer,
    UserPrivilegesSerializer,
    UserSerializer,
    VacationActivateSerializer,
)
from src.accounts.serializers.users import (
    AcceptTransferSerializer,
    ReassignSerializer,
)
from src.accounts.services.account import AccountService
from src.accounts.services.exceptions import (
    AlreadyAcceptedInviteException,
    InvalidTransferTokenException,
    ReassignServiceException,
    UserServiceException,
)
from src.accounts.services.reassign import (
    ReassignService,
)
from src.accounts.services.user import UserService
from src.accounts.services.user_transfer import (
    UserTransferService,
)
from src.accounts.services.vacation import (
    VacationDelegationService,
)
from src.analysis.mixins import BaseIdentifyMixin
from src.executor import RawSqlExecutor
from src.generics.filters import PneumaticFilterBackend
from src.generics.mixins.views import (
    CustomViewSetMixin,
)
from src.generics.permissions import (
    IsAuthenticated,
    UserIsAuthenticated,
)
from src.logs.events import AuditEventService
from src.openapi.permission_docs import (
    ACCESS_ACCOUNT_OWNER,
    ACCESS_ADMIN_BASE,
    ACCESS_AUTH_LITE,
)
from src.openapi.serializers import CountResponseSerializer
from src.openapi.responses import (
    EMPTY,
    FILTER_VALIDATION_ERROR,
    FORBIDDEN,
    NOT_FOUND,
    UNAUTHORIZED,
    VALIDATION_ERROR,
)
from src.openapi.parameters import USERS_LIST_PARAMS
from src.utils.validation import raise_validation_error

UserModel = get_user_model()


@extend_schema_view(
    list=extend_schema(
        tags=['Accounts'],
        summary='List users',
        description=ACCESS_AUTH_LITE,
        parameters=USERS_LIST_PARAMS,
        responses={
            200: UserSerializer,
            400: FILTER_VALIDATION_ERROR,
            401: UNAUTHORIZED,
            403: FORBIDDEN,
        },
    ),
    retrieve=extend_schema(
        tags=['Accounts'],
        summary='Get user',
        description=ACCESS_ADMIN_BASE,
        responses={
            200: UserSerializer,
            401: UNAUTHORIZED,
            403: FORBIDDEN,
            404: NOT_FOUND,
        },
    ),
)
class UsersViewSet(
    CustomViewSetMixin,
    RetrieveModelMixin,
    ListModelMixin,
    GenericViewSet,
    BaseIdentifyMixin,
):
    serializer_class = UserSerializer
    pagination_class = LimitOffsetPagination
    filter_backends = [PneumaticFilterBackend]
    action_serializer_classes = {
        'create': UserCreateSerializer,
        'reassign': ReassignSerializer,
        'privileges': UserPrivilegesSerializer,
        'activate_vacation': VacationActivateSerializer,
    }
    action_filterset_classes = {
        'list': UsersListFilterSet,
        'privileges': UsersListFilterSet,
    }

    def get_permissions(self):
        if self.action == 'transfer':
            return (AllowAny(),)
        if self.action in {'list', 'active_count'}:
            return (
                IsAuthenticated(),
                BillingPlanPermission(),
            )
        if self.action == 'privileges':
            return (
                AccountOwnerPermission(),
                ExpiredSubscriptionPermission(),
                BillingPlanPermission(),
            )
        if self.action in {
            'activate_vacation',
            'deactivate_vacation',
        }:
            return (
                UserIsAuthenticated(),
                BillingPlanPermission(),
                ExpiredSubscriptionPermission(),
                UserIsAdminOrAccountOwner(),
            )
        return (
            UserIsAuthenticated(),
            BillingPlanPermission(),
            ExpiredSubscriptionPermission(),
            UserIsAdminOrAccountOwner(),
        )

    def get_serializer_context(self, **kwargs):
        context = super().get_serializer_context(**kwargs)
        if getattr(self, 'swagger_fake_view', False):
            return context
        context['account'] = self.request.user.account
        context['user'] = self.request.user
        return context

    def prefetch_queryset(self, queryset, extra_fields=None):
        if self.action in {'list', 'delete'}:
            extra_fields = (
                'user_groups',
                'incoming_invites',
                'subordinates',
                'vacations',
                'vacations__substitute_group__users',
            )
        elif self.action == 'privileges':
            queryset = queryset.prefetch_related(
                'user_groups',
                'incoming_invites',
                'subordinates',
                'vacations',
                'vacations__substitute_group__users',
            )
        return super().prefetch_queryset(
            queryset=queryset,
            extra_fields=extra_fields,
        )

    def get_queryset(self):
        if getattr(self, 'swagger_fake_view', False):
            return UserModel.objects.none()
        account_id = self.request.user.account_id
        user = self.request.user
        if self.action == 'transfer':
            queryset = UserModel.objects.all()
        elif self.action in {
            'list', 'privileges',
        }:
            queryset = (
                UserModel.include_inactive
                .all_account_users(account_id)
            )
        elif self.action == 'toggle_admin':
            queryset = (
                UserModel.objects
                .on_account(account_id)
                .exclude(is_account_owner=True)
                .exclude(id=user.id)
            )
        else:
            queryset = UserModel.objects.on_account(account_id)
        return self.prefetch_queryset(queryset)

    @extend_schema(
        tags=['Accounts'],
        summary='Create user (invite)',
        description=ACCESS_ADMIN_BASE,
        request=UserCreateSerializer,
        responses={
            200: UserSerializer,
            400: VALIDATION_ERROR,
            401: UNAUTHORIZED,
            403: FORBIDDEN,
        },
    )
    def create(self, request, *args, **kwargs):
        slz = self.get_serializer(data=request.data)
        slz.is_valid(raise_exception=True)
        service = UserService(
            user=request.user,
            is_superuser=request.is_superuser,
            auth_type=request.token_type,
        )
        try:
            user = service.create(
                account=request.user.account,
                **slz.validated_data,
            )
        except UserServiceException as ex:
            raise_validation_error(message=ex.message)
        # Here and not in UserService.create: the sign up and the tenant
        # owner go through the same method and are not an admin action.
        AuditEventService.user_created(
            user=request.user,
            auth_type=request.token_type,
            target=user,
        )
        return self.response_ok(UserSerializer(instance=user).data)

    @extend_schema(
        tags=['Accounts'],
        summary='Update user',
        description=ACCESS_ADMIN_BASE,
        request=UserSerializer,
        responses={
            200: UserSerializer,
            400: VALIDATION_ERROR,
            401: UNAUTHORIZED,
            403: FORBIDDEN,
            404: NOT_FOUND,
        },
    )
    def update(self, request, *args, **kwargs):
        user = self.get_object()
        slz = self.get_serializer(
            instance=user,
            data=request.data,
        )
        slz.is_valid(raise_exception=True)
        service = UserService(
            user=request.user,
            instance=user,
            is_superuser=request.is_superuser,
            auth_type=request.token_type,
        )
        try:
            user = service.partial_update(
                **slz.validated_data,
                force_save=True,
            )
        except UserServiceException as ex:
            raise_validation_error(message=ex.message)
        return self.response_ok(UserSerializer(instance=user).data)

    @extend_schema(
        tags=['Accounts'],
        summary='Partial update user',
        description=ACCESS_ADMIN_BASE,
        request=UserSerializer,
        responses={
            200: UserSerializer,
            400: VALIDATION_ERROR,
            401: UNAUTHORIZED,
            403: FORBIDDEN,
            404: NOT_FOUND,
        },
    )
    def partial_update(self, *args, **kwargs):
        return self.update(*args, **kwargs)

    @extend_schema(
        tags=['Accounts'],
        summary='Deactivate user',
        description=ACCESS_ADMIN_BASE,
        responses={
            204: EMPTY,
            400: VALIDATION_ERROR,
            401: UNAUTHORIZED,
            403: FORBIDDEN,
            404: NOT_FOUND,
        },
    )
    def destroy(self, request, *args, **kwargs):
        request_user = request.user
        user = self.get_object()
        service = UserService(
            user=request_user,
            instance=user,
            is_superuser=request.is_superuser,
            auth_type=request.token_type,
        )
        try:
            service.deactivate()
        except UserServiceException as ex:
            raise_validation_error(message=ex.message)
        return self.response_ok()

    @extend_schema(
        tags=['Accounts'],
        summary='List users with privileges',
        description=ACCESS_ACCOUNT_OWNER,
        parameters=USERS_LIST_PARAMS,
        responses={
            200: UserPrivilegesSerializer(many=True),
            401: UNAUTHORIZED,
            403: FORBIDDEN,
        },
    )
    @action(detail=False, methods=('get',))
    def privileges(self, *args, **kwargs):
        queryset = self.filter_queryset(self.get_queryset())
        return self.paginated_response(queryset)

    @extend_schema(
        tags=['Accounts'],
        summary='Toggle user admin status',
        description=ACCESS_ADMIN_BASE,
        responses={
            204: EMPTY,
            401: UNAUTHORIZED,
            403: FORBIDDEN,
            404: NOT_FOUND,
        },
    )
    @action(
        detail=True,
        methods=('post',),
        url_path='toggle-admin',
    )
    def toggle_admin(self, request, *args, **kwargs):
        service = UserService(
            instance=self.get_object(),
            user=request.user,
            is_superuser=request.is_superuser,
            auth_type=request.token_type,
        )
        service.toggle_admin()
        return self.response_ok()

    @extend_schema(
        tags=['Accounts'],
        summary='Reassign user workflows',
        description=ACCESS_ADMIN_BASE,
        request=ReassignSerializer,
        responses={
            204: EMPTY,
            400: VALIDATION_ERROR,
            401: UNAUTHORIZED,
            403: FORBIDDEN,
        },
    )
    @action(detail=False, methods=('post',))
    def reassign(self, request):
        serializer = self.get_serializer(data=request.data)
        # TODO need return formatted validation error
        serializer.is_valid(raise_exception=True)
        try:
            service = ReassignService(
                is_superuser=request.is_superuser,
                auth_type=request.token_type,
                request_user=request.user,
                **serializer.validated_data,
            )
            service.reassign_everywhere()
        except ReassignServiceException as ex:
            raise_validation_error(message=ex.message)
        AuditEventService.user_reassigned(
            user=request.user,
            auth_type=request.token_type,
            **serializer.validated_data,
        )
        return self.response_ok()

    # TODO uncomment in https://my.pneumatic.app/workflows/15691/
    # @action(detail=True, methods=('get',))
    # def transfer(self, request, pk=None):
    #     slz = AcceptTransferSerializer(
    #         data={
    #             'user_id': pk,
    #             'token': request.GET.get('token'),
    #         }
    #     )
    #     slz.is_valid(raise_exception=True)
    #     service = UserTransferService()
    #     try:
    #         service.accept_transfer(
    #             token_str=slz.validated_data['token'],
    #             user_id=slz.validated_data['user_id']
    #         )
    #     except AlreadyAcceptedInviteException as ex:
    #         raise_validation_error(
    #             error_code=ErrorCode.INVITE_ALREADY_ACCEPTED,
    #             message=ex.message
    #         )
    #     except InvalidTransferTokenException as ex:
    #         raise_validation_error(message=ex.message)
    #     else:
    #         from src.authentication.services.user_auth import AuthService
    #         token = AuthService.get_auth_token(
    #             user=service.get_user(),
    #             user_agent=request.headers.get(
    #                 'User-Agent',
    #                 request.META.get('HTTP_USER_AGENT')
    #             ),
    #             user_ip=request.META.get('HTTP_X_REAL_IP'),
    #         )
    #         return self.response_ok({'token': token})

    # TODO remove in https://my.pneumatic.app/workflows/15691/
    @extend_schema(
        tags=['Accounts'],
        summary='Accept a legacy account transfer',
        description=(
            'Legacy email-link callback. No bearer authentication is '
            'required; the transfer token authorizes the operation. '
            'On success returns an HTML confirmation that redirects the '
            'browser after three seconds. Invalid or expired tokens '
            'redirect to the expired-invite page; an already accepted '
            'transfer redirects to the application.'
        ),
        auth=[],
        parameters=[
            OpenApiParameter(
                name='token',
                type=OpenApiTypes.STR,
                location=OpenApiParameter.QUERY,
                required=True,
                description='Token from the account transfer email link.',
            ),
            OpenApiParameter(
                name='Location',
                type=OpenApiTypes.URI,
                location=OpenApiParameter.HEADER,
                response=[302],
                description='Application or expired-invite page URL.',
            ),
        ],
        responses={
            (200, 'text/html'): OpenApiTypes.STR,
            302: OpenApiResponse(description='Redirect after token check.'),
        },
    )
    @action(detail=True, methods=('get',))
    def transfer(self, request, pk=None):
        slz = AcceptTransferSerializer(
            data={
                'user_id': pk,
                'token': request.GET.get('token'),
            },
        )
        try:
            slz.is_valid(raise_exception=True)
        except ValidationError:
            return self.redirect(settings.EXPIRED_INVITE_PAGE)

        service = UserTransferService()
        host = settings.FRONTEND_URL
        try:
            service.accept_transfer(
                token_str=slz.validated_data['token'],
                user_id=slz.validated_data['user_id'],
            )
        except AlreadyAcceptedInviteException:
            return self.redirect(host)
        except InvalidTransferTokenException:
            return self.redirect(settings.EXPIRED_INVITE_PAGE)
        else:
            account = service.get_account()
            return self.response_raw(f"""
              <script>
                  setTimeout("location.href = '{host}';",3000);
              </script>
              You was successfully transferred to account {account.name}
          """)

    @extend_schema(
        tags=['Accounts'],
        summary='Activate vacation for user',
        description=ACCESS_ADMIN_BASE,
        request=VacationActivateSerializer,
        responses={
            200: UserSerializer,
            400: VALIDATION_ERROR,
            401: UNAUTHORIZED,
            403: FORBIDDEN,
            404: NOT_FOUND,
        },
    )
    @action(
        detail=True,
        methods=('post',),
        url_path='activate-vacation',
    )
    def activate_vacation(self, request, pk=None, *args, **kwargs):
        user = self.get_object()
        slz = self.get_serializer(
            data=request.data,
            extra_fields={
                'vacation_user': user,
            },
        )
        slz.is_valid(raise_exception=True)
        data = slz.validated_data
        service = VacationDelegationService(
            user=user,
            request_user=request.user,
            auth_type=request.token_type,
        )
        user = service.activate(
            substitute_user_ids=data['substitute_user_ids'],
            absence_status=data['absence_status'],
            vacation_start_date=(data.get('vacation_start_date')),
            vacation_end_date=(data.get('vacation_end_date')),
        )
        return self.response_ok(UserSerializer(instance=user).data)

    @extend_schema(
        tags=['Accounts'],
        summary='Deactivate vacation for user',
        description=ACCESS_ADMIN_BASE,
        request=None,
        responses={
            200: UserSerializer,
            400: VALIDATION_ERROR,
            401: UNAUTHORIZED,
            403: FORBIDDEN,
            404: NOT_FOUND,
        },
    )
    @action(
        detail=True,
        methods=('post',),
        url_path='deactivate-vacation',
    )
    def deactivate_vacation(self, request, pk=None, *args, **kwargs):
        user = self.get_object()
        if not user.vacation:
            raise_validation_error(message=MSG_A_0052)
        service = VacationDelegationService(
            user=user,
            request_user=request.user,
            auth_type=request.token_type,
        )
        user = service.deactivate()
        return self.response_ok(UserSerializer(instance=user).data)

    @extend_schema(
        tags=['Accounts'],
        summary='Count workflows for user',
        description=ACCESS_ADMIN_BASE,
        responses={
            200: CountResponseSerializer,
            401: UNAUTHORIZED,
            403: FORBIDDEN,
            404: NOT_FOUND,
        },
    )
    @action(
        detail=True,
        methods=('get',),
        url_path='count-workflows',
    )
    def count_workflows(self, request, pk=None):

        # Used before deleting a user to know
        # if the reassign request needs to be executed.

        try:
            user = self.get_queryset().get(id=pk)
        except UserModel.DoesNotExist as ex:
            if UserInvite.objects.filter(
                status=UserInviteStatus.PENDING,
                account=request.user.account,
                invited_user_id=pk,
            ).exists():
                user = UserModel.objects.get(id=pk)
            else:
                raise Http404 from ex
        query = CountTemplatesByUserQuery(
            user_id=user.id,
            account_id=request.user.account_id,
        )
        result = list(RawSqlExecutor.fetch(*query.get_sql()))
        count = sum(item['count'] for item in result)
        return self.response_ok(
            data={'count': count},
        )

    @extend_schema(
        tags=['Accounts'],
        summary='Active users count',
        description=ACCESS_AUTH_LITE,
        responses={
            200: AccountCacheSerializer,
            401: UNAUTHORIZED,
            403: FORBIDDEN,
        },
    )
    @action(
        detail=False,
        methods=('get',),
        url_path='active-count',
    )
    def active_count(self, request, *args, **kwargs):
        account_data = AccountService.get_cached_data(
            request.user.account_id,
        )
        return self.response_ok(data=account_data)

    @extend_schema(
        tags=['Accounts'],
        summary='Deactivate user (deprecated)',
        description=ACCESS_ADMIN_BASE,
        deprecated=True,
        responses={
            204: EMPTY,
            400: VALIDATION_ERROR,
            401: UNAUTHORIZED,
            403: FORBIDDEN,
            404: NOT_FOUND,
        },
    )
    @action(detail=True, methods=('post',))
    def delete(self, request, *args, **kwargs):

        # TODO Deprecated. Duplicate of the "destroy" action

        request_user = request.user
        user = self.get_object()
        service = UserService(
            user=request_user,
            instance=user,
            is_superuser=request.is_superuser,
            auth_type=request.token_type,
        )
        try:
            service.deactivate()
        except UserServiceException as ex:
            raise_validation_error(message=ex.message)
        return self.response_ok()
