# PC Monitor — Central de Combate

Painel de telemetria do PC para deixar aberto num **tablet ou celular** enquanto você joga:
temperatura, uso, clocks e consumo da **GPU** e da **CPU**, **FPS** do jogo, RAM, VRAM,
ventoinhas, SSDs, rede e disco. Visual inspirado em Evangelion (laranja e verde, kanji, cantoneiras),
pensado para tablet **deitado** (testado no Galaxy Tab S9 FE).

![Tela JOGO: GPU, CPU, FPS, ventoinhas, rede, disco e baterias](docs/tela-jogo.jpg)

<table>
<tr>
<td width="50%"><img src="docs/tela-ocioso.jpg" alt="Modo ocioso"><br><b>Modo ocioso</b>: relógio, servidor, última sessão e o que está tocando</td>
<td width="50%"><img src="docs/tela-sessoes.jpg" alt="Sessões de jogo"><br><b>Sessões</b>: FPS médio, 1% low, temperaturas, energia, custo, resumo do mês e comparação entre sessões do mesmo jogo</td>
</tr>
<tr>
<td width="50%"><img src="docs/tela-controles.jpg" alt="Controles"><br><b>Controles</b>: mídia, volume do PC e do jogo, plano de energia, ventoinhas, clipe e fechar jogo, com PIN</td>
<td width="50%"><img src="docs/tela-retrato.jpg" alt="Tablet em pé" width="60%"><br><b>Tablet em pé</b>: o painel se reorganiza na vertical</td>
</tr>
<tr>
<td colspan="2"><img src="docs/tela-ssds.jpg" alt="Saúde dos SSDs"><br><b>Saúde dos SSDs</b>: toque no quadro DISCO para ver vida restante, temperatura, espaço e TB gravados</td>
</tr>
</table>

## Download

**Baixe o zip completo na página de [Releases](https://github.com/FelipeFares/pc-monitor/releases/latest)**
(`PC-Monitor.zip`). Ele já traz o LibreHardwareMonitor e o PresentMon.

O código deste repositório **não** inclui esses dois programas de terceiros.
Se você clonar o repositório, copie as pastas `LibreHardwareMonitor/` e `PresentMon/` do zip da Release
ou baixe os dois dos sites oficiais, listados em [TERCEIROS.md](TERCEIROS.md).

## Requisitos

- **Windows 10/11**
- **Python 3.10+**, instalado em https://www.python.org/downloads/ com a opção **Add python.exe to PATH** marcada.
  O servidor usa a biblioteca padrão do Python. Só o **https** (para instalar como app no tablet) precisa de um pacote:
  `python -m pip install cryptography`. Sem ele, o painel funciona em http.
- **Placa de vídeo NVIDIA** para os dados da GPU (lidos pelo `nvidia-smi`, que vem com o driver).
  Com GPU AMD ou Intel, o painel funciona, mas o quadro da GPU fica vazio.
- Tablet ou celular na **mesma rede** do PC.

## Instalação (5 minutos)

1. **Antes de extrair:** botão direito no `.zip` → **Propriedades** → marque **Desbloquear** → OK.
   Sem isso, o Windows bloqueia os programas que vieram da internet.
2. Extraia numa pasta **fixa**, por exemplo `C:\PC-Monitor`. Se mover a pasta depois, rode o instalador de novo.
3. Dois cliques em **`instalar.cmd`**. Ele:
   - confere o Python, o pacote `cryptography` (do https) e o `nvidia-smi`;
   - pede permissão de administrador **uma vez** para:
     - colocar seu usuário no grupo **Usuários de log de desempenho** (*Performance Log Users*), que o leitor de FPS exige;
     - liberar a porta **8090** no firewall, só para a rede local;
   - cria o atalho na pasta **Inicializar**, para o painel abrir junto com o Windows;
   - abre o **LibreHardwareMonitor**: aceite o pedido do Windows e a instalação do driver **PawnIO**, que lê os sensores;
   - mostra o endereço para abrir no tablet, por exemplo `https://192.168.0.50:8090`.
4. No LibreHardwareMonitor (ícone perto do relógio): **Options → Run On Windows Startup**.
5. **Reinicie o Windows** uma vez. A permissão do FPS só passa a valer depois de entrar de novo.

### IP fixo (importante)

O roteador pode trocar o IP do PC a cada reinício, e aí o endereço salvo no tablet para de funcionar.
Na página do roteador (geralmente http://192.168.0.1 ou http://192.168.1.1), procure **Reserva de DHCP**
ou **IP fixo** e reserve o IP atual do PC.

## No tablet

- Abra `https://IP-DO-PC:8090` no Chrome (antes, instale o certificado no tablet uma vez: veja abaixo).
- **MODO JOGO**: deixa a página em tela cheia.
- **TELA ACESA** (verde): a página impede a tela de apagar. Ela toca um vídeo preto, mudo e invisível
  que cobre a tela por trás do painel, porque o Chrome só respeita vídeos que ocupam mais de 20% da tela.
  Se ficar laranja piscando, toque em qualquer lugar da página.
- **SENSORES**: lista todas as leituras do LibreHardwareMonitor, com busca.
- **DISCO**: toque no quadro para ver a saúde dos SSDs (vida restante, TB gravados, tempo ligado, espaço livre).
  O **♥** é a vida restante de cada um.
- **PICO SESSÃO → zerar**: zera as temperaturas máximas registradas.

### HTTPS e o certificado no tablet (uma vez só)

O painel usa **https** com um certificado próprio do PC. É isso que deixa o Chrome instalar o painel como app de verdade,
sem mexer em `chrome://flags`. Na primeira vez, o servidor cria em `dados\https\` uma "autoridade" (CA) só deste PC
e um certificado com o IP do PC. Se o IP mudar, ele refaz o certificado sozinho com a mesma CA, e o tablet não precisa
de nada de novo.

Para o tablet confiar no painel, instale a CA nele **uma vez**:

1. No tablet, abra `http://IP-DO-PC:8090/ca.crt` (com **http**). O Chrome baixa o `pcmonitor-ca.crt`.
2. **Configurações → Segurança e privacidade → Mais configurações de segurança → Instalar do armazenamento do
   dispositivo → Certificado CA** → **Instalar mesmo assim** → confirme com o PIN ou a digital → escolha o `pcmonitor-ca.crt`.
   (O caminho muda um pouco entre aparelhos; procure "certificado CA" na busca das Configurações.)
3. Feche e abra o Chrome, e abra `https://IP-DO-PC:8090`. Não pode aparecer aviso de segurança.

A chave da CA (`dados\https\ca.key`) nunca sai do PC e não vai para o GitHub. Para tirar do tablet:
Configurações → Segurança → Credenciais do usuário. No próprio PC, `http://127.0.0.1:8090` continua funcionando;
na rede local, o `http://` só entrega o `ca.crt` e manda o resto para o `https://`.
Para desligar o https, ponha `"https": false` no `config.local.json`.

### Abrir como app, em tela cheia de verdade

Com o certificado instalado: abra `https://IP-DO-PC:8090` no Chrome do tablet → ⋮ → **Instalar e criar atalho** →
**Instalar**. Abra pelo ícone **PC • Central de Combate**: ele abre em tela cheia e deitado, e a tela não apaga, porque
o app usa o recurso oficial do navegador para manter a tela acesa.

Se você já tinha instalado o app pelo jeito antigo (`http://` com `chrome://flags`), desinstale esse e instale de novo
pelo `https://`; senão ele abre com a barra do Chrome.

## Alertas

| | Laranja (atenção) | Vermelho (alerta, piscando) |
|---|---|---|
| GPU | a partir de 75 °C | a partir de 83 °C |
| CPU | a partir de 80 °C | a partir de 90 °C |

Essas cores são só visuais. Para as cores, edite a linha `const LIM = ...` no começo de `static/app.js`.

### Alarme (som + tela piscando)

Quando algo passa do limite, a tela inteira pisca em vermelho, com faixas de perigo, e toca uma sirene.
Para avisos mais leves, como bateria, a tela pisca em laranja e o bipe é mais calmo.
**Toque na tela para silenciar**: os alertas mostrados ficam quietos por 5 minutos. Um alerta novo toca de novo.
O alarme dispara com:

| Alerta | Padrão |
|---|---|
| GPU quente | 83 °C ou mais (some abaixo de 80 °C) |
| CPU quente | 90 °C ou mais (some abaixo de 87 °C) |
| GPU limitada por temperatura | 10 segundos seguidos |
| Bateria de mouse, teclado, controle ou fone (com o BatteryHub) | 15% ou menos, fora do carregador |
| SSD perto do fim | vida em 10% ou menos, ou reserva abaixo do mínimo do fabricante |
| Servidor de casa (opcional, veja abaixo) | sem resposta por 45 s, container parado, serviço fora do ar ou disco com 90% ou mais |

O navegador só libera som depois do primeiro toque na página. Até lá, o alarme só pisca e avisa
"toque uma vez na tela para liberar o som".

### Configuração local (`config.local.json`)

Para mudar os limites, copie `config.exemplo.json` para `config.local.json`, na mesma pasta do `server.py`,
e edite. O painel lê as mudanças sozinho, sem reiniciar. O `config.local.json` é seu: ele não vai para o
GitHub e pode guardar endereços da sua rede e chaves de API.

- **`alertas`**: os limites da tabela acima (`gpu_temp`, `cpu_temp`, `bateria`, `gpu_termico_s`, `ssd_vida`, `g5_disco`)
  e a `folga` em °C para o alerta de temperatura sumir.
- **`g5`**: `url` de um `status.json` de um servidor de casa, no formato do portal G5
  (`containers.parados`, `servicos`, `discos.*.uso_pct`). Sem URL, esses alertas não existem.

## Telas e modo ocioso

O painel tem duas telas, lado a lado: **JOGO** e **SESSÕES**. Troque deslizando o dedo para o lado ou
tocando nas abas do topo.

Sem jogo na tela há **2 minutos**, a tela JOGO entra no **modo ocioso**: relógio grande, resumo do PC
(temperaturas, uso, RAM, rede), baterias, o cartão do servidor de casa (se configurado) e a última sessão
de jogo. Tocar na última sessão abre o histórico dela. Quando um jogo aparece, o painel completo volta
sozinho, já na tela JOGO. Para entrar no modo ocioso na hora, toque na **data do topo** (toque de novo para sair). O botão
**PAINEL COMPLETO** mostra os números de tudo por 10 minutos mesmo sem jogo.

**Servidor de casa:** com `g5.url` no `config.local.json` apontando para um `status.json` (veja Alarme),
o cartão mostra se ele está no ar, temperatura, CPU, containers rodando, serviços fora do ar, uso dos
discos e torrents. `g5.nome` é o nome que aparece no cartão.

## Controles (tela CONTROLES)

A terceira tela deixa o tablet mexer no PC:

- **Tocando agora:** capa, título, progresso e botões (anterior, −10 s, tocar/pausar, +30 s, próxima) para
  o que estiver tocando no Windows: Spotify, YouTube, Netflix, Jellyfin Desktop e qualquer player que apareça
  no controle de mídia do Windows. Toque na barra de progresso para pular.
- **Jellyfin (opcional):** com `jellyfin.url` e `jellyfin.api_key` no `config.local.json` (a chave se cria
  em *Painel → Chaves de API*), o cartão mostra capa, episódio e progresso.
  O botão CC abre a lista de legendas do episódio, para trocar ou desligar. O cartão mostra também o que
  toca em outros aparelhos; os apps que não aceitam controle remoto, como o de Android, aparecem só como informação.
- **Volume do PC:** − / +, barra e mudo.
- **Volume do jogo:** o mesmo, só para o jogo aberto, sem mexer no vídeo ou na música. Continua ali com o
  jogo pausado ou minimizado. É o volume do Mixer do Windows, que o próprio Windows guarda por programa.
- **Plano de energia:** Desempenho (o *Desempenho Máximo/Ultimate* ou, se não houver, o *Alto desempenho*)
  e Equilibrado. O ativo fica aceso.
- **Ventoinhas do gabinete:** Padrão e Máximo. Enquanto ninguém aperta, quem manda é a placa-mãe. Ao
  apertar, o painel assume as ventoinhas da placa (as da GPU continuam por conta da placa de vídeo) e
  segue a própria curva até o PC reiniciar. Isso porque, em muitas placas, a curva da BIOS não volta
  sozinha depois que um programa mexe nas ventoinhas.
  - **Padrão:** a 1ª ventoinha (normalmente o CPU_FAN) segue a temperatura da CPU, de 35% a 100%.
    As outras seguem a maior entre CPU e GPU, de 60% a 100%.
  - **Máximo:** tudo a 100%.
  - **Segurança:** se a temperatura parar de chegar por 10 s, as ventoinhas que dependem dela vão a 100%. A velocidade sobe na hora e desce
    devagar. Se o painel fechar, as ventoinhas ficam na última velocidade até ele abrir de novo
    (ele volta ao mesmo modo) ou até o PC reiniciar.
  - **Ajuste fino** (opcional) no `config.local.json`. A chave é o *id* do controle no LibreHardwareMonitor;
    `fonte` pode ser `cpu`, `gpu` ou `max`; `curva` são pares `[°C, %]`:
    ```json
    "ventoinhas": {"lista": {"/lpc/nct6798d/0/control/0": {"nome": "CPU", "fonte": "cpu", "curva": [[0,35],[70,60],[88,100]]}}}
    ```
- **Salvar clipe:** aperta Alt+F10 no PC, o atalho do Instant Replay da NVIDIA. Ligue o Instant Replay no
  NVIDIA app (Configurações → NVIDIA overlay; depois Alt+Z → Repetição Instantânea) para funcionar. O painel
  espera o vídeo aparecer e responde "clipe salvo" com o nome do programa gravado, ou avisa que não salvou.
- **Fechar jogo:** fecha à força o jogo que aparece no quadro de FPS, depois de confirmar. Programas do
  sistema e o próprio painel nunca são fechados.

O cartão de mídia também aparece no modo ocioso quando algo está tocando.

**Os controles vêm desligados.** Para ligar, coloque `"controles": {"ligado": true}` no `config.local.json`.
Sem PIN, qualquer aparelho que abra o painel na sua rede pode usar esses botões.

**PIN (recomendado):** no próprio PC, abra `http://127.0.0.1:8090` → **CONTROLES** → **CRIAR PIN** (4 a 8 números).
Os outros aparelhos pedem o PIN no primeiro toque e guardam. Cinco erros seguidos bloqueiam aquele aparelho por
1 minuto. O PIN só pode ser trocado ou removido no PC. Se esquecer, crie outro lá. Com o https ligado, ele viaja
criptografado; em http simples, não.

O servidor recusa pedidos de controle que não venham da própria página do painel, e só responde quando ela é
aberta pelo IP ou pelo nome do PC. Se você usa outro nome (DNS próprio, VPN), acrescente-o:
`"enderecos": ["pc.minharede.net"]` no `config.local.json`.

## Sessões de jogo

A aba **SESSÕES** (ou deslizar a tela para a esquerda) mostra o histórico. Cada jogo vira uma sessão:

- **começa** quando o mesmo jogo fica 30 s com FPS na tela;
- **termina** quando o jogo some por 2 minutos, então alt-tab e telas de carregamento não cortam a sessão;
- um jogo diferente por 30 s fecha a sessão atual e abre outra;
- programas com menos de 10 FPS de média não contam.

Se um programa comum entrar no histórico, abra a sessão dele e toque em **não é jogo**: ele some das listas e
não conta mais. Nada é apagado: em **Não são jogos**, o botão **é jogo** traz tudo de volta.

O resumo mostra FPS médio, 1% low (do frametime da sessão inteira) e mínimo (média de 5 s),
temperatura máxima e média da GPU e da CPU, consumo médio, quanto tempo a GPU ficou limitada por energia ou
temperatura, energia gasta e um gráfico da sessão inteira (FPS, GPU e CPU). No alto ficam as horas por jogo.
Durante o jogo, o quadro de FPS mostra há quanto tempo a sessão está rolando.

- **Mês:** toque em um mês (ex.: DEZ 26) para ver só as sessões, as horas, os kWh e o custo dele.
- **Nome:** jogos do Steam e da Epic ganham o nome da loja sozinhos quando uma sessão começa. O botão **renomear**
  muda o nome de qualquer um.
- **Emulador:** no Lichii e no Eden, a sessão leva o nome do jogo que está aberto dentro dele. Trocar de jogo abre
  outra sessão. Se o jogo não informar o nome, fica o do emulador.
- **Comparar:** embaixo do gráfico ficam as outras sessões do mesmo jogo, com a diferença de FPS e a versão do
  driver da NVIDIA, para ver se uma mudança melhorou ou piorou.

**Custo de energia:** com `energia.preco_kwh` no `config.local.json` (o preço do kWh da sua conta, com
impostos), o painel mostra o custo estimado de cada sessão. A conta usa o consumo medido da GPU e da CPU,
mais uma estimativa do resto do PC (`resto_w`, padrão 60 W), dividido pela eficiência da fonte
(`eficiencia_fonte`, padrão 0,9). É uma aproximação, não a leitura da tomada.
Cada sessão guarda o preço do dia: mudar o preço depois não altera o custo das antigas.

O histórico fica em `dados/sessoes.db` (SQLite), só no seu PC. Os resumos ficam para sempre; os pontos do
gráfico são apagados depois de 90 dias.

## De onde vêm os dados

| Dado | Fonte |
|---|---|
| GPU: temperatura, uso, clock, energia, ventoinha, VRAM, limitação (POWER/TÉRMICO) | `nvidia-smi` |
| CPU: uso, uso por thread · RAM · rede · disco | contadores do Windows |
| CPU: temperatura, energia, clock dos núcleos P/E, Vcore · ventoinhas da placa-mãe · temperatura dos SSDs · temperatura da memória da GPU | **LibreHardwareMonitor** (incluído) |
| FPS, 1% low, frametime e nome do jogo | **PresentMon** da Intel (incluído) |
| Bateria do mouse, teclado, controle e fone sem fio | **BatteryHub** (opcional, não incluído, veja abaixo) |

### Baterias dos dispositivos sem fio (opcional)

Instale o **Wireless Device Battery Monitor (BatteryHub)**:
https://github.com/krisgfx9/Wireless-Device-Battery-Monitor/releases

Ele grava o estado das baterias em `%LOCALAPPDATA%\WirelessBattery\status.json`, e o painel lê esse arquivo.
Com ele aberto, aparece uma faixa **BATERIAS** embaixo dos quadros curtos, com cores:
verde acima de 40%, laranja até 40%, vermelho piscando até 20%, azul carregando e apagado quando o
aparelho está dormindo ou desconectado. Sem o BatteryHub, a faixa não aparece.

- O servidor lê o LibreHardwareMonitor pelo servidor web dele em `127.0.0.1:8085`, que só aceita conexões do próprio PC.
  Se ele estiver fechado, o painel tenta o **HWiNFO64** com *Shared Memory Support* ligado.
  Na versão gratuita do HWiNFO, esse recurso desliga sozinho depois de 12 horas.
- O FPS segue o jogo **em foco**. Navegadores, Discord, Steam e similares são ignorados
  (lista `FPS_IGNORE` em `server.py`), e também o que você marcar como **não é jogo**.
- Leitura com mais de 10 s não vale: o número vira `--`. Se a coleta inteira parar, a tela apaga e a placa do
  topo mostra **DADOS PARADOS**.

## Arquivos

```
instalar.cmd / instalar.ps1   instalador (dois cliques no .cmd)
desinstalar.ps1               tira o atalho e para o painel
iniciar.vbs                   inicia o servidor escondido (é o que o atalho do Windows chama)
server.py                     servidor (porta 8090): coleta os dados e entrega a página
https_local.py                https com certificado próprio do PC (cria a CA e o certificado em dados/https)
sessoes.py                    detecta as sessões de jogo e guarda o histórico
controles.py                  controles do PC, mídia do Windows e Jellyfin
pin.py                        PIN dos controles
nomes.py                      nome do jogo pelo Steam ou pela Epic
ventoinhas.py                 curva das ventoinhas do gabinete (Padrão/Máximo)
ferramentas/midia.ps1         ajudante: lê e controla a mídia e o volume do Windows
dados/                        histórico das sessões (criado na primeira vez; não vai para o GitHub)
static/                       a página: index.html, style.css, app.js, fontes, ícones, manifest, service worker
LibreHardwareMonitor/         LibreHardwareMonitor v0.9.6 (já configurado)
PresentMon/                   PresentMon 2.6.1 (Intel)
docs/                         capturas de tela
tests/                        testes (`python -m unittest`)
extras/                       configuração padrão do LibreHardwareMonitor (o instalador copia se faltar)
config.exemplo.json           modelo do config.local.json (limites dos alertas, servidor de casa)
TERCEIROS.md                  licenças dos programas e fontes incluídos
```

## Problemas comuns

| Sintoma | Solução |
|---|---|
| Aviso de segurança no https | Instale o `ca.crt` no tablet (seção HTTPS). Depois de trocar o IP do PC, feche e abra o painel. |
| O tablet não abre a página | Confira o IP (`ipconfig`) e se o tablet está na mesma rede. Rode o `instalar.cmd` de novo para recriar a regra do firewall. |
| Aviso "SENSORES DESLIGADOS" | Abra o LibreHardwareMonitor e ative *Options → Run On Windows Startup*. |
| FPS diz "sem permissão: reinicie o Windows" | Reinicie: o grupo novo só vale depois de entrar de novo. |
| FPS diz "nenhum jogo na tela" com o jogo aberto | O jogo precisa estar em foco. Se o executável estiver em `FPS_IGNORE`, tire de lá. |
| Bateria com `--%` e "sem leitura" | O aparelho não informa a carga. O DualSense por Bluetooth só informa com o suporte a controle PlayStation do Steam ligado, ou pelo cabo. |
| FPS não aparece com nenhum jogo | Se outra cópia do painel foi fechada à força, a captura dela pode ter ficado no Windows. O painel limpa sozinho em cerca de 3 minutos. |
| A tela do tablet apaga | Veja se o botão TELA ACESA está verde, ou instale como app (seção acima). |
| Parar o painel | Gerenciador de Tarefas → `pythonw.exe` (ou `desinstalar.ps1`). |

## Licença

O código deste projeto está sob a licença [MIT](LICENSE): pode usar, copiar, modificar e distribuir,
mantendo o aviso de copyright. Os programas e as fontes de terceiros têm licenças próprias,
listadas em [TERCEIROS.md](TERCEIROS.md).
