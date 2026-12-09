import copy
from collections import deque
from typing import Deque
from core.sistema_operacional import SistemaOperacional


class GerenciadorHistorico:
    """
    Gerenciador de Histórico de Simulação (Padrão Memento / Time-Travel).
    Armazena fotografias completas (copy.deepcopy) do Sistema Operacional em uma deque
    com capacidade máxima fixa para garantir uso seguro e limitado de memória.
    """
    LIMITE_SNAPSHOTS: int = 1050

    def __init__(self, limite_snapshots: int = LIMITE_SNAPSHOTS) -> None:
        self.pilha_passado: Deque[SistemaOperacional] = deque(maxlen=limite_snapshots)

    def salvar_passado(self, so: SistemaOperacional) -> None:
        """Salva uma cópia profunda do estado atual do SO na pilha limitada do passado."""
        self.pilha_passado.append(copy.deepcopy(so))

    def pode_retroceder(self) -> bool:
        """Indica se há estados passados gravados para retroceder."""
        return len(self.pilha_passado) > 0

    def retroceder(self, so_atual: SistemaOperacional) -> SistemaOperacional:
        """Descarta definitivamente o estado atual e recupera o último estado do passado."""
        if not self.pode_retroceder():
            return so_atual
        return self.pilha_passado.pop()

    def limpar(self) -> None:
        """Limpa todo o histórico de execução."""
        self.pilha_passado.clear()
