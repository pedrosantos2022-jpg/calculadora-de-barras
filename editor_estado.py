"""
Estado do editor gráfico, sem janela.

Aqui ficam as operações de edição (criar barra, mover nó, definir apoio, apagar, rótula...).
Tudo é guardado por COORDENADAS, não por número de nó: assim, ao mover um nó, os apoios e as
cargas dele vão junto. Na hora de calcular, `para_estrutura` converte para o formato do modelo
(nós numerados), usando a mesma numeração do terminal.
"""

from __future__ import annotations

import math

from modelo import Apoio, Barra, Carga, Estrutura, Propriedades, Unidades, agrupar_nos

Ponto = tuple[float, float]


def _distancia_ao_segmento(p: Ponto, a: Ponto, b: Ponto) -> tuple[float, float]:
    """Distância de p ao segmento ab e posição t (0 = início, 1 = fim) da projeção."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    comp2 = dx * dx + dy * dy
    if comp2 == 0:
        return math.dist(p, a), 0.0
    t = ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / comp2
    t_limitado = min(1.0, max(0.0, t))            # a projeção fica dentro do segmento
    proj = (a[0] + t_limitado * dx, a[1] + t_limitado * dy)
    return math.dist(p, proj), t


class EstadoEditor:
    """Dados desenhados na tela, com as operações de edição."""

    def __init__(self, grade: float = 0.5):
        self.grade = grade                               # espaçamento da grade (unidade de comprimento)
        self.barras: list[Barra] = []                    # barras, na ordem em que foram criadas
        self.apoios: dict[Ponto, Apoio] = {}             # apoio por ponto (coordenadas)
        # cargas: {"tipo", "ponto" (concentrada/momento), "barra" (distribuída, 1-based), "valor",
        #          "angulo", "referencia", "caso"}
        self.cargas: list[dict] = []
        self.propriedades = Propriedades()
        self.unidades = Unidades()
        self.combinacao: dict[str, float] | None = None

    # ----- geometria básica -----

    def ajustar(self, x: float, y: float) -> Ponto:
        """Encaixa um ponto na grade."""
        g = self.grade
        return (round(round(x / g) * g, 9), round(round(y / g) * g, 9))

    def pontos(self) -> list[Ponto]:
        """Todos os pontos extremos das barras, sem repetir."""
        vistos: list[Ponto] = []
        for b in self.barras:
            for p in (b.inicio, b.fim):
                if p not in vistos:
                    vistos.append(p)
        return vistos

    def no_proximo(self, x: float, y: float, tol: float) -> Ponto | None:
        """Ponto (nó) mais próximo de (x, y), se estiver a até tol. Senão None."""
        melhor, dmin = None, tol
        for p in self.pontos():
            d = math.dist((x, y), p)
            if d <= dmin:
                melhor, dmin = p, d
        return melhor

    def barra_proxima(self, x: float, y: float, tol: float) -> tuple[int, float] | None:
        """Índice (0-based) da barra mais próxima de (x, y) e a posição t da projeção, se a até tol."""
        melhor, dmin = None, tol
        for i, b in enumerate(self.barras):
            d, t = _distancia_ao_segmento((x, y), b.inicio, b.fim)
            if d <= dmin:
                melhor, dmin = (i, t), d
        return melhor

    def carga_proxima(self, x: float, y: float, tol: float, h: float) -> int | None:
        """Índice (0-based) da carga desenhada mais próxima de (x, y), ou None.

        h é a unidade de desenho (o tamanho das setas e do arco no editor). A geometria é a mesma
        do desenho: seta da força (cauda a 2,6·h do nó), arco do momento (raio 1,6·h) e a faixa
        das setas da carga distribuída (a 2·h da barra). Cliques sobre uma barra (a até `tol`)
        não contam como clique na carga distribuída: esses são da barra.
        """
        melhor, menor = None, None
        margem = max(tol, 0.3 * h)
        for i, carga in enumerate(self.cargas):
            distancia = self._distancia_a_carga(carga, (x, y), tol, h, margem)
            if distancia is not None and (menor is None or distancia < menor):
                melhor, menor = i, distancia
        return melhor

    def _distancia_a_carga(self, carga: dict, p: Ponto, tol: float, h: float, margem: float) -> float | None:
        """Distância de p ao desenho da carga se p a acerta; senão None."""
        if carga["tipo"] == "concentrada":
            rad = math.radians(carga.get("angulo", 270.0) % 360)
            no = carga["ponto"]
            cauda = (no[0] - math.cos(rad) * 2.6 * h, no[1] - math.sin(rad) * 2.6 * h)
            distancia, _ = _distancia_ao_segmento(p, cauda, no)          # corpo da seta
            return distancia if distancia <= margem else None
        if carga["tipo"] == "momento":
            distancia = abs(math.dist(p, carga["ponto"]) - 1.6 * h)       # sobre o arco
            return distancia if distancia <= margem else None
        if carga["tipo"] == "distribuida":
            if not 1 <= carga["barra"] <= len(self.barras):
                return None
            a, b = self.barras[carga["barra"] - 1].inicio, self.barras[carga["barra"] - 1].fim
            dist_barra, _ = _distancia_ao_segmento(p, a, b)
            if dist_barra <= tol:                                         # em cima da barra: é da barra
                return None
            sinal = -1.0 if carga["valor"] < 0 else 1.0
            if carga.get("referencia", "vertical") == "vertical":
                dx, dy = 0.0, sinal
            else:                                                         # perpendicular à barra
                comp = math.dist(a, b)
                dx, dy = -(b[1] - a[1]) / comp * sinal, (b[0] - a[0]) / comp * sinal
            # faixa das setas: paralelogramo A + s·(B−A) + k·(−d·2h), com s e k entre 0 e 1
            v1 = (b[0] - a[0], b[1] - a[1])
            v2 = (-dx * 2 * h, -dy * 2 * h)
            det = v1[0] * v2[1] - v1[1] * v2[0]
            if abs(det) < 1e-9:                                           # setas paralelas à barra
                return None
            cx, cy = p[0] - a[0], p[1] - a[1]
            s = (cx * v2[1] - cy * v2[0]) / det
            k = (v1[0] * cy - v1[1] * cx) / det
            return dist_barra if (-0.02 <= s <= 1.02 and 0 <= k <= 1.2) else None
        return None

    def remover_carga(self, indice: int) -> dict:
        """Apaga a carga na posição indice (0-based) e devolve o que foi apagado."""
        return self.cargas.pop(indice)

    # ----- operações de edição -----

    def adicionar_barra(self, inicio: Ponto, fim: Ponto) -> bool:
        """Cria uma barra. Devolve False se início e fim são iguais (barra nula)."""
        if inicio == fim:
            return False
        self.barras.append(Barra(inicio, fim))
        return True

    def mover_no(self, antigo: Ponto, novo: Ponto) -> None:
        """Move um nó: as barras, o apoio e as cargas nesse ponto acompanham."""
        if novo == antigo:
            return
        for i, b in enumerate(self.barras):
            inicio = novo if b.inicio == antigo else b.inicio
            fim = novo if b.fim == antigo else b.fim
            self.barras[i] = Barra(inicio, fim, EA=b.EA, EI=b.EI,
                                   rotula_inicio=b.rotula_inicio, rotula_fim=b.rotula_fim)
        if antigo in self.apoios:
            self.apoios[novo] = self.apoios.pop(antigo)
        for c in self.cargas:
            if c.get("ponto") == antigo:
                c["ponto"] = novo

    def definir_apoio(self, ponto: Ponto, apoio: Apoio | None) -> None:
        """Coloca um apoio no ponto. apoio=None (ou tipo 'livre') remove o apoio."""
        if apoio is None or apoio.tipo == "livre":
            self.apoios.pop(ponto, None)
        else:
            self.apoios[ponto] = apoio

    def adicionar_carga(self, carga: dict) -> None:
        """Acrescenta uma carga (dicionário no formato descrito no início da classe)."""
        self.cargas.append(carga)

    def remover_barra(self, indice: int) -> None:
        """Apaga uma barra (0-based). Cargas distribuídas dela somem; as das demais são renumeradas."""
        del self.barras[indice]
        novas = []
        for c in self.cargas:
            if c["tipo"] == "distribuida":
                if c["barra"] == indice + 1:
                    continue                              # carga dessa barra: some junto
                if c["barra"] > indice + 1:
                    c = {**c, "barra": c["barra"] - 1}
            novas.append(c)
        self.cargas = novas
        self._limpar_orfaos()

    def remover_em(self, ponto: Ponto) -> None:
        """Apaga o apoio e as cargas nodais de um ponto."""
        self.apoios.pop(ponto, None)
        self.cargas = [c for c in self.cargas if c.get("ponto") != ponto]

    def alternar_rotula(self, indice: int, t: float) -> str:
        """Liga/desliga a rótula da extremidade mais próxima da posição t. Devolve a extremidade mexida."""
        b = self.barras[indice]
        extremidade = "inicio" if t < 0.5 else "fim"
        if extremidade == "inicio":
            novo = Barra(b.inicio, b.fim, EA=b.EA, EI=b.EI, rotula_inicio=not b.rotula_inicio, rotula_fim=b.rotula_fim)
        else:
            novo = Barra(b.inicio, b.fim, EA=b.EA, EI=b.EI, rotula_inicio=b.rotula_inicio, rotula_fim=not b.rotula_fim)
        self.barras[indice] = novo
        return extremidade

    def snapshot(self) -> dict:
        """Cópia do estado editável (para desfazer)."""
        return {"barras": list(self.barras), "apoios": dict(self.apoios),
                "cargas": [dict(c) for c in self.cargas]}

    def restaurar(self, snap: dict) -> None:
        """Volta ao estado de um snapshot."""
        self.barras = list(snap["barras"])
        self.apoios = dict(snap["apoios"])
        self.cargas = [dict(c) for c in snap["cargas"]]

    def _limpar_orfaos(self) -> None:
        """Remove apoios e cargas em pontos que não são mais extremos de barra."""
        validos = set(self.pontos())
        self.apoios = {p: a for p, a in self.apoios.items() if p in validos}
        self.cargas = [c for c in self.cargas if c.get("ponto") is None or c["ponto"] in validos]

    # ----- conversão para o cálculo e vice-versa -----

    def para_estrutura(self) -> Estrutura:
        """Converte para a Estrutura do modelo (nós numerados como no terminal)."""
        coords, _, _ = agrupar_nos(self.barras)
        escala_tol = 1e-9

        def id_de(p: Ponto):
            for id_no, q in coords.items():
                if math.dist(p, q) <= escala_tol:
                    return id_no
            return None

        apoios = {}
        for p, apoio in self.apoios.items():
            no = id_de(p)
            if no is not None:
                apoios[no] = apoio

        cargas = []
        for c in self.cargas:
            if c["tipo"] == "distribuida":
                cargas.append(Carga("distribuida", barra=c["barra"], valor=c["valor"],
                                    referencia=c.get("referencia", "vertical"), caso=c.get("caso", "Padrão")))
            else:
                no = id_de(c["ponto"])
                if no is None:
                    continue
                cargas.append(Carga(c["tipo"], no=no, valor=c["valor"], angulo=c.get("angulo", 270.0),
                                    caso=c.get("caso", "Padrão")))
        return Estrutura(barras=list(self.barras), apoios=apoios, cargas=cargas,
                         propriedades=self.propriedades, unidades=self.unidades, combinacao=self.combinacao)

    @classmethod
    def de_estrutura(cls, est: Estrutura, grade: float = 0.5) -> "EstadoEditor":
        """Cria o estado de edição a partir de uma Estrutura (por exemplo, um projeto aberto)."""
        e = cls(grade)
        e.barras = list(est.barras)
        coords, _, _ = agrupar_nos(est.barras)
        for no, apoio in est.apoios.items():
            if no in coords:
                e.apoios[coords[no]] = apoio
        for c in est.cargas:
            if c.tipo == "distribuida":
                e.cargas.append({"tipo": "distribuida", "barra": c.barra, "valor": c.valor,
                                 "referencia": c.referencia, "caso": c.caso})
            elif c.no in coords:
                e.cargas.append({"tipo": c.tipo, "ponto": coords[c.no], "valor": c.valor,
                                 "angulo": c.angulo, "caso": c.caso})
        e.propriedades = est.propriedades
        e.unidades = est.unidades
        e.combinacao = est.combinacao
        return e
