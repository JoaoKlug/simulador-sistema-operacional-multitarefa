# Abstração do hardware físico: processadores simétricos (CPU 1..N) e relógio global por ticks.
from __future__ import annotations
from dataclasses import dataclass
from typing import List, Optional, Tuple, TYPE_CHECKING
from core.logger import log_core, log_secao

if TYPE_CHECKING:
    from core.kernel.tcb import TCB


@dataclass
class CPU:
    id_cpu: int
    tcb_atual: Optional[TCB] = None
    tempo_desligado: int = 0
    desligada_no_tick: bool = False

    def alocar_tarefa(self, tcb: TCB) -> None:
        self.tcb_atual = tcb
        self.desligada_no_tick = False

    def liberar(self) -> None:
        self.tcb_atual = None

    def executar_ciclo(self) -> Optional[TCB]:
        if self.tcb_atual is not None:
            if not self.tcb_atual.eh_servidor:
                self.tcb_atual.tempo_ja_executado += 1
            log_core("CPU.executar_ciclo", f"C{self.id_cpu} executou 1 ciclo de {self.tcb_atual.id_tarefa}.")
            return self.tcb_atual

        self.tempo_desligado += 1
        self.desligada_no_tick = True
        log_core(
            "CPU.executar_ciclo",
            f"C{self.id_cpu} sem tarefa alocada -> CPU desligada (acumulado: {self.tempo_desligado} ticks).",
        )
        return None


class Hardware:
    def __init__(self, qtde_cpus: int, tick_inicial: int = 0) -> None:
        self.cpus: List[CPU] = [CPU(id_cpu=i + 1) for i in range(qtde_cpus)]
        self.tick_atual: int = tick_inicial

    def avancar_relogio(self) -> Tuple[int, int]:
        anterior = self.tick_atual
        self.tick_atual += 1
        log_secao(f"TICK {anterior} -> {self.tick_atual} (Intervalo [{anterior}, {self.tick_atual}))")
        return anterior, self.tick_atual
