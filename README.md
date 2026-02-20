# Teide Python

Python bindings for the [Teide](https://github.com/TeideDB/teide) columnar dataframe engine.

## Install

```bash
pip install teide
```

## Quick Start

```python
from teide import Context, col

with Context() as ctx:
    df = ctx.read_csv("data.csv")

    result = (
        df.filter(col("price") > 0)
          .group_by("category")
          .agg(col("price").sum(), col("price").mean())
          .sort("price_sum", descending=True)
          .collect()
    )

    print(result)
```

## Features

- Lazy evaluation with automatic query optimization
- Morsel-driven parallel execution across all cores
- Zero-copy NumPy interop for numeric columns
- Fast CSV reader with parallel parsing

## Development

```bash
# Clone with vendored C core
git clone https://github.com/TeideDB/teide-py.git
cd teide-py
git clone --depth=1 https://github.com/TeideDB/teide.git vendor/teide

# Install in development mode
pip install -e .
```

## License

MIT
