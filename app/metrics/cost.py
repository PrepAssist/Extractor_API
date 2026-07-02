class CostTracker:

    def __init__(self):

        self.total = 0

    def add(self, amount):

        self.total += amount

    def get(self):

        return self.total


cost_tracker = CostTracker()
