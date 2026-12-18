"""Explicit, local collections of reusable painting functions."""

import inspect
from functools import wraps


class Kit:
    """Register trusted Python techniques in this instance only."""

    def __init__(self):
        self._tools = {}

    def __getattr__(self, name):
        """Allow kit.pine(c, ...) for public techniques that do not shadow Kit methods."""
        if not name.startswith("_") and name in self._tools:
            return self._tools[name]
        raise AttributeError(f"{type(self).__name__!r} has no technique {name!r}")

    def tool(self, fn):
        """Decorate a synchronous function whose first argument is the canvas."""
        name = fn.__name__
        if name in self._tools:
            raise ValueError(f"duplicate tool: {name}")
        sig = inspect.signature(fn)
        first = next(iter(sig.parameters.values()), None)
        if first is None or first.kind not in (first.POSITIONAL_ONLY, first.POSITIONAL_OR_KEYWORD):
            raise TypeError("expected a canvas as the first positional parameter")
        if (
            inspect.isgeneratorfunction(fn)
            or inspect.iscoroutinefunction(fn)
            or inspect.isasyncgenfunction(fn)
        ):
            raise TypeError("painting tools must be synchronous, non-generator functions")

        @wraps(fn)
        def paint(*args, **kwargs):
            canvas = sig.bind(*args, **kwargs).arguments[first.name]
            with canvas._change(name):
                return fn(*args, **kwargs)

        self._tools[name] = paint
        return paint

    def names(self, query=None, *, limit=None):
        """Search trusted names and docstrings for any space-separated word."""
        if limit is not None and (type(limit) is not int or limit < 1):
            raise ValueError("limit must be positive")
        names = sorted(self._tools)
        if query is not None:
            if not isinstance(query, str) or not query.strip():
                raise ValueError("use a nonempty search phrase")
            words = set(query.casefold().split())
            ranked = []
            for name in names:
                doc = (inspect.getdoc(self._tools[name]) or "").casefold()
                score = sum(2 if w in name.casefold() else int(w in doc) for w in words)
                if score:
                    ranked.append((-score, name))
            names = [name for _, name in sorted(ranked)]
        return names[:limit]

    def describe(self, name):
        """Return one technique's signature and docstring."""
        fn = self._tools[name]
        return f"{name}{inspect.signature(fn)}\n{inspect.getdoc(fn) or ''}".rstrip()

    def catalog(self, query=None, *, limit=None):
        """Short plain-text handoff for a trusted module, without implementation code."""
        entries = []
        for name in self.names(query, limit=limit):
            fn = self._tools[name]
            doc = inspect.getdoc(fn) or ""
            first = doc.partition("\n")[0]
            entries.append(f"{fn.__module__}.{name}{inspect.signature(fn)}  {first}".rstrip())
        return "\n".join(entries)

    def call(self, name, /, *args, **kwargs):
        """Invoke the decorated function by name."""
        return self._tools[name](*args, **kwargs)
