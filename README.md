# Calculadora estrutural

Calculadora de **pórticos e vigas planas**: você desenha a estrutura na tela (barras, apoios e
cargas) e ela calcula pelo método dos elementos finitos, com o motor
[anastruct](https://pypi.org/project/anastruct/), mostrando reações, esforços (momento fletor,
cortante e normal) e a deformada.

O que ela oferece:

- **Editor gráfico** (modo padrão): ferramentas com ícone para desenhar barras, apoios (articulado,
  fixo, rolete e mola) e cargas (força, momento e distribuída), com desfazer, zoom e ajuste de tela.
- **Validação antes do cálculo**: confere geometria, apoios e cargas e destaca em amarelo os nós
  que ainda precisam de apoio.
- **Resultados na mesma janela**: estrutura, reações, momento fletor, cortante, normal e
  deformada, com resumo e verificação de equilíbrio. Os esforços seguem a convenção de sinais da
  engenharia (veja mais abaixo).
- **Projetos em arquivo** (.json) para salvar e abrir; **relatório em PDF** e **imagens PNG**
  das visões, no modo terminal.
- **Modo terminal** alternativo (`--terminal`), que também permite rótulas, propriedades próprias
  por barra (EA e EI) e combinação de casos de carga.

Testada com Python 3.12 no Windows. Precisa do Tkinter, que normalmente já vem com o Python.

## Autores

- Bruno José Rosseto
- Pedro Henrique Pereira Pelaquini dos Santos
- Victor Garcia Ferreira Orestes

## Instalação

```
pip install -r requirements.txt
```

## Como rodar

```
python calculadora.py
```

Abre o **editor gráfico**: uma tela onde você desenha a estrutura. Os pontos se encaixam num passo
fixo de 0,5 (as linhas claras do fundo mostram onde).

| Ferramenta | Como usar |
|---|---|
| Mover | arraste um nó; as barras, o apoio e as cargas dele acompanham |
| Barra | arraste de um ponto a outro; nós próximos são reaproveitados |
| Apoio | clique num nó: abre uma janelinha para escolher o tipo, a direção (rolete/mola) e a rigidez (mola); "livre" remove |
| Carga | clique num nó (força ou momento) ou numa barra (distribuída): abre uma janelinha para digitar intensidade e ângulo |
| Apagar | clique **numa carga** (no corpo da seta, no arco do momento ou nas setas da carga distribuída) para apagar só ela; num nó, para tirar o apoio e as cargas dele; no meio de uma barra, para apagá-la |

**Zoom e ajuste de tela** (no desenho e na tela de resultados):

| Ação | Como |
|---|---|
| Aproximar / afastar | botões **Zoom +** e **Zoom −** do painel (um passo = 25 %), ou a **roda do mouse**, que mantém fixo o ponto sob o cursor; também as teclas `+` e `-` |
| Mover a tela | arrastar com o **botão direito** (ou do meio) do mouse |
| Ajuste de tela | botão **Ajustar** ou a tecla `0`: volta a mostrar o desenho inteiro |

No desenho, enquanto a vista estiver ajustada ela acompanha o que você desenha; depois de um zoom
ou de mover a tela, ela fica onde você a deixou (o botão Ajustar volta ao modo automático). A barra
de status mostra o nível de zoom (100 % = desenho ajustado à tela). O zoom vai de 1/40 a 40 vezes o
ajuste, e os símbolos (apoios, setas, nós) mantêm o tamanho na tela. O alcance do clique em nós e
barras é fixo em 18 pixels, qualquer que seja o zoom. As teclas são ignoradas quando o foco está num
campo de texto.

**Nós sem apoio.** Enquanto a estrutura não tiver apoios suficientes, os nós que faltam apoiar ficam
**em amarelo**, com o texto "falta apoio" e um aviso no título; o destaque some assim que a estrutura
fica estável e volta com o Ctrl+Z. Os nós destacados são os que se movem no mecanismo que impede o
cálculo (o mesmo critério do anastruct: autovalor da rigidez reduzida ≤ 1e-9); entre eles, os que
ainda não têm apoio. Se todos já tiverem apoio e a estrutura ainda for instável (por exemplo, dois
roletes verticais, que deixam a viga deslizar), aparecem os nós que se movem. O botão **Calcular**
também cita esses nós na mensagem.

**Ctrl+Z** desfaz a última ação. As janelinhas abrem já com os últimos valores usados; Enter
confirma e Esc cancela. O painel tem as ferramentas (com ícone), a lista de **Unidades**
(kN e m, N e m, kN e cm, N e cm, N e mm, kgf e m, kgf e cm, tf e m, kip e ft, lbf e in; são só
rótulos, o programa não converte valores), o arquivo do projeto e as ações. **Calcular** abre os
resultados **na mesma janela**, no lugar do desenho; o botão **Voltar ao cálculo** (ou a tecla Esc)
traz o editor de volta, com a estrutura como estava. Se faltar algo para calcular (por exemplo,
apoios), uma caixa lista os problemas. O editor não pede caso de carga: todas as cargas entram no
caso único; casos e combinações ficam no modo terminal e no .json.
**Salvar** e **Abrir** usam o arquivo .json indicado no campo; também é possível passar o arquivo
direto: `python calculadora.py projeto.json`.

O engaste (apoio fixo) é desenhado como uma parede hachurada alinhada à barra: ao lado do nó em
vigas em balanço, embaixo em colunas.

Limitações do editor: rótulas, EA/EI próprios das barras e a numeração dos nós não são editados na
tela; para isso use o modo terminal ou edite o .json.

Para o modo alternativo, só com perguntas no terminal: `python calculadora.py --terminal`.

O programa pergunta (modo terminal):

1. Se você quer abrir um projeto salvo (.json) ou começar um novo.
2. As unidades (padrão kN e m).
3. As barras: coordenadas, propriedades próprias (EA, EI) e rótulas nas extremidades, se quiser.
4. Os apoios de cada nó: livre, articulado, fixo, rolete ou mola.
5. As cargas: concentrada, momento ou distribuída, cada uma em um caso de carga.
6. Se há mais de um caso, o fator de cada um na combinação (ex.: 1,4 para peso próprio).

Erros de validação podem ser corrigidos item a item (barra, apoio ou carga), sem recomeçar.
Ao final você pode salvar o projeto (.json), gerar o relatório em PDF, exportar as imagens (PNG)
e ver os gráficos na janela.

## Convenção de sinais

| Grandeza | Positivo quando... |
|---|---|
| Reações e deslocamentos | sentido físico: +x para a direita, +y para cima |
| M (momento fletor) | traciona a face de baixo da barra (flexão "de vão"); o diagrama fica do lado da tração |
| Q (cortante) | a reação do apoio esquerdo da barra aponta para cima |
| N (normal) | traciona a barra |

Ângulo das cargas concentradas: 0 = +x, 90 = +y, 270 = para baixo.
Carga distribuída "vertical": q negativo é para baixo. "barra": perpendicular à barra.

O anastruct usa sinais opostos para M, Q, reações e deslocamentos. A conversão é feita em
`modelo.py`, e os resultados já saem na convenção acima.

## Arquivos

| Arquivo | Conteúdo |
|---|---|
| `calculadora.py` | programa principal: abre o editor (padrão) ou, com `--terminal`, as perguntas |
| `editor.py` | editor gráfico: tela, ferramentas, painel e eventos do mouse |
| `editor_estado.py` | operações de edição (criar, mover, apagar barras e cargas, desfazer), sem janela |
| `estabilidade.py` | descobre os nós sem apoio (os que o editor destaca em amarelo) |
| `vista.py` | matemática do zoom, do deslocamento e do ajuste de tela (sem janela) |
| `dialogos.py` | janelinhas (tkinter) para carga e apoio |
| `modelo.py` | dados da estrutura, montagem do anastruct, cálculo, combinações e conversão de sinais |
| `validacao.py` | verificações de geometria, apoios, cargas e propriedades (erros e avisos) |
| `visual.py` | gráficos, janela com menu, imagens PNG e relatório PDF |
| `exemplos.py` | cinco modelos prontos com resultados teóricos nos comentários |
| `tests/` | testes automáticos (`pytest -q`) |

## Testes

```
pytest -q
```

Os testes conferem os resultados com soluções analíticas (viga biapoiada, balanço, viga engastada
com carga uniforme, rótula e superposição de casos de carga), a convenção de sinais, a validação
e a exportação.

## Limitações conhecidas

- Carga trapezoidal e carga de temperatura não são suportadas (o anastruct não tem essas cargas).
- Biblioteca de perfis de aço não incluída: as propriedades são digitadas (EA, EI) ou globais.
- Unidades são só rótulos: o programa não converte valores.
