from src.processes.models.workflows.fields import TaskField

from .base import Resolver


class GroupResolver(Resolver):
    def _prepare_args(self):
        self.predicate_value = (
            int(self._predicate.value)
            if self._predicate.value
            else None
        )
        self._field = TaskField.objects.get(
            workflow_id=self._workflow_id,
            api_name=self._predicate.field,
        )
        self.field_value = self._field.group_id or None
