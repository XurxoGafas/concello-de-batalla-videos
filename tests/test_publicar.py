"""Tests de la publicación en redes (textos y llamadas a Buffer, sin red)."""

import json

import pytest

from src.motor.persistencia import leer_historial, nueva_partida
from src.publicar import buffer as B
from src.publicar import descripcion as D
from src.render import escenas as ES
from src.render import serie as SE
from src.render.mapa import MapaGalicia


def test_descripcion_lleva_batallas_y_creditos():
    t = D.descripcion(7, "Ollo con ⟦Ordes⟧!", [("Ordes", "Frades", "Ordes")], 250)
    assert "Episodio 7" in t and "Ollo con Ordes!" in t and "Ordes vs Frades → gaña Ordes" in t
    assert "ign.es" in t and "non está certificado ou aprobado polo IGE" in t and "surang / Flaticon" in t
    assert "⟦" not in t and "Quedan 250 bandos" in t


def test_titulo_cabe_en_youtube():
    assert len(D.titulo(31, "x" * 200)) <= 100
    assert D.titulo(3, "Ola ⟦Lugo⟧") == "Ola Lugo | Concello de Batalla Ep. 3"


def test_textos_del_episodio_real(tmp_path):
    m = ES.construir_episodio(nueva_partida(), "prueba-pub", MapaGalicia())
    r = dict(ruta_estado=tmp_path / "e.json", ruta_historial=tmp_path / "h.jsonl", carpeta_estados=tmp_path / "ep",
             ruta_resumen=tmp_path / "R.md", ruta_portadas=tmp_path / "p.jsonl")
    final = SE.registrar(nueva_partida(), "prueba-pub", m, **r)
    SE.guardar_textos(nueva_partida(), final, m.escenas[0].portada, tmp_path / "t.json", r["ruta_historial"])
    t = json.loads((tmp_path / "t.json").read_text())
    assert t["descripcion"].count(" vs ") == 3 and len(t["titulo"]) <= 100


def test_entrada_post_por_red():
    for s in B.SERVICIOS:
        e = B.entrada_post(s, "c1", "a1", "T", "texto")
        assert e["mode"] == "shareNow" and e["schedulingType"] == "automatic"
        assert e["assets"] == [{"video": {"id": "a1"}}] and s in e["metadata"]
    assert B.entrada_post("youtube", "c", "a", "T", "x")["metadata"]["youtube"]["privacy"] == "public"
    assert B.entrada_post("instagram", "c", "a", "T", "x")["metadata"]["instagram"]["type"] == "reel"


def test_publica_solo_lo_que_falta(tmp_path, monkeypatch):
    (tmp_path / "episodio_005.mp4").write_bytes(b"v")
    (tmp_path / "episodio_005.json").write_text(json.dumps({"titulo": "T", "descripcion": "D"}))
    pub = tmp_path / "pub.jsonl"
    monkeypatch.setattr(B, "RUTA_PUBLICADOS", pub)
    B.anotar(5, "tiktok", "p0", pub)
    monkeypatch.setattr(B, "organizacion", lambda k: "org")
    monkeypatch.setattr(B, "canales", lambda k, o: {s: {"id": s + "-id", "name": s} for s in ("tiktok", "instagram", "youtube")})
    monkeypatch.setattr(B, "subir_video", lambda k, o, r: "asset")
    llamadas = []
    monkeypatch.setattr(B, "gql", lambda k, q, v: llamadas.append(v["input"]["channelId"]) or {"createPost": {"post": {"id": "x"}}})
    assert B.publicar_episodio(5, "clave", tmp_path) == []
    assert llamadas == ["instagram-id", "youtube-id"]
    assert B.ya_publicados(5) == {"tiktok", "instagram", "youtube"}
    llamadas.clear()
    assert B.publicar_episodio(5, "clave", tmp_path) == [] and llamadas == []  # no repite


def test_sin_clave_no_publica(monkeypatch, capsys):
    monkeypatch.delenv("BUFFER_API_KEY", raising=False)
    monkeypatch.setattr("sys.argv", ["x", "3"])
    B.main()
    assert "no se publica nada" in capsys.readouterr().out
