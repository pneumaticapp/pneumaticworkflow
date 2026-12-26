
from django.conf import settings
from django.contrib.auth import get_user_model
from django.db.models import Prefetch, Q

from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from src.accounts.enums import (
    AbsenceStatus,
    Language,
    SourceType,
    Timezone,
)
from src.accounts.models import Contact, UserGroup
from src.accounts.serializers.group import (
    GroupNameSerializer,
)
from src.accounts.messages import (
    MSG_A_0036,
    MSG_A_0040,
    MSG_A_0046,
    MSG_A_0049,
    MSG_A_0050,
    MSG_A_0051,
    MSG_A_0053,
    MSG_A_0054,
    MSG_A_0057,
)
from src.accounts.serializers.mixins import (
    VacationSerializer,
)
from src.accounts.serializers.user_invites import (
    UserListInviteSerializer,
)
from src.generics.fields import (
    AccountPrimaryKeyRelatedField,
    CommaSeparatedListField,
    DateFormatField,
    RelatedListField,
    TimeStampField,
)
from src.generics.mixins.serializers import (
    CustomValidationErrorMixin,
)
from src.permissions.enums import PermissionObjectType
from src.processes.enums import (
    OwnerType,
    PerformerType,
)
from src.processes.models.templates.owner import TemplateOwner
from src.processes.models.templates.raw_performer import RawPerformerTemplate
from src.processes.models.templates.task import TaskTemplate
from src.processes.models.templates.template import Template
from src.processes.serializers.templates.template import (
    TemplateUserPrivilegesSerializer,
)

UserModel = get_user_model()


class UserSerializer(
    CustomValidationErrorMixin,
    serializers.ModelSerializer,
):

    class Meta:
        model = UserModel
        extra_kwargs = {'email': {'validators': []}}
        fields = (
            'id',
            'type',
            'email',
            'first_name',
            'last_name',
            'phone',
            'photo',
            'status',
            'is_admin',
            'date_joined_tsp',
            'is_account_owner',
            'is_tasks_digest_subscriber',
            'is_digest_subscriber',
            'is_newsletters_subscriber',
            'is_special_offers_subscriber',
            'is_new_tasks_subscriber',
            'is_complete_tasks_subscriber',
            'is_comments_mentions_subscriber',
            'language',
            'timezone',
            'date_fmt',
            'date_fdw',
            'invite',
            'groups',
            'password',
            'manager_id',
            'subordinates_ids',
            'vacation',
        )
        read_only_fields = (
            'id',
            'type',
            'invite',
            'status',
            'is_account_owner',
            'date_joined_tsp',
        )

    # Not AccountPrimaryKeyRelatedField(many=True): in form data it turns
    # a missing key into [] and the update would clear the user groups.
    groups = RelatedListField(
        source='user_groups',
        child=serializers.IntegerField(),
        required=False,
    )
    date_joined_tsp = TimeStampField(source='date_joined', read_only=True)
    timezone = serializers.ChoiceField(
        choices=Timezone.CHOICES,
        required=False,
    )
    date_fmt = DateFormatField(required=False)
    invite = serializers.SerializerMethodField(allow_null=True, read_only=True)
    password = serializers.CharField(write_only=True, required=False)
    manager_id = AccountPrimaryKeyRelatedField(
        queryset=UserModel.objects,
        required=False,
        allow_null=True,
        source='manager',
    )
    subordinates_ids = AccountPrimaryKeyRelatedField(
        many=True,
        queryset=UserModel.objects,
        required=False,
        source='subordinates',
    )
    vacation = VacationSerializer(read_only=True)

    @extend_schema_field(UserListInviteSerializer)
    def get_invite(self, instance: UserModel):
        if instance.status_invited and instance.invite:
            return UserListInviteSerializer(instance.invite).data
        return None

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if Language.ru == settings.LANGUAGE_CODE:
            self.fields['language'].choices = Language.CHOICES
        else:
            self.fields['language'].choices = Language.EURO_CHOICES

    def validate_is_admin(self, value):
        if value is True and not self.context['user'].is_admin:
            raise serializers.ValidationError(MSG_A_0046)
        return value

    def validate_groups(self, value):
        if not self.context['user'].is_admin:
            raise serializers.ValidationError(MSG_A_0057)
        groups = UserGroup.objects.filter(
            id__in=value,
            account=self.context['account'],
        )
        if groups.count() != len(value):
            raise serializers.ValidationError(MSG_A_0040)
        return value

    def validate(self, attrs):
        if 'password' in attrs:
            attrs['raw_password'] = attrs.pop('password')
        if (
            self.instance
            and self.instance.is_account_owner
            and self.instance != self.context['user']
        ):
            raise serializers.ValidationError(MSG_A_0036)
        return attrs


class UserCreateSerializer(UserSerializer):

    # Not in UserSerializer: it also serves the updates,
    # where the email may be omitted.
    class Meta(UserSerializer.Meta):
        extra_kwargs = {
            'email': {
                'validators': [],
                'required': True,
                'allow_blank': False,
            },
        }


class UserPrivilegesSerializer(UserSerializer):
    class Meta(UserSerializer.Meta):
        model = UserModel
        fields = UserSerializer.Meta.fields + (  # noqa : RUF005
            'templates',
        )
        read_only_fields = (
            UserSerializer.Meta.read_only_fields + (  # noqa : RUF005
                'templates',
            )
        )

    groups = GroupNameSerializer(
        source='user_groups',
        many=True,
        read_only=True,
    )
    templates = serializers.SerializerMethodField()

    @extend_schema_field(TemplateUserPrivilegesSerializer(many=True))
    def get_templates(self, instance: UserModel):
        groups = instance.user_groups.values_list('id', flat=True)

        templates = (
            Template.objects.filter(
                Q(account=instance.account) &
                (
                    Q(owners__type=OwnerType.USER,
                      owners__user=instance.id) |
                    Q(owners__type=OwnerType.GROUP,
                      owners__group__in=groups) |
                    Q(tasks__raw_performers__type=PerformerType.USER,
                      tasks__raw_performers__user=instance.id) |
                    Q(tasks__raw_performers__type=PerformerType.GROUP,
                      tasks__raw_performers__group__in=groups)
                ),
            )
            .distinct()
            .only('id', 'name', 'is_active', 'is_public')
            .prefetch_related(
                Prefetch(
                    'owners',
                    queryset=TemplateOwner.objects.filter(
                        Q(type=OwnerType.USER, user=instance.id) |
                        Q(type=OwnerType.GROUP, group__in=groups),
                    ).select_related(
                        'user', 'group',
                    ),
                ),
                Prefetch(
                    'tasks',
                    queryset=TaskTemplate.objects.filter(
                        Q(raw_performers__type=PerformerType.USER,
                          raw_performers__user=instance.id) |
                        Q(raw_performers__type=PerformerType.GROUP,
                          raw_performers__group__in=groups),
                    ).distinct().only(
                        'number', 'api_name', 'name',
                    ).prefetch_related(
                        Prefetch(
                            'raw_performers',
                            queryset=RawPerformerTemplate.objects.filter(
                                Q(type=PerformerType.USER, user=instance.id) |
                                Q(type=PerformerType.GROUP, group__in=groups),
                            ).distinct().select_related('user', 'group'),
                        ),
                    ),
                ),
            )
        )
        return TemplateUserPrivilegesSerializer(templates, many=True).data


class UserNameSerializer(serializers.ModelSerializer):
    class Meta:
        model = UserModel
        fields = (
            'id',
            'first_name',
            'last_name',
        )


class ContactRequestSerializer(
    CustomValidationErrorMixin,
    serializers.Serializer,
):
    ordering = CommaSeparatedListField(
        allow_empty=True,
        allow_null=False,
        required=False,
        child=serializers.ChoiceField(
            allow_null=False,
            allow_blank=False,
            choices=(
                ('-first_name', '-first_name'),
                ('first_name', 'first_name'),
                ('last_name', 'last_name'),
                ('-last_name', '-last_name'),
                ('source', 'source'),
                ('-source', '-source'),
            ),
        ),
    )
    search = serializers.CharField(
        required=False,
    )
    source = serializers.ChoiceField(
        required=False,
        choices=SourceType.CHOICES,
    )
    limit = serializers.IntegerField(required=False)
    offset = serializers.IntegerField(required=False)


class ContactResponseSerializer(serializers.ModelSerializer):

    class Meta:
        model = Contact
        fields = (
            'id',
            'first_name',
            'last_name',
            'photo',
            'job_title',
            'source',
            'email',
        )


class UserWebsocketSerializer(serializers.ModelSerializer):
    class Meta:
        model = UserModel
        fields = (
            'id',
            'first_name',
            'last_name',
            'email',
            'photo',
            'phone',
            'status',
            'is_admin',
            'is_account_owner',
            'manager_id',
            'subordinates_ids',
            'invite_id',
            'vacation',
        )

    subordinates_ids = serializers.PrimaryKeyRelatedField(
        many=True,
        read_only=True,
        source='subordinates',
    )
    invite_id = serializers.SerializerMethodField()
    vacation = VacationSerializer(read_only=True)

    def get_invite_id(self, instance: UserModel):
        if instance.status_invited and instance.invite:
            return str(instance.invite.id)
        return None


class VacationActivateSerializer(
    CustomValidationErrorMixin,
    serializers.Serializer,
):
    substitute_user_ids = serializers.ListField(
        child=serializers.IntegerField(),
        min_length=1,
        error_messages={'min_length': MSG_A_0051},
    )
    vacation_start_date = serializers.DateField(
        required=False,
        allow_null=True,
    )
    vacation_end_date = serializers.DateField(
        required=False,
        allow_null=True,
    )
    absence_status = serializers.ChoiceField(
        choices=AbsenceStatus.CHOICES,
        required=False,
        default=AbsenceStatus.VACATION,
    )

    def validate_substitute_user_ids(self, value):
        user = self.context['vacation_user']
        account_id = user.account_id

        if user.id in value:
            raise serializers.ValidationError(MSG_A_0049)

        existing = set(
            UserModel.objects
            .on_account(account_id)
            .filter(id__in=value)
            .values_list('id', flat=True),
        )
        missing = set(value) - existing
        if missing:
            raise serializers.ValidationError(
                MSG_A_0050(missing=sorted(missing)),
            )
        return value

    def validate_absence_status(self, value):
        if value == AbsenceStatus.ACTIVE:
            raise serializers.ValidationError(
                MSG_A_0053,
            )
        return value

    def validate(self, attrs):
        start = attrs.get('vacation_start_date')
        end = attrs.get('vacation_end_date')
        if start and end and start >= end:
            raise serializers.ValidationError(MSG_A_0054)
        return attrs


class UserPermissionRequestSerializer(
    CustomValidationErrorMixin,
    serializers.Serializer,
):
    obj_type = serializers.ChoiceField(
        choices=PermissionObjectType.CHOICES,
    )
    obj_ids = CommaSeparatedListField(
        allow_empty=False,
        child=serializers.IntegerField(min_value=1),
    )


class UserPermissionResponseSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    has_view = serializers.BooleanField()
    has_change = serializers.BooleanField()
