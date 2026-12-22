"""Segurança do parsing (SPEC §9.3, §19.2): XXE, entidades, ZIP bomb e path traversal."""

import io
import zipfile

import pytest

from app.modules.ingestion.mappings import LayoutError, parse_document
from app.modules.ingestion.safe_io import UnsafeInputError, extract_zip, parse_xml

XXE = b"""<?xml version="1.0"?>
<!DOCTYPE foo [<!ENTITY xxe SYSTEM "file:///etc/passwd">]>
<nfeProc xmlns="http://www.portalfiscal.inf.br/nfe">&xxe;</nfeProc>"""

LAUGHS = b"""<?xml version="1.0"?>
<!DOCTYPE lolz [<!ENTITY lol "lol"><!ENTITY lol2 "&lol;&lol;&lol;&lol;&lol;">]>
<lolz>&lol2;</lolz>"""

NO_DOCTYPE_ENTITY = b"""<?xml version="1.0"?><a>&xxe;</a>"""


def _zip(entries: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in entries.items():
            zf.writestr(name, data)
    return buffer.getvalue()


@pytest.mark.parametrize("payload", [XXE, LAUGHS])
def test_xml_with_doctype_or_entities_is_rejected(payload: bytes) -> None:
    with pytest.raises(UnsafeInputError) as err:
        parse_xml(payload)
    assert err.value.code == "xml_forbidden"


def test_undefined_entity_is_rejected_as_malformed() -> None:
    with pytest.raises(UnsafeInputError) as err:
        parse_xml(NO_DOCTYPE_ENTITY)
    assert err.value.code == "xml_invalid"


def test_malformed_and_oversized_xml() -> None:
    with pytest.raises(UnsafeInputError):
        parse_xml(b"<a><b></a>")
    with pytest.raises(UnsafeInputError) as err:
        parse_xml(b"<a>" + b"x" * (5 * 1024 * 1024) + b"</a>")
    assert err.value.code == "xml_too_large"


def test_unknown_layout() -> None:
    with pytest.raises(LayoutError) as err:
        parse_document(parse_xml(b"<root xmlns='urn:x'/>"))
    assert err.value.code == "layout_unsupported"


@pytest.mark.parametrize(
    "name", ["../evil.xml", "/etc/evil.xml", "a/../../evil.xml", "..\\evil.xml", "C:/evil.xml"]
)
def test_zip_path_traversal_is_rejected(name: str) -> None:
    with pytest.raises(UnsafeInputError) as err:
        extract_zip(_zip({name: b"<a/>"}), max_files=10, max_uncompressed_bytes=10**6)
    assert err.value.code == "zip_path_traversal"


def test_zip_limits() -> None:
    many = _zip({f"{i}.xml": b"<a/>" for i in range(5)})
    with pytest.raises(UnsafeInputError) as err:
        extract_zip(many, max_files=4, max_uncompressed_bytes=10**6)
    assert err.value.code == "zip_too_many_files"

    bomb = _zip({"big.xml": b"<a>" + b"0" * 2_000_000 + b"</a>"})
    assert len(bomb) < 50_000  # comprime muito
    with pytest.raises(UnsafeInputError) as err:
        extract_zip(bomb, max_files=10, max_uncompressed_bytes=1_000_000)
    assert err.value.code == "zip_too_large"

    with pytest.raises(UnsafeInputError) as err:
        extract_zip(_zip({"leia.txt": b"oi"}), max_files=10, max_uncompressed_bytes=10**6)
    assert err.value.code == "zip_empty"

    with pytest.raises(UnsafeInputError) as err:
        extract_zip(b"PK\x03\x04garbage", max_files=10, max_uncompressed_bytes=10**6)
    assert err.value.code == "zip_invalid"


def test_zip_keeps_only_xml_files() -> None:
    files = extract_zip(
        _zip({"notas/a.xml": b"<a/>", "leia.txt": b"oi", "b.XML": b"<b/>"}),
        max_files=10,
        max_uncompressed_bytes=10**6,
    )
    assert sorted(f.name for f in files) == ["b.XML", "notas/a.xml"]
