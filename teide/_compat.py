"""Optional dependency helpers."""


def require(package, extra_name):
    """Import and return a package, raising a helpful error if missing.

    Usage inside adapter modules:
        np = require("numpy", "numpy")
    """
    try:
        return __import__(package)
    except ImportError:
        raise ImportError(
            f"This feature requires '{package}'. "
            f"Install with: pip install teide[{extra_name}]"
        ) from None
