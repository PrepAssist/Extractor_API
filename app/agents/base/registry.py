from typing import Dict

from app.agents.base.agent import BaseAgent


class AgentRegistry:

    def __init__(self):

        self._agents: Dict[str, BaseAgent] = {}

    def register(

        self,

        agent: BaseAgent

    ):

        self._agents[agent.name] = agent

    def get(

        self,

        name: str

    ) -> BaseAgent:

        return self._agents[name]

    def list(self):

        return list(self._agents.keys())
