from dataclasses import dataclass, field
from typing import TYPE_CHECKING, List, Optional, Set

from typing_extensions import TypedDict

if TYPE_CHECKING:
    from src.processes.models.workflows.task import Task


class TemplateIntegrationsData(TypedDict):

    id: int
    shared: bool
    zapier: bool
    api: bool
    webhooks: bool


class PrivateTemplateIntegrationsData(TemplateIntegrationsData):

    shared_date_tsp: Optional[str]
    zapier_date_tsp: Optional[str]
    api_date_tsp: Optional[str]
    webhooks_date_tsp: Optional[str]


class TaskData(TypedDict):

    name: str
    description: str
    raw_due_date: Optional[dict]


class LibraryTemplateData(TypedDict):

    name: str
    description: str
    category: str
    kickoff: Optional[dict]
    tasks: List[TaskData]


@dataclass
class ReturnResult:

    """ What the workflow return actually did.
        - started_tasks_ids: started tasks
        - root_tasks: skipped or not started tasks
          the return cannot go further back from
        - blocked_tasks: those of the root tasks whose parents all have
          active descendants in another branch
        - not_started_tasks: tasks whose start condition is not passed
        - went_deeper: the return reached a parent of any task """

    started_tasks_ids: Set[int] = field(default_factory=set)
    root_tasks: List['Task'] = field(default_factory=list)
    blocked_tasks: List['Task'] = field(default_factory=list)
    not_started_tasks: List['Task'] = field(default_factory=list)
    went_deeper: bool = False
