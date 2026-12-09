Instalador para Windows 10/11 com tudo incluído: Python, bibliotecas, ffmpeg, modelo de voz small, OBS Studio e, se houver um pacote de dados, o roteiro e os slides já importados.

**Para quem vai gravar:** baixe o **AutoPrompter-Setup.exe** e siga o LEIA-WINDOWS.md (5 passos). Na instalação, cole o endereço (https://...trycloudflare.com) e o token que mandaram para você. Depois de gravar, tecla K: exportar o que eu gravei, depois enviar. Se o Windows bloquear o instalador, clique em "Mais informações" e depois em "Executar assim mesmo". Se mesmo assim não der, use o **AutoPrompter-portatil.zip** (versão portátil).

- `AutoPrompter-Setup.exe`: instalador. Pede o endereço e o token da GPU remota; em branco, usa o processador. A Tailscale é opcional e vem desmarcada.
- `AutoPrompter-portatil.zip`: mesma coisa sem instalar. Descompacte, rode `1-PRIMEIRO-USO.bat` e depois `2-ABRIR-AUTO-PROMPTER.bat`. O instalador do OBS está na pasta `instaladores`. Quando o endereço da GPU mudar, rode `3-CONFIGURAR-GPU-REMOTA.bat`.
- `auto-prompter-windows.zip`: só o código (para quem já tem Python).

Testado no GitHub Actions (windows-latest): instalação silenciosa, OBS instalado, cenas e perfil do OBS, transcrição sem internet com o modelo embutido (inclusive com a GPU remota fora do ar), servidor, exportação com pedaços de teste, pacote de partes (exportar, enviar para um servidor de GPU e importar) e desinstalação. Ainda não testado com microfone, OBS e túnel da Cloudflare de verdade num computador.
