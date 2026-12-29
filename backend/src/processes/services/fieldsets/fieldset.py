# ruff: noqa: PLC0415
import contextlib
from copy import deepcopy
from typing import Dict, List, Optional

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction

from src.generics.base.service import BaseModelService
from src.logs.events import AuditEventService
from src.processes.enums import FieldSetLayout, LabelPosition
from src.processes.messages.fieldset import (
    MSG_FS_0015,
    MSG_FS_0016,
    MSG_FS_0022,
    MSG_FS_0023,
)
from src.processes.models.templates.fields import (
    FieldTemplate,
    FieldTemplateSelection,
)
from src.processes.models.templates.fields import (
    FieldTemplateRuleGroupAnd,
    FieldTemplateRuleGroupOr,
    FieldTemplateRuleSet,
)
from src.processes.models.templates.fieldset import (
    FieldsetTemplate,
    FieldSetTemplateRuleSet,
    FieldSetTemplateRuleGroupOr,
    FieldSetTemplateRuleGroupAnd,
)
from src.processes.services.exceptions import (
    FieldsetTemplateInUseException,
    FieldsetTemplateInUseException2,
    FieldsetTemplateSharedIdMissing,
    FieldsetTemplateTemplateIdMissing,
    FieldTemplateServiceException,
    FieldsetTemplateServiceException,
    FieldsetTemplateRuleSetServiceException,
)
from src.processes.services.fieldsets.fieldset_rule import (
    FieldsetTemplateRuleSetService,
)
from src.processes.services.templates.field_template import (
    FieldTemplateService,
)
from src.processes.services.templates.field_template_rule import (
    FieldTemplateRuleSetService,
)
from src.processes.services.templates.ruleset_mixins import (
    TemplateRulesetsMixin,
)
from src.processes.utils.common import create_api_name
from src.utils.validation import raise_validation_error

UserModel = get_user_model()


class FieldSetTemplateService(TemplateRulesetsMixin, BaseModelService):

    ruleset_service_class = FieldsetTemplateRuleSetService
    ruleset_exception_class = FieldsetTemplateRuleSetServiceException
    parent_service_exception = FieldsetTemplateServiceException
    parent_id_field = 'fieldset_id'

    def _create_instance(
        self,
        name: str,
        is_shared: bool,
        template_id: Optional[int] = None,
        order: int = 0,
        title: str = '',
        description: str = '',
        kickoff_id: Optional[int] = None,
        task_id: Optional[int] = None,
        shared_fieldset_id: Optional[int] = None,
        api_name: Optional[str] = None,
        label_position: LabelPosition.LITERALS = LabelPosition.TOP,
        layout: FieldSetLayout.LITERALS = FieldSetLayout.VERTICAL,
        **kwargs,
    ):

        if not is_shared:
            if not template_id:
                raise FieldsetTemplateTemplateIdMissing
            if not shared_fieldset_id:
                raise FieldsetTemplateSharedIdMissing

        create_kwargs = {
            'template_id': template_id,
            'account': self.account,
            'order': order,
            'name': name,
            'title': title or name,
            'description': description,
            'label_position': label_position,
            'layout': layout,
            'kickoff_id': kickoff_id,
            'task_id': task_id,
            'shared_fieldset_id': shared_fieldset_id,
            'is_shared': is_shared,
        }
        if api_name:
            create_kwargs['api_name'] = api_name
        self.instance = FieldsetTemplate.objects.create(**create_kwargs)
        return self.instance

    def _create_shared_fieldset(
        self,
        name: str,
        title: str = '',
        description: str = '',
        api_name: Optional[str] = None,
        label_position: LabelPosition.LITERALS = LabelPosition.TOP,
        layout: FieldSetLayout.LITERALS = FieldSetLayout.VERTICAL,
        **kwargs,
    ):

        """ Creates a shared FieldSetTemplate
            that is not linked to a template. """

        return super().create(
            name=name,
            title=title,
            description=description,
            api_name=api_name,
            label_position=label_position,
            layout=layout,
            is_shared=True,
            **kwargs,
        )

    def create_shared_fieldset(self, **kwargs) -> FieldsetTemplate:
        fieldset = self._create_shared_fieldset(**kwargs)
        AuditEventService.fieldset_created(
            user=self.user,
            auth_type=self.auth_type,
            fieldset=fieldset,
        )
        return fieldset

    def create_from_shared(
        self,
        shared_fieldset_data: dict,
        shared_fieldset_id: int,
        template_id: int,
        order: int = 0,
        kickoff_id: Optional[int] = None,
        task_id: Optional[int] = None,
        api_name: Optional[str] = None,
        title: Optional[str] = None,
        description: Optional[str] = None,
        external_fields_map: Optional[
            Dict[str, str]
        ] = None,
    ) -> FieldsetTemplate:

        fieldset_data = self.get_new_fieldset_data(
            shared_fieldset_data=shared_fieldset_data,
            api_name=api_name,
            title=title,
            description=description,
            external_fields_map=external_fields_map,
        )

        return self.create(
            **fieldset_data,
            is_shared=False,
            shared_fieldset_id=shared_fieldset_id,
            order=order,
            kickoff_id=kickoff_id,
            task_id=task_id,
            template_id=template_id,
        )

    def _create_related(
        self,
        rulesets: Optional[List[Dict]] = None,
        fields: Optional[List[Dict]] = None,
        **kwargs,
    ):
        if fields:
            self._create_fields(fields_data=fields)
        if rulesets:
            self.create_rulesets(rulesets_data=rulesets)

    def _create_actions(self, **kwargs):
        self._validate_rulesets()

    def _validate_rulesets(self):
        for ruleset in list(self.instance.rulesets.all()):
            if not ruleset.fields.exists():
                raise FieldsetTemplateServiceException(
                    message=MSG_FS_0022,
                )
            service = FieldsetTemplateRuleSetService(
                user=self.user,
                is_superuser=self.is_superuser,
                auth_type=self.auth_type,
                instance=ruleset,
            )
            service.validate()
        seen_api_names = set()
        for field in self.instance.fields.all():
            for ruleset in field.rulesets.all():
                if ruleset.api_name in seen_api_names:
                    raise FieldsetTemplateServiceException(
                        message=MSG_FS_0023(
                            api_name=ruleset.api_name,
                        ),
                    )
                seen_api_names.add(ruleset.api_name)
                service = FieldTemplateRuleSetService(
                    user=self.user,
                    is_superuser=self.is_superuser,
                    auth_type=self.auth_type,
                    instance=ruleset,
                )
                service.validate()

    def _cleanup_orphaned_rulesets(self):
        for ruleset in list(self.instance.rulesets.all()):
            if not ruleset.fields.exists():
                ruleset.delete()
        with contextlib.suppress(AttributeError, KeyError):
            del self.instance._prefetched_objects_cache[
                'rulesets'
            ]

    def _get_step_name(self) -> str:
        if self.instance.kickoff_id:
            return 'Kickoff'
        if self.instance.task_id:
            return self.instance.task.name
        return 'Kickoff'

    def _create_fields(
        self,
        fields_data: List[Dict],
    ):
        seen_api_names = set()
        for fd in fields_data:
            api_name = fd.get('api_name')
            if api_name:
                if api_name in seen_api_names:
                    raise_validation_error(
                        api_name=api_name,
                        message=MSG_FS_0015(
                            name=self._get_step_name(),
                            field_name=fd.get('name'),
                            api_name=api_name,
                        ),
                    )
                seen_api_names.add(api_name)
        for field_data in fields_data:
            field_data_dict = dict(field_data)
            field_data_dict.pop('id', None)
            service = FieldTemplateService(
                user=self.user,
                is_superuser=self.is_superuser,
                auth_type=self.auth_type,
                account=self.account,
            )
            try:
                service.create(
                    fieldset_id=self.instance.id,
                    template_id=self.instance.template_id,
                    **field_data_dict,
                )
            except FieldTemplateServiceException as ex:
                raise FieldsetTemplateServiceException(
                    ex.message,
                ) from ex
            except IntegrityError as ex:
                ex_str = str(ex)
                step_name = self._get_step_name()
                if (
                    'processes_fieldtemplate'
                    '_template_api_name_unique'
                    in ex_str
                    or 'processes_fieldtemplate'
                    '_shared_api_name_unique'
                    in ex_str
                ):
                    api_name = field_data_dict.get(
                        'api_name',
                    )
                    raise_validation_error(
                        api_name=api_name,
                        message=MSG_FS_0015(
                            name=step_name,
                            field_name=field_data_dict.get(
                                'name',
                            ),
                            api_name=api_name,
                        ),
                    )
                if (
                    'processes_fieldtemplateselection'
                    '_template_api_name_unique'
                    in ex_str
                ):
                    selections = (
                        field_data_dict.get('selections')
                        or []
                    )
                    api_names = [
                        s.get('api_name')
                        for s in selections
                    ]
                    api_name = next(
                        (
                            name for name in api_names
                            if api_names.count(name) > 1
                        ),
                        api_names[-1] if api_names else None,
                    )
                    raise_validation_error(
                        api_name=api_name,
                        message=MSG_FS_0016(
                            name=step_name,
                            api_name=api_name,
                        ),
                    )
                raise

    def _update_fields(
        self,
        fields_data: List[Dict],
    ):
        """ All fieldset fields will be updated """

        seen_api_names = set()
        for fd in fields_data:
            api_name = fd.get('api_name')
            if api_name:
                if api_name in seen_api_names:
                    raise_validation_error(
                        api_name=api_name,
                        message=MSG_FS_0015(
                            name=self._get_step_name(),
                            field_name=fd.get('name'),
                            api_name=api_name,
                        ),
                    )
                seen_api_names.add(api_name)
        existing_fields = {
            field.api_name: field
            for field in self.instance.fields.all()
        }
        fields_api_names = set()
        for field_data in fields_data:
            field_data_dict = dict(field_data)
            field_data_dict.pop('id', None)
            field_api_name = field_data_dict.get('api_name')
            if field_api_name and field_api_name in existing_fields:
                service = FieldTemplateService(
                    user=self.user,
                    is_superuser=self.is_superuser,
                    auth_type=self.auth_type,
                    instance=existing_fields[field_api_name],
                )
                service.partial_update(force_save=True, **field_data_dict)
                fields_api_names.add(field_api_name)
            else:
                service = FieldTemplateService(
                    user=self.user,
                    is_superuser=self.is_superuser,
                    auth_type=self.auth_type,
                )
                field = service.create(
                    fieldset_id=self.instance.id,
                    template_id=self.instance.template_id,
                    **field_data_dict,
                )
                existing_fields[field.api_name] = field
                fields_api_names.add(field.api_name)

        self.instance.fields.exclude(api_name__in=fields_api_names).delete()
        with contextlib.suppress(AttributeError, KeyError):
            del self.instance._prefetched_objects_cache['fields']

    def partial_update(
        self,
        **update_kwargs,
    ) -> FieldsetTemplate:

        if self.instance.is_shared and self.instance.child_fieldsets.exists():
            raise FieldsetTemplateInUseException2

        rulesets_data = update_kwargs.pop('rulesets', None)
        fields_data = update_kwargs.pop('fields', None)
        with transaction.atomic():
            if update_kwargs:
                self.instance = super().partial_update(
                    force_save=True,
                    **update_kwargs,
                )

            if fields_data is not None:
                self._update_fields(fields_data=fields_data)
            if rulesets_data is not None:
                self.update_rulesets(rulesets_data=rulesets_data)
            if (
                fields_data is not None
                and rulesets_data is None
            ):
                self._cleanup_orphaned_rulesets()
            self._validate_rulesets()
            AuditEventService.fieldset_updated(
                user=self.user,
                auth_type=self.auth_type,
                fieldset=self.instance,
                update_kwargs=update_kwargs,
                fields=fields_data,
                rules=rulesets_data,
            )
            return self.instance

    def partial_update_instance(
        self,
        **update_kwargs,
    ) -> FieldsetTemplate:

        with transaction.atomic():
            if update_kwargs:
                self.instance = super().partial_update(
                    force_save=True,
                    **update_kwargs,
                )
            return self.instance

    def delete(self) -> None:
        if self.instance.is_shared and self.instance.child_fieldsets.exists():
            raise FieldsetTemplateInUseException
        if self.instance.kickoff_id or self.instance.task_id:
            raise FieldsetTemplateInUseException
        self.instance.delete()
        AuditEventService.fieldset_deleted(
            user=self.user,
            auth_type=self.auth_type,
            fieldset=self.instance,
        )

    @staticmethod
    def _replace_api_names(
        shared_fieldset_data: dict,
        external_fields_map: Optional[Dict[str, str]] = None,
    ) -> dict:

        fieldset_data = deepcopy(shared_fieldset_data)
        fieldset_data['api_name'] = create_api_name(
            FieldsetTemplate.api_name_prefix,
        )
        fields_map: Dict[str, str] = {
            fd['api_name']: create_api_name(
                FieldTemplate.api_name_prefix,
            )
            for fd in fieldset_data.get('fields', [])
        }
        updated_fields_data = []
        for field_data in fieldset_data.get('fields', []):
            field_data['api_name'] = (
                fields_map[field_data['api_name']]
            )
            for selection_data in field_data.get(
                'selections', [],
            ):
                selection_data['api_name'] = create_api_name(
                    FieldTemplateSelection.api_name_prefix,
                )
            for ruleset_data in field_data.get('rulesets', []):
                ruleset_data['api_name'] = create_api_name(
                    FieldTemplateRuleSet.api_name_prefix,
                )
                for group_or_data in ruleset_data.get(
                    'groups_or', [],
                ):
                    group_or_data['api_name'] = create_api_name(
                        FieldTemplateRuleGroupOr.api_name_prefix,
                    )
                    for group_and_data in group_or_data.get(
                        'groups_and', [],
                    ):
                        group_and_data['api_name'] = (
                            create_api_name(
                                FieldTemplateRuleGroupAnd
                                .api_name_prefix,
                            )
                        )
                        old_ref = group_and_data.get(
                            'field',
                        )
                        if old_ref:
                            if old_ref in fields_map:
                                group_and_data['field'] = (
                                    fields_map[old_ref]
                                )
                            elif (
                                external_fields_map
                                and old_ref
                                in external_fields_map
                            ):
                                group_and_data['field'] = (
                                    external_fields_map[
                                        old_ref
                                    ]
                                )

            updated_fields_data.append(field_data)
        fieldset_data['fields'] = updated_fields_data

        updated_rules_data = []
        for ruleset_data in fieldset_data.get('rulesets', []):
            ruleset_data['api_name'] = create_api_name(
                FieldSetTemplateRuleSet.api_name_prefix,
            )
            for group_or_data in ruleset_data.get('groups_or', []):
                group_or_data['api_name'] = create_api_name(
                    FieldSetTemplateRuleGroupOr.api_name_prefix,
                )
                for group_and_data in group_or_data.get('groups_and', []):
                    group_and_data['api_name'] = create_api_name(
                        FieldSetTemplateRuleGroupAnd.api_name_prefix,
                    )
            ruleset_data['fields'] = [
                fields_map[old_api_name]
                for old_api_name in ruleset_data.get('fields', [])
            ]
            updated_rules_data.append(ruleset_data)
        fieldset_data['rulesets'] = updated_rules_data
        return fieldset_data

    def get_new_fieldset_data(
        self,
        shared_fieldset_data: dict,
        api_name: Optional[str] = None,
        title: Optional[str] = None,
        description: Optional[str] = None,
        external_fields_map: Optional[
            Dict[str, str]
        ] = None,
    ) -> dict:

        fieldset_data = self._replace_api_names(
            shared_fieldset_data,
            external_fields_map=external_fields_map,
        )
        if api_name:
            fieldset_data['api_name'] = api_name
        if title is not None:
            fieldset_data['title'] = title
        if description is not None:
            fieldset_data['description'] = description
        fieldset_data.pop('order', None)
        fieldset_data.pop('id', None)
        return fieldset_data

    @staticmethod
    def to_json(fieldset: FieldsetTemplate) -> dict:
        if fieldset.is_shared:
            from src.processes.serializers.templates.fieldset import (
                SharedFieldsetTemplateSerializer,
            )
            slz_cls = SharedFieldsetTemplateSerializer
        else:
            from src.processes.serializers.templates.fieldset import (
                FieldsetTemplateSerializer,
            )
            slz_cls = FieldsetTemplateSerializer
        return dict(slz_cls(fieldset).data)

    def get_clone(self) -> FieldsetTemplate:

        """ Creates a shared FieldSetTemplate clone of self.instance """

        instance_data = self.to_json(self.instance)
        clone_data = self.get_new_fieldset_data(
            shared_fieldset_data=instance_data,
        )
        clone_data['name'] = clone_data['name'] + ' - clone'
        source_fieldset = self.instance
        clone = self._create_shared_fieldset(**clone_data)
        AuditEventService.fieldset_cloned(
            user=self.user,
            auth_type=self.auth_type,
            clone=clone,
            source_fieldset=source_fieldset,
        )
        return clone
