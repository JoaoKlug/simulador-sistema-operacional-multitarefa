import zlib
from typing import Dict, List, Tuple
from core.kernel.tcb import TCB, rotulo_curto_tarefa
from core.logger import log_core


PRAZO_SEM_LIMITE: int = 10**9


class Escalonador:
    """
    Interface base para as políticas de escalonamento preemptivo do Kernel (Maziero, Cap. 6).
    Ordena tanto os candidatos à CPU (periódicas e servidores) quanto a fila global
    de tarefas aperiódicas/esporádicas prontas, aplicando os 5 critérios de desempate (Req. 4.3).
    """

    def eleger(
        self,
        fila_prontos: List[TCB],
        tick_atual: int,
        tarefas_nas_cpus: List[str],
        registrar_log: bool = True,
    ) -> List[TCB]:
        """Ordena e retorna a lista de tarefas aptas conforme a política ativa e regras de desempate."""
        for t in fila_prontos:
            t.sorteada_no_tick = False

        contagem_empates: Dict[Tuple[Tuple[int, int], int, int, int, int], int] = {}
        for t in fila_prontos:
            chave4 = self._chave_quatro_criterios(t, tarefas_nas_cpus)
            contagem_empates[chave4] = contagem_empates.get(chave4, 0) + 1

        for t in fila_prontos:
            if contagem_empates[self._chave_quatro_criterios(t, tarefas_nas_cpus)] > 1:
                t.sorteada_no_tick = True

        fila_ordenada = sorted(
            fila_prontos,
            key=lambda t: (
                self.chave_prioridade(t),
                self.regra_desempate(t, tick_atual, tarefas_nas_cpus),
            ),
        )
        if registrar_log:
            self._registrar_decisao_eleicao(fila_ordenada, tarefas_nas_cpus)
        return fila_ordenada

    def chave_prioridade(self, t: TCB) -> Tuple[int, int]:
        """
        Retorna a chave de prioridade principal (menor tupla = maior prioridade).
        O Background Server (BS) fica sempre no nível 1, abaixo de periódicas e servidores PS/DS/SS.
        """
        if t.tipo_servidor == "BS":
            return (1, self._prioridade_principal(t))
        return self._prioridade_carga(t)

    def _prioridade_carga(self, t: TCB) -> Tuple[int, int]:
        raise NotImplementedError

    def _prioridade_principal(self, t: TCB) -> int:
        raise NotImplementedError

    def _rotulo_metrica(self, t: TCB) -> str:
        raise NotImplementedError

    @staticmethod
    def _prazo_efetivo(t: TCB) -> int:
        """Retorna o deadline absoluto ou um sentinela alto para tarefas aperiódicas sem prazo."""
        return t.prazo_absoluto_atual if t.prazo_relativo > 0 else PRAZO_SEM_LIMITE

    def _registrar_decisao_eleicao(self, fila_ordenada: List[TCB], tarefas_nas_cpus: List[str]) -> None:
        origem = f"{self.__class__.__name__}.eleger"
        if not fila_ordenada:
            log_core(origem, "Fila de prontos vazia -> nenhuma tarefa apta a disputar a CPU.")
            return

        itens_ord = ", ".join(self._rotulo_metrica(t) for t in fila_ordenada)
        if len(fila_ordenada) == 1:
            log_core(origem, f"Única tarefa apta eleita: [{itens_ord}].")
            return

        desempates: List[str] = []
        for i in range(len(fila_ordenada) - 1):
            motivo = self._descrever_desempate(fila_ordenada[i], fila_ordenada[i + 1], tarefas_nas_cpus)
            if motivo:
                desempates.append(motivo)

        complemento = f" | {' ; '.join(desempates)}" if desempates else ""
        log_core(origem, f"Fila de prioridade ordenada: [{itens_ord}]{complemento}.")

    def _descrever_desempate(self, t1: TCB, t2: TCB, tarefas_nas_cpus: List[str]) -> str:
        if self.chave_prioridade(t1) != self.chave_prioridade(t2):
            return ""
        r1, r2 = rotulo_curto_tarefa(t1.id_tarefa), rotulo_curto_tarefa(t2.id_tarefa)
        par = f"({r1} vs {r2})"
        if (t1.id_tarefa in tarefas_nas_cpus) != (t2.id_tarefa in tarefas_nas_cpus):
            return f"Desempate 1º {par}: {r1} já estava executando na CPU"
        if self._prazo_efetivo(t1) != self._prazo_efetivo(t2):
            return f"Desempate 2º {par}: menor DeadLine Abs. ({self._prazo_efetivo(t1)} < {self._prazo_efetivo(t2)})"
        if t1.instante_ingresso != t2.instante_ingresso:
            return f"Desempate 3º {par}: menor Ingresso ({t1.instante_ingresso} < {t2.instante_ingresso})"
        if t1.duracao != t2.duracao:
            return f"Desempate 4º {par}: menor Duração ({t1.duracao} < {t2.duracao})"
        return f"Desempate 5º {par}: Sorteio determinístico venceu para {r1}"

    def _chave_quatro_criterios(
        self, t: TCB, tarefas_nas_cpus: List[str]
    ) -> Tuple[Tuple[int, int], int, int, int, int]:
        executava = 0 if t.id_tarefa in tarefas_nas_cpus else 1
        return (
            self.chave_prioridade(t),
            executava,
            self._prazo_efetivo(t),
            t.instante_ingresso,
            t.duracao,
        )

    def regra_desempate(
        self, t: TCB, tick_atual: int, tarefas_nas_cpus: List[str]
    ) -> Tuple[int, int, int, int, int]:
        """Critérios obrigatórios de desempate em ordem estrita (Requisito 4.3)."""
        executava = 0 if t.id_tarefa in tarefas_nas_cpus else 1
        semente_id = zlib.crc32(t.id_tarefa.encode("utf-8"))
        sorteio = ((semente_id * 1103515245 + (tick_atual + 1) * 12345 + 6789) & 0x7FFFFFFF)
        return (executava, self._prazo_efetivo(t), t.instante_ingresso, t.duracao, sorteio)


class EscalonadorRM(Escalonador):
    """Política Rate Monotonic (RM): menor período = maior prioridade."""

    def _prioridade_principal(self, t: TCB) -> int:
        return abs(t.periodo)

    def _prioridade_carga(self, t: TCB) -> Tuple[int, int]:
        if t.eh_aperiodica:
            return (1, 0)
        return (0, abs(t.periodo))

    def _rotulo_metrica(self, t: TCB) -> str:
        return f"{rotulo_curto_tarefa(t.id_tarefa)}(P={t.periodo})"


class EscalonadorEDF(Escalonador):
    """Política Earliest Deadline First (EDF): menor prazo absoluto atual = maior prioridade."""

    def _prioridade_principal(self, t: TCB) -> int:
        return self._prazo_efetivo(t)

    def _prioridade_carga(self, t: TCB) -> Tuple[int, int]:
        tier = 0 if t.prazo_relativo > 0 else 1
        return (tier, self._prazo_efetivo(t))

    def _rotulo_metrica(self, t: TCB) -> str:
        return f"{rotulo_curto_tarefa(t.id_tarefa)}(DL_Abs={t.prazo_absoluto_atual})"


def criar_escalonador(algoritmo: str) -> Escalonador:
    """Fábrica desacoplada para instanciação de políticas de escalonamento (Requisito 4.2)."""
    algo_norm = algoritmo.strip().lower()
    if algo_norm == "rm":
        return EscalonadorRM()
    if algo_norm == "edf":
        return EscalonadorEDF()
    raise ValueError(f"Algoritmo de escalonamento '{algoritmo}' não suportado. Utilize 'RM' ou 'EDF'.")
