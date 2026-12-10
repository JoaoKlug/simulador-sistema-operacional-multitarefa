# Controle de admissão e testes de escalonabilidade para RM, EDF e servidores (Projeto B Req. 3).
import math
from typing import List, Optional, Set, Tuple
from core.kernel.tcb import TCB
from core.processos.estado_tarefa import EstadoTarefa

EPSILON: float = 1e-9


def _janela_efetiva(t: TCB) -> int:
    return min(t.periodo, t.prazo_relativo) if t.prazo_relativo > 0 else t.periodo


def _tempo_resposta_rm(duracao: int, prazo: int, interferentes: List[TCB], qtde_cpus: int) -> int:
    r = duracao
    while r <= prazo:
        interf = sum(
            min(
                r - duracao + 1,
                math.ceil((r + (h.periodo - h.duracao if h.tipo_servidor == "DS" else 0)) / h.periodo) * h.duracao,
            )
            for h in interferentes
        )
        novo_r = duracao + interf // qtde_cpus
        if novo_r == r:
            return r
        r = novo_r
    return r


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

    if erro_cpu := _validar_nivel_cpu(conjunto, algoritmo, qtde_cpus):
        return f"Tarefa '{candidata.id_tarefa}' bloqueada: {erro_cpu}"

    return _validar_nivel_servidores(conjunto, candidata, algoritmo, qtde_cpus)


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


def _validar_dbf_edf(carga_cpu: List[TCB], qtde_cpus: int) -> Optional[str]:
    """Verifica Demand Bound Function quando há Deferrable Server (jitter D-C) ou prazos restritos (D < P)."""
    tem_ds = any(t.tipo_servidor == "DS" for t in carga_cpu)
    tem_restrito = any(0 < t.prazo_relativo < t.periodo for t in carga_cpu)
    if not tem_ds and not tem_restrito:
        return None

    limite_l = min(2000, max(t.periodo for t in carga_cpu) * 10)
    pontos: Set[int] = set()
    for t in carga_cpu:
        base = t.duracao if t.tipo_servidor == "DS" else _janela_efetiva(t)
        k = 0
        while (ponto := base + k * t.periodo) <= limite_l:
            if ponto > 0:
                pontos.add(ponto)
            k += 1

    for l in sorted(pontos):
        demanda = sum(
            ((l - (t.duracao if t.tipo_servidor == "DS" else _janela_efetiva(t))) // t.periodo + 1) * t.duracao
            for t in carga_cpu
            if l >= (t.duracao if t.tipo_servidor == "DS" else _janela_efetiva(t))
        )
        if demanda > qtde_cpus * l:
            return f"demanda EDF acumulada ({demanda}) excede a capacidade ({qtde_cpus * l}) na janela L={l}."
    return None


def _validar_rta_rm(carga_cpu: List[TCB], qtde_cpus: int) -> Optional[str]:
    for t in carga_cpu:
        if not (0 < t.prazo_relativo < t.periodo):
            continue
        hp = [h for h in carga_cpu if h.id_tarefa != t.id_tarefa and h.periodo <= t.periodo]
        r = _tempo_resposta_rm(t.duracao, t.prazo_relativo, hp, qtde_cpus)
        if r > t.prazo_relativo:
            return f"tempo de resposta RM ({r}) excede o prazo relativo ({t.prazo_relativo}) de '{t.id_tarefa}'."
    return None


def _validar_nivel_cpu(conjunto: List[TCB], algoritmo: str, qtde_cpus: int) -> Optional[str]:
    carga_cpu = [t for t in conjunto if t.eh_periodica or (t.eh_servidor and t.tipo_servidor != "BS")]
    if not carga_cpu:
        return None

    densidades = [t.duracao / _janela_efetiva(t) for t in carga_cpu]
    u_total = sum(densidades)
    u_max = max(densidades)
    teto_multicore = qtde_cpus - (qtde_cpus - 1) * u_max

    if algoritmo.strip().lower() == "edf":
        if u_total > teto_multicore + EPSILON:
            return f"utilização/densidade EDF na CPU ({u_total:.3f}) excede o limite ({teto_multicore:.3f})."
        return _validar_dbf_edf(carga_cpu, qtde_cpus)

    servidores_ds = [t for t in carga_cpu if t.tipo_servidor == "DS"]
    if servidores_ds:
        u_ds = sum(t.duracao / _janela_efetiva(t) for t in servidores_ds)
        if u_ds > qtde_cpus + EPSILON:
            return f"utilização dos servidores DS ({u_ds:.3f}) excede {qtde_cpus:.3f}."
        outros = [t for t in carga_cpu if t.tipo_servidor != "DS"]
        if outros:
            n = len(outros)
            u_outros = sum(t.duracao / _janela_efetiva(t) for t in outros)
            u_ds_norm = u_ds / qtde_cpus
            limite_ds = qtde_cpus * n * (((u_ds_norm + 2.0) / (2.0 * u_ds_norm + 1.0)) ** (1.0 / n) - 1.0)
            if u_outros > limite_ds + EPSILON or u_total > teto_multicore + EPSILON:
                limite_efetivo = min(limite_ds, max(0.0, teto_multicore - u_ds))
                return f"utilização RM+DS ({u_outros:.3f}) excede o limite ({limite_efetivo:.3f}) com U_DS={u_ds:.3f}."
        return _validar_rta_rm(carga_cpu, qtde_cpus)

    periodos = sorted(t.periodo for t in carga_cpu)
    prazos_integrais = all(t.prazo_relativo >= t.periodo for t in carga_cpu)
    harmonicos = prazos_integrais and all(p2 % p1 == 0 for p1, p2 in zip(periodos, periodos[1:]))
    n = len(carga_cpu)
    limite_rm = float(qtde_cpus) if harmonicos else qtde_cpus * n * (2.0 ** (1.0 / n) - 1.0)
    limite = min(limite_rm, teto_multicore)
    if u_total > limite + EPSILON:
        return f"utilização RM na CPU ({u_total:.3f}) excede o limite ({limite:.3f}) para n={n}."
    return _validar_rta_rm(carga_cpu, qtde_cpus)


def _trabalho_periodico_janela(periodicas: List[TCB], ini_prazo: int, fim_prazo: int) -> int:
    total = 0
    for p in periodicas:
        if p.instante_ingresso >= fim_prazo:
            continue
        k = max(0, (ini_prazo - p.instante_ingresso) // p.periodo)
        while (rk := p.instante_ingresso + k * p.periodo) < fim_prazo:
            if rk < ini_prazo:
                total += max(0, p.duracao - (ini_prazo - rk))
            else:
                total += min(p.duracao, fim_prazo - rk)
            k += 1
    return total


def _superiores_ao_servidor(srv: TCB, tick_ref: int, conjunto: List[TCB], algoritmo: str) -> List[TCB]:
    eh_rm = algoritmo.strip().lower() == "rm"
    chave_srv = (
        (srv.periodo, tick_ref + srv.prazo_relativo, srv.instante_ingresso, srv.duracao)
        if eh_rm
        else (tick_ref + srv.prazo_relativo, srv.instante_ingresso, srv.duracao)
    )
    return [
        t for t in conjunto
        if t.id_tarefa != srv.id_tarefa
        and (t.eh_periodica or (t.eh_servidor and t.tipo_servidor != "BS"))
        and (
            (t.periodo, tick_ref + t.prazo_relativo, t.instante_ingresso, t.duracao) <= chave_srv
            if eh_rm
            else (tick_ref + t.prazo_relativo, t.instante_ingresso, t.duracao) <= chave_srv
        )
    ]


def _capacidade_ps_residual(
    ps: TCB,
    tick_poll: int,
    ini_prazo: int,
    fim_prazo: int,
    conjunto: List[TCB],
    algoritmo: str,
    qtde_cpus: int,
) -> int:
    trab_clientes = sum(
        c.duracao for c in conjunto if c.eh_aperiodica and tick_poll <= c.instante_ingresso < ini_prazo
    ) + sum(
        c.duracao * sum(1 for ev in c.eventos_esporadicos if tick_poll <= c.instante_ingresso + ev < ini_prazo)
        for c in conjunto
        if c.eh_esporadica
    )
    if trab_clientes >= ps.duracao:
        return 0

    superiores = _superiores_ao_servidor(ps, tick_poll, conjunto, algoritmo)
    ocupacao = _trabalho_periodico_janela(superiores, tick_poll, ini_prazo)
    if ocupacao + trab_clientes < qtde_cpus * (ini_prazo - tick_poll):
        return 0
    livre_pos = max(0, qtde_cpus * (fim_prazo - ini_prazo) - _trabalho_periodico_janela(superiores, ini_prazo, fim_prazo))
    return min(ps.duracao - trab_clientes, livre_pos)


def _capacidade_servidor_janela(
    s: TCB,
    ini_prazo: int,
    fim_prazo: int,
    conjunto: List[TCB],
    algoritmo: str,
    qtde_cpus: int,
) -> int:
    if s.tipo_servidor != "PS":
        ini_s = max(ini_prazo, s.instante_ingresso)
        janela = fim_prazo - ini_s
        if janela <= 0:
            return 0
        superiores = _superiores_ao_servidor(s, ini_s, conjunto, algoritmo)
        livre = max(0, qtde_cpus * janela - _trabalho_periodico_janela(superiores, ini_s, fim_prazo))
        return min(livre, math.ceil(janela / s.periodo) * s.duracao)

    cap = 0
    k = max(0, (ini_prazo - s.instante_ingresso) // s.periodo)
    while (tk := s.instante_ingresso + k * s.periodo) < fim_prazo:
        if tk >= ini_prazo:
            superiores = _superiores_ao_servidor(s, tk, conjunto, algoritmo)
            livre = max(0, qtde_cpus * (fim_prazo - tk) - _trabalho_periodico_janela(superiores, tk, fim_prazo))
            cap += min(s.duracao, livre)
        else:
            cap += _capacidade_ps_residual(s, tk, ini_prazo, fim_prazo, conjunto, algoritmo, qtde_cpus)
        k += 1
    return cap


def _coletar_janelas_clientes(aperiodicas: List[TCB], esporadicas: List[TCB]) -> List[Tuple[TCB, int, int]]:
    janelas: List[Tuple[TCB, int, int]] = []
    for a in aperiodicas:
        if a.prazo_relativo > 0:
            janelas.append((a, a.instante_ingresso, a.instante_ingresso + a.prazo_relativo))
    for e in esporadicas:
        if e.prazo_relativo > 0:
            for ev in e.eventos_esporadicos:
                ini = e.instante_ingresso + ev
                janelas.append((e, ini, ini + e.prazo_relativo))
    return janelas


def _validar_janelas_clientes(
    conjunto: List[TCB],
    servidores: List[TCB],
    periodicas: List[TCB],
    aperiodicas: List[TCB],
    esporadicas: List[TCB],
    algoritmo: str,
    qtde_cpus: int,
) -> Optional[str]:
    eh_rm = algoritmo.strip().lower() == "rm"
    folga_cpu = qtde_cpus - sum(t.duracao / _janela_efetiva(t) for t in periodicas)
    for tarefa in aperiodicas:
        if tarefa.prazo_relativo <= 0:
            continue
        densidade = tarefa.duracao / tarefa.prazo_relativo
        if densidade > folga_cpu + EPSILON:
            return (
                f"Tarefa aperiódica '{tarefa.id_tarefa}' bloqueada: demanda C/D ({densidade:.3f}) "
                f"excede a folga disponível após as tarefas periódicas ({folga_cpu:.3f})."
            )

    max_p_srv = max((s.periodo for s in servidores if s.tipo_servidor != "BS"), default=0)
    livres = [a for a in aperiodicas if a.prazo_relativo <= 0]
    janelas = _coletar_janelas_clientes(aperiodicas, esporadicas)
    for alvo, ini_alvo, fim_alvo in janelas:
        competidoras: List[Tuple[int, int, int]] = []
        for c, c_ini, c_fim in janelas:
            if c_ini >= fim_alvo:
                continue
            if c_fim <= fim_alvo or (eh_rm and c.eh_esporadica and alvo.eh_aperiodica):
                competidoras.append((c.duracao, c_ini, c_fim))
            elif c_ini < ini_alvo:
                competidoras.append((min(c.duracao, ini_alvo - c_ini), c_ini, max(c_fim, c_ini + max_p_srv)))
        for b in livres:
            if b.instante_ingresso < ini_alvo:
                consumo_previo = min(b.duracao, ini_alvo - b.instante_ingresso)
                competidoras.append((consumo_previo, b.instante_ingresso, b.instante_ingresso + max_p_srv))

        inicios_teste = sorted({ini_alvo, *(c_ini for _, c_ini, _ in competidoras if c_ini <= ini_alvo)})
        servidores_ativos = [s for s in servidores if s.instante_ingresso < fim_alvo]
        srvs_gar = [s for s in servidores_ativos if s.tipo_servidor != "BS"]
        tem_bs = any(s.tipo_servidor == "BS" for s in servidores_ativos)

        for ini_efetivo in inicios_teste:
            demanda = sum(dur for dur, c_ini, c_fim in competidoras if c_ini >= ini_efetivo and c_fim > ini_efetivo)
            cap_garantida = sum(
                _capacidade_servidor_janela(s, ini_efetivo, fim_alvo, conjunto, algoritmo, qtde_cpus) for s in srvs_gar
            )
            if tem_bs:
                per_interf = periodicas
            elif eh_rm and srvs_gar:
                max_p_gar = max(s.periodo for s in srvs_gar)
                per_interf = [p for p in periodicas if p.periodo <= max_p_gar]
            else:
                per_interf = [
                    p for p in periodicas
                    if p.instante_ingresso + _janela_efetiva(p) <= fim_alvo or p.periodo <= (fim_alvo - ini_efetivo)
                ]

            teto_cpu = max(
                0, qtde_cpus * (fim_alvo - ini_efetivo) - _trabalho_periodico_janela(per_interf, ini_efetivo, fim_alvo)
            )
            cap_janela = max(min(cap_garantida, teto_cpu), teto_cpu) if tem_bs else min(cap_garantida, teto_cpu)

            if demanda > cap_janela:
                tipo_txt = "aperiódica" if alvo.eh_aperiodica else "esporádica"
                return (
                    f"Tarefa {tipo_txt} '{alvo.id_tarefa}' bloqueada: demanda acumulada na janela "
                    f"({demanda}) excede a capacidade disponível até o prazo ({cap_janela})."
                )
    return None


def _validar_nivel_servidores(
    conjunto: List[TCB],
    candidata: TCB,
    algoritmo: str,
    qtde_cpus: int,
) -> Optional[str]:
    servidores = [t for t in conjunto if t.eh_servidor]
    esporadicas = [t for t in conjunto if t.eh_esporadica]
    aperiodicas = [t for t in conjunto if t.eh_aperiodica]

    if (esporadicas or aperiodicas) and not servidores:
        return (
            f"Tarefa '{candidata.id_tarefa}' bloqueada: é necessário ao menos um servidor "
            "(BSxx, PSxx, DSxx ou SSxx) para executar tarefas aperiódicas ou esporádicas."
        )

    srvs_garantidos = [s for s in servidores if s.tipo_servidor != "BS"]
    if esporadicas:
        u_serv = sum(s.duracao / s.periodo for s in srvs_garantidos)
        u_esp = sum(t.duracao / abs(t.periodo) for t in esporadicas)
        if u_esp > u_serv + EPSILON:
            return (
                f"Tarefa '{candidata.id_tarefa}' bloqueada: utilização esporádica total "
                f"({u_esp:.3f}) excede a capacidade dos servidores ({u_serv:.3f})."
            )
        if srvs_garantidos and algoritmo.strip().lower() == "rm":
            s_top = min(srvs_garantidos, key=lambda s: s.periodo)
            hp_srv = [p for p in conjunto if p.eh_periodica and p.periodo <= s_top.periodo]
            for e in esporadicas:
                if e.prazo_relativo <= 0:
                    continue
                ciclos_extras = max(0, math.ceil(e.duracao / s_top.duracao) - 1)
                r_esp = _tempo_resposta_rm(e.duracao, e.prazo_relativo, hp_srv, qtde_cpus) + ciclos_extras * (
                    s_top.periodo - s_top.duracao
                )
                if r_esp > e.prazo_relativo:
                    return (
                        f"Tarefa '{candidata.id_tarefa}' bloqueada: tempo de resposta da esporádica "
                        f"'{e.id_tarefa}' ({r_esp}) excede o prazo ({e.prazo_relativo})."
                    )

    periodicas = [t for t in conjunto if t.eh_periodica]
    return _validar_janelas_clientes(conjunto, servidores, periodicas, aperiodicas, esporadicas, algoritmo, qtde_cpus)
