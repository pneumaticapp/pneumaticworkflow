from src.processes.models.workflows.fields import TaskField

from .base import Resolver


class StringResolver(Resolver):
    def _prepare_args(self):
        self.predicate_value = self._predicate.value
        self._field = TaskField.objects.get(
            workflow_id=self._workflow_id,
            api_name=self._predicate.field,
        )
        self.field_value = self._field.value or None
