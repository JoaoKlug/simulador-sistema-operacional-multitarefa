from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple
from core.sistema_operacional import SistemaOperacional
from core.kernel.tcb import TCB, ParametrosTarefa, chave_ordenacao_id
from core.logger import obter_caminho_log
from simulador.simulador import Simulador
from controlador.dtos import (
    CardTCBDTO,
    DadosCabecalhoDTO,
    DadosEdicaoTarefaDTO,
    DadosGanttDTO,
    MarcadorEventoGanttDTO,
    SegmentoGanttDTO,
)


@dataclass(frozen=True)
class _EstadoIntervaloTarefa:
    """Estrutura auxiliar interna que agrupa o estado visual de uma tarefa em um intervalo [t, t+1)."""
    id_tarefa: str
    estado_nome: str
    cor_hex: str
    id_cpu: Optional[int]
    atraso: bool
    estilo_execucao: str


def _cor_texto_contraste(cor_hex: str) -> str:
    """Escolhe texto branco ou preto conforme a luminância da cor de fundo hexadecimal."""
    limpa = cor_hex.lstrip("#")
    if len(limpa) != 6:
        return "black"
    r, g, b = int(limpa[0:2], 16), int(limpa[2:4], 16), int(limpa[4:6], 16)
    luminancia = 0.299 * r + 0.587 * g + 0.114 * b
    return "black" if luminancia > 140 else "white"


class ControladorApp:
    """
    Controlador / Presenter da Aplicação (Padrão Passive View / MVP).
    Converte o estado do Sistema Operacional em DTOs fortemente tipados (@dataclass).
    """
    NOMES_ALGORITMOS = {
        "rm": "Rate Monotonic",
        "edf": "Earliest DeadLine First",
    }

    def __init__(self) -> None:
        self.simulador: Simulador = Simulador()

    def carregar_arquivo(self, caminho_arquivo: str) -> List[str]:
        return self.simulador.carregar_arquivo(caminho_arquivo)

    def configurar_sistema(self, algoritmo: str, quantum: int, qtde_cpus: int) -> None:
        self.simulador.inicializar_sistema_customizado(
            algoritmo=algoritmo,
            quantum=quantum,
            qtde_cpus=qtde_cpus,
        )

    def adicionar_tarefa(self, dados: DadosEdicaoTarefaDTO) -> None:
        self.simulador.adicionar_tarefa_em_execucao(self._converter_para_parametros(dados))

    def modificar_tarefa(self, dados: DadosEdicaoTarefaDTO) -> None:
        self.simulador.modificar_tarefa_em_execucao(self._converter_para_parametros(dados))

    def remover_tarefa(self, id_tarefa: str) -> None:
        self.simulador.remover_tarefa_em_execucao(id_tarefa)

    @staticmethod
    def _converter_para_parametros(dados: DadosEdicaoTarefaDTO) -> ParametrosTarefa:
        return ParametrosTarefa(
            id_tarefa=dados.id_tarefa,
            cor_hex=dados.cor_hex,
            instante_ingresso=dados.instante_ingresso,
            duracao=dados.duracao,
            periodo=dados.periodo,
            prazo_relativo=dados.prazo_relativo,
            lista_eventos=dados.lista_eventos,
            novo_estado=dados.novo_estado,
            tempo_ja_executado=dados.tempo_ja_executado,
        )

    def avancar_tick(self) -> bool:
        return self.simulador.avancar_tick()

    def retroceder_tick(self) -> bool:
        return self.simulador.retroceder_tick()

    def executar_completo(self) -> bool:
        return self.simulador.executar_completo()

    def tem_simulacao_ativa(self) -> bool:
        return self.simulador.so_atual is not None

    def obter_dados_cabecalho(self) -> DadosCabecalhoDTO:
        so = self.simulador.so_atual
        if not so:
            return self._obter_cabecalho_padrao()

        finalizou = so.finalizado()
        bloqueado_avanco = finalizou or self.simulador.atingiu_limite_ticks()
        pode_retroceder = self.simulador.historico.pode_retroceder()
        ids_num = [int(t.id_tarefa) for t in so.tarefas if t.id_tarefa.isdigit()]
        proximo_id = str(max(ids_num, default=len(so.tarefas)) + 1)

        nome_extenso = self.NOMES_ALGORITMOS.get(so.nome_algoritmo.lower(), so.nome_algoritmo.upper())
        linha_1 = f"Tick Atual: {so.tick_atual}   |   Escalonador: {nome_extenso}"
        linha_2 = f"Processadores: {so.qtde_cpus}   |   Quantum: {so.quantum_global}"

        return DadosCabecalhoDTO(
            texto_info=f"{linha_1} | {linha_2}",
            texto_linha_1=linha_1,
            texto_linha_2=linha_2,
            pode_avancar=not bloqueado_avanco,
            pode_retroceder=pode_retroceder,
            pode_executar_completo=not bloqueado_avanco,
            simulacao_finalizada=finalizou,
            algoritmo_atual=so.nome_algoritmo.upper(),
            quantum_atual=so.quantum_global,
            qtde_cpus_atual=so.qtde_cpus,
            proximo_id_sugerido=proximo_id,
        )

    def _obter_cabecalho_padrao(self) -> DadosCabecalhoDTO:
        nome_extenso = self.NOMES_ALGORITMOS.get(self.simulador.ALGORITMO_PADRAO.lower(), "Rate Monotonic")
        l1 = f"Tick Atual: 0   |   Escalonador: {nome_extenso}"
        l2 = f"Processadores: {self.simulador.QTDE_CPUS_PADRAO}   |   Quantum: {self.simulador.QUANTUM_PADRAO}"
        return DadosCabecalhoDTO(
            texto_info=f"{l1} | {l2}",
            texto_linha_1=l1,
            texto_linha_2=l2,
            pode_avancar=False,
            pode_retroceder=False,
            pode_executar_completo=False,
            simulacao_finalizada=False,
            algoritmo_atual=self.simulador.ALGORITMO_PADRAO.upper(),
            quantum_atual=self.simulador.QUANTUM_PADRAO,
            qtde_cpus_atual=self.simulador.QTDE_CPUS_PADRAO,
            proximo_id_sugerido="1",
        )

    def obter_dados_cards_tcb(self) -> List[CardTCBDTO]:
        so = self.simulador.so_atual
        if not so:
            return []
        ordenadas = sorted(so.tarefas, key=lambda t: chave_ordenacao_id(t.id_tarefa))
        return [self._criar_card_tcb_dto(tcb) for tcb in ordenadas]

    def _criar_card_tcb_dto(self, tcb: TCB) -> CardTCBDTO:
        is_executando = tcb.estado.name == "EXECUTANDO"
        if is_executando:
            cor_indicador = f"#{tcb.cor_hex}"
        elif tcb.estado.name == "SUSPENSA":
            cor_indicador = "black"
        else:
            cor_indicador = "white"

        prefixo = f"Serv. {tcb.id_tarefa}" if tcb.eh_servidor else f"Tarefa {tcb.id_tarefa}"
        titulo = (
            f"{prefixo} · C{tcb.id_cpu_alocada}"
            if is_executando and tcb.id_cpu_alocada is not None
            else prefixo
        )

        if tcb.estado.name == "AGUARDANDO":
            nome_estado_exibicao = f"AGUARDANDO T{tcb.obter_proximo_inicio()}"
        else:
            nome_estado_exibicao = tcb.estado.value

        linhas_info, txt_prog, txt_ciclos = self._montar_linhas_card(tcb, nome_estado_exibicao)

        return CardTCBDTO(
            id_tarefa=tcb.id_tarefa,
            titulo=titulo,
            cor_indicador=cor_indicador,
            nome_estado=nome_estado_exibicao,
            texto_progresso=txt_prog,
            texto_periodo_prazo=f"Período: {tcb.periodo}",
            texto_prazo_absoluto=f"DeadLine Abs.: {tcb.prazo_absoluto_atual}",
            texto_execucoes=txt_ciclos,
            esta_atrasada=tcb.sofreu_atraso,
            cor_hex=tcb.cor_hex,
            instante_ingresso=tcb.instante_ingresso,
            duracao=tcb.duracao,
            periodo=tcb.periodo,
            prazo_relativo=tcb.prazo_relativo,
            tempo_ja_executado=tcb.tempo_ja_executado,
            lista_eventos=tcb.lista_eventos,
            linhas_informacao=linhas_info,
        )

    @staticmethod
    def _montar_linhas_card(tcb: TCB, estado_str: str) -> Tuple[List[str], str, str]:
        if tcb.eh_servidor:
            cap_str = "Livre" if tcb.tipo_servidor == "BS" else f"{tcb.capacidade_restante}/{tcb.duracao}"
            txt_prog = f"Capacidade: {cap_str}"
            txt_ciclos = f"Tipo: Servidor {tcb.tipo_servidor}"
            linhas = [
                f"Estado: {estado_str}",
                txt_ciclos,
                txt_prog,
                f"Ingresso: {tcb.instante_ingresso}",
                f"Período: {tcb.periodo}",
                f"DeadLine Rel.: {tcb.prazo_relativo}",
                f"DeadLine Abs.: {tcb.prazo_absoluto_atual}",
            ]
            return linhas, txt_prog, txt_ciclos

        txt_prog = f"Execução: {tcb.tempo_ja_executado}/{tcb.duracao}"
        if tcb.eh_aperiodica:
            txt_ciclos = f"Ciclos: {tcb.execucoes_completadas}/1"
            linhas = [
                f"Estado: {estado_str}",
                "Tipo: Aperiódica",
                txt_prog,
                txt_ciclos,
                f"Ingresso: {tcb.instante_ingresso}",
                f"DeadLine Rel.: {tcb.prazo_relativo}",
                f"DeadLine Abs.: {tcb.prazo_absoluto_atual}",
            ]
            return linhas, txt_prog, txt_ciclos

        if tcb.eh_esporadica:
            txt_ciclos = f"Eventos: {tcb.execucoes_completadas}/{len(tcb.eventos_esporadicos)}"
            linhas = [
                f"Estado: {estado_str}",
                "Tipo: Esporádica",
                txt_prog,
                txt_ciclos,
                f"Ingresso: {tcb.instante_ingresso}",
                f"Período Mín.: {abs(tcb.periodo)}",
                f"DeadLine Abs.: {tcb.prazo_absoluto_atual}",
            ]
            return linhas, txt_prog, txt_ciclos

        txt_ciclos = f"Ciclos: {tcb.execucoes_completadas}/10"
        linhas = [
            f"Estado: {estado_str}",
            txt_prog,
            txt_ciclos,
            f"Ingresso: {tcb.instante_ingresso}",
            f"Período: {tcb.periodo}",
            f"DeadLine Rel.: {tcb.prazo_relativo}",
            f"DeadLine Abs.: {tcb.prazo_absoluto_atual}",
        ]
        return linhas, txt_prog, txt_ciclos

    def obter_dados_gantt(self, para_exportacao: bool = False) -> DadosGanttDTO:
        estados = self.simulador.obter_todos_estados()
        if not estados:
            return DadosGanttDTO(max_tick=0, tarefas_eixo_y=[], cpus_ids=[])

        so_atual = estados[-1]
        max_tick = so_atual.tick_atual
        mapa_por_tick, tarefas_eixo_y, tick_criacao, cpus_ids, eventos_vistos = self._coletar_historico_gantt(
            estados, max_tick
        )
        segmentos = self._compilar_segmentos_tarefas(
            tarefas_eixo_y, tick_criacao, mapa_por_tick, max_tick, para_exportacao
        )
        segmentos_off = self._compilar_segmentos_cpus_off(mapa_por_tick, max_tick)
        resumo_off = "   |   ".join(f"C{c.id_cpu}: {c.tempo_desligado} ticks" for c in so_atual.cpus)

        return DadosGanttDTO(
            max_tick=max_tick,
            tarefas_eixo_y=tarefas_eixo_y,
            cpus_ids=cpus_ids,
            segmentos=segmentos,
            eventos=eventos_vistos,
            segmentos_cpus_desligadas=segmentos_off,
            resumo_cpus_desligadas=resumo_off,
        )

    def _coletar_historico_gantt(
        self,
        estados: List[SistemaOperacional],
        max_tick: int,
    ) -> Tuple[Dict[int, SistemaOperacional], List[str], Dict[str, int], List[int], List[MarcadorEventoGanttDTO]]:
        so_atual = estados[-1]
        tarefas_eixo_y = sorted(
            (t.id_tarefa for t in so_atual.tarefas),
            key=chave_ordenacao_id,
            reverse=True,
        )
        idx_criacao = self._mapear_indice_criacao_tarefas(estados, tarefas_eixo_y)
        tick_criacao = {tid: estados[idx].tick_atual for tid, idx in idx_criacao.items()}

        mapa_por_tick: Dict[int, SistemaOperacional] = {}
        todas_cpus_ids: set[int] = set()
        eventos_vistos: List[MarcadorEventoGanttDTO] = []

        for idx, est in enumerate(estados):
            if est.tick_atual not in mapa_por_tick:
                mapa_por_tick[est.tick_atual] = est
            todas_cpus_ids.update(c.id_cpu for c in est.cpus)
            self._acumular_eventos_estado(est, idx, idx_criacao, max_tick, eventos_vistos)

        cpus_ids = sorted(list(todas_cpus_ids))
        return mapa_por_tick, tarefas_eixo_y, tick_criacao, cpus_ids, eventos_vistos

    @staticmethod
    def _mapear_indice_criacao_tarefas(
        estados: List[SistemaOperacional],
        tarefas_ativas: List[str],
    ) -> Dict[str, int]:
        idx_criacao: Dict[str, int] = {}
        ultimo_idx = len(estados) - 1
        for tid in tarefas_ativas:
            idx = ultimo_idx
            while idx > 0 and any(t.id_tarefa == tid for t in estados[idx - 1].tarefas):
                idx -= 1
            idx_criacao[tid] = idx
        return idx_criacao

    @staticmethod
    def _acumular_eventos_estado(
        est: SistemaOperacional,
        idx_estado: int,
        idx_criacao: Dict[str, int],
        max_tick: int,
        eventos_vistos: List[MarcadorEventoGanttDTO],
    ) -> None:
        for ev in est.eventos_tick_atual:
            if ev.id_tarefa not in idx_criacao or idx_estado < idx_criacao[ev.id_tarefa]:
                continue
            if ev.tipo == "SORTEIO" and ev.tick >= max_tick:
                continue
            dto_ev = MarcadorEventoGanttDTO(id_tarefa=ev.id_tarefa, tick=ev.tick, tipo=ev.tipo)
            if dto_ev not in eventos_vistos:
                eventos_vistos.append(dto_ev)

    def _compilar_segmentos_tarefas(
        self,
        tarefas_eixo_y: List[str],
        tick_criacao: Dict[str, int],
        mapa_por_tick: Dict[int, SistemaOperacional],
        max_tick: int,
        para_exportacao: bool,
    ) -> List[SegmentoGanttDTO]:
        segmentos: List[SegmentoGanttDTO] = []
        for id_tarefa in tarefas_eixo_y:
            tick_ini = tick_criacao.get(id_tarefa, 0)
            segmentos.extend(
                self._compilar_segmentos_tarefa_individual(
                    id_tarefa, tick_ini, mapa_por_tick, max_tick, para_exportacao
                )
            )
        return segmentos

    @staticmethod
    def _agrupar_intervalos_contiguos(
        amostras: List[Tuple[int, object]],
    ) -> List[Tuple[int, int, Any]]:
        grupos: List[Tuple[int, int, Any]] = []
        for tick, valor in amostras:
            if grupos and grupos[-1][2] == valor and grupos[-1][1] == tick:
                ini, _, val_ant = grupos[-1]
                grupos[-1] = (ini, tick + 1, val_ant)
            else:
                grupos.append((tick, tick + 1, valor))
        return grupos

    def _compilar_segmentos_tarefa_individual(
        self,
        id_tarefa: str,
        tick_inicial: int,
        mapa_por_tick: Dict[int, SistemaOperacional],
        max_tick: int,
        para_exportacao: bool,
    ) -> List[SegmentoGanttDTO]:
        amostras: List[Tuple[int, object]] = []
        for tck in range(max(0, tick_inicial), max_tick):
            info = self._extrair_estado_intervalo_tarefa(id_tarefa, mapa_por_tick.get(tck + 1))
            if info is not None:
                amostras.append((tck, info))

        segmentos: List[SegmentoGanttDTO] = []
        for ini, fim, info in self._agrupar_intervalos_contiguos(amostras):
            seg = self._criar_segmento_tarefa_dto(info, ini, fim, para_exportacao)
            if seg is not None:
                segmentos.append(seg)
        return segmentos

    @staticmethod
    def _extrair_estado_intervalo_tarefa(
        id_tarefa: str,
        est_intervalo: Optional[SistemaOperacional],
    ) -> Optional[_EstadoIntervaloTarefa]:
        if est_intervalo is None:
            return None
        tcb = next((t for t in est_intervalo.tarefas if t.id_tarefa == id_tarefa), None)
        if tcb is None or tcb.estado_ultimo_intervalo is None:
            return None

        est_nome = tcb.estado_ultimo_intervalo.name
        cpu_aloc = tcb.cpu_ultimo_intervalo if est_nome == "EXECUTANDO" else None
        if tcb.eh_servidor:
            estilo = "SERVIDOR"
        elif tcb.eh_aperiodica or tcb.eh_esporadica:
            estilo = "APERIODICA"
        else:
            estilo = "PADRAO"

        return _EstadoIntervaloTarefa(
            id_tarefa=id_tarefa,
            estado_nome=est_nome,
            cor_hex=tcb.cor_hex,
            id_cpu=cpu_aloc,
            atraso=tcb.atraso_ultimo_intervalo,
            estilo_execucao=estilo,
        )

    @staticmethod
    def _criar_segmento_tarefa_dto(
        info: _EstadoIntervaloTarefa,
        tick_inicio: int,
        tick_fim: int,
        para_exportacao: bool,
    ) -> Optional[SegmentoGanttDTO]:
        if info.estado_nome in ("NOVA", "AGUARDANDO", "FINALIZADA") or tick_fim <= tick_inicio:
            return None

        cor_borda = "#D32F2F" if info.atraso else "black"
        largura_borda = 2 if info.atraso else 1
        cor_preenchimento: Optional[str] = None
        pontilhado = False
        texto_interno = ""
        cor_texto = "black"
        estilo_exec = "PADRAO"

        if info.estado_nome == "EXECUTANDO":
            cor_preenchimento = f"#{info.cor_hex}"
            texto_interno = f"C{info.id_cpu}" if info.id_cpu is not None else ""
            cor_texto = _cor_texto_contraste(info.cor_hex)
            estilo_exec = info.estilo_execucao
            if estilo_exec in ("SERVIDOR", "APERIODICA"):
                largura_borda = 2
        elif info.estado_nome == "SUSPENSA":
            cor_preenchimento = "white"
            pontilhado = True
        elif info.estado_nome == "PRONTA":
            cor_preenchimento = None if para_exportacao else "white"

        return SegmentoGanttDTO(
            id_tarefa=info.id_tarefa,
            tick_inicio=tick_inicio,
            tick_fim=tick_fim,
            estado=info.estado_nome,
            cor_preenchimento=cor_preenchimento,
            cor_borda=cor_borda,
            largura_borda=largura_borda,
            texto=texto_interno,
            cor_texto=cor_texto,
            pontilhado=pontilhado,
            estilo_execucao=estilo_exec,
        )

    def _compilar_segmentos_cpus_off(
        self,
        mapa_por_tick: Dict[int, SistemaOperacional],
        max_tick: int,
    ) -> List[SegmentoGanttDTO]:
        amostras: List[Tuple[int, object]] = []
        for tck in range(0, max_tick):
            rotulo = self._obter_rotulo_off_no_tick(mapa_por_tick.get(tck + 1))
            if rotulo:
                amostras.append((tck, rotulo))

        return [
            self._criar_segmento_cpu_off_dto(ini, fim, rotulo)
            for ini, fim, rotulo in self._agrupar_intervalos_contiguos(amostras)
        ]

    def _obter_rotulo_off_no_tick(self, est_intervalo: Optional[SistemaOperacional]) -> str:
        if est_intervalo is None:
            return ""
        ids_desligadas = sorted(c.id_cpu for c in est_intervalo.cpus if c.desligada_no_tick)
        return self._formatar_rotulo_cpus_off(ids_desligadas)

    @staticmethod
    def _criar_segmento_cpu_off_dto(tick_inicio: int, tick_fim: int, rotulo: str) -> SegmentoGanttDTO:
        return SegmentoGanttDTO(
            id_tarefa="0",
            tick_inicio=tick_inicio,
            tick_fim=tick_fim,
            estado="CPU_DESLIGADA",
            cor_preenchimento=None,
            cor_borda="#7F8C8D",
            largura_borda=1,
            texto=rotulo,
            cor_texto="#555555",
            pontilhado=False,
        )

    @staticmethod
    def _formatar_rotulo_cpus_off(ids_off: List[int]) -> str:
        if not ids_off:
            return ""
        if len(ids_off) == 1:
            return f"C{ids_off[0]}"
        if len(ids_off) == 2:
            return f"C{ids_off[0]},C{ids_off[1]}"
        if ids_off == list(range(ids_off[0], ids_off[-1] + 1)):
            return f"C{ids_off[0]}-C{ids_off[-1]}"
        return f"{len(ids_off)}C"

    def obter_caminho_arquivo_log(self) -> str:
        return obter_caminho_log()
