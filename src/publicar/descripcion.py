"""Textos para publicar cada episodio en redes (título y descripción, en gallego).

La descripción incluye los créditos obligatorios de las fuentes (`docs/FUENTES.md`, regla j):
cita del IGN (mapa), aviso de la API del IGE (vacas y población) y atribución del icono de vaca
(Flaticon, autor surang).
"""

from __future__ import annotations

HASHTAGS = "#ConcellodeBatalla #Galicia #galego #concellos #vacas #mapa #batalla"

CREDITOS = (
    "Mapa: CC BY 4.0 ign.es · Vacas e poboación: IGE. Este produto emprega a API de datos do Instituto "
    "Galego de Estatística (IGE), pero non está certificado ou aprobado polo IGE. "
    "Icona de vaca: surang / Flaticon."
)

LIMITE_TITULO_YOUTUBE = 100


def limpiar(texto: str) -> str:
    """Quita las marcas que resaltan el nombre en la frase de portada."""
    return texto.replace("⟦", "").replace("⟧", "")


def titulo(episodio: int, gancho: str) -> str:
    """Título corto (YouTube admite 100 caracteres como máximo)."""
    t = f"{limpiar(gancho)} | Concello de Batalla Ep. {episodio}"
    if len(t) > LIMITE_TITULO_YOUTUBE:
        t = f"Concello de Batalla · Episodio {episodio}"
    return t


def descripcion(episodio: int, gancho: str, batallas: list[tuple[str, str, str]], quedan: int,
                campion: str | None = None) -> str:
    """`batallas`: (atacante, defensor, ganador) con los nombres de los dueños. `quedan`: dueños vivos."""
    lineas = [f"🐄⚔️ Concello de Batalla · Episodio {episodio}", limpiar(gancho), ""]
    for a, d, g in batallas:
        lineas.append(f"⚔️ {a} vs {d} → gaña {g}")
    lineas.append("")
    if campion:
        lineas.append(f"🏆 {campion} conquistou toda Galicia!")
    else:
        lineas.append(f"Quedan {quedan} bandos en pé. Quen conquistará Galicia? 👀")
    lineas += ["", HASHTAGS, "", CREDITOS]
    return "\n".join(lineas)
