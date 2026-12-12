from src.processes.models.workflows.fields import TaskField

from .base import Resolver


class FileResolver(Resolver):
    def _prepare_args(self):
        field = TaskField.objects.get(
            workflow_id=self._workflow_id,
            api_name=self._predicate.field,
        )
        self.field_value = field.storage_attachments.exists() or None
