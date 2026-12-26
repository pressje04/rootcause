from importlib.metadata import distribution


def test_installed_rootcause_package_is_importable() -> None:
    """Check the installed package and distribution metadata (NFR-012, V-NFR-012)."""
    import rootcause

    assert rootcause.__name__ == "rootcause"
    assert distribution("rootcause").metadata["Name"] == "rootcause"
