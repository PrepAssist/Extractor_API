_metrics = {}


def increment(metric):

    _metrics[metric] = _metrics.get(metric, 0) + 1


def get_metrics():

    return _metrics
