"""Publicación automática en TikTok, Instagram (Reels) y YouTube (Shorts) a través de Buffer.

Buffer (plan gratuito: 3 canales + API) ya está auditado por las tres redes, así que lo que publica
sale en público; con las APIs oficiales sin auditar, TikTok y YouTube lo dejarían en privado.

Uso:
    python -m src.publicar.buffer --comprobar      # comprueba la clave y lista los canales conectados
    python -m src.publicar.buffer 32               # publica el episodio 32 en todos los canales

Necesita la variable `BUFFER_API_KEY` (Secret de GitHub o `.env`; nunca en el repositorio, regla g).
El vídeo y sus textos se leen de `output/episodios/episodio_NNN.mp4` y `episodio_NNN.json`.
Cada publicación hecha se anota en `data/partida/publicados.jsonl`, así que repetir el comando no
publica dos veces en la misma red.

Publicar en público directamente fue decisión explícita del usuario (2026-12-11, regla h).
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
CARPETA_VIDEOS = RAIZ / "output" / "episodios"
RUTA_PUBLICADOS = RAIZ / "data" / "partida" / "publicados.jsonl"
API = "https://api.buffer.com"
SUBIDAS = "https://uploads.buffer.com/uploads"
VARIABLE_CLAVE = "BUFFER_API_KEY"
SERVICIOS = ("tiktok", "instagram", "youtube")


class ErrorBuffer(RuntimeError):
    pass


def _peticion(url: str, clave: str, datos: bytes, cabeceras: dict, intentos: int = 3) -> dict:
    for i in range(intentos):
        req = urllib.request.Request(url, data=datos, method="POST",
                                     headers={"Authorization": f"Bearer {clave}", **cabeceras})
        try:
            with urllib.request.urlopen(req, timeout=300) as r:
                return json.loads(r.read().decode("utf-8") or "{}")
        except urllib.error.HTTPError as e:
            cuerpo = e.read().decode("utf-8", "replace")[:500]
            if e.code in (429, 500, 502, 503, 504) and i < intentos - 1:
                time.sleep(10 * (i + 1))
                continue
            raise ErrorBuffer(f"HTTP {e.code} en {url}: {cuerpo}") from None
        except urllib.error.URLError:
            if i < intentos - 1:
                time.sleep(10 * (i + 1))
                continue
            raise
    raise ErrorBuffer("sin respuesta")


def gql(clave: str, consulta: str, variables: dict | None = None) -> dict:
    r = _peticion(API, clave, json.dumps({"query": consulta, "variables": variables or {}}).encode(),
                  {"Content-Type": "application/json"})
    if r.get("errors"):
        raise ErrorBuffer(json.dumps(r["errors"], ensure_ascii=False)[:800])
    return r["data"]


def organizacion(clave: str) -> str:
    orgs = gql(clave, "query { account { organizations { id name } } }")["account"]["organizations"]
    if not orgs:
        raise ErrorBuffer("La cuenta de Buffer no tiene ninguna organización")
    return orgs[0]["id"]


def canales(clave: str, org: str) -> dict[str, dict]:
    """Canales conectados, por servicio (tiktok/instagram/youtube...)."""
    datos = gql(clave, "query($o: OrganizationId!) { channels(input: {organizationId: $o}) { id service name } }",
                {"o": org})
    return {c["service"]: c for c in datos["channels"]}


def subir_video(clave: str, org: str, ruta: Path) -> str:
    """Sube el archivo a Buffer (protocolo tus, una sola petición) y devuelve el id del asset."""
    b64 = lambda s: base64.b64encode(s.encode()).decode()
    datos = ruta.read_bytes()
    r = _peticion(SUBIDAS, clave, datos, {
        "Tus-Resumable": "1.0.0",
        "Content-Type": "application/offset+octet-stream",
        "Upload-Length": str(len(datos)),
        "Upload-Metadata": f"filename {b64(ruta.name)},organizationId {b64(org)}",
    })
    asset = r["id"]
    espera = 5
    while r.get("status", "ready") == "processing":
        time.sleep(espera)
        espera = min(espera * 2, 60)
        nodos = gql(clave, f"query {{ assets(input: {{organizationId: {json.dumps(org)}, ids: [{json.dumps(asset)}]}})"
                           " { edges { node { id status } } } }")["assets"]["edges"]
        r = nodos[0]["node"] if nodos else {"status": "processing"}
    if r.get("status") == "failed":
        raise ErrorBuffer(f"Buffer no pudo procesar el vídeo {ruta.name}")
    return asset


def entrada_post(servicio: str, canal: str, asset: str, titulo: str, texto: str) -> dict:
    """Entrada de `createPost` para un canal: publicar ya, en automático, como vídeo corto."""
    metadatos = {
        "tiktok": {"tiktok": {"title": titulo[:90]}},
        "instagram": {"instagram": {"type": "reel", "shouldShareToFeed": True}},
        "youtube": {"youtube": {"title": titulo[:100], "type": "short", "privacy": "public",
                                "madeForKids": False, "notifySubscribers": True}},
    }[servicio]
    return {"channelId": canal, "text": texto, "mode": "shareNow", "schedulingType": "automatic",
            "needsApproval": False, "assets": [{"video": {"id": asset}}], "metadata": metadatos}


CREAR_POST = """mutation($input: CreatePostInput!) {
  createPost(input: $input) {
    ... on PostActionSuccess { post { id } }
    ... on MutationError { message }
  }
}"""


def ya_publicados(episodio: int, ruta: Path | None = None) -> set[str]:
    ruta = ruta or RUTA_PUBLICADOS
    if not ruta.exists():
        return set()
    filas = [json.loads(l) for l in ruta.read_text(encoding="utf-8").splitlines() if l.strip()]
    return {f["servicio"] for f in filas if f["episodio"] == episodio}


def anotar(episodio: int, servicio: str, post_id: str, ruta: Path | None = None) -> None:
    ruta = ruta or RUTA_PUBLICADOS
    ruta.parent.mkdir(parents=True, exist_ok=True)
    with ruta.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"episodio": episodio, "servicio": servicio, "post": post_id,
                            "fecha": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}, ensure_ascii=False) + "\n")


def publicar_episodio(episodio: int, clave: str, carpeta: Path = CARPETA_VIDEOS) -> list[str]:
    """Publica el episodio en las redes que falten. Devuelve la lista de errores (vacía si todo fue bien)."""
    base = carpeta / f"episodio_{episodio:03d}"
    video, textos = base.with_suffix(".mp4"), base.with_suffix(".json")
    if not video.exists() or not textos.exists():
        return [f"No están {video.name} y {textos.name}"]
    t = json.loads(textos.read_text(encoding="utf-8"))
    pendientes = [s for s in SERVICIOS if s not in ya_publicados(episodio)]
    if not pendientes:
        print(f"Episodio {episodio}: ya publicado en todas las redes")
        return []
    org = organizacion(clave)
    disponibles = canales(clave, org)
    errores = [f"No hay canal de {s} conectado en Buffer" for s in pendientes if s not in disponibles]
    pendientes = [s for s in pendientes if s in disponibles]
    if not pendientes:
        return errores
    asset = subir_video(clave, org, video)
    for s in pendientes:
        try:
            r = gql(clave, CREAR_POST, {"input": entrada_post(s, disponibles[s]["id"], asset, t["titulo"],
                                                               t["descripcion"])})["createPost"]
        except ErrorBuffer as e:
            errores.append(f"{s}: {e}")
            continue
        if "post" in r:
            anotar(episodio, s, r["post"]["id"])
            print(f"Episodio {episodio}: publicado en {s} ({disponibles[s]['name']})")
        else:
            errores.append(f"{s}: {r.get('message')}")
    return errores


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("episodios", nargs="*", type=int, help="números de episodio a publicar")
    ap.add_argument("--comprobar", action="store_true", help="solo comprobar la clave y listar canales")
    a = ap.parse_args()
    clave = os.environ.get(VARIABLE_CLAVE, "").strip()
    if not clave:
        print(f"Sin {VARIABLE_CLAVE}: no se publica nada (los vídeos quedan en el borrador de GitHub)")
        return
    if a.comprobar:
        org = organizacion(clave)
        for s, c in canales(clave, org).items():
            print(f"{s}: {c['name']}")
        return
    errores = []
    for n in a.episodios:
        errores += publicar_episodio(n, clave)
    for e in errores:
        print("ERROR:", e, file=sys.stderr)
    sys.exit(1 if errores else 0)


if __name__ == "__main__":
    main()
