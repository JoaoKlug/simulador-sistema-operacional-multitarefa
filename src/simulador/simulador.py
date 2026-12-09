from typing import List, Optional
from core.sistema_operacional import SistemaOperacional
from core.kernel.tcb import TCB, ParametrosTarefa
from simulador.gerenciador_historico import GerenciadorHistorico
from simulador.leitor_configuracao import LeitorConfiguracao


class Simulador:
    """
    Motor Central de Simulação.
    Orquestra a inicialização do Sistema Operacional, o avanço/retrocesso temporal (Time-Travel)
    com limite máximo de ticks para proteção de memória da pilha_passado e edições em tempo real.
    """
    ALGORITMO_PADRAO: str = "rm"
    QUANTUM_PADRAO: int = 0
    QTDE_CPUS_PADRAO: int = 1
    LIMITE_MAXIMO_TICKS: int = 1000

    def __init__(self) -> None:
        self.so_atual: Optional[SistemaOperacional] = None
        self.historico: GerenciadorHistorico = GerenciadorHistorico()
        self.ultimos_avisos: List[str] = []

    def carregar_arquivo(self, caminho_arquivo: str) -> List[str]:
        """Carrega o Sistema Operacional de um .txt e retorna avisos de tarefas bloqueadas."""
        config = LeitorConfiguracao.ler_arquivo(caminho_arquivo)
        self.so_atual = SistemaOperacional(
            qtde_cpus=config.qtde_cpus,
            algoritmo=config.algoritmo,
            quantum=config.quantum,
            tarefas=config.tcbs,
        )
        self.historico.limpar()
        self.ultimos_avisos = list(config.avisos)
        return self.ultimos_avisos

    def inicializar_sistema_customizado(
        self,
        algoritmo: str = ALGORITMO_PADRAO,
        quantum: int = QUANTUM_PADRAO,
        qtde_cpus: int = QTDE_CPUS_PADRAO,
        tarefas: Optional[List[TCB]] = None,
    ) -> None:
        if self.so_atual is None:
            lista_tcbs = tarefas if tarefas is not None else [
                TCB(
                    id_tarefa="1",
                    cor_hex="33A1FF",
                    instante_ingresso=0,
                    duracao=0,
                    periodo=0,
                    prazo_relativo=0,
                )
            ]
            self.so_atual = SistemaOperacional(
                qtde_cpus=qtde_cpus,
                algoritmo=algoritmo,
                quantum=quantum,
                tarefas=lista_tcbs,
            )
            self.historico.limpar()
        else:
            self.historico.salvar_passado(self.so_atual)
            try:
                self.so_atual.modificar_parametros_sistema(algoritmo, quantum, qtde_cpus)
            except Exception:
                self.so_atual = self.historico.pilha_passado.pop()
                raise

    def adicionar_tarefa_em_execucao(self, params: ParametrosTarefa) -> None:
        if self.so_atual is None:
            self.inicializar_sistema_customizado(tarefas=[])

        assert self.so_atual is not None
        self.historico.salvar_passado(self.so_atual)
        try:
            self.so_atual.adicionar_tarefa(params)
        except Exception:
            self.so_atual = self.historico.pilha_passado.pop()
            raise

    def modificar_tarefa_em_execucao(self, params: ParametrosTarefa) -> None:
        if not self.so_atual:
            raise ValueError("Nenhuma simulação ativa no momento.")

        self.historico.salvar_passado(self.so_atual)
        try:
            self.so_atual.modificar_tarefa(params)
        except Exception:
            self.so_atual = self.historico.pilha_passado.pop()
            raise

    def remover_tarefa_em_execucao(self, id_tarefa: str) -> None:
        if not self.so_atual:
            raise ValueError("Nenhuma simulação ativa no momento.")

        self.historico.salvar_passado(self.so_atual)
        try:
            self.so_atual.remover_tarefa(id_tarefa)
        except Exception:
            self.so_atual = self.historico.pilha_passado.pop()
            raise

    def atingiu_limite_ticks(self) -> bool:
        """Indica se o relógio atingiu o teto máximo de ticks permitido para proteção de memória."""
        return self.so_atual is not None and self.so_atual.tick_atual >= self.LIMITE_MAXIMO_TICKS

    def avancar_tick(self) -> bool:
        """Avança 1 tick caso a simulação não tenha finalizado nem atingido o limite de ticks."""
        if not self.so_atual or self.so_atual.finalizado() or self.atingiu_limite_ticks():
            return False

        self.historico.salvar_passado(self.so_atual)
        self.so_atual.hardware.gerar_interrupcao_tick()
        return True

    def retroceder_tick(self) -> bool:
        """Retrocede a simulação em 1 passo no histórico, descartando o estado/edição atual."""
        if not self.so_atual or not self.historico.pode_retroceder():
            return False

        self.so_atual = self.historico.retroceder(self.so_atual)
        return True

    def executar_completo(self, max_ticks: int = LIMITE_MAXIMO_TICKS) -> bool:
        """Executa a simulação até concluir todas as tarefas válidas ou atingir o limite de ticks."""
        if not self.so_atual:
            return True

        if not any(t.duracao > 0 and not t.eh_servidor for t in self.so_atual.tarefas):
            return True

        limite_efetivo = min(max_ticks, self.LIMITE_MAXIMO_TICKS)
        while not self.so_atual.finalizado():
            if self.so_atual.tick_atual >= limite_efetivo:
                return False
            self.historico.salvar_passado(self.so_atual)
            self.so_atual.hardware.gerar_interrupcao_tick()
        return True

    def obter_todos_estados(self) -> List[SistemaOperacional]:
        """Retorna a linha do tempo de snapshots do Sistema Operacional até o instante atual."""
        if not self.so_atual:
            return []
        return list(self.historico.pilha_passado) + [self.so_atual]
