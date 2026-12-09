import re
from dataclasses import dataclass, field
from typing import List, Optional, Tuple
from core.processos.estado_tarefa import EstadoTarefa


PADRAO_ID_SERVIDOR = re.compile(r"^(BS|PS|DS|SS)\d+$", re.IGNORECASE)
PADRAO_PARTES_ID = re.compile(r"\d+|\D+")


def normalizar_id_tarefa(id_tarefa: str) -> str:
    """Normaliza o identificador da tarefa em maiúsculas sem espaços (Requisito 3.3.2)."""
    texto = str(id_tarefa).strip().upper()
    if not texto:
        raise ValueError("O identificador (ID) da tarefa não pode ser vazio.")
    return texto


def identificar_tipo_servidor(id_tarefa: str) -> Optional[str]:
    """
    Identifica se o ID corresponde a um servidor da Etapa B (Requisito 2):
    BSxx (Background), PSxx (Polling), DSxx (Deferrable) ou SSxx (Sporadic).
    """
    id_norm = str(id_tarefa).strip().upper()
    if PADRAO_ID_SERVIDOR.match(id_norm):
        return id_norm[:2]
    return None


def chave_ordenacao_id(id_tarefa: str) -> Tuple[Tuple[int, int | str], ...]:
    """
    Gera chave de ordenação natural para IDs numéricos e alfanuméricos no eixo Y
    (ex: '1' < '2' < '15' e 'A01' < 'A2' < 'A003').
    """
    partes = PADRAO_PARTES_ID.findall(str(id_tarefa).strip().upper())
    return tuple((0, int(p)) if p.isdigit() else (1, p) for p in partes)


def rotulo_curto_tarefa(id_tarefa: str) -> str:
    """Formata o rótulo curto para logs e eixo Y sem duplicar o prefixo 'T'."""
    id_norm = str(id_tarefa).strip().upper()
    return f"T{id_norm}" if id_norm.isdigit() else id_norm


def interpretar_lista_eventos(lista_eventos: str, periodo: int, id_tarefa: str = "") -> Tuple[int, ...]:
    """
    Interpreta e valida a lista de instantes relativos de uma tarefa esporádica (Requisito 1.3).
    Garante que a diferença entre duas ocorrências consecutivas seja >= |periodo|.
    """
    if periodo >= 0:
        return ()

    texto = lista_eventos.strip().rstrip(";").strip()
    if not texto:
        raise ValueError(
            f"Tarefa esporádica '{id_tarefa}' (período {periodo}): o campo lista_eventos "
            "deve informar os instantes relativos das ocorrências (ex: 0,10,20)."
        )

    partes = [p.strip() for p in texto.split(",")]
    try:
        instantes = [int(p) for p in partes]
    except ValueError:
        raise ValueError(
            f"Tarefa esporádica '{id_tarefa}': lista_eventos '{lista_eventos}' deve conter "
            "apenas números inteiros separados por vírgula."
        )

    if any(inst < 0 for inst in instantes):
        raise ValueError(
            f"Tarefa esporádica '{id_tarefa}': os instantes em lista_eventos não podem ser negativos."
        )

    periodo_minimo = abs(periodo)
    for idx in range(len(instantes) - 1):
        intervalo = instantes[idx + 1] - instantes[idx]
        if intervalo < periodo_minimo:
            raise ValueError(
                f"Tarefa esporádica '{id_tarefa}': violação do período mínimo ({periodo_minimo}) "
                f"entre os eventos consecutivos {instantes[idx]} e {instantes[idx + 1]} "
                f"(intervalo = {intervalo})."
            )

    return tuple(instantes)


@dataclass(frozen=True)
class EventoTarefaTick:
    """
    Representa um evento relevante ocorrido em um instante exato (tick) da simulação
    para exibição gráfica no Gráfico de Gantt (Requisitos 2.2, 3.3 e 4.3).
    Tipos suportados: 'INGRESSO', 'TERMINO', 'DEADLINE', 'SORTEIO'.
    """
    id_tarefa: str
    tick: int
    tipo: str


@dataclass(frozen=True)
class ParametrosTarefa:
    """Agrupa os dados de criação ou edição de uma tarefa, evitando listas longas de parâmetros."""
    id_tarefa: str
    cor_hex: str
    instante_ingresso: int
    duracao: int
    periodo: int
    prazo_relativo: int
    lista_eventos: str = ""
    novo_estado: str = "NOVA"
    tempo_ja_executado: int = 0


@dataclass
class TCB:
    """
    Bloco de Controle de Tarefa (Task Control Block — Requisito 1.3 e Maziero Cap. 5, Seção 5.1).
    Estrutura de dados única que armazena todas as informações estáticas e dinâmicas
    de tarefas periódicas, aperiódicas (período == 0), esporádicas (período < 0) e servidores.
    """
    id_tarefa: str
    cor_hex: str
    instante_ingresso: int
    duracao: int
    periodo: int
    prazo_relativo: int
    lista_eventos: str = ""

    # Estado dinâmico mantido pelo Kernel ao longo da simulação
    estado: EstadoTarefa = EstadoTarefa.NOVA
    tempo_ja_executado: int = 0
    tick_inicio_ciclo_atual: int = 0
    prazo_absoluto_atual: int = 0
    id_cpu_alocada: Optional[int] = None
    execucoes_completadas: int = 0
    sofreu_atraso: bool = False
    sorteada_no_tick: bool = False

    # Controle de ocorrências esporádicas (Requisito 1.3)
    eventos_esporadicos: Tuple[int, ...] = ()
    indice_evento_atual: int = 0

    # Controle de servidores BSxx, PSxx, DSxx e SSxx (Requisito 2)
    tipo_servidor: Optional[str] = None
    capacidade_restante: int = 0
    recargas_ss: List[Tuple[int, int]] = field(default_factory=list)
    inicio_ativo_ss: Optional[int] = None
    id_tarefa_servida: Optional[str] = None

    # Registro do estado efetivamente executado durante o último intervalo [tick - 1, tick)
    estado_ultimo_intervalo: Optional[EstadoTarefa] = None
    cpu_ultimo_intervalo: Optional[int] = None
    atraso_ultimo_intervalo: bool = False

    def __post_init__(self) -> None:
        self.id_tarefa = normalizar_id_tarefa(self.id_tarefa)
        self.tipo_servidor = identificar_tipo_servidor(self.id_tarefa)
        if self.periodo < 0 and not self.eventos_esporadicos and self.lista_eventos.strip():
            self.eventos_esporadicos = interpretar_lista_eventos(
                self.lista_eventos, self.periodo, self.id_tarefa
            )
        if self.tick_inicio_ciclo_atual == 0 and self.instante_ingresso > 0:
            self.tick_inicio_ciclo_atual = self.instante_ingresso

    @property
    def eh_servidor(self) -> bool:
        return self.tipo_servidor is not None

    @property
    def eh_periodica(self) -> bool:
        return not self.eh_servidor and self.periodo > 0

    @property
    def eh_aperiodica(self) -> bool:
        return not self.eh_servidor and self.periodo == 0

    @property
    def eh_esporadica(self) -> bool:
        return not self.eh_servidor and self.periodo < 0

    def obter_proximo_inicio(self) -> int:
        """Retorna o tick previsto para a próxima ativação ou reposição de capacidade."""
        if self.eh_esporadica:
            if self.indice_evento_atual < len(self.eventos_esporadicos):
                return self.instante_ingresso + self.eventos_esporadicos[self.indice_evento_atual]
            return self.tick_inicio_ciclo_atual

        if self.tipo_servidor == "SS":
            if self.estado == EstadoTarefa.NOVA:
                return self.instante_ingresso
            if self.recargas_ss:
                return min(rt for rt, _ in self.recargas_ss)
            return self.tick_inicio_ciclo_atual + self.periodo

        if self.execucoes_completadas == 0 and self.estado == EstadoTarefa.NOVA:
            return self.instante_ingresso
        return self.tick_inicio_ciclo_atual + max(0, self.periodo)
