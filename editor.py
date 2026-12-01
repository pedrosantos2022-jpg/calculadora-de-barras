"""
Editor gráfico: desenhe a estrutura na tela e calcule.

Ferramentas (painel à esquerda):
  Mover   : arraste um nó. Barras, apoio e cargas dele acompanham.
  Barra   : arraste de um ponto a outro para criar uma barra (nós existentes são reaproveitados).
  Apoio   : clique num nó; abre uma janelinha para escolher o tipo de apoio.
  Carga   : clique num nó (força ou momento) ou numa barra (distribuída); abre uma janelinha
            para digitar intensidade, ângulo e caso de carga.
  Apagar  : clique num nó para tirar apoio e cargas dele, ou numa barra para apagá-la.

Ctrl+Z desfaz a última ação. Os pontos se encaixam num passo fixo (GRADE_PADRAO).

O painel é feito com widgets nativos do Tk (botões com ícone, lista de unidades), encaixados na
janela do matplotlib. Sem Tk (por exemplo, nos testes, com backend Agg) o editor funciona igual,
só que sem painel: as ações são chamadas direto pelos métodos.

Desempenho: ao arrastar um nó, as barras e os nós são atualizados por dados (sem recriar
a cena) e a tela é pintada só nessas partes (blitting). Suportes e cargas somem durante o
arraste e reaparecem ao soltar.

A lógica de edição fica em editor_estado.py e as janelinhas em dialogos.py; aqui ficam só
desenho, painel e eventos.
"""

from __future__ import annotations

import base64
import io
import json
import math
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk

import matplotlib.pyplot as plt
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk
from matplotlib.figure import Figure
from matplotlib.colors import to_rgba
from matplotlib.patches import Arc, Circle, Polygon, Rectangle

import dialogos
from editor_estado import EstadoEditor
from estabilidade import nos_sem_apoio
from modelo import (
    CASO_PADRAO,
    Apoio,
    ErroCalculo,
    Unidades,
    agrupar_nos,
    calcular,
    estrutura_de_dict,
    estrutura_para_dict,
)
from validacao import validar
from vista import PASSO_ZOOM, Vista, zoom_eixo
from visual import (
    AZUL,
    GRADE,
    LARANJA,
    MUDO,
    SUPERFICIE,
    TEXTO,
    TEXTO2,
    _apoio,
    _seta,
    _unitario,
    configurar_estilo,
    criar_janela_resultados,
    direcao_externa,
)

FERRAMENTAS = ["Mover", "Barra", "Apoio", "Carga", "Apagar"]
GRADE_PADRAO = 0.5               # passo fixo do encaixe dos pontos
LIMITE_HISTORICO = 100          # quantas ações o Ctrl+Z guarda

# Combinações de unidades oferecidas na lista (força, comprimento). O programa não converte
# valores: as unidades são só rótulos, então use o mesmo sistema em todos os dados.
COMBINACOES_UNIDADES = [
    ("kN", "m"), ("N", "m"), ("kN", "cm"), ("N", "cm"), ("N", "mm"),
    ("kgf", "m"), ("kgf", "cm"), ("tf", "m"), ("kip", "ft"), ("lbf", "in"),
]

TOLERANCIA_PIXELS = 18           # alcance do clique em nós e barras, em pixels (igual em qualquer zoom)

AMARELO = "#fab219"              # status "warning" da paleta: nós que precisam de apoio
AMARELO_BORDA = "#d98f00"        # contorno mais escuro (o amarelo claro sozinho tem pouco contraste no fundo claro)
TEXTO_AVISO = "#8a5a00"          # texto do aviso, escuro o bastante para ler no fundo claro

ICONE_COR = "#2a78d6"            # azul da paleta (série 1)
ICONE_PERIGO = "#d03b3b"         # status critical: usado só em "apagar"
ICONE_OK = "#0ca30c"             # status good: usado só em "calcular"


def _descrever_carga(carga: dict, unidades: Unidades) -> str:
    """Texto curto de uma carga, para as mensagens (ex.: 'Força de 10 kN (270°)')."""
    if carga["tipo"] == "concentrada":
        return f"Força de {carga['valor']:g} {unidades.forca} ({carga.get('angulo', 270.0):g}°)"
    if carga["tipo"] == "momento":
        return f"Momento de {carga['valor']:g} {unidades.momento}"
    return f"Carga distribuída de {carga['valor']:g} {unidades.forca}/{unidades.comprimento} na B{carga['barra']}"


def rotulo_unidades(unidades: Unidades) -> str:
    """Texto da lista de unidades, ex.: 'kN e m'."""
    return f"{unidades.forca} e {unidades.comprimento}"


def unidades_do_rotulo(texto: str) -> Unidades | None:
    """Converte 'kN e m' em Unidades. None se o texto não tiver o formato 'força e comprimento'."""
    partes = [p.strip() for p in texto.split(" e ")]
    if len(partes) == 2 and all(partes):
        return Unidades(forca=partes[0], comprimento=partes[1])
    return None


class EditorGUI:
    """Janela do editor. Mantém o EstadoEditor e traduz cliques em operações."""

    def __init__(self):
        configurar_estilo()
        self.est = EstadoEditor(grade=GRADE_PADRAO)
        self.arrasto: dict | None = None         # operação em andamento (barra ou mover)
        self.historico: list = []                # snapshots para o Ctrl+Z
        self._nos_amarelos: list[int] = []       # nós que precisam de apoio (destacados em amarelo)
        self._vista = Vista()                    # zoom e deslocamento (automática = ajustada ao desenho)
        self._pan: dict | None = None            # deslocamento da tela em andamento (botão direito)
        self._redesenho_pendente = False         # agrupa vários zooms seguidos em um redesenho só
        # últimos valores usados nas janelinhas: aparecem já preenchidos na vez seguinte
        self._padrao_apoio = {"tipo": "articulado", "direcao": "vertical", "rigidez": 1000.0}
        self._padrao_carga_no = {"tipo": "concentrada", "valor": 10.0, "angulo": 270.0}
        self._padrao_carga_barra = {"valor": -5.0, "referencia": "vertical"}
        self.fig = plt.figure(figsize=(11.8, 8.6))
        self.fig.canvas.manager.set_window_title("Editor da calculadora estrutural")
        self.ax = self.fig.add_axes([0.04, 0.09, 0.94, 0.86])
        # objetos da cena que podem ser atualizados por dados ou pintados por blitting
        self._dinamicos: list = []
        self._linhas_barras: list = []
        self._textos_barras: list = []
        self._textos_nos: dict = {}
        self._marcadores_nos = None
        self._linha_preview = None
        self._fundo = None
        self._ext = 10.0
        # valores dos campos do painel (com os widgets Tk, se houver)
        self._unid_texto = rotulo_unidades(self.est.unidades)
        self._arquivo_texto = "projeto.json"
        self._var_unid = self._var_arq = self._var_ferr = None
        self._imagens_tk: list = []
        self.ferramenta = "Barra"
        # tela de resultados: embutida na mesma janela, no lugar do editor (None enquanto edita)
        self._painel = None
        self._quadro_resultados = None
        self._botao_voltar = None
        self._montar_painel()
        self.msg = self.fig.text(0.04, 0.025, "", fontsize=10, color=TEXTO)
        self.fig.canvas.mpl_connect("button_press_event", self._on_press)
        self.fig.canvas.mpl_connect("motion_notify_event", self._on_motion)
        self.fig.canvas.mpl_connect("button_release_event", self._on_release)
        self.fig.canvas.mpl_connect("key_press_event", self._on_key)
        self.fig.canvas.mpl_connect("scroll_event", self._on_scroll)
        self._msg("Escolha uma ferramenta e clique na área de desenho.")
        self.redesenhar()

    # ----- campos do painel (com ou sem Tk) -----

    @property
    def unidades_texto(self) -> str:
        return self._var_unid.get() if self._var_unid is not None else self._unid_texto

    @unidades_texto.setter
    def unidades_texto(self, valor: str):
        self._unid_texto = valor
        if self._var_unid is not None:
            self._var_unid.set(valor)

    @property
    def arquivo(self) -> str:
        return self._var_arq.get() if self._var_arq is not None else self._arquivo_texto

    @arquivo.setter
    def arquivo(self, valor: str):
        self._arquivo_texto = valor
        if self._var_arq is not None:
            self._var_arq.set(valor)

    # ----- painel de controles (widgets nativos do Tk) -----

    def _janela_tk(self):
        """Janela Tk do editor, onde o painel e as janelinhas se apoiam. None se não houver (ex.: Agg)."""
        janela = getattr(getattr(self.fig.canvas, "manager", None), "window", None)
        return janela if isinstance(janela, tk.Misc) else None

    def _montar_painel(self):
        """Painel à esquerda: ferramentas com ícone, lista de unidades, arquivo, ações e dicas."""
        janela = self._janela_tk()
        if janela is None:
            return
        # a barra de ferramentas do matplotlib (zoom/pan) disputaria os cliques com as nossas ferramentas
        barra = getattr(self.fig.canvas.manager, "toolbar", None)
        if barra is not None:
            barra.pack_forget()

        estilo = ttk.Style(janela)
        estilo.configure("Titulo.TLabel", font=("Segoe UI", 10, "bold"))
        estilo.configure("Dica.TLabel", font=("Segoe UI", 9), foreground="#6b6a66")
        estilo.configure("Ferramenta.Toolbutton", font=("Segoe UI", 9), padding=6, anchor="center")
        estilo.configure("Acao.TButton", font=("Segoe UI", 9), padding=4)

        painel = ttk.Frame(janela, padding=(12, 10))
        painel.pack(side=tk.LEFT, fill=tk.Y, before=self.fig.canvas.get_tk_widget())
        self._painel = painel

        ttk.Label(painel, text="Ferramentas", style="Titulo.TLabel").pack(anchor="w")
        quadro = ttk.Frame(painel)
        quadro.pack(anchor="w", pady=(6, 14))
        self._var_ferr = tk.StringVar(master=janela, value=self.ferramenta)
        for k, nome in enumerate(FERRAMENTAS):
            ttk.Radiobutton(
                quadro, text=nome, image=self._imagem_icone(janela, nome, 44), compound="top",
                style="Ferramenta.Toolbutton", variable=self._var_ferr, value=nome,
                command=lambda n=nome: self._trocar_ferramenta(n),
            ).grid(row=k // 3, column=k % 3, padx=2, pady=2, sticky="nsew")

        ttk.Label(painel, text="Vista", style="Titulo.TLabel").pack(anchor="w")
        quadro_vista = ttk.Frame(painel)
        quadro_vista.pack(anchor="w", pady=(6, 14))
        self._botoes_vista = {}
        for k, (nome, rotulo, funcao) in enumerate([
                ("ZoomMais", "Zoom +", lambda: self._zoom(PASSO_ZOOM)),
                ("ZoomMenos", "Zoom −", lambda: self._zoom(1 / PASSO_ZOOM)),
                ("Ajustar", "Ajustar", self._ajustar_tela)]):
            botao = ttk.Button(quadro_vista, text=rotulo, image=self._imagem_icone(janela, nome, 34),
                               compound="top", style="Acao.TButton", command=funcao)
            botao.grid(row=0, column=k, padx=2, pady=2, sticky="nsew")
            self._botoes_vista[nome] = botao

        ttk.Label(painel, text="Unidades (só rótulos, sem conversão)", style="Titulo.TLabel").pack(anchor="w")
        self._var_unid = tk.StringVar(master=janela, value=self._unid_texto)
        lista = ttk.Combobox(painel, textvariable=self._var_unid, state="readonly", width=18,
                             values=[rotulo_unidades(Unidades(f, c)) for f, c in COMBINACOES_UNIDADES])
        lista.pack(anchor="w", pady=(4, 14))
        lista.bind("<<ComboboxSelected>>", lambda _e: self._aplicar_configuracoes())

        ttk.Label(painel, text="Arquivo do projeto", style="Titulo.TLabel").pack(anchor="w")
        self._var_arq = tk.StringVar(master=janela, value=self._arquivo_texto)
        ttk.Entry(painel, textvariable=self._var_arq, width=22).pack(anchor="w", pady=(4, 14))

        ttk.Label(painel, text="Ações", style="Titulo.TLabel").pack(anchor="w")
        acoes = ttk.Frame(painel)
        acoes.pack(anchor="w", pady=(6, 14))
        self._botoes_acao = {}
        for k, (nome, funcao) in enumerate([("Calcular", self._calcular), ("Salvar", self._salvar),
                                            ("Abrir", self._abrir), ("Limpar", self._novo)]):
            botao = ttk.Button(acoes, text=nome, image=self._imagem_icone(janela, nome, 34), compound="top",
                               style="Acao.TButton", command=funcao)
            botao.grid(row=k // 2, column=k % 2, padx=2, pady=2, sticky="nsew")
            self._botoes_acao[nome] = botao

        dicas = ("Ctrl+Z desfaz a última ação.\n\n"
                 "Zoom: roda do mouse (no ponto do cursor) ou teclas + e −. "
                 "Botão direito + arrastar move a tela; a tecla 0 ajusta ao desenho.\n\n"
                 "Apoio: clique num nó e escolha o tipo na janelinha.\n\n"
                 "Carga: clique num nó (força ou momento) ou numa barra (distribuída) e digite os valores.")
        ttk.Label(painel, text=dicas, style="Dica.TLabel", wraplength=190, justify="left").pack(anchor="w")

        # Ctrl+Z na janela do editor (a das janelinhas é outra, então não é afetada)
        janela.bind("<Control-z>", self._ctrl_z_tk)
        janela.bind("<Control-Z>", self._ctrl_z_tk)
        janela.bind("<Escape>", lambda _e: self._voltar_ao_calculo())     # Esc volta, se estiver nos resultados
        # atalhos da vista: + (ou =) aproxima, − afasta, 0 ajusta; ignorados quando o foco está num campo de texto
        for tecla in ("plus", "equal", "KP_Add"):
            janela.bind(f"<KeyPress-{tecla}>", lambda _e: self._tecla_vista(PASSO_ZOOM))
        for tecla in ("minus", "KP_Subtract"):
            janela.bind(f"<KeyPress-{tecla}>", lambda _e: self._tecla_vista(1 / PASSO_ZOOM))
        for tecla in ("0", "KP_0"):
            janela.bind(f"<KeyPress-{tecla}>", lambda _e: self._tecla_vista(None))

    def _imagem_icone(self, janela, nome: str, px: int):
        """Ícone como imagem do Tk: desenhado com o matplotlib, quadrado e sem distorção."""
        fig = Figure(figsize=(px / 100, px / 100), dpi=100)
        FigureCanvasAgg(fig)
        eixo = fig.add_axes([0.05, 0.05, 0.9, 0.9])
        _desenhar_icone(eixo, nome)
        eixo.set_aspect("equal")
        eixo.axis("off")
        fig.patch.set_alpha(0)
        buffer = io.BytesIO()
        fig.savefig(buffer, format="png", dpi=100, transparent=True)
        imagem = tk.PhotoImage(master=janela, data=base64.b64encode(buffer.getvalue()))
        self._imagens_tk.append(imagem)                   # sem guardar a referência, o Tk apaga a imagem
        return imagem

    def _trocar_ferramenta(self, nome: str):
        self.ferramenta = nome
        if self._var_ferr is not None:
            self._var_ferr.set(nome)
        self._msg(f"Ferramenta: {nome}.")

    # ----- janelinhas (menus) -----

    def _dados_apoio(self) -> dict | None:
        """Pede o tipo de apoio. Sem janela Tk (testes), devolve o último usado."""
        pai = self._janela_tk()
        if pai is None:
            return dict(self._padrao_apoio)
        dados = dialogos.DialogoApoio(pai, self._padrao_apoio).mostrar()
        if dados is not None and dados["tipo"] != "livre":
            self._padrao_apoio = dict(dados)
        return dados

    def _dados_carga_no(self) -> dict | None:
        """Pede tipo, valor, ângulo e caso de uma carga nodal."""
        pai = self._janela_tk()
        if pai is None:
            return dict(self._padrao_carga_no)
        dados = dialogos.DialogoCargaNo(pai, self._padrao_carga_no, self.est.unidades).mostrar()
        if dados is not None:
            self._padrao_carga_no = dict(dados)
        return dados

    def _dados_carga_barra(self, numero_barra: int) -> dict | None:
        """Pede valor, direção e caso de uma carga distribuída."""
        pai = self._janela_tk()
        if pai is None:
            return dict(self._padrao_carga_barra)
        dados = dialogos.DialogoCargaBarra(pai, self._padrao_carga_barra, self.est.unidades, numero_barra).mostrar()
        if dados is not None:
            self._padrao_carga_barra = {"valor": dados["valor"], "referencia": dados["referencia"]}
        return dados

    def _avisar(self, titulo: str, texto: str):
        """Caixa de aviso na tela (só quando há janela Tk; nos testes não faz nada)."""
        pai = self._janela_tk()
        if pai is not None:
            messagebox.showwarning(titulo, texto, parent=pai)

    # ----- utilidades -----

    def _msg(self, texto: str):
        """Mostra uma mensagem na barra de status, embaixo da área de desenho."""
        self.msg.set_text(texto)
        self.fig.canvas.draw_idle()

    def _nos_problema(self) -> list[int]:
        """Ids dos nós que precisam de apoio para o cálculo convergir (vazio se está estável)."""
        if not self.est.barras:
            return []
        try:
            return nos_sem_apoio(self.est.para_estrutura())
        except Exception:                         # a prévia nunca deve derrubar o editor
            return []

    def _tol(self) -> float:
        """Distância (em unidades do desenho) para considerar que o clique acertou um nó ou uma barra.

        Fixa em pixels (TOLERANCIA_PIXELS): com zoom, o alcance do clique na tela não muda.
        """
        x0, x1 = self.ax.get_xlim()
        largura = self.ax.get_window_extent().width
        if largura <= 0:
            return 0.35 * self.est.grade
        return TOLERANCIA_PIXELS * (x1 - x0) / largura

    # ----- vista: zoom, deslocamento e ajuste de tela -----

    def _caixa_conteudo(self):
        """Caixa (x0, x1, y0, y1) que mostra todo o desenho, com margem e um tamanho mínimo."""
        e = self.est
        pontos = e.pontos() + [c["ponto"] for c in e.cargas if c.get("ponto")]
        if pontos:
            xs = [p[0] for p in pontos]
            ys = [p[1] for p in pontos]
            x0, x1 = min(xs) - 2 * e.grade, max(xs) + 2 * e.grade
            y0, y1 = min(ys) - 2 * e.grade, max(ys) + 2 * e.grade
        else:
            x0, x1, y0, y1 = -1.0, 10.0, -1.0, 6.0
        if x1 - x0 < 8:                                  # área mínima para não ficar apertada
            meio = (x0 + x1) / 2
            x0, x1 = meio - 4, meio + 4
        if y1 - y0 < 5:
            meio = (y0 + y1) / 2
            y0, y1 = meio - 2.5, meio + 2.5
        return (x0, x1, y0, y1)

    def _razao_eixo(self) -> float:
        """Proporção largura/altura da área de desenho, em pixels."""
        caixa = self.ax.get_window_extent()
        return caixa.width / caixa.height if caixa.width > 0 and caixa.height > 0 else 1.5

    def _aplicar_limites(self):
        """Aplica a vista atual ao eixo (limites, marcas da grade e escala dos símbolos). Barato: sem redesenhar a cena."""
        ax, e = self.ax, self.est
        x0, x1, y0, y1 = self._vista.limites(self._caixa_conteudo(), self._razao_eixo())
        ax.set_xlim(x0, x1)
        ax.set_ylim(y0, y1)
        ax.set_aspect("equal", adjustable="datalim")     # a vista já tem a proporção da tela: preenche tudo
        ax.set_xticks(_marcas(x0, x1, e.grade))
        ax.set_yticks(_marcas(y0, y1, e.grade))
        self._ext = max(x1 - x0, y1 - y0)                # os símbolos têm tamanho fixo na tela (4 % da vista)
        return (x0, x1, y0, y1)

    def _redesenhar_logo(self):
        """Redesenha a cena em instantes, agrupando vários zooms seguidos (a roda dispara muitos eventos)."""
        janela = self._janela_tk()
        if janela is None:                               # sem Tk (testes): redesenha na hora
            self.redesenhar()
            return
        if self._redesenho_pendente:
            return
        self._redesenho_pendente = True

        def refazer():
            self._redesenho_pendente = False
            if self._quadro_resultados is None:
                self.redesenhar()

        janela.after(40, refazer)

    def _zoom(self, fator: float, ponto=None):
        """Aproxima (fator > 1) ou afasta (fator < 1), mantendo fixo o ponto sob o cursor, se dado."""
        if self.arrasto is not None or self._quadro_resultados is not None:
            return
        caixa, razao = self._caixa_conteudo(), self._razao_eixo()
        aplicado = self._vista.zoom(fator, caixa, razao, ponto, altura_minima=2 * self.est.grade)
        self._aplicar_limites()                          # já nos limites certos: a próxima roda usa o ponto certo
        self._fundo = None
        percentual = 100 * self._vista.nivel(caixa, razao)
        if aplicado == 1.0 and fator != 1.0:
            self._msg(f"Zoom no limite ({percentual:.0f}%).")
        else:
            self._msg(f"Zoom {percentual:.0f}% (100% = desenho ajustado à tela).")
        self._redesenhar_logo()

    def _ajustar_tela(self, _=None):
        """Ajuste de tela: volta ao modo automático, mostrando o desenho inteiro."""
        if self._quadro_resultados is not None:
            return
        self._vista.ajustar()
        self._aplicar_limites()
        self._fundo = None
        self._msg("Tela ajustada ao desenho (100%).")
        self._redesenhar_logo()

    def _on_scroll(self, ev):
        """Roda do mouse: zoom no ponto do cursor."""
        if self._quadro_resultados is not None or self.arrasto is not None or not self._no_eixo(ev):
            return
        self._zoom(PASSO_ZOOM if ev.step > 0 else 1 / PASSO_ZOOM, (ev.xdata, ev.ydata))

    def _iniciar_pan(self, ev):
        """Começa a mover a tela (botão direito ou do meio apertado sobre o desenho)."""
        cx, cy, altura = self._vista.parametros(self._caixa_conteudo(), self._razao_eixo())
        self._vista.centro, self._vista.altura = (cx, cy), altura      # passa para o modo manual, sem mudar nada
        self._pan = {"x": ev.x, "y": ev.y, "cx": cx, "cy": cy, "altura": altura}
        self._msg("Arraste para mover a tela; solte para parar.")

    def _mover_pan(self, ev):
        """Acompanha o mouse: desloca a vista pelos pixels andados (barato: não recria a cena)."""
        pan = self._pan
        pixels_altura = max(self.ax.get_window_extent().height, 1.0)
        unidades_por_pixel = pan["altura"] / pixels_altura
        dx = (ev.x - pan["x"]) * unidades_por_pixel
        dy = (ev.y - pan["y"]) * unidades_por_pixel
        self._vista.centro = (pan["cx"] - dx, pan["cy"] - dy)           # arrastar para a direita leva o desenho para a direita
        self._aplicar_limites()
        self._fundo = None
        self.fig.canvas.draw_idle()

    def _tecla_vista(self, fator=None):
        """Atalhos de teclado da vista (+, - e 0), no editor e nos resultados.

        Ignorados quando o foco está num campo de texto (aí a tecla é do campo).
        """
        janela = self._janela_tk()
        if janela is not None:
            foco = janela.focus_get()
            if foco is not None and foco.winfo_class() in ("TEntry", "Entry", "TCombobox"):
                return
        if self._quadro_resultados is not None:
            if fator is None:
                self._ajustar_resultados()
            else:
                self._zoom_resultados(fator)
            return
        if fator is None:
            self._ajustar_tela()
        else:
            self._zoom(fator)

    def _aplicar_configuracoes(self) -> bool:
        """Aplica a unidade escolhida na lista. Mantém as anteriores se o texto não tiver o formato certo."""
        unidades = unidades_do_rotulo(self.unidades_texto)
        if unidades is not None:
            self.est.unidades = unidades
        return True

    # ----- histórico (Ctrl+Z) -----

    def _salvar_historico(self):
        """Guarda o estado atual antes de uma mudança (para o Ctrl+Z)."""
        self.historico.append(self.est.snapshot())
        del self.historico[:-LIMITE_HISTORICO]

    def _desfazer(self):
        if not self.historico:
            self._msg("Nada para desfazer.")
            return
        self.est.restaurar(self.historico.pop())
        self._msg("Ação desfeita.")
        self.redesenhar()

    def _ctrl_z_tk(self, _evento=None):
        """Ctrl+Z com o Tk: ignora se o foco está num campo de texto (aí o Ctrl+Z é do campo)."""
        if self._quadro_resultados is not None:              # nos resultados não há o que desfazer
            return
        foco = self._janela_tk().focus_get()
        if foco is not None and foco.winfo_class() in ("TEntry", "Entry", "TCombobox"):
            return
        self._desfazer()

    def _on_key(self, ev):
        """Atalhos pelo matplotlib (sem Tk). Com o Tk os atalhos são tratados pelos bind da janela."""
        if self._janela_tk() is not None:
            return
        if ev.key in ("ctrl+z", "ctrl+Z"):
            self._desfazer()
        elif ev.key in ("+", "="):
            self._tecla_vista(PASSO_ZOOM)
        elif ev.key in ("-", "_"):
            self._tecla_vista(1 / PASSO_ZOOM)
        elif ev.key == "0":
            self._tecla_vista(None)

    # ----- desenho -----

    def redesenhar(self, modo_arraste: bool = False):
        """Monta a cena inteira. Com modo_arraste, suportes, rótulas e cargas ficam de fora."""
        ax, e = self.ax, self.est
        ax.clear()
        ax.set_facecolor(SUPERFICIE)
        self._dinamicos, self._linhas_barras, self._textos_barras = [], [], []
        self._textos_nos, self._marcadores_nos, self._linha_preview = {}, None, None
        self._fundo = None

        x0, x1, y0, y1 = self._aplicar_limites()         # vista atual (automática ou com zoom/deslocamento)
        ax.grid(True, color=GRADE, lw=0.6, zorder=0)
        ax.tick_params(length=0, labelbottom=False, labelleft=False)
        for borda in ax.spines.values():
            borda.set_visible(False)
        ax.set_xlabel(f"x ({e.unidades.comprimento})", color=MUDO, fontsize=9)
        ax.set_ylabel(f"y ({e.unidades.comprimento})", color=MUDO, fontsize=9)
        # nós sem apoio: durante o arraste não recalcula (o desenho ali é só o essencial)
        self._nos_amarelos = [] if modo_arraste else self._nos_problema()
        if self._nos_amarelos:
            nomes = ", ".join(f"N{n}" for n in self._nos_amarelos)
            ax.set_title(f"Falta apoio (nós em amarelo: {nomes}): sem ele o cálculo não converge", loc="left",
                         color=TEXTO_AVISO, fontsize=12, fontweight="bold", pad=10)
        else:
            ax.set_title("Desenhe a estrutura: escolha a ferramenta à esquerda", loc="left",
                         color=TEXTO, fontsize=13, fontweight="bold", pad=10)

        h = 0.04 * self._ext                             # tamanho dos símbolos: fixo na tela, em qualquer zoom
        coords, pares, _ = agrupar_nos(e.barras)

        # barras e rótulos B (dinâmicos: atualizados por dados ao arrastar)
        for i, b in enumerate(e.barras, start=1):
            (xa, ya), (xb, yb) = b.inicio, b.fim
            linha, = ax.plot([xa, xb], [ya, yb], color=AZUL, lw=6, solid_capstyle="round", zorder=2)
            self._linhas_barras.append(linha)
            texto = ax.text(0, 0, f"B{i}", color=TEXTO2, fontsize=10, ha="center", va="center")
            self._textos_barras.append(texto)
        # nós e rótulos N (dinâmicos)
        if coords:
            self._marcadores_nos, = ax.plot(
                [p[0] for p in coords.values()], [p[1] for p in coords.values()], linestyle="none",
                marker="o", markersize=8, markerfacecolor=SUPERFICIE, markeredgecolor=TEXTO,
                markeredgewidth=1.8, zorder=5)
            for no, (x, y) in coords.items():
                # rótulo no canto superior direito: não encosta no engaste, que fica atrás/embaixo do nó
                self._textos_nos[no] = ax.annotate(
                    f"N{no}", (x, y), xytext=(9, 9), textcoords="offset points", color=TEXTO2,
                    fontsize=10, ha="left", va="bottom", zorder=6)
        self._dinamicos = (self._linhas_barras + self._textos_barras + list(self._textos_nos.values())
                           + ([self._marcadores_nos] if self._marcadores_nos else []))
        self._posicionar_rotulos_barras(coords, pares)

        if not modo_arraste:
            # halo amarelo atrás dos nós que precisam de apoio, com rótulo (a cor sozinha não basta)
            for no in self._nos_amarelos:
                if no in coords:
                    x, y = coords[no]
                    ax.scatter([x], [y], s=1100, facecolor=to_rgba(AMARELO, 0.5), edgecolor=AMARELO_BORDA,
                               linewidths=2.2, zorder=3)
                    ax.annotate("falta apoio", (x, y), xytext=(16, -16), textcoords="offset points",
                                color=TEXTO_AVISO, fontsize=9, fontweight="bold", ha="left", va="top", zorder=6)
            # estáticos: rótulas (de projetos abertos), apoios, cargas
            for b in e.barras:
                for ponto, ativa in ((b.inicio, b.rotula_inicio), (b.fim, b.rotula_fim)):
                    if ativa:
                        ax.scatter([ponto[0]], [ponto[1]], s=130, facecolor=SUPERFICIE, edgecolor=AZUL,
                                   linewidths=2, zorder=6)
            segmentos = [(b.inicio, b.fim) for b in e.barras]   # o engaste segue a direção das barras
            for ponto, apoio in e.apoios.items():
                _apoio(ax, ponto, apoio, h, ext=direcao_externa(ponto, segmentos))
            for c in e.cargas:
                if c["tipo"] == "distribuida":
                    if 1 <= c["barra"] <= len(e.barras):
                        self._desenhar_distribuida(c, e.barras[c["barra"] - 1], h)
                    continue
                x, y = c["ponto"]
                if c["tipo"] == "concentrada":
                    rad = math.radians(c.get("angulo", 270.0) % 360)
                    ux, uy = math.cos(rad), math.sin(rad)
                    cauda = (x - ux * 2.6 * h, y - uy * 2.6 * h)
                    _seta(ax, cauda, (x, y), LARANJA)
                    ax.text(cauda[0] - 0.3 * h, cauda[1] + 0.5 * h, f"F = {c['valor']:g}",
                            color=TEXTO, fontsize=10, ha="right", va="bottom")
                else:
                    r = 1.6 * h
                    ax.add_patch(Arc((x, y), 2 * r, 2 * r, theta1=40, theta2=320, color=LARANJA, lw=2, zorder=6))
                    ax.text(x, y + 2.1 * r, f"M = {c['valor']:g}", color=TEXTO, fontsize=10, ha="center")

        # prévia da barra em criação (dinâmica)
        if self.arrasto and self.arrasto.get("tipo") == "barra" and self.arrasto.get("cursor"):
            (xa, ya), (xb, yb) = self.arrasto["inicio"], self.arrasto["cursor"]
            self._linha_preview, = ax.plot([xa, xb], [ya, yb], color=AZUL, lw=2, ls="--", zorder=7)
            self._dinamicos.append(self._linha_preview)

        # Textos do matplotlib não são cortados pela área do gráfico por padrão. Com zoom, rótulos de
        # barras e cargas que caem fora da vista vazariam por cima da barra de status e da janela.
        for texto in ax.texts:
            texto.set_clip_on(True)

        self.fig.canvas.draw_idle()

    def _posicionar_rotulos_barras(self, coords, pares):
        """Coloca o rótulo B de cada barra do lado oposto à normal, perto do meio."""
        for texto, (a, b) in zip(self._textos_barras, pares):
            (xa, ya), (xb, yb) = coords[a], coords[b]
            _, n, _ = _unitario((xa, ya), (xb, yb))
            texto.set_position(((xa + xb) / 2 - n[0] * 0.09 * self._ext, (ya + yb) / 2 - n[1] * 0.09 * self._ext))

    def _atualizar_dinamicos(self) -> bool:
        """Atualiza barras, nós e rótulos pelos dados atuais, sem recriar a cena.

        Devolve False se a quantidade de nós ou de barras mudou (aí é preciso redesenhar tudo).
        """
        e = self.est
        coords, pares, _ = agrupar_nos(e.barras)
        if set(coords) != set(self._textos_nos) or len(pares) != len(self._linhas_barras):
            return False
        for linha, (a, b) in zip(self._linhas_barras, pares):
            linha.set_data([coords[a][0], coords[b][0]], [coords[a][1], coords[b][1]])
        self._marcadores_nos.set_data([coords[n][0] for n in coords], [coords[n][1] for n in coords])
        for no, anotacao in self._textos_nos.items():
            anotacao.xy = coords[no]
        self._posicionar_rotulos_barras(coords, pares)
        return True

    def _blit(self):
        """Pinta só os objetos dinâmicos por cima do fundo guardado (rápido, sem recriar a cena)."""
        canvas = self.fig.canvas
        if self._fundo is None:                    # fundo sem os dinâmicos, capturado uma vez
            for artista in self._dinamicos:
                artista.set_visible(False)
            canvas.draw()
            self._fundo = canvas.copy_from_bbox(self.ax.bbox)
            for artista in self._dinamicos:
                artista.set_visible(True)
        canvas.restore_region(self._fundo)
        for artista in self._dinamicos:
            self.ax.draw_artist(artista)
        canvas.blit(self.ax.bbox)

    def _desenhar_distribuida(self, c: dict, barra, h: float):
        """Setas de uma carga distribuída sobre a barra, com linha de topo e rótulo."""
        (xa, ya), (xb, yb) = barra.inicio, barra.fim
        _, normal, _ = _unitario((xa, ya), (xb, yb))
        sinal = -1.0 if c["valor"] < 0 else 1.0
        if c.get("referencia", "vertical") == "vertical":
            dx, dy = 0.0, sinal
        else:
            dx, dy = normal[0] * sinal, normal[1] * sinal
        topo = []
        for k in range(9):
            t = (k + 0.5) / 9
            px, py = xa + (xb - xa) * t, ya + (yb - ya) * t
            cauda = (px - dx * 2 * h, py - dy * 2 * h)
            _seta(self.ax, cauda, (px, py), LARANJA, lw=1.4)
            topo.append(cauda)
        self.ax.plot([p[0] for p in topo], [p[1] for p in topo], color=LARANJA, lw=1.4, zorder=5)
        meio = topo[len(topo) // 2]
        self.ax.text(meio[0] - dx * 1.8 * h, meio[1] - dy * 1.8 * h, f"q = {c['valor']:g}",
                     color=TEXTO, fontsize=10, ha="center", va="center")

    # ----- eventos do mouse -----

    def _no_eixo(self, ev) -> bool:
        return ev.inaxes is self.ax and ev.xdata is not None and ev.ydata is not None

    def _on_press(self, ev):
        if self._quadro_resultados is not None:
            return
        if self._no_eixo(ev) and ev.button in (2, 3) and self.arrasto is None:
            self._iniciar_pan(ev)                        # botão direito ou do meio: mover a tela
            return
        if not self._no_eixo(ev) or ev.button != 1:
            return
        self._aplicar_configuracoes()
        e, x, y, tol, f = self.est, ev.xdata, ev.ydata, self._tol(), self.ferramenta

        if f == "Barra":
            inicio = e.no_proximo(x, y, tol) or e.ajustar(x, y)
            self.arrasto = {"tipo": "barra", "inicio": inicio, "cursor": inicio}
        elif f == "Mover":
            no = e.no_proximo(x, y, tol)
            if no is None:
                self._msg("Clique sobre um nó para arrastá-lo.")
            else:
                self._salvar_historico()                 # um Ctrl+Z desfaz o arraste inteiro
                self.arrasto = {"tipo": "mover", "no": no}
        elif f == "Apoio":
            self._colocar_apoio(x, y, tol)
        elif f == "Carga":
            self._colocar_carga(x, y, tol)
        elif f == "Apagar":
            self._apagar(x, y, tol)
        self.redesenhar(modo_arraste=bool(self.arrasto and self.arrasto["tipo"] == "mover"))

    def _apagar(self, x, y, tol):
        """Apagar, por ordem de prioridade: nó (apoio e cargas dele), carga (a clicada) e barra.

        Uma carga é apagada sozinha ao clicar no desenho dela (seta, arco ou faixa de setas).
        Clicar na barra apaga a barra, mesmo que ela tenha carga distribuída: a faixa de setas
        começa fora da barra.
        """
        e = self.est
        no = e.no_proximo(x, y, tol)
        if no is not None:
            tem_apoio = no in e.apoios
            n_cargas = sum(1 for c in e.cargas if c.get("ponto") == no)
            if not tem_apoio and not n_cargas:
                self._msg("Este nó não tem apoio nem cargas. Para apagar a barra, clique no meio dela.")
                return
            self._salvar_historico()
            e.remover_em(no)
            partes = (["apoio"] if tem_apoio else []) + ([f"{n_cargas} carga(s)"] if n_cargas else [])
            self._msg(f"Apagado no nó: {' e '.join(partes)}.")
            return
        indice = e.carga_proxima(x, y, tol, 0.04 * self._ext)
        if indice is not None:
            self._salvar_historico()
            carga = e.remover_carga(indice)
            apagado = "apagado" if carga["tipo"] == "momento" else "apagada"      # concordância com o substantivo
            self._msg(f"{_descrever_carga(carga, e.unidades)} {apagado}.")
            return
        hit = e.barra_proxima(x, y, tol)
        if hit is not None:
            self._salvar_historico()
            e.remover_barra(hit[0])
            self._msg(f"Barra B{hit[0] + 1} apagada.")
            return
        self._msg("Nada aqui para apagar. Clique numa carga, num apoio (no nó) ou numa barra.")

    def _colocar_apoio(self, x, y, tol):
        """Clique de apoio: abre a janelinha e coloca (ou remove) o apoio no nó."""
        no = self.est.no_proximo(x, y, tol)
        if no is None:
            self._msg("Clique sobre um nó para colocar o apoio.")
            return
        dados = self._dados_apoio()
        if dados is None:
            self._msg("Apoio cancelado.")
            return
        self._salvar_historico()
        if dados["tipo"] == "livre":
            self.est.definir_apoio(no, None)
            self._msg("Apoio removido.")
        else:
            self.est.definir_apoio(no, Apoio(dados["tipo"], direcao=dados["direcao"], rigidez=dados["rigidez"]))
            self._msg(f"Apoio {dados['tipo']} colocado no nó.")

    def _colocar_carga(self, x, y, tol):
        """Clique de carga: num nó, força ou momento; numa barra, carga distribuída. Abre a janelinha."""
        no = self.est.no_proximo(x, y, tol)
        if no is not None:
            dados = self._dados_carga_no()
            if dados is None:
                self._msg("Carga cancelada.")
                return
            self._salvar_historico()
            self.est.adicionar_carga({"tipo": dados["tipo"], "ponto": no, "valor": dados["valor"],
                                      "angulo": dados.get("angulo", 270.0), "caso": CASO_PADRAO})
            self._msg(f"{'Momento' if dados['tipo'] == 'momento' else 'Força concentrada'} colocado no nó.")
            return
        hit = self.est.barra_proxima(x, y, tol)
        if hit is None:
            self._msg("Clique sobre um nó (força ou momento) ou sobre uma barra (carga distribuída).")
            return
        dados = self._dados_carga_barra(hit[0] + 1)
        if dados is None:
            self._msg("Carga cancelada.")
            return
        self._salvar_historico()
        self.est.adicionar_carga({"tipo": "distribuida", "barra": hit[0] + 1, "valor": dados["valor"],
                                  "referencia": dados["referencia"], "caso": CASO_PADRAO})
        self._msg(f"Carga distribuída q = {dados['valor']:g} na B{hit[0] + 1}.")

    def _on_motion(self, ev):
        if self._pan is not None:                        # mover a tela funciona mesmo com o cursor fora do desenho
            self._mover_pan(ev)
            return
        if not self.arrasto or not self._no_eixo(ev):
            return
        x, y = ev.xdata, ev.ydata
        if self.arrasto["tipo"] == "barra":
            self.arrasto["cursor"] = (x, y)
            if self._linha_preview is not None:
                xa, ya = self.arrasto["inicio"]
                self._linha_preview.set_data([xa, x], [ya, y])
                self._blit()
        elif self.arrasto["tipo"] == "mover":
            novo = self.est.ajustar(x, y)
            antigo = self.arrasto["no"]
            if novo != antigo:
                self.est.mover_no(antigo, novo)
                self.arrasto["no"] = novo
                if not self._atualizar_dinamicos():      # mudou o número de nós: refaz a cena
                    self.redesenhar(modo_arraste=True)
                self._blit()

    def _on_release(self, ev):
        if self._pan is not None:                        # fim do deslocamento: refaz a cena com a vista final
            self._pan = None
            self.redesenhar()
            self._msg("Tela movida. O botão Ajustar volta a mostrar o desenho inteiro.")
            return
        if not self.arrasto:
            return
        if self.arrasto["tipo"] == "barra" and self._no_eixo(ev):
            e, tol = self.est, self._tol()
            fim = e.no_proximo(ev.xdata, ev.ydata, tol) or e.ajustar(ev.xdata, ev.ydata)
            if fim != self.arrasto["inicio"]:
                self._salvar_historico()
                if e.adicionar_barra(self.arrasto["inicio"], fim):
                    self._msg(f"Barra B{len(e.barras)} criada.")
        self.arrasto = None
        self.redesenhar()

    # ----- botões -----

    def _calcular(self, _=None):
        self._aplicar_configuracoes()
        est = self.est.para_estrutura()
        problemas = validar(est)
        for p in problemas:
            print(f"[{'ERRO ' if p.nivel == 'erro' else 'AVISO'}] {p.mensagem}")
        erros = [p for p in problemas if p.nivel == "erro"]
        sem_apoio = self._nos_problema()                      # nós a destacar em amarelo, se faltar apoio
        dica = (f" Os nós {', '.join(f'N{n}' for n in sem_apoio)} estão em amarelo: coloque apoio neles."
                if sem_apoio else "")
        if erros:
            self.redesenhar()                                 # garante o destaque amarelo na tela
            self._msg(f"Não dá para calcular: {erros[0].mensagem}{dica}")
            self._avisar("Ainda não dá para calcular",
                         "\n\n".join(f"• {p.mensagem}" for p in erros) + (f"\n\n{dica.strip()}" if dica else ""))
            return
        try:
            res = calcular(est)
        except ErroCalculo as erro:
            self.redesenhar()
            self._msg(f"Não foi possível calcular: {erro}{dica}")
            self._avisar("Não foi possível calcular", str(erro) + (f"\n\n{dica.strip()}" if dica else ""))
            return
        avisos = sum(1 for p in problemas if p.nivel == "aviso")
        self._msg(f"Cálculo feito ({avisos} aviso(s)). Equilíbrio: {'OK' if res.equilibrio['ok'] else 'NÃO OK'}.")
        self._mostrar_resultados(est, res, problemas)

    def _mostrar_resultados(self, est, res, problemas):
        """Mostra os resultados na MESMA janela: esconde o editor e abre as visões no lugar dele."""
        janela = self._janela_tk()
        if janela is None:                                    # sem Tk (testes): só monta a figura
            criar_janela_resultados(est, res, problemas)
            return
        if self._quadro_resultados is not None:               # já estava nos resultados
            self._quadro_resultados.destroy()
        self._painel.pack_forget()
        self.fig.canvas.get_tk_widget().pack_forget()

        quadro = ttk.Frame(janela)
        quadro.pack(side=tk.TOP, fill=tk.BOTH, expand=1)
        barra = ttk.Frame(quadro, padding=(12, 8))
        barra.pack(side=tk.TOP, fill=tk.X)
        self._botao_voltar = ttk.Button(
            barra, text="  Voltar ao cálculo", image=self._imagem_icone(janela, "Voltar", 22), compound="left",
            style="Acao.TButton", command=self._voltar_ao_calculo)
        self._botao_voltar.pack(side=tk.LEFT)
        ttk.Label(barra, text="Resultados", style="Titulo.TLabel").pack(side=tk.LEFT, padx=(18, 8))
        ttk.Label(barra, text="(Esc também volta ao cálculo)", style="Dica.TLabel").pack(side=tk.LEFT)
        # zoom nos resultados: botões à direita (a roda do mouse e o botão direito também funcionam no gráfico)
        self._botoes_vista_resultados = {}
        for nome, rotulo, funcao in reversed([
                ("ZoomMais", "Zoom +", lambda: self._zoom_resultados(PASSO_ZOOM)),
                ("ZoomMenos", "Zoom −", lambda: self._zoom_resultados(1 / PASSO_ZOOM)),
                ("Ajustar", "Ajustar", self._ajustar_resultados)]):
            botao = ttk.Button(barra, text=" " + rotulo, image=self._imagem_icone(janela, nome, 22),
                               compound="left", style="Acao.TButton", command=funcao)
            botao.pack(side=tk.RIGHT, padx=(6, 0))
            self._botoes_vista_resultados[nome] = botao

        fig = Figure(figsize=(13.5, 7.6))
        canvas = FigureCanvasTkAgg(fig, master=quadro)        # canvas primeiro: os widgets se ligam a ele
        criar_janela_resultados(est, res, problemas, fig=fig)
        ferramentas = NavigationToolbar2Tk(canvas, quadro, pack_toolbar=False)
        ferramentas.pack(side=tk.BOTTOM, fill=tk.X)
        canvas.get_tk_widget().pack(side=tk.TOP, fill=tk.BOTH, expand=1)
        canvas.draw()
        self._quadro_resultados = quadro
        self._fig_resultados = fig
        self.fig.canvas.manager.set_window_title("Resultados - Calculadora estrutural")

    def _zoom_resultados(self, fator: float):
        """Zoom no gráfico da tela de resultados, ao redor do centro."""
        fig = getattr(self, "_fig_resultados", None)
        if self._quadro_resultados is not None and fig is not None:
            zoom_eixo(fig._eixo_principal, fator)

    def _ajustar_resultados(self, _=None):
        """Ajuste de tela nos resultados: redesenha a visão atual, que volta ao enquadramento inicial."""
        fig = getattr(self, "_fig_resultados", None)
        if self._quadro_resultados is not None and fig is not None:
            fig._ajustar_visao()

    def _voltar_ao_calculo(self, _=None):
        """Fecha os resultados e traz de volta o editor, com a estrutura como estava."""
        if self._quadro_resultados is None:
            return
        self._quadro_resultados.destroy()
        self._quadro_resultados = None
        self._botao_voltar = None
        self._painel.pack(side=tk.LEFT, fill=tk.Y)
        self.fig.canvas.get_tk_widget().pack(side=tk.TOP, fill=tk.BOTH, expand=1)
        self.fig.canvas.manager.set_window_title("Editor da calculadora estrutural")
        self.redesenhar()
        self._msg("De volta ao cálculo. Ajuste a estrutura e calcule de novo.")

    def _caminho(self) -> Path:
        caminho = Path(self.arquivo.strip() or "projeto.json")
        return caminho if caminho.suffix.lower() == ".json" else caminho.with_suffix(".json")

    def _salvar(self, _=None):
        self._aplicar_configuracoes()
        caminho = self._caminho()
        caminho.parent.mkdir(parents=True, exist_ok=True)
        with open(caminho, "w", encoding="utf-8") as arquivo:
            json.dump(estrutura_para_dict(self.est.para_estrutura()), arquivo, indent=2, ensure_ascii=False)
        self._msg(f"Projeto salvo em {caminho}.")

    def _abrir(self, _=None):
        caminho = self._caminho()
        try:
            with open(caminho, encoding="utf-8") as arquivo:
                est = estrutura_de_dict(json.load(arquivo))
        except (OSError, ValueError) as erro:
            self._msg(f"Não foi possível abrir: {erro}")
            return
        self._salvar_historico()
        self.est = EstadoEditor.de_estrutura(est, grade=GRADE_PADRAO)
        self.unidades_texto = rotulo_unidades(est.unidades)
        self._msg(f"Projeto aberto: {len(est.barras)} barra(s).")
        self.redesenhar()

    def _novo(self, _=None):
        self._salvar_historico()
        unidades = self.est.unidades
        self.est = EstadoEditor(grade=GRADE_PADRAO)
        self.est.unidades = unidades
        self._msg("Área limpa. Ctrl+Z desfaz.")
        self.redesenhar()


# ----- ícones -----

def _desenhar_icone(ax, nome: str):
    """Desenha o ícone da ferramenta ou ação num eixo com limites de 0 a 1."""
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    cor = ICONE_COR
    if nome == "Mover":                                   # quatro setas saindo do centro
        for ponta in ((0.5, 0.94), (0.5, 0.06), (0.06, 0.5), (0.94, 0.5)):
            _seta(ax, (0.5, 0.5), ponta, cor, lw=2.2)
        ax.scatter([0.5], [0.5], s=18, color=cor, zorder=5)
    elif nome == "Barra":                                 # barra com dois nós
        ax.plot([0.14, 0.86], [0.28, 0.72], color=cor, lw=5, solid_capstyle="round")
        ax.scatter([0.14, 0.86], [0.28, 0.72], s=70, facecolor="white", edgecolor=cor, linewidths=2, zorder=5)
    elif nome == "Apoio":                                 # articulado: triângulo sobre o chão
        ax.add_patch(Polygon([(0.5, 0.88), (0.2, 0.3), (0.8, 0.3)], closed=True,
                             facecolor="none", edgecolor=cor, lw=2.2))
        ax.plot([0.08, 0.92], [0.14, 0.14], color=cor, lw=2.2)
    elif nome == "Carga":                                 # seta para baixo
        _seta(ax, (0.5, 0.95), (0.5, 0.26), cor, lw=3.2)
        ax.plot([0.2, 0.8], [0.1, 0.1], color=cor, lw=2.2)
    elif nome == "Apagar":                                # X
        ax.plot([0.2, 0.8], [0.2, 0.8], color=ICONE_PERIGO, lw=4, solid_capstyle="round")
        ax.plot([0.2, 0.8], [0.8, 0.2], color=ICONE_PERIGO, lw=4, solid_capstyle="round")
    elif nome in ("ZoomMais", "ZoomMenos"):               # lupa, com + ou −
        ax.add_patch(Circle((0.42, 0.58), 0.3, facecolor="none", edgecolor=cor, lw=2.4))
        ax.plot([0.64, 0.92], [0.36, 0.08], color=cor, lw=4.2, solid_capstyle="round")      # cabo
        ax.plot([0.28, 0.56], [0.58, 0.58], color=cor, lw=2.4, solid_capstyle="round")      # traço horizontal
        if nome == "ZoomMais":
            ax.plot([0.42, 0.42], [0.44, 0.72], color=cor, lw=2.4, solid_capstyle="round")  # traço vertical
    elif nome == "Ajustar":                               # cantos que se abrem: "caber na tela"
        for sx, sy in ((0.1, 0.1), (0.9, 0.1), (0.1, 0.9), (0.9, 0.9)):
            dx = 0.28 if sx < 0.5 else -0.28
            dy = 0.28 if sy < 0.5 else -0.28
            ax.plot([sx + dx, sx, sx], [sy, sy, sy + dy], color=cor, lw=2.6, solid_capstyle="round")
        ax.add_patch(Rectangle((0.34, 0.34), 0.32, 0.32, facecolor="none", edgecolor=cor, lw=2.0))
    elif nome == "Voltar":                                # seta para a esquerda
        _seta(ax, (0.94, 0.5), (0.08, 0.5), cor, lw=3.2)
    elif nome == "Calcular":                              # triângulo de "play"
        ax.add_patch(Polygon([(0.24, 0.1), (0.24, 0.9), (0.9, 0.5)], closed=True,
                             facecolor=ICONE_OK, edgecolor=ICONE_OK))
    elif nome == "Salvar":                                # disquete
        ax.add_patch(Rectangle((0.1, 0.1), 0.8, 0.8, facecolor="none", edgecolor=cor, lw=2.2))
        ax.add_patch(Rectangle((0.28, 0.1), 0.44, 0.32, facecolor="none", edgecolor=cor, lw=2.2))
        ax.add_patch(Rectangle((0.3, 0.62), 0.4, 0.28, facecolor=cor, edgecolor=cor))
    elif nome == "Abrir":                                 # pasta
        ax.add_patch(Polygon([(0.06, 0.18), (0.06, 0.84), (0.42, 0.84), (0.5, 0.72), (0.94, 0.72), (0.94, 0.18)],
                             closed=True, facecolor="none", edgecolor=cor, lw=2.2))
    elif nome == "Limpar":                                # lixeira
        ax.add_patch(Rectangle((0.26, 0.12), 0.48, 0.66, facecolor="none", edgecolor=cor, lw=2.2))
        ax.plot([0.14, 0.86], [0.82, 0.82], color=cor, lw=2.2)
        ax.plot([0.4, 0.6], [0.92, 0.92], color=cor, lw=2.2)


def _marcas(inicio: float, fim: float, passo: float) -> list[float]:
    """Marcas da grade entre inicio e fim, em múltiplos do passo (limitadas para não poluir)."""
    n = int((fim - inicio) / passo)
    if n > 20:
        passo = (fim - inicio) / 10
    marcas, v = [], round(inicio / passo) * passo
    while v <= fim + 1e-9:
        if v >= inicio - 1e-9:
            marcas.append(round(v, 9))
        v += passo
    return marcas


def abrir_editor(caminho: str | None = None):
    """Abre o editor. Se um caminho de projeto for dado, carrega esse projeto antes."""
    gui = EditorGUI()
    if caminho:
        gui.arquivo = caminho
        gui._abrir()
    plt.show()
