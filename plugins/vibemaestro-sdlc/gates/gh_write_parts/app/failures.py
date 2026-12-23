"""What a step raises: a refusal of this process, a call GitHub did not find or refused."""
import gate_common as G


class Stop(Exception):
    """A run step, a post-check or an undo step refuses (rc 1); this process wrote nothing."""


class NotFound(G.Infra):
    pass


class Rejected(G.Infra):
    """GitHub answered the write with an HTTP 4xx: it did not land."""
