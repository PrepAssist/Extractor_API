from typing import Dict

from app.workflows.base import BaseWorkflow


class WorkflowRegistry:

    def __init__(self):

        self.workflows: Dict[str, BaseWorkflow] = {}

    def register(self, workflow):

        self.workflows[workflow.name] = workflow

    def get(self, name):

        return self.workflows[name]


registry = WorkflowRegistry()
