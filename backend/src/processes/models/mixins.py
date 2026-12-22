from abc import abstractmethod
from typing import Dict, Optional

from django.contrib.auth import get_user_model
from django.contrib.postgres.fields import ArrayField
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models.query import QuerySet

from src.accounts.models import UserGroup
from src.processes.enums import (
    ConditionAction,
    FieldType,
    LabelPosition,
    FieldSetLayout,
    PerformerType,
    PredicateOperator,
    PredicateType,
    FieldSetRuleType,
)
from src.datasets.models import Dataset


UserModel = get_user_model()


class RawPerformerMixin(models.Model):

    class Meta:
        abstract = True

    type = models.CharField(
        max_length=100,
        choices=PerformerType.choices,
    )
    user = models.ForeignKey(
        UserModel,
        on_delete=models.CASCADE,
        null=True,
    )
    group = models.ForeignKey(
        UserGroup,
        on_delete=models.CASCADE,
        null=True,
    )
    source_task_api_name = models.CharField(
        max_length=200,
        null=True,
        blank=True,
    )


class WorkflowMixin(models.Model):

    class Meta:
        abstract = True

    description = models.TextField(null=True)
    date_created = models.DateTimeField(auto_now_add=True)
    finalizable = models.BooleanField(default=False)
    version = models.IntegerField(default=0)
    reminder_notification = models.BooleanField(default=False)
    completion_notification = models.BooleanField(default=False)
    starter_can_delete = models.BooleanField(default=False)

    @abstractmethod
    def get_kickoff_output_fields(
        self,
        fields_filter_kwargs: Optional[Dict] = None,
    ) -> QuerySet:

        """ Return the output fields from kickoff """

    @abstractmethod
    def get_tasks_output_fields(
        self,
        tasks_filter_kwargs: Optional[Dict] = None,
        tasks_exclude_kwargs: Optional[Dict] = None,
        fields_filter_kwargs: Optional[Dict] = None,
    ) -> QuerySet:

        """ Return the output fields from tasks """

    def get_fields(
        self,
        tasks_filter_kwargs: Optional[Dict] = None,
        tasks_exclude_kwargs: Optional[Dict] = None,
        fields_filter_kwargs: Optional[Dict] = None,
    ) -> QuerySet:

        """ Return the output fields from kickoff and tasks """

        kickoff_fields_qst = self.get_kickoff_output_fields(
            fields_filter_kwargs=fields_filter_kwargs,
        )
        tasks_fields_qst = self.get_tasks_output_fields(
            tasks_filter_kwargs=tasks_filter_kwargs,
            tasks_exclude_kwargs=tasks_exclude_kwargs,
            fields_filter_kwargs=fields_filter_kwargs,
        )
        return kickoff_fields_qst.union(tasks_fields_qst)

    def get_fields_as_dict(
        self,
        tasks_filter_kwargs: Optional[Dict] = None,
        tasks_exclude_kwargs: Optional[Dict] = None,
        fields_filter_kwargs: Optional[Dict] = None,
        dict_key: Optional[str] = None,
    ) -> dict:

        """ Returns fields mapped by field attribute
            {field.attribute: field, ...} """

        fields = self.get_fields(
            tasks_filter_kwargs=tasks_filter_kwargs,
            tasks_exclude_kwargs=tasks_exclude_kwargs,
            fields_filter_kwargs=fields_filter_kwargs,
        )
        result = {}
        for field in fields:
            result[getattr(field, dict_key)] = field
        return result

    def get_kickoff_fields_values(self) -> Dict[str, str]:

        """ Returns fields markdown representations mapped by field api_name
            {field.api_name: str} """

        fields = self.get_kickoff_output_fields()
        return {
            field.api_name: (
                '' if field.is_hidden else field.markdown_value
            )
            for field in fields
        }

    def get_fields_markdown_values(
        self,
        tasks_filter_kwargs: Optional[Dict] = None,
        tasks_exclude_kwargs: Optional[Dict] = None,
        fields_filter_kwargs: Optional[Dict] = None,
    ) -> Dict[str, str]:

        """ Returns fields markdown representations mapped by field api_name
            {field.api_name: str}
            Hidden fields return empty string so that template
            variables are replaced with blank, not leaked. """

        fields = self.get_fields(
            tasks_filter_kwargs=tasks_filter_kwargs,
            tasks_exclude_kwargs=tasks_exclude_kwargs,
            fields_filter_kwargs=fields_filter_kwargs,
        )
        return {
            field.api_name: (
                '' if field.is_hidden else field.markdown_value
            )
            for field in fields
        }

    def get_kickoff_fields_markdown_values(
        self,
        fields_filter_kwargs: Optional[Dict] = None,
    ) -> Dict[str, str]:

        """ Returns kickoff fields markdown representations
            mapped by field api_name {field.api_name: str}
            Hidden fields return empty string. """

        fields = self.get_kickoff_output_fields(
            fields_filter_kwargs=fields_filter_kwargs,
        )
        return {
            field.api_name: (
                '' if field.is_hidden else field.markdown_value
            )
            for field in fields
        }


class TaskMixin(models.Model):

    class Meta:
        abstract = True

    description = models.TextField(null=True, blank=True)
    number = models.PositiveIntegerField(
        default=1,
        validators=[MinValueValidator(1)],
    )
    require_completion_by_all = models.BooleanField(default=False)
    skip_for_starter = models.BooleanField(default=False)
    skip_on_return = models.BooleanField(default=False)
    revert_task = models.CharField(
        max_length=255,
        null=True,
        blank=True,
        help_text='Api name task to revert',
    )
    parents = ArrayField(
        base_field=models.CharField(max_length=200),
        default=list,
        help_text='Api names of task parents',
    )


class FieldMixin(models.Model):

    class Meta:
        abstract = True

    name = models.TextField()
    type = models.CharField(
        choices=FieldType.CHOICES,
        max_length=10,
    )
    description = models.TextField(null=True, blank=True)
    is_required = models.BooleanField(default=False)
    order = models.IntegerField(default=0)
    is_hidden = models.BooleanField(default=False)
    dataset = models.ForeignKey(
        Dataset,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )


class ConditionMixin(models.Model):

    class Meta:
        abstract = True

    action = models.CharField(
        max_length=20,
        choices=ConditionAction.CHOICES,
    )
    order = models.PositiveSmallIntegerField(default=0)


class PredicateMixin(models.Model):

    # TODO add account field

    class Meta:
        abstract = True

    operator = models.CharField(
        choices=PredicateOperator.CHOICES,
        max_length=30,
    )
    # TODO Rename to source_id
    field = models.CharField(
        max_length=200,
        null=True,
    )
    # TODO Rename to source_type
    field_type = models.CharField(
        choices=PredicateType.CHOICES,
        max_length=20,
    )
    value = models.CharField(
        null=True,
        max_length=200,
    )
    user = models.ForeignKey(
        UserModel,
        on_delete=models.CASCADE,
        null=True,
    )
    group = models.ForeignKey(
        UserGroup,
        on_delete=models.CASCADE,
        null=True,
    )


class TaskRawPerformersMixin:

    @abstractmethod
    def _get_raw_performer(
        self,
        api_name: str,
        performer_type: PerformerType = PerformerType.USER,
        user: Optional[UserModel] = None,
        group: Optional[UserGroup] = None,
        user_id: Optional[int] = None,
        field=None,
        **kwargs,
    ):

        """ Returns new a raw performer object with given data """

    @abstractmethod
    def add_raw_performer(
        self,
        user: Optional[UserModel] = None,
        group: Optional[UserGroup] = None,
        user_id: Optional[int] = None,
        field=None,
        api_name: Optional[str] = None,
        performer_type: PerformerType = PerformerType.USER,
        **kwargs,
    ) -> object:

        """ Creates and returns a raw performer for a task with given data """

    def delete_raw_performer(
        self,
        user: Optional[UserModel] = None,
        group: Optional[UserGroup] = None,
        field=None,
        performer_type: PerformerType = PerformerType.USER,
        source_task_api_name: Optional[str] = None,
    ) -> int:

        """ Delete a raw_performer
            and returns the number of objects deleted """

        if (
            performer_type not in (
                PerformerType.WORKFLOW_STARTER,
                PerformerType.MANAGER,
            )
            and user is None and group is None and field is None
        ):
            raise Exception(
                'Raw performer should be linked with field or user',
            )

        return self.raw_performers.filter(
            type=performer_type,
            user=user,
            group=group,
            field=field,
            source_task_api_name=source_task_api_name,
        ).delete()

    def delete_raw_performers(self):

        """ Delete all raw performers """

        self.raw_performers.all().delete()


class ApiNameMixin(models.Model):

    class Meta:
        abstract = True

    api_name = models.CharField(max_length=200)


class FieldMetaMixin(models.Model):

    class Meta:
        abstract = True

    label_position = models.CharField(
        max_length=20,
        choices=LabelPosition.CHOICES,
        default=LabelPosition.TOP,
    )


class BaseFieldSetMixin(FieldMetaMixin):

    class Meta:
        abstract = True

    name = models.TextField(max_length=1000)
    title = models.TextField(blank=True, default='')
    order = models.IntegerField(default=0)
    description = models.TextField(blank=True, default='')
    layout = models.CharField(
        max_length=200,
        choices=FieldSetLayout.CHOICES,
        default=FieldSetLayout.VERTICAL,
    )


class BaseFieldSetRuleMixin(models.Model):

    class Meta:
        abstract = True

    type = models.CharField(
        max_length=50,
        choices=FieldSetRuleType.CHOICES,
    )
    value = models.TextField(blank=True, null=True)
