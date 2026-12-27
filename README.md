# Challenger

Controle de tempo de sites no Ubuntu que **só conta quando é você usando**, não os agentes de IA.

Substitui o [Maverick](https://github.com/luiz-nast/maverick) no computador. O YouTube
tem duas cotas (vídeo educativo e lazer); qualquer outro site que você puser na lista tem uma sessão
de uso. Acabou a sessão, o site descansa, com uma tela por cima do navegador até liberar.

![Janela do Challenger](docs/prints/janela-claro.png)

## Por que existe

Agentes de IA agora usam o meu Chrome, pela extensão do Claude, com o mesmo login das minhas
contas. Um controle de tempo comum conta o tempo dos agentes como se fosse meu. O Challenger
separa os dois por algo que o agente não faz: os agentes mexem no Chrome por dentro, sem teclado,
sem mouse e quase nunca dando play em vídeo.

E nunca atrapalha os agentes: não fecha aba, não fecha o navegador, não recarrega página, não
muda URL e não mexe no perfil nem nas extensões do navegador.

## Como conta o tempo

A cada segundo, o site ganha 1 s quando as duas coisas são verdade:

1. **A janela em foco é um navegador num site da lista.** Vale para qualquer navegador (Chrome,
   Firefox, Chromium, Brave, Edge, Vivaldi, apps do Chrome). O site sai do título da janela, só
   onde o próprio site põe o nome (`Vídeo - YouTube`, `(3) Instagram`, `#fyp | TikTok`,
   `Pin em ... | Pinterest`) ou do endereço que o navegador mostra enquanto a aba carrega
   (`m.youtube.com/...`, `youtu.be/...`, `br.pinterest.com/...`). Subdomínios contam.
2. **Tem gente usando:**

| Situação | Conta tempo? | Por quê |
|---|---|---|
| Teclado ou mouse nos últimos 30 s | **sim** | é você rolando, clicando, digitando |
| Vídeo tocando no navegador (mesmo sem mexer) | **sim** | você assistindo, deitado ou no escuro |
| Ninguém mexe há 30 s e nada toca | **não** | é agente trabalhando sozinho |
| GNOME não responde | **sim** | falha fechada |

- O tempo sem teclado/mouse vem do próprio GNOME; o vídeo tocando, do MPRIS (o mesmo que mostra
  a mídia na barra do GNOME). Nada de câmera.
- No YouTube com o modelo ligado, só vídeo tocando conta: mexer na página inicial não gasta.
- Os 30 s mudam em `~/.config/challenger/config.json`, chave `idle_seconds`.
- Tela bloqueada não conta.

**Vídeo seu fora de foco também conta.** Deu play e pôs uma janela pequena por cima, minimizou,
trocou de aba ou abriu Picture-in-Picture: enquanto o vídeo toca, o tempo corre e a pílula mostra
o site. "Seu" é o vídeo de uma janela que esteve em foco no site com você mexendo (o título do
vídeo vem do MPRIS e casa com o título da janela). Vídeo que um agente pôs para tocar numa
janela que você não usou não conta.

## Regras

Cada site tem uma **sessão ativa** (tempo contado) e um **descanso** (pelo relógio, com ou sem
você no computador). Acabou a sessão, o site descansa; acabou o descanso, volta com o contador
zerado.

**O uso volta aos poucos.** Fora dos sites da lista, cada 3 segundos devolvem 1 segundo de uso, também
com a tela bloqueada ou o computador desligado: usou 3 minutos, 9 minutos depois eles voltaram. Um
descanso que já começou não encurta.

**Dia novo, tudo do zero.** À meia-noite os contadores zeram e os descansos acabam.

| Site | Domínios | Sessão ativa | Descanso |
|---|---|---|---|
| YouTube | `youtube.com`, `youtu.be`, `m.youtube.com` | 1 h | 1 h 23 min |
| YouTube lazer | (o filtro decide quais vídeos) | 30 min | 1 h 23 min |

As duas cotas do YouTube são fixas: dá para mudar os tempos, não para remover. Os outros sites (Instagram,
Pinterest...) seguem a regra simples, sessão e descanso, e só entram se você os adicionar.
As regras padrão estão em [`challenger/default_rules.json`](challenger/default_rules.json).

**Mudar regra:**

| O que | Quando vale |
|---|---|
| Adicionar um site novo | na hora (só endurece) |
| Mudar sessão ou descanso de um site, para mais ou para menos | na virada do dia (meia-noite) |
| Remover um site | na virada do dia |

Até a meia-noite a regra antiga continua valendo, e a janela mostra que há mudança para amanhã,
com um botão para desfazer. O tempo contado e o descanso em andamento sobrevivem a reiniciar o
app e o computador: o fim do descanso é guardado como hora marcada.

## Bloqueio

Com um site em descanso em foco, uma tela cobre o navegador em todos os monitores, com o site, o
tempo até liberar, a hora que libera e a pílula de tempo.

![A tela pergunta antes de um vídeo de lazer](docs/prints/overlay-pergunta.png)

- Some no segundo seguinte quando você troca de aba (Ctrl+Tab) ou de aplicativo (Alt+Tab).
- Clique e Esc não fecham. A tela não pega o foco do teclado; por isso a troca de aba funciona.
- Fica por cima até de navegador em tela cheia, e cobre também a barra do GNOME. Print real do
  teste: [antes](docs/prints/real-tela-cheia-antes.png) (Chrome de teste em tela cheia) e
  [com a tela de descanso](docs/prints/real-tela-cheia-descanso.png).
- O navegador continua rodando por trás, intocado: os agentes seguem trabalhando.

**Fora de foco: véu em toda janela do site.** Com o site em descanso, cada janela dele, em foco ou
não, ganha um véu escuro desenhado pelo próprio GNOME por cima do conteúdo. A janela que está na
frente continua na frente e usável; o véu acompanha a janela ao mover e redimensionar, e aparece
também na visão geral (Super) e no Alt+Tab. Por baixo o navegador segue desenhando (medido: 300
quadros em 5 s sob o véu), então os agentes seguem trabalhando.

**Vídeo seu tocando com o site em descanso é pausado**, onde estiver: aba de fundo, atrás de outra
janela, minimizado ou em Picture-in-Picture. Dar play de novo pausa no segundo seguinte. A tela
fica livre.

**YouTube Shorts é bloqueado sempre**, com ou sem cota, em foco ou atrás. O título da janela não
diz se é Short; quem diz é o endereço, no histórico local do navegador (Chrome, Chromium, Brave,
Edge, Vivaldi) ou no player de mídia (Firefox). O Challenger lê só as linhas do YouTube, só leitura
e só na memória. O Chrome demora de 3 a 9 s para gravar: o primeiro Short aparece por esse tempo, e
passar para o próximo não abre brecha. Não gasta a cota. Para a IA, Shorts segue livre.

**O YouTube tem duas cotas: educativo e lazer.** Um modelo de linguagem pequeno,
rodando no seu computador, lê o título e o canal e diz qual é o vídeo em cerca de meio segundo.
Educativo toca direto e gasta a cota principal. Lazer pausa e a tela pergunta "Quer ver esse vídeo?",
com o tempo de lazer que resta: **Sim** dá play de novo e gasta a cota de lazer; **Voltar** volta à
página anterior (Alt+←, pelo teclado virtual do GNOME). Só vídeo tocando gasta tempo; acabou uma cota,
a outra continua. Sem resposta do modelo, o vídeo toca e conta na cota principal. A IA segue livre.

O modelo é opcional: sem ele, o YouTube tem só a cota principal, com a mesma regra dos outros sites. Para ligar, crie `~/.config/challenger/filter.json`, com o seu critério:

```json
{"command": ["llama-server", "-m", "/caminho/modelo.gguf", "-ngl", "99", "-c", "3072", "--jinja"],
 "env": {},
 "criteria": "Responda só EDUCATIVO ou LAZER. EDUCATIVO: ... LAZER: ..."}
```

O modelo sobe quando você abre o YouTube e sai 10 min depois que você o deixa. Usado aqui: Qwen 3 4B
Instruct (cerca de 3 GB de placa de vídeo). As respostas ficam em
`~/.local/share/challenger/verdicts.json`: dá para corrigir uma (`true` educativo, `false` lazer) ou
apagar o arquivo ao mudar o critério, e depois `systemctl --user restart challenger`.

**O descanso é só seu: a IA continua usando o site.** Com a sua cota batida, o agente navega, clica,
digita, vê vídeo e tira print da aba por baixo da tela (medido no YouTube real com
`tools/agent_rest_check.py`). No descanso só é pausado o vídeo que já contava como seu ou que
começou até 5 s depois de teclado ou mouse.

## A pílula

A mesma pílula do Maverick, mesmo visual e mesmo comportamento: canto superior direito, com
`Site usado / sessão`, verde contando, amarela no último minuto, cinza quando ninguém está usando
(não conta). Fica 2 s depois que o site sai de foco.

![Pílula do Maverick e do Challenger lado a lado](docs/prints/pilula-maverick-x-challenger.png)

## Privacidade

- Sem câmera. O Challenger só lê se houve teclado/mouse (não o que foi digitado) e se há mídia
  tocando. Nada sai do computador.
- Dados de uso e regras pessoais ficam em `~/.config/challenger/config.json` e
  `~/.local/share/challenger/state.json`, fora do repositório.
- O repositório tem só o código e as regras padrão.

## Instalar e rodar

Ubuntu com GNOME (testado no Ubuntu 26.04, GNOME 50, Wayland). Não precisa de sudo.

```bash
git clone https://github.com/luiz-nast/challenger ~/challenger
```

```bash
~/challenger/install.sh
```

O instalador:

1. Usa o Python do sistema com PyGObject e GTK, que já vêm no Ubuntu. Nada de pip.
2. Cria o comando `~/.local/bin/challenger`, o atalho **Challenger** no menu e o ícone.
3. Instala a extensão do GNOME `challenger@luiz-nast.github.io`, que diz qual janela está em
   foco e quais janelas existem, e desenha o véu. No Wayland, só o GNOME sabe isso. Ela liga no
   próximo login, e cada versão nova também só vale depois de sair e entrar na sessão. Até lá
   (com a extensão antiga, ou a do Maverick) o vídeo seu atrás de outra janela conta e cobre a
   é pausado no descanso, mas sem véu e sem contar o vídeo seguinte do autoplay.
4. Instala e liga o serviço `challenger.service` (systemd do usuário), que **inicia sozinho com a
   sessão**.

Comandos:

| Comando | O que faz |
|---|---|
| `challenger` | abre a janela |
| `challenger status` | mostra sessão, descanso e pendências no terminal |
| `challenger check` | mostra a janela em foco, o site e a presença agora |
| `systemctl --user status challenger` | estado do serviço |
| `journalctl --user -u challenger -f` | log ao vivo |
| `./install.sh --remove` | desinstala (seus dados ficam) |

**Extensão nova sem sair da sessão** (sair derruba o Chrome dos agentes): depois do
`./install.sh`, aperte Alt+F2, digite `lg`, cole na aba Evaluator a linha de
[`tools/troca-sem-logout.txt`](tools/troca-sem-logout.txt) e aperte Enter (resposta `1` = ativa;
Esc fecha). Ela importa o `extension.js` instalado por um nome novo (o GNOME guarda o antigo em
cache) e troca a extensão em funcionamento. Testado num GNOME Shell à parte
(`tools/veil_check.py --troca`).


## Testes

```bash
/usr/bin/python3 -m pytest tests
```

```bash
CHALLENGER_REAL=1 /usr/bin/python3 -m pytest -v tests/integration
```

Os de lógica usam relógio falso, presença falsa e foco falso. Os de integração (tela desbloqueada)
usam o GNOME real, a extensão do GNOME real, a tela de descanso real e um Chrome e um Firefox
de teste, com perfil temporário, abrindo páginas locais. O véu é testado com a extensão do
repositório num GNOME Shell headless à parte (`tools/veil_check.py`), sem sair da sua sessão.

## Limites conhecidos

- Quem tem acesso à conta pode parar o serviço, editar os arquivos ou mudar o relógio. O objetivo é
  atrito, não uma tranca.
- Vídeo **mudo** não aparece no MPRIS: no YouTube com o modelo ligado, não conta; nos outros
  sites, em foco, para de contar depois de 30 s sem mexer, e fora de foco não conta. No descanso, o véu cobre do mesmo jeito.
- Short em janela anônima não é reconhecido (não vai para o histórico) e conta como YouTube comum.
  Sair de um Short para um vídeo comum pode levar até ~9 s para a tela sumir.
- No descanso, a IA que dá play num vídeo que você já viu bem na hora em que você está mexendo no
  computador é tomada por você (o vídeo pausa). IA que controla a tela inteira, e não a aba, vê a
  tela de descanso.
- Agente que dá play em vídeo com som no site em foco, ou numa janela sua (a mesma janela do
  Chrome em que você assistia), ou você mexendo no mouse enquanto o agente usa o site em foco:
  conta como você.
- O áudio não é cortado: o WirePlumber grava o mudo do Chrome, e um mudo esquecido deixaria o
  Chrome mudo para sempre. No lugar, o vídeo seu é pausado.
- Vídeo do site embutido em outro site, ou num app (FreeTube, mpv): não conta.
- O site é reconhecido pelo título da janela. Se um site mudar o formato do título, ajuste em
  `challenger/engine.py` (há testes com os títulos de hoje).
- YouTube Music e YouTube Studio não contam: o título é "YouTube Music"/"YouTube Studio", não
  "YouTube". É de propósito (música não é o alvo).

Decisões e motivos: [DECISOES.md](DECISOES.md). Plano: [docs/PLANO.md](docs/PLANO.md).
Aprendizado do Maverick: [docs/aprendizado-maverick.md](docs/aprendizado-maverick.md).

Licença MIT.
