"""Linha de comando do gerador (SPEC §10.2).

python -m synthetic_data generate --profile padaria --months 6 --seed 42 --out ./data/padaria
python -m synthetic_data generate-portfolio --companies 25 --seed 7 --out ./data/demo
"""

import argparse
import time
from decimal import Decimal, InvalidOperation
from pathlib import Path

from synthetic_data.config import available_profiles
from synthetic_data.generator import YearMonth, generate_company, generate_portfolio
from synthetic_data.output import write_outputs, write_portfolio

DEFAULT_START = "2027-01"


def _year_month(value: str) -> YearMonth:
    try:
        return YearMonth.parse(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"use AAAA-MM: {value}") from exc


def _rate(value: str) -> Decimal:
    try:
        rate = Decimal(value)
    except InvalidOperation as exc:
        raise argparse.ArgumentTypeError(f"taxa inválida: {value}") from exc
    if not Decimal(0) <= rate <= Decimal(1):
        raise argparse.ArgumentTypeError("a taxa de erros deve estar entre 0 e 1")
    return rate


def _positive(value: str) -> int:
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("deve ser >= 1")
    return number


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="synthetic_data", description="Gera empresas e notas fiscais SINTÉTICAS."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    def common(p: argparse.ArgumentParser) -> None:
        p.add_argument("--months", type=_positive, default=6, help="meses de notas (padrão: 6)")
        p.add_argument(
            "--start",
            type=_year_month,
            default=YearMonth.parse(DEFAULT_START),
            help=f"primeiro mês AAAA-MM (padrão: {DEFAULT_START})",
        )
        p.add_argument(
            "--seed", type=int, required=True, help="semente (mesma semente = mesmos dados)"
        )
        p.add_argument(
            "--out", type=Path, required=True, help="pasta de saída (vazia ou inexistente)"
        )
        p.add_argument(
            "--error-rate",
            type=_rate,
            default=None,
            help="fração de notas com erro intencional (padrão: a do perfil)",
        )

    gen = sub.add_parser("generate", help="uma empresa de um perfil")
    gen.add_argument("--profile", required=True, choices=available_profiles())
    common(gen)

    port = sub.add_parser("generate-portfolio", help="carteira de um escritório")
    port.add_argument("--companies", type=_positive, default=25)
    port.add_argument(
        "--profiles",
        nargs="+",
        choices=available_profiles(),
        default=available_profiles(),
        help="perfis usados no rodízio",
    )
    common(port)

    sub.add_parser("list-profiles", help="lista os perfis disponíveis")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.command == "list-profiles":
        print("\n".join(available_profiles()))
        return 0

    out: Path = args.out
    if out.exists() and any(out.iterdir()):
        parser.error(f"a pasta de saída não está vazia: {out}")

    started = time.perf_counter()
    params: dict[str, object] = {
        "seed": args.seed,
        "start": str(args.start),
        "months": args.months,
        "error_rate": None if args.error_rate is None else str(args.error_rate),
    }
    if args.command == "generate":
        params["profile"] = args.profile
        dataset = generate_company(
            args.profile,
            seed=args.seed,
            start=args.start,
            months=args.months,
            error_rate=args.error_rate,
        )
        manifest = write_outputs(out, [dataset], params=params)
    else:
        params["companies"] = args.companies
        params["profiles"] = list(args.profiles)
        portfolio = generate_portfolio(
            args.companies,
            seed=args.seed,
            start=args.start,
            months=args.months,
            profiles=args.profiles,
            error_rate=args.error_rate,
        )
        manifest = write_portfolio(out, portfolio, params)

    documents = manifest["documents"]
    if not isinstance(documents, list):  # pragma: no cover - contrato interno
        raise TypeError("manifest inválido")
    elapsed = time.perf_counter() - started
    print(f"{len(documents)} documentos gerados em {out} ({elapsed:.1f}s)")
    print(f"erros intencionais: {manifest['errors_summary']}")
    return 0
