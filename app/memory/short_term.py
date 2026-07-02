from typing import List

from app.memory.models import MemoryItem


class ShortTermMemory:

    def __init__(self):

        self.messages: List[MemoryItem] = []

    def add(self, message: MemoryItem):

        self.messages.append(message)

    def get(self):

        return self.messages[-20:]

    def clear(self):

        self.messages = []
