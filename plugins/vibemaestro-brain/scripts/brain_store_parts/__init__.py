"""The parts of the store (brain_store.py) and the handle they read the store's names through."""


class Handle:
    """The names of one copy of brain_store.py, read and set where they live: `Handle(globals())` in that copy. A name another
    file sets there (`WINDOWS`, `write`, `_write_file`, a definition added at the end of the file) is seen by every reader, in
    whatever module it is defined; each copy has its own. Not `sys.modules[__name__]`: a copy loaded by path without a
    registration has no such key. `vars(handle)` is the namespace itself. The slot's name is this package's own: another
    package's handle, loaded in the same process, has another."""
    __slots__ = ("_Handle__store",)

    def __init__(self, ns):
        object.__setattr__(self, "_Handle__store", ns)

    def __getattr__(self, name):
        try:
            return self.__store[name]
        except KeyError:
            raise AttributeError(name) from None

    def __setattr__(self, name, value):
        self.__store[name] = value

    @property
    def __dict__(self):
        return self.__store
