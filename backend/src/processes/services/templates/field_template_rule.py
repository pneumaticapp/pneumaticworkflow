from typing import Dict, Optional

from django.db import transaction

from src.generics.base.service import BaseModelService
from src.processes.enums import (
    FieldRuleOperator,
    FieldRuleType,
)
from src.processes.messages.template import (
    MSG_PT_0078,
    MSG_PT_0081,
    MSG_PT_0083,
)
from src.processes.models.templates.fields import (
    FieldTemplate,
    FieldTemplateRuleGroupAnd,
    FieldTemplateRuleGroupOr,
    FieldTemplateRuleSet,
)
from src.processes.services.exceptions import \
    FieldTemplateRuleSetServiceException
from src.processes.services.templates.ruleset_mixins import (
    RuleGroupsSyncMixin,
)


class FieldTemplateRuleSetService(RuleGroupsSyncMixin, BaseModelService):

    def _create_instance(
        self,
        field_id: int,
        type: str,  # noqa: A002
        name: str,
        api_name: Optional[str] = None,
        message: Optional[str] = None,
        order: int = 0,
        template_id: Optional[int] = None,
        **kwargs,
    ):

        create_kwargs = {
            'account': self.account,
            'name': name,
            'type': type,
            'message': message,
            'order': order,
            'field_id': field_id,
            'template_id': template_id,
        }
        if api_name:
            create_kwargs['api_name'] = api_name
        self.instance = FieldTemplateRuleSet.objects.create(**create_kwargs)
        return self.instance

    def _create_related(
        self,
        **kwargs,
    ):
        groups_or = kwargs.pop('groups_or', None)
        if groups_or is not None:
            self._set_groups_or(groups_or_data=groups_or)

    def _get_source_field(
        self,
        api_name: str,
    ) -> Optional[FieldTemplate]:
        if self.instance.template_id:
            return FieldTemplate.objects.filter(
                template_id=self.instance.template_id,
                api_name=api_name,
            ).first()
        fieldset_id = self.instance.field.fieldset_id
        if fieldset_id:
            return FieldTemplate.objects.filter(
                fieldset_id=fieldset_id,
                api_name=api_name,
            ).first()
        return None

    def _validate(
        self,
        group_and: FieldTemplateRuleGroupAnd,
        allow_missing_source: bool = False,
    ):
        if group_and.field:
            if (
                self.instance.type == FieldRuleType.SHOW
                and group_and.field == self.instance.field.api_name
            ):
                raise FieldTemplateRuleSetServiceException(
                    message=MSG_PT_0083,
                )
            source_field = self._get_source_field(group_and.field)
            if source_field is None:
                if allow_missing_source:
                    return
                raise FieldTemplateRuleSetServiceException(
                    message=MSG_PT_0081(field=group_and.field),
                )
        else:
            source_field = self.instance.field
        allowed = FieldRuleOperator.ALLOWED_OPERATORS[
            source_field.type
        ]
        if group_and.operator not in allowed:
            raise FieldTemplateRuleSetServiceException(
                message=MSG_PT_0078(
                    field=source_field.name,
                    operator=group_and.operator,
                    field_type=source_field.type,
                ),
            )

    def validate(self):
        for group_or in self.instance.groups_or.all():
            for group_and in group_or.groups_and.all():
                self._validate(group_and=group_and)

    def _create_group_and(
        self,
        group_or: FieldTemplateRuleGroupOr,
        group_and_data: Dict,
    ) -> FieldTemplateRuleGroupAnd:
        create_kwargs = {
            'group_or': group_or,
            'account': self.account,
            'template_id': self.instance.template_id,
            'field': group_and_data.get('field'),
            'operator': group_and_data['operator'],
            'value': group_and_data.get('value'),
            'value_type': group_and_data.get('value_type'),
        }
        api_name = group_and_data.get('api_name')
        if api_name:
            create_kwargs['api_name'] = api_name
        group_and = FieldTemplateRuleGroupAnd.objects.create(
            **create_kwargs,
        )
        self._validate(
            group_and=group_and,
            allow_missing_source=True,
        )
        return group_and

    def _update_group_and(
        self,
        group_and: FieldTemplateRuleGroupAnd,
        group_and_data: Dict,
    ) -> FieldTemplateRuleGroupAnd:
        update_fields = []
        if 'field' in group_and_data:
            group_and.field = group_and_data['field']
            update_fields.append('field')
        if 'operator' in group_and_data:
            group_and.operator = group_and_data['operator']
            update_fields.append('operator')
        if 'value' in group_and_data:
            group_and.value = group_and_data['value']
            update_fields.append('value')
        if 'value_type' in group_and_data:
            group_and.value_type = group_and_data['value_type']
            update_fields.append('value_type')
        if update_fields:
            group_and.save(update_fields=update_fields)
        self._validate(group_and=group_and)
        return group_and

    def _create_group_or(
        self,
        group_or_data: Dict,
    ) -> FieldTemplateRuleGroupOr:
        groups_and_data = group_or_data.get('groups_and')
        api_name = group_or_data.get('api_name')
        create_kwargs = {
            'ruleset': self.instance,
            'account': self.account,
            'template_id': self.instance.template_id,
        }
        if api_name:
            create_kwargs['api_name'] = api_name
        group_or = FieldTemplateRuleGroupOr.objects.create(**create_kwargs)
        if groups_and_data is not None:
            for group_and_data in groups_and_data:
                self._create_group_and(
                    group_or=group_or,
                    group_and_data=group_and_data,
                )
        return group_or

    def _update_group_or(
        self,
        group_or: FieldTemplateRuleGroupOr,
        group_or_data: Dict,
    ) -> FieldTemplateRuleGroupOr:
        groups_and_data = group_or_data.get('groups_and')
        if groups_and_data is not None:
            self._set_groups_and(
                group_or=group_or,
                groups_and_data=groups_and_data,
            )
        return group_or

    def partial_update(self, **update_kwargs) -> FieldTemplateRuleSet:
        groups_or = update_kwargs.pop('groups_or', None)
        with transaction.atomic():
            result = super().partial_update(
                force_save=True,
                **update_kwargs,
            )
            if groups_or is not None:
                self._set_groups_or(groups_or_data=groups_or)
            return result
