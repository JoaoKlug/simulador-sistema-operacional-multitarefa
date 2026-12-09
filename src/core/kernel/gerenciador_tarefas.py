from typing import Dict, List, Optional
from core.hardware.cpu import CPU
from core.kernel.escalonador import Escalonador
from core.kernel.tcb import TCB, EventoTarefaTick, rotulo_curto_tarefa
from core.logger import log_core
from core.processos.estado_tarefa import EstadoTarefa


class GerenciadorTarefas:
    """
    Subsistema do Kernel responsável pelo ciclo de vida de tarefas periódicas (10 ciclos),
    aperiódicas (1 execução), esporádicas (lista_eventos) e servidores (BS, PS, DS e SS).
    """
    LIMITE_CICLOS_PERIODICA: int = 10

    def __init__(self, tcbs: List[TCB]) -> None:
        self.tcbs: List[TCB] = tcbs
        self.eventos_tick_atual: List[EventoTarefaTick] = []

    def limpar_eventos_tick(self) -> None:
        self.eventos_tick_atual = []

    def registrar_evento(self, id_tarefa: str, tick: int, tipo: str) -> None:
        evento = EventoTarefaTick(id_tarefa=id_tarefa, tick=tick, tipo=tipo)
        if evento not in self.eventos_tick_atual:
            self.eventos_tick_atual.append(evento)

    def _tarefa_configurada_valida(self, t: TCB) -> bool:
        if t.duracao <= 0:
            return False
        if t.eh_servidor:
            return t.periodo > 0
        if t.eh_esporadica:
            return len(t.eventos_esporadicos) > 0
        return True

    def preparar_inicio_intervalo(self, tick_inicio: int) -> None:
        """Admite tarefas, ativa eventos esporádicos, recarrega servidores e verifica deadlines."""
        mensagens: List[str] = []

        for t in self.tcbs:
            if not self._tarefa_configurada_valida(t) or t.estado == EstadoTarefa.FINALIZADA:
                continue

            msg = self._preparar_tarefa_no_tick(t, tick_inicio)
            if msg:
                mensagens.append(msg)

            msg_atraso = self._verificar_atraso_tarefa(t, tick_inicio)
            if msg_atraso:
                mensagens.append(msg_atraso)

        resumo = " | ".join(mensagens) if mensagens else "Sem novos ingressos ou reativações neste instante."
        log_core("GerenciadorTarefas.preparar_inicio_intervalo", f"(t={tick_inicio}) {resumo}")

    def _preparar_tarefa_no_tick(self, t: TCB, tick_inicio: int) -> Optional[str]:
        if t.eh_servidor:
            return self._preparar_servidor(t, tick_inicio)
        if t.eh_aperiodica:
            return self._preparar_aperiodica(t, tick_inicio)
        if t.eh_esporadica:
            return self._preparar_esporadica(t, tick_inicio)
        return self._preparar_periodica(t, tick_inicio)

    def _preparar_periodica(self, t: TCB, tick_inicio: int) -> Optional[str]:
        if t.execucoes_completadas >= self.LIMITE_CICLOS_PERIODICA:
            t.estado = EstadoTarefa.FINALIZADA
            t.id_cpu_alocada = None
            return None
        if t.estado == EstadoTarefa.NOVA and tick_inicio >= t.instante_ingresso:
            self._ativar_instancia_tarefa(t, tick_inicio, tick_inicio)
            return f"{rotulo_curto_tarefa(t.id_tarefa)} ingressou (Ciclo 1/10)"
        if t.estado == EstadoTarefa.AGUARDANDO and tick_inicio >= t.obter_proximo_inicio():
            self._ativar_instancia_tarefa(t, tick_inicio, tick_inicio)
            return f"{rotulo_curto_tarefa(t.id_tarefa)} reativada (Ciclo {t.execucoes_completadas + 1}/10)"
        return None

    def _preparar_aperiodica(self, t: TCB, tick_inicio: int) -> Optional[str]:
        if t.execucoes_completadas >= 1:
            t.estado = EstadoTarefa.FINALIZADA
            return None
        if t.estado == EstadoTarefa.NOVA and tick_inicio >= t.instante_ingresso:
            self._ativar_instancia_tarefa(t, tick_inicio, tick_inicio)
            return f"{rotulo_curto_tarefa(t.id_tarefa)} (aperiódica) pronta"
        return None

    def _preparar_esporadica(self, t: TCB, tick_inicio: int) -> Optional[str]:
        if t.execucoes_completadas >= len(t.eventos_esporadicos):
            t.estado = EstadoTarefa.FINALIZADA
            return None
        if t.estado not in (EstadoTarefa.NOVA, EstadoTarefa.AGUARDANDO):
            return None
        if t.indice_evento_atual >= len(t.eventos_esporadicos):
            return None

        tick_ocorrencia = t.instante_ingresso + t.eventos_esporadicos[t.indice_evento_atual]
        if tick_inicio >= tick_ocorrencia:
            t.indice_evento_atual += 1
            self._ativar_instancia_tarefa(t, tick_ocorrencia, tick_inicio)
            return f"{rotulo_curto_tarefa(t.id_tarefa)} (esporádica {t.indice_evento_atual}/{len(t.eventos_esporadicos)}) pronta"
        return None

    def _preparar_servidor(self, srv: TCB, tick_inicio: int) -> Optional[str]:
        """Gerencia ativação inicial e reposição de capacidade dos servidores BS, PS, DS e SS."""
        if srv.estado == EstadoTarefa.NOVA:
            if tick_inicio < srv.instante_ingresso:
                return None
            self._recarregar_servidor_periodico(srv, tick_inicio, tick_inicio)
            return f"Servidor {srv.id_tarefa} ({srv.tipo_servidor}) ativo (Cap={srv.capacidade_restante})"

        if srv.estado == EstadoTarefa.SUSPENSA or srv.tipo_servidor == "BS":
            return None

        if srv.tipo_servidor in ("PS", "DS"):
            if tick_inicio >= srv.tick_inicio_ciclo_atual + srv.periodo:
                passos = (tick_inicio - srv.tick_inicio_ciclo_atual) // srv.periodo
                novo_ciclo = srv.tick_inicio_ciclo_atual + passos * srv.periodo
                self._recarregar_servidor_periodico(srv, novo_ciclo, tick_inicio)
                return f"Servidor {srv.id_tarefa} recarregado (Cap={srv.capacidade_restante})"
            return None

        return self._aplicar_recargas_ss(srv, tick_inicio)

    def _recarregar_servidor_periodico(self, srv: TCB, inicio_ciclo: int, tick_evento: int) -> None:
        srv.estado = EstadoTarefa.PRONTA
        srv.capacidade_restante = srv.duracao
        srv.tempo_ja_executado = 0
        srv.tick_inicio_ciclo_atual = inicio_ciclo
        srv.prazo_absoluto_atual = inicio_ciclo + srv.prazo_relativo
        self.registrar_evento(srv.id_tarefa, tick_evento, "INGRESSO")

    def _aplicar_recargas_ss(self, srv: TCB, tick_inicio: int) -> Optional[str]:
        vencidas = [(rt, qtd) for rt, qtd in srv.recargas_ss if rt <= tick_inicio]
        if not vencidas:
            return None
        srv.recargas_ss = [(rt, qtd) for rt, qtd in srv.recargas_ss if rt > tick_inicio]
        ganho = sum(qtd for _, qtd in vencidas)
        srv.capacidade_restante = min(srv.duracao, srv.capacidade_restante + ganho)
        srv.tempo_ja_executado = srv.duracao - srv.capacidade_restante
        if srv.estado == EstadoTarefa.AGUARDANDO and srv.capacidade_restante > 0:
            srv.estado = EstadoTarefa.PRONTA
            srv.tick_inicio_ciclo_atual = tick_inicio
            srv.prazo_absoluto_atual = tick_inicio + srv.prazo_relativo
        self.registrar_evento(srv.id_tarefa, tick_inicio, "INGRESSO")
        return f"Servidor {srv.id_tarefa} (SS) recarregou +{ganho} (Cap={srv.capacidade_restante})"

    def _ativar_instancia_tarefa(self, t: TCB, inicio_ciclo: int, tick_evento: int) -> None:
        t.estado = EstadoTarefa.PRONTA
        t.tick_inicio_ciclo_atual = inicio_ciclo
        t.prazo_absoluto_atual = inicio_ciclo + t.prazo_relativo if t.prazo_relativo > 0 else 0
        t.tempo_ja_executado = 0
        t.sofreu_atraso = False
        self.registrar_evento(t.id_tarefa, tick_evento, "INGRESSO")

    def _verificar_atraso_tarefa(self, t: TCB, tick_ref: int) -> Optional[str]:
        if t.eh_servidor or t.prazo_relativo <= 0:
            return None
        estados_ativos = (EstadoTarefa.PRONTA, EstadoTarefa.EXECUTANDO, EstadoTarefa.SUSPENSA)
        if t.estado in estados_ativos and tick_ref >= t.prazo_absoluto_atual and t.tempo_ja_executado < t.duracao:
            if not t.sofreu_atraso:
                t.sofreu_atraso = True
                self.registrar_evento(t.id_tarefa, tick_ref, "DEADLINE")
                return (
                    f"ALERTA: {rotulo_curto_tarefa(t.id_tarefa)} perdeu DeadLine em t={tick_ref} "
                    f"(DL_Abs={t.prazo_absoluto_atual})"
                )
        return None

    def montar_fila_cpu(
        self,
        escalonador: Escalonador,
        tick_inicio: int,
        qtde_cpus: int,
        ids_nas_cpus_antes: List[str],
    ) -> List[TCB]:
        """
        Ordena os candidatos à CPU e pareia servidores ativos com tarefas da fila global
        de aperiódicas/esporádicas prontas (Requisito 2.2). Se não houver carga aperiódica,
        servidores não disputam a CPU e Polling Servers descarregam sua capacidade.
        """
        for t in self.tcbs:
            if t.eh_servidor:
                t.id_tarefa_servida = None

        clientes_aptos = self._obter_clientes_aperiodicos_aptos()
        if not clientes_aptos:
            self._desativar_servidores_sem_fila()
            periodicas = [t for t in self._obter_candidatos_cpu() if t.eh_periodica]
            return escalonador.eleger(periodicas, tick_inicio, ids_nas_cpus_antes)

        ids_clientes_exec = [t.id_tarefa for t in clientes_aptos if t.estado == EstadoTarefa.EXECUTANDO]
        fila_clientes = escalonador.eleger(
            clientes_aptos, tick_inicio, ids_clientes_exec, registrar_log=False
        )
        candidatos_ordenados = escalonador.eleger(
            self._obter_candidatos_cpu(), tick_inicio, ids_nas_cpus_antes
        )
        return self._alocar_servidores_aos_clientes(candidatos_ordenados, fila_clientes, qtde_cpus)

    def _desativar_servidores_sem_fila(self) -> None:
        for srv in self.tcbs:
            if srv.eh_servidor and srv.estado in (EstadoTarefa.PRONTA, EstadoTarefa.EXECUTANDO):
                self._tratar_servidor_sem_carga(srv)

    def _alocar_servidores_aos_clientes(
        self,
        candidatos_ordenados: List[TCB],
        fila_clientes: List[TCB],
        qtde_cpus: int,
    ) -> List[TCB]:
        clientes_disponiveis = list(fila_clientes)
        fila_efetiva: List[TCB] = []
        vagas_alocadas = 0

        for cand in candidatos_ordenados:
            if cand.eh_periodica:
                fila_efetiva.append(cand)
                vagas_alocadas += 1
            elif clientes_disponiveis:
                if vagas_alocadas < qtde_cpus:
                    cand.id_tarefa_servida = clientes_disponiveis.pop(0).id_tarefa
                    vagas_alocadas += 1
                fila_efetiva.append(cand)
            else:
                self._tratar_servidor_sem_carga(cand)
        return fila_efetiva

    def _tratar_servidor_sem_carga(self, srv: TCB) -> None:
        """Descarrega o Polling Server caso não haja carga aperiódica; preserva capacidade nos demais."""
        srv.id_cpu_alocada = None
        if srv.tipo_servidor == "PS" and srv.capacidade_restante > 0:
            srv.capacidade_restante = 0
            srv.tempo_ja_executado = srv.duracao
            srv.estado = EstadoTarefa.AGUARDANDO
            log_core(
                "GerenciadorTarefas._tratar_servidor_sem_carga",
                f"{srv.id_tarefa} (PS) sem carga -> suspenso até o próximo período.",
            )
        elif srv.estado == EstadoTarefa.EXECUTANDO:
            srv.estado = EstadoTarefa.PRONTA

    def sincronizar_clientes_e_ss(
        self,
        cpus: List[CPU],
        escalonador: Escalonador,
        tick_inicio: int,
    ) -> None:
        """Sincroniza o estado EXECUTANDO/PRONTA das tarefas servidas e intervalos ativos dos SS."""
        self._limpar_servidores_fora_de_cpu(cpus)
        mapa_cliente_cpu = self._mapear_clientes_nas_cpus(cpus)

        for cliente in self._obter_clientes_aperiodicos_aptos():
            cpu_id = mapa_cliente_cpu.get(cliente.id_tarefa)
            cliente.estado = EstadoTarefa.EXECUTANDO if cpu_id is not None else EstadoTarefa.PRONTA
            cliente.id_cpu_alocada = cpu_id

        self._atualizar_intervalos_ativos_ss(cpus, escalonador, tick_inicio)

    def _limpar_servidores_fora_de_cpu(self, cpus: List[CPU]) -> None:
        ids_eleitos = {cpu.tcb_atual.id_tarefa for cpu in cpus if cpu.tcb_atual is not None}
        for srv in self.tcbs:
            if srv.eh_servidor and srv.id_tarefa not in ids_eleitos:
                srv.id_tarefa_servida = None
                srv.id_cpu_alocada = None
                if srv.estado == EstadoTarefa.EXECUTANDO:
                    srv.estado = EstadoTarefa.PRONTA

    @staticmethod
    def _mapear_clientes_nas_cpus(cpus: List[CPU]) -> Dict[str, int]:
        mapa: Dict[str, int] = {}
        for cpu in cpus:
            atual = cpu.tcb_atual
            if atual is not None and atual.eh_servidor and atual.id_tarefa_servida:
                mapa[atual.id_tarefa_servida] = cpu.id_cpu
        return mapa

    def _atualizar_intervalos_ativos_ss(
        self,
        cpus: List[CPU],
        escalonador: Escalonador,
        tick_inicio: int,
    ) -> None:
        """Regra de intervalo ativo do Sporadic Server (p_SS <= p_s, Seção 2.8.1)."""
        em_execucao = [cpu.tcb_atual for cpu in cpus if cpu.tcb_atual is not None]
        for ss in self.tcbs:
            if ss.tipo_servidor != "SS" or ss.estado in (EstadoTarefa.NOVA, EstadoTarefa.FINALIZADA):
                continue
            proprio_na_cpu = any(t.id_tarefa == ss.id_tarefa for t in em_execucao)
            cpus_ocupadas_prio_alta = (
                len(em_execucao) == len(cpus)
                and all(escalonador.chave_prioridade(t) <= escalonador.chave_prioridade(ss) for t in em_execucao)
            )
            if proprio_na_cpu or cpus_ocupadas_prio_alta:
                if ss.inicio_ativo_ss is None:
                    ss.inicio_ativo_ss = tick_inicio
            else:
                ss.inicio_ativo_ss = None

    def concluir_intervalo_tick(self, cpus: List[CPU], tick_fim: int) -> None:
        """Fotografa o intervalo, executa 1 ciclo nas CPUs e contabiliza términos/deadlines."""
        tick_inicio = max(0, tick_fim - 1)
        self._fotografar_estado_intervalo()

        terminos: List[str] = []
        for cpu in cpus:
            msg_termino = self._processar_ciclo_cpu(cpu, tick_inicio, tick_fim)
            if msg_termino:
                terminos.append(msg_termino)

        atrasos_fim = [
            msg for t in self.tcbs if self._tarefa_configurada_valida(t)
            for msg in [self._verificar_atraso_tarefa(t, tick_fim)] if msg
        ]

        if self.todas_finalizadas():
            self._encerrar_servidores_ativos(cpus)

        partes = terminos + atrasos_fim
        resumo = " | ".join(partes) if partes else "Prazos verificados; nenhum término no fechamento do tick."
        log_core("GerenciadorTarefas.concluir_intervalo_tick", f"(t={tick_fim}) {resumo}")

    def _fotografar_estado_intervalo(self) -> None:
        """Salva o estado visual do intervalo; servidores ociosos sem clientes em PRONTA ficam ocultos."""
        ha_cliente_aguardando_servidor = any(
            t.estado == EstadoTarefa.PRONTA for t in self._obter_clientes_aperiodicos_aptos()
        )
        for t in self.tcbs:
            if t.eh_servidor and t.estado == EstadoTarefa.PRONTA and not ha_cliente_aguardando_servidor:
                t.estado_ultimo_intervalo = EstadoTarefa.AGUARDANDO
                t.cpu_ultimo_intervalo = None
            else:
                t.estado_ultimo_intervalo = t.estado
                t.cpu_ultimo_intervalo = t.id_cpu_alocada if t.estado == EstadoTarefa.EXECUTANDO else None
            t.atraso_ultimo_intervalo = t.sofreu_atraso

    def _processar_ciclo_cpu(self, cpu: CPU, tick_inicio: int, tick_fim: int) -> Optional[str]:
        tcb_exec = cpu.executar_ciclo()
        if tcb_exec is None:
            return None
        if tcb_exec.eh_servidor:
            return self._concluir_ciclo_servidor(cpu, tcb_exec, tick_inicio, tick_fim)
        return self._concluir_ciclo_periodica(cpu, tcb_exec, tick_fim)

    def _concluir_ciclo_periodica(self, cpu: CPU, tcb: TCB, tick_fim: int) -> Optional[str]:
        if tcb.tempo_ja_executado < tcb.duracao:
            return None
        tcb.execucoes_completadas += 1
        tcb.id_cpu_alocada = None
        tcb.sofreu_atraso = False
        if tcb.execucoes_completadas >= self.LIMITE_CICLOS_PERIODICA:
            tcb.estado = EstadoTarefa.FINALIZADA
        else:
            tcb.estado = EstadoTarefa.AGUARDANDO
        cpu.liberar()
        self.registrar_evento(tcb.id_tarefa, tick_fim, "TERMINO")
        return f"{rotulo_curto_tarefa(tcb.id_tarefa)} concluiu ciclo ({tcb.execucoes_completadas}/10) na C{cpu.id_cpu}"

    def _concluir_ciclo_servidor(self, cpu: CPU, srv: TCB, tick_inicio: int, tick_fim: int) -> Optional[str]:
        cliente = next((t for t in self.tcbs if t.id_tarefa == srv.id_tarefa_servida), None)
        msgs: List[str] = []

        self._debitar_orcamento_servidor(srv, tick_inicio)

        if cliente is not None:
            cliente.tempo_ja_executado += 1
            if cliente.tempo_ja_executado >= cliente.duracao:
                self._finalizar_execucao_cliente(cliente, srv, tick_fim)
                msgs.append(f"{rotulo_curto_tarefa(cliente.id_tarefa)} concluída via {srv.id_tarefa}")

        if srv.tipo_servidor != "BS" and srv.capacidade_restante <= 0:
            self._esgotar_servidor(cpu, srv, cliente, tick_fim)
            msgs.append(f"{srv.id_tarefa} esgotou capacidade")

        return " ; ".join(msgs) if msgs else None

    def _debitar_orcamento_servidor(self, srv: TCB, tick_inicio: int) -> None:
        if srv.tipo_servidor != "BS":
            srv.capacidade_restante = max(0, srv.capacidade_restante - 1)
            srv.tempo_ja_executado = srv.duracao - srv.capacidade_restante
        if srv.tipo_servidor == "SS":
            rt = (srv.inicio_ativo_ss if srv.inicio_ativo_ss is not None else tick_inicio) + srv.periodo
            self._agendar_recarga_ss(srv, rt, 1)

    def _esgotar_servidor(self, cpu: CPU, srv: TCB, cliente: Optional[TCB], tick_fim: int) -> None:
        srv.execucoes_completadas += 1
        srv.id_cpu_alocada = None
        srv.estado = EstadoTarefa.AGUARDANDO
        if cliente is not None and cliente.estado == EstadoTarefa.EXECUTANDO:
            cliente.estado = EstadoTarefa.PRONTA
            cliente.id_cpu_alocada = None
        srv.id_tarefa_servida = None
        cpu.liberar()
        self.registrar_evento(srv.id_tarefa, tick_fim, "TERMINO")

    def _finalizar_execucao_cliente(self, cliente: TCB, srv: TCB, tick_fim: int) -> None:
        cliente.execucoes_completadas += 1
        cliente.id_cpu_alocada = None
        cliente.sofreu_atraso = False
        srv.id_tarefa_servida = None
        if cliente.eh_aperiodica or cliente.execucoes_completadas >= len(cliente.eventos_esporadicos):
            cliente.estado = EstadoTarefa.FINALIZADA
        else:
            cliente.estado = EstadoTarefa.AGUARDANDO
        self.registrar_evento(cliente.id_tarefa, tick_fim, "TERMINO")

    @staticmethod
    def _agendar_recarga_ss(srv: TCB, tick_recarga: int, qtd: int) -> None:
        for i, (rt, q_atual) in enumerate(srv.recargas_ss):
            if rt == tick_recarga:
                srv.recargas_ss[i] = (rt, q_atual + qtd)
                return
        srv.recargas_ss.append((tick_recarga, qtd))

    def _encerrar_servidores_ativos(self, cpus: List[CPU]) -> None:
        for srv in self.tcbs:
            if srv.eh_servidor and srv.duracao > 0:
                srv.estado = EstadoTarefa.FINALIZADA
                srv.id_cpu_alocada = None
                srv.id_tarefa_servida = None
        for cpu in cpus:
            cpu.liberar()

    def _obter_clientes_aperiodicos_aptos(self) -> List[TCB]:
        return [
            t for t in self.tcbs
            if self._tarefa_configurada_valida(t)
            and (t.eh_aperiodica or t.eh_esporadica)
            and t.estado in (EstadoTarefa.PRONTA, EstadoTarefa.EXECUTANDO)
        ]

    def _obter_candidatos_cpu(self) -> List[TCB]:
        candidatos: List[TCB] = []
        for t in self.tcbs:
            if not self._tarefa_configurada_valida(t):
                continue
            if t.estado not in (EstadoTarefa.PRONTA, EstadoTarefa.EXECUTANDO):
                continue
            if t.eh_periodica and t.execucoes_completadas < self.LIMITE_CICLOS_PERIODICA:
                candidatos.append(t)
            elif t.eh_servidor and (t.tipo_servidor == "BS" or t.capacidade_restante > 0):
                candidatos.append(t)
        return candidatos

    def todas_finalizadas(self) -> bool:
        """A simulação encerra quando todas as tarefas clientes válidas concluírem suas execuções."""
        clientes_validos = [
            t for t in self.tcbs if self._tarefa_configurada_valida(t) and not t.eh_servidor
        ]
        if not clientes_validos:
            return False
        return all(t.estado == EstadoTarefa.FINALIZADA for t in clientes_validos)
