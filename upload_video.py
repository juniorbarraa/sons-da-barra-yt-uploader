#!/usr/bin/env python3
"""Sobe um arquivo de vídeo para o YouTube pela API oficial (Data API v3).

Adaptado do exemplo oficial do Google:
https://developers.google.com/youtube/v3/guides/uploading_a_video

Autenticação por refresh token (gerado uma vez com mint_token.py), então
nenhum navegador é necessário na hora do upload. As credenciais vêm
SOMENTE de variáveis de ambiente — nada secreto fica neste repositório.

Variáveis de ambiente obrigatórias:
  YT_CLIENT_ID, YT_CLIENT_SECRET, YT_REFRESH_TOKEN
Opcional:
  EXPECTED_CHANNEL_ID — o upload é recusado se o token for de outro canal.
"""

import argparse
import http.client
import httplib2
import os
import random
import sys
import time

from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaFileUpload

# O transporte HTTP não tenta de novo sozinho: nós controlamos os retries
# (mesma abordagem do exemplo oficial do Google).
httplib2.RETRIES = 1

MAX_RETRIES = 10
RETRIABLE_EXCEPTIONS = (httplib2.HttpLib2Error, IOError, http.client.NotConnected,
                        http.client.IncompleteRead, http.client.ImproperConnectionState,
                        http.client.CannotSendRequest, http.client.CannotSendHeader,
                        http.client.ResponseNotReady, http.client.BadStatusLine)
RETRIABLE_STATUS_CODES = [500, 502, 503, 504]

YOUTUBE_UPLOAD_SCOPE = "https://www.googleapis.com/auth/youtube.upload"
YOUTUBE_SCOPE = "https://www.googleapis.com/auth/youtube"
DRIVE_READONLY_SCOPE = "https://www.googleapis.com/auth/drive.readonly"
ALL_SCOPES = [YOUTUBE_SCOPE, YOUTUBE_UPLOAD_SCOPE, DRIVE_READONLY_SCOPE]
YOUTUBE_API_SERVICE_NAME = "youtube"
YOUTUBE_API_VERSION = "v3"


def build_credentials():
    """Cria as credenciais OAuth a partir do refresh token (env vars)."""
    client_id = os.environ.get("YT_CLIENT_ID")
    client_secret = os.environ.get("YT_CLIENT_SECRET")
    refresh_token = os.environ.get("YT_REFRESH_TOKEN")
    missing = [n for n, v in (("YT_CLIENT_ID", client_id),
                              ("YT_CLIENT_SECRET", client_secret),
                              ("YT_REFRESH_TOKEN", refresh_token)) if not v]
    if missing:
        raise SystemExit(
            "Faltam variáveis de ambiente: " + ", ".join(missing) +
            " — configure os secrets no repositório (veja README.md).")
    creds = Credentials(
        token=None,
        refresh_token=refresh_token,
        token_uri="https://oauth2.googleapis.com/token",
        client_id=client_id,
        client_secret=client_secret,
        scopes=ALL_SCOPES,
    )
    creds.refresh(Request())
    return creds


def get_youtube_service():
    return build(YOUTUBE_API_SERVICE_NAME, YOUTUBE_API_VERSION,
                 credentials=build_credentials())


def assert_channel(youtube, expected_channel_id):
    """Recusa o upload se o token OAuth for de outro canal."""
    resp = youtube.channels().list(mine=True, part="id,snippet").execute()
    items = resp.get("items", [])
    if not items:
        raise SystemExit("A conta OAuth não tem canal no YouTube.")
    channel_id = items[0]["id"]
    title = items[0]["snippet"]["title"]
    print(f"Canal autenticado: {title} ({channel_id})")
    if expected_channel_id and channel_id != expected_channel_id:
        raise SystemExit(
            f"CANAL ERRADO: esperado {expected_channel_id}, "
            f"mas o token é do canal {channel_id} ({title}). Upload cancelado.")
    return channel_id


def validate_metadata(title, description, tags):
    if not title or len(title) > 100:
        raise SystemExit(
            f"Título inválido ({len(title) if title else 0} caracteres, máx. 100).")
    if len(description or "") > 5000:
        raise SystemExit("Descrição acima de 5000 caracteres.")
    tags = tags or []
    total = sum(len(t) for t in tags) + max(len(tags) - 1, 0) * 2
    if total > 500:
        raise SystemExit(f"Tags somam {total} caracteres (máx. 500).")
    return tags


def upload_video(youtube, file_path, title, description="", tags=None,
                 category_id="27", privacy_status="private", publish_at=None,
                 language="en", made_for_kids=False):
    """Sobe o vídeo e devolve a resposta da API (contém o 'id')."""
    tags = validate_metadata(title, description, tags)
    if publish_at and privacy_status != "private":
        raise SystemExit("publishAt só funciona com privacyStatus=private.")
    body = {
        "snippet": {
            "title": title,
            "description": description or "",
            "tags": tags,
            "categoryId": category_id,
            "defaultLanguage": language,
            "defaultAudioLanguage": language,
        },
        "status": {
            "privacyStatus": privacy_status,
            "selfDeclaredMadeForKids": bool(made_for_kids),
        },
    }
    if publish_at:
        body["status"]["publishAt"] = publish_at
    insert_request = youtube.videos().insert(
        part=",".join(body.keys()),
        body=body,
        media_body=MediaFileUpload(file_path, chunksize=-1, resumable=True),
    )
    return resumable_upload(insert_request)


def resumable_upload(insert_request):
    """Upload resumível com retries (código do exemplo oficial do Google)."""
    response = None
    error = None
    retry = 0
    while response is None:
        try:
            status, response = insert_request.next_chunk()
            if status is not None:
                print(f"Enviado {int(status.progress() * 100)}%...")
            if response is not None:
                if "id" in response:
                    print(f"Upload concluído. Vídeo ID: {response['id']}")
                    return response
                raise SystemExit(f"Resposta inesperada da API: {response}")
        except HttpError as e:
            if e.resp.status in RETRIABLE_STATUS_CODES:
                error = f"Erro HTTP {e.resp.status} (tentável)"
            else:
                raise
        except RETRIABLE_EXCEPTIONS as e:
            error = f"Erro de rede tentável: {e}"
        if error is not None:
            print(error)
            retry += 1
            if retry > MAX_RETRIES:
                raise SystemExit("Máximo de tentativas atingido. Upload abortado.")
            sleep_seconds = random.random() * 2 ** retry
            print(f"Tentando de novo em {sleep_seconds:.1f}s "
                  f"(tentativa {retry}/{MAX_RETRIES})...")
            time.sleep(sleep_seconds)
            error = None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--file", required=True, help="arquivo mp4 local")
    parser.add_argument("--title", required=True)
    parser.add_argument("--description", default="")
    parser.add_argument("--keywords", default="",
                        help="tags separadas por vírgula")
    parser.add_argument("--category", default="27",
                        help="27 = Educação (padrão deste canal)")
    parser.add_argument("--privacy-status", default="private")
    parser.add_argument("--publish-at", default=None,
                        help="ISO 8601 UTC, ex.: 2026-12-07T19:00:00Z")
    parser.add_argument("--language", default="en")
    args = parser.parse_args()
    if not os.path.exists(args.file):
        raise SystemExit(f"Arquivo não encontrado: {args.file}")
    youtube = get_youtube_service()
    expected = os.environ.get("EXPECTED_CHANNEL_ID", "")
    if expected:
        assert_channel(youtube, expected)
    tags = [t.strip() for t in args.keywords.split(",") if t.strip()]
    resp = upload_video(youtube, args.file, args.title, args.description, tags,
                        args.category, args.privacy_status, args.publish_at,
                        args.language)
    print(f"https://youtu.be/{resp['id']}")


if __name__ == "__main__":
    main()
