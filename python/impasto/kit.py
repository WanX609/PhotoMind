"""Explicit, local collections of reusable painting functions."""

import inspect
import json
from functools import wraps


class _Parameter:
    """A public parameter can be passed through, but never silently baked into a branch."""

    def __init__(self, name):
        self.name = name

    def _unsupported(self, *_):
        raise TypeError(f"provide {self.name!r} in fixed to evaluate it when publishing")

    __bool__ = __str__ = __eq__ = _unsupported


class _Mark:
    def __init__(self, step, index):
        self.step, self.index = step, index

    def _unsupported(self, *_):
        raise TypeError("a recorded mark can only be passed to another paint action")

    __bool__ = __str__ = __eq__ = _unsupported


class _Recorder:
    """Capture portable paint calls from explicitly invoked trusted code only."""

    def __init__(self):
        self.actions = []

    def __getattr__(self, op):
        from .catalog import PORTABLE
        from .techniques import _signature

        if op not in PORTABLE:
            raise AttributeError(f"{op} cannot be published as a portable paint action")
        signature = _signature(op)

        def record(*args, **kwargs):
            if len(self.actions) >= 64:
                raise ValueError("a portable tool can contain at most 64 paint actions")
            values = signature.bind(None, *args, **kwargs).arguments
            values.pop("self")
            for param in signature.parameters.values():
                if param.kind == param.VAR_KEYWORD:
                    values.update(values.pop(param.name, {}))
            if "op" in values:
                raise ValueError("the operation name is fixed")
            # Snapshot mutable paths at the time of the call, as the canvas would.
            step = json.loads(json.dumps({"op": op, **values}, default=self._value))
            self.actions.append(step)
            return _Mark(step, len(self.actions))

        return record

    @staticmethod
    def _value(value):
        if isinstance(value, _Mark):
            return "$" + value.step.setdefault("as", f"mark{value.index}")
        if isinstance(value, _Parameter):
            return "@" + value.name
        raise TypeError("portable tool arguments must be JSON values")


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
            if isinstance(canvas, _Recorder):
                return fn(*args, **kwargs)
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

    def publish(
        self, name, book, *, as_name=None, fixed=None, description=None, controls=None, example=None
    ):
        """Run a trusted tool once, exporting only its parameterized painting calls.

        The first argument receives a recorder. Remaining named arguments become
        form fields. Bind computed values through fixed, e.g. fixed={"count": 4}.
        """
        fn = self._tools[name].__wrapped__
        params = list(inspect.signature(fn).parameters.values())[1:]
        fixed = {} if fixed is None else fixed
        if not isinstance(fixed, dict) or not fixed.keys() <= {p.name for p in params}:
            raise ValueError("fixed must name tool parameters")
        arguments, defaults = {}, {}
        for param in params:
            if param.kind not in (param.KEYWORD_ONLY, param.POSITIONAL_OR_KEYWORD):
                raise TypeError("publish tools with named parameters after the canvas")
            if param.name in fixed:
                arguments[param.name] = fixed[param.name]
            else:
                arguments[param.name] = _Parameter(param.name)
                if param.default is not param.empty:
                    defaults[param.name] = param.default
        recorder = _Recorder()
        fn(recorder, **arguments)
        if description is None:
            description = (inspect.getdoc(fn) or "").partition("\n")[0][:160]
        return book.save(
            name if as_name is None else as_name,
            recorder.actions,
            defaults=defaults,
            description=description,
            controls=controls,
            example=example,
        )
