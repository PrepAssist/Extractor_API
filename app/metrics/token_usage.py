class TokenUsage:

    def __init__(self):

        self.input_tokens = 0

        self.output_tokens = 0

    def add(

        self,

        inp,

        out

    ):

        self.input_tokens += inp

        self.output_tokens += out


token_usage = TokenUsage()
