import re
from typing import List, Optional
from core.hardware.cpu import CPU
from core.hardware.hardware import Hardware
from core.kernel.escalonabilidade import avaliar_admissao_tarefa
from core.kernel.kernel import Kernel
from core.kernel.tcb import (
    TCB,
    EventoTarefaTick,
    ParametrosTarefa,
    identificar_tipo_servidor,
    interpretar_lista_eventos,
    normalizar_id_tarefa,
    rotulo_curto_tarefa,
)
from core.logger import limpar_log, log_core, log_secao
from core.processos.estado_tarefa import EstadoTarefa


class SistemaOperacional:
    """
    Fachada Principal do Sistema Operacional (Maziero, Cap. 2, Figura 2.1).
    Integra o Hardware físico e o Núcleo Monolítico (Kernel), oferecendo interface
    unificada e validada (incluindo teste de escalonabilidade — Requisito 3 da Etapa B).
    """
    PADRAO_COR_HEX = re.compile(r"^[0-9A-Fa-f]{6}$")

    def __init__(
        self,
        qtde_cpus: int,
        algoritmo: str,
        quantum: int,
        tarefas: List[TCB],
    ) -> None:
        if qtde_cpus < 1:
            raise ValueError("A quantidade de processadores (CPUs) deve ser no mínimo 1.")
        if quantum < 0:
            raise ValueError("O quantum não pode ser negativo.")

        limpar_log()
        log_secao("INICIALIZAÇÃO DO SISTEMA OPERACIONAL (TICK 0)")

        self.quantum_global: int = quantum
        self.hardware: Hardware = Hardware(qtde_cpus=qtde_cpus, tick_inicial=0)
        self.kernel: Kernel = Kernel(hardware=self.hardware, algoritmo=algoritmo, tcbs=tarefas)

        tarefas_resumo = [
            f"{rotulo_curto_tarefa(t.id_tarefa)}(Ing={t.instante_ingresso}, Dur={t.duracao}, P={t.periodo}, DL={t.prazo_relativo})"
            for t in tarefas
            if t.duracao > 0
        ]
        texto_tarefas = ", ".join(tarefas_resumo) if tarefas_resumo else "1 tarefa padrão (NOVA, parâmetros zerados)"
        log_core(
            "SistemaOperacional.__init__",
            f"Sistema inicializado | CPUs={qtde_cpus} | Política={algoritmo.upper()} | Quantum={quantum} | Tarefas=[{texto_tarefas}].",
        )

    def modificar_parametros_sistema(self, algoritmo: str, quantum: int, qtde_cpus: int) -> None:
        """Altera parâmetros globais do sistema validando a escalonabilidade do conjunto atual."""
        if qtde_cpus < 1:
            raise ValueError("Modificação inválida: a quantidade de CPUs deve ser no mínimo 1.")
        if quantum < 0:
            raise ValueError("Modificação inválida: o quantum não pode ser negativo.")

        self._validar_escalonabilidade_conjunto(self.tarefas, algoritmo, qtde_cpus)

        log_secao(f"CONFIGURAÇÃO DO SISTEMA (TICK {self.tick_atual})")
        self.kernel.gerenciador_tarefas.limpar_eventos_tick()
        self.kernel.alterar_algoritmo(algoritmo)
        self.quantum_global = quantum
        self._redimensionar_cpus(qtde_cpus)

        log_core(
            "SistemaOperacional.modificar_parametros_sistema",
            f"Parâmetros globais atualizados: Escalonador={algoritmo.upper()} | Quantum={quantum} | CPUs={qtde_cpus}.",
        )
        self.kernel.reescalonar_estado_atual(self.tick_atual)

    @staticmethod
    def _validar_escalonabilidade_conjunto(tarefas: List[TCB], algoritmo: str, qtde_cpus: int) -> None:
        """Verifica se todas as tarefas ativas permanecem escalonáveis após reconfiguração."""
        acumuladas: List[TCB] = []
        ordenadas = sorted(tarefas, key=lambda t: 0 if (t.eh_periodica or t.eh_servidor) else 1)
        for tcb in ordenadas:
            if tcb.duracao <= 0 or tcb.estado == EstadoTarefa.FINALIZADA:
                continue
            motivo = avaliar_admissao_tarefa(acumuladas, tcb, algoritmo, qtde_cpus)
            if motivo:
                raise ValueError(f"Configuração não escalonável: {motivo}")
            acumuladas.append(tcb)

    def _redimensionar_cpus(self, qtde_cpus: int) -> None:
        atual_cpus = len(self.hardware.cpus)
        if qtde_cpus > atual_cpus:
            for i in range(atual_cpus, qtde_cpus):
                self.hardware.cpus.append(CPU(id_cpu=i + 1))
        elif qtde_cpus < atual_cpus:
            for cpu_removida in self.hardware.cpus[qtde_cpus:]:
                if cpu_removida.tcb_atual is not None:
                    self.kernel.despachante.salvar_contexto(cpu_removida.tcb_atual, cpu_removida)
            self.hardware.cpus = self.hardware.cpus[:qtde_cpus]

    def adicionar_tarefa(self, params: ParametrosTarefa) -> None:
        """Adiciona uma nova tarefa ao sistema após validação semântica e teste de escalonabilidade."""
        id_norm = normalizar_id_tarefa(params.id_tarefa)
        if any(t.id_tarefa == id_norm for t in self.tarefas):
            raise ValueError(f"Modificação inválida: já existe uma tarefa com o ID '{id_norm}'.")

        cor_limpa = params.cor_hex.strip().lstrip("#").upper()
        eventos_esp = self._validar_atributos_tarefa(params, id_norm, cor_limpa)

        novo_tcb = TCB(
            id_tarefa=id_norm,
            cor_hex=cor_limpa,
            instante_ingresso=params.instante_ingresso,
            duracao=params.duracao,
            periodo=params.periodo,
            prazo_relativo=params.prazo_relativo,
            lista_eventos=params.lista_eventos.strip(),
            eventos_esporadicos=eventos_esp,
            tick_inicio_ciclo_atual=params.instante_ingresso,
        )

        motivo_bloqueio = avaliar_admissao_tarefa(
            self.tarefas, novo_tcb, self.nome_algoritmo, self.qtde_cpus
        )
        if motivo_bloqueio:
            raise ValueError(motivo_bloqueio)

        log_secao(f"ADIÇÃO DE TAREFA (TICK {self.tick_atual})")
        self.kernel.gerenciador_tarefas.limpar_eventos_tick()
        self.kernel.gerenciador_tarefas.tcbs.append(novo_tcb)
        log_core(
            "SistemaOperacional.adicionar_tarefa",
            f"Criado TCB de {rotulo_curto_tarefa(id_norm)} no estado NOVA "
            f"(Ingresso={params.instante_ingresso}, Duração={params.duracao}, "
            f"Período={params.periodo}, DL_Rel={params.prazo_relativo}).",
        )
        self.kernel.reescalonar_estado_atual(self.tick_atual)

    def remover_tarefa(self, id_tarefa: str) -> None:
        """Remove uma tarefa do sistema liberando eventual CPU alocada e reescalonando o Kernel."""
        id_norm = normalizar_id_tarefa(id_tarefa)
        tcb: Optional[TCB] = next((t for t in self.tarefas if t.id_tarefa == id_norm), None)
        if tcb is None:
            raise ValueError(f"Tarefa '{id_norm}' não encontrada no sistema.")

        Demais = [t for t in self.tarefas if t.id_tarefa != id_norm]
        self._validar_escalonabilidade_conjunto(Demais, self.nome_algoritmo, self.qtde_cpus)

        estado_anterior = tcb.estado
        cpu_anterior = tcb.id_cpu_alocada

        log_secao(f"REMOÇÃO DE TAREFA {rotulo_curto_tarefa(id_norm)} (TICK {self.tick_atual})")
        self.kernel.gerenciador_tarefas.limpar_eventos_tick()
        self._liberar_cpu_da_tarefa(tcb)
        self.kernel.gerenciador_tarefas.tcbs.remove(tcb)

        info_cpu = f" | CPU C{cpu_anterior} liberada" if cpu_anterior is not None else ""
        log_core(
            "SistemaOperacional.remover_tarefa",
            f"TCB de {rotulo_curto_tarefa(id_norm)} removido (estado anterior: {estado_anterior.value}{info_cpu}).",
        )
        self.kernel.reescalonar_estado_atual(self.tick_atual)

    def modificar_tarefa(self, params: ParametrosTarefa) -> None:
        """Modifica estado ou características de uma tarefa, validando semântica e escalonabilidade."""
        id_norm = normalizar_id_tarefa(params.id_tarefa)
        tcb: Optional[TCB] = next((t for t in self.tarefas if t.id_tarefa == id_norm), None)
        if tcb is None:
            raise ValueError(f"Tarefa '{id_norm}' não encontrada no sistema.")

        cor_limpa = params.cor_hex.strip().lstrip("#").upper()
        eventos_esp = self._validar_atributos_tarefa(params, id_norm, cor_limpa)

        novo_estado = self._interpretar_estado(params.novo_estado)
        self._validar_transicao_estado(tcb, params, novo_estado, len(eventos_esp))

        if novo_estado != EstadoTarefa.FINALIZADA:
            candidata = TCB(
                id_tarefa=id_norm,
                cor_hex=cor_limpa,
                instante_ingresso=params.instante_ingresso,
                duracao=params.duracao,
                periodo=params.periodo,
                prazo_relativo=params.prazo_relativo,
                lista_eventos=params.lista_eventos.strip(),
                eventos_esporadicos=eventos_esp,
            )
            demais = [t for t in self.tarefas if t.id_tarefa != id_norm]
            self._validar_escalonabilidade_conjunto(demais + [candidata], self.nome_algoritmo, self.qtde_cpus)

        estado_anterior = tcb.estado
        log_secao(f"EDIÇÃO MANUAL DE TAREFA {rotulo_curto_tarefa(id_norm)} (TICK {self.tick_atual})")
        self.kernel.gerenciador_tarefas.limpar_eventos_tick()
        novo_estado_efetivo = self._aplicar_parametros_no_tcb(tcb, params, cor_limpa, eventos_esp, novo_estado)

        log_core(
            "SistemaOperacional.modificar_tarefa",
            f"{rotulo_curto_tarefa(id_norm)} atualizada: Estado={estado_anterior.value}->{novo_estado_efetivo.value} | "
            f"Exec={tcb.tempo_ja_executado}/{tcb.duracao} | Período={tcb.periodo} | "
            f"DL_Rel={tcb.prazo_relativo}.",
        )
        self._realocar_cpu_apos_edicao(tcb, estado_anterior, novo_estado_efetivo)

    def _interpretar_estado(self, novo_estado_str: str) -> EstadoTarefa:
        estado_norm = novo_estado_str.strip().upper()
        if estado_norm.startswith("AGUARDANDO"):
            return EstadoTarefa.AGUARDANDO
        try:
            return EstadoTarefa[estado_norm]
        except KeyError:
            raise ValueError(f"Estado '{novo_estado_str}' inválido.")

    def _limite_execucoes_tcb(self, tcb: TCB, params: ParametrosTarefa, total_eventos_esp: int) -> int:
        if identificar_tipo_servidor(tcb.id_tarefa) is not None:
            return 10**9
        if params.periodo == 0:
            return 1
        if params.periodo < 0:
            return max(1, total_eventos_esp)
        return 10

    def _validar_transicao_estado(
        self,
        tcb: TCB,
        params: ParametrosTarefa,
        novo_estado: EstadoTarefa,
        total_eventos_esp: int,
    ) -> None:
        if novo_estado != EstadoTarefa.NOVA and self.tick_atual < params.instante_ingresso:
            raise ValueError(
                f"Modificação semanticamente inválida: a Tarefa {tcb.id_tarefa} não pode assumir o estado "
                f"'{novo_estado.value}' no Tick {self.tick_atual} antes de seu ingresso ({params.instante_ingresso})."
            )

        if novo_estado == EstadoTarefa.NOVA:
            if self.tick_atual > params.instante_ingresso or tcb.execucoes_completadas > 0:
                raise ValueError(
                    f"Modificação semanticamente inválida: a Tarefa {tcb.id_tarefa} não pode voltar ao estado 'NOVA'."
                )

        limite = self._limite_execucoes_tcb(tcb, params, total_eventos_esp)
        if novo_estado != EstadoTarefa.FINALIZADA and tcb.execucoes_completadas >= limite:
            raise ValueError(
                f"Modificação semanticamente inválida: a Tarefa {tcb.id_tarefa} já concluiu todas as suas execuções."
            )

        if novo_estado in (EstadoTarefa.PRONTA, EstadoTarefa.EXECUTANDO, EstadoTarefa.SUSPENSA):
            if not tcb.eh_servidor and params.tempo_ja_executado >= params.duracao:
                raise ValueError(
                    f"Modificação semanticamente inválida: a Execução Atual ({params.tempo_ja_executado}) "
                    f"deve ser menor que a Duração ({params.duracao})."
                )

    def _aplicar_parametros_no_tcb(
        self,
        tcb: TCB,
        params: ParametrosTarefa,
        cor_limpa: str,
        eventos_esp: tuple[int, ...],
        novo_estado: EstadoTarefa,
    ) -> EstadoTarefa:
        tcb.cor_hex = cor_limpa
        tcb.instante_ingresso = params.instante_ingresso
        tcb.duracao = params.duracao
        tcb.periodo = params.periodo
        tcb.prazo_relativo = params.prazo_relativo
        tcb.lista_eventos = params.lista_eventos.strip()
        tcb.eventos_esporadicos = eventos_esp
        if tcb.eh_servidor:
            tcb.capacidade_restante = max(0, params.duracao - params.tempo_ja_executado)

        if novo_estado == EstadoTarefa.NOVA:
            tcb.tempo_ja_executado = 0
            tcb.tick_inicio_ciclo_atual = params.instante_ingresso
            tcb.prazo_absoluto_atual = 0
            tcb.sofreu_atraso = False
            return EstadoTarefa.NOVA

        if novo_estado == EstadoTarefa.FINALIZADA:
            tcb.tempo_ja_executado = params.duracao
            if not tcb.eh_servidor:
                tcb.execucoes_completadas = self._limite_execucoes_tcb(tcb, params, len(eventos_esp))
            tcb.sofreu_atraso = False
            return EstadoTarefa.FINALIZADA

        if novo_estado == EstadoTarefa.AGUARDANDO:
            return self._configurar_estado_aguardando(tcb, params, len(eventos_esp))

        if tcb.estado in (EstadoTarefa.NOVA, EstadoTarefa.AGUARDANDO, EstadoTarefa.FINALIZADA):
            tcb.tick_inicio_ciclo_atual = self.tick_atual

        tcb.tempo_ja_executado = params.tempo_ja_executado
        tcb.prazo_absoluto_atual = (
            tcb.tick_inicio_ciclo_atual + params.prazo_relativo if params.prazo_relativo > 0 else 0
        )
        tcb.sofreu_atraso = (
            not tcb.eh_servidor
            and params.prazo_relativo > 0
            and self.tick_atual >= tcb.prazo_absoluto_atual
            and tcb.tempo_ja_executado < tcb.duracao
        )
        return novo_estado

    def _configurar_estado_aguardando(
        self, tcb: TCB, params: ParametrosTarefa, total_eventos_esp: int
    ) -> EstadoTarefa:
        limite = self._limite_execucoes_tcb(tcb, params, total_eventos_esp)
        if tcb.estado != EstadoTarefa.AGUARDANDO:
            tcb.execucoes_completadas = min(limite, tcb.execucoes_completadas + 1)
            tcb.tempo_ja_executado = params.duracao
            tcb.sofreu_atraso = False
            if tcb.eh_servidor:
                tcb.capacidade_restante = 0
            if not tcb.eh_servidor and tcb.execucoes_completadas >= limite:
                return EstadoTarefa.FINALIZADA
            if params.periodo > 0 and tcb.tick_inicio_ciclo_atual + params.periodo <= self.tick_atual:
                tcb.tick_inicio_ciclo_atual = self.tick_atual
        else:
            tcb.tempo_ja_executado = min(params.tempo_ja_executado, params.duracao)
            tcb.sofreu_atraso = False
        return EstadoTarefa.AGUARDANDO

    def _realocar_cpu_apos_edicao(
        self,
        tcb: TCB,
        estado_anterior: EstadoTarefa,
        novo_estado: EstadoTarefa,
    ) -> None:
        if novo_estado != EstadoTarefa.EXECUTANDO or not (tcb.eh_periodica or tcb.eh_servidor):
            self._liberar_cpu_da_tarefa(tcb)
            tcb.estado = novo_estado
            self.kernel.reescalonar_estado_atual(self.tick_atual)
            return

        if estado_anterior == EstadoTarefa.EXECUTANDO:
            tcb.estado = EstadoTarefa.EXECUTANDO
            self.kernel.reescalonar_estado_atual(self.tick_atual)
            return

        self._liberar_cpu_da_tarefa(tcb)
        cpu_alvo = next((c for c in self.hardware.cpus if c.tcb_atual is None), self.hardware.cpus[-1])
        if cpu_alvo.tcb_atual is not None and cpu_alvo.tcb_atual.id_tarefa != tcb.id_tarefa:
            self.kernel.despachante.salvar_contexto(cpu_alvo.tcb_atual, cpu_alvo)
        self.kernel.despachante.restaurar_contexto(tcb, cpu_alvo)

    def _liberar_cpu_da_tarefa(self, tcb: TCB) -> None:
        for cpu in self.hardware.cpus:
            if cpu.tcb_atual is not None and cpu.tcb_atual.id_tarefa == tcb.id_tarefa:
                cpu.liberar()
        tcb.id_cpu_alocada = None
        tcb.id_tarefa_servida = None

    def _validar_atributos_tarefa(
        self, params: ParametrosTarefa, id_norm: str, cor_limpa: str
    ) -> tuple[int, ...]:
        if not self.PADRAO_COR_HEX.match(cor_limpa):
            raise ValueError(
                f"Cor hexadecimal '{cor_limpa}' inválida. Informe 6 dígitos hexadecimais (ex: F0E0D0)."
            )
        if params.instante_ingresso < 0:
            raise ValueError("Modificação inválida: o instante de ingresso não pode ser negativo.")
        if params.duracao <= 0:
            raise ValueError("Modificação inválida: a duração da tarefa deve ser maior que zero.")

        tipo_srv = identificar_tipo_servidor(id_norm)
        if tipo_srv is not None and params.periodo <= 0:
            raise ValueError(
                f"Modificação inválida: o servidor '{id_norm}' ({tipo_srv}) deve ter período maior que zero."
            )

        if params.periodo != 0 and params.prazo_relativo <= 0:
            raise ValueError("Modificação inválida: o prazo (deadline) deve ser maior que zero.")
        if params.periodo == 0 and params.prazo_relativo < 0:
            raise ValueError("Modificação inválida: o prazo de uma tarefa aperiódica não pode ser negativo.")

        if params.tempo_ja_executado < 0 or params.tempo_ja_executado > params.duracao:
            raise ValueError(
                f"Modificação inválida: o tempo já executado ({params.tempo_ja_executado}) "
                f"deve estar entre 0 e a duração ({params.duracao})."
            )

        return interpretar_lista_eventos(params.lista_eventos, params.periodo, id_norm)

    @property
    def tick_atual(self) -> int:
        return self.hardware.tick_atual

    @property
    def tarefas(self) -> List[TCB]:
        return self.kernel.gerenciador_tarefas.tcbs

    @property
    def eventos_tick_atual(self) -> List[EventoTarefaTick]:
        return self.kernel.gerenciador_tarefas.eventos_tick_atual

    @property
    def cpus(self) -> List[CPU]:
        return self.hardware.cpus

    @property
    def qtde_cpus(self) -> int:
        return len(self.hardware.cpus)

    @property
    def nome_algoritmo(self) -> str:
        return self.kernel.algoritmo

    def finalizado(self) -> bool:
        return self.kernel.gerenciador_tarefas.todas_finalizadas()
