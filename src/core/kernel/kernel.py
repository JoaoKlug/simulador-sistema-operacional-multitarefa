from typing import List
from core.hardware.hardware import Hardware
from core.kernel.tcb import TCB, rotulo_curto_tarefa
from core.kernel.escalonador import Escalonador, criar_escalonador
from core.kernel.despachante import Despachante
from core.kernel.gerenciador_tarefas import GerenciadorTarefas
from core.logger import log_core


class Kernel:
    """
    Núcleo Monolítico do Sistema Operacional (Maziero, Cap. 3, Seção 3.1, Figura 3.1).
    Integra em espaço privilegiado o Gerenciador de Tarefas, o Escalonador (política)
    e o Despachante (mecanismo), respondendo às interrupções de relógio do Hardware.
    """
    def __init__(self, hardware: Hardware, algoritmo: str, tcbs: List[TCB]) -> None:
        self.hardware: Hardware = hardware
        self.algoritmo: str = algoritmo.strip().lower()
        self.gerenciador_tarefas: GerenciadorTarefas = GerenciadorTarefas(tcbs)
        self.despachante: Despachante = Despachante()
        self.escalonador: Escalonador = criar_escalonador(self.algoritmo)

        self.hardware.registrar_tratador_interrupcao(self.tratar_interrupcao_relogio)
        self.gerenciador_tarefas.limpar_eventos_tick()

        log_core(
            "Kernel.__init__",
            f"Núcleo inicializado com Escalonador={self.escalonador.__class__.__name__} "
            f"({self.algoritmo.upper()}) e Despachante ativo.",
        )

    def alterar_algoritmo(self, novo_algoritmo: str) -> None:
        """Altera dinamicamente a política de escalonamento do Kernel (Requisito 3.1)."""
        self.escalonador = criar_escalonador(novo_algoritmo)
        self.algoritmo = novo_algoritmo.strip().lower()
        log_core(
            "Kernel.alterar_algoritmo",
            f"Política de escalonamento alterada para {self.algoritmo.upper()} ({self.escalonador.__class__.__name__}).",
        )

    def tratar_interrupcao_relogio(self, tick_atual: int) -> None:
        """
        Rotina de Tratamento de Interrupção do Temporizador (Timer ISR):
        1. Admite tarefas, ativa eventos esporádicos e recarrega servidores em 'tick_inicio'.
        2. Ordena candidatos à CPU e pareia servidores com tarefas aperiódicas/esporádicas.
        3. Despacha as tarefas nas CPUs físicas e atualiza intervalos ativos de servidores SS.
        4. Executa 1 ciclo nas CPUs e contabiliza términos/deadlines em 'tick_atual'.
        """
        tick_inicio = max(0, tick_atual - 1)
        self.gerenciador_tarefas.limpar_eventos_tick()

        ids_nas_cpus_antes = [
            cpu.tcb_atual.id_tarefa
            for cpu in self.hardware.cpus
            if cpu.tcb_atual is not None and cpu.tcb_atual.estado.name == "EXECUTANDO"
        ]
        estado_cpus_str = (
            ", ".join(rotulo_curto_tarefa(tid) for tid in ids_nas_cpus_antes)
            if ids_nas_cpus_antes
            else "nenhuma tarefa em execução"
        )
        log_core(
            "Kernel.tratar_interrupcao_relogio",
            f"Iniciando tratamento da IRQ 0 para o intervalo [{tick_inicio}, {tick_atual}) "
            f"| Nas CPUs antes do tick: [{estado_cpus_str}].",
        )

        self.gerenciador_tarefas.preparar_inicio_intervalo(tick_inicio)

        fila_cpu = self.gerenciador_tarefas.montar_fila_cpu(
            escalonador=self.escalonador,
            tick_inicio=tick_inicio,
            qtde_cpus=len(self.hardware.cpus),
            ids_nas_cpus_antes=ids_nas_cpus_antes,
        )

        self.despachante.despachar(
            cpus=self.hardware.cpus,
            fila_ordenada=fila_cpu,
            tick_evento=tick_inicio,
            gerenciador_tarefas=self.gerenciador_tarefas,
        )
        self.gerenciador_tarefas.sincronizar_clientes_e_ss(
            cpus=self.hardware.cpus,
            escalonador=self.escalonador,
            tick_inicio=tick_inicio,
        )

        self.gerenciador_tarefas.concluir_intervalo_tick(self.hardware.cpus, tick_atual)

    def reescalonar_estado_atual(self, tick_atual: int) -> None:
        """Reavalia a alocação das CPUs após uma edição manual pelo usuário quando tick_atual > 0."""
        if tick_atual == 0:
            return

        log_core(
            "Kernel.reescalonar_estado_atual",
            f"Reavaliando fila de prontos e alocação de CPUs após edição manual em t={tick_atual}.",
        )
        ids_nas_cpus_antes = [
            cpu.tcb_atual.id_tarefa for cpu in self.hardware.cpus if cpu.tcb_atual is not None
        ]

        self.gerenciador_tarefas.preparar_inicio_intervalo(tick_atual)
        fila_cpu = self.gerenciador_tarefas.montar_fila_cpu(
            escalonador=self.escalonador,
            tick_inicio=tick_atual,
            qtde_cpus=len(self.hardware.cpus),
            ids_nas_cpus_antes=ids_nas_cpus_antes,
        )
        self.despachante.despachar(
            cpus=self.hardware.cpus,
            fila_ordenada=fila_cpu,
            tick_evento=tick_atual,
            gerenciador_tarefas=self.gerenciador_tarefas,
        )
        self.gerenciador_tarefas.sincronizar_clientes_e_ss(
            cpus=self.hardware.cpus,
            escalonador=self.escalonador,
            tick_inicio=tick_atual,
        )
