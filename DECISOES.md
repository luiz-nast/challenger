# Decisões

Cada decisão tomada sem perguntar, com o motivo. A mais simples e mais segura vence.

## Ambiente (medido em 21/11/2026)

Ubuntu 26.04.1, GNOME Shell 50.1 em **Wayland**, Python do sistema 3.14 (`/usr/bin/python3`,
com PyGObject, GTK 3, GTK 4 + libadwaita 1.9), Google Chrome nativo em Wayland, Firefox snap.
O `python3` do PATH é o do Homebrew (3.15, sem PyGObject): tudo usa `/usr/bin/python3`.

## D1. Linguagem e bibliotecas: Python + GTK, igual ao Maverick

Python do sistema, PyGObject, GTK 3 para pílula e tela de bloqueio, GTK 4 + libadwaita para a
janela. É o que o Maverick usa e está instalado. Testes com `unittest` (roda também com pytest).

## D2. Janela em foco: extensão mínima do GNOME Shell

No Wayland nenhum programa comum sabe qual janela está em foco; só o GNOME Shell. O Chrome dos
agentes roda nativo em Wayland, então nem o XWayland sabe dele. Opções avaliadas:

| Opção | Por que não / por que sim |
|---|---|
| Sessão X11 | Exige sair da sessão e mudar o login; derrubaria os agentes. Não. |
| `org.gnome.Shell.Introspect` / `Eval` | Bloqueados no GNOME 50 para apps comuns. Não. |
| Acessibilidade (AT-SPI) | Precisa ligar `toolkit-accessibility` e **reabrir o Chrome** dos agentes; o Chrome nem dá a URL. Não. |
| Extensão mínima do GNOME Shell | 30 linhas, só lê a janela em foco e responde no D-Bus. **Sim.** |

O Challenger traz a extensão `challenger@luiz-nast.github.io` (`Get() -> (wm_class, título, pid)`).
O GNOME no Wayland só carrega extensão nova depois de sair e entrar na sessão. Até lá o Challenger
usa a extensão do Maverick, que já está instalada e tem a mesma resposta. Sem nenhuma das duas,
nada é contado e a janela avisa.

## D3. Site pelo título da janela, não pela URL

Sem acessibilidade não há URL. O título da janela do navegador traz o título da aba
(`Vídeo - YouTube - Google Chrome`). Regra (aprendida no Maverick): tira o sufixo do navegador
(inclusive `— navegação privativa` e nome de perfil), o aviso de som e o contador `(3) `; o site
conta se o nome dele é o título inteiro, o último trecho depois de ` - ` (igual ao nome), o último
trecho depois de ` • `, ` | `, ` · ` ou ` / ` (igual, começando ou terminando com o nome),
`no/on Instagram:` (só antes do primeiro `:`), ou o slogan do TikTok (`TikTok - Make Your Day`). Site adicionado pela janela usa o "Nome na aba" (ou o nome tirado do
domínio: `web.whatsapp.com` → Whatsapp). Endereço no título (o navegador mostra a URL
como título enquanto carrega: `m.youtube.com/watch?...`, `youtu.be/...`) casa pelos domínios da
regra, com subdomínios.

## D4. Câmera: OpenCV com YuNet, num venv sem sudo (substituída pelo D13)

- OpenCV 5 tirou o Haar cascade do pacote principal; o detector leve que vem no OpenCV é o
  `FaceDetectorYN` (YuNet). O modelo tem 227 KB, licença MIT (opencv_zoo), e vai no repositório.
- OpenCV vem do pip (`opencv-python-headless`) num venv com `--system-site-packages`, criado pelo
  `install.sh` em `~/.local/share/challenger/venv`. Assim nada pede sudo. Quem preferir pode usar
  `sudo apt install python3-opencv` (também tem `FaceDetectorYN`).
- A câmera só abre quando um site da lista, liberado, está em foco, e fecha 10 s depois.
- Ordem: erro/sem câmera → "erro" (conta); rosto → "você" (conta); imagem escura ou uniforme →
  "tapada" (conta); senão → "sala vazia" (não conta).
- Limiares padrão (configuráveis em `~/.config/challenger/config.json`, chave `camera`): brilho
  médio < 35 ou desvio-padrão < 10 = tapada. Medido aqui: quarto escuro dá média ~6, desvio ~4.
- Suavização: o estado só muda depois de 3 leituras seguidas iguais (1 por segundo). Antes da
  primeira decisão o estado é "desconhecido", que **conta** (falha fechada). Reaberta em até
  5 min, a câmera começa da última decisão (um agente voltando ao site não reconta a sala vazia).
- Erro com a câmera já aberta, quadro vazio ou config da câmera com tipo errado: "erro" (conta).
- Nenhum quadro vai para disco: a imagem vive só na memória da função que a analisa.

## D5. Mudança de regra: adicionar vale na hora, o resto vale amanhã

- Adicionar um site novo só endurece: vale na hora.
- Qualquer outra mudança (afrouxar, endurecer ou remover) vale a partir da próxima meia-noite.
  Uma regra só é mais fácil de decorar do que "endurecer vale na hora, afrouxar não".
- A config guarda `rules` (as de hoje) e `next = {from: "AAAA-MM-DD", rules}`. As regras que valem
  são calculadas pela data: ninguém precisa gravar nada à meia-noite, e funciona com o computador
  desligado na virada.
- O estado de um site removido fica guardado: se ele voltar, um descanso em curso continua.

## D6. Contagem e descanso

- 1 tick por segundo; cada tick com as duas condições soma 1 s.
- Ao atingir a sessão, `rest_until = agora + descanso` (hora absoluta). Descanso pelo relógio,
  sobrevive a reinício do app e do computador. Ao acabar, sessão nova com contador zerado.
- Dia novo e uso que volta aos poucos: D19.
- Tela bloqueada: nada conta (a extensão do GNOME para enquanto a tela está bloqueada).

## D7. Bloqueio: janela por cima, nunca toca no navegador

- Janela GTK 3 via XWayland do tipo **override-redirect** (POPUP), uma por monitor, do tamanho do
  monitor inteiro. O mutter põe esse tipo acima de todas as janelas, inclusive navegador em tela
  cheia (um DOCK, como a pílula, é rebaixado quando o monitor está em tela cheia). Medido no print
  real: cobre também a barra do GNOME (o topo fica escuro). O teclado segue com o navegador e o
  GNOME, então Ctrl+Tab, Alt+Tab e a tecla Super funcionam.
- Não pega o foco do teclado: a aba continua em foco, então Ctrl+Tab e Alt+Tab funcionam e a
  tela some no segundo seguinte.
- Clique e Esc não fecham (a janela não recebe foco e recusa o pedido de fechar).
- Opacidade 0,96, como no Maverick, e não 1: coberto por janela opaca, o GNOME para de desenhar o
  Chrome, e um agente que tira print da aba poderia ficar esperando.
- Linha de trabalho travada por mais de 5 s: a tela sai (falha aberta só nesse caso) para não
  prender o desktop.
- A dica da tela não sugere Ctrl+W nem Alt+F4: fecharia a aba ou a janela de um agente.
- O Challenger não chama nada no navegador: não fecha aba, não recarrega, não muda URL, não pausa
  mídia de agente (o Maverick pausava tudo; D14: só o vídeo seu de site em descanso). Um teste garante que o
  código não tem essas chamadas.

## D8. Pílula: a do Maverick, sem mudar nada

Mesmo CSS, mesma janela (DOCK, sem foco, sempre no topo, todas as áreas de trabalho), mesmo canto
(superior direito, margem 12), mesmo texto (`Instagram 03:12 / 07:00`), mesmas cores e os mesmos
2 s depois de sair de foco. Cinza ("parado") quando o site está em foco mas ninguém está mexendo nem tocando vídeo.
Na tela de descanso a pílula aparece dentro dela, vermelha: `⛔ YouTube 13:00 / 13:00`.
Comparação: as janelas reais das duas pílulas, cada app no seu processo, saem idênticas byte a
byte (`docs/prints/pilula-janelas-reais.png`). O token-meter também usa o canto superior direito
(margem 20); como o Maverick, as duas podem se encostar.

## D9. Janela: tema Dose do Hallmark, UX pelo design-better

Paleta, tipografia e superfícies do tema Dose (papel quente, tinta verde-escura, um verde só para
sinal, horários em mono), traduzidas para CSS do GTK com variáveis. Escuro: chão "night" do Dose.
Fonte do sistema (Ubuntu Sans) no lugar das do tema, que não estão instaladas. Cada site tem uma
faixa de cor própria (os compartimentos de uma caixa de remédios), e descanso é cinza, nunca
vermelho. Uma ação principal (Adicionar site), erro que diz o que fazer, desfazer para mudança
pendente.

## D10. Sem core dump, e vigias contra travamento

- O apport está ligado nesta máquina (`core_pattern` manda para ele). O serviço tem `LimitCORE=0`
  para não mandar core dump do daemon para `/var/crash`.
- Linha de trabalho travada > 5 s: a tela de descanso sai. Linha de desenho travada > 10 s com a tela
  por cima: o daemon sai sozinho e o systemd o religa (`Restart=always`).
- Ciclo que passa de 1,5 s vai para o log: um ciclo lento soma só 1 s.

## D11. Brechas aceitas (compromisso consigo mesmo, não tranca contra o dono)

Parar o serviço, desligar as extensões, editar `config.json` ou `state.json` à mão, mudar o
relógio (pede senha de administrador), "Nomear janela" do Chrome e um agente que põe o site em
foco com você na frente. (Vídeo atrás de outra janela e Picture-in-Picture saíram daqui: D14.)

## D12. Repositório

- `PROMPT.md` fica fora do Git (`.gitignore`): é a conversa comigo, não o produto.
- Prints em `docs/prints/` são gerados com dados de exemplo, nunca da tela real.

## D13. Sem câmera: teclado/mouse ou vídeo tocando (25/11/2026)

Substitui o D4. Na prática o rosto falhou: deitado com o notebook no peito, ou no escuro, a câmera
não via o rosto e o tempo não contava. A pergunta certa não é "tem rosto?", é "é agente?". O
agente mexe no Chrome por dentro (pela extensão): não gera teclado nem mouse no sistema e quase
nunca dá play em vídeo.

- Conta se houve teclado ou mouse nos últimos **30 s** (`org.gnome.Mutter.IdleMonitor`) **ou** se
  algum navegador está tocando mídia (MPRIS, só leitura). Senão é agente: não conta.
- 30 s e não 90 s (o Maverick usava 90): pedido do usuário; menos tempo de agente contado. Muda em
  `config.json`, chave `idle_seconds`.
- GNOME sem resposta: conta (falha fechada).
- Saem OpenCV, o modelo YuNet, o venv e o pip: o instalador usa só o Python do sistema.
- Furos: vídeo mudo sem mexer (pode não aparecer no MPRIS); agente dando play em vídeo com som.
- Medido: mouse, cliques, digitação e roda mandados por CDP (como os agentes e o Radar Vagas fazem)
  não zeram o tempo ocioso do GNOME (`tools/cdp_idle_check.py`).
- Furo conhecido: mídia tocando em outra aba ou janela faz contar o site em foco. Erra para o lado
  estrito e fica assim.

## D14. Fora de foco: vídeo seu conta, janela em descanso ganha véu (28/11/2026)

Brecha relatada: janela pequena em foco por cima e o vídeo do YouTube tocando na janela de trás,
à vista. Só a janela em foco contava e só ela era coberta. Três agentes pesquisaram (APIs do
GNOME Shell 50, MPRIS e áudio, red team) antes de decidir.

- A extensão lista as janelas (`Windows() -> a(tss)`: id, wm_class, título) e desenha o véu
  (`Veil(a(ts))`: id da janela, texto). Continua sem mexer em janela nenhuma.
- **Conta:** vídeo seu tocando, em foco ou não. O MPRIS do navegador diz o título do vídeo
  (Chrome: um player por processo, sem URL; aba mutada não aparece). Janela sua = esteve em foco
  no site com teclado/mouse. O título visto numa janela sua fica guardado (em memória): vale
  depois em outra aba, minimizado ou em Picture-in-Picture. Título com menos de 4 letras não
  casa. Vídeo de agente numa janela que você não usou não conta.
- Sem geometria nem "quanto está à vista": a contagem vem da mídia, e o véu cobre a janela inteira.
- **Véu:** ator filho do ator da janela no GNOME Shell (como faz o Blur my Shell), opacidade
  0,96, do tamanho do quadro (sem a sombra). Respeita o empilhamento (a janela da frente continua
  na frente e usável), acompanha mover e redimensionar, aparece na visão geral e no Alt+Tab.
  Não é "cullable" no Mutter: a janela continua recebendo quadros (medido: 300 quadros em 5 s
  sob o véu). O daemon renova a cada segundo; sem renovar por 5 s, ele sai (daemon parado não
  prende a tela).
- Véu em toda janela do site em descanso, sua ou de agente: cobrir não atrapalha o agente.
- Vídeo seu tocando com o site em descanso: é pausado pelo MPRIS (`Pause`, nunca `Play`), onde
  estiver. O título é conferido no instante da pausa: se o player passou a tocar mídia de agente,
  nada é pausado. A primeira versão cobria a tela inteira até você pausar: com o vídeo numa aba
  de fundo, a tela ficava presa por cima de tudo (relatado como "travado") e foi trocada.
- Os títulos aprendidos ficam no `state.json` (`heard`): o daemon reiniciado ainda reconhece o
  vídeo seu.
- **Áudio não é cortado:** o WirePlumber grava mudo e volume por `application.name`
  (`~/.local/state/wireplumber/stream-properties`). Um mudo do Chrome esquecido (daemon morto)
  deixaria todo stream novo do Chrome mudo, e o Chrome tem um stream só, sem dizer a aba.
- Descartado: janela X override-redirect no retângulo da janela. Cobriria a janela pequena da
  frente, atrasaria 1 s ao arrastar e desalinharia com escala fracionária (`xwayland-native-scaling`).
- A extensão nova só carrega depois de sair e entrar na sessão (GNOME no Wayland não recarrega
  extensão). Testada num GNOME Shell headless à parte (`tools/veil_check.py`). Até o novo login,
  o daemon só vê a janela em foco, que basta para aprender o título do vídeo: o vídeo seu atrás
  conta e, no descanso, é pausado; sem véu. O vídeo seguinte do autoplay
  só é aprendido com a extensão nova (a janela continua sua mesmo fora de foco).
- Sem logout: o GNOME guarda o módulo pela URL, mas o Looking Glass (Alt+F2, `lg`) roda JS no
  Shell. A linha de `tools/troca-sem-logout.txt` importa uma cópia do `extension.js` instalado
  com nome novo e troca a instância da extensão (`_callExtensionDisable`/`_callExtensionEnable`).
  Quem cola é você: o `Eval` por D-Bus fica bloqueado (não ligamos o modo inseguro).
- O título do vídeo é aprendido também com ele pausado: pausar, sair da janela e dar play pelo
  controle de mídia do GNOME não escapa.
- ~~Em descanso, vídeo que já tocava na janela posta em foco é aprendido e pausado.~~ Trocado pelo D15.
- Não medido: se o clique no véu dá foco à janela (pelo código do Mutter, sim; o clique virtual
  não funciona no shell headless). Se der, a tela inteira aparece no segundo seguinte.
- Furos que ficam: vídeo mudo fora de foco, embed em outro site, outro app (FreeTube, mpv) e
  agente tocando vídeo numa janela sua.

## D15. O descanso é só seu: a IA continua usando o site (26/12/2026)

Pedido do usuário: a cota batida bloqueia ele, nunca a IA. A tela e o véu já não atrapalhavam o
agente, mas a pausa sim: vídeo com título que você já tinha visto, ou tocado na janela em foco,
era pausado mesmo quando quem deu play foi a IA.

- No descanso só é pausado o vídeo que já contava como seu quando ele começou, ou que começou a
  tocar até 5 s depois de teclado/mouse. O que começa sem você por perto é da IA e segue até acabar.
- Pôr em foco uma janela onde a IA toca cobre a tela para você e não para o vídeo dela.
- Medido (`tools/agent_rest_check.py`): YouTube real, em descanso e coberto; por CDP o agente buscou,
  digitou, clicou, viu 6,0 s de vídeo em 6 s e tirou print da aba em 0,2 s. Nada foi pausado.
- Vídeo novo que começa enquanto você digita em outro programa (YouTube fora de foco há mais de 5 s)
  é da IA, mesmo numa janela que você já usou.
- Furos: a IA dando play num vídeo que você já viu enquanto você digita é tomada por você (pausa).
  IA que controla a tela inteira (não a aba) vê a tela de descanso.

## D16. YouTube Shorts bloqueado sempre (26/12/2026)

- Título de Short é igual ao de vídeo comum, e o MPRIS do Chrome não dá o endereço. Medido no YouTube
  real: o histórico local do Chrome recebe `youtube.com/shorts/...` com o mesmo título em 3 a 9 s
  (`tools/shorts_check.py`).
- `shorts.py` lê o histórico com `mode=ro&immutable=1` (sem trava, nada gravado no perfil), só as
  linhas do YouTube, só na memória. No Firefox o endereço vem do MPRIS.
- Enquanto o próximo título não aparece no histórico, a janela que estava num Short segue coberta.
- Descartado: política do Chrome (`URLBlocklist`): pede sudo, bloquearia a IA também e não pega a
  troca de página dentro do YouTube. Duração e formato do vídeo: confundem vídeo curto com Short.
- Furos: janela anônima; os segundos até o Chrome gravar o primeiro Short.
- De quem é o vídeo (D15): o vídeo que começou há até 5 s e cujo título só depois apareceu na janela
  é seu; antes, o atraso do título fazia ele passar por vídeo da IA.

## D17. Vídeo que não agrega é bloqueado por um modelo local; YouTube 1 h 30 / 1 h 23 (26/12/2026)

- Qwen 3 4B Instruct pelo `llama-server`, só com título e canal (MPRIS): 71 de 71 num teste com rótulos
  nossos. Descrição não melhorou e custa 4 a 5 vezes mais tempo. Sem treino por enquanto.
- O critério é gosto pessoal: fica no `filter.json` do usuário, nunca no repositório. Sem ele, desligado.
- Dúvida ou erro nunca bloqueia: até a resposta o vídeo toca e conta na cota.
- Primeira exceção à regra "sem rede e sem abrir programa": só `filter.py`, só 127.0.0.1, sem proxy.
  `test_safety.py` trava o resto.
- Só é avaliado o vídeo aprendido numa janela sua. O vídeo que a IA já tocava quando você olhou a janela
  é coberto, não pausado. O autoplay com você deitado, na janela em foco, é seu e é pausado.
- Furos: autoplay com a janela fora de foco e sem teclado/mouse (véu sim, pausa não); a chave é o
  título, então dois canais com o mesmo título dividem a resposta; vídeo em janela anônima é avaliado.

## D18. Duas cotas no YouTube, a tela pergunta e o botão Voltar (26/12/2026)

Pedido do usuário: vídeo educativo gasta 1 h; o que não é educativo tem meia hora, e a tela confirma antes.

- A cota de lazer é mais uma regra (`youtube.com/lazer`, sem domínio): contagem, descanso, janela e
  "vale amanhã" saem de graça. Só o filtro manda vídeo para ela. O padrão do repositório não a tem.
- Cada cota descansa sozinha. Página sem vídeo (início, busca) só é coberta com as duas esgotadas.
- Com as duas cotas, o YouTube só conta vídeo tocando; antes, mouse na página inicial também contava.
- Até o modelo responder, o vídeo conta como educativo.
- "Sim" vale para aquele vídeo até o daemon reiniciar; o próximo pergunta de novo.
- O Challenger passa a dar play, mas só no clique em Sim e só no título que ele mesmo pausou.
- Voltar é Alt+← pelo `org.gnome.Mutter.RemoteDesktop`: sem mudar a extensão (pediria sair da sessão),
  sem extensão do Chrome e sem recarregar página. Só sai se a janela em foco ainda é a coberta, e o botão
  não aparece quando o vídeo é da IA. Aba nova não tem página anterior: a tela sugere Ctrl+W.
- Descartado: fechar a aba (proibido) e abrir youtube.com (abriria aba nova a cada clique).
- Medido: um Voltar sai dos Shorts direto, mesmo depois de rolar três (o YouTube troca a entrada do
  histórico em vez de empilhar). O GNOME mostra a marca laranja de compartilhamento por 3 a 4,5 s a cada
  Voltar; não achamos como evitar. Sem pausas entre as teclas, o GNOME as perde (0 de 8).
- De quem é o vídeo (troca parte do D15 e do D17): vídeo da IA (`free`, salvo no `state.json`) continua
  dela pausado, depois de reiniciar o daemon e se você só der uma olhada. Só gasta a sua cota enquanto
  você o assiste em foco. Vídeo que entra na mesma janela até 45 s depois de um vídeo seu é autoplay: seu.
- Furo aceito: se você mesmo der play de novo num vídeo da IA, ele segue dela. A tela cobre, mas o som não
  para. O player não diz quem apertou, e pausar um agente é pior.
- O Chrome mostra um player só: com a IA tocando algo, o seu vídeo em foco conta pela janela, enquanto
  você mexe; parado, não conta.
- Furos: vídeo mudo não aparece no MPRIS (não gasta nem é avaliado); vídeo que nunca apareceu no player,
  porque a IA tocava outro, também não.

## D19. O dia zera a contagem e o tempo fora devolve uso (27/12/2026)

Pedido do usuário: à 0h52 a cota de lazer acabou com quase tudo gasto na véspera; e o Mistral (o app dele no
celular) devolve o uso aos poucos.

- Na virada do dia, uso e descanso zeram. O descanso acaba no máximo à meia-noite, e a tela já mostra essa hora.
- Fora dos sites, cada 3 s devolvem 1 s (`GIVE_BACK`). O descanso já começado não encurta. As duas coisas são
  como no Mistral, que hoje usa 5 s; o usuário pediu 3 aqui.
- "Fora" é fora de todos: usar um site não esfria os outros (senão o lazer devolveria tempo de educativo), e
  você mexendo na página inicial do YouTube também não esfria. A IA num site não segura o seu tempo.
- Usando, um intervalo de menos de 60 s entre ciclos é computador lento e não devolve nada.
- Pelo relógio (`at` em cada site do `state.json`): vale com a tela bloqueada, suspenso ou desligado.
- Consequência: com quase tudo gasto, esperar o descanso libera antes que ficar fora sem gastar o resto
  (1 h usada volta em 3 h; o descanso é 1 h 23).

## D20. YouTube fixo, nenhum outro site de fábrica (27/12/2026)

Pedido do usuário: Instagram, TikTok e Pinterest saem; o YouTube, com as duas cotas, vem sempre no app.

- `store.load_config` põe as duas cotas do YouTube em qualquer config que não as tenha; a janela não oferece
  removê-las. Os tempos seguem editáveis (valem amanhã).
- Os outros sites continuam possíveis, pela regra simples, mas só se o usuário adicionar.
- Sem filtro de conteúdo configurado, vale uma cota só, com a regra simples (a de lazer nunca encheria).
