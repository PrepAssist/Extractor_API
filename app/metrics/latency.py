class Latency:

    def __init__(self):

        self.values = []

    def record(

        self,

        seconds

    ):

        self.values.append(seconds)

    def average(self):

        if not self.values:

            return 0

        return sum(self.values) / len(self.values)


latency = Latency()
