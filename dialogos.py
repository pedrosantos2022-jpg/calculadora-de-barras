"""
Janelinhas (menus) do editor: aparecem ao colocar uma carga ou um apoio.

Usam o tkinter, que já é o motor de janelas do matplotlib no Windows. Cada janelinha é
modal: tem campos de texto, botões OK e Cancelar, Enter confirma e Esc cancela.
O resultado é um dicionário, ou None se o usuário cancelou.

Cada classe tem `_ok()` separado de `mostrar()`, para poder ser testada sem abrir a janela.
"""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from modelo import Unidades

TIPOS_APOIO = [
    ("articulado", "Articulado (impede x e y)"),
    ("fixo", "Fixo / engaste (impede x, y e giro)"),
    ("rolete", "Rolete (impede uma direção)"),
    ("mola", "Mola (impede uma direção, com rigidez)"),
    ("livre", "Livre (remove o apoio)"),
]


def _numero(texto: str) -> float:
    """Converte o texto em número, aceitando vírgula. Lança ValueError se não for número."""
    return float(texto.strip().replace(",", "."))


class _Dialogo:
    """Base: janela modal com um corpo em grade, uma linha de erro e os botões OK/Cancelar."""

    def __init__(self, pai, titulo: str):
        self.pai = pai
        self.resultado: dict | None = None
        self.top = tk.Toplevel(pai)
        self.top.title(titulo)
        self.top.resizable(False, False)
        self.corpo = ttk.Frame(self.top, padding=(16, 14, 16, 8))
        self.corpo.grid(row=0, column=0, sticky="nsew")
        self.erro = tk.StringVar()
        self._linha = 0

    def _proxima_linha(self) -> int:
        self._linha += 1
        return self._linha

    def campo(self, rotulo: str, variavel: tk.StringVar, ajuda: str = "") -> ttk.Entry:
        """Rótulo + caixa de texto (com um texto de ajuda pequeno embaixo, se houver)."""
        linha = self._proxima_linha()
        ttk.Label(self.corpo, text=rotulo).grid(row=linha, column=0, sticky="w", pady=(6, 0))
        entrada = ttk.Entry(self.corpo, textvariable=variavel, width=18)
        entrada.grid(row=linha, column=1, sticky="we", pady=(6, 0), padx=(10, 0))
        if ajuda:
            ttk.Label(self.corpo, text=ajuda, foreground="#6b6a66").grid(
                row=self._proxima_linha(), column=0, columnspan=2, sticky="w")
        return entrada

    def opcoes(self, rotulo: str, variavel: tk.StringVar, itens: list[tuple[str, str]], comando=None) -> list:
        """Grupo de botões de opção (um embaixo do outro). Devolve a lista de botões criados."""
        linha = self._proxima_linha()
        ttk.Label(self.corpo, text=rotulo).grid(row=linha, column=0, sticky="nw", pady=(8, 0))
        quadro = ttk.Frame(self.corpo)
        quadro.grid(row=linha, column=1, sticky="w", pady=(6, 0), padx=(10, 0))
        botoes = []
        for valor, texto in itens:
            botao = ttk.Radiobutton(quadro, text=texto, value=valor, variable=variavel, command=comando)
            botao.pack(anchor="w")
            botoes.append(botao)
        return botoes

    def botoes(self):
        """Linha de erro e botões OK/Cancelar; liga Enter e Esc."""
        ttk.Label(self.corpo, textvariable=self.erro, foreground="#d03b3b").grid(
            row=self._proxima_linha(), column=0, columnspan=2, sticky="w", pady=(8, 0))
        quadro = ttk.Frame(self.corpo)
        quadro.grid(row=self._proxima_linha(), column=0, columnspan=2, sticky="e", pady=(8, 4))
        ttk.Button(quadro, text="OK", command=self._ok).pack(side="left", padx=(0, 6))
        ttk.Button(quadro, text="Cancelar", command=self._cancelar).pack(side="left")
        self.top.bind("<Return>", lambda _e: self._ok())
        self.top.bind("<Escape>", lambda _e: self._cancelar())

    def _ok(self):                                   # implementado em cada janelinha
        raise NotImplementedError

    def _cancelar(self):
        self.resultado = None
        self.top.destroy()

    def _falha(self, mensagem: str):
        """Mostra o erro na própria janelinha e a mantém aberta."""
        self.erro.set(mensagem)

    def mostrar(self) -> dict | None:
        """Centraliza em relação à janela do editor e espera o usuário fechar."""
        self.top.update_idletasks()
        try:
            x = self.pai.winfo_rootx() + (self.pai.winfo_width() - self.top.winfo_width()) // 2
            y = self.pai.winfo_rooty() + (self.pai.winfo_height() - self.top.winfo_height()) // 2
            self.top.geometry(f"+{max(x, 0)}+{max(y, 0)}")
        except tk.TclError:
            pass
        self.top.transient(self.pai)
        self.top.grab_set()
        self.top.focus_force()
        self.top.wait_window()
        return self.resultado


class DialogoCargaNo(_Dialogo):
    """Carga em um nó: força concentrada (com ângulo) ou momento."""

    def __init__(self, pai, padrao: dict, unidades: Unidades):
        super().__init__(pai, "Carga no nó")
        self.unidades = unidades
        self.tipo = tk.StringVar(value=padrao.get("tipo", "concentrada"))
        self.valor = tk.StringVar(value=f"{padrao.get('valor', 10.0):g}")
        self.angulo = tk.StringVar(value=f"{padrao.get('angulo', 270.0):g}")

        self.opcoes("Tipo", self.tipo,
                    [("concentrada", "Força concentrada"), ("momento", "Momento")], self._atualizar)
        self.rotulo_valor = ttk.Label(self.corpo, text="")
        linha = self._proxima_linha()
        self.rotulo_valor.grid(row=linha, column=0, sticky="w", pady=(6, 0))
        self.entrada_valor = ttk.Entry(self.corpo, textvariable=self.valor, width=18)
        self.entrada_valor.grid(row=linha, column=1, sticky="we", pady=(6, 0), padx=(10, 0))
        self.entrada_angulo = self.campo("Ângulo (graus)", self.angulo,
                                         "0 = direita, 90 = para cima, 270 = para baixo")
        self.botoes()
        self._atualizar()
        self.entrada_valor.focus_set()
        self.entrada_valor.select_range(0, "end")

    def _atualizar(self):
        """Rótulo da intensidade e liga/desliga o ângulo conforme o tipo."""
        if self.tipo.get() == "momento":
            self.rotulo_valor.config(text=f"Momento ({self.unidades.momento})")
            self.entrada_angulo.state(["disabled"])
        else:
            self.rotulo_valor.config(text=f"Intensidade ({self.unidades.forca})")
            self.entrada_angulo.state(["!disabled"])

    def _ok(self):
        try:
            valor = _numero(self.valor.get())
            angulo = _numero(self.angulo.get()) if self.tipo.get() == "concentrada" else 270.0
        except ValueError:
            self._falha("Digite números válidos.")
            return
        self.resultado = {"tipo": self.tipo.get(), "valor": valor, "angulo": angulo}
        self.top.destroy()


class DialogoCargaBarra(_Dialogo):
    """Carga distribuída uniforme em uma barra."""

    def __init__(self, pai, padrao: dict, unidades: Unidades, numero_barra: int):
        super().__init__(pai, f"Carga distribuída na barra B{numero_barra}")
        self.valor = tk.StringVar(value=f"{padrao.get('valor', -5.0):g}")
        self.referencia = tk.StringVar(value=padrao.get("referencia", "vertical"))
        self.entrada_valor = self.campo(f"Intensidade q ({unidades.forca}/{unidades.comprimento})", self.valor,
                                        "Negativo = para baixo (referência vertical)")
        self.opcoes("Direção", self.referencia,
                    [("vertical", "Vertical (eixo global)"), ("barra", "Perpendicular à barra")])
        self.botoes()
        self.entrada_valor.focus_set()
        self.entrada_valor.select_range(0, "end")

    def _ok(self):
        try:
            valor = _numero(self.valor.get())
        except ValueError:
            self._falha("Digite um número válido.")
            return
        self.resultado = {"tipo": "distribuida", "valor": valor, "referencia": self.referencia.get()}
        self.top.destroy()


class DialogoApoio(_Dialogo):
    """Apoio em um nó: tipo, direção (rolete e mola) e rigidez (mola)."""

    def __init__(self, pai, padrao: dict):
        super().__init__(pai, "Apoio no nó")
        self.tipo = tk.StringVar(value=padrao.get("tipo", "articulado"))
        self.direcao = tk.StringVar(value=padrao.get("direcao", "vertical"))
        rigidez = padrao.get("rigidez")
        self.rigidez = tk.StringVar(value=f"{1000.0 if rigidez is None else rigidez:g}")
        self.opcoes("Tipo", self.tipo, TIPOS_APOIO, self._atualizar)
        self.botoes_direcao = self.opcoes("Direção impedida", self.direcao,
                                          [("vertical", "Vertical"), ("horizontal", "Horizontal")])
        self.entrada_rigidez = self.campo("Rigidez k da mola", self.rigidez, "Força por comprimento")
        self.botoes()
        self._atualizar()

    def _atualizar(self):
        """Direção só para rolete e mola; rigidez só para mola."""
        usa_direcao = self.tipo.get() in ("rolete", "mola")
        for botao in self.botoes_direcao:
            botao.state(["!disabled"] if usa_direcao else ["disabled"])
        self.entrada_rigidez.state(["!disabled"] if self.tipo.get() == "mola" else ["disabled"])

    def _ok(self):
        rigidez = None
        if self.tipo.get() == "mola":
            try:
                rigidez = _numero(self.rigidez.get())
            except ValueError:
                self._falha("Digite um número válido para a rigidez.")
                return
            if rigidez <= 0:
                self._falha("A rigidez deve ser positiva.")
                return
        self.resultado = {"tipo": self.tipo.get(), "direcao": self.direcao.get(), "rigidez": rigidez}
        self.top.destroy()
