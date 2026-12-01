"""
Validação da estrutura antes do cálculo.

validar(est) devolve uma lista de Problema. Cada item tem um nível:
  - "erro":  bloqueia o cálculo;
  - "aviso": deixa calcular, mas aparece no painel para o usuário conferir.

Os códigos entre parênteses (G1, A2, C3...) correspondem ao catálogo de falhas do plano.
"""

from __future__ import annotations

import math

from modelo import (
    DIRECOES,
    RESTRICOES,
    TIPOS_APOIO,
    TIPOS_CARGA,
    TOL_RELATIVA,
    Estrutura,
    Problema,
    _finito,
    agrupar_nos,
    escala,
)


def _distancia_ao_segmento(p, a, b):
    """Distância do ponto p ao segmento ab e a posição t (0 no início, 1 no fim) da projeção."""
    dx, dy = b[0] - a[0], b[1] - a[1]                 # vetor do segmento
    comprimento2 = dx * dx + dy * dy                  # comprimento ao quadrado (evita raiz)
    if comprimento2 == 0:
        return math.dist(p, a), 0.0
    t = ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / comprimento2   # posição da projeção no segmento
    t_limitado = min(1.0, max(0.0, t))                # mantém a projeção dentro do segmento
    proj = (a[0] + t_limitado * dx, a[1] + t_limitado * dy)
    return math.dist(p, proj), t


def _orientacao(p, q, r):
    """Sinal da área do triângulo pqr: >0 anti-horário, <0 horário, 0 colinear."""
    return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])


def _cruzam(a, b, c, d):
    """True se os segmentos ab e cd se cruzam em um ponto interior aos dois."""
    o1, o2 = _orientacao(a, b, c), _orientacao(a, b, d)
    o3, o4 = _orientacao(c, d, a), _orientacao(c, d, b)
    return o1 * o2 < 0 and o3 * o4 < 0               # sinais opostos nos dois lados


def _impede_direcao(apoios, direcao: str) -> bool:
    """True se algum apoio impede deslocamento na direção 'horizontal' (x) ou 'vertical' (y).

    Articulado e fixo impedem as duas direções; rolete e mola impedem só a direção escolhida.
    """
    for apoio in apoios.values():
        if apoio.tipo in ("articulado", "fixo"):
            return True
        if apoio.tipo in ("rolete", "mola") and apoio.direcao == direcao:
            return True
    return False


def validar(est: Estrutura) -> list[Problema]:
    """Confere a estrutura inteira e devolve os problemas encontrados."""
    problemas: list[Problema] = []

    # ----- Valores numéricos (G7) -----
    if not est.barras:
        return [Problema("erro", "Informe pelo menos uma barra.")]
    for i, barra in enumerate(est.barras, start=1):
        for nome, ponto in (("inicial", barra.inicio), ("final", barra.fim)):
            if not _finito(ponto):
                problemas.append(Problema("erro", f"Barra {i}: a coordenada do ponto {nome} não é um número válido.", ("barra", i)))
    if any(p.nivel == "erro" for p in problemas):
        return problemas                              # sem coordenadas válidas não dá para checar a geometria

    # ----- Geometria -----
    coords, pares, unidos = agrupar_nos(est.barras)
    tol = TOL_RELATIVA * escala(est.barras)

    for i, (a, b) in enumerate(pares, start=1):
        if a == b:                                   # G1: início e fim no mesmo nó
            problemas.append(Problema("erro", f"Barra {i}: início e fim coincidentes (ou a menos de {tol:.2g} um do outro).", ("barra", i)))

    vistos: dict[tuple[int, int], int] = {}
    for i, (a, b) in enumerate(pares, start=1):
        if a == b:
            continue
        chave = tuple(sorted((a, b)))                # ordem não importa: (1,2) e (2,1) são a mesma barra
        if chave in vistos:                          # G2: barra repetida
            problemas.append(Problema("erro", f"Barra {i} repete a barra {vistos[chave]} (mesmos nós).", ("barra", i)))
        else:
            vistos[chave] = i

    for ponto, id_no in unidos:                      # G3: pontos aproximados e unidos
        problemas.append(Problema("aviso", f"Ponto ({ponto[0]:g}, {ponto[1]:g}) foi unido ao nó {id_no} por estar muito próximo dele.", ("no", id_no)))

    # G4: estrutura desconectada (união-busca para achar grupos de nós ligados)
    pai = {no: no for no in coords}
    def raiz(no):
        while pai[no] != no:
            pai[no] = pai[pai[no]]                   # compressão de caminho
            no = pai[no]
        return no
    for a, b in pares:
        pai[raiz(a)] = raiz(b)
    grupos = {raiz(no) for no in coords}
    if len(grupos) > 1:
        problemas.append(Problema("erro", f"A estrutura tem {len(grupos)} partes desconectadas. Todas as barras devem estar ligadas."))

    # G5: barras que se cruzam sem nó em comum
    for i in range(len(pares)):
        for j in range(i + 1, len(pares)):
            if set(pares[i]) & set(pares[j]):
                continue
            if _cruzam(coords[pares[i][0]], coords[pares[i][1]], coords[pares[j][0]], coords[pares[j][1]]):
                problemas.append(Problema("aviso", f"As barras {i + 1} e {j + 1} se cruzam sem nó em comum. Verifique se falta um nó no cruzamento.", ("barra", i + 1)))

    # G6: nó que cai no meio de uma barra sem dividi-la
    for id_no, ponto in coords.items():
        for i, (a, b) in enumerate(pares, start=1):
            if id_no in (a, b):
                continue
            distancia, t = _distancia_ao_segmento(ponto, coords[a], coords[b])
            if distancia <= tol and 1e-9 < t < 1 - 1e-9:
                problemas.append(Problema("aviso", f"O nó {id_no} está sobre a barra {i}, mas a barra não foi dividida nele.", ("no", id_no)))

    # G8: escalas muito diferentes
    comprimentos = [math.dist(coords[a], coords[b]) for a, b in pares if a != b]
    if comprimentos and max(comprimentos) / min(comprimentos) > 1e4:
        problemas.append(Problema("aviso", "As barras têm comprimentos muito diferentes (razão maior que 10 000). O resultado pode ficar numericamente instável."))

    # ----- Propriedades (M1) -----
    p = est.propriedades
    for nome, valor in (("E", p.E), ("A", p.A), ("I", p.I)):
        if not (math.isfinite(valor) and valor > 0):
            problemas.append(Problema("erro", f"A propriedade {nome} deve ser um número positivo."))
    for i, barra in enumerate(est.barras, start=1):          # propriedades próprias de cada barra
        for nome, valor in (("EA", barra.EA), ("EI", barra.EI)):
            if valor is not None and not (math.isfinite(valor) and valor > 0):
                problemas.append(Problema("erro", f"Barra {i}: {nome} própria deve ser um número positivo.", ("barra", i)))

    # ----- Apoios (A1, A2, A5, A6) -----
    restricoes = 0
    for id_no, apoio in est.apoios.items():
        if id_no not in coords:
            problemas.append(Problema("erro", f"Apoio informado para o nó {id_no}, que não existe.", ("no", id_no)))
            continue
        if apoio.tipo not in TIPOS_APOIO:
            problemas.append(Problema("erro", f"Tipo de apoio desconhecido no nó {id_no}: {apoio.tipo!r}.", ("no", id_no)))
            continue
        if apoio.tipo in ("rolete", "mola") and apoio.direcao not in DIRECOES:
            problemas.append(Problema("erro", f"Direção inválida no nó {id_no}: use 'vertical' ou 'horizontal'.", ("no", id_no)))
        if apoio.tipo == "mola":
            if apoio.rigidez is None or not math.isfinite(apoio.rigidez) or apoio.rigidez <= 0:
                problemas.append(Problema("erro", f"A mola do nó {id_no} precisa de uma rigidez k positiva.", ("no", id_no)))
        restricoes += RESTRICOES.get(apoio.tipo, 0)

    if restricoes == 0:
        problemas.append(Problema("erro", "Nenhum apoio foi definido. A estrutura precisa de apoios."))
    elif restricoes < 3:                              # A2: menos de 3 restrições não estabilizam um corpo no plano
        problemas.append(Problema("erro", f"Os apoios impedem apenas {restricoes} movimento(s). "
                                          "No plano, são necessárias pelo menos 3 restrições."))
    elif not _impede_direcao(est.apoios, "horizontal"):   # A7: sem nenhum apoio horizontal, a estrutura escorrega
        problemas.append(Problema("erro", "Nenhum apoio impede deslocamento horizontal (x): a estrutura pode "
                                          "deslizar. Use um articulado, fixo, ou um rolete/mola horizontal."))
    elif not _impede_direcao(est.apoios, "vertical"):     # A8: sem nenhum apoio vertical, a estrutura cai
        problemas.append(Problema("erro", "Nenhum apoio impede deslocamento vertical (y): a estrutura pode "
                                          "cair. Use um articulado, fixo, ou um rolete/mola vertical."))

    # ----- Cargas (C1, C2, C3) -----
    if not est.cargas:
        problemas.append(Problema("aviso", "Nenhuma carga foi definida. Todos os resultados serão zero."))
    for i, carga in enumerate(est.cargas, start=1):
        if carga.tipo not in TIPOS_CARGA:
            problemas.append(Problema("erro", f"Carga {i}: tipo desconhecido {carga.tipo!r}."))
            continue
        if not math.isfinite(carga.valor):
            problemas.append(Problema("erro", f"Carga {i}: o valor não é um número válido."))
        elif carga.valor == 0:
            problemas.append(Problema("aviso", f"Carga {i} tem valor zero e não afeta o resultado."))
        if carga.tipo in ("concentrada", "momento"):
            if carga.no not in coords:
                problemas.append(Problema("erro", f"Carga {i} aplicada ao nó {carga.no}, que não existe.", ("no", carga.no or 0)))
        elif carga.tipo == "distribuida":
            if carga.barra is None or not (1 <= carga.barra <= len(est.barras)):
                problemas.append(Problema("erro", f"Carga {i} aplicada a uma barra inexistente.", ("barra", carga.barra or 0)))
            if carga.referencia not in ("vertical", "barra"):
                problemas.append(Problema("erro", f"Carga {i}: referência inválida (use 'vertical' ou 'barra')."))
        if carga.tipo == "concentrada" and not math.isfinite(carga.angulo):
            problemas.append(Problema("erro", f"Carga {i}: o ângulo não é um número válido."))

    return problemas
