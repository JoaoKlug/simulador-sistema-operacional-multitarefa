# Mecanismo de troca de contexto (salvar/restaurar) e alocação de tarefas nas CPUs físicas.
from typing import Dict, List, Optional
from core.hardware import CPU
from core.kernel.gerenciador_tarefas import GerenciadorTarefas
from core.kernel.tcb import TCB, rotulo_curto_tarefa
from core.logger import log_core
from core.processos.estado_tarefa import EstadoTarefa


class Despachante:
    def salvar_contexto(self, tcb: TCB, cpu: Optional[CPU] = None) -> None:
        id_cpu_ant = cpu.id_cpu if cpu is not None else tcb.id_cpu_alocada
        if cpu is not None and cpu.tcb_atual is not None and cpu.tcb_atual.id_tarefa == tcb.id_tarefa:
            cpu.liberar()
        tcb.estado = EstadoTarefa.PRONTA
        tcb.id_cpu_alocada = None
        info_cpu = f" da C{id_cpu_ant}" if id_cpu_ant is not None else ""
        log_core(
            "Despachante.salvar_contexto",
            f"Preempção: {rotulo_curto_tarefa(tcb.id_tarefa)} retirada{info_cpu} (EXECUTANDO -> PRONTA).",
        )

    def restaurar_contexto(self, tcb: TCB, cpu: CPU) -> None:
        tcb.estado = EstadoTarefa.EXECUTANDO
        tcb.id_cpu_alocada = cpu.id_cpu
        cpu.alocar_tarefa(tcb)
        log_core(
            "Despachante.restaurar_contexto",
            f"Contexto de {rotulo_curto_tarefa(tcb.id_tarefa)} restaurado na C{cpu.id_cpu} (PRONTA -> EXECUTANDO).",
        )

    def despachar(
        self,
        cpus: List[CPU],
        fila_ordenada: List[TCB],
        tick_evento: int,
        gerenciador_tarefas: GerenciadorTarefas,
    ) -> None:
        mapa_anterior: Dict[int, TCB] = {c.id_cpu: c.tcb_atual for c in cpus if c.tcb_atual is not None}
        ids_antes = {t.id_tarefa for t in mapa_anterior.values()}

        eleitas_pendentes = list(fila_ordenada[: len(cpus)])
        nao_eleitas = fila_ordenada[len(cpus) :]

        for tcb_espera in nao_eleitas:
            if tcb_espera.estado == EstadoTarefa.EXECUTANDO or tcb_espera.id_cpu_alocada is not None:
                cpu_antiga = next((c for c in cpus if c.id_cpu == tcb_espera.id_cpu_alocada), None)
                self.salvar_contexto(tcb_espera, cpu_antiga)
            else:
                tcb_espera.estado = EstadoTarefa.PRONTA
                tcb_espera.id_cpu_alocada = None

        acoes: Dict[int, str] = {}
        cpus_livres: List[CPU] = []
        for cpu in cpus:
            mantida = next((t for t in eleitas_pendentes if t.id_cpu_alocada == cpu.id_cpu), None)
            if mantida is not None:
                eleitas_pendentes.remove(mantida)
                mantida.estado = EstadoTarefa.EXECUTANDO
                cpu.alocar_tarefa(mantida)
                acoes[cpu.id_cpu] = f"C{cpu.id_cpu} manteve {rotulo_curto_tarefa(mantida.id_tarefa)}"
            else:
                cpu.liberar()
                cpus_livres.append(cpu)

        for cpu in cpus_livres:
            tcb_eleito = eleitas_pendentes.pop(0) if eleitas_pendentes else None
            if tcb_eleito is None:
                cpu.tcb_atual = None
                cpu.desligada_no_tick = True
                acoes[cpu.id_cpu] = f"C{cpu.id_cpu}: sem tarefa apta (desligada)"
                continue

            if tcb_eleito.sorteada_no_tick and tcb_eleito.id_tarefa not in ids_antes:
                gerenciador_tarefas.registrar_evento(tcb_eleito.id_tarefa, tick_evento, "SORTEIO")

            self.restaurar_contexto(tcb_eleito, cpu)
            antigo = mapa_anterior.get(cpu.id_cpu)
            if antigo is not None and antigo.id_tarefa != tcb_eleito.id_tarefa:
                acoes[cpu.id_cpu] = (
                    f"C{cpu.id_cpu}: trocou {rotulo_curto_tarefa(antigo.id_tarefa)} por {rotulo_curto_tarefa(tcb_eleito.id_tarefa)}"
                )
            else:
                acoes[cpu.id_cpu] = f"C{cpu.id_cpu}: alocou {rotulo_curto_tarefa(tcb_eleito.id_tarefa)}"

        partes = [acoes[c.id_cpu] for c in cpus if c.id_cpu in acoes]
        if nao_eleitas:
            espera = ", ".join(rotulo_curto_tarefa(t.id_tarefa) for t in nao_eleitas)
            partes.append(f"Fila PRONTA: [{espera}]")
        log_core("Despachante.despachar", " | ".join(partes))
