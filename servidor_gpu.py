#!/usr/bin/env python3
"""Empresta a sua GPU para o reconhecimento de voz de outra pessoa (ex.: pela Tailscale).

    python3 iniciar.py --gpu        sobe este servidor e abre a página de controle
    python3 iniciar.py --parar-gpu  encerra

Página de controle: http://127.0.0.1:8770/ (só abre nesta máquina): estado, GPU, clientes,
botões pausar e parar, e a configuração pronta para mandar para a outra pessoa.

Acesso:
  - 127.0.0.1 sem proxy: página de controle e tudo o mais;
  - rede da Tailscale (100.64.0.0/10) com o token: só /info e /transcrever;
  - pelo túnel público (iniciar.py --gpu --publico, cloudflared) com o token: só /info e /transcrever;
  - qualquer outro endereço: recusado.
O token fica em .run/gpu_token (gerado na primeira vez).
"""
import base64
import ipaddress
import json
import secrets
import shutil
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config  # noqa: E402
import transcricao  # noqa: E402

PORTA = int(config.CFG.get("gpu_porta", 8770))
TAILSCALE = ipaddress.ip_network("100.64.0.0/10")
TOKEN_F = config.RUN / "gpu_token"

estado = {"pausado": False, "inicio": time.time(), "clientes": {}, "ultimas": []}
trava_modelo = threading.Lock()
trava = threading.Lock()
servidor = None


def token():
    config.RUN.mkdir(exist_ok=True)
    if not TOKEN_F.is_file():
        TOKEN_F.write_text(secrets.token_urlsafe(24))
        TOKEN_F.chmod(0o600)
    return TOKEN_F.read_text().strip()


def ip_tailscale():
    if shutil.which("tailscale"):
        r = subprocess.run(["tailscale", "ip", "-4"], capture_output=True, text=True)
        if r.returncode == 0 and r.stdout.strip():
            return r.stdout.split()[0]
    return None


_nomes = {"t": 0, "m": {}}


def nome_maquina(ip):
    """Nome da máquina na Tailscale (cache de 60 s)."""
    if time.time() - _nomes["t"] > 60 and shutil.which("tailscale"):
        _nomes["t"] = time.time()
        r = subprocess.run(["tailscale", "status", "--json"], capture_output=True, text=True)
        try:
            d = json.loads(r.stdout)
            for p in list(d.get("Peer", {}).values()) + [d.get("Self", {})]:
                for a in p.get("TailscaleIPs", []):
                    _nomes["m"][a] = p.get("HostName", "")
        except ValueError:
            pass
    return "esta máquina" if ip == "127.0.0.1" else _nomes["m"].get(ip, "")


def gpu_info():
    if not shutil.which("nvidia-smi"):
        return None
    r = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.used,memory.total,utilization.gpu",
                        "--format=csv,noheader,nounits"], capture_output=True, text=True)
    try:
        n, used, tot, util = [x.strip() for x in r.stdout.splitlines()[0].split(",")]
        return {"nome": n, "mem_usada": int(used), "mem_total": int(tot), "uso": int(util)}
    except (ValueError, IndexError):
        return None


PAGINA = """<!doctype html>
<html lang="pt-BR"><head><meta charset="utf-8"><title>Auto Prompter: GPU compartilhada</title>
<style>
 body{margin:0;background:#0d0d0d;color:#ddd;font:15px/1.5 "Inter","Noto Sans",system-ui,sans-serif}
 main{max-width:900px;margin:0 auto;padding:28px}
 h1{font-size:22px;margin:0 0 4px} .sub{color:#888;margin-bottom:22px}
 .card{background:#161616;border:1px solid #2a2a2a;border-radius:10px;padding:16px 18px;margin-bottom:16px}
 .card h2{font-size:14px;text-transform:uppercase;letter-spacing:.06em;color:#999;margin:0 0 10px}
 .linha{display:flex;gap:28px;flex-wrap:wrap} .linha div b{display:block;font-size:20px;color:#fff}
 .ok{color:#6f8} .pausa{color:#fc6} .off{color:#f66}
 table{width:100%;border-collapse:collapse} th,td{text-align:left;padding:6px 8px;border-bottom:1px solid #222}
 th{color:#888;font-weight:500;font-size:13px}
 pre{background:#0a0a0a;border:1px solid #2a2a2a;border-radius:8px;padding:12px;overflow:auto;margin:8px 0}
 button{background:#222;color:#eee;border:1px solid #444;border-radius:8px;padding:8px 16px;font:inherit;cursor:pointer;margin-right:8px}
 button:hover{border-color:#fc6} button.perigo{border-color:#a33;color:#fbb} button.perigo.armado{background:#a33;color:#fff}
 .barra{height:8px;background:#222;border-radius:4px;overflow:hidden;margin-top:4px;width:160px}
 .barra i{display:block;height:100%;background:#6a8}
 .dim{color:#777;font-size:13px}
</style></head><body><main>
<h1>GPU compartilhada</h1>
<div class="sub">Reconhecimento de voz do Auto Prompter rodando nesta máquina para outras pessoas.</div>

<div class="card"><h2>Estado</h2><div class="linha">
 <div>servidor<b id="st">...</b></div><div>modelo<b id="mod" style="font-size:15px">...</b></div>
 <div>ligado há<b id="up">...</b></div><div>requisições<b id="req">0</b></div>
</div>
<div style="margin-top:14px">
 <button id="bPausa">Pausar</button>
 <button id="bParar" class="perigo">Parar servidor</button>
 <span class="dim" id="dica"></span>
</div></div>

<div class="card"><h2>GPU</h2><div class="linha" id="gpu"><div class="dim">sem informação</div></div></div>

<div class="card"><h2>Clientes</h2>
<table><thead><tr><th>máquina</th><th>endereço</th><th>requisições</th><th>atraso médio</th><th>visto há</th></tr></thead>
<tbody id="cli"><tr><td colspan="5" class="dim">ninguém conectou ainda</td></tr></tbody></table></div>

<div class="card"><h2>Para a outra pessoa usar</h2>
<div>Ela precisa estar na mesma rede Tailscale (convide pelo painel da Tailscale ou compartilhe esta máquina).
Depois, coloque isto no <b>config.local.json</b> do Auto Prompter dela e rode <b>./iniciar.sh</b> (no Windows, <b>iniciar.bat</b>):</div>
<pre id="cfg">...</pre>
<button id="bCopia">Copiar</button> <span class="dim">O token dá acesso só à transcrição, não a esta página.</span>
</div>
</main>
<script>
const $=s=>document.querySelector(s);
const fmt=s=>s<60?Math.round(s)+' s':s<3600?Math.floor(s/60)+' min':Math.floor(s/3600)+' h '+Math.floor(s%3600/60)+' min';
let armado=0, parado=false;
async function atualiza(){
  if(parado) return;
  try{
    const d=await (await fetch('/status')).json();
    $('#st').textContent=d.pausado?'pausado':'ligado'; $('#st').className=d.pausado?'pausa':'ok';
    $('#bPausa').textContent=d.pausado?'Retomar':'Pausar';
    $('#mod').textContent=d.modelo; $('#up').textContent=fmt(d.ligado); $('#req').textContent=d.total;
    $('#cfg').textContent=JSON.stringify(d.config_cliente,null,2);
    if(d.gpu){$('#gpu').innerHTML=`<div>placa<b style="font-size:15px">${d.gpu.nome}</b></div>
      <div>memória<b>${(d.gpu.mem_usada/1024).toFixed(1)} / ${(d.gpu.mem_total/1024).toFixed(1)} GB</b><div class="barra"><i style="width:${100*d.gpu.mem_usada/d.gpu.mem_total}%"></i></div></div>
      <div>uso<b>${d.gpu.uso}%</b><div class="barra"><i style="width:${d.gpu.uso}%"></i></div></div>`;}
    const c=Object.entries(d.clientes);
    $('#cli').innerHTML=c.length?c.map(([ip,x])=>`<tr><td>${x.nome||'-'}</td><td>${ip}</td><td>${x.n}</td><td>${Math.round(x.ms/x.n)} ms</td><td>${fmt(x.visto)}</td></tr>`).join(''):'<tr><td colspan="5" class="dim">ninguém conectou ainda</td></tr>';
  }catch(e){ $('#st').textContent='parado'; $('#st').className='off'; }
  setTimeout(atualiza,1000);
}
$('#bPausa').onclick=()=>fetch('/pausar',{method:'POST'}).then(atualiza);
$('#bParar').onclick=async()=>{
  if(Date.now()-armado>3000){armado=Date.now();$('#bParar').classList.add('armado');$('#bParar').textContent='Clique de novo para parar';
    setTimeout(()=>{$('#bParar').classList.remove('armado');$('#bParar').textContent='Parar servidor';},3000);return;}
  parado=true; await fetch('/parar',{method:'POST'}).catch(()=>{});
  $('#st').textContent='parado'; $('#st').className='off'; $('#dica').textContent='Servidor encerrado. Para ligar de novo: python3 iniciar.py --gpu';
  document.querySelectorAll('button').forEach(b=>b.disabled=true);
};
$('#bCopia').onclick=()=>navigator.clipboard.writeText($('#cfg').textContent).then(()=>{$('#bCopia').textContent='Copiado';setTimeout(()=>$('#bCopia').textContent='Copiar',1500)});
atualiza();
</script></body></html>"""


class Handler(BaseHTTPRequestHandler):
    tr = None

    def log_message(self, *a):
        pass

    def _via_proxy(self):
        # O cloudflared (e qualquer proxy reverso) conecta a partir de 127.0.0.1. Sem esta
        # checagem, quem chega pelo túnel público seria tratado como "esta máquina" e veria
        # o token e o botão parar. Requisição com cabeçalho de proxy nunca é local.
        return any(self.headers.get(h) for h in ("Cf-Connecting-Ip", "Cf-Ray", "X-Forwarded-For", "Forwarded"))

    def _ip(self):
        if self._via_proxy():
            return (self.headers.get("Cf-Connecting-Ip")
                    or self.headers.get("X-Forwarded-For", "").split(",")[0].strip() or "túnel")
        return self.client_address[0].removeprefix("::ffff:")

    def _local(self):
        return not self._via_proxy() and self.client_address[0].removeprefix("::ffff:") == "127.0.0.1"

    def _autorizado(self):
        if self._local():
            return True
        try:
            na_tailscale = ipaddress.ip_address(self._ip()) in TAILSCALE
        except ValueError:
            na_tailscale = False
        com_token = secrets.compare_digest(self.headers.get("Authorization", ""), f"Bearer {token()}")
        return (na_tailscale or self._via_proxy()) and com_token

    def _resp(self, code, corpo, tipo="application/json; charset=utf-8"):
        b = corpo if isinstance(corpo, bytes) else (json.dumps(corpo, ensure_ascii=False).encode()
                                                     if not isinstance(corpo, str) else corpo.encode())
        self.send_response(code)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        caminho = urlparse(self.path).path
        if caminho == "/" and self._local():
            return self._resp(200, PAGINA, "text/html; charset=utf-8")
        if caminho == "/status" and self._local():
            agora = time.time()
            with trava:
                cli = {ip: {**x, "visto": agora - x["ultimo"]} for ip, x in estado["clientes"].items()}
                total = sum(x["n"] for x in cli.values())
            pub = config.RUN / "gpu_url_publica"
            if pub.is_file():                      # túnel público ligado: endereço https
                url = pub.read_text().strip()
            else:
                url = f"http://{ip_tailscale() or 'IP_DA_TAILSCALE'}:{PORTA}"
            return self._resp(200, {"pausado": estado["pausado"], "modelo": self.tr.descricao,
                                    "ligado": agora - estado["inicio"], "total": total, "clientes": cli,
                                    "gpu": gpu_info(), "config_cliente": {
                                        "whisper_remoto": url, "whisper_token": token()}})
        if caminho == "/info" and self._autorizado():
            return self._resp(200, {"modelo": self.tr.descricao.split(" (")[0], "dispositivo": self.tr.dispositivo})
        return self._resp(404 if self._autorizado() else 403, {"erro": "não encontrado" if self._autorizado() else "acesso negado"})

    def do_POST(self):
        caminho = urlparse(self.path).path
        if caminho == "/pausar" and self._local():
            estado["pausado"] = not estado["pausado"]
            return self._resp(200, {"pausado": estado["pausado"]})
        if caminho == "/parar" and self._local():
            self._resp(200, {"ok": True})
            threading.Thread(target=servidor.shutdown, daemon=True).start()
            return None
        if caminho == "/pacote":
            return self._pacote()
        if caminho != "/transcrever":
            return self._resp(404, {"erro": "não encontrado"})
        if not self._autorizado():
            return self._resp(403, {"erro": "acesso negado (token errado, ou fora da Tailscale e do túnel)"})
        if estado["pausado"]:
            return self._resp(503, {"erro": "GPU pausada por quem está emprestando"})
        q = parse_qs(urlparse(self.path).query)
        n = int(self.headers.get("Content-Length", 0))
        if n > 16000 * 2 * 600:
            return self._resp(413, {"erro": "áudio longo demais (máx. 10 min)"})
        audio = np.frombuffer(self.rfile.read(n), dtype="<i2").astype(np.float32) / 32768
        prompt = base64.b64decode(self.headers.get("X-Prompt", "")).decode("utf-8", "replace")
        idioma = q.get("idioma", [config.CFG["idioma"]])[0]
        t0 = time.time()
        with trava_modelo:   # uma transcrição por vez na GPU
            if q.get("modo", ["stream"])[0] == "palavras":
                out = {"palavras": self.tr.palavras(audio, prompt, vad=q.get("vad", ["0"])[0] == "1", idioma=idioma)}
            else:
                out = {"texto": self.tr.stream(audio, prompt, idioma=idioma)}
        ms = (time.time() - t0) * 1000
        ip = self._ip()
        with trava:
            c = estado["clientes"].setdefault(ip, {"n": 0, "ms": 0.0, "ultimo": 0, "nome": nome_maquina(ip)})
            c["n"] += 1
            c["ms"] += ms
            c["ultimo"] = time.time()
        return self._resp(200, out)


def _receber_pacote(self):
    """Parte i de n de um pacote de pedaços (pacote.py enviar). Grava em <videos>/recebidos/;
    quando chega a última parte, o .zip fica completo e aparece em "importar parte" na
    interface do teleprompter desta máquina."""
    if not self._autorizado():
        return self._resp(403, {"erro": "acesso negado (token errado, ou fora da Tailscale e do túnel)"})
    q = parse_qs(urlparse(self.path).query)
    nome = Path(q.get("nome", [""])[0]).name
    i, n = int(q.get("i", ["0"])[0]), int(q.get("n", ["1"])[0])
    tam = int(self.headers.get("Content-Length", 0))
    if not nome.endswith(".zip") or not nome.startswith("pacote_") or not 0 <= i < n <= 200 or tam > 40 * 2**20:
        return self._resp(400, {"erro": "parte de pacote inválida"})
    pasta = config.VIDEOS / "recebidos"
    pasta.mkdir(parents=True, exist_ok=True)
    parcial = pasta / (nome + ".parcial")
    with trava:
        if i == 0:
            parcial.unlink(missing_ok=True)
        elif not parcial.exists():
            return self._resp(409, {"erro": "parte fora de ordem: reenvie desde o começo"})
        with open(parcial, "ab") as f:
            restante = tam
            while restante:
                bloco = self.rfile.read(min(restante, 1 << 20))
                if not bloco:
                    break
                f.write(bloco)
                restante -= len(bloco)
        if i == n - 1:
            final = pasta / nome
            parcial.replace(final)
            estado["ultimas"].append(f"pacote recebido: {nome}")
            return self._resp(200, {"ok": True, "arquivo": str(final)})
    return self._resp(200, {"ok": True, "parte": i + 1, "de": n})


Handler._pacote = _receber_pacote


def main():
    global servidor
    Handler.tr = transcricao.Local()
    servidor = ThreadingHTTPServer(("0.0.0.0", PORTA), Handler)
    ip = ip_tailscale()
    print(f"GPU compartilhada: controle em http://127.0.0.1:{PORTA}/"
          + (f" | outras máquinas: http://{ip}:{PORTA}" if ip else " | Tailscale não encontrada"), flush=True)
    servidor.serve_forever()
    print("servidor de GPU encerrado", flush=True)


if __name__ == "__main__":
    main()
