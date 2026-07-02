from enum import Enum


class AgentState(str, Enum):

    IDLE = "idle"

    THINKING = "thinking"

    RETRIEVING = "retrieving"

    PROCESSING = "processing"

    GENERATING = "generating"

    COMPLETED = "completed"

    FAILED = "failed"
