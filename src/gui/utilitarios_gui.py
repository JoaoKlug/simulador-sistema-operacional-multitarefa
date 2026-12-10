# Utilitários visuais da GUI: geração vetorial de ícones via Pillow e gerenciador de tooltips.
from functools import lru_cache
from typing import Optional, Tuple
import customtkinter as ctk
from PIL import Image, ImageDraw


def obter_cor_fundo_card() -> str:
    return "#262626" if ctk.get_appearance_mode().lower() == "dark" else "#F2F3F4"


@lru_cache(maxsize=16)
def criar_icone(tipo: str, tamanho: Tuple[int, int]) -> ctk.CTkImage:
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    cor = (255, 255, 255, 255)

    if tipo == "editar":
        for p0, p1 in [((10, 16), (34, 16)), ((10, 16), (10, 54)), ((10, 54), (48, 54)), ((48, 54), (48, 30))]:
            draw.line([p0, p1], fill=cor, width=5)
        draw.polygon([(48, 8), (56, 16), (31, 41), (23, 33)], fill=cor)
        draw.polygon([(21, 35), (29, 43), (17, 47)], fill=cor)
    elif tipo == "adicionar":
        draw.rounded_rectangle([27, 10, 37, 54], radius=3, fill=cor)
        draw.rounded_rectangle([10, 27, 54, 37], radius=3, fill=cor)
    elif tipo == "remover":
        draw.rounded_rectangle([24, 8, 40, 14], radius=2, fill=cor)
        draw.rounded_rectangle([12, 14, 52, 20], radius=2, fill=cor)
        for p0, p1, larg in [
            ((17, 22), (20, 54), 5),
            ((47, 22), (44, 54), 5),
            ((20, 54), (44, 54), 5),
            ((27, 27), (28, 46), 4),
            ((37, 27), (36, 46), 4),
        ]:
            draw.line([p0, p1], fill=cor, width=larg)
    else:
        raise ValueError(f"Tipo de ícone desconhecido: '{tipo}'.")

    suave = img.resize(tamanho, Image.Resampling.LANCZOS)
    return ctk.CTkImage(light_image=suave, dark_image=suave, size=tamanho)


class GerenciadorTooltip:
    def __init__(self, janela_raiz: ctk.CTk) -> None:
        self.janela: ctk.CTk = janela_raiz
        self._widget_ativo: Optional[ctk.CTkBaseClass] = None
        self._id_monitor: Optional[str] = None

        self._frame = ctk.CTkFrame(
            self.janela, fg_color="#1C2833", border_width=1, border_color="#5DADE2", corner_radius=6
        )
        self._label = ctk.CTkLabel(
            self._frame, text="", font=("Arial", 11, "bold"), text_color="#FFFFFF", padx=8, pady=3
        )
        self._label.pack()

    def esconder(self, _evento=None) -> None:
        if self._id_monitor is not None:
            try:
                self.janela.after_cancel(self._id_monitor)
            except Exception:
                pass
            self._id_monitor = None
        self._widget_ativo = None
        self._frame.place_forget()

    def associar(self, widget: ctk.CTkBaseClass, texto: str) -> None:
        widget.bind("<Enter>", lambda _e: self._mostrar(widget, texto), add="+")
        widget.bind("<Leave>", self.esconder, add="+")
        widget.bind("<ButtonPress>", self.esconder, add="+")

    def _mostrar(self, widget: ctk.CTkBaseClass, texto: str) -> None:
        if not widget.winfo_exists():
            return
        self.esconder()
        self._widget_ativo = widget
        self._label.configure(text=texto)
        self._frame.update_idletasks()

        larg, alt = self._frame.winfo_reqwidth(), self._frame.winfo_reqheight()
        rel_x = widget.winfo_rootx() - self.janela.winfo_rootx() + (widget.winfo_width() // 2) - (larg // 2)
        rel_y = widget.winfo_rooty() - self.janela.winfo_rooty() - alt - 6
        if rel_y < 6:
            rel_y = widget.winfo_rooty() - self.janela.winfo_rooty() + widget.winfo_height() + 6
        rel_x = max(8, min(rel_x, max(10, self.janela.winfo_width() - larg - 10)))

        self._frame.place(x=rel_x, y=rel_y)
        self._frame.lift()
        self._id_monitor = self.janela.after(80, self._monitorar_cursor)

    def _monitorar_cursor(self) -> None:
        w = self._widget_ativo
        try:
            ativo = bool(w and w.winfo_exists() and w.winfo_viewable())
            if ativo and w is not None:
                px, py = self.janela.winfo_pointerxy()
                wx, wy = w.winfo_rootx(), w.winfo_rooty()
                ativo = wx <= px <= wx + w.winfo_width() and wy <= py <= wy + w.winfo_height()
        except Exception:
            ativo = False

        if not ativo:
            self.esconder()
        else:
            self._id_monitor = self.janela.after(80, self._monitorar_cursor)
