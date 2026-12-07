# Sons da Barra — Upload automático para o YouTube

Sobe vídeos do Google Drive para o canal **Sons da Barra (@SonsDaBarra)**
usando **somente a API oficial do YouTube (Data API v3)**. Nada de bot,
cookie, Selenium ou ferramenta não oficial — esse é o caminho sancionado
pelo Google e o único que não coloca o canal em risco.

## Como funciona

1. O vídeo fica numa pasta do Google Drive.
2. Uma entrada em `queue.json` diz: arquivo, título, descrição, tags e a
   hora de publicar (`publishAt`).
3. O GitHub Actions baixa o vídeo do Drive, sobe como **privado +
   agendado** e o YouTube publica sozinho na hora marcada.
4. Depois do upload, a fila é atualizada e commitada de volta no repo.

## Arquivos

| Arquivo | Para quê |
|---|---|
| `upload_video.py` | Upload pela API oficial (baseado no exemplo do Google) |
| `upload_next.py` | Lê a fila, baixa do Drive e sobe (modos `test`, `next`, `all`) |
| `mint_token.py` | Gera o refresh token UMA vez (passo manual com navegador) |
| `queue.json` | A fila (vazia por enquanto — adicione vídeos quando estiverem prontos) |
| `.github/workflows/upload.yml` | Workflow: cron a cada 30 min + disparo manual |
| `requirements.txt` | Dependências Python (só bibliotecas oficiais do Google) |
| `SETUP-PT-BR.md` | **Passo a passo completo de instalação — comece por ele** |

## Uso no dia a dia (pelo iPhone)

1. Suba o vídeo na pasta do Drive (app Drive).
2. Edite `queue.json` no app do GitHub (ou em github.com): adicione uma
   entrada com `file_name`, `drive_file_id`, `title`, `description` e
   `publish_at` (UTC, formato `2026-12-09T19:00:00Z`).
3. Aguarde o próximo ciclo do cron ou toque em **Run workflow** no app
   (Actions → Upload to YouTube → Run workflow).
4. Confira no YouTube Studio. O vídeo aparece como privado/agendado.

## Secrets do repositório (Settings → Secrets and variables → Actions)

| Secret | O que é |
|---|---|
| `YT_CLIENT_ID` | Client ID do cliente OAuth "App para computador" |
| `YT_CLIENT_SECRET` | Client secret do mesmo cliente |
| `YT_REFRESH_TOKEN` | Refresh token gerado com `mint_token.py` |
| `GDRIVE_SA_KEY` | JSON inteiro da service account do Drive (opcional, mas recomendado) |

Nunca commite `client_secrets.json`, `token.json` ou vídeos — o
`.gitignore` já bloqueia. Veja `SETUP-PT-BR.md` para gerar cada secret.

## Regras de segurança (não relaxar)

- Só a API oficial. Nada de automação de navegador/Studio.
- Todo upload é `private` + `publishAt`. Nunca público direto.
- O script confere o canal (`UC3c71JaX43kgy49vy0eYltQ`) antes de subir.
- Máximo 5 vídeos por execução (limite da API: 100 uploads/dia).
- Primeira execução é sempre um vídeo de **teste privado**
  (`mode: test`) — valide antes da fila real.
