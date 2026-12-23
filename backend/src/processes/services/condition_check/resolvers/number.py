from decimal import Decimal

from src.processes.models.workflows.fields import TaskField

from .base import Resolver


class NumberResolver(Resolver):
    def _prepare_args(self):
        self.predicate_value = (
            Decimal(self._predicate.value) if self._predicate.value else None
        )
        self._field = TaskField.objects.get(
            workflow_id=self._workflow_id,
            api_name=self._predicate.field,
        )
        self.field_value = (
            Decimal(self._field.value)
            if self._field.value else None
        )
