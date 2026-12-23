"""The parts of the guarded merge (merge_guard.py) and the handle they read its names through."""


class Handle:
    """The names of one copy of merge_guard.py, read and set where they live: `Handle(globals())` in that copy. A name that
    stays there is read as `M.<name>` by code in this package, and a name set there later is seen by every reader; each copy has
    its own. Not `sys.modules[__name__]`: a copy loaded by path without a registration has no such key. `vars(handle)` is the
    namespace itself. The slot's name is this package's own: another package's handle, loaded in the same process, has another."""
    __slots__ = ("_Handle__merge_guard",)

    def __init__(self, ns):
        object.__setattr__(self, "_Handle__merge_guard", ns)

    def __getattr__(self, name):
        try:
            return self.__merge_guard[name]
        except KeyError:
            raise AttributeError(name) from None

    def __setattr__(self, name, value):
        self.__merge_guard[name] = value

    @property
    def __dict__(self):
        return self.__merge_guard
