import os
import sys
import tempfile
import unittest

RAIZ_PROJETO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
SRC_DIR = os.path.join(RAIZ_PROJETO, "src")
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

from controlador.controlador_app import ControladorApp
from controlador.dtos import DadosEdicaoTarefaDTO
from core.kernel.tcb import TCB
from core.processos.estado_tarefa import EstadoTarefa
from core.sistema_operacional import SistemaOperacional
from gui.desenhista_gantt import DesenhistaGantt
from simulador.gerenciador_historico import GerenciadorHistorico
from simulador.leitor_configuracao import LeitorConfiguracao
from simulador.simulador import Simulador


class TestEtapaB(unittest.TestCase):
    """Testes automatizados dos Requisitos 1, 2, 3 e 4 da Etapa B e proteção da pilha_passado."""

    def test_caso_teste_exemplo_oficial(self) -> None:
        """Verifica carregamento, filtragem de escalonabilidade, execução e Gantt no caso oficial."""
        caminho = os.path.join(RAIZ_PROJETO, "exemplos", "caso-teste-rt-b-exemplo.txt")
        ctrl = ControladorApp()
        avisos = ctrl.carregar_arquivo(caminho)

        # A2 (C=5, D=5) e ESP02 (U_esp = 0.2 + 0.333 > U_serv = 0.4) devem ser bloqueadas individualmente
        self.assertEqual(len(avisos), 2)
        texto_avisos = " ".join(avisos)
        self.assertIn("A2", texto_avisos)
        self.assertIn("ESP02", texto_avisos)

        so = ctrl.simulador.so_atual
        assert so is not None
        ids_aceitos = [t.id_tarefa for t in so.tarefas]
        self.assertEqual(ids_aceitos, ["T01", "T02", "SS1", "PS02", "A01", "A003", "15"])

        # Requisito 1.2 e 1.3: período guardado no TCB (0 para aperiódica, negativo para esporádica)
        mapa = {t.id_tarefa: t for t in so.tarefas}
        self.assertEqual(mapa["A01"].periodo, 0)
        self.assertEqual(mapa["15"].periodo, -10)
        self.assertEqual(mapa["15"].eventos_esporadicos, (0, 11, 21, 47))

        concluiu = ctrl.executar_completo()
        self.assertTrue(concluiu)
        so_final = ctrl.simulador.so_atual
        assert so_final is not None
        self.assertTrue(so_final.finalizado())

        mapa_fim = {t.id_tarefa: t for t in so_final.tarefas}
        self.assertEqual(mapa_fim["T01"].execucoes_completadas, 10)
        self.assertEqual(mapa_fim["T02"].execucoes_completadas, 10)
        self.assertEqual(mapa_fim["A01"].execucoes_completadas, 1)
        self.assertEqual(mapa_fim["A003"].execucoes_completadas, 1)
        self.assertEqual(mapa_fim["15"].execucoes_completadas, 4)

        # Requisito 1.1: periódicas T01 e T02 nunca perdem deadline
        dados_gantt = ctrl.obter_dados_gantt(para_exportacao=True)
        atrasos_periodicas = [
            ev for ev in dados_gantt.eventos
            if ev.tipo == "DEADLINE" and ev.id_tarefa in ("T01", "T02")
        ]
        self.assertEqual(atrasos_periodicas, [])

        # Requisito 4: estilos visuais distintos no Gantt e exportação PNG funcional
        estilos_exec = {
            seg.estilo_execucao for seg in dados_gantt.segmentos if seg.estado == "EXECUTANDO"
        }
        self.assertEqual(estilos_exec, {"PADRAO", "SERVIDOR", "APERIODICA"})

        with tempfile.TemporaryDirectory() as tmpdir:
            arq_png = os.path.join(tmpdir, "gantt_etapa_b.png")
            DesenhistaGantt().exportar_para_arquivo(arq_png, dados_gantt)
            self.assertTrue(os.path.exists(arq_png))
            self.assertGreater(os.path.getsize(arq_png), 1000)

    def test_validacao_periodo_minimo_esporadica(self) -> None:
        """Requisito 1.3: rejeita tarefa esporádica com eventos mais próximos que |periodo|."""
        conteudo = "RM;0;1\nSS1;000055;0;2;10;10;\nE1;009999;5;1;-5;5;0,4,10\n"
        with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as f:
            f.write(conteudo)
            caminho = f.name
        try:
            with self.assertRaises(ValueError) as ctx:
                LeitorConfiguracao.ler_arquivo(caminho)
            self.assertIn("período mínimo", str(ctx.exception).lower())
        finally:
            os.remove(caminho)

    def test_polling_vs_deferrable_server(self) -> None:
        """Verifica diferença entre PS (descarta capacidade sem carga) e DS (preserva no período)."""
        # Em t=0 não há aperiódica; A1 chega em t=2 com C=1.
        # Com PS (P=5, C=1): em t=0 PS descarta capacidade e A1 só executa em [5, 6).
        sim_ps = Simulador()
        sim_ps.so_atual = SistemaOperacional(
            qtde_cpus=1,
            algoritmo="rm",
            quantum=0,
            tarefas=[
                TCB("T1", "0000FF", 0, 1, 10, 10),
                TCB("PS1", "005500", 0, 1, 5, 5),
                TCB("A1", "990000", 2, 1, 0, 5),
            ],
        )
        for _ in range(5):
            sim_ps.avancar_tick()
        a1_ps = next(t for t in sim_ps.so_atual.tarefas if t.id_tarefa == "A1")
        self.assertEqual(a1_ps.estado, EstadoTarefa.PRONTA)  # Ainda aguardando próximo período do PS em t=5
        sim_ps.avancar_tick()
        self.assertEqual(a1_ps.estado, EstadoTarefa.FINALIZADA)  # Executou em [5, 6)

        # Com DS (P=5, C=1): capacidade é preservada em t=0 e A1 executa imediatamente em [2, 3)!
        sim_ds = Simulador()
        sim_ds.so_atual = SistemaOperacional(
            qtde_cpus=1,
            algoritmo="rm",
            quantum=0,
            tarefas=[
                TCB("T1", "0000FF", 0, 1, 10, 10),
                TCB("DS1", "005500", 0, 1, 5, 5),
                TCB("A1", "990000", 2, 1, 0, 5),
            ],
        )
        for _ in range(3):
            sim_ds.avancar_tick()
        a1_ds = next(t for t in sim_ds.so_atual.tarefas if t.id_tarefa == "A1")
        self.assertEqual(a1_ds.estado, EstadoTarefa.FINALIZADA)

    def test_sporadic_server_recarga_e_devolucao_fila(self) -> None:
        """Verifica reposição RT = t_ativo + P_SS e devolução da tarefa quando a capacidade esgota."""
        sim = Simulador()
        sim.so_atual = SistemaOperacional(
            qtde_cpus=1,
            algoritmo="rm",
            quantum=0,
            tarefas=[
                TCB("T1", "0000FF", 0, 1, 20, 20),
                TCB("SS1", "000055", 0, 1, 5, 5),
                TCB("BS1", "555555", 0, 1, 10, 10),
                TCB("A1", "990000", 2, 2, 0, 10),
            ],
        )
        # [0,1): T1 executa (baixa prioridade P=20 > P_SS=5 -> SS1 desativado).
        # [1,2): CPU OFF.
        # [2,3): A1 chega (C=2). SS1 ativa em t_ativo=2, executa 1 tick de A1, esgota capacidade (agenda RT = 2+5 = 7)
        #        e devolve A1 (1/2) para a fila global!
        # [3,4): BS1 pega A1 da fila global e conclui o 2º tick de A1 imediatamente!
        for _ in range(4):
            sim.avancar_tick()
        mapa = {t.id_tarefa: t for t in sim.so_atual.tarefas}
        self.assertEqual(mapa["A1"].estado, EstadoTarefa.FINALIZADA)
        self.assertEqual(mapa["SS1"].capacidade_restante, 0)
        self.assertEqual(mapa["SS1"].recargas_ss, [(7, 1)])

        # Ao chegar em t=7 (intervalo [7, 8)), SS1 recarrega sua capacidade para 1
        while sim.so_atual.tick_atual < 8:
            sim.avancar_tick()
        self.assertEqual(mapa["SS1"].capacidade_restante, 1)

    def test_bloqueio_edicao_invalida_e_protecao_pilha_passado(self) -> None:
        """Verifica bloqueio na GUI para tarefa não escalonável, retrocesso deepcopy e teto da pilha."""
        ctrl = ControladorApp()
        ctrl.configurar_sistema("EDF", 0, 1)
        ctrl.adicionar_tarefa(DadosEdicaoTarefaDTO("T1", "0000FF", 0, 8, 10, 10))

        # Tentar adicionar periódica com U=0.5 (total 1.3 > 1.0 em EDF) deve falhar sem sujar histórico
        with self.assertRaises(ValueError):
            ctrl.adicionar_tarefa(DadosEdicaoTarefaDTO("T2", "00FF00", 0, 5, 10, 10))
        self.assertEqual([t.id_tarefa for t in ctrl.simulador.so_atual.tarefas if t.duracao > 0], ["T1"])

        # Verifica teto de memória da deque em GerenciadorHistorico
        hist = GerenciadorHistorico(limite_snapshots=5)
        for _ in range(12):
            ctrl.avancar_tick()
            hist.salvar_passado(ctrl.simulador.so_atual)
        self.assertEqual(len(hist.pilha_passado), 5)

        # Verifica retrocesso (Time-Travel via deepcopy)
        tick_antes = ctrl.simulador.so_atual.tick_atual
        self.assertTrue(ctrl.retroceder_tick())
        self.assertEqual(ctrl.simulador.so_atual.tick_atual, tick_antes - 1)


if __name__ == "__main__":
    unittest.main()
