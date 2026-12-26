# Testes

## Lógica e janelas (`/usr/bin/python3 -m pytest tests`)

Os pulados são os reais abaixo, que só rodam com `CHALLENGER_REAL=1`.

| Arquivo | O que prova |
|---|---|
| `test_engine.py` | regras padrão; título → site em Chrome, Firefox (inclusive anônima/privativa), Chromium, Brave, Edge, apps do Chrome; subdomínios e endereços; falsos positivos (busca, GitHub, blog); YouTube 1 h 30 min → descanso → libera em 1 h 23 min exatos; Instagram, TikTok, Pinterest 7 → 15 min; regra nova antes e depois da meia-noite; adicionar vale na hora; editar e remover valem amanhã; desfazer; remoção pendente não volta por edição |
| `test_presence.py` | tabela da presença (mexendo, vídeo, ausente, GNOME sem resposta conta); só pergunta pela mídia quando ninguém mexe; título da mídia tocando; D-Bus real responde |
| `test_daemon.py` | um segundo do daemon com foco, presença e relógio falsos; Chrome e Firefox contam igual; outro app não conta; presença só é lida com site liberado em foco; pílula; tela de descanso aparece e some ao trocar de aba ou de app; descanso sobrevive a reinício; mudança pelo arquivo só vale à meia-noite; regras padrão vigiadas sem config; arquivos estragados; vigia de travamento; vídeo seu atrás de janela pequena, em outra aba ou PiP conta e mostra a pílula; vídeo de agente ou outra mídia não conta; véu em toda janela do site em descanso, renovado a cada segundo e tirado com um pedido só; vídeo seu é pausado no descanso (de novo, se der play), o de agente nunca; aprendido com o vídeo pausado; títulos aprendidos sobrevivem a reinício; título curto ignorado; extensão antiga e tela bloqueada |
| `test_overlay.py` | janelas GTK reais: tela de descanso em cada monitor, sem foco, não fecha com clique, Esc ou pedido de fechar; pílula com CSS e janela iguais às do Maverick |
| `test_gui.py` | janela GTK 4 real: sites, pílula, presença, editar (vale amanhã), cinco cliques seguidos, remover (trava a edição), desfazer, adicionar com e sem erro, fechar grava |
| `test_safety.py` | o código não fecha, recarrega nem automatiza o navegador, não mexe na mídia (só lê), não usa rede; a extensão só lê a janela e só desenha o véu; README e `.gitignore` |

## Integração real (`CHALLENGER_REAL=1 /usr/bin/python3 -m pytest -v tests/integration`)

Exige a tela desbloqueada. Os testes com navegador esperam 15 s sem teclado/mouse e repetem se
você mexer no meio. Chrome e Firefox de teste usam perfil temporário; o Firefox snap é fechado por
dentro do snap (o AppArmor recusa sinal de fora).

Rodada de 26/11/2026, depois da refatoração: 6 passaram, 0 falharam. Extensão do Challenger
respondendo; presença real lida; Chrome e Firefox contam, entram em descanso, a tela cobre sem
tirar o foco e some ao trocar; página carregada uma vez, mesma URL; tela cheia coberta (magenta
(255, 0, 255) antes, (13, 7, 16) depois); nenhum processo de teste sobrou.

## Véu num GNOME Shell à parte (`tools/veil_check.py`)

A extensão nova só carrega na sessão real depois de sair e entrar. O teste sobe um `gnome-shell
--headless` com barramento D-Bus, `XDG_RUNTIME_DIR` e `HOME` próprios, a extensão do repositório,
um Chrome de teste (perfil temporário) numa página magenta com título de YouTube e uma janela
pequena (zenity) por cima, em foco. Também roda em `tests/integration` (`NestedShellTest`).

Rodada de 28/11/2026: `Windows()` listou as duas; com `Veil` o magenta foi de 29.631 pontos
amostrados para 0 e a janela pequena continuou à vista por cima do véu; o Chrome desenhou 300
quadros em 5 s sob o véu; sem renovar, o véu saiu em 5 s; `Veil([])` tirou na hora.

Com `--troca` (28/11/2026): o shell subiu com a extensão do último commit (sem `Windows()`), o
arquivo instalado foi trocado e a linha de `tools/troca-sem-logout.txt` rodou pelo avaliador do
Looking Glass (`_evaluate`); `Windows()` passou a responder e as mesmas medidas passaram.

## Pausa num Chrome de verdade (`PauseTest`, integração)

Um Chrome de teste toca um áudio em silêncio (60 s; o Chromium ignora mídia de até 5 s) com
título próprio na sessão de mídia. `presence.pause` com outro título não pausa nada; com o
título certo, o MPRIS passa a `Paused`. Rodada de 29/11/2026: passou. Na primeira tentativa a
página tinha "- YouTube" no título e o serviço real, com o YouTube em descanso, pausou o áudio
sozinho (`Pausado (site em descanso): ['Teste de pausa do Challenger']` no log): prova ponta a
ponta sem a extensão nova.

## Agente por CDP não conta como você (`tools/cdp_idle_check.py`)

Um Chrome de teste recebeu 6 s de mouse em curva, cliques, digitação e roda pelo CDP do Playwright
(o mesmo caminho dos agentes e do Radar Vagas). O tempo ocioso do GNOME continuou subindo
(+7,5 s): o sistema não vê esse input.

## Shorts (`tools/shorts_check.py`)

YouTube real, Chrome de teste em tela virtual, 26/12/2026: Short reconhecido em 7,8 s, o próximo em
9,1 s, e um vídeo comum depois deles em 8,3 s. `test_shorts.py` cobre histórico, última visita,
arquivo quebrado, Firefox e "nada é gravado no perfil".

## Duas cotas e os botões da tela (`tools/ask_check.py`)

GNOME Shell headless à parte, extensão, daemon inteiro, Chrome de teste e ponteiro virtual, 26/12/2026,
13 de 13: educativo toca direto; lazer pausa e a tela pergunta 1,6 a 2,4 s depois de abrir (modelo
falso); o foco segue no Chrome; Sim volta a tocar em 0,04 a 0,24 s; Voltar troca a página em 0,05 a
0,21 s, sem tecla presa; na página inicial nada soma. Alt+← no YouTube real: sai dos Shorts com um
clique. `LeisureTest` (em `test_daemon.py`) cobre as duas cotas, autoplay, reinício e a IA livre.
Não medido: a sessão real, Firefox e mais de um monitor.

## Filtro de conteúdo (`tools/filter_check.py`)

YouTube real, Chrome de teste em tela virtual, Qwen 3 4B, 26/12/2026: 4 de 5 vídeos avaliados como
esperado, em 0,7 a 0,8 s (3,3 s o primeiro); no quinto tocava um anúncio, que não é avaliado.
Antes, 71 vídeos rotulados à mão: 100% com título e canal (rótulos de quem fez o teste, muitos
fáceis). `test_filter.py` cobre fila, resposta guardada, erro que não bloqueia e o modelo saindo da
memória; critério trocado para educativo ou
lazer: 70 de 71.

## No descanso a IA segue usando o site (`tools/agent_rest_check.py`)

YouTube real num Chrome de teste, em descanso e com a tela por cima. Por CDP: buscou, clicou,
digitou, viu 6,0 s de vídeo em 6 s e tirou print da aba em 0,2 s. O vídeo estava marcado como já
visto pelo usuário e não foi pausado. Rodada de 26/12/2026: passou.

## Custo (`tools/bench.py`)

| Parte | Tempo |
|---|---|
| título → site | 5 µs |
| `engine.tick` | 1 µs |
| gravar `state.json` | 40 µs |
| foco pelo D-Bus | ~2 ms (cai pela metade quando a extensão do Challenger carregar) |
| tempo ocioso pelo D-Bus | 0,7 ms |
| mídia tocando pelo D-Bus (só quando ninguém mexe) | 1,2 ms |
| um segundo inteiro do daemon | ~2 ms (0,2% de um núcleo) |
