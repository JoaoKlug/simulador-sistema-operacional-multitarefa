import os
import re
from dataclasses import dataclass, field
from typing import List, Set, Tuple
from core.kernel.escalonabilidade import avaliar_admissao_tarefa
from core.kernel.tcb import (
    TCB,
    ParametrosTarefa,
    identificar_tipo_servidor,
    interpretar_lista_eventos,
    normalizar_id_tarefa,
)


@dataclass(frozen=True)
class ConfiguracaoSimulacao:
    """Estrutura imutável resultante da leitura e validação do arquivo de configuração."""
    algoritmo: str
    quantum: int
    qtde_cpus: int
    tcbs: List[TCB]
    avisos: List[str] = field(default_factory=list)


class LeitorConfiguracao:
    """
    Parser e validador do arquivo de configuração em formato texto simples (.txt).
    Suporta tarefas periódicas (período > 0), aperiódicas (período == 0),
    esporádicas (período < 0 + lista_eventos), servidores (BSxx, PSxx, DSxx, SSxx)
    e bloqueio individual de tarefas não escalonáveis (Requisitos 1, 2 e 3 da Etapa B).
    """
    PADRAO_COR_HEX = re.compile(r"^[0-9A-Fa-f]{6}$")

    @classmethod
    def ler_arquivo(cls, caminho_arquivo: str) -> ConfiguracaoSimulacao:
        """Lê, valida e filtra as tarefas escalonáveis de um arquivo .txt."""
        linhas_uteis = cls._ler_linhas_uteis(caminho_arquivo)
        num_linha_1, texto_linha_1 = linhas_uteis[0]
        algoritmo, quantum, qtde_cpus = cls._interpretar_parametros_sistema(num_linha_1, texto_linha_1)

        candidatos: List[Tuple[int, TCB]] = []
        ids_vistos: Set[str] = set()

        for num_linha, texto_linha in linhas_uteis[1:]:
            tcb = cls._interpretar_linha_tarefa(num_linha, texto_linha, ids_vistos)
            candidatos.append((num_linha, tcb))

        avisos: List[str] = []
        tcbs_aceitos = cls._filtrar_tarefas_escalonaveis(candidatos, algoritmo, qtde_cpus, avisos)

        if not tcbs_aceitos:
            detalhe = f" Motivos: {' | '.join(avisos)}" if avisos else ""
            raise ValueError(
                f"Nenhuma tarefa escalonável válida restou após o carregamento do arquivo.{detalhe}"
            )

        return ConfiguracaoSimulacao(
            algoritmo=algoritmo,
            quantum=quantum,
            qtde_cpus=qtde_cpus,
            tcbs=tcbs_aceitos,
            avisos=avisos,
        )

    @classmethod
    def _filtrar_tarefas_escalonaveis(
        cls,
        candidatos: List[Tuple[int, TCB]],
        algoritmo: str,
        qtde_cpus: int,
        avisos: List[str],
    ) -> List[TCB]:
        """Avalia primeiro periódicas e servidores, depois esporádicas e aperiódicas, bloqueando apenas as inválidas."""
        ordem_avaliacao = sorted(
            candidatos,
            key=lambda item: 0 if (item[1].eh_periodica or item[1].eh_servidor) else 1,
        )
        aceitas: List[TCB] = []
        ids_aceitos: Set[str] = set()

        for num_linha, tcb in ordem_avaliacao:
            motivo = avaliar_admissao_tarefa(aceitas, tcb, algoritmo, qtde_cpus)
            if motivo:
                avisos.append(f"Linha {num_linha}: {motivo}")
            else:
                aceitas.append(tcb)
                ids_aceitos.add(tcb.id_tarefa)

        return [tcb for _, tcb in candidatos if tcb.id_tarefa in ids_aceitos]

    @classmethod
    def _ler_linhas_uteis(cls, caminho_arquivo: str) -> List[Tuple[int, str]]:
        if not os.path.exists(caminho_arquivo):
            raise FileNotFoundError(f"Arquivo de configuração não encontrado: {caminho_arquivo}")

        try:
            with open(caminho_arquivo, "r", encoding="utf-8") as f:
                linhas_brutas = f.readlines()
        except Exception as e:
            raise ValueError(f"Não foi possível ler o arquivo de configuração: {e}")

        linhas_uteis: List[Tuple[int, str]] = []
        for idx, linha in enumerate(linhas_brutas, start=1):
            limpa = linha.strip().replace(" ", "").replace("\t", "").rstrip(";")
            if limpa:
                linhas_uteis.append((idx, limpa))

        if len(linhas_uteis) < 2:
            raise ValueError(
                "Erro no arquivo de configuração: o arquivo deve possuir pelo menos 2 linhas válidas "
                "(1ª linha com parâmetros do sistema e ao menos 1 linha de tarefa)."
            )
        return linhas_uteis

    @classmethod
    def _interpretar_parametros_sistema(cls, num_linha: int, texto_linha: str) -> Tuple[str, int, int]:
        campos = texto_linha.split(";")
        if len(campos) != 3:
            raise ValueError(
                f"Erro na linha {num_linha} ('{texto_linha}'): formato esperado é "
                "'algoritmo_escalonamento;quantum;qtde_cpus'."
            )

        algoritmo = campos[0].lower()
        if algoritmo not in ("rm", "edf"):
            raise ValueError(
                f"Erro na linha {num_linha}: algoritmo '{campos[0]}' não suportado. Utilize 'RM' ou 'EDF'."
            )

        try:
            quantum = int(campos[1])
            qtde_cpus = int(campos[2])
        except ValueError:
            raise ValueError(
                f"Erro na linha {num_linha}: quantum e quantidade de CPUs devem ser números inteiros."
            )

        if quantum < 0:
            raise ValueError(f"Erro na linha {num_linha}: o quantum ({quantum}) não pode ser negativo.")
        if qtde_cpus < 1:
            raise ValueError(
                f"Erro na linha {num_linha}: a quantidade de processadores ({qtde_cpus}) deve ser no mínimo 1."
            )
        return algoritmo, quantum, qtde_cpus

    @classmethod
    def _interpretar_linha_tarefa(
        cls,
        num_linha: int,
        texto_linha: str,
        ids_vistos: Set[str],
    ) -> TCB:
        campos = texto_linha.split(";")
        if len(campos) < 6:
            raise ValueError(
                f"Erro na linha {num_linha} ('{texto_linha}'): esperado no mínimo 6 campos "
                "'id;cor;ingresso;duracao;periodo;prazo[;lista_eventos]'."
            )

        id_norm = normalizar_id_tarefa(campos[0])
        lista_eventos = ";".join(campos[6:]) if len(campos) >= 7 else ""

        try:
            params = ParametrosTarefa(
                id_tarefa=id_norm,
                cor_hex=campos[1].upper().lstrip("#"),
                instante_ingresso=int(campos[2]),
                duracao=int(campos[3]),
                periodo=int(campos[4]),
                prazo_relativo=int(campos[5]),
                lista_eventos=lista_eventos,
            )
        except ValueError:
            raise ValueError(
                f"Erro na linha {num_linha} ('{texto_linha}'): os campos ingresso, duracao, "
                "periodo e prazo devem ser números inteiros válidos."
            )

        eventos_esp = cls._validar_campos_tarefa(num_linha, params, ids_vistos)
        ids_vistos.add(params.id_tarefa)

        return TCB(
            id_tarefa=params.id_tarefa,
            cor_hex=params.cor_hex,
            instante_ingresso=params.instante_ingresso,
            duracao=params.duracao,
            periodo=params.periodo,
            prazo_relativo=params.prazo_relativo,
            lista_eventos=lista_eventos,
            eventos_esporadicos=eventos_esp,
        )

    @classmethod
    def _validar_campos_tarefa(
        cls,
        num_linha: int,
        params: ParametrosTarefa,
        ids_vistos: Set[str],
    ) -> Tuple[int, ...]:
        if params.id_tarefa in ids_vistos:
            raise ValueError(f"Erro na linha {num_linha}: o ID de tarefa '{params.id_tarefa}' está duplicado no arquivo.")
        if not cls.PADRAO_COR_HEX.match(params.cor_hex):
            raise ValueError(
                f"Erro na linha {num_linha}: a cor '{params.cor_hex}' da tarefa '{params.id_tarefa}' deve estar em "
                "formato RGB Hexadecimal de 6 dígitos (ex: F0E0D0)."
            )
        if params.instante_ingresso < 0:
            raise ValueError(
                f"Erro na linha {num_linha}: o instante de ingresso ({params.instante_ingresso}) da tarefa "
                f"'{params.id_tarefa}' não pode ser negativo."
            )
        if params.duracao <= 0:
            raise ValueError(
                f"Erro na linha {num_linha}: a duração ({params.duracao}) da tarefa '{params.id_tarefa}' "
                "deve ser maior que zero."
            )

        tipo_srv = identificar_tipo_servidor(params.id_tarefa)
        if tipo_srv is not None and params.periodo <= 0:
            raise ValueError(
                f"Erro na linha {num_linha}: o servidor '{params.id_tarefa}' ({tipo_srv}) deve ter período > 0."
            )

        if params.periodo != 0 and params.prazo_relativo <= 0:
            raise ValueError(
                f"Erro na linha {num_linha}: o prazo/deadline ({params.prazo_relativo}) da tarefa "
                f"'{params.id_tarefa}' deve ser maior que zero."
            )
        if params.periodo == 0 and params.prazo_relativo < 0:
            raise ValueError(
                f"Erro na linha {num_linha}: o prazo ({params.prazo_relativo}) da tarefa aperiódica "
                f"'{params.id_tarefa}' não pode ser negativo."
            )

        try:
            return interpretar_lista_eventos(params.lista_eventos, params.periodo, params.id_tarefa)
        except ValueError as erro_ev:
            raise ValueError(f"Erro na linha {num_linha}: {erro_ev}")
