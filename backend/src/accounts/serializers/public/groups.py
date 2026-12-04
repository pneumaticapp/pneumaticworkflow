from rest_framework.serializers import ModelSerializer

from src.accounts.models import UserGroup


class PublicGroupSerializer(ModelSerializer):

    class Meta:
        model = UserGroup
        fields = (
            'id',
            'name',
            'photo',
            'type',
        )
