#!/usr/bin/env python3
"""Sobe os vídeos da fila (queue.json) para o YouTube pela API oficial.

Modos:
  test — gera um vídeo de teste de 3 s e sobe como privado (não toca na fila)
  next — sobe o próximo item pendente da fila (padrão)
  all  — sobe todos os itens pendentes, em ordem

Download do Drive: prefere rclone + service account (secret GDRIVE_SA_KEY);
sem ele, usa a Drive API com o mesmo token OAuth (precisa do escopo
drive.readonly no consentimento — veja SETUP-PT-BR.md).

Segurança (nunca mudar sem revisar):
  - o upload só acontece se o token for do canal EXPECTED_CHANNEL_ID;
  - todo vídeo sobe como privado + publishAt (nunca público direto);
  - no máximo 5 vídeos por execução (bem abaixo do limite de 100/dia).
"""

import argparse
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone

from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaIoBaseDownload

from upload_video import (ALL_SCOPES, DRIVE_READONLY_SCOPE, build_credentials,
                          assert_channel, upload_video)

MAX_PER_RUN = 5
DEFAULT_QUEUE = "queue.json"
DEFAULT_CHANNEL_ID = "UC3c71JaX43kgy49vy0eYltQ"  # Sons da Barra


def load_queue(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save_queue(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")


def parse_publish_at(value):
    """Valida o publishAt (ISO 8601 UTC com Z). Devolve o valor original."""
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise SystemExit(f"publishAt inválido: {value} — use ISO 8601 UTC, ex.: 2026-12-07T19:00:00Z")
    if dt.tzinfo is None:
        raise SystemExit(f"publishAt sem fuso horário: {value} — use o formato com Z.")
    return value


def validate_item(item, defaults=None):
    required = ["id", "file_name", "drive_file_id", "title"]
    missing = [k for k in required if not item.get(k)]
    if missing:
        raise SystemExit(f"Item da fila incompleto ({item.get('id', '?')}): faltam {missing}")
    if item.get("publish_at"):
        parse_publish_at(item["publish_at"])
    # Reaproveita a validação de limites do YouTube (título/descrição/tags).
    from upload_video import validate_metadata
    tags = item.get("tags") or (defaults or {}).get("tags", [])
    validate_metadata(item["title"], item.get("description", ""), tags)


def download_via_rclone(sa_key_json, folder_id, file_name, dest_path):
    """Baixa do Drive com rclone + service account. Devolve True/False."""
    if not shutil.which("rclone"):
        print("AVISO: rclone não encontrado — tentando Drive API.")
        return False
    tmpdir = tempfile.mkdtemp(prefix="yt-uploader-")
    sa_path = os.path.join(tmpdir, "sa.json")
    conf_path = os.path.join(tmpdir, "rclone.conf")
    with open(sa_path, "w", encoding="utf-8") as f:
        f.write(sa_key_json)
    os.chmod(sa_path, 0o600)
    with open(conf_path, "w", encoding="utf-8") as f:
        f.write("[gdrive]\ntype = drive\nscope = drive.readonly\n"
                f"service_account_file = {sa_path}\n"
                f"root_folder_id = {folder_id}\n")
    cmd = ["rclone", "copyto", "--config", conf_path,
           "--drive-acknowledge-abuse", f"gdrive:{file_name}", dest_path]
    print(f"Baixando do Drive (rclone): {file_name}")
    res = subprocess.run(cmd, capture_output=True, text=True)
    shutil.rmtree(tmpdir, ignore_errors=True)
    if res.returncode != 0:
        print(f"rclone falhou: {res.stderr.strip()[-500:]}")
        return False
    return os.path.exists(dest_path)


def download_via_drive_api(creds, file_id, dest_path):
    """Baixa do Drive com a Drive API usando o mesmo token OAuth."""
    drive = build("drive", "v3", credentials=creds)
    try:
        request = drive.files().get_media(fileId=file_id)
        with io.FileIO(dest_path, "wb") as fh:
            downloader = MediaIoBaseDownload(fh, request)
            done = False
            while not done:
                status, done = downloader.next_chunk()
                if status:
                    print(f"Baixado {int(status.progress() * 100)}%...")
    except HttpError as e:
        if e.resp.status in (403, 404):
            raise SystemExit(
                "Drive API: acesso negado ao arquivo. Verifique se o escopo "
                "drive.readonly foi incluído no consentimento (veja "
                "SETUP-PT-BR.md, passo 2) ou configure a service account "
                "(GDRIVE_SA_KEY).")
        raise
    return os.path.exists(dest_path)


def download_item(creds, item, folder_id, dest_path):
    sa_key = os.environ.get("GDRIVE_SA_KEY", "")
    ok = False
    if sa_key:
        ok = download_via_rclone(sa_key, folder_id, item["file_name"], dest_path)
        if not ok:
            print("rclone falhou — tentando Drive API como reserva.")
    if not ok:
        print(f"Baixando do Drive (API): {item['file_name']}")
        ok = download_via_drive_api(creds, item["drive_file_id"], dest_path)
    if not ok or not os.path.exists(dest_path):
        raise SystemExit(f"Não consegui baixar {item['file_name']} do Drive.")
    expected = item.get("size_bytes")
    actual = os.path.getsize(dest_path)
    if expected and actual != expected:
        raise SystemExit(
            f"Tamanho divergente em {item['file_name']}: esperado {expected} "
            f"bytes, baixado {actual} bytes. Download incompleto — abortado.")
    print(f"Baixado: {item['file_name']} ({actual} bytes)")
    return dest_path


def process_item(youtube, creds, item, defaults, folder_id, workdir):
    validate_item(item, defaults)
    local_path = os.path.join(workdir, item["file_name"])
    download_item(creds, item, folder_id, local_path)
    publish_at = parse_publish_at(item.get("publish_at"))
    if publish_at:
        dt = datetime.fromisoformat(publish_at.replace("Z", "+00:00"))
        now = datetime.now(timezone.utc)
        if dt <= now:
            print(f"publishAt {publish_at} já passou — o YouTube publica na hora.")
    resp = upload_video(
        youtube,
        local_path,
        title=item["title"],
        description=item.get("description", defaults.get("description", "")),
        tags=item.get("tags", defaults.get("tags", [])),
        category_id=item.get("categoryId", defaults.get("categoryId", "27")),
        privacy_status="private",
        publish_at=publish_at,
        language=item.get("language", defaults.get("language", "en")),
        made_for_kids=False,
    )
    video_id = resp["id"]
    item["status"] = "done"
    item["video_id"] = video_id
    item["uploaded_at"] = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    print(f"OK: {item['id']} -> https://youtu.be/{video_id}")
    print(f"    Studio: https://studio.youtube.com/video/{video_id}/edit")
    return video_id


def test_upload(youtube, workdir):
    """Sobe um vídeo de teste de 3 s, privado, sem agendamento."""
    if not shutil.which("ffmpeg"):
        raise SystemExit("ffmpeg não encontrado — o modo test precisa dele.")
    test_path = os.path.join(workdir, "test-upload.mp4")
    print("Gerando vídeo de teste (3 s, 1080x1920, preto)...")
    cmd = ["ffmpeg", "-y",
           "-f", "lavfi", "-i", "color=c=black:s=1080x1920:d=3",
           "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo",
           "-t", "3", "-c:v", "libx264", "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-shortest", test_path]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise SystemExit(f"ffmpeg falhou: {res.stderr.strip()[-500:]}")
    resp = upload_video(
        youtube, test_path,
        title="TESTE — pipeline de upload (apagar depois)",
        description="Vídeo de teste do pipeline automático. Pode apagar no YouTube Studio.",
        tags=["teste"], category_id="27", privacy_status="private",
        publish_at=None, language="en", made_for_kids=False)
    print(f"TESTE OK: https://youtu.be/{resp['id']}")
    print("Confira no YouTube Studio e APAGUE o vídeo de teste antes da fila real.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=["test", "next", "all"], default="next")
    parser.add_argument("--queue", default=DEFAULT_QUEUE)
    parser.add_argument("--workdir", default="downloads")
    parser.add_argument("--dry-run", action="store_true",
                        help="só valida a fila e mostra o plano, sem rede")
    args = parser.parse_args()

    data = load_queue(args.queue)
    defaults = data.get("defaults", {})
    folder_id = data.get("drive_folder_id", "")
    items = data.get("items", [])
    expected_channel = os.environ.get(
        "EXPECTED_CHANNEL_ID",
        data.get("channel", {}).get("id", DEFAULT_CHANNEL_ID))

    if args.dry_run:
        print(f"Fila: {args.queue} — {len(items)} item(ns), canal {expected_channel}")
        for item in items:
            validate_item(item, defaults)
            print(f"  [{item.get('status')}] {item['id']}: "
                  f"\"{item['title']}\" publishAt={item.get('publish_at')} "
                  f"drive={item['drive_file_id']} size={item.get('size_bytes')}")
        print(f"rclone: {'sim' if shutil.which('rclone') else 'não'} | "
              f"ffmpeg: {'sim' if shutil.which('ffmpeg') else 'não'}")
        print("DRY-RUN OK — fila válida, nada foi enviado.")
        return

    os.makedirs(args.workdir, exist_ok=True)
    creds = build_credentials()
    youtube = build("youtube", "v3", credentials=creds)
    assert_channel(youtube, expected_channel)

    if args.mode == "test":
        test_upload(youtube, args.workdir)
        return

    pending = [i for i in items if i.get("status") == "pending"]
    if not pending:
        print("Nada pendente na fila.")
        return
    todo = pending if args.mode == "all" else pending[:1]
    if len(todo) > MAX_PER_RUN:
        todo = todo[:MAX_PER_RUN]
    print(f"Modo {args.mode}: {len(todo)} vídeo(s) desta vez.")
    for item in todo:
        process_item(youtube, creds, item, defaults, folder_id, args.workdir)
        save_queue(args.queue, data)  # salva após cada sucesso
    print("Fila atualizada e salva.")


if __name__ == "__main__":
    main()
