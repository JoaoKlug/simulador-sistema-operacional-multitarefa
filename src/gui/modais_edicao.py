# Diálogos modais para configuração global do sistema e criação/edição manual de tarefas.
from typing import Any, Callable, Dict, List, Tuple
import customtkinter as ctk
from tkinter import messagebox
from controlador.controlador_app import ControladorApp
from controlador.dtos import CardTCBDTO, DadosEdicaoTarefaDTO


def confirmar_remocao_tarefa(
    parent: Any,
    controlador: ControladorApp,
    id_tarefa: str,
    ao_atualizar: Callable[[], None],
) -> bool:
    if not messagebox.askyesno("Remover Tarefa", f"Deseja realmente remover '{id_tarefa}' da simulação?", parent=parent):
        return False
    try:
        controlador.remover_tarefa(id_tarefa)
        ao_atualizar()
        return True
    except Exception as e:
        messagebox.showerror("Erro ao Remover Tarefa", str(e), parent=parent)
        return False


class ModaisConfiguracao:
    @classmethod
    def abrir_modal_sistema(
        cls,
        janela_pai: ctk.CTk,
        controlador: ControladorApp,
        ao_atualizar: Callable[[], None],
    ) -> None:
        cab = controlador.obter_dados_cabecalho()
        modal, frame = cls._criar_modal(
            janela_pai, "Editar Configuração do Sistema", "500x350", "Configurações do Sistema Operacional"
        )

        combo_algo = cls._adicionar_combo(frame, "Escalonador:", ["RM", "EDF"], cab.algoritmo_atual)
        entry_quantum = cls._adicionar_entrada(frame, "Quantum:", str(cab.quantum_atual))
        entry_cpus = cls._adicionar_entrada(frame, "Processadores:", str(cab.qtde_cpus_atual))

        def salvar() -> None:
            try:
                controlador.configurar_sistema(
                    combo_algo.get(), int(entry_quantum.get().strip()), int(entry_cpus.get().strip())
                )
                ao_atualizar()
                modal.destroy()
            except Exception as e:
                messagebox.showerror("Erro de Configuração", str(e), parent=modal)

        ctk.CTkButton(
            frame, text="Salvar Configuração", height=40, fg_color="#2E86C1", font=("Arial", 13, "bold"), command=salvar
        ).pack(fill="x", padx=14, pady=(22, 12))

    @classmethod
    def abrir_modal_adicionar_tarefa(
        cls,
        janela_pai: ctk.CTk,
        controlador: ControladorApp,
        ao_atualizar: Callable[[], None],
    ) -> None:
        cab = controlador.obter_dados_cabecalho()
        modal, frame = cls._criar_modal(janela_pai, "Adicionar Tarefa ou Servidor", "500x500", "Nova Tarefa / Servidor")
        entradas = cls._criar_entradas(
            frame,
            [
                ("ID da Tarefa:", cab.proximo_id_sugerido),
                ("Cor Hexadecimal:", cab.proxima_cor_sugerida),
                ("Ingresso:", "0"),
                ("Duração:", "2"),
                ("Período (0=Aper, <0=Esp):", "8"),
                ("DeadLine Relativo:", "8"),
                ("Lista de Eventos (Esp.):", ""),
            ],
        )

        def confirmar() -> None:
            try:
                dto = cls._ler_dto_tarefa(entradas["ID da Tarefa:"].get().strip(), entradas)
                controlador.adicionar_tarefa(dto)
                ao_atualizar()
                modal.destroy()
            except Exception as e:
                messagebox.showerror("Modificação Inválida", str(e), parent=modal)

        ctk.CTkButton(
            frame, text="Adicionar Tarefa", height=40, fg_color="#27AE60", font=("Arial", 13, "bold"), command=confirmar
        ).pack(fill="x", padx=14, pady=(18, 12))

    @classmethod
    def abrir_modal_editar_tarefa(
        cls,
        janela_pai: ctk.CTk,
        controlador: ControladorApp,
        card: CardTCBDTO,
        ao_atualizar: Callable[[], None],
    ) -> None:
        modal, frame = cls._criar_modal(janela_pai, f"Editar {card.id_tarefa}", "500x550", f"Editar {card.id_tarefa}")
        est_ini = "AGUARDANDO" if card.nome_estado.startswith("AGUARDANDO") else card.nome_estado
        combo_estado = cls._adicionar_combo(
            frame, "Estado:", ["NOVA", "PRONTA", "EXECUTANDO", "SUSPENSA", "AGUARDANDO", "FINALIZADA"], est_ini
        )
        entradas = cls._criar_entradas(
            frame,
            [
                ("Cor Hexadecimal:", card.cor_hex),
                ("Ingresso:", str(card.instante_ingresso)),
                ("Duração:", str(card.duracao)),
                ("Período (0=Aper, <0=Esp):", str(card.periodo)),
                ("DeadLine Relativo:", str(card.prazo_relativo)),
                ("Execução Atual:", str(card.tempo_ja_executado)),
                ("Lista de Eventos (Esp.):", card.lista_eventos),
            ],
        )

        def salvar() -> None:
            try:
                dto = cls._ler_dto_tarefa(
                    card.id_tarefa,
                    entradas,
                    novo_estado=combo_estado.get(),
                    tempo_exec=int(entradas["Execução Atual:"].get().strip()),
                )
                controlador.modificar_tarefa(dto)
                ao_atualizar()
                modal.destroy()
            except Exception as e:
                messagebox.showerror("Modificação Semanticamente Inválida", str(e), parent=modal)

        def remover() -> None:
            if confirmar_remocao_tarefa(modal, controlador, card.id_tarefa, ao_atualizar):
                modal.destroy()

        acoes = ctk.CTkFrame(frame, fg_color="transparent")
        acoes.pack(fill="x", padx=14, pady=(18, 12))
        ctk.CTkButton(
            acoes,
            text="Remover Tarefa",
            width=150,
            height=40,
            fg_color="#C0392B",
            hover_color="#922B21",
            font=("Arial", 13, "bold"),
            command=remover,
        ).pack(side="left", padx=(0, 8))
        ctk.CTkButton(
            acoes,
            text="Salvar Alterações",
            height=40,
            fg_color="#E67E22",
            hover_color="#CA6F1E",
            font=("Arial", 13, "bold"),
            command=salvar,
        ).pack(side="left", fill="x", expand=True)

    @staticmethod
    def _ler_dto_tarefa(
        id_tarefa: str,
        entradas: Dict[str, ctk.CTkEntry],
        novo_estado: str = "NOVA",
        tempo_exec: int = 0,
    ) -> DadosEdicaoTarefaDTO:
        return DadosEdicaoTarefaDTO(
            id_tarefa=id_tarefa,
            cor_hex=entradas["Cor Hexadecimal:"].get().strip(),
            instante_ingresso=int(entradas["Ingresso:"].get().strip()),
            duracao=int(entradas["Duração:"].get().strip()),
            periodo=int(entradas["Período (0=Aper, <0=Esp):"].get().strip()),
            prazo_relativo=int(entradas["DeadLine Relativo:"].get().strip()),
            lista_eventos=entradas["Lista de Eventos (Esp.):"].get().strip(),
            novo_estado=novo_estado,
            tempo_ja_executado=tempo_exec,
        )

    @staticmethod
    def _criar_modal(
        janela_pai: ctk.CTk, titulo_janela: str, geometria: str, titulo_interno: str
    ) -> Tuple[ctk.CTkToplevel, ctk.CTkFrame]:
        modal = ctk.CTkToplevel(janela_pai)
        modal.title(titulo_janela)
        modal.geometry(geometria)
        modal.resizable(False, False)
        modal.grab_set()

        frame = ctk.CTkFrame(modal)
        frame.pack(fill="both", expand=True, padx=16, pady=16)
        ctk.CTkLabel(frame, text=titulo_interno, font=("Arial", 15, "bold")).pack(anchor="w", padx=14, pady=(10, 10))
        return modal, frame

    @staticmethod
    def _empacotar_linha(container: ctk.CTkFrame, rotulo: str, criar_widget: Callable[[ctk.CTkFrame], Any]) -> Any:
        linha = ctk.CTkFrame(container, fg_color="transparent")
        linha.pack(fill="x", padx=14, pady=5)
        ctk.CTkLabel(linha, text=rotulo, width=210, anchor="w", font=("Arial", 12, "bold")).pack(side="left")
        widget = criar_widget(linha)
        widget.pack(side="right", fill="x", expand=True)
        return widget

    @classmethod
    def _adicionar_entrada(cls, container: ctk.CTkFrame, rotulo: str, valor_inicial: str) -> ctk.CTkEntry:
        def _criar(linha: ctk.CTkFrame) -> ctk.CTkEntry:
            entrada = ctk.CTkEntry(linha, height=32)
            entrada.insert(0, valor_inicial)
            return entrada

        return cls._empacotar_linha(container, rotulo, _criar)

    @classmethod
    def _adicionar_combo(
        cls, container: ctk.CTkFrame, rotulo: str, opcoes: List[str], valor_inicial: str
    ) -> ctk.CTkOptionMenu:
        def _criar(linha: ctk.CTkFrame) -> ctk.CTkOptionMenu:
            combo = ctk.CTkOptionMenu(linha, values=opcoes, height=32)
            combo.set(valor_inicial)
            return combo

        return cls._empacotar_linha(container, rotulo, _criar)

    @classmethod
    def _criar_entradas(
        cls, container: ctk.CTkFrame, especificacoes: List[Tuple[str, str]]
    ) -> Dict[str, ctk.CTkEntry]:
        return {rotulo: cls._adicionar_entrada(container, rotulo, padrao) for rotulo, padrao in especificacoes}
