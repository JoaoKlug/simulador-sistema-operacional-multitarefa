import io
import os
import sys
from typing import Optional

_stream_log: Optional[io.TextIOWrapper] = None
_caminho_aberto: Optional[str] = None


def obter_caminho_log() -> str:
    if getattr(sys, "frozen", False):
        base_dir = os.path.dirname(sys.executable)
    else:
        base_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
    return os.path.join(base_dir, "log_so.txt")


def _obter_stream(modo: str = "a") -> io.TextIOWrapper:
    """Mantém stream em buffer para evitar milhares de syscalls open/close em simulações longas."""
    global _stream_log, _caminho_aberto
    caminho = obter_caminho_log()
    if modo == "w" or _stream_log is None or _stream_log.closed or _caminho_aberto != caminho:
        if _stream_log is not None and not _stream_log.closed:
            _stream_log.close()
        _stream_log = open(caminho, modo, encoding="utf-8")
        _caminho_aberto = caminho
    return _stream_log


def limpar_log() -> None:
    f = _obter_stream(modo="w")
    f.flush()


def log_secao(titulo: str) -> None:
    f = _obter_stream()
    f.write(f"\n{'=' * 85}\n{titulo}\n{'=' * 85}\n")
    f.flush()


def log_core(origem: str, mensagem: str) -> None:
    f = _obter_stream()
    f.write(f"[{origem}] {mensagem}\n")
    f.flush()
