# Objetos de transferência imutáveis (DTOs) entre ControladorApp e camada GUI (Passive View).
from dataclasses import dataclass, field
from typing import List, Optional
from core.kernel.tcb import EventoTarefaTick, ParametrosTarefa

DadosEdicaoTarefaDTO = ParametrosTarefa
MarcadorEventoGanttDTO = EventoTarefaTick


@dataclass(frozen=True)
class DadosCabecalhoDTO:
    texto_linha_1: str
    texto_linha_2: str
    pode_avancar: bool
    pode_retroceder: bool
    pode_executar_completo: bool
    algoritmo_atual: str
    quantum_atual: int
    qtde_cpus_atual: int
    proximo_id_sugerido: str
    proxima_cor_sugerida: str = "2ECC71"


@dataclass(frozen=True)
class CardTCBDTO:
    id_tarefa: str
    titulo: str
    cor_indicador: str
    nome_estado: str
    esta_atrasada: bool
    cor_hex: str
    instante_ingresso: int
    duracao: int
    periodo: int
    prazo_relativo: int
    tempo_ja_executado: int
    lista_eventos: str = ""
    linhas_informacao: List[str] = field(default_factory=list)


@dataclass(frozen=True)
class SegmentoGanttDTO:
    id_tarefa: str
    tick_inicio: int
    tick_fim: int
    cor_preenchimento: Optional[str]
    cor_borda: str
    largura_borda: int
    texto: str
    cor_texto: str
    pontilhado: bool = False
    estilo_execucao: str = "PADRAO"


@dataclass(frozen=True)
class DadosGanttDTO:
    max_tick: int
    tarefas_eixo_y: List[str]
    segmentos: List[SegmentoGanttDTO] = field(default_factory=list)
    eventos: List[MarcadorEventoGanttDTO] = field(default_factory=list)
    segmentos_cpus_desligadas: List[SegmentoGanttDTO] = field(default_factory=list)
    resumo_cpus_desligadas: str = ""
