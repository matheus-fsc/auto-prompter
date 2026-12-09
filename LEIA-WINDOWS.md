# Auto Prompter no Windows (beta)

Teleprompter em que o texto segue a sua voz, com o OBS gravando. O instalador já traz tudo: Python, ffmpeg, modelo de voz, OBS Studio, e o roteiro e os slides do vídeo.

## Para quem vai gravar: 5 passos

1. Baixe o **AutoPrompter-Setup.exe** da página da release e dê dois cliques. Se o Windows mostrar "O Windows protegeu o computador", clique em **Mais informações** e depois em **Executar assim mesmo**.
2. Clique em **Avançar** até a página **GPU remota**. Cole o **endereço** (`https://...trycloudflare.com`) e o **token** que mandaram para você. Depois clique em Avançar e em Instalar, e aceite quando o Windows pedir permissão para instalar o OBS. Não precisa de Tailscale.
3. Abra o **Auto Prompter**, pelo atalho na Área de trabalho. Ele abre o OBS e o teleprompter já na sua parte (a parte definida no pacote de dados). Aperte **Espaço** para gravar e Espaço de novo para terminar cada pedaço. Troque de parte pelo rodapé. As suas partes são 02, 03, 07, 08 e 10.
4. Quando terminar todas, aperte **K** no teleprompter (partes do grupo), clique em **exportar o que eu gravei** e depois em **enviar**. O pacote vai direto para quem empresta a GPU.
5. Se o envio falhar, mande pelo Discord ou pelo Drive o `.zip` da pasta `Vídeos\AutoPrompter\pacotes`.

**O endereço muda** toda vez que quem empresta a GPU reinicia o compartilhamento da GPU. Se mandarem um endereço novo, use o atalho **Configurar GPU remota** no Menu Iniciar, cole o endereço e o token, e depois feche e abra o Auto Prompter. Sem GPU remota, o reconhecimento de voz usa o seu processador, um pouco mais devagar, e funciona do mesmo jeito.

O roteiro já vem importado. Para usar outro, use o atalho **Importar roteiro** no Menu Iniciar.

## Gravar

- O OBS abre na cena **Slides**, que mostra o slide da parte que você está lendo. Para mostrar o terminal, troque para a cena **Janela**. Clique duas vezes em "Captura de janela" e escolha o terminal. A cena **Tela** grava o monitor inteiro. Com um monitor só, o teleprompter aparece nela.
- O texto sobe conforme você fala. `Backspace` refaz o último pedaço. Clicar numa palavra grava a partir dela. A tecla `?` mostra todos os atalhos.
- Se o texto não andar, aperte `T` para rolar por tempo em vez de pela voz.
- Para fechar tudo, use o atalho **Fechar o Auto Prompter** e depois feche o OBS.

## Versão portátil (se o instalador for bloqueado)

1. Descompacte o **AutoPrompter-portatil.zip** numa pasta sem acento, por exemplo `C:\AutoPrompter`.
2. Instale o OBS pela pasta `instaladores`.
3. Rode **1-PRIMEIRO-USO.bat** e cole o endereço e o token.
4. Rode **2-ABRIR-AUTO-PROMPTER.bat** sempre que for gravar. Depois grave e envie como nos passos 3 a 5 acima.
5. Quando o endereço mudar, rode **3-CONFIGURAR-GPU-REMOTA.bat**.

## Problemas comuns

- **A voz parece lenta:** a GPU remota não respondeu e ele está usando o processador. Provavelmente o endereço mudou. Peça o novo a quem empresta a GPU e use o atalho **Configurar GPU remota**.
- **O texto não anda quando eu falo:** o Windows pode estar usando outro microfone. Escolha o microfone certo em Configurações, Sistema, Som, Entrada.
- **"OBS: desconectado" no rodapé:** feche o OBS e abra pelo atalho Auto Prompter. Ele abre o OBS no perfil certo.
- **Logs:** ficam na pasta `.run` dentro da pasta do programa (`voz.log` e `servidor.log`).

## Instalação pelo código (avançado)

Com o `auto-prompter-windows.zip`, rode `instalar.bat`, depois `preparar.bat texto roteiro.md`, depois `iniciar.bat`.
