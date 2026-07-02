from typing import List

from app.memory.models import MemoryItem


class LongTermMemory:

    """
    Long-term memory storage.

    Production:
    - Firestore
    - Redis Cache
    - Pinecone Memory Index
    """

    async def save(
        self,
        memory: MemoryItem
    ) -> bool:
        """
        Save a memory item.

        TODO:
        Replace with Firestore.
        """

        return True

    async def load(
        self,
        user_id: str,
        limit: int = 50
    ) -> List[MemoryItem]:
        """
        Load previous memories.

        TODO:
        Replace with Firestore query.
        """

        return []

    async def search(
        self,
        user_id: str,
        query: str,
        limit: int = 10
    ) -> List[MemoryItem]:
        """
        Semantic memory search.

        Future:
        Use Pinecone namespace:
            memory-{user_id}
        """

        return []

    async def delete(
        self,
        memory_id: str
    ) -> bool:
        """
        Delete memory.
        """

        return True

    async def clear_user(
        self,
        user_id: str
    ) -> bool:
        """
        Delete all memories for one user.
        """

        return True


long_term_memory = LongTermMemory()
