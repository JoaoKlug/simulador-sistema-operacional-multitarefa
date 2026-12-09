import math
from typing import List, Optional, Set, Tuple
from core.kernel.tcb import TCB
from core.processos.estado_tarefa import EstadoTarefa

EPSILON: float = 1e-9


def avaliar_admissao_tarefa(
    tarefas_existentes: List[TCB],
    candidata: TCB,
    algoritmo: str,
    qtde_cpus: int,
) -> Optional[str]:
    if candidata.duracao <= 0:
        return None

    if candidata.eh_servidor and candidata.periodo <= 0:
        return f"Servidor '{candidata.id_tarefa}' bloqueado: servidores devem ter período maior que zero."
    if candidata.prazo_relativo > 0 and candidata.duracao > candidata.prazo_relativo:
        return (
            f"Tarefa '{candidata.id_tarefa}' bloqueada: duração ({candidata.duracao}) "
            f"maior que o prazo relativo ({candidata.prazo_relativo})."
        )
    if candidata.periodo != 0 and candidata.duracao > abs(candidata.periodo):
        return (
            f"Tarefa '{candidata.id_tarefa}' bloqueada: duração ({candidata.duracao}) "
            f"maior que o período ({abs(candidata.periodo)})."
        )

    conjunto = [
        t for t in tarefas_existentes
        if t.duracao > 0 and t.estado != EstadoTarefa.FINALIZADA and t.id_tarefa != candidata.id_tarefa
    ] + [candidata]

    erro_cpu = _validar_nivel_cpu(conjunto, algoritmo, qtde_cpus)
    if erro_cpu:
        return f"Tarefa '{candidata.id_tarefa}' bloqueada: {erro_cpu}"

    return _validar_nivel_servidores(conjunto, candidata, qtde_cpus)


def filtrar_tarefas_escalonaveis(
    candidatos: List[Tuple[int, TCB]],
    algoritmo: str,
    qtde_cpus: int,
) -> Tuple[List[TCB], List[str]]:
    ativos = [(linha, t) for linha, t in candidatos if t.duracao > 0 and t.estado != EstadoTarefa.FINALIZADA]
    ordem = sorted(ativos, key=lambda item: 0 if (item[1].eh_periodica or item[1].eh_servidor) else 1)

    aceitas: List[TCB] = []
    ids_aceitos: Set[str] = set()
    avisos: List[str] = []

    for num_linha, tcb in ordem:
        motivo = avaliar_admissao_tarefa(aceitas, tcb, algoritmo, qtde_cpus)
        if motivo:
            avisos.append(f"Linha {num_linha}: {motivo}" if num_linha > 0 else motivo)
        else:
            aceitas.append(tcb)
            ids_aceitos.add(tcb.id_tarefa)

    preservados = [
        t for _, t in candidatos
        if t.duracao <= 0 or t.estado == EstadoTarefa.FINALIZADA or t.id_tarefa in ids_aceitos
    ]
    return preservados, avisos


def _validar_nivel_cpu(conjunto: List[TCB], algoritmo: str, qtde_cpus: int) -> Optional[str]:
    carga_cpu = [t for t in conjunto if t.eh_periodica or (t.eh_servidor and t.tipo_servidor != "BS")]
    if not carga_cpu:
        return None

    if algoritmo.strip().lower() == "edf":
        u_total = sum(t.duracao / t.periodo for t in carga_cpu)
        if u_total > qtde_cpus + EPSILON:
            return f"utilização EDF na CPU ({u_total:.3f}) excede o limite ({qtde_cpus:.3f})."
        return None

    servidores_ds = [t for t in carga_cpu if t.tipo_servidor == "DS"]
    if servidores_ds:
        u_ds = sum(t.duracao / t.periodo for t in servidores_ds)
        if u_ds > qtde_cpus + EPSILON:
            return f"utilização dos servidores DS ({u_ds:.3f}) excede {qtde_cpus:.3f}."
        outros = [t for t in carga_cpu if t.tipo_servidor != "DS"]
        if not outros:
            return None
        n = len(outros)
        u_outros = sum(t.duracao / t.periodo for t in outros)
        u_ds_norm = u_ds / qtde_cpus
        limite = qtde_cpus * n * (((u_ds_norm + 2.0) / (2.0 * u_ds_norm + 1.0)) ** (1.0 / n) - 1.0)
        if u_outros > limite + EPSILON:
            return f"utilização RM+DS ({u_outros:.3f}) excede o limite ({limite:.3f}) com U_DS={u_ds:.3f}."
        return None

    u_total = sum(t.duracao / t.periodo for t in carga_cpu)
    periodos = sorted(t.periodo for t in carga_cpu)
    harmonicos = all(p % periodos[0] == 0 for p in periodos)
    n = len(carga_cpu)
    limite = float(qtde_cpus) if harmonicos else qtde_cpus * n * (2.0 ** (1.0 / n) - 1.0)
    if u_total > limite + EPSILON:
        return f"utilização RM na CPU ({u_total:.3f}) excede o limite ({limite:.3f}) para n={n}."
    return None


def _validar_nivel_servidores(conjunto: List[TCB], candidata: TCB, qtde_cpus: int) -> Optional[str]:
    servidores = [t for t in conjunto if t.eh_servidor]
    esporadicas = [t for t in conjunto if t.eh_esporadica]
    aperiodicas = [t for t in conjunto if t.eh_aperiodica]

    if (esporadicas or aperiodicas) and not servidores:
        return (
            f"Tarefa '{candidata.id_tarefa}' bloqueada: é necessário ao menos um servidor "
            "(BSxx, PSxx, DSxx ou SSxx) para executar tarefas aperiódicas ou esporádicas."
        )

    if esporadicas:
        u_serv = sum(s.duracao / s.periodo for s in servidores if s.tipo_servidor != "BS")
        u_esp = sum(t.duracao / abs(t.periodo) for t in esporadicas)
        if u_esp > u_serv + EPSILON:
            return (
                f"Tarefa '{candidata.id_tarefa}' bloqueada: utilização esporádica total "
                f"({u_esp:.3f}) excede a capacidade dos servidores ({u_serv:.3f})."
            )

    folga_cpu = qtde_cpus - sum(t.duracao / t.periodo for t in conjunto if t.eh_periodica)
    tem_bs = any(s.tipo_servidor == "BS" for s in servidores)

    for tarefa in aperiodicas:
        if tarefa.prazo_relativo <= 0:
            continue
        densidade = tarefa.duracao / tarefa.prazo_relativo
        if densidade > folga_cpu + EPSILON:
            return (
                f"Tarefa aperiódica '{tarefa.id_tarefa}' bloqueada: demanda C/D ({densidade:.3f}) "
                f"excede a folga disponível após as tarefas periódicas ({folga_cpu:.3f})."
            )
        if not tem_bs:
            cap_janela = sum(math.ceil(tarefa.prazo_relativo / s.periodo) * s.duracao for s in servidores)
            if tarefa.duracao > cap_janela:
                return (
                    f"Tarefa aperiódica '{tarefa.id_tarefa}' bloqueada: duração ({tarefa.duracao}) "
                    f"excede a capacidade dos servidores dentro do prazo ({cap_janela})."
                )
    return None
