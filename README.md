# Auto Prompter

Teleprompter para gravar apresentações com OBS em que **o texto segue a sua voz**. Você lê o roteiro numa faixa colada na webcam, grava em pedaços com pausas, regrava só o trecho que errou e exporta um vídeo editado, com silêncios cortados e volume ajustado.

![Tela do Auto Prompter](docs/screenshot.png)

## Recursos

- **Segue a voz:** o Whisper (faster-whisper) reconhece onde você está no roteiro e o texto sobe sozinho. Se você para, o texto espera.
- **Gravação em pedaços:** `Espaço` grava e `Espaço` termina. Entre os pedaços nada é gravado, então você pode pausar à vontade.
- **Recomeçar de qualquer palavra:** clique numa palavra e grave a partir dali. Se ela estiver no meio de um pedaço, o pedaço é cortado no ponto exato.
- **Linha do tempo:** todos os pedaços e os trechos que faltam gravar. Dá para ouvir, regravar ou apagar cada um, e ver tudo em ordem.
- **Slides sincronizados:** o OBS mostra o slide certo em cada pedaço, sem você tocar no mouse.
- **Controle do OBS:** o teleprompter inicia, termina e salva as gravações pelo obs-websocket.
- **Exportar:** corta os silêncios, emenda os pedaços e normaliza o áudio em -16 LUFS. O resultado é um vídeo 1080p pronto para entrar num vídeo maior.
- **Roteiro de PDF ou texto:** importa um PDF Beamer com notas ou um arquivo de texto simples.

## Requisitos mínimos

| Item | Mínimo | Recomendado |
| --- | --- | --- |
| Sistema | Linux x86_64 com PipeWire ou PulseAudio | Arch, Ubuntu 22.04+, Fedora 39+ |
| Processador e memória | 4 núcleos, 8 GB de RAM | 8 núcleos, 16 GB de RAM |
| GPU | nenhuma (modo CPU, modelo `small`, atraso de 1 a 2 s) | NVIDIA com 6 GB+ de VRAM e driver 525+ (modelo `large-v3-turbo`, atraso de cerca de 0,3 s) |
| Disco | 2 GB (modo CPU) | 5 GB (bibliotecas CUDA e modelo grande) |
| OBS Studio | 30.2+ com fonte Navegador e obs-websocket (já incluídos nos pacotes oficiais e no Flatpak) | 31+ |
| Navegador | Google Chrome, Chromium ou Brave | Chrome ou Chromium |
| Outros | ffmpeg 6+, poppler (pdftotext/pdftoppm), v4l-utils, Python 3.10 a 3.12 para o reconhecimento de voz | `uv` instalado |
| Periféricos | webcam V4L2 e microfone | microfone de headset ou de lapela |

Testado no CachyOS (Arch) com OBS 33, RTX 4060 Laptop e webcam 720p.

## Instalação

```bash
git clone https://github.com/matheus-fsc/auto-prompter.git
cd auto-prompter
./install.sh
```

O `install.sh` mostra o que vai instalar e pergunta antes de usar `sudo`. Ele faz o seguinte:

1. Instala os pacotes do sistema que faltarem (ffmpeg, OBS, poppler, v4l-utils, parec e Chromium).
2. Cria o `.venv` com o faster-whisper e, se houver GPU NVIDIA, as bibliotecas CUDA via pip. Não é preciso instalar o CUDA no sistema.
3. Baixa o modelo do Whisper.
4. Cria no OBS o perfil e as cenas do Auto Prompter, depois de fazer um backup da configuração atual.

Opções: `-y` não pergunta, `--sem-sistema` pula os pacotes do sistema, `--cpu` força o modo CPU e `--sem-obs` não mexe no OBS.

## Uso

### 1. Importar o roteiro

**PDF Beamer com notas na metade direita** (`\setbeameroption{show notes on second screen=right}`):

```bash
python3 preparar.py pdf roteiro.pdf
```

A metade esquerda de cada página vira a imagem do slide e a metade direita vira a fala. Se a nota começar com um cabeçalho como `CONCLUSÃO (Parte) | FALA (~40 s)`, o título, a parte e o tempo previsto vêm dele.

**Texto simples:**

```bash
python3 preparar.py texto exemplos/roteiro-exemplo.md --slides slides.pdf
```

```markdown
# Título da apresentação
## Nome da parte
### Título do slide | 40s
Texto da fala, em um ou mais parágrafos.
```

O `--slides` é opcional. Sem ele, o OBS mostra o título de cada slide.

### 2. Abrir tudo

```bash
./iniciar.sh
```

Esse comando sobe o servidor local e o reconhecimento de voz, abre o OBS no perfil do Auto Prompter e abre o teleprompter em tela cheia. Pode rodar de novo sem duplicar nada. Também há `./iniciar.sh --janela`, `--sem-obs`, `--status` e `--parar`.

### 3. Gravar

1. Escolha a sua **parte** no rodapé. Num trabalho em grupo, cada pessoa grava a sua.
2. Aperte `Espaço`. Depois da contagem 3, 2, 1, o OBS começa a gravar e o texto segue a sua voz.
3. Aperte `Espaço` de novo para terminar o pedaço. O próximo `Espaço` continua de onde você parou.
4. Para refazer, use `Backspace` no último pedaço, clique numa palavra para recomeçar dali, ou selecione um pedaço na linha do tempo e aperte `R`.
5. Aperte `V` para assistir tudo em ordem e `E` para exportar o vídeo editado.

### Atalhos

| Tecla | Ação |
| --- | --- |
| `Espaço` | grava um pedaço ou termina o pedaço |
| `Esc` | descarta o pedaço que está gravando |
| clique numa palavra | grava a partir dela |
| `Backspace` | refaz o último pedaço |
| `X` `X` | refaz o slide inteiro |
| `Shift` + setas | navega na linha do tempo |
| `Enter` | ouve o pedaço selecionado ou grava o trecho que falta |
| `R` / `Del` | regrava / apaga o pedaço selecionado |
| `P` | ouve o slide atual |
| `V` | vê tudo em ordem |
| `E` | exporta o vídeo editado |
| setas esquerda e direita | slide anterior e próximo |
| `T` | modo de rolagem: voz, tempo do roteiro ou palavras por minuto |
| `+` `-` `[` `]` | tamanho da fonte e largura da coluna |
| `PgUp` `PgDn` | altura da faixa de leitura |
| `L` / `H` / `F` | linha do tempo / esconder o painel / tela cheia |
| `?` | ajuda |

### 4. Exportar

Pelo botão **exportar vídeo editado** (tecla `E`) ou pelo terminal:

```bash
python3 editar.py --parte "Conclusão"
```

O resultado é `<pasta de vídeos>/<parte>_editado.mp4`, em 1920x1080 a 30 fps, H.264 e AAC 48 kHz. Os cortes são secos, sem título, música ou transição, para facilitar a montagem num vídeo maior. Os pedaços originais nunca são alterados.

## Windows (beta)

Há uma versão para Windows 10/11 que grava a tela, sem câmera, e pode usar a GPU de outra pessoa pela Tailscale. Baixe o `auto-prompter-windows.zip` na página de releases e siga o [LEIA-WINDOWS.md](LEIA-WINDOWS.md). Resumindo: `instalar.bat`, depois `preparar.bat texto roteiro.md`, depois `iniciar.bat`. O roteiro em PDF Beamer não é aceito no Windows. Use o roteiro em texto.

## Emprestar a GPU (experimental)

Quem não tem GPU NVIDIA pode usar a de outra pessoa pela [Tailscale](https://tailscale.com/). O reconhecimento roda na máquina de quem empresta, e a do outro só envia o áudio, cerca de 350 KB/s durante a gravação.

Na máquina com GPU:

```bash
python3 iniciar.py --gpu          # sobe o servidor e abre a página de controle
python3 iniciar.py --parar-gpu    # encerra (também há o botão na página)
```

A página `http://127.0.0.1:8770/` só abre na própria máquina. Ela mostra a GPU, os clientes conectados e o atraso de cada um, tem os botões pausar e parar, e traz a configuração para copiar. Na máquina de quem vai usar, cole essa configuração no `config.local.json` e rode `./iniciar.sh`:

```json
{ "whisper_remoto": "http://100.x.y.z:8770", "whisper_token": "..." }
```

O servidor só aceita pedidos da própria máquina ou da rede da Tailscale (100.64.0.0/10) com o token, que fica em `.run/gpu_token`.

## Gravar em grupo (cada um na sua máquina)

Todos importam o **mesmo roteiro** e cada pessoa grava as suas partes. Depois, no
teleprompter, aperte `K` (**partes do grupo**):

1. **exportar o que eu gravei**: gera um pacote `.zip` com os seus pedaços em `<pasta de vídeos>/pacotes/`;
2. **enviar**: se você usa a GPU de outra pessoa, o pacote vai para ela pelo mesmo endereço e token,
   em partes de 32 MB. Sem GPU remota, mande o `.zip` por qualquer meio;
3. quem monta o vídeo clica em **importar** (ou escolhe o `.zip` recebido). Os pedaços entram na
   linha do tempo, `V` mostra tudo em ordem e `E` exporta o vídeo completo.

O pacote só é aceito se o roteiro tiver o mesmo número de palavras. Pedaços que já existiam nos
mesmos slides vão para `descartados/`. Pelo terminal: `python3 pacote.py exportar | enviar | importar`.

Para emprestar a GPU sem VPN, use `python3 iniciar.py --gpu --publico`. O comando abre um túnel
https da Cloudflare (precisa do `cloudflared`), que funciona atrás de CGNAT sem abrir porta no
roteador. Ele mostra o endereço e o token para mandar. O endereço muda cada vez que o túnel sobe.
Pelo túnel, só a transcrição e o recebimento de pacotes ficam acessíveis, e só com o token.

## Configuração

Crie um `config.local.json` na raiz do projeto só com o que quiser mudar. Esse arquivo não vai para o git.

```json
{
  "pasta_videos": "~/Vídeos/Apresentacao",
  "modelo": "small",
  "webcam": "/dev/video2"
}
```

| Chave | Padrão | Para que serve |
| --- | --- | --- |
| `pasta_videos` | `~/Vídeos/AutoPrompter` | onde o OBS grava e onde ficam os pedaços |
| `modelo` | `auto` | `auto` (large-v3-turbo na GPU, small na CPU), `small`, `medium`, `large-v3-turbo` |
| `dispositivo` | `auto` | `auto`, `cuda` ou `cpu` |
| `idioma` | `pt` | idioma da fala |
| `limiar_silencio` | `0.0012` | volume abaixo do qual o áudio conta como pausa |
| `webcam` | `/dev/video0` | dispositivo da webcam (usado pelo `configurar_obs.py`) |
| `obs_perfil`, `obs_colecao` | `AutoPrompter` | nomes no OBS |
| `porta` | `8765` | porta do servidor local |
| `venv` | `.venv` | venv com o faster-whisper |
| `navegador` | `auto` | comando do navegador |

Depois de mudar `pasta_videos` ou `webcam`, rode `python3 configurar_obs.py` com o OBS fechado.

## Como funciona

```
 microfone ──> voz.py (faster-whisper) ──> servidor.py ──> teleprompter (navegador)
                                                │                  │
                         slides.html <──────────┤                  │ obs-websocket
                     (fonte Navegador no OBS)   │                  v
                                                └── pedaços <── OBS grava
                                                      │
                                    editar.py ──> vídeo editado
```

- `voz.py` só transcreve enquanto um pedaço está sendo gravado. Ele compara o que ouviu com o roteiro e publica a palavra atual. O Whisper recebe como contexto só o que você já falou e um glossário de termos técnicos, nunca o texto seguinte. Isso evita que ele "complete" o roteiro durante as pausas.
- `servidor.py` usa só a biblioteca padrão do Python e escuta apenas em 127.0.0.1.
- Cada pedaço é um arquivo `slide-NN_pKK.mp4`. Em `trechos/pecas.json` ficam as palavras que cada pedaço cobre.

## Solução de problemas

- **O texto sobe sozinho:** o modo de rolagem não está em `voz`. Aperte `T` até aparecer "segue a sua voz".
- **"voz: desligada" no rodapé:** veja `.run/voz.log`. Normalmente falta rodar o `install.sh`.
- **O texto não anda quando eu falo:** o microfone pode estar baixo. Diminua `limiar_silencio` (por exemplo para `0.0006`).
- **"OBS: desconectado":** abra o OBS pelo `./iniciar.sh` ou confira se o obs-websocket está ligado (Ferramentas, Configurações do WebSocket).
- **Webcam preta no OBS:** outro programa está usando a câmera (navegador, app de chamada). Feche-o e reabra a fonte no OBS.
- **O slide não aparece no OBS:** a fonte "Slides" precisa do servidor rodando (`./iniciar.sh --status`).

## Guia para agentes de IA

O [AGENTS.md](AGENTS.md) explica a arquitetura, a API do servidor, as regras de segurança (por exemplo, nunca reiniciar o servidor durante uma gravação), as formas de testar sem microfone e receitas de edição com ffmpeg. Assim um agente como o Claude Code consegue operar, depurar e editar os vídeos.

## Licença

[MIT](LICENSE)
