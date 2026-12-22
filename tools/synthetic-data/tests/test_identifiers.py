import random

import pytest
from hypothesis import given
from hypothesis import strategies as st

from synthetic_data.identifiers import (
    access_key_check_digit,
    build_access_key,
    cnpj_check_digits,
    generate_cnpj,
    is_valid_access_key,
    is_valid_cnpj,
)


@pytest.mark.parametrize(
    "cnpj",
    [
        "11222333000181",  # exemplo clássico de documentação
        "12ABC34501DE35",  # exemplo de CNPJ alfanumérico divulgado pela Receita
    ],
)
def test_known_valid_cnpjs(cnpj: str) -> None:
    assert is_valid_cnpj(cnpj)


@pytest.mark.parametrize(
    "cnpj", ["11222333000182", "00000000000000", "1122233300018", "abc", "11.222.333/0001-81"]
)
def test_invalid_cnpjs(cnpj: str) -> None:
    assert not is_valid_cnpj(cnpj)


@given(st.integers(min_value=0, max_value=2**32))
def test_generated_cnpj_is_valid(seed: int) -> None:
    cnpj = generate_cnpj(random.Random(seed))
    assert len(cnpj) == 14
    assert cnpj.isdigit()
    assert is_valid_cnpj(cnpj)
    assert cnpj[8:12] == "0001"


def test_cnpj_check_digits_known() -> None:
    assert cnpj_check_digits("112223330001") == "81"


def test_access_key_known_check_digit() -> None:
    # Chave fictícia; DV calculado manualmente pelo módulo 11.
    key43 = "3527011122233300018155001000000001100000001"
    assert len(key43) == 43
    dv = access_key_check_digit(key43)
    assert is_valid_access_key(key43 + dv)
    wrong = str((int(dv) + 1) % 10)
    assert not is_valid_access_key(key43 + wrong)


@given(
    st.integers(min_value=0, max_value=2**32),
    st.integers(min_value=1, max_value=999_999_999),
    st.integers(min_value=0, max_value=99_999_999),
    st.sampled_from(["55", "65", "99"]),
)
def test_built_access_key_is_valid(seed: int, number: int, code: int, model: str) -> None:
    key = build_access_key(
        uf_code="35",
        year=2027,
        month=3,
        cnpj=generate_cnpj(random.Random(seed)),
        model=model,
        series=1,
        number=number,
        numeric_code=code,
    )
    assert len(key) == 44
    assert is_valid_access_key(key)
    assert key[2:6] == "2703"
    assert key[20:22] == model


def test_build_access_key_rejects_bad_parts() -> None:
    with pytest.raises(ValueError, match="inválidos"):
        build_access_key(
            uf_code="35",
            year=2027,
            month=3,
            cnpj="12ABC34501DE35",
            model="55",
            series=1,
            number=1,
            numeric_code=1,
        )


@pytest.mark.parametrize("key", ["123", "A" * 44, "1" * 45])
def test_invalid_access_key_format(key: str) -> None:
    assert not is_valid_access_key(key)
