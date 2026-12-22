"""Leitura segura de XML e ZIP (SPEC §9.3).

- XML: parser sem resolução de entidades, sem rede, sem árvores gigantes; documentos com DOCTYPE
  são recusados (bloqueia XXE e "billion laughs" mesmo com entidades internas).
- ZIP: limite de quantidade de arquivos e de tamanho descompactado (zip bomb), nomes com caminho
  absoluto ou ".." recusados (path traversal); só arquivos .xml são considerados.
"""

import io
import zipfile
from dataclasses import dataclass
from pathlib import PurePosixPath

from lxml import etree

ZIP_MAGIC = b"PK\x03\x04"
MAX_XML_BYTES = 5 * 1024 * 1024


class UnsafeInputError(Exception):
    """Entrada recusada por segurança ou formato (mensagem em português)."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _parser() -> etree.XMLParser:
    return etree.XMLParser(
        resolve_entities=False,
        no_network=True,
        huge_tree=False,
        load_dtd=False,
        dtd_validation=False,
        remove_comments=True,
        remove_pis=True,
    )


def parse_xml(data: bytes) -> etree._Element:
    if len(data) > MAX_XML_BYTES:
        raise UnsafeInputError("xml_too_large", "arquivo XML maior que o limite de 5 MB")
    head = data[:4096].lower()
    if b"<!doctype" in head or b"<!entity" in data.lower():
        raise UnsafeInputError("xml_forbidden", "XML com DOCTYPE/entidades não é aceito")
    try:
        root = etree.fromstring(data, parser=_parser())
    except etree.XMLSyntaxError as exc:
        raise UnsafeInputError("xml_invalid", f"XML malformado: {exc.msg}") from exc
    tree = root.getroottree()
    if getattr(tree.docinfo, "doctype", "") or tree.docinfo.internalDTD is not None:
        raise UnsafeInputError("xml_forbidden", "XML com DOCTYPE/entidades não é aceito")
    return root


@dataclass(frozen=True)
class ExtractedFile:
    name: str
    data: bytes


def _safe_member_name(name: str) -> str:
    normalized = name.replace("\\", "/")
    path = PurePosixPath(normalized)
    if (
        not normalized
        or normalized.startswith("/")
        or path.is_absolute()
        or ".." in path.parts
        or (len(normalized) > 1 and normalized[1] == ":")
    ):
        raise UnsafeInputError("zip_path_traversal", f"nome de arquivo inseguro no ZIP: {name!r}")
    return str(path)


def extract_zip(data: bytes, *, max_files: int, max_uncompressed_bytes: int) -> list[ExtractedFile]:
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise UnsafeInputError("zip_invalid", "arquivo ZIP inválido") from exc
    with archive:
        members = [m for m in archive.infolist() if not m.is_dir()]
        for m in members:
            _safe_member_name(m.filename)
        xml_members = [m for m in members if m.filename.lower().endswith(".xml")]
        if len(xml_members) > max_files:
            raise UnsafeInputError(
                "zip_too_many_files", f"o ZIP tem mais de {max_files} arquivos XML"
            )
        if sum(m.file_size for m in members) > max_uncompressed_bytes:
            raise UnsafeInputError("zip_too_large", "conteúdo descompactado acima do limite")
        files: list[ExtractedFile] = []
        total = 0
        for m in xml_members:
            # Lê com teto: o tamanho declarado no cabeçalho pode ser falso.
            with archive.open(m) as fh:
                content = fh.read(MAX_XML_BYTES + 1)
            if len(content) > MAX_XML_BYTES:
                raise UnsafeInputError("xml_too_large", f"{m.filename}: XML acima de 5 MB")
            total += len(content)
            if total > max_uncompressed_bytes:
                raise UnsafeInputError("zip_too_large", "conteúdo descompactado acima do limite")
            files.append(ExtractedFile(_safe_member_name(m.filename), content))
    if not files:
        raise UnsafeInputError("zip_empty", "o ZIP não contém arquivos XML")
    return files


def looks_like_xml(data: bytes) -> bool:
    return data.lstrip(b"\xef\xbb\xbf \t\r\n")[:1] == b"<"
