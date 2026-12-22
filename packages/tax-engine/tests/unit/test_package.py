import tax_engine


def test_version_is_exposed() -> None:
    assert tax_engine.__version__ == "0.1.0"
