# Renderizador unificado do Gráfico de Gantt para Canvas (tela) e Pillow (exportação PNG/JPG).
from functools import lru_cache
from typing import AbstractSet, Any, List, Optional, Protocol, Set, Tuple
from PIL import Image, ImageDraw, ImageFont
from controlador.dtos import DadosGanttDTO, MarcadorEventoGanttDTO, SegmentoGanttDTO


def _rotulo_eixo_y(id_tarefa: str, ids_existentes: AbstractSet[str] = frozenset()) -> str:
    texto = str(id_tarefa).strip()
    return f"T{texto}" if texto.isdigit() and f"T{texto}" not in ids_existentes else texto


def _calcular_linhas_hachura(x0: float, y0: float, x1: float, y1: float, passo: int) -> List[Tuple[float, float, float, float]]:
    largura, altura = x1 - x0, y1 - y0
    if largura <= 2 or altura <= 2:
        return []
    linhas: List[Tuple[float, float, float, float]] = []
    for d in range(passo // 2, int(largura + altura), passo):
        ax, ay = (x0, y0 + d) if d <= altura else (x0 + d - altura, y1)
        bx, by = (x0 + d, y0) if d <= largura else (x1, y0 + d - largura)
        linhas.append((ax, ay, bx, by))
    return linhas


@lru_cache(maxsize=16)
def _carregar_fonte_pillow(tamanho_px: int, negrito: bool) -> Any:
    candidatos = ("arialbd.ttf", "arial.ttf") if negrito else ("arial.ttf",)
    for arq in candidatos:
        try:
            return ImageFont.truetype(arq, tamanho_px)
        except Exception:
            continue
    return ImageFont.load_default()


class _SuperficieDesenho(Protocol):
    def linha(
        self,
        x0: float,
        y0: float,
        x1: float,
        y1: float,
        cor: str,
        larg: int = 1,
        tracejado: Optional[Tuple[int, int]] = None,
    ) -> None: ...

    def retangulo(
        self,
        x0: float,
        y0: float,
        x1: float,
        y1: float,
        preenchimento: Optional[str] = None,
        borda: Optional[str] = None,
        larg: int = 1,
        tracejado: Optional[Tuple[int, int]] = None,
    ) -> None: ...

    def poligono(
        self, pontos: List[Tuple[float, float]], preenchimento: str, borda: Optional[str] = None
    ) -> None: ...

    def ponto(self, x: float, y: float, tam: float, cor: str) -> None: ...

    def texto(
        self,
        x: float,
        y: float,
        txt: str,
        cor: str = "#222222",
        tam: int = 8,
        negrito: bool = False,
        ancora: str = "c",
    ) -> None: ...


class _SuperficieCanvas:
    def __init__(self, canvas: Any) -> None:
        self.canvas = canvas

    def linha(
        self,
        x0: float,
        y0: float,
        x1: float,
        y1: float,
        cor: str,
        larg: int = 1,
        tracejado: Optional[Tuple[int, int]] = None,
    ) -> None:
        kw: dict[str, Any] = {"fill": cor, "width": larg}
        if tracejado:
            kw["dash"] = tracejado
        self.canvas.create_line(x0, y0, x1, y1, **kw)

    def retangulo(
        self,
        x0: float,
        y0: float,
        x1: float,
        y1: float,
        preenchimento: Optional[str] = None,
        borda: Optional[str] = None,
        larg: int = 1,
        tracejado: Optional[Tuple[int, int]] = None,
    ) -> None:
        kw: dict[str, Any] = {"outline": borda or "", "width": larg if borda else 0}
        if preenchimento:
            kw["fill"] = preenchimento
        if tracejado:
            kw["dash"] = tracejado
        self.canvas.create_rectangle(x0, y0, x1, y1, **kw)

    def poligono(self, pontos: List[Tuple[float, float]], preenchimento: str, borda: Optional[str] = None) -> None:
        coords = [c for pt in pontos for c in pt]
        self.canvas.create_polygon(*coords, fill=preenchimento, outline=borda or preenchimento)

    def ponto(self, x: float, y: float, tam: float, cor: str) -> None:
        self.canvas.create_oval(x, y, x + tam, y + tam, fill=cor, outline=cor)

    def texto(
        self,
        x: float,
        y: float,
        txt: str,
        cor: str = "#222222",
        tam: int = 8,
        negrito: bool = False,
        ancora: str = "c",
    ) -> None:
        fonte = ("Arial", tam, "bold") if negrito else ("Arial", tam)
        self.canvas.create_text(x, y, text=txt, fill=cor, font=fonte, anchor="center" if ancora == "c" else ancora)


class _SuperficiePillow:
    _ANCORAS = {"c": "mm", "w": "lm", "e": "rm"}

    def __init__(self, draw: ImageDraw.ImageDraw, escala: int = 2) -> None:
        self.draw = draw
        self.escala = escala

    def linha(
        self,
        x0: float,
        y0: float,
        x1: float,
        y1: float,
        cor: str,
        larg: int = 1,
        tracejado: Optional[Tuple[int, int]] = None,
    ) -> None:
        e = self.escala
        if not tracejado:
            self.draw.line([(x0 * e, y0 * e), (x1 * e, y1 * e)], fill=cor, width=larg * e)
            return
        traco, espaco = tracejado[0] * e, tracejado[1] * e
        passo = max(2, traco + espaco)
        if abs(y1 - y0) < 1e-6:
            ini, fim = int(min(x0, x1) * e), int(max(x0, x1) * e)
            y = y0 * e
            for x in range(ini, fim, passo):
                self.draw.line([(x, y), (min(x + traco, fim), y)], fill=cor, width=larg * e)
        elif abs(x1 - x0) < 1e-6:
            ini, fim = int(min(y0, y1) * e), int(max(y0, y1) * e)
            x = x0 * e
            for y in range(ini, fim, passo):
                self.draw.line([(x, y), (x, min(y + traco, fim))], fill=cor, width=larg * e)
        else:
            self.draw.line([(x0 * e, y0 * e), (x1 * e, y1 * e)], fill=cor, width=larg * e)

    def retangulo(
        self,
        x0: float,
        y0: float,
        x1: float,
        y1: float,
        preenchimento: Optional[str] = None,
        borda: Optional[str] = None,
        larg: int = 1,
        tracejado: Optional[Tuple[int, int]] = None,
    ) -> None:
        e = self.escala
        if tracejado and borda:
            if preenchimento:
                self.draw.rectangle([x0 * e, y0 * e, x1 * e, y1 * e], fill=preenchimento)
            self.linha(x0, y0, x1, y0, borda, larg, tracejado)
            self.linha(x0, y1, x1, y1, borda, larg, tracejado)
            self.linha(x0, y0, x0, y1, borda, larg, tracejado)
            self.linha(x1, y0, x1, y1, borda, larg, tracejado)
            return
        self.draw.rectangle(
            [x0 * e, y0 * e, x1 * e, y1 * e],
            fill=preenchimento,
            outline=borda,
            width=(larg * e) if borda else 0,
        )

    def poligono(self, pontos: List[Tuple[float, float]], preenchimento: str, borda: Optional[str] = None) -> None:
        e = self.escala
        self.draw.polygon([(x * e, y * e) for x, y in pontos], fill=preenchimento, outline=borda)

    def ponto(self, x: float, y: float, tam: float, cor: str) -> None:
        e = self.escala
        self.draw.ellipse([x * e, y * e, (x + tam) * e, (y + tam) * e], fill=cor)

    def texto(
        self,
        x: float,
        y: float,
        txt: str,
        cor: str = "#222222",
        tam: int = 8,
        negrito: bool = False,
        ancora: str = "c",
    ) -> None:
        e = self.escala
        fonte = _carregar_fonte_pillow(tam * e, negrito)
        self.draw.text((x * e, y * e), txt, fill=cor, font=fonte, anchor=self._ANCORAS.get(ancora, "mm"))


class DesenhistaGantt:
    MARGEM_ESQ: int = 85
    MARGEM_SUP: int = 30
    LARGURA_TICK: int = 28
    ALTURA_TAREFA: int = 32
    ESPACO_TAREFA: int = 16
    ALTURA_EIXO_X: int = 26
    ALTURA_FAIXA_OFF: int = 22
    ALTURA_LEGENDA: int = 108

    ITENS_LEGENDA_LINHA_1 = [
        ("Sólido: Periódica Exec.", "#5DADE2", "SOLIDO"),
        ("Hachurado: Servidor Exec.", "#2E86C1", "SERVIDOR"),
        ("Tracejado: Aper./Esp. Exec.", "#48C9B0", "APERIODICA"),
    ]
    ITENS_LEGENDA_LINHA_2 = [
        ("Branco: Pronta", "white", "SOLIDO"),
        ("Pontilhado: Suspensa", "white", "PONTILHADO"),
        ("Colchete: CPU OFF", "white", "COLCHETE"),
    ]
    ITENS_LEGENDA_EVENTOS = [
        ("INGRESSO", "Ingresso"),
        ("TERMINO", "Término"),
        ("DEADLINE", "Perda de DeadLine"),
        ("SORTEIO", "Desempate por Sorteio"),
    ]

    def _dimensoes(self, dados_gantt: DadosGanttDTO) -> Tuple[int, int, int, int, int, int, int]:
        passo_y = self.ALTURA_TAREFA + self.ESPACO_TAREFA
        y_eixo_x = self.MARGEM_SUP + len(dados_gantt.tarefas_eixo_y) * passo_y
        x_final = self.MARGEM_ESQ + dados_gantt.max_tick * self.LARGURA_TICK
        y_faixa_off = y_eixo_x + self.ALTURA_EIXO_X + 10
        y_legenda = y_faixa_off + self.ALTURA_FAIXA_OFF + 8
        largura = max(x_final + 80, 980)
        altura = y_legenda + self.ALTURA_LEGENDA + 20
        return passo_y, y_eixo_x, x_final, y_faixa_off, y_legenda, largura, altura

    def desenhar_no_canvas(self, canvas: Any, dados_gantt: DadosGanttDTO) -> None:
        canvas.delete("all")
        if not dados_gantt.tarefas_eixo_y:
            canvas.configure(scrollregion=(0, 0, 0, 0))
            return
        *_, largura, altura = self._dimensoes(dados_gantt)
        self._renderizar(_SuperficieCanvas(canvas), dados_gantt)
        canvas.configure(scrollregion=(0, 0, largura, altura))

    def exportar_para_arquivo(self, caminho_arquivo: str, dados_gantt: DadosGanttDTO) -> None:
        if not dados_gantt.tarefas_eixo_y:
            return
        *_, largura, altura = self._dimensoes(dados_gantt)
        escala = 1 if largura > 16000 else 2
        img = Image.new("RGBA", (largura * escala, altura * escala), (255, 255, 255, 255))
        self._renderizar(_SuperficiePillow(ImageDraw.Draw(img), escala=escala), dados_gantt)
        img.convert("RGB").save(caminho_arquivo)

    def _renderizar(self, sup: _SuperficieDesenho, dados: DadosGanttDTO) -> None:
        tarefas = dados.tarefas_eixo_y
        conjunto_ids = set(tarefas)
        indice_y = {tid: i for i, tid in enumerate(tarefas)}
        passo_y, y_eixo_x, x_final, y_faixa_off, y_legenda, *_ = self._dimensoes(dados)

        for tid, i in indice_y.items():
            y = self.MARGEM_SUP + i * passo_y + self.ALTURA_TAREFA / 2
            sup.texto(self.MARGEM_ESQ - 12, y, _rotulo_eixo_y(tid, conjunto_ids), cor="#111111", tam=10, negrito=True, ancora="e")

        sup.linha(self.MARGEM_ESQ, self.MARGEM_SUP - 6, self.MARGEM_ESQ, y_eixo_x, "#222222", larg=2)
        sup.linha(self.MARGEM_ESQ, y_eixo_x, x_final, y_eixo_x, "#222222", larg=2)

        for tck in range(dados.max_tick + 1):
            x = self.MARGEM_ESQ + tck * self.LARGURA_TICK
            if tck > 0:
                sup.linha(x, self.MARGEM_SUP - 4, x, y_eixo_x, "#d4d4d4", larg=1, tracejado=(2, 2))
            sup.linha(x, y_eixo_x, x, y_eixo_x + 5, "#222222", larg=2)
            sup.texto(x, y_eixo_x + 14, str(tck), cor="#222222", tam=8 if tck >= 100 else 9, negrito=True)

        for seg in dados.segmentos:
            if seg.id_tarefa in indice_y:
                self._desenhar_segmento(sup, seg, self.MARGEM_SUP + indice_y[seg.id_tarefa] * passo_y)

        ingressos: Set[Tuple[str, int]] = {(e.id_tarefa, e.tick) for e in dados.eventos if e.tipo == "INGRESSO"}
        for ev in dados.eventos:
            if ev.id_tarefa in indice_y:
                y_topo = self.MARGEM_SUP + indice_y[ev.id_tarefa] * passo_y
                x = self.MARGEM_ESQ + ev.tick * self.LARGURA_TICK
                deslocar = ev.tipo == "DEADLINE" and (ev.id_tarefa, ev.tick) in ingressos
                self._desenhar_evento(sup, ev.tipo, x + (7 if deslocar else 0), y_topo)

        sup.texto(self.MARGEM_ESQ - 12, y_faixa_off, "CPU OFF", cor="#616161", tam=8, negrito=True, ancora="e")
        for seg_off in dados.segmentos_cpus_desligadas:
            self._desenhar_colchete_off(sup, seg_off, y_faixa_off)

        self._desenhar_legenda(sup, y_legenda, dados.resumo_cpus_desligadas)

    def _desenhar_segmento(self, sup: _SuperficieDesenho, seg: SegmentoGanttDTO, y_ini: float) -> None:
        y_fim = y_ini + self.ALTURA_TAREFA
        x_ini = self.MARGEM_ESQ + seg.tick_inicio * self.LARGURA_TICK
        x_fim = self.MARGEM_ESQ + seg.tick_fim * self.LARGURA_TICK
        traco = (5, 3) if seg.estilo_execucao == "APERIODICA" else None

        sup.retangulo(x_ini, y_ini, x_fim, y_fim, seg.cor_preenchimento, seg.cor_borda, seg.largura_borda, traco)

        if seg.estilo_execucao == "SERVIDOR":
            cor_h = "#EAECEE" if seg.cor_texto == "white" else "#1C2833"
            for ax, ay, bx, by in _calcular_linhas_hachura(x_ini, y_ini, x_fim, y_fim, 8):
                sup.linha(ax, ay, bx, by, cor_h, larg=1)
            sup.retangulo(x_ini, y_ini, x_fim, y_fim, None, seg.cor_borda, seg.largura_borda)
        elif seg.estilo_execucao == "APERIODICA" and (x_fim - x_ini) > 6:
            sup.retangulo(x_ini + 2, y_ini + 2, x_fim - 2, y_fim - 2, None, seg.cor_texto, 1, (3, 2))

        if seg.pontilhado:
            for px in range(int(x_ini) + 3, int(x_fim) - 1, 6):
                for py in range(int(y_ini) + 3, int(y_fim) - 1, 6):
                    sup.ponto(px, py, 2, "black")

        if seg.texto:
            cx, cy = (x_ini + x_fim) / 2, (y_ini + y_fim) / 2
            if seg.estilo_execucao == "SERVIDOR" and seg.cor_preenchimento:
                sup.retangulo(cx - 10, cy - 6, cx + 10, cy + 6, seg.cor_preenchimento, None, 0)
            sup.texto(cx, cy, seg.texto, cor=seg.cor_texto, tam=8, negrito=True)

    def _desenhar_evento(self, sup: _SuperficieDesenho, tipo: str, x: float, y_topo: float) -> None:
        y_base = y_topo + self.ALTURA_TAREFA
        if tipo == "INGRESSO":
            sup.linha(x, y_topo - 11, x, y_topo, "#1E8449", larg=2)
            sup.poligono([(x - 4, y_topo - 5), (x + 4, y_topo - 5), (x, y_topo)], "#1E8449")
        elif tipo == "TERMINO":
            sup.linha(x, y_base, x, y_base + 11, "#1F618D", larg=2)
            sup.poligono([(x - 4, y_base + 5), (x + 4, y_base + 5), (x, y_base)], "#1F618D")
        elif tipo == "DEADLINE":
            sup.poligono([(x - 5, y_topo - 12), (x + 5, y_topo - 12), (x, y_topo - 2)], "#C0392B", borda="black")
            sup.texto(x, y_topo - 16, "!", cor="#C0392B", tam=8, negrito=True)
        elif tipo == "SORTEIO":
            cx, cy = x + 6, y_topo + 7
            sup.poligono([(cx, cy - 5), (cx + 5, cy), (cx, cy + 5), (cx - 5, cy)], "#F39C12", borda="black")

    def _desenhar_colchete_off(self, sup: _SuperficieDesenho, seg: SegmentoGanttDTO, y_centro: float) -> None:
        x_ini = self.MARGEM_ESQ + seg.tick_inicio * self.LARGURA_TICK + 1
        x_fim = self.MARGEM_ESQ + seg.tick_fim * self.LARGURA_TICK - 1
        if x_fim <= x_ini:
            return
        sup.linha(x_ini, y_centro, x_fim, y_centro, "#7F8C8D", larg=2, tracejado=(3, 2))
        sup.linha(x_ini, y_centro - 4, x_ini, y_centro + 4, "#7F8C8D", larg=2)
        sup.linha(x_fim, y_centro - 4, x_fim, y_centro + 4, "#7F8C8D", larg=2)
        if seg.texto:
            sup.texto((x_ini + x_fim) / 2, y_centro - 8, seg.texto, cor="#424949", tam=8, negrito=True)

    def _desenhar_legenda(self, sup: _SuperficieDesenho, y_legenda: float, resumo_off: str) -> None:
        sup.texto(self.MARGEM_ESQ, y_legenda, "LEGENDA:", cor="#111111", tam=9, negrito=True, ancora="w")
        self._desenhar_amostras_legenda(sup, y_legenda, self.ITENS_LEGENDA_LINHA_1)
        self._desenhar_amostras_legenda(sup, y_legenda + 22, self.ITENS_LEGENDA_LINHA_2)

        y_ev = y_legenda + 44
        sup.texto(self.MARGEM_ESQ, y_ev, "EVENTOS:", cor="#111111", tam=9, negrito=True, ancora="w")
        cx = self.MARGEM_ESQ + 80
        for tipo, rotulo in self.ITENS_LEGENDA_EVENTOS:
            self._desenhar_icone_evento_legenda(sup, tipo, cx, y_ev)
            sup.texto(cx + 14, y_ev, rotulo, cor="#222222", tam=8, ancora="w")
            cx += 178

        if resumo_off:
            sup.texto(
                self.MARGEM_ESQ,
                y_ev + 22,
                f"TEMPO DE CPUS DESLIGADAS:   {resumo_off}",
                cor="#333333",
                tam=9,
                negrito=True,
                ancora="w",
            )

    @staticmethod
    def _desenhar_amostras_legenda(
        sup: _SuperficieDesenho, y_centro: float, itens: List[Tuple[str, str, str]]
    ) -> None:
        x = DesenhistaGantt.MARGEM_ESQ + 72
        for texto, cor, estilo in itens:
            x0, y0, x1, y1 = x, y_centro - 7, x + 16, y_centro + 7
            if estilo == "COLCHETE":
                sup.linha(x, y_centro, x + 18, y_centro, "#7F8C8D", larg=2, tracejado=(3, 2))
                sup.linha(x, y_centro - 4, x, y_centro + 4, "#7F8C8D", larg=2)
                sup.linha(x + 18, y_centro - 4, x + 18, y_centro + 4, "#7F8C8D", larg=2)
            elif estilo == "APERIODICA":
                sup.retangulo(x0, y0, x1, y1, cor, "black", 2, (3, 2))
            elif estilo == "SERVIDOR":
                sup.retangulo(x0, y0, x1, y1, cor, "black", 2)
                for ax, ay, bx, by in _calcular_linhas_hachura(x0, y0, x1, y1, 5):
                    sup.linha(ax, ay, bx, by, "white", larg=1)
                sup.retangulo(x0, y0, x1, y1, None, "black", 2)
            else:
                sup.retangulo(x0, y0, x1, y1, cor, "black", 1)
                if estilo == "PONTILHADO":
                    for px in range(int(x) + 3, int(x) + 15, 4):
                        for py in range(int(y_centro) - 4, int(y_centro) + 6, 4):
                            sup.ponto(px, py, 1.5, "black")
            sup.texto(x + 24, y_centro, texto, cor="#222222", tam=8, ancora="w")
            x += 235

    @staticmethod
    def _desenhar_icone_evento_legenda(sup: _SuperficieDesenho, tipo: str, cx: float, y: float) -> None:
        if tipo == "INGRESSO":
            sup.linha(cx, y - 6, cx, y + 5, "#1E8449", larg=2)
            sup.poligono([(cx - 4, y), (cx + 4, y), (cx, y + 6)], "#1E8449")
        elif tipo == "TERMINO":
            sup.linha(cx, y + 6, cx, y - 5, "#1F618D", larg=2)
            sup.poligono([(cx - 4, y), (cx + 4, y), (cx, y - 6)], "#1F618D")
        elif tipo == "DEADLINE":
            sup.poligono([(cx - 5, y - 2), (cx + 5, y - 2), (cx, y + 6)], "#C0392B", borda="black")
            sup.texto(cx, y - 6, "!", cor="#C0392B", tam=8, negrito=True)
        elif tipo == "SORTEIO":
            sup.poligono([(cx, y - 5), (cx + 5, y), (cx, y + 5), (cx - 5, y)], "#F39C12", borda="black")
