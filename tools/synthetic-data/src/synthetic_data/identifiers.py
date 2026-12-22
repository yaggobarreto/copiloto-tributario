"""CNPJ e chave de acesso de documentos fiscais eletrônicos, com dígitos verificadores.

- CNPJ: módulo 11. A validação aceita o CNPJ alfanumérico (valor do caractere = ord(c) - 48);
  a geração produz apenas CNPJs numéricos.
- Chave de acesso (44 dígitos): cUF(2) AAMM(4) CNPJ(14) mod(2) serie(3) nNF(9) tpEmis(1)
  cNF(8) cDV(1), com cDV em módulo 11 (pesos 2..9 da direita para a esquerda).
"""

import random
import re

_CNPJ_W1 = (5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2)
_CNPJ_W2 = (6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2)
_CNPJ_RE = re.compile(r"^[0-9A-Z]{12}[0-9]{2}$")
_ACCESS_KEY_RE = re.compile(r"^[0-9]{44}$")


def _char_value(c: str) -> int:
    return ord(c) - 48


def _cnpj_digit(body: str, weights: tuple[int, ...]) -> str:
    remainder = sum(_char_value(c) * w for c, w in zip(body, weights, strict=True)) % 11
    return "0" if remainder < 2 else str(11 - remainder)


def cnpj_check_digits(base12: str) -> str:
    """Calcula os dois dígitos verificadores para os 12 primeiros caracteres do CNPJ."""
    first = _cnpj_digit(base12, _CNPJ_W1)
    second = _cnpj_digit(base12 + first, _CNPJ_W2)
    return first + second


def is_valid_cnpj(cnpj: str) -> bool:
    if not _CNPJ_RE.match(cnpj) or len(set(cnpj)) == 1:
        return False
    return cnpj_check_digits(cnpj[:12]) == cnpj[12:]


def generate_cnpj(rng: random.Random, branch: int = 1) -> str:
    """Gera um CNPJ numérico aleatório válido (matriz = filial 0001)."""
    while True:
        root = f"{rng.randrange(10**8):08d}"
        if len(set(root)) > 1:
            break
    base = f"{root}{branch:04d}"
    return base + cnpj_check_digits(base)


def access_key_check_digit(key43: str) -> str:
    total = 0
    weight = 2
    for c in reversed(key43):
        total += int(c) * weight
        weight = 2 if weight == 9 else weight + 1
    dv = 11 - (total % 11)
    return "0" if dv >= 10 else str(dv)


def build_access_key(
    *,
    uf_code: str,
    year: int,
    month: int,
    cnpj: str,
    model: str,
    series: int,
    number: int,
    numeric_code: int,
    emission_type: int = 1,
) -> str:
    key43 = (
        f"{uf_code:0>2}{year % 100:02d}{month:02d}{cnpj}{model:0>2}"
        f"{series:03d}{number:09d}{emission_type:d}{numeric_code:08d}"
    )
    if len(key43) != 43 or not key43.isdigit():
        raise ValueError("componentes inválidos para a chave de acesso")
    return key43 + access_key_check_digit(key43)


def is_valid_access_key(key: str) -> bool:
    if not _ACCESS_KEY_RE.match(key):
        return False
    return access_key_check_digit(key[:43]) == key[43]
