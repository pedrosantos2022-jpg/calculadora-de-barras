"""
Zoom, deslocamento e ajuste de tela.

Este módulo é só matemática (não importa matplotlib nem Tk), então dá para testar sem janela.

A VISTA é a parte do desenho que aparece na tela, descrita por um centro (cx, cy) e uma altura
visível, em unidades do desenho. A largura sai da altura e da proporção da área de desenho
(largura / altura em pixels), então a escala é a mesma nos dois eixos (sem distorção).

Dois modos:
  - AUTOMÁTICA: a vista acompanha o conteúdo (é o "ajuste de tela"). É o estado inicial e o
    que o botão Ajustar restaura.
  - MANUAL: depois de um zoom ou deslocamento, a vista fica onde o usuário a deixou, mesmo que o
    desenho cresça.

O zoom mantém fixo o ponto sob o cursor: o ponto do desenho que estava debaixo do mouse continua
debaixo dele depois de ampliar ou reduzir.
"""

from __future__ import annotations

# (x mínimo, x máximo, y mínimo, y máximo) do conteúdo, já com margem
Caixa = tuple[float, float, float, float]

PASSO_ZOOM = 1.25        # fator de cada clique de zoom (e de cada "dente" da roda do mouse)
FATOR_LIMITE = 40.0      # o quanto dá para aproximar ou afastar em relação ao ajuste automático


class Vista:
    """Centro e altura da região visível. Altura None significa vista automática."""

    def __init__(self) -> None:
        self.centro: tuple[float, float] | None = None
        self.altura: float | None = None

    # ----- estado -----

    @property
    def automatica(self) -> bool:
        """True enquanto a vista acompanha o conteúdo."""
        return self.altura is None

    def ajustar(self) -> None:
        """Volta ao modo automático (ajuste de tela)."""
        self.centro = None
        self.altura = None

    # ----- cálculo da vista -----

    @staticmethod
    def ajuste(caixa: Caixa, razao: float) -> tuple[float, float, float]:
        """(cx, cy, altura) da vista que mostra a caixa inteira numa área com largura/altura = razao."""
        x0, x1, y0, y1 = caixa
        largura = max(x1 - x0, 1e-9)
        altura = max(y1 - y0, 1e-9)
        return ((x0 + x1) / 2, (y0 + y1) / 2, max(altura, largura / razao))

    def parametros(self, caixa: Caixa, razao: float) -> tuple[float, float, float]:
        """(cx, cy, altura) da vista atual: a do ajuste se for automática, senão a guardada."""
        if self.automatica:
            return self.ajuste(caixa, razao)
        assert self.centro is not None and self.altura is not None
        return (self.centro[0], self.centro[1], self.altura)

    def limites(self, caixa: Caixa, razao: float) -> Caixa:
        """(x0, x1, y0, y1) da região visível."""
        cx, cy, altura = self.parametros(caixa, razao)
        meia_largura = altura * razao / 2
        return (cx - meia_largura, cx + meia_largura, cy - altura / 2, cy + altura / 2)

    def nivel(self, caixa: Caixa, razao: float) -> float:
        """Zoom em relação ao ajuste de tela: 1,0 = ajustado; 2,0 = o dobro do tamanho."""
        return self.ajuste(caixa, razao)[2] / self.parametros(caixa, razao)[2]

    # ----- operações -----

    def zoom(self, fator: float, caixa: Caixa, razao: float, ponto: tuple[float, float] | None = None,
             altura_minima: float = 0.0) -> float:
        """Amplia (fator > 1) ou reduz (fator < 1) mantendo fixo o `ponto` (por padrão, o centro).

        Devolve o fator realmente aplicado, que é 1,0 se a vista já estava no limite.
        O zoom fica entre 1/FATOR_LIMITE e FATOR_LIMITE do ajuste automático, e a altura visível
        nunca fica menor que `altura_minima`.
        """
        cx, cy, altura = self.parametros(caixa, razao)
        altura_auto = self.ajuste(caixa, razao)[2]
        piso = max(altura_auto / FATOR_LIMITE, altura_minima)
        teto = max(altura_auto * FATOR_LIMITE, piso)
        nova = min(max(altura / fator, piso), teto)
        efetivo = altura / nova
        px, py = ponto if ponto is not None else (cx, cy)
        # o ponto fixo mantém sua posição relativa na tela: c' = p + (c - p) / fator
        self.centro = (px + (cx - px) / efetivo, py + (cy - py) / efetivo)
        self.altura = nova
        return efetivo

    def deslocar(self, dx: float, dy: float, caixa: Caixa, razao: float) -> None:
        """Move a vista (dx, dy) em unidades do desenho, passando para o modo manual."""
        cx, cy, altura = self.parametros(caixa, razao)
        self.centro = (cx + dx, cy + dy)
        self.altura = altura


# ---------------------------------------------------------------------------
# Versões para um eixo qualquer do matplotlib (usadas na tela de resultados)
# ---------------------------------------------------------------------------

def zoom_limites(xlim, ylim, fator: float, ponto=None):
    """Novos limites (xlim, ylim) depois de um zoom, mantendo fixo o `ponto` (por padrão, o centro)."""
    x0, x1 = xlim
    y0, y1 = ylim
    px, py = ponto if ponto is not None else ((x0 + x1) / 2, (y0 + y1) / 2)
    return ((px + (x0 - px) / fator, px + (x1 - px) / fator),
            (py + (y0 - py) / fator, py + (y1 - py) / fator))


def zoom_eixo(ax, fator: float, ponto=None) -> None:
    """Aplica um zoom ao eixo `ax` do matplotlib e agenda o redesenho."""
    xlim, ylim = zoom_limites(ax.get_xlim(), ax.get_ylim(), fator, ponto)
    if not (1e-9 < xlim[1] - xlim[0] < 1e9):          # evita zoom absurdo (de perder o desenho)
        return
    ax.set_xlim(xlim)
    ax.set_ylim(ylim)
    ax.figure.canvas.draw_idle()


def deslocar_eixo(ax, dx_pixels: float, dy_pixels: float, limites_iniciais) -> None:
    """Move o eixo `ax` por (dx, dy) pixels a partir dos `limites_iniciais` ((x0, x1), (y0, y1)).

    Arrastar para a direita leva o desenho para a direita (os limites andam para a esquerda).
    """
    caixa = ax.get_window_extent()
    (x0, x1), (y0, y1) = limites_iniciais
    dx = dx_pixels * (x1 - x0) / max(caixa.width, 1.0)
    dy = dy_pixels * (y1 - y0) / max(caixa.height, 1.0)
    ax.set_xlim(x0 - dx, x1 - dx)
    ax.set_ylim(y0 - dy, y1 - dy)
    ax.figure.canvas.draw_idle()


def ativar_roda_e_arrasto(fig, ax) -> None:
    """Liga, na figura, o zoom pela roda do mouse (no ponto do cursor) e o deslocamento arrastando
    com o botão direito ou do meio. Só age quando o cursor está sobre `ax`."""
    estado: dict = {}

    def ao_rolar(ev):
        if ev.inaxes is not ax or ev.xdata is None:
            return
        passo = PASSO_ZOOM if ev.step > 0 else 1 / PASSO_ZOOM
        zoom_eixo(ax, passo, (ev.xdata, ev.ydata))

    def ao_apertar(ev):
        if ev.inaxes is ax and ev.button in (2, 3):
            estado["inicio"] = (ev.x, ev.y, ax.get_xlim(), ax.get_ylim())

    def ao_mover(ev):
        if "inicio" in estado:
            x, y, xlim, ylim = estado["inicio"]
            deslocar_eixo(ax, ev.x - x, ev.y - y, (xlim, ylim))

    def ao_soltar(_ev):
        estado.pop("inicio", None)

    fig.canvas.mpl_connect("scroll_event", ao_rolar)
    fig.canvas.mpl_connect("button_press_event", ao_apertar)
    fig.canvas.mpl_connect("motion_notify_event", ao_mover)
    fig.canvas.mpl_connect("button_release_event", ao_soltar)
