# Guia para agentes de IA

Este arquivo é para agentes de código (Claude Code, Codex, Cursor e similares) que vão operar, depurar ou estender o Auto Prompter, ou editar os vídeos gravados com ffmpeg. Leia tudo antes de agir: há operações que destroem gravações do usuário se feitas na hora errada.

## Visão geral

| Arquivo | Papel | Roda com |
| --- | --- | --- |
| `config.py` | configuração (padrões + `config.local.json`), caminhos, escolha do modelo, comando do venv | importado por todos |
| `preparar.py` | importa o roteiro (PDF Beamer com notas ou texto) para `dados/roteiro.json` e `dados/slides/` | `python3` |
| `build.py` | gera `dados/teleprompter.html` a partir de `template.html` + roteiro | `python3` |
| `servidor.py` | HTTP local em 127.0.0.1 (só biblioteca padrão): estado, âncora da voz, pedaços, cortar, exportar | `python3` |
| `voz.py` | segue a voz: microfone (parec) + faster-whisper; publica a palavra atual | Python do `.venv` |
| `cortar.py` | corta um pedaço antes de uma palavra (tempos por palavra do Whisper) | Python do `.venv` |
| `limites.py` | início e fim da fala de cada vídeo (usado pelo `editar.py`) | Python do `.venv` |
| `editar.py` | edição final: corta silêncios, emenda, normaliza áudio | `python3` |
| `iniciar.py` / `iniciar.sh` | sobe servidor, voz, OBS e navegador; `--status`, `--parar` | `python3` |
| `configurar_obs.py` | cria perfil e cenas no OBS e liga o obs-websocket | `python3` (OBS fechado) |
| `template.html` | interface do teleprompter (JS puro, sem dependências) | navegador |
| `slides.html` | página da fonte Navegador do OBS; mostra o slide de `/estado` | OBS |

Scripts que usam o Whisper precisam do Python do venv e das bibliotecas CUDA no `LD_LIBRARY_PATH`. Use sempre `config.comando_whisper("script.py", *args)`, que devolve `(cmd, env)` prontos.

Variáveis de ambiente úteis para testes isolados: `AUTOPROMPTER_DADOS` (pasta do roteiro), `AUTOPROMPTER_PORTA` e `AUTOPROMPTER_VIDEOS`.

## Dados

- `dados/roteiro.json`: `{"titulo", "glossario": [...], "slides": [{"page", "title", "parte", "secs", "paras": [...], "imagem"}]}`.
- **Índice global de palavras:** as palavras de todos os slides, em ordem, separadas por espaço (`p.split()`), numeradas a partir de 0. O teleprompter (`id="wN"`), o `voz.py` e o `pecas.json` usam essa mesma numeração. Se o texto do roteiro mudar, os índices dos pedaços já gravados deixam de bater. Para reimportar sem quebrar, confira se o total de palavras continua igual.
- `<pasta_videos>/trechos/slide-NN_pKK.mp4`: um pedaço do slide NN.
- `<pasta_videos>/trechos/pecas.json`: `{"slide-NN_pKK.mp4": {"w0", "w1", "dur"}}`, com as palavras cobertas (inclusive) e a duração. A ordem de montagem é por slide e depois por `w0`.
- `<pasta_videos>/descartados/`: tudo o que foi descartado ou substituído. Nada é apagado de verdade pelo programa.
- `.run/`: pids e logs (`servidor.log`, `voz.log`) e o perfil do navegador.

## API do servidor (`http://127.0.0.1:8765`)

| Método e rota | Corpo / resposta |
| --- | --- |
| `GET /estado` | `{"page", "v"}` slide no ar |
| `POST /estado` | `{"page"}` |
| `GET /obs` | `{"port", "password"}` do obs-websocket |
| `POST /ancora` | `{"page", "ativo", "w"}` liga ou desliga a escuta a partir da palavra `w` |
| `GET /voz` | `{"w", "v", "vivo"}` palavra atual; `vivo` indica se o voz.py está consultando |
| `GET /takes` | `{"takes": {...}, "pecas": {"38": [{"name", "w0", "w1", "dur"}]}}` |
| `GET /trechos/<arquivo>` | vídeo com suporte a Range |
| `POST /take` | `{"path", "page", "w0", "w1", "substituir"?}` move a gravação do OBS para `trechos/` |
| `POST /descartar` | `{"name"}` ou `{"path"}` move para `descartados/` |
| `POST /cortar` | `{"name", "w"}` corta o pedaço antes da palavra `w` (original vai para `descartados/`) |
| `POST /exportar` | `{"parte"}` roda o `editar.py` e devolve `{"ok", "arquivo", "duracao"}` |

## Regras de segurança

1. **Nunca reinicie o servidor nem o voz.py enquanto o OBS estiver gravando.** O pedaço em andamento perde a sincronia e pode ser salvo sem as palavras. Antes, consulte o obs-websocket (`GetRecordStatus`) e só prossiga se `outputActive` for `false`. Exemplo em Node 18+:

   ```js
   const cfg = await (await fetch('http://127.0.0.1:8765/obs')).json();
   const sha = async s => btoa(String.fromCharCode(...new Uint8Array(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(s)))));
   const ws = new WebSocket(`ws://127.0.0.1:${cfg.port}`);
   ws.onmessage = async ev => { const m = JSON.parse(ev.data);
     if (m.op === 0) { const a = m.d.authentication, d = { rpcVersion: 1, eventSubscriptions: 0 };
       if (a) d.authentication = await sha(await sha(cfg.password + a.salt) + a.challenge);
       ws.send(JSON.stringify({ op: 1, d })); }
     else if (m.op === 2) ws.send(JSON.stringify({ op: 6, d: { requestType: 'GetRecordStatus', requestId: '1' } }));
     else if (m.op === 7) { console.log(m.d.responseData.outputActive ? 'GRAVANDO' : 'parado'); ws.close(); } };
   ```

2. **Não apague gravações** sem pedido explícito do usuário. Para tirar um pedaço da montagem, use `POST /descartar`.
3. **O OBS precisa estar fechado** para editar a configuração dele (`configurar_obs.py` ou os arquivos em `~/.config/obs-studio`), porque ele sobrescreve tudo ao sair.
4. **Não mate processos com `pgrep -f padrão`** quando o padrão aparece no próprio comando: o shell do agente casa com ele e morre. Use os pids em `.run/*.pid`, `python3 iniciar.py --parar` ou `fuser -k PORTA/tcp`.
5. **Não feche a janela do teleprompter** do usuário sem perguntar. Prefira pedir `Ctrl+R` para recarregar.
6. Ao recarregar a página, o navegador pergunta "Sair do site?": é intencional, para evitar fechar sem querer.

## Como testar sem microfone e sem câmera

- **Segue a voz com áudio sintético:**

  ```bash
  espeak-ng -v pt-br -s 165 -f fala.txt -w fala.wav
  .venv/bin/python voz.py --arquivo fala.wav      # com o servidor rodando
  curl -s -X POST 127.0.0.1:8765/ancora -d '{"page":1,"ativo":true,"w":0}'
  watch -n1 curl -s 127.0.0.1:8765/voz
  ```

  O ponteiro deve avançar com a fala e **ficar parado nas pausas**. Para testar pausas, emende ruído de sala no fim do arquivo.
- **Interface:** `google-chrome-stable --headless=new --window-size=1600,900 --virtual-time-budget=3000 --screenshot=out.png "http://127.0.0.1:8765/teleprompter.html?parte=Tudo"`. Use um `--user-data-dir` temporário e mate o processo no fim.
- **Instância isolada:** `AUTOPROMPTER_DADOS=/tmp/d AUTOPROMPTER_PORTA=8790 AUTOPROMPTER_VIDEOS=/tmp/v python3 servidor.py`.
- **Pedaços falsos:** gere vídeos com `ffmpeg -f lavfi -i color=...:d=5 -f lavfi -i anullsrc` e escreva o `pecas.json` correspondente.

## Receitas de edição com ffmpeg

Os pedaços saem do OBS em 1920x1080, 30 fps, H.264 e AAC 48 kHz. Na cena "Slides + câmera", o slide ocupa `0,0 1440x1080` e a webcam `1440,0 480x270`.

**Vídeo editado padrão** (é o que o botão exportar faz):

```bash
python3 editar.py --parte "Conclusão"          # ou sem --parte para tudo
```

**Listar os pedaços em ordem de montagem:**

```bash
python3 -c "import json;m=json.load(open('$HOME/Vídeos/AutoPrompter/trechos/pecas.json'));[print(k,v) for k,v in sorted(m.items(),key=lambda x:(x[0][:8],x[1].get('w0',0)))]"
```

**Emendar sem editar** (cópia direta, todos com o mesmo formato):

```bash
for f in slide-*_p*.mp4; do echo "file '$PWD/$f'"; done > lista.txt
ffmpeg -f concat -safe 0 -i lista.txt -c copy -movflags +faststart emendado.mp4
```

**Achar onde a fala começa e termina** (mais confiável que o `silencedetect` com ruído de sala):

```python
cmd, env = config.comando_whisper("limites.py", "a.mp4", "b.mp4")   # imprime JSON {arquivo: {ini, fim, dur, texto}}
```

**Cortar um trecho com precisão** (re-encoda; `-c copy` só corta em keyframe):

```bash
ffmpeg -ss 1.25 -to 14.80 -i in.mp4 -c:v libx264 -crf 18 -c:a aac -b:a 192k out.mp4
```

**Normalizar o volume em duas passadas** (-16 LUFS para vídeo online):

```bash
ffmpeg -i in.mp4 -af loudnorm=I=-16:TP=-1.5:LRA=11:print_format=json -f null - 2>&1 | tail -12
# use os valores medidos (input_i, input_tp, input_lra, input_thresh, target_offset):
ffmpeg -i in.mp4 -c:v copy -af "loudnorm=I=-16:TP=-1.5:LRA=11:measured_I=-44.3:measured_TP=-20.1:measured_LRA=3.2:measured_thresh=-54.9:offset=0.4:linear=true" -c:a aac -b:a 192k out.mp4
```

**Reduzir ruído leve e cortar graves:**

```bash
ffmpeg -i in.mp4 -c:v copy -af "highpass=f=80,afftdn=nr=10:nf=-60" -c:a aac -b:a 192k out.mp4
```

**Só a webcam** (por exemplo, para um quadro de câmera no vídeo maior):

```bash
ffmpeg -i in.mp4 -vf "crop=480:270:1440:0,scale=1280:720" -c:v libx264 -crf 18 -c:a copy webcam.mp4
```

**Só o slide, em 16:9 com faixas pretas:**

```bash
ffmpeg -i in.mp4 -vf "crop=1440:1080:0:0,pad=1920:1080:240:0" -c:v libx264 -crf 18 -c:a copy slide.mp4
```

**Fade curto no começo e no fim** (só se o usuário pedir; o padrão é corte seco):

```bash
D=$(ffprobe -v error -show_entries format=duration -of csv=p=0 in.mp4)
ffmpeg -i in.mp4 -vf "fade=in:d=0.3,fade=out:st=$(echo "$D-0.3"|bc):d=0.3" -af "afade=in:d=0.3,afade=out:st=$(echo "$D-0.3"|bc):d=0.3" -c:v libx264 -crf 18 -c:a aac out.mp4
```

**Legendas:** transcreva com tempos por palavra (veja `limites.py`, que usa `word_timestamps=True`), gere um `.srt` e queime com `-vf subtitles=legenda.srt` ou entregue o `.srt` separado.

**Conferir o resultado sem assistir:**

- Transcreva o vídeo final e compare com o roteiro (`difflib.SequenceMatcher`). Mais de 90% de coincidência indica que nada foi cortado; as diferenças costumam ser improvisos.
- `ffmpeg -i out.mp4 -af ebur128=peak=true -f null - 2>&1 | grep -A8 Summary` mede o volume final.
- Extraia o número do slide no começo e no fim de cada pedaço para conferir a sincronia: `ffmpeg -ss T -i out.mp4 -frames:v 1 -vf crop=150:34:1290:1046 n.png`.

## Estilo

- Textos para o usuário em português do Brasil, sem travessões e sem emojis.
- Python só com a biblioteca padrão fora dos scripts do Whisper. A interface é HTML e JS puros, sem build e sem dependências.
- Comentários explicam o porquê. As decisões não óbvias, como o contexto só com o passado, o limite de velocidade e a folga de 0,7 s no fim do pedaço, estão comentadas no código; preserve-as.
