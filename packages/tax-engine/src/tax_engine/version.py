from importlib.metadata import PackageNotFoundError, version

try:
    ENGINE_VERSION = version("tax-engine")
except PackageNotFoundError:  # pragma: no cover - pacote não instalado
    ENGINE_VERSION = "0.0.0"
