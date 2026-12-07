# Setup — upload automático do Sons da Barra (passo a passo)

**O que já está pronto:** todos os arquivos do pipeline
(`upload_video.py`, `upload_next.py`, `mint_token.py`, `queue.json` (fila
vazia por enquanto), workflow do GitHub Actions, README). Falta só: criar
o projeto no Google Cloud, gerar as credenciais e rodar o teste.

**Conta a usar em tudo:** `sonsdabarraoficial@gmail.com` (dona do canal).
**Canal:** Sons da Barra — `UC3c71JaX43kgy49vy0eYltQ`.

---

## Passo 1 — Projeto no Google Cloud + APIs

1. Abra https://console.cloud.google.com com a conta `sonsdabarraoficial@gmail.com`.
2. Crie um projeto novo (ex.: `sons-da-barra-yt-uploader`).
3. Menu → **APIs e serviços → Biblioteca** → ative:
   - **YouTube Data API v3**
   - **Google Drive API**

## Passo 2 — Tela de consentimento OAuth (FAZER ANTES DO PASSO 5)

1. **APIs e serviços → Tela de consentimento OAuth** (ou "Google Auth Platform").
2. Tipo de usuário: **Externo** → nome do app (ex.: `Sons da Barra Uploader`),
   e-mail de suporte: `sonsdabarraoficial@gmail.com`.
3. **Escopos → Adicionar:** cole estes três, um por linha:
   - `https://www.googleapis.com/auth/youtube`
   - `https://www.googleapis.com/auth/youtube.upload`
   - `https://www.googleapis.com/auth/drive.readonly`
4. **Público → PUBLICAR O APP (Produção).**

> ⚠️ **Não pule a publicação.** Enquanto o app está em "Teste", o refresh
> token expira em 7 dias. O token tem que ser gerado DEPOIS de publicar.

## Passo 3 — Cliente OAuth "App para computador"

1. **APIs e serviços → Credenciais → Criar credenciais → ID do cliente OAuth.**
2. Tipo de aplicativo: **App para computador** → nome (ex.: `yt-uploader-desktop`).
3. Baixe o JSON e salve como `client_secrets.json` na pasta do projeto.
   (O client secret só aparece na criação — guarde o arquivo.)
4. **Nunca** commite esse arquivo nem mande o conteúdo dele por chat.

## Passo 4 — Service account para ler o Drive (recomendado)

1. **IAM e administrador → Contas de serviço → Criar conta de serviço**
   (ex.: `drive-reader`) → **Chaves → Adicionar chave → JSON** → baixe.
   Guarde o arquivo — o conteúdo inteiro dele vira o secret `GDRIVE_SA_KEY`.
2. No Google Drive, abra a pasta com os vídeos do canal →
   **Compartilhar** → adicione o e-mail da service account (termina em
   `iam.gserviceaccount.com`) como **Leitor**.

> Sem a service account também funciona: o script usa a Drive API com o
> mesmo token OAuth (o escopo `drive.readonly` já está no passo 2). A
> service account só deixa o acesso ao Drive separado do acesso ao YouTube.

## Passo 5 — Gerar o refresh token (passo com navegador)

Na pasta do projeto, com `client_secrets.json` ao lado:

```bash
pip install -r requirements.txt
python3 mint_token.py --client-secrets client_secrets.json
```

1. O script imprime um link. Abra no navegador **logado como
   `sonsdabarraoficial@gmail.com`**.
2. Escolha o canal **Sons da Barra** e clique em **Permitir**.
3. O navegador vai tentar abrir `http://localhost:8080` e mostrar erro de
   conexão — **isso é esperado** (o navegador não está na mesma máquina
   que o script). Copie o código da barra de endereço (depois de `?code=`,
   antes do `&`) e cole de volta no terminal.
4. O script confirma o canal, salva `token.json` e imprime o
   **refresh_token**. Cole esse valor no secret `YT_REFRESH_TOKEN`.
5. Apague `token.json` e `client_secrets.json` depois de copiar os valores.

> O token só precisa ser gerado uma vez. Ele vale até ser revogado ou ficar
> 6 meses sem uso. Se der `invalid_grant` depois, é porque o app estava em
> "Teste" no passo 2 — publique e gere o token de novo.

## Passo 6 — Repositório no GitHub

O repositório já existe: https://github.com/juniorbarraa/sons-da-barra-yt-uploader
(público; os secrets ficam secretos mesmo em repo público).

Arquivos do repo:
- `upload_video.py`, `upload_next.py`, `mint_token.py`, `queue.json`,
  `requirements.txt`, `.gitignore`, `README.md`, `SETUP-PT-BR.md`,
  `.github/workflows/upload.yml`

**Confira que NÃO subiu** `client_secrets.json`, `token.json` nem `.mp4`.

## Passo 7 — Secrets do repositório

Repo → **Settings → Secrets and variables → Actions → New repository secret**:

| Secret | Valor |
|---|---|
| `YT_CLIENT_ID` | Client ID do passo 3 |
| `YT_CLIENT_SECRET` | Client secret do passo 3 |
| `YT_REFRESH_TOKEN` | Refresh token do passo 5 |
| `GDRIVE_SA_KEY` | Conteúdo inteiro do JSON da service account (passo 4) |

## Passo 8 — PRIMEIRA EXECUÇÃO: TESTE (obrigatório)

1. Repo → **Actions → Upload to YouTube → Run workflow** → `mode: test`.
2. Aguarde o run terminar (logs mostram o canal e o ID do vídeo).
3. Abra o **YouTube Studio** (conta Sons da Barra) e confira o vídeo
   privado **"TESTE — pipeline de upload (apagar depois)"**.
4. **Apague o vídeo de teste** no Studio antes do próximo passo.

> Se o teste falhar, veja "Problemas comuns" abaixo. Não rode a fila real
> antes do teste passar.

## Passo 9 — Subir a fila

1. Adicione os vídeos em `queue.json` (veja "Uso no dia a dia" abaixo).
2. **Actions → Upload to YouTube → Run workflow** → `mode: all`.
3. O run sobe os vídeos pendentes (um por vez) e atualiza o `queue.json`
   com o ID de cada vídeo.
4. Confira no YouTube Studio → Conteúdo → **Agendados**.

Depois disso o cron (a cada 30 min) cuida de novos itens da fila sozinho.

## Uso no dia a dia

- Suba o vídeo na pasta do Drive → adicione uma entrada em `queue.json`
  (copie a estrutura de um item, mude `id`, `file_name`,
  `drive_file_id`, `size_bytes`, `title`, `description`, `publish_at` e
  deixe `status: "pending"`) → commit → aguarde o cron ou rode manual.
- Para subir só o próximo item: `mode: next`.

## Problemas comuns

| Erro | Causa provável / solução |
|---|---|
| `invalid_grant` | Token gerado com o app em "Teste" (expirou em 7 dias). Publique o app (passo 2) e gere o token de novo (passo 5). |
| `403 insufficientPermissions` no upload | Token sem o escopo `youtube` (só `youtube.upload` não deixa editar/deletar). Gere o token com os 3 escopos do passo 2. |
| `403` no download do Drive | Falta o escopo `drive.readonly` no token, ou a pasta não foi compartilhada com a service account (passo 4). |
| `CANAL ERRADO` | O token é de outra conta Google. Gere o token logado como `sonsdabarraoficial@gmail.com` e escolha o canal Sons da Barra. |
| `quotaExceeded` | Limite de 100 uploads/dia atingido. Só rate limit — espera até meia-noite (horário do Pacífico). |
| Workflow não dispara no cron | Cron só roda na branch padrão e pode atrasar alguns minutos. Use `Run workflow` manual se tiver pressa. |
| `Tamanho divergente` | O arquivo no Drive mudou depois de entrar na fila. Confira o `size_bytes` no `queue.json`. |

## Segurança

- Só a API oficial do YouTube. Nada de bot, cookie ou Selenium.
- Todo upload é privado + agendado. Nunca público direto.
- O script recusa subir se o token não for do canal Sons da Barra.
- Secrets só vivem no GitHub (Settings → Secrets). Nunca em arquivo,
  chat ou commit.
