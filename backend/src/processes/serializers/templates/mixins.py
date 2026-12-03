import contextlib
from typing import Any, Dict, List, Optional, Set

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.core.exceptions import ObjectDoesNotExist
from rest_framework.serializers import Serializer

from src.processes.messages.fieldset import MSG_FS_0013
from src.processes.messages.template import MSG_PT_0041
from src.processes.models.templates.kickoff import Kickoff
from src.processes.models.templates.task import TaskTemplate
from src.processes.models.templates.template import Template
from src.processes.models.templates.fields import FieldTemplate
from src.processes.models.templates.fieldset import FieldsetTemplate
from src.generics.exceptions import BaseServiceException
from src.processes.services.fieldsets.fieldset import (
    FieldSetTemplateService,
)
from src.utils.validation import raise_validation_error

UserModel = get_user_model()


class CreateOrUpdateInstanceMixin:

    def _get_create_or_update_fields(self) -> Set[str]:
        value = getattr(self.Meta, 'create_or_update_fields', None)
        if value is None:
            raise Exception(
                f'You should set a Meta.create_or_update_fields value for'
                f' the {self.__class__!s}',
            )
        if not isinstance(value, set):
            raise Exception(
                '"create_or_update_fields" must be of type "Set".',
            )
        if 'id' in value:
            raise Exception(
                '"create_or_update_fields" contains "id" field. '
                'It should be removed from the list.',
            )
        return value

    def _get_create_or_update_data(
        self,
        validated_data: Dict[str, Any],
    ) -> Dict[str, Any]:

        data = {}
        create_or_update_fields = self._get_create_or_update_fields()
        for field_name in create_or_update_fields:
            with contextlib.suppress(KeyError):
                data[field_name] = validated_data[field_name]
        return data

    def _update(
        self,
        instance,
        validated_data: Dict[str, Any],
    ):

        data = self._get_create_or_update_data(validated_data)
        for field_name, field_value in data.items():
            setattr(instance, field_name, field_value)
        with transaction.atomic():
            instance.save()

    def _create(
        self,
        validated_data: Dict[str, Any],
    ):
        data = self._get_create_or_update_data(validated_data)
        with transaction.atomic():
            return self.Meta.model.objects.create(**data)

    def create_or_update_instance(
        self,
        validated_data: Dict[str, Any],
        instance: Optional = None,
        not_unique_exception_msg: Optional[str] = None,
    ) -> Any:

        try:
            if instance:
                self._update(
                    instance=instance,
                    validated_data=validated_data,
                )
            else:
                instance = self._create(
                    validated_data=validated_data,
                )
        except IntegrityError as ex:
            if not_unique_exception_msg:
                raise_validation_error(
                    api_name=validated_data.get('api_name'),
                    message=not_unique_exception_msg,
                )
            raise ex
        return instance


class CreateOrUpdateRelatedMixin:

    def _get_api_primary_field(self, slz_cls) -> str:
        api_primary_field = getattr(slz_cls.Meta, 'api_primary_field', None)
        if api_primary_field is None:
            raise Exception(
                f'You should set a Meta.api_primary_field value for'
                f' the {slz_cls!s}',
            )
        return api_primary_field

    def _get_related_serializer(
        self,
        slz_cls,
        data,
        ancestors_data,
        slz_context=None,
    ) -> Serializer:

        """ This method checks existing of object either by id or api_name.
            If objects exists then returns serializer
            for update else for create. """

        slz_context = {} if slz_context is None else slz_context
        model_cls = slz_cls.Meta.model
        slz = None
        api_primary_field = self._get_api_primary_field(slz_cls)
        primary_value = data.get(api_primary_field)
        if primary_value:
            obj_filter = ancestors_data.copy()
            obj_filter[api_primary_field] = primary_value
            instance = model_cls.objects.filter(**obj_filter).first()
            if instance:
                slz = slz_cls(instance, data=data, context=slz_context)
        if slz is None:
            data.pop('id', None)
            for field_name, value in ancestors_data.items():
                data[field_name] = value
            slz = slz_cls(data=data, context=slz_context)
        return slz

    def _get_related_one_serializer(
        self,
        slz_cls,
        data,
        ancestors_data,
        slz_context=None,
    ):
        """ This method checks existing of one related object.
            If objects exists then returns serializer
            for update else for create. """

        slz_context = {} if slz_context is None else slz_context
        model_cls = slz_cls.Meta.model
        instance = model_cls.objects.filter(**ancestors_data).first()
        if instance:
            slz = slz_cls(instance, data=data, context=slz_context)
        else:
            data.pop('id', None)
            for field_name, value in ancestors_data.items():
                data[field_name] = value
            slz = slz_cls(data=data, context=slz_context)
        return slz

    def create_or_update_related_one(
        self,
        slz_cls,
        ancestors_data: Dict[str, Any],
        slz_context: Optional[Dict[str, Any]] = None,
        data: Optional[Dict[str, Any]] = None,
    ):

        """ Create or update one to one related record
            and delete prev record
            If not the data - then all prev records are deleted """

        existent_ids = set()
        if data:
            slz = self._get_related_one_serializer(
                slz_cls=slz_cls,
                slz_context=slz_context,
                data=data,
                ancestors_data=ancestors_data,
            )
            slz.is_valid(raise_exception=True)
            obj = slz.save()
            existent_ids.add(obj.id)
        model_cls = slz_cls.Meta.model
        model_cls.objects.filter(**ancestors_data).exclude(
            id__in=existent_ids,
        ).delete()

    def create_or_update_related(
        self,
        slz_cls,
        ancestors_data: Dict[str, Any],
        slz_context: Optional[Dict[str, Any]] = None,
        data: Optional[List[Dict[str, Any]]] = None,
    ):

        """ Create or update foreign key related records
            in right order and delete prev record
            If not the data - then all prev records are deleted """

        model_cls = slz_cls.Meta.model
        if data:
            existent_ids = set()
            api_primary_field = self._get_api_primary_field(slz_cls)
            for elem in data:
                primary_value = elem.get(api_primary_field)
                if primary_value:
                    existent_ids.add(primary_value)
            model_cls.objects.filter(**ancestors_data).exclude(
                **{f'{api_primary_field}__in': existent_ids},
            ).delete()
        else:
            model_cls.objects.filter(**ancestors_data).delete()

        if data:
            for el in data:
                slz = self._get_related_serializer(
                    slz_cls=slz_cls,
                    slz_context=slz_context,
                    data=el,
                    ancestors_data=ancestors_data,
                )
                slz.is_valid(raise_exception=True)
                slz.save()


class CustomValidationApiNameMixin:

    def additional_validate_api_name(
        self,
        value: Any,
        **kwargs,
    ):
        if (
            self.instance
            and (
                not value
                or self.instance.api_name != value
            )
        ):
            raise_validation_error(
                message=MSG_PT_0041(
                    old_api_name=self.instance.api_name,
                    new_api_name=value,
                ),
            )


class FieldsetMixin:

    @staticmethod
    def _build_step_fields_map(
        fieldsets: list,
    ) -> Dict[str, str]:

        """Map shared field api_name → clone field api_name
            for already-bound fieldsets on the step.
            Uses two batch queries (shared fields + clone
            fields) regardless of fieldset count. """

        result: Dict[str, str] = {}
        fs_with_shared = [
            f for f in fieldsets
            if f.shared_fieldset_id
        ]
        if not fs_with_shared:
            return result
        shared_ids = {
            f.shared_fieldset_id
            for f in fs_with_shared
        }
        shared_by_fs: Dict[int, list] = {}
        for fs_id, api in (
            FieldTemplate.objects.filter(
                fieldset_id__in=shared_ids,
            )
            .order_by('fieldset_id', 'id')
            .values_list('fieldset_id', 'api_name')
        ):
            shared_by_fs.setdefault(
                fs_id, [],
            ).append(api)
        clone_by_fs: Dict[int, list] = {}
        for fs_id, api in (
            FieldTemplate.objects.filter(
                fieldset_id__in=[
                    f.id for f in fs_with_shared
                ],
            )
            .order_by('fieldset_id', 'id')
            .values_list('fieldset_id', 'api_name')
        ):
            clone_by_fs.setdefault(
                fs_id, [],
            ).append(api)
        for fs in fs_with_shared:
            for old, new in zip(
                shared_by_fs.get(
                    fs.shared_fieldset_id, [],
                ),
                clone_by_fs.get(fs.id, []),
            ):
                result[old] = new
        return result

    @staticmethod
    def create_or_update_fieldsets(
        fieldsets_data: List[Dict],
        template: Template,
        user: UserModel,
        task: Optional[TaskTemplate] = None,
        kickoff: Optional[Kickoff] = None,
    ):

        """ Sync fieldsets for kickoff/task when activating a template.

            Existing fieldsets are matched by api_name and partially updated.
            New ones with non-empty fields/rulesets are created as-is
            (preserves draft api_names); compact shared_fieldset_id
            references are cloned via create_from_shared. Fieldsets missing
            from the payload are deleted. """

        instance = task or kickoff
        existing_fieldsets = {
            f.api_name: f
            for f in instance.fieldsets.all()
        }

        matched_existing = [
            existing_fieldsets[fd.get('api_name')]
            for fd in fieldsets_data
            if (
                fd.get('api_name')
                and fd.get('api_name') in existing_fieldsets
            )
        ]
        external_fields_map = (
            FieldsetMixin._build_step_fields_map(
                matched_existing,
            )
        )

        fieldsets_api_names = set()
        for fieldset_data in fieldsets_data:
            fieldset_api_name = fieldset_data.get('api_name')
            if fieldset_api_name and fieldset_api_name in existing_fieldsets:
                fieldset = existing_fieldsets[fieldset_api_name]
                update_kwargs = {}
                if fieldset.order != fieldset_data['order']:
                    update_kwargs['order'] = fieldset_data['order']
                if fieldset.title != fieldset_data['title']:
                    update_kwargs['title'] = fieldset_data['title']
                if fieldset.description != fieldset_data['description']:
                    update_kwargs['description'] = fieldset_data['description']

                if update_kwargs:
                    service = FieldSetTemplateService(
                        instance=fieldset,
                        user=user,
                    )
                    service.partial_update(
                        order=fieldset_data['order'],
                        title=fieldset_data.get('title'),
                        description=fieldset_data.get('description'),
                    )
                fieldsets_api_names.add(fieldset.api_name)
            else:
                shared_fieldset = fieldset_data['shared_fieldset_id']
                service = FieldSetTemplateService(user=user)
                # Draft already expanded via get_new_fieldset_data
                # — create as-is to preserve field/rule api_names.
                # Otherwise clone from shared.
                try:
                    # validated_data always has fields/rulesets defaults ([]).
                    # Non-empty means payload is expanded — create as-is.
                    # Otherwise clone from shared (compact reference).
                    if (
                        fieldset_data.get('fields')
                        or fieldset_data.get('rulesets')
                    ):
                        fieldset = service.create(
                            name=(
                                fieldset_data.get('name')
                                or shared_fieldset.name
                            ),
                            title=fieldset_data.get(
                                'title',
                                shared_fieldset.title,
                            ),
                            description=fieldset_data.get(
                                'description',
                                shared_fieldset.description,
                            ),
                            api_name=fieldset_data.get('api_name'),
                            label_position=(
                                fieldset_data.get('label_position')
                                or shared_fieldset.label_position
                            ),
                            layout=(
                                fieldset_data.get('layout')
                                or shared_fieldset.layout
                            ),
                            fields=fieldset_data.get('fields') or [],
                            rulesets=fieldset_data.get('rulesets') or [],
                            order=fieldset_data['order'],
                            is_shared=False,
                            shared_fieldset_id=shared_fieldset.id,
                            template_id=template.id,
                            task_id=task.id if task else None,
                            kickoff_id=kickoff.id if kickoff else None,
                        )
                    else:
                        shared_data = (
                            FieldSetTemplateService.to_json(
                                shared_fieldset,
                            )
                        )
                        fieldset = service.create_from_shared(
                            shared_fieldset_data=shared_data,
                            shared_fieldset_id=(
                                shared_fieldset.id
                            ),
                            template_id=template.id,
                            task_id=(
                                task.id if task else None
                            ),
                            kickoff_id=(
                                kickoff.id
                                if kickoff else None
                            ),
                            order=fieldset_data['order'],
                            api_name=fieldset_data.get(
                                'api_name',
                            ),
                            title=fieldset_data.get(
                                'title',
                            ),
                            description=fieldset_data.get(
                                'description',
                            ),
                            external_fields_map=(
                                external_fields_map
                            ),
                        )
                        clone_apis = list(
                            fieldset.fields
                            .order_by('id')
                            .values_list(
                                'api_name', flat=True,
                            ),
                        )
                        for sf, cf in zip(
                            shared_data.get(
                                'fields', [],
                            ),
                            clone_apis,
                        ):
                            external_fields_map[
                                sf['api_name']
                            ] = cf
                except BaseServiceException as ex:
                    raise_validation_error(
                        api_name=fieldset_api_name,
                        message=ex.message,
                    )
                except IntegrityError:
                    step_name = 'Kickoff' if kickoff else task.name
                    raise_validation_error(
                        api_name=fieldset_api_name,
                        message=MSG_FS_0013(
                            name=step_name,
                            api_name=fieldset_api_name,
                        ),
                    )
                fieldsets_api_names.add(fieldset.api_name)
        instance.fieldsets.exclude(api_name__in=fieldsets_api_names).delete()

    def _get_draft_fieldset_api_names(self) -> Set[str]:

        """ Return api_names of fieldsets already stored in TemplateDraft
            (kickoff and tasks). Empty set if template/draft is missing. """

        instance = getattr(self, 'instance', None)
        if not instance:
            return set()
        draft = instance.get_draft()
        if not isinstance(draft, dict):
            return set()
        api_names = set()
        kickoff = draft.get('kickoff') or {}
        for fieldset in kickoff.get('fieldsets') or []:
            if isinstance(fieldset, dict) and fieldset.get('api_name'):
                api_names.add(fieldset['api_name'])
        for task in draft.get('tasks') or []:
            if not isinstance(task, dict):
                continue
            for fieldset in task.get('fieldsets') or []:
                if isinstance(fieldset, dict) and fieldset.get('api_name'):
                    api_names.add(fieldset['api_name'])
        return api_names

    def get_draft_fieldsets(self, fieldsets_data: Any):

        """ Normalize fieldsets for TemplateDraft on save_as_draft.

            Fieldsets already present in TemplateDraft (by api_name) are kept
            as-is to avoid regenerating nested api_names. Compact
            shared_fieldset_id references are expanded via
            get_new_fieldset_data. Invalid or cross-account shared fieldsets
            are dropped.

            Builds an external_fields_map (shared api_name → clone api_name)
            so that cross-fieldset Show-rule references are resolved
            correctly when multiple shared fieldsets are on the same step. """

        result = []
        if isinstance(fieldsets_data, list):
            draft_api_names = (
                self._get_draft_fieldset_api_names()
            )
            external_fields_map: Dict[str, str] = {}
            account_id = self.context['user'].account_id
            for fieldset_data in fieldsets_data:
                api_name = fieldset_data.get('api_name')
                if api_name and api_name in draft_api_names:
                    shared_id = fieldset_data.get(
                        'shared_fieldset_id',
                    )
                    if shared_id:
                        try:
                            shared_fs = (
                                FieldsetTemplate.objects.get(
                                    account_id=account_id,
                                    id=int(shared_id),
                                    is_shared=True,
                                )
                            )
                            shared_data = (
                                FieldSetTemplateService
                                .to_json(shared_fs)
                            )
                            for sf, ef in zip(
                                shared_data.get(
                                    'fields', [],
                                ),
                                fieldset_data.get(
                                    'fields', [],
                                ),
                            ):
                                external_fields_map[
                                    sf['api_name']
                                ] = ef['api_name']
                        except (
                            TypeError,
                            ValueError,
                            ObjectDoesNotExist,
                        ):
                            pass
                    result.append(fieldset_data)
                    continue
                try:
                    shared_fieldset_id = int(
                        fieldset_data.get(
                            'shared_fieldset_id',
                        ),
                    )
                    shared_fieldset = (
                        FieldsetTemplate.objects.get(
                            account_id=account_id,
                            id=shared_fieldset_id,
                            is_shared=True,
                        )
                    )
                except (
                    TypeError,
                    ValueError,
                    ObjectDoesNotExist,
                ):
                    continue
                order = fieldset_data.get('order', 0)
                service = FieldSetTemplateService()
                shared_data = (
                    FieldSetTemplateService.to_json(
                        shared_fieldset,
                    )
                )
                new_fieldset_data = (
                    service.get_new_fieldset_data(
                        shared_fieldset_data=shared_data,
                        api_name=fieldset_data.get(
                            'api_name',
                        ),
                        title=fieldset_data.get('title'),
                        description=fieldset_data.get(
                            'description',
                        ),
                        external_fields_map=(
                            external_fields_map
                        ),
                    )
                )
                for sf, nf in zip(
                    shared_data.get('fields', []),
                    new_fieldset_data.get('fields', []),
                ):
                    external_fields_map[
                        sf['api_name']
                    ] = nf['api_name']
                new_fieldset_data['order'] = order
                new_fieldset_data[
                    'shared_fieldset_id'
                ] = shared_fieldset_id
                result.append(new_fieldset_data)
        return result
