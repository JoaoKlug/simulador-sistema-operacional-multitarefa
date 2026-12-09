import zlib
from collections import Counter
from typing import List, Tuple
from core.kernel.tcb import TCB, rotulo_curto_tarefa
from core.logger import log_core

PRAZO_SEM_LIMITE: int = 10**9


def validar_algoritmo(algoritmo: str) -> str:
    algo = algoritmo.strip().lower()
    if algo not in ("rm", "edf"):
        raise ValueError(f"Algoritmo de escalonamento '{algoritmo}' não suportado. Utilize 'RM' ou 'EDF'.")
    return algo


class Escalonador:
    def __init__(self, algoritmo: str) -> None:
        self.algoritmo: str = validar_algoritmo(algoritmo)

    @staticmethod
    def _prazo_efetivo(t: TCB) -> int:
        return t.prazo_absoluto_atual if t.prazo_relativo > 0 else PRAZO_SEM_LIMITE

    def chave_prioridade(self, t: TCB) -> Tuple[int, int]:
        prazo = self._prazo_efetivo(t)
        if self.algoritmo == "rm":
            if t.tipo_servidor == "BS":
                return (1, abs(t.periodo))
            return (1, 0) if t.eh_aperiodica else (0, abs(t.periodo))
        if t.tipo_servidor == "BS":
            return (1, prazo)
        return (0 if t.prazo_relativo > 0 else 1, prazo)

    def _chave_quatro_criterios(self, t: TCB, tarefas_nas_cpus: List[str]) -> Tuple[Tuple[int, int], int, int, int, int]:
        executava = 0 if t.id_tarefa in tarefas_nas_cpus else 1
        return (
            self.chave_prioridade(t),
            executava,
            self._prazo_efetivo(t),
            t.instante_ingresso,
            t.duracao,
        )

    @staticmethod
    def _sorteio_deterministico(id_tarefa: str, tick_atual: int) -> int:
        semente = zlib.crc32(id_tarefa.encode("utf-8"))
        return (semente * 1103515245 + (tick_atual + 1) * 12345 + 6789) & 0x7FFFFFFF

    def eleger(
        self,
        fila_prontos: List[TCB],
        tick_atual: int,
        tarefas_nas_cpus: List[str],
        registrar_log: bool = True,
    ) -> List[TCB]:
        chaves = {t.id_tarefa: self._chave_quatro_criterios(t, tarefas_nas_cpus) for t in fila_prontos}
        contagem = Counter(chaves.values())
        for t in fila_prontos:
            t.sorteada_no_tick = contagem[chaves[t.id_tarefa]] > 1

        fila_ordenada = sorted(
            fila_prontos,
            key=lambda t: (chaves[t.id_tarefa], self._sorteio_deterministico(t.id_tarefa, tick_atual)),
        )
        if registrar_log:
            self._registrar_log_eleicao(fila_ordenada, tarefas_nas_cpus)
        return fila_ordenada

    def _rotulo_metrica(self, t: TCB) -> str:
        rotulo = rotulo_curto_tarefa(t.id_tarefa)
        if self.algoritmo == "rm":
            return f"{rotulo}(P={t.periodo})"
        return f"{rotulo}(DL_Abs={t.prazo_absoluto_atual})"

    def _registrar_log_eleicao(self, fila_ordenada: List[TCB], tarefas_nas_cpus: List[str]) -> None:
        origem = f"Escalonador({self.algoritmo.upper()}).eleger"
        if not fila_ordenada:
            log_core(origem, "Fila de prontos vazia.")
            return

        itens = ", ".join(self._rotulo_metrica(t) for t in fila_ordenada)
        desempates = [
            motivo
            for t1, t2 in zip(fila_ordenada, fila_ordenada[1:])
            if (motivo := self._descrever_desempate(t1, t2, tarefas_nas_cpus))
        ]
        extra = f" | {' ; '.join(desempates)}" if desempates else ""
        log_core(origem, f"Ordem de prioridade: [{itens}]{extra}.")

    def _descrever_desempate(self, t1: TCB, t2: TCB, tarefas_nas_cpus: List[str]) -> str:
        if self.chave_prioridade(t1) != self.chave_prioridade(t2):
            return ""
        r1, r2 = rotulo_curto_tarefa(t1.id_tarefa), rotulo_curto_tarefa(t2.id_tarefa)
        par = f"({r1} vs {r2})"
        if (t1.id_tarefa in tarefas_nas_cpus) != (t2.id_tarefa in tarefas_nas_cpus):
            return f"Desempate 1º {par}: {r1} já estava na CPU"
        if self._prazo_efetivo(t1) != self._prazo_efetivo(t2):
            return f"Desempate 2º {par}: menor DeadLine Abs."
        if t1.instante_ingresso != t2.instante_ingresso:
            return f"Desempate 3º {par}: menor Ingresso"
        if t1.duracao != t2.duracao:
            return f"Desempate 4º {par}: menor Duração"
        return f"Desempate 5º {par}: Sorteio venceu para {r1}"
