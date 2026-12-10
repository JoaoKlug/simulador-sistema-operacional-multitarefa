# Fachada do sistema operacional: leitura de configuração, admissão e edições em tempo real.
import os
from typing import List, Optional, Set, Tuple
from core.hardware import CPU, Hardware
from core.kernel.escalonabilidade import avaliar_admissao_tarefa, filtrar_tarefas_escalonaveis
from core.kernel.escalonador import validar_algoritmo
from core.kernel.gerenciador_tarefas import GerenciadorTarefas
from core.kernel.kernel import Kernel
from core.kernel.tcb import (
    TCB,
    EventoTarefaTick,
    ParametrosTarefa,
    criar_tcb_validado,
    normalizar_id_tarefa,
    rotulo_curto_tarefa,
)
from core.logger import limpar_log, log_core, log_secao
from core.processos.estado_tarefa import EstadoTarefa


def validar_parametros_sistema(algoritmo: str, quantum: int, qtde_cpus: int) -> str:
    algo = validar_algoritmo(algoritmo)
    if qtde_cpus < 1:
        raise ValueError("A quantidade de processadores (CPUs) deve ser no mínimo 1.")
    if quantum < 0:
        raise ValueError("O quantum não pode ser negativo.")
    return algo


class SistemaOperacional:
    def __init__(self, qtde_cpus: int, algoritmo: str, quantum: int, tarefas: List[TCB]) -> None:
        algo = validar_parametros_sistema(algoritmo, quantum, qtde_cpus)

        limpar_log()
        log_secao("INICIALIZAÇÃO DO SISTEMA OPERACIONAL (TICK 0)")

        self.quantum_global: int = quantum
        self.hardware: Hardware = Hardware(qtde_cpus=qtde_cpus, tick_inicial=0)
        self.kernel: Kernel = Kernel(hardware=self.hardware, algoritmo=algo, tcbs=tarefas)

        tarefas_resumo = [
            f"{rotulo_curto_tarefa(t.id_tarefa)}(Ing={t.instante_ingresso}, Dur={t.duracao}, P={t.periodo}, DL={t.prazo_relativo})"
            for t in tarefas
            if t.duracao > 0
        ]
        texto_tarefas = ", ".join(tarefas_resumo) if tarefas_resumo else "1 tarefa padrão (NOVA, parâmetros zerados)"
        log_core(
            "SistemaOperacional.__init__",
            f"CPUs={qtde_cpus} | Política={algo.upper()} | Quantum={quantum} | Tarefas=[{texto_tarefas}].",
        )

    @classmethod
    def carregar_arquivo(cls, caminho_arquivo: str) -> Tuple["SistemaOperacional", List[str]]:
        if not os.path.exists(caminho_arquivo):
            raise FileNotFoundError(f"Arquivo de configuração não encontrado: {caminho_arquivo}")

        try:
            with open(caminho_arquivo, "r", encoding="utf-8-sig") as f:
                linhas_brutas = f.readlines()
        except Exception as e:
            raise ValueError(f"Não foi possível ler o arquivo de configuração: {e}")

        linhas_uteis = [
            (idx, limpa)
            for idx, linha in enumerate(linhas_brutas, start=1)
            if not linha.lstrip().startswith(("#", "//"))
            and (limpa := linha.strip().replace(" ", "").replace("\t", "").rstrip(";"))
        ]
        if len(linhas_uteis) < 2:
            raise ValueError(
                "Erro no arquivo de configuração: informe ao menos a linha do sistema e uma linha de tarefa."
            )

        num_1, texto_1 = linhas_uteis[0]
        campos_sis = texto_1.split(";")
        if len(campos_sis) != 3:
            raise ValueError(
                f"Erro na linha {num_1} ('{texto_1}'): esperado 'algoritmo_escalonamento;quantum;qtde_cpus'."
            )
        try:
            quantum, qtde_cpus = int(campos_sis[1]), int(campos_sis[2])
        except ValueError:
            raise ValueError(f"Erro na linha {num_1}: quantum e quantidade de CPUs devem ser números inteiros.")
        try:
            algoritmo = validar_parametros_sistema(campos_sis[0], quantum, qtde_cpus)
        except ValueError as e:
            raise ValueError(f"Erro na linha {num_1}: {e}")

        candidatos: List[Tuple[int, TCB]] = []
        ids_vistos: Set[str] = set()
        for num_linha, texto in linhas_uteis[1:]:
            campos = texto.split(";")
            if len(campos) < 6:
                raise ValueError(
                    f"Erro na linha {num_linha} ('{texto}'): esperado 'id;cor;ingresso;duracao;periodo;prazo[;lista_eventos]'."
                )
            try:
                ingresso, duracao, periodo, prazo = int(campos[2]), int(campos[3]), int(campos[4]), int(campos[5])
            except ValueError:
                raise ValueError(
                    f"Erro na linha {num_linha} ('{texto}'): ingresso, duracao, periodo e prazo devem ser inteiros."
                )
            try:
                tcb = criar_tcb_validado(
                    ParametrosTarefa(
                        id_tarefa=campos[0],
                        cor_hex=campos[1],
                        instante_ingresso=ingresso,
                        duracao=duracao,
                        periodo=periodo,
                        prazo_relativo=prazo,
                        lista_eventos=";".join(campos[6:]) if len(campos) >= 7 else "",
                    )
                )
            except ValueError as e:
                raise ValueError(f"Erro na linha {num_linha}: {e}")

            if tcb.id_tarefa in ids_vistos:
                raise ValueError(f"Erro na linha {num_linha}: o ID de tarefa '{tcb.id_tarefa}' está duplicado.")
            ids_vistos.add(tcb.id_tarefa)
            candidatos.append((num_linha, tcb))

        tcbs_aceitos, avisos = filtrar_tarefas_escalonaveis(candidatos, algoritmo, qtde_cpus)
        if not tcbs_aceitos:
            detalhe = f" Motivos: {' | '.join(avisos)}" if avisos else ""
            raise ValueError(f"Nenhuma tarefa escalonável válida restou após o carregamento do arquivo.{detalhe}")

        return cls(qtde_cpus=qtde_cpus, algoritmo=algoritmo, quantum=quantum, tarefas=tcbs_aceitos), avisos

    @staticmethod
    def _validar_conjunto(tarefas: List[TCB], algoritmo: str, qtde_cpus: int) -> None:
        _, avisos = filtrar_tarefas_escalonaveis([(0, t) for t in tarefas], algoritmo, qtde_cpus)
        if avisos:
            raise ValueError(f"Configuração não escalonável: {avisos[0]}")

    def executar_tick(self) -> int:
        return self.kernel.executar_tick()

    def modificar_parametros_sistema(self, algoritmo: str, quantum: int, qtde_cpus: int) -> None:
        algo = validar_parametros_sistema(algoritmo, quantum, qtde_cpus)
        self._validar_conjunto(self.tarefas, algo, qtde_cpus)

        log_secao(f"CONFIGURAÇÃO DO SISTEMA (TICK {self.tick_atual})")
        self.kernel.gerenciador_tarefas.eventos_tick_atual = []
        self.kernel.alterar_algoritmo(algo)
        self.quantum_global = quantum

        atual_cpus = len(self.hardware.cpus)
        if qtde_cpus > atual_cpus:
            self.hardware.cpus.extend(CPU(id_cpu=i + 1) for i in range(atual_cpus, qtde_cpus))
        elif qtde_cpus < atual_cpus:
            for cpu_rem in self.hardware.cpus[qtde_cpus:]:
                if cpu_rem.tcb_atual is not None:
                    self._desalocar_ocupante_cpu(cpu_rem)
            self.hardware.cpus = self.hardware.cpus[:qtde_cpus]

        log_core(
            "SistemaOperacional.modificar_parametros_sistema",
            f"Escalonador={algo.upper()} | Quantum={quantum} | CPUs={qtde_cpus}.",
        )
        self.kernel.reescalonar_estado_atual(self.tick_atual)

    def adicionar_tarefa(self, params: ParametrosTarefa) -> None:
        novo_tcb = criar_tcb_validado(params)
        if any(t.id_tarefa == novo_tcb.id_tarefa for t in self.tarefas):
            raise ValueError(f"Modificação inválida: já existe uma tarefa com o ID '{novo_tcb.id_tarefa}'.")

        if motivo := avaliar_admissao_tarefa(self.tarefas, novo_tcb, self.nome_algoritmo, self.qtde_cpus):
            raise ValueError(motivo)

        log_secao(f"ADIÇÃO DE TAREFA (TICK {self.tick_atual})")
        self.kernel.gerenciador_tarefas.eventos_tick_atual = []
        self.tarefas.append(novo_tcb)
        log_core(
            "SistemaOperacional.adicionar_tarefa",
            f"Criado TCB de {rotulo_curto_tarefa(novo_tcb.id_tarefa)} em NOVA "
            f"(Ing={novo_tcb.instante_ingresso}, Dur={novo_tcb.duracao}, P={novo_tcb.periodo}, DL={novo_tcb.prazo_relativo}).",
        )
        self.kernel.reescalonar_estado_atual(self.tick_atual)

    def remover_tarefa(self, id_tarefa: str) -> None:
        tcb = self._buscar_tarefa(id_tarefa)
        demais = [t for t in self.tarefas if t.id_tarefa != tcb.id_tarefa]
        self._validar_conjunto(demais, self.nome_algoritmo, self.qtde_cpus)

        estado_ant, cpu_ant = tcb.estado, tcb.id_cpu_alocada
        log_secao(f"REMOÇÃO DE TAREFA {rotulo_curto_tarefa(tcb.id_tarefa)} (TICK {self.tick_atual})")
        self.kernel.gerenciador_tarefas.eventos_tick_atual = []
        self._liberar_cpu_da_tarefa(tcb)
        self.tarefas.remove(tcb)

        info_cpu = f" | CPU C{cpu_ant} liberada" if cpu_ant is not None else ""
        log_core(
            "SistemaOperacional.remover_tarefa",
            f"TCB de {rotulo_curto_tarefa(tcb.id_tarefa)} removido (estado anterior: {estado_ant.value}{info_cpu}).",
        )
        self.kernel.reescalonar_estado_atual(self.tick_atual)

    def modificar_tarefa(self, params: ParametrosTarefa) -> None:
        tcb = self._buscar_tarefa(params.id_tarefa)
        candidata = criar_tcb_validado(params)
        novo_estado = self._interpretar_estado(params.novo_estado)
        self._validar_transicao_estado(tcb, candidata, params.tempo_ja_executado, novo_estado)

        if novo_estado != EstadoTarefa.FINALIZADA:
            demais = [t for t in self.tarefas if t.id_tarefa != tcb.id_tarefa]
            self._validar_conjunto(demais + [candidata], self.nome_algoritmo, self.qtde_cpus)

        estado_anterior = tcb.estado
        log_secao(f"EDIÇÃO MANUAL DE TAREFA {rotulo_curto_tarefa(tcb.id_tarefa)} (TICK {self.tick_atual})")
        self.kernel.gerenciador_tarefas.eventos_tick_atual = []
        novo_estado_efetivo = self._aplicar_edicao_no_tcb(tcb, candidata, params.tempo_ja_executado, novo_estado)

        if estado_anterior == EstadoTarefa.NOVA and novo_estado_efetivo in (
            EstadoTarefa.PRONTA,
            EstadoTarefa.EXECUTANDO,
            EstadoTarefa.SUSPENSA,
        ):
            self.kernel.gerenciador_tarefas.registrar_evento(tcb.id_tarefa, self.tick_atual, "INGRESSO")

        log_core(
            "SistemaOperacional.modificar_tarefa",
            f"{rotulo_curto_tarefa(tcb.id_tarefa)} atualizada: {estado_anterior.value}->{novo_estado_efetivo.value} | "
            f"Exec={tcb.tempo_ja_executado}/{tcb.duracao} | P={tcb.periodo} | DL={tcb.prazo_relativo}.",
        )

        if novo_estado_efetivo == EstadoTarefa.EXECUTANDO:
            self._forcar_execucao_manual(tcb)
            return

        tcb.forcar_execucao_tick = False
        self._liberar_cpu_da_tarefa(tcb)
        tcb.estado = novo_estado_efetivo
        self.kernel.reescalonar_estado_atual(self.tick_atual)

    def _obter_servidor_disponivel(self, ignorar_id: str = "") -> Optional[TCB]:
        for s in self.tarefas:
            if not s.eh_servidor or s.id_tarefa == ignorar_id or s.duracao <= 0:
                continue
            if s.instante_ingresso > self.tick_atual or s.estado in (EstadoTarefa.SUSPENSA, EstadoTarefa.FINALIZADA):
                continue
            if s.tipo_servidor == "BS" or s.capacidade_restante > 0 or s.estado == EstadoTarefa.NOVA:
                return s
        return None

    def _obter_cliente_disponivel(self, ignorar_id: str = "") -> Optional[TCB]:
        for c in self.tarefas:
            if not (c.eh_aperiodica or c.eh_esporadica) or c.id_tarefa == ignorar_id or c.duracao <= 0:
                continue
            if c.estado in (EstadoTarefa.PRONTA, EstadoTarefa.EXECUTANDO):
                return c
            if c.estado == EstadoTarefa.NOVA and c.obter_proximo_inicio() <= self.tick_atual:
                return c
        return None

    def _desalocar_ocupante_cpu(self, cpu: CPU) -> None:
        ocupante = cpu.tcb_atual
        if ocupante is None:
            return
        ocupante.forcar_execucao_tick = False
        if ocupante.eh_servidor and ocupante.id_tarefa_servida:
            cli = next((t for t in self.tarefas if t.id_tarefa == ocupante.id_tarefa_servida), None)
            if cli is not None and cli.estado == EstadoTarefa.EXECUTANDO:
                cli.estado = EstadoTarefa.PRONTA
                cli.id_cpu_alocada = None
                cli.forcar_execucao_tick = False
            ocupante.id_tarefa_servida = None
        self.kernel.despachante.salvar_contexto(ocupante, cpu)

    def _forcar_execucao_manual(self, tcb: TCB) -> None:
        if tcb.eh_periodica:
            if tcb.id_cpu_alocada is not None:
                tcb.estado = EstadoTarefa.EXECUTANDO
                tcb.forcar_execucao_tick = True
                return
            self._liberar_cpu_da_tarefa(tcb)
            cpu_alvo = next((c for c in self.hardware.cpus if c.tcb_atual is None), self.hardware.cpus[-1])
            self._desalocar_ocupante_cpu(cpu_alvo)
            tcb.forcar_execucao_tick = True
            self.kernel.despachante.restaurar_contexto(tcb, cpu_alvo)
            return

        if tcb.eh_servidor:
            cli = self._obter_cliente_disponivel()
            if cli is None:
                raise ValueError(
                    f"Modificação inválida: o servidor '{tcb.id_tarefa}' requer ao menos uma tarefa aperiódica/esporádica pronta."
                )
            if cli.estado == EstadoTarefa.NOVA:
                self.kernel.gerenciador_tarefas.ativar_no_ciclo(cli, cli.obter_proximo_inicio(), self.tick_atual)
            self._liberar_cpu_da_tarefa(tcb)
            self._liberar_cpu_da_tarefa(cli)
            cpu_alvo = next((c for c in self.hardware.cpus if c.tcb_atual is None), self.hardware.cpus[-1])
            self._desalocar_ocupante_cpu(cpu_alvo)
            tcb.id_tarefa_servida = cli.id_tarefa
            tcb.forcar_execucao_tick = True
            cli.forcar_execucao_tick = True
            self.kernel.despachante.restaurar_contexto(tcb, cpu_alvo)
            cli.estado = EstadoTarefa.EXECUTANDO
            cli.id_cpu_alocada = cpu_alvo.id_cpu
            return

        srv = self._obter_servidor_disponivel()
        if srv is None:
            raise ValueError(
                f"Modificação inválida: não há servidor ativo com capacidade disponível no Tick {self.tick_atual} para executar '{tcb.id_tarefa}'."
            )
        if srv.estado == EstadoTarefa.NOVA:
            self.kernel.gerenciador_tarefas.ativar_no_ciclo(srv, srv.instante_ingresso, self.tick_atual)
        self._liberar_cpu_da_tarefa(tcb)
        self._liberar_cpu_da_tarefa(srv)
        cpu_alvo = next((c for c in self.hardware.cpus if c.tcb_atual is None), self.hardware.cpus[-1])
        self._desalocar_ocupante_cpu(cpu_alvo)
        srv.id_tarefa_servida = tcb.id_tarefa
        srv.forcar_execucao_tick = True
        tcb.forcar_execucao_tick = True
        self.kernel.despachante.restaurar_contexto(srv, cpu_alvo)
        tcb.estado = EstadoTarefa.EXECUTANDO
        tcb.id_cpu_alocada = cpu_alvo.id_cpu

    def _buscar_tarefa(self, id_tarefa: str) -> TCB:
        id_norm = normalizar_id_tarefa(id_tarefa)
        tcb: Optional[TCB] = next((t for t in self.tarefas if t.id_tarefa == id_norm), None)
        if tcb is None:
            raise ValueError(f"Tarefa '{id_norm}' não encontrada no sistema.")
        return tcb

    @staticmethod
    def _interpretar_estado(novo_estado_str: str) -> EstadoTarefa:
        estado_norm = novo_estado_str.strip().upper()
        if estado_norm.startswith("AGUARDANDO"):
            return EstadoTarefa.AGUARDANDO
        try:
            return EstadoTarefa[estado_norm]
        except KeyError:
            raise ValueError(f"Estado '{novo_estado_str}' inválido.")

    def _validar_transicao_estado(
        self,
        tcb: TCB,
        candidata: TCB,
        tempo_ja_executado: int,
        novo_estado: EstadoTarefa,
    ) -> None:
        if novo_estado != EstadoTarefa.NOVA and self.tick_atual < candidata.instante_ingresso:
            raise ValueError(
                f"Modificação inválida: a Tarefa {tcb.id_tarefa} não pode assumir '{novo_estado.value}' "
                f"no Tick {self.tick_atual} antes do ingresso ({candidata.instante_ingresso})."
            )
        if novo_estado == EstadoTarefa.NOVA and (
            self.tick_atual > candidata.instante_ingresso or tcb.execucoes_completadas > 0
        ):
            raise ValueError(f"Modificação inválida: a Tarefa {tcb.id_tarefa} não pode voltar ao estado 'NOVA'.")
        if novo_estado != EstadoTarefa.FINALIZADA and tcb.execucoes_completadas >= candidata.limite_execucoes:
            raise ValueError(f"Modificação inválida: a Tarefa {tcb.id_tarefa} já concluiu todas as suas execuções.")
        if (
            novo_estado in (EstadoTarefa.PRONTA, EstadoTarefa.EXECUTANDO, EstadoTarefa.SUSPENSA)
            and candidata.tipo_servidor != "BS"
            and tempo_ja_executado >= candidata.duracao
        ):
            raise ValueError(
                f"Modificação inválida: a Execução Atual ({tempo_ja_executado}) deve ser menor que a Duração ({candidata.duracao})."
            )
        if novo_estado == EstadoTarefa.EXECUTANDO:
            if (candidata.eh_aperiodica or candidata.eh_esporadica) and self._obter_servidor_disponivel() is None:
                raise ValueError(
                    f"Modificação inválida: não há servidor ativo com capacidade disponível no Tick {self.tick_atual} para executar '{tcb.id_tarefa}'."
                )
            if candidata.eh_servidor and self._obter_cliente_disponivel() is None:
                raise ValueError(
                    f"Modificação inválida: o servidor '{tcb.id_tarefa}' requer ao menos uma tarefa aperiódica/esporádica pronta."
                )

    def _aplicar_edicao_no_tcb(
        self,
        tcb: TCB,
        candidata: TCB,
        tempo_ja_executado: int,
        novo_estado: EstadoTarefa,
    ) -> EstadoTarefa:
        tcb.cor_hex = candidata.cor_hex
        tcb.instante_ingresso = candidata.instante_ingresso
        tcb.duracao = candidata.duracao
        tcb.periodo = candidata.periodo
        tcb.prazo_relativo = candidata.prazo_relativo
        tcb.lista_eventos = candidata.lista_eventos
        tcb.eventos_esporadicos = candidata.eventos_esporadicos
        if tcb.eh_servidor:
            tcb.capacidade_restante = max(0, candidata.duracao - min(tempo_ja_executado, candidata.duracao))

        if novo_estado == EstadoTarefa.NOVA:
            tcb.tempo_ja_executado = 0
            tcb.execucoes_completadas = 0
            tcb.indice_evento_atual = 0
            tcb.tick_inicio_ciclo_atual = candidata.instante_ingresso
            tcb.prazo_absoluto_atual = 0
            tcb.sofreu_atraso = False
            return EstadoTarefa.NOVA

        if novo_estado == EstadoTarefa.FINALIZADA:
            tcb.tempo_ja_executado = candidata.duracao
            if not tcb.eh_servidor:
                tcb.execucoes_completadas = tcb.limite_execucoes
                if tcb.eh_esporadica:
                    tcb.indice_evento_atual = len(tcb.eventos_esporadicos)
            tcb.sofreu_atraso = False
            return EstadoTarefa.FINALIZADA

        if novo_estado == EstadoTarefa.AGUARDANDO:
            tcb.sofreu_atraso = False
            if tcb.estado != EstadoTarefa.AGUARDANDO:
                tcb.execucoes_completadas = min(tcb.limite_execucoes, tcb.execucoes_completadas + 1)
                tcb.tempo_ja_executado = candidata.duracao
                if tcb.eh_servidor:
                    tcb.capacidade_restante = 0
                    if tcb.tipo_servidor == "SS":
                        tcb.inicio_ativo_ss = None
                else:
                    if tcb.eh_esporadica:
                        tcb.indice_evento_atual = min(len(tcb.eventos_esporadicos), tcb.execucoes_completadas)
                    if tcb.execucoes_completadas >= tcb.limite_execucoes:
                        return EstadoTarefa.FINALIZADA
                if candidata.periodo > 0 and tcb.tick_inicio_ciclo_atual + candidata.periodo <= self.tick_atual:
                    tcb.tick_inicio_ciclo_atual = self.tick_atual
            else:
                tcb.tempo_ja_executado = min(tempo_ja_executado, candidata.duracao)
            return EstadoTarefa.AGUARDANDO

        if tcb.estado in (EstadoTarefa.NOVA, EstadoTarefa.AGUARDANDO, EstadoTarefa.FINALIZADA):
            tcb.tick_inicio_ciclo_atual = self.tick_atual
            if tcb.eh_esporadica:
                tcb.indice_evento_atual = min(
                    len(tcb.eventos_esporadicos),
                    max(tcb.indice_evento_atual, tcb.execucoes_completadas + 1),
                )

        tcb.tempo_ja_executado = tempo_ja_executado
        tcb.prazo_absoluto_atual = (
            tcb.tick_inicio_ciclo_atual + candidata.prazo_relativo if candidata.prazo_relativo > 0 else 0
        )
        tcb.sofreu_atraso = (
            not tcb.eh_servidor
            and candidata.prazo_relativo > 0
            and self.tick_atual >= tcb.prazo_absoluto_atual
            and tcb.tempo_ja_executado < tcb.duracao
        )
        return novo_estado

    def _liberar_cpu_da_tarefa(self, tcb: TCB) -> None:
        if tcb.eh_servidor and tcb.id_tarefa_servida:
            cli = next((t for t in self.tarefas if t.id_tarefa == tcb.id_tarefa_servida), None)
            if cli is not None and cli.estado == EstadoTarefa.EXECUTANDO:
                cli.estado = EstadoTarefa.PRONTA
                cli.id_cpu_alocada = None
                cli.forcar_execucao_tick = False
        for srv in self.tarefas:
            if srv.eh_servidor and srv.id_tarefa_servida == tcb.id_tarefa:
                srv.id_tarefa_servida = None
        for cpu in self.hardware.cpus:
            if cpu.tcb_atual is not None and cpu.tcb_atual.id_tarefa == tcb.id_tarefa:
                cpu.liberar()
        tcb.id_cpu_alocada = None
        tcb.id_tarefa_servida = None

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

    def tem_tarefas_clientes_validas(self) -> bool:
        return any(GerenciadorTarefas.tarefa_valida(t) and not t.eh_servidor for t in self.tarefas)

    def finalizado(self) -> bool:
        return self.kernel.gerenciador_tarefas.todas_finalizadas()
