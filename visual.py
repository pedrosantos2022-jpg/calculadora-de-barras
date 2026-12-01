"""
Apresentação visual dos resultados (matplotlib).

Uma janela única: um menu à esquerda escolhe a visão (estrutura, reações,
momento, cortante, normal, deformada) e a área principal mostra o gráfico.
Também gera imagens PNG de cada visão e um relatório em PDF.

Os valores chegam já na convenção de engenharia (ver modelo.py). Este módulo
só desenha; não inverte sinais.
"""

from __future__ import annotations

import math
from pathlib import Path

import matplotlib
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.colors import to_rgba
from matplotlib.patches import Arc, Circle, FancyArrowPatch, Patch, Polygon, Rectangle
from matplotlib.widgets import RadioButtons

from modelo import Apoio, Estrutura, Resultado, agrupar_nos, escala
from vista import ativar_roda_e_arrasto

# Cores (hex) da paleta de referência do skill dataviz
FUNDO = "#f9f9f7"          # página
SUPERFICIE = "#fcfcfb"     # área do gráfico
TEXTO = "#0b0b0b"          # tinta primária
TEXTO2 = "#52514e"         # tinta secundária (apoios e rótulos)
MUDO = "#898781"           # estrutura de referência e eixos
GRADE = "#e1e0d9"          # grade suave
AZUL = "#2a78d6"           # barras e esforço positivo
VERMELHO = "#e34948"       # esforço negativo e erro
LARANJA = "#eb6834"        # cargas e avisos
VERDE = "#0ca30c"          # selo de equilíbrio OK
CRITICO = "#d03b3b"        # selo de equilíbrio com erro

VISOES = ["Estrutura", "Reações", "Momento fletor", "Cortante", "Normal", "Deformada"]


def configurar_estilo():
    """Aplica fonte e cores base em todas as figuras criadas depois."""
    plt.rcParams.update({
        "font.family": "sans-serif",
        "font.sans-serif": ["Segoe UI", "Arial", "DejaVu Sans"],
        "figure.facecolor": FUNDO,
        "axes.facecolor": SUPERFICIE,
        "text.color": TEXTO,
    })


# ---------------------------------------------------------------------------
# Peças básicas
# ---------------------------------------------------------------------------

def _seta(ax, cauda, ponta, cor, lw=2.0):
    """Seta de cauda até ponta, com cabeça triangular."""
    ax.add_patch(FancyArrowPatch(cauda, ponta, arrowstyle="-|>", mutation_scale=14,
                                 color=cor, lw=lw, shrinkA=0, shrinkB=0, zorder=6))


def _unitario(a, b):
    """Direção unitária de a para b, e a normal (giro de 90° anti-horário)."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    comp = math.hypot(dx, dy) or 1.0
    e = (dx / comp, dy / comp)
    return e, (-e[1], e[0]), comp


def direcao_externa(ponto, segmentos):
    """Direção unitária que sai da estrutura em `ponto`: oposta à média das barras que chegam nele.

    segmentos: lista de pares de pontos (início, fim) das barras. Sem barras no ponto: para baixo.
    """
    sx = sy = 0.0
    for a, b in segmentos:
        outro = b if a == ponto else a if b == ponto else None
        if outro is None:
            continue
        d = math.hypot(outro[0] - ponto[0], outro[1] - ponto[1]) or 1.0
        sx += (outro[0] - ponto[0]) / d
        sy += (outro[1] - ponto[1]) / d
    if math.hypot(sx, sy) < 1e-9:
        return (0.0, -1.0)
    # alinha ao eixo dominante: a parede do engaste fica sempre horizontal ou vertical
    # (num canto com barras em x e y, empate: a parede vai embaixo/em cima)
    if abs(sx) > abs(sy) + 1e-9:
        return (-1.0 if sx > 0 else 1.0, 0.0)
    return (0.0, -1.0 if sy >= 0 else 1.0)


def _apoio(ax, p, apoio: Apoio, h: float, ext=None):
    """Desenha o símbolo de apoio. Restrição vertical: símbolo abaixo do nó. Horizontal: à esquerda.

    ext: direção que sai da estrutura no nó (usada pelo engaste, que acompanha a barra).
    """
    x, y = p
    vertical = apoio.direcao != "horizontal"

    if apoio.tipo in ("articulado", "rolete"):
        if vertical:
            tri = [(x, y), (x - 0.6 * h, y - h), (x + 0.6 * h, y - h)]
        else:
            tri = [(x, y), (x - h, y - 0.6 * h), (x - h, y + 0.6 * h)]
        ax.add_patch(Polygon(tri, closed=True, facecolor=SUPERFICIE, edgecolor=TEXTO2, lw=1.6, zorder=4))
        if vertical:   # linha de chão
            ax.plot([x - h, x + h], [y - h, y - h], color=TEXTO2, lw=1.6, zorder=4, solid_capstyle="butt")
        else:
            ax.plot([x - h, x - h], [y - h, y + h], color=TEXTO2, lw=1.6, zorder=4, solid_capstyle="butt")
        if apoio.tipo == "rolete":   # dois roletes sob o triângulo
            for k in (-0.4, 0.4):
                if vertical:
                    ax.add_patch(Circle((x + k * h, y - 1.35 * h), 0.14 * h, facecolor=SUPERFICIE,
                                        edgecolor=TEXTO2, lw=1.4, zorder=4))
                else:
                    ax.add_patch(Circle((x - 1.35 * h, y + k * h), 0.14 * h, facecolor=SUPERFICIE,
                                        edgecolor=TEXTO2, lw=1.4, zorder=4))

    elif apoio.tipo == "fixo":   # engaste: parede grossa no nó, com hachura do lado de fora
        dx, dy = ext if ext is not None else (0.0, -1.0)     # direção que sai da estrutura
        norma = math.hypot(dx, dy) or 1.0
        dx, dy = dx / norma, dy / norma
        px, py = -dy, dx                                       # perpendicular: direção ao longo da parede
        ax.plot([x - px * h, x + px * h], [y - py * h, y + py * h], color=TEXTO2, lw=3,
                zorder=4, solid_capstyle="butt")
        for k in range(-3, 4):                                 # traços inclinados, para fora da parede
            bx, by = x + px * k * h / 3, y + py * k * h / 3
            ax.plot([bx, bx + dx * 0.55 * h - px * 0.35 * h], [by, by + dy * 0.55 * h - py * 0.35 * h],
                    color=TEXTO2, lw=1.1, zorder=4)

    elif apoio.tipo == "mola":   # zigue-zague entre o nó e o chão
        if vertical:
            pts = [(x, y)] + [(x + (0.35 * h if i % 2 else -0.35 * h), y - (0.25 + 0.22 * i) * h) for i in range(5)]
            pts += [(x, y - 1.35 * h)]
            ax.plot([p[0] for p in pts], [p[1] for p in pts], color=TEXTO2, lw=1.8, zorder=4)
            ax.plot([x - h, x + h], [y - 1.35 * h, y - 1.35 * h], color=TEXTO2, lw=1.6, zorder=4)
        else:
            pts = [(x, y)] + [(x - (0.25 + 0.22 * i) * h, y + (0.35 * h if i % 2 else -0.35 * h)) for i in range(5)]
            pts += [(x - 1.35 * h, y)]
            ax.plot([p[0] for p in pts], [p[1] for p in pts], color=TEXTO2, lw=1.8, zorder=4)
            ax.plot([x - 1.35 * h, x - 1.35 * h], [y - h, y + h], color=TEXTO2, lw=1.6, zorder=4)


def _enquadrar(ax, coords, tam, unidade_comprimento: str):
    """Limites com margem, grade discreta e eixos com unidade de comprimento."""
    xs = [p[0] for p in coords.values()]
    ys = [p[1] for p in coords.values()]
    margem = 0.45 * tam
    ax.set_xlim(min(xs) - margem, max(xs) + margem)
    ax.set_ylim(min(ys) - margem, max(ys) + margem)
    ax.set_aspect("equal")
    ax.set_axis_on()
    ax.grid(True, color=GRADE, lw=0.6, zorder=0)
    for borda in ax.spines.values():
        borda.set_visible(False)
    ax.tick_params(labelsize=8, colors=MUDO, length=0)
    ax.set_xlabel(f"x ({unidade_comprimento})", color=MUDO, fontsize=9)
    ax.set_ylabel(f"y ({unidade_comprimento})", color=MUDO, fontsize=9)


def _titulo(ax, texto: str):
    """Título padrão de todas as visões."""
    ax.set_title(texto, loc="left", color=TEXTO, fontsize=15, fontweight="bold", pad=14)


# ---------------------------------------------------------------------------
# Visões
# ---------------------------------------------------------------------------

def desenhar_estrutura(ax, est: Estrutura, problemas=(), resultado: Resultado | None = None,
                       reacoes: bool = False, titulo: str = "Estrutura"):
    """Desenha barras, nós, apoios, cargas, rótulas e (opcional) as reações."""
    if resultado is not None:
        coords, pares = resultado.coords, resultado.pares
    else:
        coords, pares, _ = agrupar_nos(est.barras)
    if not coords:
        ax.text(0.5, 0.5, "Sem geometria para mostrar", ha="center", va="center", color=TEXTO2)
        return
    tam = escala(est.barras)
    h = 0.045 * tam
    fu = est.unidades.forca
    mu = est.unidades.momento
    lu = est.unidades.comprimento

    erros_barra = {p.alvo[1] for p in problemas if p.alvo and p.alvo[0] == "barra" and p.nivel == "erro"}
    avisos_barra = {p.alvo[1] for p in problemas if p.alvo and p.alvo[0] == "barra" and p.nivel == "aviso"}

    # barras
    for i, (a, b) in enumerate(pares, start=1):
        cor = VERMELHO if i in erros_barra else LARANJA if i in avisos_barra else AZUL
        (xa, ya), (xb, yb) = coords[a], coords[b]
        ax.plot([xa, xb], [ya, yb], color=cor, lw=6, solid_capstyle="round", zorder=2)
        e, n, _ = _unitario((xa, ya), (xb, yb))
        mx, my = (xa + xb) / 2, (ya + yb) / 2
        # rótulo da barra do lado oposto ao da normal: as cargas costumam ficar do outro lado
        ax.text(mx - n[0] * 0.09 * tam, my - n[1] * 0.09 * tam, f"B{i}", color=TEXTO2,
                fontsize=10, ha="center", va="center")

    # rótulas: círculo vazio na extremidade da barra
    if est_tem_rotulas := any(b.rotula_inicio or b.rotula_fim for b in est.barras):
        for i, (barra, (a, b)) in enumerate(zip(est.barras, pares), start=1):
            if barra.rotula_inicio:
                ax.scatter([coords[a][0]], [coords[a][1]], s=130, facecolor=SUPERFICIE,
                           edgecolor=AZUL, linewidths=2, zorder=6)
            if barra.rotula_fim:
                ax.scatter([coords[b][0]], [coords[b][1]], s=130, facecolor=SUPERFICIE,
                           edgecolor=AZUL, linewidths=2, zorder=6)

    # apoios
    segmentos = [(coords[a], coords[b]) for a, b in pares]   # para o engaste seguir a direção das barras
    for no, apoio in est.apoios.items():
        if no in coords and apoio.tipo != "livre":
            _apoio(ax, coords[no], apoio, h, ext=direcao_externa(coords[no], segmentos))

    # nós
    for no, (x, y) in coords.items():
        ax.scatter([x], [y], s=70, facecolor=SUPERFICIE, edgecolor=TEXTO, linewidths=1.8, zorder=5)
        # rótulo no canto superior esquerdo do nó, longe dos valores de reação (à direita e embaixo)
        ax.annotate(f"N{no}", (x, y), xytext=(-9, 9), textcoords="offset points", color=TEXTO2,
                    fontsize=10, ha="right", va="bottom")

    # cargas
    for carga in est.cargas:
        if carga.tipo == "concentrada" and carga.no in coords:
            rad = math.radians(carga.angulo % 360)
            x, y = coords[carga.no]
            ux, uy = math.cos(rad), math.sin(rad)
            comprimento = 2.6 * h
            cauda = (x - ux * comprimento, y - uy * comprimento)
            _seta(ax, cauda, (x, y), LARANJA)
            ax.text(cauda[0] - 0.3 * h, cauda[1] + 0.5 * h, f"F = {carga.valor:g} {fu}",
                    color=TEXTO, fontsize=10, ha="right", va="bottom")
        elif carga.tipo == "momento" and carga.no in coords:
            x, y = coords[carga.no]
            r = 1.6 * h
            ax.add_patch(Arc((x, y), 2 * r, 2 * r, theta1=40, theta2=320, color=LARANJA, lw=2, zorder=6))
            t = math.radians(320)
            _seta(ax, (x + r * math.cos(t - 0.12), y + r * math.sin(t - 0.12)),
                  (x + r * math.cos(t), y + r * math.sin(t)), LARANJA)
            ax.text(x, y + 2.1 * r, f"M = {carga.valor:g} {mu}", color=TEXTO, fontsize=10, ha="center")
        elif carga.tipo == "distribuida" and carga.barra and 1 <= carga.barra <= len(pares):
            a, b = pares[carga.barra - 1]
            (xa, ya), (xb, yb) = coords[a], coords[b]
            e, n, _ = _unitario((xa, ya), (xb, yb))
            if carga.referencia == "vertical":
                dx, dy = 0.0, (-1.0 if carga.valor < 0 else 1.0)
            else:
                sinal = -1.0 if carga.valor < 0 else 1.0
                dx, dy = n[0] * sinal, n[1] * sinal
            comp = 2.0 * h
            topo = []
            for k in range(9):
                t = (k + 0.5) / 9
                px, py = xa + (xb - xa) * t, ya + (yb - ya) * t
                cauda = (px - dx * comp, py - dy * comp)
                _seta(ax, cauda, (px, py), LARANJA, lw=1.4)
                topo.append(cauda)
            ax.plot([p[0] for p in topo], [p[1] for p in topo], color=LARANJA, lw=1.4, zorder=5)
            meio = topo[len(topo) // 2]
            ax.text(meio[0] - dx * 0.9 * h, meio[1] - dy * 0.9 * h, f"q = {carga.valor:g} {fu}/{lu}",
                    color=TEXTO, fontsize=10, ha="center", va="center")

    # reações no sentido físico (já convertidas no cálculo)
    if reacoes and resultado is not None:
        for no, r in resultado.reacoes.items():
            if no not in coords:
                continue
            x, y = coords[no]
            fx, fy = r["Fx"], r["Fy"]
            if abs(fy) > 1e-9 * tam:
                cauda = (x, y - 3 * h) if fy > 0 else (x, y + 3 * h)
                _seta(ax, cauda, (x, y), AZUL)
                ax.text(cauda[0] + 0.5 * h, cauda[1], f"{fy:.3g} {fu}", color=AZUL, fontsize=10,
                        ha="left", va="center", fontweight="bold")
            if abs(fx) > 1e-9 * tam:
                cauda = (x + 3 * h, y) if fx < 0 else (x - 3 * h, y)
                _seta(ax, cauda, (x, y), AZUL)
                ax.text(cauda[0], cauda[1] + 0.6 * h, f"{fx:.3g} {fu}", color=AZUL, fontsize=10,
                        ha="center", fontweight="bold")

    _titulo(ax, titulo)
    _enquadrar(ax, coords, tam, lu)


def desenhar_diagrama(ax, res: Resultado, chave: str, titulo: str, unidade: str, lu: str = "m"):
    """Diagrama de esforço (M, Q ou N). Azul = positivo, vermelho = negativo.

    Mostra o valor máximo e o mínimo de cada barra, para leitura direta.
    """
    coords = res.coords
    tam = max(math.dist(coords[a], coords[b]) for a, b in res.pares) or 1.0
    maior = res.maximos.get(chave, 0.0)

    # estrutura em cinza, como referência
    for a, b in res.pares:
        (xa, ya), (xb, yb) = coords[a], coords[b]
        ax.plot([xa, xb], [ya, yb], color=MUDO, lw=2.5, solid_capstyle="round", zorder=2)

    if maior == 0:   # esforço nulo em toda a estrutura: não há diagrama a desenhar
        ax.text(0.5, 0.62, f"{titulo} nula em todas as barras", transform=ax.transAxes,
                ha="center", va="center", fontsize=13, color=TEXTO2)
        _titulo(ax, f"{titulo} ({unidade})")
        _enquadrar(ax, coords, tam, lu)
        return

    fator = 0.22 * tam / maior
    # Momento é desenhado do lado da tração (para baixo da viga, na convenção de engenharia);
    # força normal e cortante são desenhadas do lado positivo da normal da barra.
    lado = -1.0 if chave == "M" else 1.0
    for i, (a, b) in enumerate(res.pares, start=1):
        dados = res.barras[i]
        valores = list(dados[chave])
        (xa, ya), (xb, yb) = coords[a], coords[b]
        e, n, _ = _unitario((xa, ya), (xb, yb))
        n = (n[0] * lado, n[1] * lado)
        m = len(valores)
        s = [dados["length"] * k / (m - 1) for k in range(m)] if m > 1 else [0.0]
        base = [(xa + e[0] * sk, ya + e[1] * sk) for sk in reversed(s)]
        for sinal, cor in ((1, AZUL), (-1, VERMELHO)):
            rec = [max(v, 0.0) if sinal > 0 else min(v, 0.0) for v in valores]
            if not any(rec):
                continue
            curva = [(xa + e[0] * sk + n[0] * r * fator, ya + e[1] * sk + n[1] * r * fator)
                     for sk, r in zip(s, rec)]
            ax.add_patch(Polygon(curva + base, closed=True, facecolor=to_rgba(cor, 0.35),
                                 edgecolor=cor, lw=1.6, zorder=3))

        # rótulos: máximo e mínimo da barra (só se forem diferentes de zero)
        extremos = {"max": max(range(m), key=lambda t: valores[t]), "min": min(range(m), key=lambda t: valores[t])}
        for nome, j in extremos.items():
            v = valores[j]
            if abs(v) <= 1e-9 * maior:
                continue
            px = xa + e[0] * s[j] + n[0] * v * fator
            py = ya + e[1] * s[j] + n[1] * v * fator
            ax.annotate(f"{v:.3g}", (px, py), xytext=(0, 9 if v >= 0 else -13), textcoords="offset points",
                        ha="center", fontsize=9, fontweight="bold", color=TEXTO, zorder=7)

    ax.legend(handles=[Patch(facecolor=to_rgba(AZUL, 0.35), edgecolor=AZUL, label="positivo"),
                       Patch(facecolor=to_rgba(VERMELHO, 0.35), edgecolor=VERMELHO, label="negativo")],
              loc="upper right", frameon=False, fontsize=10)
    _titulo(ax, f"{titulo} ({unidade})")
    _enquadrar(ax, coords, tam, lu)


def desenhar_deformada(ax, est: Estrutura, res: Resultado):
    """Forma deformada ampliada (azul) sobre a original (pontilhada), com régua de escala.

    Em cada ponto da barra, o deslocamento é a interpolação dos deslocamentos dos nós
    somada à parte relativa da barra (u e w). Assim as barras continuam ligadas.
    """
    coords = res.coords
    lu = est.unidades.comprimento
    tam = max(math.dist(coords[a], coords[b]) for a, b in res.pares) or 1.0

    maior = max((math.hypot(d["ux"], d["uy"]) for d in res.deslocamentos.values()), default=0.0)
    for dados in res.barras.values():
        for u, w in zip(dados["u"], dados["w"]):
            maior = max(maior, abs(u), abs(w))
    fator = (0.1 * tam / maior) if maior > 0 else 0.0   # ampliação para a deformação aparecer

    for i, (a, b) in enumerate(res.pares, start=1):
        dados = res.barras[i]
        (xa, ya), (xb, yb) = coords[a], coords[b]
        e, n, comp = _unitario((xa, ya), (xb, yb))
        m = len(dados["u"])
        s = [comp * k / (m - 1) for k in range(m)] if m > 1 else [0.0]
        original = [(xa + e[0] * sk, ya + e[1] * sk) for sk in s]
        ua, ub = res.deslocamentos[a], res.deslocamentos[b]
        deformada = []
        for k, (p, u, w) in enumerate(zip(original, dados["u"], dados["w"])):
            t = k / (m - 1) if m > 1 else 0.0
            ux_no = (1 - t) * ua["ux"] + t * ub["ux"]
            uy_no = (1 - t) * ua["uy"] + t * ub["uy"]
            dx = ux_no + u * e[0] + w * n[0]
            dy = uy_no + u * e[1] + w * n[1]
            deformada.append((p[0] + fator * dx, p[1] + fator * dy))
        ax.plot([p[0] for p in original], [p[1] for p in original], color=MUDO, lw=1.8, ls=":", zorder=2)
        ax.plot([p[0] for p in deformada], [p[1] for p in deformada], color=AZUL, lw=3, zorder=3,
                solid_capstyle="round")

    # régua: um comprimento de referência no desenho e o deslocamento real que ele representa
    regua = 0.1 * tam
    xs = [p[0] for p in coords.values()]
    ys = [p[1] for p in coords.values()]
    x0, y0 = min(xs) - 0.3 * tam, min(ys) - 0.3 * tam
    ax.plot([x0, x0 + regua], [y0, y0], color=TEXTO, lw=2.5, solid_capstyle="butt", zorder=6)
    ax.text(x0, y0 - 0.06 * tam, f"régua = {regua / fator:.3g} {lu} de deslocamento real  (ampliação {fator:.3g}×)"
            if fator > 0 else "sem deslocamento", color=TEXTO2, fontsize=9, ha="left", va="top")

    ax.legend(handles=[plt.Line2D([], [], color=AZUL, lw=3, label="deformada (ampliada)"),
                       plt.Line2D([], [], color=MUDO, lw=1.8, ls=":", label="original")],
              loc="upper right", frameon=False, fontsize=10)
    _titulo(ax, f"Deformada ({lu})")
    _enquadrar(ax, coords, tam, lu)


def desenhar_visao(ax, nome: str, est: Estrutura, res: Resultado, problemas=()):
    """Desenha a visão escolhida no eixo dado (usado pela janela, pelas imagens e pelo PDF)."""
    ax.clear()
    ax.set_facecolor(SUPERFICIE)
    fu, mu, lu = est.unidades.forca, est.unidades.momento, est.unidades.comprimento
    if nome == "Estrutura":
        desenhar_estrutura(ax, est, problemas, res, reacoes=False, titulo="Estrutura")
    elif nome == "Reações":
        desenhar_estrutura(ax, est, problemas, res, reacoes=True, titulo="Reações nos apoios")
    elif nome == "Momento fletor":
        desenhar_diagrama(ax, res, "M", "Momento fletor", mu, lu)
    elif nome == "Cortante":
        desenhar_diagrama(ax, res, "Q", "Força cortante", fu, lu)
    elif nome == "Normal":
        desenhar_diagrama(ax, res, "N", "Força normal", fu, lu)
    elif nome == "Deformada":
        desenhar_deformada(ax, est, res)


def _texto_resumo(est: Estrutura, res: Resultado, problemas) -> list[tuple[str, str]]:
    """Linhas do painel de resumo: (texto, cor)."""
    m = res.maximos
    fu, mu, lu = est.unidades.forca, est.unidades.momento, est.unidades.comprimento
    linhas = [
        ("Resumo", TEXTO),
        (f"Maior reação:  {m['R']:.4g} {fu}", TEXTO),
        (f"Momento máx.:  {m['M']:.4g} {mu}", TEXTO),
        (f"Cortante máx.: {m['Q']:.4g} {fu}", TEXTO),
        (f"Normal máx.:   {m['N']:.4g} {fu}", TEXTO),
        (f"Desloc. máx.:  {m['u']:.4g} {lu}", TEXTO),
        ("", TEXTO),
    ]
    if res.equilibrio["ok"]:
        linhas.append(("Equilíbrio: OK", VERDE))
    else:
        linhas.append(("Equilíbrio: NÃO OK", CRITICO))
    avisos = sum(1 for p in problemas if p.nivel == "aviso")
    if avisos:
        linhas.append((f"{avisos} aviso(s) na validação", LARANJA))
    return linhas


def criar_janela_resultados(est: Estrutura, res: Resultado, problemas=(), fig=None):
    """Monta a tela de resultados (menu de visões, gráfico e resumo) SEM bloquear.

    Sem `fig`, cria uma janela própria do matplotlib. Com `fig`, desenha nessa figura, que
    pode estar dentro de outra janela (o editor mostra os resultados na própria janela dele).
    Devolve a figura.
    """
    configurar_estilo()
    if fig is None:
        fig = plt.figure(figsize=(13.5, 7.6))
        fig.canvas.manager.set_window_title("Calculadora estrutural")

    ax_menu = fig.add_axes([0.02, 0.56, 0.18, 0.36])
    ax_menu.set_facecolor(FUNDO)
    for borda in ax_menu.spines.values():          # sem moldura preta em volta do menu
        borda.set_visible(False)
    ax_menu.set_title("Visões", loc="left", color=TEXTO2, fontsize=11)
    menu = RadioButtons(ax_menu, VISOES, activecolor=AZUL)
    for rotulo in menu.labels:
        rotulo.set_fontsize(11)
        rotulo.set_color(TEXTO)

    ax_resumo = fig.add_axes([0.02, 0.06, 0.18, 0.40])
    ax_resumo.set_facecolor(FUNDO)
    ax_resumo.axis("off")
    for k, (texto, cor) in enumerate(_texto_resumo(est, res, problemas)):
        ax_resumo.text(0.0, 1.0 - 0.1 * k, texto, color=cor, fontsize=11,
                       fontweight="bold" if k == 0 or cor != TEXTO else "normal", transform=ax_resumo.transAxes)

    ax = fig.add_axes([0.23, 0.08, 0.72, 0.86])

    def trocar(nome):
        desenhar_visao(ax, nome, est, res, problemas)
        fig.canvas.draw_idle()

    menu.on_clicked(trocar)
    trocar(VISOES[0])
    fig._menu = menu        # guarda a referência: sem ela o menu deixa de responder
    # zoom pela roda do mouse e deslocamento com o botão direito, no gráfico
    ativar_roda_e_arrasto(fig, ax)
    fig._eixo_principal = ax                                  # os botões Zoom +/− da janela do editor agem nele
    fig._ajustar_visao = lambda: trocar(menu.value_selected)  # "Ajustar": redesenha a visão atual, que volta ao enquadramento
    return fig


def mostrar(est: Estrutura, res: Resultado, problemas=()):
    """Abre a janela de resultados e bloqueia até ela ser fechada (uso pelo terminal)."""
    criar_janela_resultados(est, res, problemas)
    plt.show()


# ---------------------------------------------------------------------------
# Exportação: imagens e relatório em PDF
# ---------------------------------------------------------------------------

def exportar_imagens(est: Estrutura, res: Resultado, problemas, pasta: Path, prefixo: str = "visao") -> list[Path]:
    """Salva uma imagem PNG de cada visão na pasta indicada. Devolve os caminhos criados."""
    configurar_estilo()
    pasta = Path(pasta)
    pasta.mkdir(parents=True, exist_ok=True)
    criados = []
    for k, nome in enumerate(VISOES, start=1):
        fig, ax = plt.subplots(figsize=(10, 6.5))
        desenhar_visao(ax, nome, est, res, problemas)
        caminho = pasta / f"{prefixo}_{k}_{nome.replace(' ', '_').lower()}.png"
        fig.savefig(caminho, dpi=150, facecolor=FUNDO)
        plt.close(fig)
        criados.append(caminho)
    return criados


def _pagina_texto(pdf: PdfPages, titulo: str, linhas: list[str]):
    """Página de texto para o relatório (título e linhas)."""
    fig = plt.figure(figsize=(11.7, 8.3))
    fig.text(0.06, 0.94, titulo, fontsize=18, fontweight="bold", color=TEXTO)
    for k, linha in enumerate(linhas):
        fig.text(0.06, 0.88 - 0.032 * k, linha, fontsize=11, color=TEXTO, family="monospace")
    pdf.savefig(fig, facecolor=FUNDO)
    plt.close(fig)


def gerar_relatorio_pdf(est: Estrutura, res: Resultado, problemas, caminho: Path) -> Path:
    """Relatório em PDF: resumo, dados de entrada, reações, esforços por barra e cada visão gráfica."""
    configurar_estilo()
    caminho = Path(caminho)
    caminho.parent.mkdir(parents=True, exist_ok=True)
    fu, mu, lu = est.unidades.forca, est.unidades.momento, est.unidades.comprimento
    m = res.maximos

    with PdfPages(caminho) as pdf:
        resumo = [
            f"Maior reação ........ {m['R']:.4g} {fu}",
            f"Momento máximo ...... {m['M']:.4g} {mu}",
            f"Cortante máxima ..... {m['Q']:.4g} {fu}",
            f"Normal máxima ....... {m['N']:.4g} {fu}",
            f"Deslocamento máximo . {m['u']:.4g} {lu}",
            "",
            f"Equilíbrio: {'OK' if res.equilibrio['ok'] else 'NÃO OK'}",
            f"Avisos de validação: {sum(1 for p in problemas if p.nivel == 'aviso')}",
        ]
        if est.combinacao:
            resumo.append("Combinação: " + " + ".join(f"{f:g}·{c}" for c, f in est.combinacao.items()))
        _pagina_texto(pdf, "Relatório de cálculo estrutural", resumo)

        entrada = ["Barras (inicial -> final):"]
        for i, b in enumerate(est.barras, start=1):
            extra = []
            if b.EA is not None or b.EI is not None:
                extra.append(f"EA={b.EA}, EI={b.EI}")
            if b.rotula_inicio:
                extra.append("rótula no início")
            if b.rotula_fim:
                extra.append("rótula no fim")
            entrada.append(f"  B{i}: {b.inicio} -> {b.fim}  {'; '.join(extra)}")
        entrada.append("")
        entrada.append("Apoios:")
        for no, a in sorted(est.apoios.items()):
            entrada.append(f"  N{no}: {a.tipo} ({a.direcao})" + (f", k={a.rigidez}" if a.tipo == "mola" else ""))
        entrada.append("")
        entrada.append("Cargas:")
        for c in est.cargas:
            entrada.append(f"  [{c.caso}] {c.tipo}: " + (f"N{c.no} F={c.valor} ângulo={c.angulo}" if c.tipo == "concentrada"
                           else f"N{c.no} Tz={c.valor}" if c.tipo == "momento"
                           else f"B{c.barra} q={c.valor} ({c.referencia})"))
        _pagina_texto(pdf, "Dados de entrada", entrada)

        reac = ["Nó       Fx ({0})      Fy ({0})      Momento ({1})".format(fu, mu)]
        for no, r in sorted(res.reacoes.items()):
            reac.append(f"N{no:<7} {r['Fx']:>12.4g}  {r['Fy']:>12.4g}  {r['Tz']:>14.4g}")
        reac += ["", "Esforços máximos por barra:",
                 f"Barra   M máx ({mu})   Q máx ({fu})   N máx ({fu})"]
        for i, d in res.barras.items():
            reac.append(f"B{i:<6} {max(abs(d['Mmax']), abs(d['Mmin'])):>12.4g}  "
                        f"{max(abs(d['Qmax']), abs(d['Qmin'])):>12.4g}  {max(abs(d['Nmax']), abs(d['Nmin'])):>12.4g}")
        _pagina_texto(pdf, "Reações e esforços", reac)

        for nome in VISOES:
            fig, ax = plt.subplots(figsize=(11.7, 7.6))
            desenhar_visao(ax, nome, est, res, problemas)
            pdf.savefig(fig, facecolor=FUNDO)
            plt.close(fig)
    return caminho
