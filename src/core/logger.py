import os
import sys


def obter_caminho_log() -> str:
    if getattr(sys, "frozen", False):
        base_dir = os.path.dirname(sys.executable)
    else:
        base_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
    return os.path.join(base_dir, "log_so.txt")


def _escrever(conteudo: str, modo: str = "a") -> None:
    with open(obter_caminho_log(), modo, encoding="utf-8") as f:
        f.write(conteudo)


def limpar_log() -> None:
    _escrever("", modo="w")


def log_secao(titulo: str) -> None:
    _escrever(f"\n{'=' * 85}\n{titulo}\n{'=' * 85}\n")


def log_core(origem: str, mensagem: str) -> None:
    _escrever(f"[{origem}] {mensagem}\n")
