# Bloco único de controle de tarefa (Req. A 1.3) e validações de parâmetros temporais.
import re
from dataclasses import dataclass, field
from typing import List, Optional, Tuple
from core.processos.estado_tarefa import EstadoTarefa

PADRAO_ID_SERVIDOR = re.compile(r"^(BS|PS|DS|SS)\d+$", re.IGNORECASE)
PADRAO_PARTES_ID = re.compile(r"\d+|\D+")
PADRAO_COR_HEX = re.compile(r"^[0-9A-Fa-f]{6}$")


def normalizar_id_tarefa(id_tarefa: str) -> str:
    texto = str(id_tarefa).strip().upper()
    if not texto:
        raise ValueError("O identificador (ID) da tarefa não pode ser vazio.")
    return texto


def identificar_tipo_servidor(id_tarefa: str) -> Optional[str]:
    id_norm = str(id_tarefa).strip().upper()
    return id_norm[:2] if PADRAO_ID_SERVIDOR.match(id_norm) else None


def chave_ordenacao_id(id_tarefa: str) -> Tuple[Tuple[int, int | str], ...]:
    partes = PADRAO_PARTES_ID.findall(str(id_tarefa).strip().upper())
    return tuple((0, int(p)) if p.isdigit() else (1, p) for p in partes)


def rotulo_curto_tarefa(id_tarefa: str) -> str:
    id_norm = str(id_tarefa).strip().upper()
    return f"T{id_norm}" if id_norm.isdigit() else id_norm


def interpretar_lista_eventos(lista_eventos: str, periodo: int, id_tarefa: str = "") -> Tuple[int, ...]:
    if periodo >= 0:
        return ()

    texto = lista_eventos.strip().rstrip(";").strip()
    if not texto:
        raise ValueError(
            f"Tarefa esporádica '{id_tarefa}' (período {periodo}): informe os instantes relativos em lista_eventos (ex: 0,10,20)."
        )

    try:
        instantes = [int(p.strip()) for p in partes] if (partes := texto.split(",")) else []
    except ValueError:
        raise ValueError(
            f"Tarefa esporádica '{id_tarefa}': lista_eventos '{lista_eventos}' deve conter apenas inteiros separados por vírgula."
        )

    if any(inst < 0 for inst in instantes):
        raise ValueError(f"Tarefa esporádica '{id_tarefa}': os instantes em lista_eventos não podem ser negativos.")

    periodo_minimo = abs(periodo)
    for ant, prox in zip(instantes, instantes[1:]):
        if prox - ant < periodo_minimo:
            raise ValueError(
                f"Tarefa esporádica '{id_tarefa}': violação do período mínimo ({periodo_minimo}) "
                f"entre os eventos {ant} e {prox} (intervalo = {prox - ant})."
            )

    return tuple(instantes)


@dataclass(frozen=True)
class EventoTarefaTick:
    id_tarefa: str
    tick: int
    tipo: str


@dataclass(frozen=True)
class ParametrosTarefa:
    id_tarefa: str
    cor_hex: str
    instante_ingresso: int
    duracao: int
    periodo: int
    prazo_relativo: int
    lista_eventos: str = ""
    novo_estado: str = "NOVA"
    tempo_ja_executado: int = 0


def validar_parametros_tarefa(params: ParametrosTarefa) -> Tuple[str, str, Tuple[int, ...]]:
    id_norm = normalizar_id_tarefa(params.id_tarefa)
    cor_limpa = params.cor_hex.strip().lstrip("#").upper()

    if not PADRAO_COR_HEX.match(cor_limpa):
        raise ValueError(f"Cor hexadecimal '{cor_limpa}' inválida. Informe 6 dígitos hexadecimais (ex: F0E0D0).")
    if params.instante_ingresso < 0:
        raise ValueError("O instante de ingresso não pode ser negativo.")
    if params.duracao <= 0:
        raise ValueError("A duração da tarefa deve ser maior que zero.")

    tipo_srv = identificar_tipo_servidor(id_norm)
    if tipo_srv is not None and params.periodo <= 0:
        raise ValueError(f"O servidor '{id_norm}' ({tipo_srv}) deve ter período maior que zero.")

    if params.periodo != 0 and params.prazo_relativo <= 0:
        raise ValueError("O prazo (deadline) deve ser maior que zero.")
    if params.periodo == 0 and params.prazo_relativo < 0:
        raise ValueError("O prazo de uma tarefa aperiódica não pode ser negativo.")

    if params.tempo_ja_executado < 0:
        raise ValueError("O tempo já executado não pode ser negativo.")

    estado_alvo = params.novo_estado.strip().upper()
    if estado_alvo in ("PRONTA", "EXECUTANDO", "SUSPENSA") and params.tempo_ja_executado > params.duracao:
        raise ValueError(
            f"O tempo já executado ({params.tempo_ja_executado}) deve estar entre 0 e a duração ({params.duracao})."
        )

    eventos_esp = interpretar_lista_eventos(params.lista_eventos, params.periodo, id_norm)
    return id_norm, cor_limpa, eventos_esp


@dataclass
class TCB:
    id_tarefa: str
    cor_hex: str
    instante_ingresso: int
    duracao: int
    periodo: int
    prazo_relativo: int
    lista_eventos: str = ""

    estado: EstadoTarefa = EstadoTarefa.NOVA
    tempo_ja_executado: int = 0
    tick_inicio_ciclo_atual: int = 0
    prazo_absoluto_atual: int = 0
    id_cpu_alocada: Optional[int] = None
    execucoes_completadas: int = 0
    sofreu_atraso: bool = False
    sorteada_no_tick: bool = False
    forcar_execucao_tick: bool = False

    eventos_esporadicos: Tuple[int, ...] = ()
    indice_evento_atual: int = 0

    tipo_servidor: Optional[str] = None
    capacidade_restante: int = 0
    recargas_ss: List[Tuple[int, int]] = field(default_factory=list)
    inicio_ativo_ss: Optional[int] = None
    id_tarefa_servida: Optional[str] = None

    estado_ultimo_intervalo: Optional[EstadoTarefa] = None
    cpu_ultimo_intervalo: Optional[int] = None
    atraso_ultimo_intervalo: bool = False

    def __post_init__(self) -> None:
        self.id_tarefa = normalizar_id_tarefa(self.id_tarefa)
        self.tipo_servidor = identificar_tipo_servidor(self.id_tarefa)
        if self.periodo < 0 and not self.eventos_esporadicos and self.lista_eventos.strip():
            self.eventos_esporadicos = interpretar_lista_eventos(self.lista_eventos, self.periodo, self.id_tarefa)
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

    @property
    def limite_execucoes(self) -> int:
        if self.eh_servidor:
            return 10**9
        if self.eh_aperiodica:
            return 1
        if self.eh_esporadica:
            return max(1, len(self.eventos_esporadicos))
        return 10

    def obter_proximo_inicio(self) -> int:
        if self.eh_esporadica:
            if self.indice_evento_atual < len(self.eventos_esporadicos):
                return self.instante_ingresso + self.eventos_esporadicos[self.indice_evento_atual]
            return self.tick_inicio_ciclo_atual

        if self.estado == EstadoTarefa.NOVA:
            return self.instante_ingresso

        if self.tipo_servidor == "SS" and self.recargas_ss:
            return min(rt for rt, _ in self.recargas_ss)

        return self.tick_inicio_ciclo_atual + max(0, self.periodo)


def criar_tcb_validado(params: ParametrosTarefa) -> TCB:
    id_norm, cor_limpa, eventos_esp = validar_parametros_tarefa(params)
    return TCB(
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
