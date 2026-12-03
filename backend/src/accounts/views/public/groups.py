from drf_spectacular.utils import (
    extend_schema,
    extend_schema_view,
)
from rest_framework.mixins import ListModelMixin
from rest_framework.viewsets import GenericViewSet

from src.accounts.filters import PublicGroupsListFilterSet
from src.accounts.models import UserGroup
from src.accounts.serializers.public.groups import (
    PublicGroupSerializer,
)
from src.generics.filters import PneumaticFilterBackend
from src.generics.mixins.views import (
    CustomViewSetMixin,
)
from src.openapi.permission_docs import ACCESS_PUBLIC_TEMPLATE
from src.openapi.responses import FORBIDDEN, UNAUTHORIZED
from src.openapi.helpers import (
    LIMIT_OFFSET_LEGACY_NOTE,
    with_access_text,
)
from src.processes.permissions import PublicTemplatePermission


@extend_schema_view(
    list=extend_schema(
        tags=['Accounts'],
        summary='List public form account groups',
        description=with_access_text(
            'Lists groups on the account identified by '
            'the public/embedded template token. '
            'Use X-Public-Authorization: Token <token>. '
            'Order by name; prefix with - to reverse. '
            'Default ordering is name. '
            + LIMIT_OFFSET_LEGACY_NOTE,
            ACCESS_PUBLIC_TEMPLATE,
        ),
        auth=[{'publicTemplateAuth': []}],
        responses={
            200: PublicGroupSerializer(many=True),
            401: UNAUTHORIZED,
            403: FORBIDDEN,
        },
    ),
)
class PublicGroupsViewSet(
    CustomViewSetMixin,
    ListModelMixin,
    GenericViewSet,
):

    queryset = UserGroup.objects.none()
    permission_classes = (PublicTemplatePermission,)
    filter_backends = [PneumaticFilterBackend]
    serializer_class = PublicGroupSerializer
    action_filterset_classes = {
        'list': PublicGroupsListFilterSet,
    }

    def get_queryset(self):
        account_id = (
            self.request.public_template.account_id
        )
        return UserGroup.objects.on_account(account_id)
