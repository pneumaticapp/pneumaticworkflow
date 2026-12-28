from typing import Any, Dict, List, Optional

from rest_framework.serializers import (
    CharField,
    IntegerField,
    ModelSerializer,
    SerializerMethodField,
    ValidationError,
)

from src.generics.fields import (
    AccountPrimaryKeyRelatedField,
    DocBooleanField,
    DocCharField,
    DocChoiceField,
    DocIntegerField,
)
from src.generics.mixins.serializers import (
    AdditionalValidationMixin,
    CustomValidationErrorMixin,
)
from src.processes.enums import FieldType
from src.processes.messages.fieldset import MSG_FS_0023
from src.processes.messages.template import (
    MSG_PT_0005,
    MSG_PT_0006,
    MSG_PT_0050,
)
from src.datasets.models import Dataset
from src.processes.models.templates.fields import FieldTemplate
from src.processes.serializers.templates.mixins import (
    CreateOrUpdateInstanceMixin,
    CreateOrUpdateRelatedMixin,
    CustomValidationApiNameMixin,
)
from src.processes.serializers.templates.field_rule import (
    FieldTemplateRuleSetSerializer,
)
from src.processes.serializers.templates.selection import (
    FieldTemplateSelectionSerializer,
)


class PublicFieldTemplateSerializer(ModelSerializer):

    class Meta:
        model = FieldTemplate
        fields = (
            'type',
            'name',
            'description',
            'is_required',
            'is_hidden',
            'selections',
            'dataset',
            'order',
            'api_name',
            'default',
            'rulesets',
        )

    order = IntegerField()
    api_name = CharField(required=False, max_length=200)
    selections = SerializerMethodField()
    rulesets = FieldTemplateRuleSetSerializer(
        many=True,
        required=False,
        default=list,
    )

    def get_selections(
        self,
        instance: FieldTemplate,
    ) -> List[Dict[str, Optional[str]]]:
        result = list(
            instance.selections.values('value', 'api_name'),
        )
        if instance.dataset_id:
            dataset = instance.dataset
            dataset_values = dataset.items.values_list(
                'value', flat=True,
            )
            result.extend(
                [{'value': v, 'api_name': None}
                 for v in dataset_values],
            )
        return result


class FieldTemplateSerializer(
    CustomValidationErrorMixin,
    AdditionalValidationMixin,
    CreateOrUpdateInstanceMixin,
    CreateOrUpdateRelatedMixin,
    CustomValidationApiNameMixin,
    ModelSerializer,
):

    class Meta:
        model = FieldTemplate
        api_primary_field = 'api_name'
        fields = (
            'name',
            'description',
            'type',
            'is_required',
            'is_hidden',
            'api_name',
            'selections',
            'default',
            'dataset',
            'order',
            'rulesets',
        )
        create_or_update_fields = {
            'type',
            'name',
            'description',
            'is_required',
            'order',
            'default',
            'api_name',
            'is_hidden',
            'kickoff',
            'task',
            'template',
            'account',
            'dataset',
        }

    name = DocCharField(
        example='Leave feedback',
        help_text='Field label shown to the user.',
    )
    description = DocCharField(
        required=False,
        allow_null=True,
        allow_blank=True,
        example='Describe how the delivery went',
        help_text='Helper text shown under the field.',
    )
    type = DocChoiceField(
        choices=FieldType.CHOICES,
        example=FieldType.CHECKBOX,
        help_text=(
            'Field input type (`string`, `text`, '
            '`checkbox`, `dropdown`, and others).'
        ),
    )
    is_required = DocBooleanField(
        required=False,
        example=False,
        help_text='Whether the user must fill in this field.',
    )
    is_hidden = DocBooleanField(
        required=False,
        example=True,
        help_text=(
            'Whether the field is hidden until a `show` '
            'ruleset reveals it.'
        ),
    )
    api_name = DocCharField(
        required=False,
        max_length=200,
        example='field-1',
        help_text='Stable unique identifier. Generated if omitted.',
    )
    default = DocCharField(
        required=False,
        allow_blank=True,
        example='no',
        help_text='Pre-filled value when the form opens.',
    )
    order = DocIntegerField(
        example=0,
        help_text=(
            'Display order among fields in the fieldset. Starts at 0.'
        ),
    )
    dataset = AccountPrimaryKeyRelatedField(
        queryset=Dataset.objects.all(),
        required=False,
        allow_null=True,
        example=1,
        help_text=(
            'Dataset id for dropdown/checkbox/radio '
            'options. Null if options come from `selections`.'
        ),
    )
    selections = FieldTemplateSelectionSerializer(
        many=True,
        required=False,
        help_text=(
            'Static options for dropdown, checkbox, or '
            'radio. Ignored for other types.'
        ),
    )
    rulesets = FieldTemplateRuleSetSerializer(
        many=True,
        required=False,
        default=list,
        help_text=(
            'Field-level rules. `show` reveals the field; '
            '`validator` checks its value.'
        ),
    )

    def validate_rulesets(self, value):
        seen = set()
        for ruleset_data in value:
            api_name = ruleset_data.get('api_name')
            if api_name:
                if api_name in seen:
                    raise ValidationError(
                        MSG_FS_0023(api_name=api_name),
                    )
                seen.add(api_name)
        return value

    def additional_validate(self, data: Dict[str, Any]):
        super().additional_validate(data)

        if (
            data['type'] in FieldType.TYPES_WITH_SELECTIONS
            and not (data.get('selections') or data.get('dataset'))
        ):
            self.raise_validation_error(
                message=MSG_PT_0005,
                api_name=data.get('api_name'),
            )

    def additional_validate_type(self, value: str, data: Dict[str, Any]):

        if value == FieldType.USER:
            required = data.get('is_required')
            if not required:
                self.raise_validation_error(
                    message=MSG_PT_0006,
                    api_name=data.get('api_name'),
                )

    def to_representation(self, data: Dict[str, Any]):
        data = super().to_representation(data)
        if data.get('description') is None:
            data['description'] = ''
        if data['type'] not in FieldType.TYPES_WITH_SELECTIONS:
            data.pop('selections', None)
            data.pop('dataset', None)
        return data

    def create(self, validated_data: Dict[str, Any]):
        self.additional_validate(validated_data)
        task = self.context.get('task')
        kickoff = self.context.get('kickoff')
        step = 'Kickoff' if kickoff else task.name
        instance = self.create_or_update_instance(
            validated_data={
                'template': self.context['template'],
                'kickoff': kickoff,
                'task': task,
                'account': self.context['account'],
                **validated_data,
            },
            not_unique_exception_msg=MSG_PT_0050(
                name=step,
                field_name=validated_data.get("name"),
                api_name=validated_data.get('api_name'),
            ),
        )
        self.create_or_update_related(
            data=validated_data.get('selections'),
            ancestors_data={
                'field_template': instance,
                'template': self.context['template'],
            },
            slz_cls=FieldTemplateSelectionSerializer,
            slz_context={
                'field_template': instance,
                **self.context,
            },
        )
        self.create_or_update_related(
            data=validated_data.get('rulesets'),
            ancestors_data={
                'field': instance,
                'template': self.context['template'],
            },
            slz_cls=FieldTemplateRuleSetSerializer,
            slz_context={
                'field': instance,
                **self.context,
            },
        )
        return instance

    def update(
        self,
        instance: FieldTemplate,
        validated_data: Dict[str, Any],
    ):
        self.additional_validate(validated_data)
        task = self.context.get('task')
        kickoff = self.context.get('kickoff')
        step = 'Kickoff' if kickoff else task.name
        instance = self.create_or_update_instance(
            instance=instance,
            validated_data={
                'template': self.context['template'],
                'kickoff': kickoff,
                'task': task,
                'account': self.context['account'],
                **validated_data,
            },
            not_unique_exception_msg=MSG_PT_0050(
                name=step,
                field_name=validated_data.get("name"),
                api_name=validated_data.get('api_name'),
            ),
        )
        self.create_or_update_related(
            data=validated_data.get('selections'),
            ancestors_data={
                'field_template': instance,
                'template': self.context['template'],
            },
            slz_cls=FieldTemplateSelectionSerializer,
            slz_context={
                'field_template': instance,
                **self.context,
            },
        )
        self.create_or_update_related(
            data=validated_data.get('rulesets'),
            ancestors_data={
                'field': instance,
                'template': self.context['template'],
            },
            slz_cls=FieldTemplateRuleSetSerializer,
            slz_context={
                'field': instance,
                **self.context,
            },
        )
        return instance


class FieldTemplateListSerializer(ModelSerializer):

    class Meta:
        model = FieldTemplate
        fields = (
            'name',
            'description',
            'type',
            'is_required',
            'is_hidden',
            'api_name',
            'selections',
            'default',
            'dataset',
            'order',
        )

    selections = SerializerMethodField()

    def get_selections(self, instance: FieldTemplate) -> List[str]:
        result = [s.value for s in instance.selections_values]
        if instance.dataset_id:
            for i in instance.dataset.dataset_values:
                result.append(i.value)
        return result

    def to_representation(self, data: Dict[str, Any]):
        data = super().to_representation(data)
        if data.get('description') is None:
            data['description'] = ''
        if data['type'] not in FieldType.TYPES_WITH_SELECTIONS:
            data.pop('selections', None)
            data.pop('dataset', None)
        return data
