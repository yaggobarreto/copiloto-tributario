"""Motor de regras tributárias determinístico (CBS/IBS)."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("tax-engine")
except PackageNotFoundError:  # pragma: no cover - pacote não instalado
    __version__ = "0.0.0"

__all__ = ["__version__"]
