# Orquestrador do núcleo por interrupção de tick: gerência de tarefas, escalonador e despachante.
from typing import List
from core.hardware import Hardware
from core.kernel.despachante import Despachante
from core.kernel.escalonador import Escalonador
from core.kernel.gerenciador_tarefas import GerenciadorTarefas
from core.kernel.tcb import TCB, rotulo_curto_tarefa
from core.logger import log_core


class Kernel:
    def __init__(self, hardware: Hardware, algoritmo: str, tcbs: List[TCB]) -> None:
        self.hardware: Hardware = hardware
        self.gerenciador_tarefas: GerenciadorTarefas = GerenciadorTarefas(tcbs)
        self.despachante: Despachante = Despachante()
        self.escalonador: Escalonador = Escalonador(algoritmo)
        log_core("Kernel.__init__", f"Núcleo inicializado com política {self.algoritmo.upper()}.")

    @property
    def algoritmo(self) -> str:
        return self.escalonador.algoritmo

    def alterar_algoritmo(self, novo_algoritmo: str) -> None:
        self.escalonador = Escalonador(novo_algoritmo)
        log_core("Kernel.alterar_algoritmo", f"Política de escalonamento alterada para {self.algoritmo.upper()}.")

    def _escalonar_instante(
        self,
        tick_ref: int,
        apenas_executando: bool = False,
        preparar_ciclos: bool = True,
        preservar_ps: bool = False,
    ) -> None:
        ids_antes = [
            cpu.tcb_atual.id_tarefa
            for cpu in self.hardware.cpus
            if cpu.tcb_atual is not None and (not apenas_executando or cpu.tcb_atual.estado.name == "EXECUTANDO")
        ]
        if preparar_ciclos:
            self.gerenciador_tarefas.preparar_inicio_intervalo(tick_ref)
        fila_cpu = self.gerenciador_tarefas.montar_fila_cpu(
            self.escalonador, tick_ref, len(self.hardware.cpus), ids_antes, preservar_ps=preservar_ps
        )
        self.despachante.despachar(self.hardware.cpus, fila_cpu, tick_ref, self.gerenciador_tarefas)
        self.gerenciador_tarefas.sincronizar_clientes_e_ss(self.hardware.cpus, self.escalonador, tick_ref)

    def executar_tick(self) -> int:
        tick_inicio, tick_atual = self.hardware.avancar_relogio()
        self.gerenciador_tarefas.eventos_tick_atual = []

        nas_cpus = [
            rotulo_curto_tarefa(c.tcb_atual.id_tarefa)
            for c in self.hardware.cpus
            if c.tcb_atual is not None and c.tcb_atual.estado.name == "EXECUTANDO"
        ]
        resumo_cpus = ", ".join(nas_cpus) if nas_cpus else "nenhuma"
        log_core(
            "Kernel.executar_tick",
            f"Intervalo [{tick_inicio}, {tick_atual}) | Nas CPUs antes do tick: [{resumo_cpus}].",
        )

        self._escalonar_instante(tick_inicio, apenas_executando=True, preparar_ciclos=True, preservar_ps=False)
        self.gerenciador_tarefas.concluir_intervalo_tick(self.hardware.cpus, tick_atual)
        return tick_atual

    def reescalonar_estado_atual(self, tick_atual: int) -> None:
        if tick_atual <= 0:
            return
        log_core("Kernel.reescalonar_estado_atual", f"Reavaliando CPUs após edição manual em t={tick_atual}.")
        self._escalonar_instante(tick_atual, preparar_ciclos=False, preservar_ps=True)
