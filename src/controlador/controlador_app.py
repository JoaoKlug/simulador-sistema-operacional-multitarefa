# Controlador MVP: gerencia snapshots de Time-Travel sem truncamento e converte o estado em DTOs.
import copy
from typing import Any, Callable, Dict, List, Optional, Tuple
from core.kernel.tcb import TCB, chave_ordenacao_id
from core.logger import obter_caminho_log
from core.processos.estado_tarefa import EstadoTarefa
from core.sistema_operacional import SistemaOperacional
from controlador.dtos import (
    CardTCBDTO,
    DadosCabecalhoDTO,
    DadosEdicaoTarefaDTO,
    DadosGanttDTO,
    MarcadorEventoGanttDTO,
    SegmentoGanttDTO,
)

PALETA_CORES_SUGERIDAS: Tuple[str, ...] = (
    "2ECC71",
    "3498DB",
    "E67E22",
    "9B59B6",
    "E74C3C",
    "1ABC9C",
    "F39C12",
    "34495E",
    "16A085",
    "D35400",
)


def _cor_texto_contraste(cor_hex: str) -> str:
    limpa = cor_hex.lstrip("#")
    if len(limpa) != 6:
        return "black"
    r, g, b = int(limpa[0:2], 16), int(limpa[2:4], 16), int(limpa[4:6], 16)
    return "black" if (0.299 * r + 0.587 * g + 0.114 * b) > 140 else "white"


def _agrupar_contiguos(amostras: List[Tuple[int, Any]]) -> List[Tuple[int, int, Any]]:
    grupos: List[Tuple[int, int, Any]] = []
    for tick, valor in amostras:
        if grupos and grupos[-1][2] == valor and grupos[-1][1] == tick:
            grupos[-1] = (grupos[-1][0], tick + 1, valor)
        else:
            grupos.append((tick, tick + 1, valor))
    return grupos


class ControladorApp:
    ALGORITMO_PADRAO: str = "rm"
    QUANTUM_PADRAO: int = 0
    QTDE_CPUS_PADRAO: int = 1

    NOMES_ALGORITMOS = {
        "rm": "Rate Monotonic",
        "edf": "Earliest DeadLine First",
    }

    def __init__(self) -> None:
        self.so_atual: Optional[SistemaOperacional] = None
        self.historico: List[SistemaOperacional] = []

    def _executar_com_snapshot(self, acao: Callable[[SistemaOperacional], None]) -> None:
        if self.so_atual is None:
            raise ValueError("Nenhuma simulação ativa no momento.")
        snapshot = copy.deepcopy(self.so_atual)
        try:
            acao(self.so_atual)
        except Exception:
            self.so_atual = snapshot
            raise
        self.historico.append(snapshot)

    def carregar_arquivo(self, caminho_arquivo: str) -> List[str]:
        self.so_atual, avisos = SistemaOperacional.carregar_arquivo(caminho_arquivo)
        self.historico.clear()
        return avisos

    def configurar_sistema(self, algoritmo: str, quantum: int, qtde_cpus: int) -> None:
        if self.so_atual is None:
            self.so_atual = SistemaOperacional(
                qtde_cpus=qtde_cpus,
                algoritmo=algoritmo,
                quantum=quantum,
                tarefas=[TCB("1", "33A1FF", 0, 0, 0, 0)],
            )
            self.historico.clear()
        else:
            self._executar_com_snapshot(lambda so: so.modificar_parametros_sistema(algoritmo, quantum, qtde_cpus))

    def adicionar_tarefa(self, dados: DadosEdicaoTarefaDTO) -> None:
        if self.so_atual is None:
            self.so_atual = SistemaOperacional(
                qtde_cpus=self.QTDE_CPUS_PADRAO,
                algoritmo=self.ALGORITMO_PADRAO,
                quantum=self.QUANTUM_PADRAO,
                tarefas=[],
            )
            self.historico.clear()
        self._executar_com_snapshot(lambda so: so.adicionar_tarefa(dados))

    def modificar_tarefa(self, dados: DadosEdicaoTarefaDTO) -> None:
        self._executar_com_snapshot(lambda so: so.modificar_tarefa(dados))

    def remover_tarefa(self, id_tarefa: str) -> None:
        self._executar_com_snapshot(lambda so: so.remover_tarefa(id_tarefa))

    def avancar_tick(self) -> bool:
        if not self.so_atual or not self.so_atual.tem_tarefas_clientes_validas() or self.so_atual.finalizado():
            return False
        self.historico.append(copy.deepcopy(self.so_atual))
        self.so_atual.executar_tick()
        return True

    def retroceder_tick(self) -> bool:
        if not self.so_atual or not self.historico:
            return False
        self.so_atual = self.historico.pop()
        return True

    def _calcular_teto_execucao_completa(self) -> int:
        if not self.so_atual:
            return 0
        horizonte = self.so_atual.tick_atual
        for t in self.so_atual.tarefas:
            if t.duracao <= 0 or t.eh_servidor or t.estado == EstadoTarefa.FINALIZADA:
                continue
            if t.eh_periodica:
                horizonte = max(horizonte, t.instante_ingresso + (t.limite_execucoes + 2) * t.periodo)
            elif t.eh_esporadica and t.eventos_esporadicos:
                horizonte = max(horizonte, t.instante_ingresso + t.eventos_esporadicos[-1] + t.duracao * 10 + 100)
            else:
                horizonte = max(horizonte, t.instante_ingresso + max(t.duracao, t.prazo_relativo) * 10 + 100)
        soma_dur = sum(t.duracao * min(10, t.limite_execucoes) for t in self.so_atual.tarefas if not t.eh_servidor)
        return max(50_000, horizonte * 2 + soma_dur * 2)

    def executar_completo(self) -> bool:
        if not self.so_atual or not self.so_atual.tem_tarefas_clientes_validas():
            return True
        if any(t.estado == EstadoTarefa.SUSPENSA and not t.eh_servidor and t.duracao > 0 for t in self.so_atual.tarefas):
            return False
        teto = self._calcular_teto_execucao_completa()
        while not self.so_atual.finalizado():
            if self.so_atual.tick_atual >= teto or not self.avancar_tick():
                return False
        return True

    def tem_simulacao_ativa(self) -> bool:
        return self.so_atual is not None

    def obter_caminho_arquivo_log(self) -> str:
        return obter_caminho_log()

    def _sugerir_proxima_cor(self) -> str:
        usadas = {t.cor_hex.upper() for t in self.so_atual.tarefas if t.duracao > 0} if self.so_atual else set()
        for cor in PALETA_CORES_SUGERIDAS:
            if cor not in usadas:
                return cor
        indice = len(usadas) + 1
        return f"{(indice * 97 + 40) % 220:02X}{(indice * 53 + 80) % 220:02X}{(indice * 131 + 120) % 220:02X}"

    def obter_dados_cabecalho(self) -> DadosCabecalhoDTO:
        so = self.so_atual
        algo = so.nome_algoritmo if so else self.ALGORITMO_PADRAO
        tick = so.tick_atual if so else 0
        cpus = so.qtde_cpus if so else self.QTDE_CPUS_PADRAO
        quantum = so.quantum_global if so else self.QUANTUM_PADRAO
        pode_avancar = bool(so and so.tem_tarefas_clientes_validas() and not so.finalizado())
        ids_num = [int(t.id_tarefa) for t in so.tarefas if t.id_tarefa.isdigit()] if so else []
        proximo_id = str(max(ids_num, default=len(so.tarefas) if so else 0) + 1)

        nome_extenso = self.NOMES_ALGORITMOS.get(algo.lower(), algo.upper())
        return DadosCabecalhoDTO(
            texto_linha_1=f"Tick Atual: {tick}   |   Escalonador: {nome_extenso}",
            texto_linha_2=f"Processadores: {cpus}   |   Quantum: {quantum}",
            pode_avancar=pode_avancar,
            pode_retroceder=bool(so and self.historico),
            pode_executar_completo=pode_avancar,
            algoritmo_atual=algo.upper(),
            quantum_atual=quantum,
            qtde_cpus_atual=cpus,
            proximo_id_sugerido=proximo_id,
            proxima_cor_sugerida=self._sugerir_proxima_cor(),
        )

    def obter_dados_cards_tcb(self) -> List[CardTCBDTO]:
        if not self.so_atual:
            return []
        ordenadas = sorted(self.so_atual.tarefas, key=lambda t: chave_ordenacao_id(t.id_tarefa))
        return [self._criar_card_tcb_dto(tcb) for tcb in ordenadas]

    def _criar_card_tcb_dto(self, tcb: TCB) -> CardTCBDTO:
        executando = tcb.estado.name == "EXECUTANDO"
        cor_indicador = f"#{tcb.cor_hex}" if executando else ("black" if tcb.estado.name == "SUSPENSA" else "white")

        prefixo = f"Serv. {tcb.id_tarefa}" if tcb.eh_servidor else f"Tarefa {tcb.id_tarefa}"
        titulo = f"{prefixo} · C{tcb.id_cpu_alocada}" if executando and tcb.id_cpu_alocada is not None else prefixo
        estado_str = f"AGUARDANDO T{tcb.obter_proximo_inicio()}" if tcb.estado.name == "AGUARDANDO" else tcb.estado.value

        return CardTCBDTO(
            id_tarefa=tcb.id_tarefa,
            titulo=titulo,
            cor_indicador=cor_indicador,
            nome_estado=estado_str,
            esta_atrasada=tcb.sofreu_atraso,
            cor_hex=tcb.cor_hex,
            instante_ingresso=tcb.instante_ingresso,
            duracao=tcb.duracao,
            periodo=tcb.periodo,
            prazo_relativo=tcb.prazo_relativo,
            tempo_ja_executado=tcb.tempo_ja_executado,
            lista_eventos=tcb.lista_eventos,
            linhas_informacao=self._montar_linhas_card(tcb, estado_str),
        )

    @staticmethod
    def _montar_linhas_card(tcb: TCB, estado_str: str) -> List[str]:
        if tcb.eh_servidor:
            cap = "Livre" if tcb.tipo_servidor == "BS" else f"{tcb.capacidade_restante}/{tcb.duracao}"
            meio = [
                f"Tipo: Servidor {tcb.tipo_servidor}",
                f"Capacidade: {cap}",
                f"Ingresso: {tcb.instante_ingresso}",
                f"Período: {tcb.periodo}",
                f"DeadLine Rel.: {tcb.prazo_relativo}",
            ]
        elif tcb.eh_aperiodica:
            meio = [
                "Tipo: Aperiódica",
                f"Execução: {tcb.tempo_ja_executado}/{tcb.duracao}",
                f"Ciclos: {tcb.execucoes_completadas}/1",
                f"Ingresso: {tcb.instante_ingresso}",
                f"DeadLine Rel.: {tcb.prazo_relativo}",
            ]
        elif tcb.eh_esporadica:
            meio = [
                "Tipo: Esporádica",
                f"Execução: {tcb.tempo_ja_executado}/{tcb.duracao}",
                f"Eventos: {tcb.execucoes_completadas}/{len(tcb.eventos_esporadicos)}",
                f"Ingresso: {tcb.instante_ingresso}",
                f"Período Mín.: {abs(tcb.periodo)}",
            ]
        else:
            meio = [
                f"Execução: {tcb.tempo_ja_executado}/{tcb.duracao}",
                f"Ciclos: {tcb.execucoes_completadas}/{tcb.limite_execucoes}",
                f"Ingresso: {tcb.instante_ingresso}",
                f"Período: {tcb.periodo}",
                f"DeadLine Rel.: {tcb.prazo_relativo}",
            ]
        return [f"Estado: {estado_str}", *meio, f"DeadLine Abs.: {tcb.prazo_absoluto_atual}"]

    def obter_dados_gantt(self, para_exportacao: bool = False) -> DadosGanttDTO:
        if not self.so_atual:
            return DadosGanttDTO(max_tick=0, tarefas_eixo_y=[])

        estados = [*self.historico, self.so_atual]
        so_atual = estados[-1]
        max_tick = so_atual.tick_atual
        tarefas_eixo_y = sorted((t.id_tarefa for t in so_atual.tarefas), key=chave_ordenacao_id, reverse=True)

        idx_criacao: Dict[str, int] = {}
        for tid in tarefas_eixo_y:
            idx = len(estados) - 1
            while idx > 0 and any(t.id_tarefa == tid for t in estados[idx - 1].tarefas):
                idx -= 1
            idx_criacao[tid] = idx

        mapa_por_tick: Dict[int, SistemaOperacional] = {}
        eventos: List[MarcadorEventoGanttDTO] = []
        for idx, est in enumerate(estados):
            mapa_por_tick.setdefault(est.tick_atual, est)
            for ev in est.eventos_tick_atual:
                if idx >= idx_criacao.get(ev.id_tarefa, len(estados)):
                    if not (ev.tipo == "SORTEIO" and ev.tick >= max_tick) and ev not in eventos:
                        eventos.append(ev)

        segmentos: List[SegmentoGanttDTO] = []
        for tid in tarefas_eixo_y:
            tick_ini = estados[idx_criacao[tid]].tick_atual
            segmentos.extend(self._segmentos_da_tarefa(tid, tick_ini, mapa_por_tick, max_tick, para_exportacao))

        amostras_off = [
            (tck, rotulo)
            for tck in range(max_tick)
            if (rotulo := self._rotulo_cpus_off(mapa_por_tick.get(tck + 1)))
        ]
        segmentos_off = [
            SegmentoGanttDTO(
                id_tarefa="0",
                tick_inicio=ini,
                tick_fim=fim,
                cor_preenchimento=None,
                cor_borda="#7F8C8D",
                largura_borda=1,
                texto=rotulo,
                cor_texto="#555555",
            )
            for ini, fim, rotulo in _agrupar_contiguos(amostras_off)
        ]
        resumo_off = "   |   ".join(f"C{c.id_cpu}: {c.tempo_desligado} ticks" for c in so_atual.cpus)

        return DadosGanttDTO(
            max_tick=max_tick,
            tarefas_eixo_y=tarefas_eixo_y,
            segmentos=segmentos,
            eventos=eventos,
            segmentos_cpus_desligadas=segmentos_off,
            resumo_cpus_desligadas=resumo_off,
        )

    @staticmethod
    def _segmentos_da_tarefa(
        id_tarefa: str,
        tick_inicial: int,
        mapa_por_tick: Dict[int, SistemaOperacional],
        max_tick: int,
        para_exportacao: bool,
    ) -> List[SegmentoGanttDTO]:
        amostras: List[Tuple[int, Tuple[str, str, Optional[int], bool, str]]] = []
        for tck in range(max(0, tick_inicial), max_tick):
            est = mapa_por_tick.get(tck + 1)
            tcb = next((t for t in est.tarefas if t.id_tarefa == id_tarefa), None) if est else None
            if tcb is None or tcb.estado_ultimo_intervalo is None:
                continue
            nome = tcb.estado_ultimo_intervalo.name
            cpu = tcb.cpu_ultimo_intervalo if nome == "EXECUTANDO" else None
            estilo = "SERVIDOR" if tcb.eh_servidor else ("APERIODICA" if (tcb.eh_aperiodica or tcb.eh_esporadica) else "PADRAO")
            amostras.append((tck, (nome, tcb.cor_hex, cpu, tcb.atraso_ultimo_intervalo, estilo)))

        segmentos: List[SegmentoGanttDTO] = []
        for ini, fim, (nome, cor_hex, cpu, atraso, estilo) in _agrupar_contiguos(amostras):
            if nome in ("NOVA", "AGUARDANDO", "FINALIZADA"):
                continue
            cor_borda = "#D32F2F" if atraso else "black"
            largura_borda = 2 if atraso else 1
            if nome == "EXECUTANDO":
                segmentos.append(
                    SegmentoGanttDTO(
                        id_tarefa=id_tarefa,
                        tick_inicio=ini,
                        tick_fim=fim,
                        cor_preenchimento=f"#{cor_hex}",
                        cor_borda=cor_borda,
                        largura_borda=2 if estilo in ("SERVIDOR", "APERIODICA") else largura_borda,
                        texto=f"C{cpu}" if cpu is not None else "",
                        cor_texto=_cor_texto_contraste(cor_hex),
                        estilo_execucao=estilo,
                    )
                )
            elif nome == "SUSPENSA":
                segmentos.append(
                    SegmentoGanttDTO(
                        id_tarefa=id_tarefa,
                        tick_inicio=ini,
                        tick_fim=fim,
                        cor_preenchimento="white",
                        cor_borda=cor_borda,
                        largura_borda=largura_borda,
                        texto="",
                        cor_texto="black",
                        pontilhado=True,
                    )
                )
            elif nome == "PRONTA":
                segmentos.append(
                    SegmentoGanttDTO(
                        id_tarefa=id_tarefa,
                        tick_inicio=ini,
                        tick_fim=fim,
                        cor_preenchimento=None if para_exportacao else "white",
                        cor_borda=cor_borda,
                        largura_borda=largura_borda,
                        texto="",
                        cor_texto="black",
                    )
                )
        return segmentos

    @staticmethod
    def _rotulo_cpus_off(est: Optional[SistemaOperacional]) -> str:
        if est is None:
            return ""
        ids = sorted(c.id_cpu for c in est.cpus if c.desligada_no_tick)
        if not ids:
            return ""
        if len(ids) == 1:
            return f"C{ids[0]}"
        if len(ids) == 2:
            return f"C{ids[0]},C{ids[1]}"
        if ids == list(range(ids[0], ids[-1] + 1)):
            return f"C{ids[0]}-C{ids[-1]}"
        return f"{len(ids)}C"
