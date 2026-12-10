# Ciclo de vida de tarefas periódicas, aperiódicas, esporádicas e servidores BS/PS/DS/SS.
from typing import Dict, List, Optional
from core.hardware import CPU
from core.kernel.escalonador import Escalonador
from core.kernel.tcb import TCB, EventoTarefaTick, rotulo_curto_tarefa
from core.logger import log_core
from core.processos.estado_tarefa import EstadoTarefa


class GerenciadorTarefas:
    def __init__(self, tcbs: List[TCB]) -> None:
        self.tcbs: List[TCB] = tcbs
        self.eventos_tick_atual: List[EventoTarefaTick] = []

    def registrar_evento(self, id_tarefa: str, tick: int, tipo: str) -> None:
        evento = EventoTarefaTick(id_tarefa=id_tarefa, tick=tick, tipo=tipo)
        if evento not in self.eventos_tick_atual:
            self.eventos_tick_atual.append(evento)

    @staticmethod
    def tarefa_valida(t: TCB) -> bool:
        if t.duracao <= 0:
            return False
        if t.eh_servidor:
            return t.periodo > 0
        if t.eh_esporadica:
            return len(t.eventos_esporadicos) > 0
        return True

    def ativar_no_ciclo(self, t: TCB, inicio_ciclo: int, tick_evento: int) -> None:
        t.estado = EstadoTarefa.PRONTA
        t.tempo_ja_executado = 0
        t.tick_inicio_ciclo_atual = inicio_ciclo
        t.prazo_absoluto_atual = inicio_ciclo + t.prazo_relativo if t.prazo_relativo > 0 else 0
        t.sofreu_atraso = False
        if t.eh_servidor:
            t.capacidade_restante = t.duracao
        self.registrar_evento(t.id_tarefa, tick_evento, "INGRESSO")

    def _encerrar_instancia(self, t: TCB, tick_fim: int) -> None:
        t.execucoes_completadas += 1
        t.id_cpu_alocada = None
        t.sofreu_atraso = False
        t.forcar_execucao_tick = False
        if t.tipo_servidor == "SS":
            t.inicio_ativo_ss = None
        t.estado = EstadoTarefa.FINALIZADA if t.execucoes_completadas >= t.limite_execucoes else EstadoTarefa.AGUARDANDO
        self.registrar_evento(t.id_tarefa, tick_fim, "TERMINO")

    def preparar_inicio_intervalo(self, tick_inicio: int) -> None:
        mensagens: List[str] = []
        for t in self.tcbs:
            if not self.tarefa_valida(t) or t.estado == EstadoTarefa.FINALIZADA:
                continue
            if msg := self._preparar_tarefa(t, tick_inicio):
                mensagens.append(msg)
            if msg_atraso := self._verificar_atraso(t, tick_inicio):
                mensagens.append(msg_atraso)

        resumo = " | ".join(mensagens) if mensagens else "Sem novos ingressos ou reativações."
        log_core("GerenciadorTarefas.preparar_inicio_intervalo", f"(t={tick_inicio}) {resumo}")

    def _preparar_tarefa(self, t: TCB, tick_inicio: int) -> Optional[str]:
        if t.eh_servidor:
            return self._preparar_servidor(t, tick_inicio)

        if t.execucoes_completadas >= t.limite_execucoes:
            t.estado = EstadoTarefa.FINALIZADA
            t.id_cpu_alocada = None
            return None

        rotulo = rotulo_curto_tarefa(t.id_tarefa)
        if t.eh_esporadica:
            if t.estado in (EstadoTarefa.NOVA, EstadoTarefa.AGUARDANDO) and t.indice_evento_atual < len(t.eventos_esporadicos):
                tick_oc = t.instante_ingresso + t.eventos_esporadicos[t.indice_evento_atual]
                if tick_inicio >= tick_oc:
                    t.indice_evento_atual += 1
                    self.ativar_no_ciclo(t, tick_oc, tick_inicio)
                    return f"{rotulo} (esporádica {t.indice_evento_atual}/{len(t.eventos_esporadicos)}) pronta"
            return None

        if t.eh_aperiodica:
            if t.estado == EstadoTarefa.NOVA and tick_inicio >= t.instante_ingresso:
                self.ativar_no_ciclo(t, t.instante_ingresso, tick_inicio)
                return f"{rotulo} (aperiódica) pronta"
            return None

        if t.estado in (EstadoTarefa.NOVA, EstadoTarefa.AGUARDANDO):
            proximo_inicio = t.obter_proximo_inicio()
            if tick_inicio >= proximo_inicio:
                self.ativar_no_ciclo(t, proximo_inicio, tick_inicio)
                return f"{rotulo} ativa (Ciclo {t.execucoes_completadas + 1}/{t.limite_execucoes})"
        return None

    def _preparar_servidor(self, srv: TCB, tick_inicio: int) -> Optional[str]:
        if srv.estado == EstadoTarefa.NOVA:
            if tick_inicio >= srv.instante_ingresso:
                self.ativar_no_ciclo(srv, srv.instante_ingresso, tick_inicio)
                return f"Servidor {srv.id_tarefa} ({srv.tipo_servidor}) ativo (Cap={srv.capacidade_restante})"
            return None

        if srv.estado == EstadoTarefa.SUSPENSA or srv.tipo_servidor == "BS":
            return None

        if srv.tipo_servidor in ("PS", "DS"):
            if tick_inicio >= srv.tick_inicio_ciclo_atual + srv.periodo:
                passos = (tick_inicio - srv.tick_inicio_ciclo_atual) // srv.periodo
                self.ativar_no_ciclo(srv, srv.tick_inicio_ciclo_atual + passos * srv.periodo, tick_inicio)
                return f"Servidor {srv.id_tarefa} recarregado (Cap={srv.capacidade_restante})"
            return None

        vencidas = [(rt, qtd) for rt, qtd in srv.recargas_ss if rt <= tick_inicio]
        if not vencidas:
            return None
        srv.recargas_ss = [(rt, qtd) for rt, qtd in srv.recargas_ss if rt > tick_inicio]
        ganho = sum(qtd for _, qtd in vencidas)
        srv.capacidade_restante = min(srv.duracao, srv.capacidade_restante + ganho)
        srv.tempo_ja_executado = srv.duracao - srv.capacidade_restante
        if srv.capacidade_restante > 0 and (srv.estado == EstadoTarefa.AGUARDANDO or srv.inicio_ativo_ss is None):
            srv.estado = EstadoTarefa.PRONTA
            srv.tick_inicio_ciclo_atual = tick_inicio
            srv.prazo_absoluto_atual = tick_inicio + srv.prazo_relativo
        self.registrar_evento(srv.id_tarefa, tick_inicio, "INGRESSO")
        return f"Servidor {srv.id_tarefa} (SS) recarregou +{ganho} (Cap={srv.capacidade_restante})"

    def _verificar_atraso(self, t: TCB, tick_ref: int) -> Optional[str]:
        if t.eh_servidor or t.prazo_relativo <= 0 or t.sofreu_atraso:
            return None
        if (
            t.estado in (EstadoTarefa.PRONTA, EstadoTarefa.EXECUTANDO, EstadoTarefa.SUSPENSA)
            and tick_ref >= t.prazo_absoluto_atual
            and t.tempo_ja_executado < t.duracao
        ):
            t.sofreu_atraso = True
            self.registrar_evento(t.id_tarefa, tick_ref, "DEADLINE")
            return f"ALERTA: {rotulo_curto_tarefa(t.id_tarefa)} perdeu DeadLine em t={tick_ref}"
        return None

    def _atualizar_prazos_ss_ociosos(self, escalonador: Escalonador, tick_inicio: int, ha_clientes: bool) -> None:
        """Dynamic Sporadic Server: ao sair de ociosidade no EDF (ou após prazo vencido), desloca o deadline para t + D_SS."""
        for srv in self.tcbs:
            if srv.tipo_servidor != "SS" or srv.estado not in (EstadoTarefa.PRONTA, EstadoTarefa.EXECUTANDO):
                continue
            if srv.capacidade_restante <= 0 or srv.inicio_ativo_ss is not None:
                continue
            if (escalonador.algoritmo == "edf" and ha_clientes) or tick_inicio >= srv.prazo_absoluto_atual:
                srv.tick_inicio_ciclo_atual = tick_inicio
                srv.prazo_absoluto_atual = tick_inicio + srv.prazo_relativo

    def montar_fila_cpu(
        self,
        escalonador: Escalonador,
        tick_inicio: int,
        qtde_cpus: int,
        ids_nas_cpus_antes: List[str],
        preservar_ps: bool = False,
    ) -> List[TCB]:
        for t in self.tcbs:
            if t.eh_servidor:
                t.id_tarefa_servida = None

        clientes_aptos = self._clientes_aptos()
        ids_clientes_exec = [t.id_tarefa for t in clientes_aptos if t.estado == EstadoTarefa.EXECUTANDO]
        clientes_ordenados = (
            escalonador.eleger(clientes_aptos, tick_inicio, ids_clientes_exec, registrar_log=False)
            if clientes_aptos
            else []
        )
        fila_clientes = list(clientes_ordenados)

        self._atualizar_prazos_ss_ociosos(escalonador, tick_inicio, bool(fila_clientes))
        candidatos = escalonador.eleger(
            self._candidatos_cpu(), tick_inicio, ids_nas_cpus_antes, registrar_log=False
        )

        fila_efetiva: List[TCB] = []
        vagas = 0
        for cand in candidatos:
            if cand.eh_periodica:
                fila_efetiva.append(cand)
                vagas += 1
            elif vagas < qtde_cpus:
                if fila_clientes:
                    cand.id_tarefa_servida = fila_clientes.pop(0).id_tarefa
                    fila_efetiva.append(cand)
                    vagas += 1
                elif preservar_ps:
                    cand.id_cpu_alocada = None
                    if cand.estado == EstadoTarefa.EXECUTANDO:
                        cand.estado = EstadoTarefa.PRONTA
                else:
                    self._suspender_servidor_sem_carga(cand)
            else:
                cand.id_cpu_alocada = None
                if cand.estado == EstadoTarefa.EXECUTANDO:
                    cand.estado = EstadoTarefa.PRONTA
                if fila_clientes:
                    fila_efetiva.append(cand)

        # Marca sorteio apenas sobre os candidatos efetivos que disputaram as CPUs e servidores ativos
        escalonador.marcar_sorteio_efetivo(fila_efetiva, ids_nas_cpus_antes, vagas=qtde_cpus)
        escalonador.registrar_log_eleicao(fila_efetiva, ids_nas_cpus_antes)
        servidores_eleitos = sum(1 for t in fila_efetiva[:qtde_cpus] if t.eh_servidor)
        escalonador.marcar_sorteio_efetivo(clientes_ordenados, ids_clientes_exec, vagas=servidores_eleitos)
        return fila_efetiva

    @staticmethod
    def _suspender_servidor_sem_carga(srv: TCB) -> None:
        srv.id_cpu_alocada = None
        if srv.tipo_servidor == "PS" and srv.capacidade_restante > 0:
            srv.capacidade_restante = 0
            srv.tempo_ja_executado = srv.duracao
            srv.estado = EstadoTarefa.AGUARDANDO
            log_core("GerenciadorTarefas", f"{srv.id_tarefa} (PS) sem carga -> suspenso até o próximo período.")
        elif srv.estado == EstadoTarefa.EXECUTANDO:
            srv.estado = EstadoTarefa.PRONTA

    def sincronizar_clientes_e_ss(self, cpus: List[CPU], escalonador: Escalonador, tick_inicio: int) -> None:
        em_execucao = [c.tcb_atual for c in cpus if c.tcb_atual is not None]
        ids_eleitos = {t.id_tarefa for t in em_execucao}
        mapa_cliente_cpu: Dict[str, int] = {}

        for srv in self.tcbs:
            if srv.eh_servidor and srv.id_tarefa not in ids_eleitos:
                srv.id_tarefa_servida = None
                srv.id_cpu_alocada = None
                if srv.estado == EstadoTarefa.EXECUTANDO:
                    srv.estado = EstadoTarefa.PRONTA

        for cpu in cpus:
            if cpu.tcb_atual is not None and cpu.tcb_atual.eh_servidor and cpu.tcb_atual.id_tarefa_servida:
                mapa_cliente_cpu[cpu.tcb_atual.id_tarefa_servida] = cpu.id_cpu

        for cliente in self._clientes_aptos():
            cpu_id = mapa_cliente_cpu.get(cliente.id_tarefa)
            if cpu_id is not None and cliente.sorteada_no_tick and cliente.estado != EstadoTarefa.EXECUTANDO:
                self.registrar_evento(cliente.id_tarefa, tick_inicio, "SORTEIO")
            cliente.estado = EstadoTarefa.EXECUTANDO if cpu_id is not None else EstadoTarefa.PRONTA
            cliente.id_cpu_alocada = cpu_id

        for ss in self.tcbs:
            if ss.tipo_servidor != "SS" or ss.estado in (EstadoTarefa.NOVA, EstadoTarefa.FINALIZADA):
                continue
            if ss.capacidade_restante <= 0 or ss.estado == EstadoTarefa.SUSPENSA:
                ss.inicio_ativo_ss = None
                continue
            ativo = ss.id_tarefa in ids_eleitos or (
                len(em_execucao) == len(cpus)
                and all(escalonador.chave_prioridade(t) <= escalonador.chave_prioridade(ss) for t in em_execucao)
            )
            if ativo and ss.inicio_ativo_ss is None:
                ss.inicio_ativo_ss = tick_inicio
            elif not ativo:
                ss.inicio_ativo_ss = None

    def concluir_intervalo_tick(self, cpus: List[CPU], tick_fim: int) -> None:
        tick_inicio = max(0, tick_fim - 1)
        ha_cliente_pronto = any(t.estado == EstadoTarefa.PRONTA for t in self._clientes_aptos())
        for t in self.tcbs:
            if t.eh_servidor and t.estado == EstadoTarefa.PRONTA and not ha_cliente_pronto:
                t.estado_ultimo_intervalo = EstadoTarefa.AGUARDANDO
                t.cpu_ultimo_intervalo = None
            else:
                t.estado_ultimo_intervalo = t.estado
                t.cpu_ultimo_intervalo = t.id_cpu_alocada if t.estado == EstadoTarefa.EXECUTANDO else None
            t.atraso_ultimo_intervalo = t.sofreu_atraso
            t.forcar_execucao_tick = False

        eventos_fim: List[str] = []
        for cpu in cpus:
            tcb_exec = cpu.executar_ciclo()
            if tcb_exec is None:
                continue
            if tcb_exec.eh_servidor:
                if msg := self._concluir_ciclo_servidor(cpu, tcb_exec, tick_inicio, tick_fim):
                    eventos_fim.append(msg)
            elif tcb_exec.tempo_ja_executado >= tcb_exec.duracao:
                self._encerrar_instancia(tcb_exec, tick_fim)
                cpu.liberar()
                eventos_fim.append(
                    f"{rotulo_curto_tarefa(tcb_exec.id_tarefa)} concluiu ciclo ({tcb_exec.execucoes_completadas}/{tcb_exec.limite_execucoes}) na C{cpu.id_cpu}"
                )

        for t in self.tcbs:
            if self.tarefa_valida(t) and (msg_dl := self._verificar_atraso(t, tick_fim)):
                eventos_fim.append(msg_dl)

        if self.todas_finalizadas():
            for srv in self.tcbs:
                if srv.eh_servidor and srv.duracao > 0:
                    srv.estado = EstadoTarefa.FINALIZADA
                    srv.id_cpu_alocada = None
                    srv.id_tarefa_servida = None
            for cpu in cpus:
                cpu.liberar()

        resumo = " | ".join(eventos_fim) if eventos_fim else "Nenhum término ou perda de prazo no fechamento do tick."
        log_core("GerenciadorTarefas.concluir_intervalo_tick", f"(t={tick_fim}) {resumo}")

    def _concluir_ciclo_servidor(self, cpu: CPU, srv: TCB, tick_inicio: int, tick_fim: int) -> Optional[str]:
        cliente = next((t for t in self.tcbs if t.id_tarefa == srv.id_tarefa_servida), None)
        msgs: List[str] = []

        if srv.tipo_servidor != "BS":
            srv.capacidade_restante = max(0, srv.capacidade_restante - 1)
            srv.tempo_ja_executado = srv.duracao - srv.capacidade_restante
        if srv.tipo_servidor == "SS":
            rt = (srv.inicio_ativo_ss if srv.inicio_ativo_ss is not None else tick_inicio) + srv.periodo
            for i, (tick_rec, qtd) in enumerate(srv.recargas_ss):
                if tick_rec == rt:
                    srv.recargas_ss[i] = (rt, qtd + 1)
                    break
            else:
                srv.recargas_ss.append((rt, 1))

        if cliente is not None:
            cliente.tempo_ja_executado += 1
            if cliente.tempo_ja_executado >= cliente.duracao:
                srv.id_tarefa_servida = None
                self._encerrar_instancia(cliente, tick_fim)
                msgs.append(f"{rotulo_curto_tarefa(cliente.id_tarefa)} concluída via {srv.id_tarefa}")

        if srv.tipo_servidor != "BS" and srv.capacidade_restante <= 0:
            if cliente is not None and cliente.estado == EstadoTarefa.EXECUTANDO:
                cliente.estado = EstadoTarefa.PRONTA
                cliente.id_cpu_alocada = None
            srv.id_tarefa_servida = None
            self._encerrar_instancia(srv, tick_fim)
            cpu.liberar()
            msgs.append(f"{srv.id_tarefa} esgotou capacidade")

        return " ; ".join(msgs) if msgs else None

    def _clientes_aptos(self) -> List[TCB]:
        return [
            t for t in self.tcbs
            if self.tarefa_valida(t)
            and (t.eh_aperiodica or t.eh_esporadica)
            and t.estado in (EstadoTarefa.PRONTA, EstadoTarefa.EXECUTANDO)
        ]

    def _candidatos_cpu(self) -> List[TCB]:
        return [
            t for t in self.tcbs
            if self.tarefa_valida(t)
            and t.estado in (EstadoTarefa.PRONTA, EstadoTarefa.EXECUTANDO)
            and (
                (t.eh_periodica and t.execucoes_completadas < t.limite_execucoes)
                or (t.eh_servidor and (t.tipo_servidor == "BS" or t.capacidade_restante > 0))
            )
        ]

    def todas_finalizadas(self) -> bool:
        clientes = [t for t in self.tcbs if self.tarefa_valida(t) and not t.eh_servidor]
        return bool(clientes) and all(t.estado == EstadoTarefa.FINALIZADA for t in clientes)
