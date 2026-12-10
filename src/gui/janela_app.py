# Janela principal CustomTkinter (Passive View): controles de tempo, área do Gantt e cartões TCB.
import os
from typing import List
import customtkinter as ctk
from tkinter import filedialog, messagebox
from controlador.controlador_app import ControladorApp
from controlador.dtos import CardTCBDTO
from gui.desenhista_gantt import DesenhistaGantt
from gui.modais_edicao import ModaisConfiguracao, confirmar_remocao_tarefa
from gui.utilitarios_gui import GerenciadorTooltip, criar_icone, obter_cor_fundo_card


class JanelaApp(ctk.CTk):
    def __init__(self) -> None:
        super().__init__()
        self.title("Simulador de Sistema Operacional Multitarefa")
        self.geometry("1280x800")
        self.minsize(1100, 720)

        self.controlador: ControladorApp = ControladorApp()
        self.desenhista: DesenhistaGantt = DesenhistaGantt()
        self.tooltip: GerenciadorTooltip = GerenciadorTooltip(self)

        self._construir_barra_superior()
        self.frame_conteudo = ctk.CTkFrame(self, fg_color="transparent")
        self.frame_conteudo.pack(side="top", fill="both", expand=True, padx=12, pady=(0, 10))
        self._construir_barra_inferior_tcb()
        self._construir_area_grafico()

        self.controlador.configurar_sistema(algoritmo="RM", quantum=0, qtde_cpus=1)
        self.atualizar_interface()

    def _construir_barra_superior(self) -> None:
        self.frame_controles = ctk.CTkFrame(self, corner_radius=10)
        self.frame_controles.pack(side="top", fill="x", padx=12, pady=(10, 6))

        frame_botoes = ctk.CTkFrame(self.frame_controles, fg_color="transparent")
        frame_botoes.pack(side="left", padx=8, pady=8)

        botoes = [
            ("btn_carregar", "Carregar Arquivo", 132, self.acao_carregar_arquivo),
            ("btn_retroceder", "Retroceder", 106, self.acao_retroceder),
            ("btn_avancar", "Avançar Tick", 114, self.acao_avancar),
            ("btn_exec_completa", "Execução Completa", 142, self.acao_executar_completo),
            ("btn_exportar", "Exportar Imagem", 132, self.acao_exportar),
            ("btn_abrir_log", "Abrir Log (.txt)", 126, self.acao_abrir_log),
        ]
        for attr, texto, largura, comando in botoes:
            btn = ctk.CTkButton(
                frame_botoes, text=texto, width=largura, height=36, corner_radius=6, font=("Arial", 12, "bold"), command=comando
            )
            btn.pack(side="left", padx=4)
            setattr(self, attr, btn)

        painel_sis = ctk.CTkFrame(
            self.frame_controles, fg_color=("gray88", "gray19"), border_width=2, border_color="#2E86C1", corner_radius=8
        )
        painel_sis.pack(side="right", padx=10, pady=6)

        frame_textos = ctk.CTkFrame(painel_sis, fg_color="transparent")
        frame_textos.pack(side="left", padx=(14, 10), pady=6)

        self.lbl_config_1 = ctk.CTkLabel(frame_textos, text="", font=("Arial", 12, "bold"), anchor="w")
        self.lbl_config_1.pack(anchor="w")
        self.lbl_config_2 = ctk.CTkLabel(
            frame_textos, text="", font=("Arial", 12, "bold"), text_color=("#1B4F72", "#85C1E9"), anchor="w"
        )
        self.lbl_config_2.pack(anchor="w", pady=(2, 0))

        btn_cfg = ctk.CTkButton(
            painel_sis,
            text="",
            image=criar_icone("editar", (18, 18)),
            width=40,
            height=38,
            corner_radius=6,
            fg_color="#2E86C1",
            hover_color="#1F618D",
            command=self.acao_abrir_modal_sistema,
        )
        btn_cfg.pack(side="right", padx=(4, 10), pady=8)
        self.tooltip.associar(btn_cfg, "Editar Configuração")

    def _construir_barra_inferior_tcb(self) -> None:
        cor_fundo = obter_cor_fundo_card()
        self.frame_barra_inferior = ctk.CTkFrame(
            self.frame_conteudo, height=246, fg_color=cor_fundo, border_width=1, border_color=("gray75", "gray30"), corner_radius=10
        )
        self.frame_barra_inferior.pack(side="bottom", fill="x", pady=(8, 0))
        self.frame_barra_inferior.pack_propagate(False)

        legenda = ctk.CTkFrame(self.frame_barra_inferior, height=28, fg_color=("gray84", "gray15"), corner_radius=6)
        legenda.pack(side="bottom", fill="x", padx=8, pady=(2, 6))
        legenda.pack_propagate(False)

        ctk.CTkLabel(legenda, text="Legenda:", font=("Arial", 11, "bold"), text_color=("gray20", "gray85")).pack(
            side="left", padx=(8, 4), pady=2
        )
        for texto, tipo_icone, cor in [
            (" Nova Tarefa", "adicionar", "#27AE60"),
            (" Editar Tarefa/Sistema", "editar", "#34495E"),
            (" Remover Tarefa", "remover", "#C0392B"),
        ]:
            ctk.CTkLabel(
                legenda,
                text=texto,
                image=criar_icone(tipo_icone, (14, 14)),
                compound="left",
                font=("Arial", 10, "bold"),
                fg_color=cor,
                text_color="white",
                corner_radius=4,
                padx=5,
                pady=1,
            ).pack(side="left", padx=3, pady=3)

        ctk.CTkLabel(
            legenda,
            text="  |  Cor: Executando  |  Branco: Pronta/Nova  |  Preto: Suspensa  |  Borda Vermelha: Perda de DeadLine",
            font=("Arial", 10, "bold"),
            text_color=("gray20", "gray85"),
        ).pack(side="left", padx=3, pady=2)

        self.frame_linha_cards = ctk.CTkFrame(self.frame_barra_inferior, fg_color=cor_fundo)
        self.frame_linha_cards.pack(side="top", fill="both", expand=True, padx=8, pady=(6, 2))

        self.frame_botao_mais = ctk.CTkFrame(self.frame_linha_cards, fg_color=cor_fundo)
        self.frame_botao_mais.pack(side="left", fill="y", padx=(2, 6), pady=4)

        btn_mais = ctk.CTkButton(
            self.frame_botao_mais,
            text="",
            image=criar_icone("adicionar", (20, 20)),
            width=48,
            corner_radius=8,
            fg_color="#27AE60",
            hover_color="#1E8449",
            command=self.acao_abrir_modal_adicionar_tarefa,
        )
        btn_mais.pack(fill="both", expand=True)
        self.tooltip.associar(btn_mais, "Adicionar Tarefa")

        self.frame_area_cards = ctk.CTkFrame(self.frame_linha_cards, fg_color=cor_fundo)
        self.frame_area_cards.pack(side="left", fill="both", expand=True, padx=2)

        self.canvas_cards = ctk.CTkCanvas(self.frame_area_cards, bg=cor_fundo, highlightthickness=0, height=176)
        scroll_x = ctk.CTkScrollbar(self.frame_area_cards, orientation="horizontal", command=self.canvas_cards.xview, height=14)
        self.canvas_cards.configure(xscrollcommand=scroll_x.set)
        scroll_x.pack(side="bottom", fill="x", padx=4, pady=(0, 2))
        self.canvas_cards.pack(side="top", fill="both", expand=True, padx=2, pady=2)

        self.frame_interno_cards = ctk.CTkFrame(self.canvas_cards, fg_color=cor_fundo)
        self.canvas_cards.create_window((0, 0), window=self.frame_interno_cards, anchor="nw")
        self.frame_interno_cards.bind(
            "<Configure>",
            lambda _e: self.canvas_cards.configure(scrollregion=self.canvas_cards.bbox("all") or (0, 0, 0, 0)),
        )

    def _construir_area_grafico(self) -> None:
        frame_grafico = ctk.CTkFrame(self.frame_conteudo, corner_radius=10)
        frame_grafico.pack(side="top", fill="both", expand=True)

        self.canvas = ctk.CTkCanvas(frame_grafico, bg="#ffffff", highlightthickness=0)
        scroll_x = ctk.CTkScrollbar(frame_grafico, orientation="horizontal", command=self.canvas.xview)
        scroll_y = ctk.CTkScrollbar(frame_grafico, orientation="vertical", command=self.canvas.yview)
        self.canvas.configure(xscrollcommand=scroll_x.set, yscrollcommand=scroll_y.set)

        scroll_y.pack(side="right", fill="y", padx=(0, 4), pady=4)
        scroll_x.pack(side="bottom", fill="x", padx=4, pady=(0, 4))
        self.canvas.pack(side="left", fill="both", expand=True, padx=(4, 0), pady=(4, 0))

    def acao_carregar_arquivo(self) -> None:
        caminho = filedialog.askopenfilename(
            title="Selecionar Arquivo de Configuração",
            filetypes=[("Arquivos de Texto", "*.txt"), ("Todos os Arquivos", "*.*")],
        )
        if not caminho:
            return
        try:
            avisos = self.controlador.carregar_arquivo(caminho)
            self.atualizar_interface()
            if avisos:
                messagebox.showwarning("Tarefas Bloqueadas no Teste de Escalonabilidade", "\n\n".join(avisos))
        except Exception as e:
            messagebox.showerror("Erro ao Carregar Arquivo de Configuração", str(e))

    def acao_avancar(self) -> None:
        self.controlador.avancar_tick()
        self.atualizar_interface()

    def acao_retroceder(self) -> None:
        if self.controlador.retroceder_tick():
            self.atualizar_interface()

    def acao_executar_completo(self) -> None:
        if not self.controlador.executar_completo():
            messagebox.showwarning(
                "Execução Interrompida",
                "A simulação não pôde concluir automaticamente (verifique se há tarefa suspensa ou teto de segurança atingido).",
            )
        self.atualizar_interface()

    def acao_exportar(self) -> None:
        if not self.controlador.tem_simulacao_ativa():
            messagebox.showwarning("Aviso", "Nenhuma simulação ativa para exportar.")
            return
        dados_gantt = self.controlador.obter_dados_gantt(para_exportacao=True)
        if not dados_gantt.tarefas_eixo_y:
            messagebox.showwarning("Aviso", "Não há tarefas na simulação para exportar.")
            return
        caminho = filedialog.asksaveasfilename(
            title="Exportar Gráfico de Gantt Completo",
            defaultextension=".png",
            filetypes=[("PNG Image", "*.png"), ("JPEG Image", "*.jpg")],
        )
        if caminho:
            self.desenhista.exportar_para_arquivo(caminho, dados_gantt)
            messagebox.showinfo("Exportação Concluída", "Gráfico de Gantt completo exportado com sucesso!")

    def acao_abrir_log(self) -> None:
        caminho_log = self.controlador.obter_caminho_arquivo_log()
        if not os.path.exists(caminho_log):
            messagebox.showwarning("Aviso", "O arquivo de log ainda não foi gerado.")
            return
        try:
            os.startfile(caminho_log)
        except Exception as e:
            messagebox.showerror("Erro ao Abrir Log", f"Não foi possível abrir o Bloco de Notas:\n{e}")

    def acao_abrir_modal_sistema(self) -> None:
        self.tooltip.esconder()
        ModaisConfiguracao.abrir_modal_sistema(self, self.controlador, self.atualizar_interface)

    def acao_abrir_modal_adicionar_tarefa(self) -> None:
        self.tooltip.esconder()
        ModaisConfiguracao.abrir_modal_adicionar_tarefa(self, self.controlador, self.atualizar_interface)

    def _abrir_modal_editar_tarefa(self, card: CardTCBDTO) -> None:
        self.tooltip.esconder()
        ModaisConfiguracao.abrir_modal_editar_tarefa(self, self.controlador, card, self.atualizar_interface)

    def _remover_tarefa_card(self, id_tarefa: str) -> None:
        self.tooltip.esconder()
        confirmar_remocao_tarefa(self, self.controlador, id_tarefa, self.atualizar_interface)

    def atualizar_interface(self) -> None:
        self.tooltip.esconder()
        cab = self.controlador.obter_dados_cabecalho()
        self.lbl_config_1.configure(text=cab.texto_linha_1)
        self.lbl_config_2.configure(text=cab.texto_linha_2)

        self.btn_avancar.configure(state="normal" if cab.pode_avancar else "disabled")
        self.btn_retroceder.configure(state="normal" if cab.pode_retroceder else "disabled")
        self.btn_exec_completa.configure(state="normal" if cab.pode_executar_completo else "disabled")

        if not self.controlador.tem_simulacao_ativa():
            return

        self.desenhista.desenhar_no_canvas(self.canvas, self.controlador.obter_dados_gantt(para_exportacao=False))
        self._atualizar_cards_tcb(self.controlador.obter_dados_cards_tcb())

    def _atualizar_cards_tcb(self, cards_tcb: List[CardTCBDTO]) -> None:
        cor_fundo = obter_cor_fundo_card()
        for container in (
            self.frame_barra_inferior,
            self.frame_linha_cards,
            self.frame_botao_mais,
            self.frame_area_cards,
            self.frame_interno_cards,
        ):
            container.configure(fg_color=cor_fundo)
        self.canvas_cards.configure(bg=cor_fundo)

        for widget in self.frame_interno_cards.winfo_children():
            widget.destroy()

        for card in cards_tcb:
            self._criar_card_widget(card, cor_fundo)

        self.frame_interno_cards.update_idletasks()
        self.canvas_cards.configure(scrollregion=self.canvas_cards.bbox("all") or (0, 0, 0, 0))

    def _criar_card_widget(self, card: CardTCBDTO, cor_fundo: str) -> None:
        frame_card = ctk.CTkFrame(
            self.frame_interno_cards,
            width=188,
            height=168,
            fg_color=cor_fundo,
            border_width=2 if card.esta_atrasada else 1,
            border_color="#E74C3C" if card.esta_atrasada else "#5D6D7E",
            corner_radius=8,
        )
        frame_card.pack(side="left", padx=5, pady=3)
        frame_card.pack_propagate(False)

        topo = ctk.CTkFrame(frame_card, fg_color=cor_fundo)
        topo.pack(fill="x", padx=8, pady=(6, 2))

        ctk.CTkFrame(
            topo, width=12, height=12, fg_color=card.cor_indicador, border_color="black", border_width=1, corner_radius=3
        ).pack(side="left", padx=(0, 5))
        ctk.CTkLabel(topo, text=card.titulo, font=("Arial", 12, "bold"), fg_color=cor_fundo).pack(side="left")

        acoes_card = [
            ("remover", "#C0392B", "#922B21", f"Remover Tarefa {card.id_tarefa}", lambda tid=card.id_tarefa: self._remover_tarefa_card(tid)),
            ("editar", "#34495E", "#2E86C1", f"Editar Tarefa {card.id_tarefa}", lambda c=card: self._abrir_modal_editar_tarefa(c)),
        ]
        for tipo_icone, cor, hover, dica, cmd in acoes_card:
            btn = ctk.CTkButton(
                topo,
                text="",
                image=criar_icone(tipo_icone, (15, 15)),
                width=26,
                height=24,
                corner_radius=5,
                fg_color=cor,
                hover_color=hover,
                command=cmd,
            )
            btn.pack(side="right", padx=(2, 0))
            self.tooltip.associar(btn, dica)

        ctk.CTkLabel(
            frame_card,
            text="\n".join(card.linhas_informacao),
            font=("Arial", 11),
            justify="left",
            anchor="w",
            fg_color=cor_fundo,
        ).pack(fill="both", expand=True, padx=8, pady=(0, 6))
