"""
Núcleo de cálculo da calculadora estrutural.

Este módulo não tem interface gráfica. Ele guarda os dados da estrutura,
agrupa pontos quase coincidentes em nós, monta o modelo do anastruct,
resolve, converte os resultados para a convenção de engenharia e confere
o equilíbrio. Assim ele pode ser testado sem janela.

Convenção de sinais na SAÍDA (engenharia):
  - Reações e deslocamentos: sentido físico (+x direita, +y para cima).
  - M (momento fletor): positivo quando traciona a face inferior da barra (sagging).
  - Q (cortante): positivo quando a reação do apoio esquerdo da barra aponta para cima.
  - N (normal): positivo quando traciona a barra.
O anastruct usa sinais opostos para M, Q, reações e deslocamentos; a conversão é feita aqui.
"""

from __future__ import annotations

import math                          # dist, isfinite, radians, cos, sin
from dataclasses import dataclass, field, replace

from anastruct import SystemElements  # motor de análise estrutural


# ---------------------------------------------------------------------------
# Constantes do domínio
# ---------------------------------------------------------------------------

# Tipos de apoio aceitos pelo programa
TIPOS_APOIO = ("livre", "articulado", "fixo", "rolete", "mola")

# Quantas translações/rotações cada apoio impede (usado para a contagem de estabilidade)
RESTRICOES = {"livre": 0, "articulado": 2, "fixo": 3, "rolete": 1, "mola": 1}

# Tipos de carga aceitos
TIPOS_CARGA = ("concentrada", "momento", "distribuida")

# Direções aceitas para rolete e mola: qual deslocamento é impedido
DIRECOES = ("vertical", "horizontal")

# Caso de carga usado quando o usuário não informa outro
CASO_PADRAO = "Padrão"

# Pontos mais próximos que esta fração do tamanho da estrutura são tratados como o mesmo nó.
# Valor pequeno de propósito: uma tolerância grande une barras curtas legítimas (ex.: 1 cm numa estrutura de 1 km).
TOL_RELATIVA = 1e-6


# ---------------------------------------------------------------------------
# Exceções e tipos de dados
# ---------------------------------------------------------------------------

class ErroCalculo(Exception):
    """Falha que impede montar ou resolver a estrutura. A mensagem vai para o usuário."""


@dataclass
class Problema:
    """Um item da validação. nivel='erro' bloqueia o cálculo; 'aviso' só informa."""
    nivel: str                                   # "erro" ou "aviso"
    mensagem: str                                # texto explicando o problema
    alvo: tuple[str, int] | None = None          # ("barra", i) ou ("no", id), para destacar na prévia


@dataclass
class Unidades:
    """Rótulos de unidade. O programa não converte valores: só escreve as unidades escolhidas."""
    forca: str = "kN"                            # unidade de força
    comprimento: str = "m"                       # unidade de comprimento

    @property
    def momento(self) -> str:
        """Unidade de momento: força × comprimento."""
        return f"{self.forca}·{self.comprimento}"


@dataclass
class Barra:
    """Uma barra (elemento) entre dois pontos do plano."""
    inicio: tuple[float, float]                  # (x, y) do ponto inicial
    fim: tuple[float, float]                     # (x, y) do ponto final
    EA: float | None = None                      # rigidez axial própria desta barra (None = usa o global)
    EI: float | None = None                      # rigidez à flexão própria desta barra (None = usa o global)
    rotula_inicio: bool = False                  # rótula (articulação) na extremidade inicial
    rotula_fim: bool = False                     # rótula (articulação) na extremidade final


@dataclass
class Apoio:
    """Apoio aplicado a um nó."""
    tipo: str = "livre"                          # um dos TIPOS_APOIO
    direcao: str = "vertical"                    # rolete e mola: "vertical" ou "horizontal"
    rigidez: float | None = None                 # só a mola: k, em força por comprimento


@dataclass
class Carga:
    """Uma carga aplicada à estrutura."""
    tipo: str                                    # "concentrada", "momento" ou "distribuida"
    no: int | None = None                        # nó de aplicação (concentrada e momento)
    barra: int | None = None                     # barra carregada, numerada a partir de 1 (distribuida)
    valor: float = 0.0                           # F (concentrada), Tz (momento) ou q (distribuida)
    angulo: float = 270.0                        # só concentrada: 0 = +x, 90 = +y, anti-horário (270 = para baixo)
    referencia: str = "vertical"                 # só distribuida: "vertical" (eixo global) ou "barra" (perpendicular)
    caso: str = CASO_PADRAO                      # caso de carga (ex.: "Peso próprio", "Sobrecarga")


@dataclass
class Propriedades:
    """Propriedades padrão do material e da seção, usadas por barras que não têm as suas próprias."""
    E: float = 2.1e8                             # módulo de elasticidade (kN/m², aço ≈ 210 GPa)
    A: float = 1e-3                              # área da seção (m²)
    I: float = 1e-5                              # momento de inércia da seção (m⁴)


@dataclass
class Estrutura:
    """Todos os dados que descrevem a estrutura. É a entrada do cálculo."""
    barras: list[Barra] = field(default_factory=list)          # barras, numeradas de 1 em diante
    apoios: dict[int, Apoio] = field(default_factory=dict)     # chave = id do nó
    cargas: list[Carga] = field(default_factory=list)
    propriedades: Propriedades = field(default_factory=Propriedades)
    unidades: Unidades = field(default_factory=Unidades)
    combinacao: dict[str, float] | None = None                 # fatores por caso (ex.: {"Peso": 1.4}); None = soma simples


@dataclass
class Resultado:
    """Saída do cálculo, já na convenção de engenharia (ver o cabeçalho do módulo)."""
    ss: SystemElements | None                    # modelo resolvido do anastruct (None em combinações)
    coords: dict[int, tuple[float, float]]       # id do nó -> (x, y)
    pares: list[tuple[int, int]]                 # (nó inicial, nó final) de cada barra
    reacoes: dict[int, dict[str, float]]         # id do nó -> {"Fx", "Fy", "Tz"} no sentido físico
    barras: dict[int, dict]                      # id da barra -> arrays M, Q, N, u, w e máximos/mínimos
    deslocamentos: dict[int, dict[str, float]]   # id do nó -> {"ux", "uy"} no sentido físico
    equilibrio: dict                             # {"ok", "residuos", "aplicado", "reacoes_somadas"}
    maximos: dict[str, float]                    # maiores valores absolutos: M, Q, N, R, u


# ---------------------------------------------------------------------------
# Utilidades geométricas
# ---------------------------------------------------------------------------

def _finito(ponto) -> bool:
    """True se as duas coordenadas são números finitos (sem nan nem inf)."""
    return all(math.isfinite(v) for v in ponto)


def escala(barras: list[Barra]) -> float:
    """Tamanho característico da estrutura: maior extensão em x ou y (mínimo 1)."""
    pontos = [p for b in barras for p in (b.inicio, b.fim) if _finito(p)]
    if not pontos:
        return 1.0
    xs = [p[0] for p in pontos]                  # todas as coordenadas x
    ys = [p[1] for p in pontos]                  # todas as coordenadas y
    return max(max(xs) - min(xs), max(ys) - min(ys), 1.0)


def agrupar_nos(barras: list[Barra]):
    """Une pontos quase coincidentes em um único nó e numera os nós.

    Devolve uma tupla com:
      coords:  {id_no: (x, y)}, ids 1, 2, 3... na ordem em que aparecem
      pares:   [(no_inicial, no_final)] para cada barra, na mesma ordem
      unidos:  [(ponto, id_no)] para pontos que foram aproximados de um nó existente
    """
    tol = TOL_RELATIVA * escala(barras)          # distância abaixo da qual dois pontos são o mesmo nó
    coords: dict[int, tuple[float, float]] = {}  # nós já criados
    pares: list[tuple[int, int]] = []            # ligação de cada barra aos nós
    unidos: list[tuple[tuple[float, float], int]] = []

    def achar_ou_criar(ponto):
        """Devolve o id de um nó próximo ao ponto, ou cria um novo nó."""
        for id_no, q in coords.items():          # procura nó existente
            distancia = math.dist(ponto, q)      # distância entre o ponto e o nó
            if distancia <= tol:
                if distancia > 0:                # não era exatamente igual: registra a aproximação
                    unidos.append((ponto, id_no))
                return id_no
        novo_id = len(coords) + 1                # próximo id disponível
        coords[novo_id] = ponto
        return novo_id

    for barra in barras:
        pares.append((achar_ou_criar(barra.inicio), achar_ou_criar(barra.fim)))
    return coords, pares, unidos


# ---------------------------------------------------------------------------
# Leitura e escrita de projetos (JSON)
# ---------------------------------------------------------------------------

def _par(valor) -> tuple[float, float]:
    """Converte uma lista [x, y] em tupla de floats. Lança ValueError se não couber."""
    if not isinstance(valor, (list, tuple)) or len(valor) != 2:
        raise ValueError("cada ponto deve ser [x, y]")
    return float(valor[0]), float(valor[1])


def _opcional_float(valor):
    """None continua None; qualquer outro valor vira float."""
    return None if valor is None else float(valor)


def estrutura_de_dict(dados: dict) -> Estrutura:
    """Cria uma Estrutura a partir de um dicionário (vindo do JSON). Lança ValueError se o formato estiver errado."""
    if not isinstance(dados, dict):
        raise ValueError("o arquivo não contém um objeto JSON")
    try:
        barras = [
            Barra(
                _par(b["inicio"]),
                _par(b["fim"]),
                EA=_opcional_float(b.get("EA")),
                EI=_opcional_float(b.get("EI")),
                rotula_inicio=bool(b.get("rotula_inicio", False)),
                rotula_fim=bool(b.get("rotula_fim", False)),
            )
            for b in dados.get("barras", [])
        ]
        apoios = {}
        for chave, a in dados.get("apoios", {}).items():
            apoios[int(chave)] = Apoio(
                tipo=str(a["tipo"]),
                direcao=str(a.get("direcao", "vertical")),
                rigidez=_opcional_float(a.get("rigidez")),
            )
        cargas = [Carga(**c) for c in dados.get("cargas", [])]   # campo desconhecido gera TypeError
        p = dados.get("propriedades", {})
        propriedades = Propriedades(
            E=float(p.get("E", Propriedades.E)),
            A=float(p.get("A", Propriedades.A)),
            I=float(p.get("I", Propriedades.I)),
        )
        u = dados.get("unidades", {})
        unidades = Unidades(forca=str(u.get("forca", "kN")), comprimento=str(u.get("comprimento", "m")))
        combinacao = dados.get("combinacao")
        if combinacao is not None:
            combinacao = {str(k): float(v) for k, v in combinacao.items()}
    except (KeyError, TypeError, ValueError, AttributeError) as erro:
        raise ValueError(f"arquivo de projeto inválido: {erro}") from erro
    return Estrutura(barras, apoios, cargas, propriedades, unidades, combinacao)


def estrutura_para_dict(est: Estrutura) -> dict:
    """Converte a Estrutura em dicionário pronto para salvar como JSON."""
    return {
        "barras": [
            {"inicio": list(b.inicio), "fim": list(b.fim), "EA": b.EA, "EI": b.EI,
             "rotula_inicio": b.rotula_inicio, "rotula_fim": b.rotula_fim}
            for b in est.barras
        ],
        "apoios": {
            str(no): {"tipo": a.tipo, "direcao": a.direcao, "rigidez": a.rigidez}
            for no, a in est.apoios.items()
        },
        "cargas": [vars(c).copy() for c in est.cargas],
        "propriedades": vars(est.propriedades).copy(),
        "unidades": vars(est.unidades).copy(),
        "combinacao": est.combinacao,
    }


# ---------------------------------------------------------------------------
# Cargas e equilíbrio
# ---------------------------------------------------------------------------

def _cargas_aplicadas(est: Estrutura, coords, pares) -> dict[str, float]:
    """Soma as cargas aplicadas em Fx, Fy e no momento em torno da origem (Tz).

    Usada na verificação de equilíbrio. A carga distribuída entra pela
    resultante (q·L) aplicada no meio da barra.
    """
    fx = fy = mz = 0.0
    for carga in est.cargas:
        if carga.tipo == "concentrada":
            rad = math.radians(carga.angulo % 360)           # normaliza o ângulo para 0–360°
            ffx = carga.valor * math.cos(rad)                # componente em x
            ffy = carga.valor * math.sin(rad)                # componente em y
            x, y = coords[carga.no]
            fx += ffx
            fy += ffy
            mz += x * ffy - y * ffx                          # momento da força em torno da origem
        elif carga.tipo == "momento":
            mz += carga.valor
        elif carga.tipo == "distribuida":
            i, j = pares[carga.barra - 1]                    # nós da barra carregada
            (x1, y1), (x2, y2) = coords[i], coords[j]
            comprimento = math.dist((x1, y1), (x2, y2))     # L da barra
            if carga.referencia == "vertical":
                rfx, rfy = 0.0, carga.valor * comprimento    # resultante vertical q·L
            else:
                # perpendicular à barra: vetor unitário normal, na mesma convenção do anastruct
                nx = -(y2 - y1) / comprimento
                ny = (x2 - x1) / comprimento
                rfx, rfy = carga.valor * comprimento * nx, carga.valor * comprimento * ny
            xc, yc = (x1 + x2) / 2, (y1 + y2) / 2           # ponto de aplicação da resultante
            fx += rfx
            fy += rfy
            mz += xc * rfy - yc * rfx
    return {"Fx": fx, "Fy": fy, "Tz": mz}


# ---------------------------------------------------------------------------
# Montagem do modelo
# ---------------------------------------------------------------------------

def construir(est: Estrutura, validar_antes: bool = True, com_cargas: bool = True):
    """Monta o modelo do anastruct. Devolve (ss, mapa, coords, pares).

    mapa: {id do nó no modelo: id do nó interno do anastruct}.
    Com validar_antes, lança ErroCalculo se a estrutura tiver erros de validação.
    Com com_cargas=False, as cargas ficam de fora (a rigidez não depende delas; usado para
    descobrir quais nós estão sem apoio mesmo antes de a estrutura estar completa).
    """
    from validacao import validar                # import tardio: validacao também importa este módulo

    if validar_antes:
        erros = [p.mensagem for p in validar(est) if p.nivel == "erro"]
        if erros:
            raise ErroCalculo(" ".join(erros))

    coords, pares, _ = agrupar_nos(est.barras)  # nós já unidos pela tolerância
    p = est.propriedades
    ss = SystemElements(EA=p.E * p.A, EI=p.E * p.I)   # rigidez global (padrão de todas as barras)

    for barra, (i, j) in zip(est.barras, pares):      # cria as barras com as coordenadas dos nós unidos
        extra = {}
        if barra.EA is not None:                       # propriedades próprias da barra
            extra["EA"] = barra.EA
        if barra.EI is not None:
            extra["EI"] = barra.EI
        # rótula: mola de rotação de rigidez zero na extremidade (1 = início, 2 = fim)
        rotulas = {}
        if barra.rotula_inicio:
            rotulas[1] = 0
        if barra.rotula_fim:
            rotulas[2] = 0
        if rotulas:
            extra["spring"] = rotulas
        ss.add_element(location=[list(coords[i]), list(coords[j])], **extra)

    # Liga cada id do modelo ao nó interno do anastruct, pelas coordenadas
    mapa: dict[int, int] = {}
    for id_no, (x, y) in coords.items():
        for no_interno in ss.node_map.values():
            if math.isclose(no_interno.vertex.x, x, abs_tol=1e-9) and math.isclose(no_interno.vertex.y, y, abs_tol=1e-9):
                mapa[id_no] = no_interno.id
                break
        else:
            raise ErroCalculo(f"não foi possível localizar o nó {id_no} no modelo interno")

    for id_no, apoio in est.apoios.items():
        if apoio.tipo == "articulado":
            ss.add_support_hinged(node_id=mapa[id_no])
        elif apoio.tipo == "fixo":
            ss.add_support_fixed(node_id=mapa[id_no])
        elif apoio.tipo == "rolete":
            # No anastruct, direction 'x' impede o deslocamento vertical (confirmado por teste)
            ss.add_support_roll(node_id=mapa[id_no], direction="x" if apoio.direcao == "vertical" else "y")
        elif apoio.tipo == "mola":
            # translation 2 = y (vertical), 1 = x (horizontal).
            # roll=True é essencial: sem ele o anastruct prende RIGIDAMENTE a outra translação
            # (a "mola" viraria um apoio articulado com mola, e a carga iria toda para o nó).
            ss.add_support_spring(node_id=mapa[id_no], translation=2 if apoio.direcao == "vertical" else 1,
                                  k=apoio.rigidez, roll=True)

    for carga in (est.cargas if com_cargas else []):
        if carga.tipo == "concentrada":
            rad = math.radians(carga.angulo % 360)           # ângulo normalizado para 0–360°
            ss.point_load(node_id=mapa[carga.no],
                          Fx=carga.valor * math.cos(rad),    # componente horizontal
                          Fy=carga.valor * math.sin(rad))    # componente vertical
        elif carga.tipo == "momento":
            ss.moment_load(node_id=mapa[carga.no], Tz=carga.valor)
        elif carga.tipo == "distribuida":
            # 'y' = vertical global; 'element' = perpendicular à barra
            ss.q_load(q=carga.valor, element_id=carga.barra,
                      direction="y" if carga.referencia == "vertical" else "element")

    return ss, mapa, coords, pares


# ---------------------------------------------------------------------------
# Conversão para a convenção de engenharia e pós-processamento
# ---------------------------------------------------------------------------

# Chaves com esforços e deslocamentos das barras (arrays ou máximos/mínimos)
CHAVES_ESFORCO = ("M", "Q", "N", "Mmin", "Mmax", "Qmin", "Qmax", "Nmin", "Nmax",
                  "u", "w", "umin", "umax", "wmin", "wmax")


def _limpar_ruido(barras: dict, eps: float) -> None:
    """Zera, in place, os valores menores que eps nos resultados de cada barra."""
    for dados in barras.values():
        for chave in CHAVES_ESFORCO:
            valor = dados.get(chave)
            if valor is None:
                continue
            if hasattr(valor, "__len__"):                 # array de pontos ao longo da barra
                dados[chave] = [0.0 if abs(v) < eps else float(v) for v in valor]
            else:                                         # máximo ou mínimo de um único valor
                dados[chave] = 0.0 if abs(valor) < eps else float(valor)


def _converter_barra(bruto: dict) -> dict:
    """Converte os resultados de uma barra do anastruct para a convenção de engenharia.

    M e Q mudam de sinal; N não muda (tração positiva); u e w (deslocamentos relativos) mudam de sinal.
    Máximos e mínimos trocam de lugar quando o sinal muda.
    """
    def lista(chave, sinal):
        return [sinal * float(v) for v in bruto[chave]]

    dados = {"length": float(bruto["length"]), "alpha": float(bruto["alpha"])}
    dados["M"], dados["Q"], dados["N"] = lista("M", -1), lista("Q", -1), lista("N", 1)
    dados["u"], dados["w"] = lista("u", -1), lista("w", -1)
    for chave, sinal in (("M", -1), ("Q", -1), ("N", 1), ("u", -1), ("w", -1)):
        if sinal < 0:   # troca max e min quando o sinal muda
            dados[f"{chave}max"] = -float(bruto[f"{chave}min"])
            dados[f"{chave}min"] = -float(bruto[f"{chave}max"])
        else:
            dados[f"{chave}max"] = float(bruto[f"{chave}max"])
            dados[f"{chave}min"] = float(bruto[f"{chave}min"])
    return dados


def _maximos(barras: dict, reacoes: dict, deslocamentos: dict) -> dict[str, float]:
    """Maiores valores absolutos de cada grandeza (usados em títulos e no resumo)."""
    maximos = {
        "M": max((max(abs(b["Mmax"]), abs(b["Mmin"])) for b in barras.values()), default=0.0),
        "Q": max((max(abs(b["Qmax"]), abs(b["Qmin"])) for b in barras.values()), default=0.0),
        "N": max((max(abs(b["Nmax"]), abs(b["Nmin"])) for b in barras.values()), default=0.0),
        "R": max((max(abs(r["Fx"]), abs(r["Fy"])) for r in reacoes.values()), default=0.0),
        "u": max((math.hypot(d["ux"], d["uy"]) for d in deslocamentos.values()), default=0.0),
    }
    if not all(math.isfinite(v) for v in maximos.values()):
        raise ErroCalculo("o cálculo gerou valores não finitos; revise as propriedades e as cargas")
    return maximos


def _equilibrio(reacoes: dict, coords: dict, aplicado: dict) -> tuple[bool, dict, dict]:
    """Confere se as reações (sentido físico) equilibram as cargas aplicadas.

    Soma das reações + cargas aplicadas deve ser zero em Fx, Fy e no momento (em torno da origem).
    Devolve (ok, resíduos, somas das reações).
    """
    somas = {
        "Fx": sum(r["Fx"] for r in reacoes.values()),
        "Fy": sum(r["Fy"] for r in reacoes.values()),
        # momento das reações em torno da origem: x·Fy − y·Fx + momento próprio (Tz)
        "Tz": sum(coords[no][0] * r["Fy"] - coords[no][1] * r["Fx"] + r["Tz"] for no, r in reacoes.items()),
    }
    residuos = {k: somas[k] + aplicado[k] for k in ("Fx", "Fy", "Tz")}
    escala_forca = max(1.0, *(abs(v) for v in aplicado.values()), *(abs(v) for v in somas.values()))
    ok = all(abs(v) <= 1e-6 * escala_forca for v in residuos.values())
    return ok, residuos, somas


def _traduzir_erro_solver(erro: Exception) -> str:
    """Transforma a exceção técnica do anastruct em uma mensagem compreensível."""
    texto = str(erro)
    if "StabilityError" in texto or "instable" in texto:
        return ("A estrutura é instável (mecanismo): os apoios ou as rótulas não impedem todos os movimentos. "
                "Adicione apoios, retire rótulas ou revise os tipos já definidos.")
    return f"falha no cálculo: {texto}"


# ---------------------------------------------------------------------------
# Cálculo
# ---------------------------------------------------------------------------

def _calcular_unico(est: Estrutura) -> Resultado:
    """Resolve a estrutura com as cargas de est (um único conjunto de cargas)."""
    ss, mapa, coords, pares = construir(est)

    # O anastruct se recusa a resolver uma estrutura sem nenhuma força ("There are no forces on the
    # structure"). Sem carga efetiva (nenhuma carga, ou todas com valor zero), resolvemos com uma
    # força desprezível: os resultados saem ~1e-12, que a limpeza de ruído abaixo zera, e a
    # estrutura ainda é checada quanto à estabilidade. O resultado é todo zero, como o aviso diz.
    sem_carga_efetiva = not any(c.valor != 0 for c in est.cargas)
    if sem_carga_efetiva:
        ss.point_load(node_id=next(iter(ss.node_map)), Fy=-1e-12)

    try:
        ss.solve()                                   # resolve o sistema de equações
    except Exception as erro:                        # exceções do anastruct viram mensagem amigável
        raise ErroCalculo(_traduzir_erro_solver(erro)) from erro

    # Reações e deslocamentos por nó, já no sentido físico (o anastruct os devolve invertidos)
    reacoes, deslocamentos = {}, {}
    for id_no, no_interno in mapa.items():
        r = ss.get_node_results_system(no_interno)
        reacoes[id_no] = {"Fx": -float(r["Fx"]), "Fy": -float(r["Fy"]), "Tz": -float(r["Tz"])}
        deslocamentos[id_no] = {"ux": -float(r["ux"]), "uy": -float(r["uy"])}
    if sem_carga_efetiva:                            # sem carga não há deslocamento: zera o resíduo da força desprezível
        deslocamentos = {no: {"ux": 0.0, "uy": 0.0} for no in deslocamentos}

    # Esforços por barra, convertidos para a convenção de engenharia
    barras = {}
    for id_barra in range(1, len(pares) + 1):
        barras[id_barra] = _converter_barra(ss.get_element_results(id_barra, verbose=True))

    aplicado = _cargas_aplicadas(est, coords, pares)
    ok, residuos, somas = _equilibrio(reacoes, coords, aplicado)

    # Ruído numérico (ex.: normal numa viga sai ~1e-15): zera o que é pequeno em relação às cargas
    ruido = 1e-9 * max(1.0, *(abs(v) for v in aplicado.values()))
    _limpar_ruido(barras, ruido)
    reacoes = {no: {k: (0.0 if abs(v) < ruido else v) for k, v in r.items()} for no, r in reacoes.items()}

    return Resultado(
        ss=ss,
        coords=coords,
        pares=pares,
        reacoes=reacoes,
        barras=barras,
        deslocamentos=deslocamentos,
        equilibrio={"ok": ok, "residuos": residuos, "aplicado": aplicado, "reacoes_somadas": somas},
        maximos=_maximos(barras, reacoes, deslocamentos),
    )


def _combinar(parciais: dict[str, Resultado], fatores: dict[str, float]) -> Resultado:
    """Superposição linear: soma os resultados de cada caso multiplicados pelo seu fator."""
    casos = list(parciais)
    f = {c: fatores.get(c, 0.0) for c in casos}
    base = parciais[casos[0]]

    reacoes = {
        no: {k: sum(f[c] * parciais[c].reacoes[no][k] for c in casos) for k in ("Fx", "Fy", "Tz")}
        for no in base.reacoes
    }
    deslocamentos = {
        no: {k: sum(f[c] * parciais[c].deslocamentos[no][k] for c in casos) for k in ("ux", "uy")}
        for no in base.deslocamentos
    }

    barras = {}
    for i, base_barra in base.barras.items():
        dados = {"length": base_barra["length"], "alpha": base_barra["alpha"]}
        for chave in ("M", "Q", "N", "u", "w"):
            comb = [sum(f[c] * parciais[c].barras[i][chave][k] for c in casos)
                    for k in range(len(base_barra[chave]))]
            dados[chave] = comb
            dados[f"{chave}min"] = min(comb)
            dados[f"{chave}max"] = max(comb)
        barras[i] = dados

    aplicado = {k: sum(f[c] * parciais[c].equilibrio["aplicado"][k] for c in casos) for k in ("Fx", "Fy", "Tz")}
    ok, residuos, somas = _equilibrio(reacoes, base.coords, aplicado)

    ruido = 1e-9 * max(1.0, *(abs(v) for v in aplicado.values()))
    _limpar_ruido(barras, ruido)
    reacoes = {no: {k: (0.0 if abs(v) < ruido else v) for k, v in r.items()} for no, r in reacoes.items()}

    return Resultado(
        ss=None,
        coords=base.coords,
        pares=base.pares,
        reacoes=reacoes,
        barras=barras,
        deslocamentos=deslocamentos,
        equilibrio={"ok": ok, "residuos": residuos, "aplicado": aplicado, "reacoes_somadas": somas},
        maximos=_maximos(barras, reacoes, deslocamentos),
    )


def casos_de_carga(est: Estrutura) -> list[str]:
    """Casos de carga presentes na estrutura, em ordem alfabética (sem repetição)."""
    return sorted({c.caso for c in est.cargas}) or [CASO_PADRAO]


def calcular(est: Estrutura) -> Resultado:
    """Monta, resolve e confere o equilíbrio. Lança ErroCalculo em caso de falha.

    Com um único caso de carga, resolve direto. Com vários casos, resolve cada um
    separadamente e combina por superposição, usando est.combinacao (fatores por caso).
    Caso sem fator informado vale 1 quando não há combinação, e 0 quando há uma.
    """
    casos = casos_de_carga(est)
    if len(casos) == 1 and est.combinacao is None:
        return _calcular_unico(est)

    fatores = {c: 1.0 for c in casos} if est.combinacao is None else {c: est.combinacao.get(c, 0.0) for c in casos}
    parciais = {
        caso: _calcular_unico(replace(est, cargas=[c for c in est.cargas if c.caso == caso], combinacao=None))
        for caso in casos
    }
    return _combinar(parciais, fatores)
