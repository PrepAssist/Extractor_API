from abc import ABC, abstractmethod

from app.workflows.models import WorkflowResult


class BaseWorkflow(ABC):

    def __init__(self, name):

        self.name = name

    @abstractmethod

    async def execute(self, **kwargs) -> WorkflowResult:

        pass
