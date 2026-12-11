"""Partie A - Redis : état temps réel du réseau.

On rejoue une journée de mesures demi-heure par demi-heure, comme si elles arrivaient
en direct des compteurs, et on maintient dans Redis :
  * la dernière mesure de chaque compteur            -> Hash       compteur:{id}
  * les alertes de surconsommation, gardées 24 h     -> String+TTL alerte:surconso:{id}:{HHMM}
  * le classement des plus gros consommateurs du jour -> Sorted Set top:conso:{AAAA-MM-JJ}
  * le nombre de coupures en cours par zone           -> compteur   coupures:en_cours:{zone}
"""
from __future__ import annotations

import json

import pandas as pd

from . import config

TTL_ALERTE = 24 * 3600
FACTEUR_SURCONSO = 3.0       # alerte si kWh > 3 x la consommation habituelle de la demi-heure


def connecter():
    import redis
    r = redis.Redis(host=config.REDIS_HOTE, port=config.REDIS_PORT, decode_responses=True)
    r.ping()
    return r


def rejouer_journee(r, mesures: pd.DataFrame, compteurs: pd.DataFrame, coupures: pd.DataFrame,
                    habituel: pd.Series, jour: str, arret: str | None = None) -> dict:
    """Rejoue les mesures du jour. `habituel` : kWh habituel indexé par (id_compteur, id_temps).

    `arret` (ex. '20:00') : on s'arrête à cette heure pour photographier l'état du réseau.
    """
    j = pd.Timestamp(jour)
    limite = j + pd.Timedelta(days=1) if arret is None else pd.Timestamp(f"{jour} {arret}")
    cle_top = f"top:conso:{j:%Y-%m-%d}"
    r.delete(cle_top)
    for k in r.scan_iter("coupures:en_cours:*"):
        r.delete(k)
    infos = compteurs.set_index("id_compteur")

    m = mesures[(mesures.horodatage >= j) & (mesures.horodatage < limite)].sort_values("horodatage")
    c = coupures[(coupures.debut < limite) & (coupures.fin > j)]
    evenements = ([(t, "debut", z) for t, z in zip(c.debut, c.code_zone)] +
                  [(t, "fin", z) for t, z in zip(c.fin, c.code_zone) if t < limite])
    evenements.sort()
    n_alertes = 0
    ie = 0
    for ts, bloc in m.groupby("horodatage", sort=True):
        pipe = r.pipeline(transaction=False)
        # événements réseau survenus avant cette demi-heure
        while ie < len(evenements) and evenements[ie][0] <= ts:
            t, typ, zone = evenements[ie]
            if typ == "debut" and t >= j:
                pipe.incr(f"coupures:en_cours:{zone}")
            elif typ == "debut":                     # coupure commencée la veille
                pipe.incr(f"coupures:en_cours:{zone}")
            else:
                pipe.decr(f"coupures:en_cours:{zone}")
            ie += 1
        id_temps = ts.hour * 2 + ts.minute // 30
        for id_c, kwh, tension in zip(bloc.id_compteur.astype(str), bloc.kwh, bloc.tension):
            if kwh < 0:                               # mesure invalide : ignorée en temps réel
                continue
            pipe.hset(f"compteur:{id_c}", mapping={
                "horodatage": f"{ts:%Y-%m-%d %H:%M}", "kwh": f"{kwh:.4f}",
                "tension": f"{tension:.1f}", "zone": infos.at[id_c, "code_zone"]})
            pipe.zincrby(cle_top, float(kwh), id_c)
            ref = habituel.get((id_c, id_temps))
            if ref is not None and ref > 0 and kwh > FACTEUR_SURCONSO * ref:
                pipe.set(f"alerte:surconso:{id_c}:{ts:%H%M}",
                         json.dumps({"kwh": round(float(kwh), 3), "habituel": round(float(ref), 3),
                                     "ratio": round(float(kwh / ref), 1), "horodatage": f"{ts}"}),
                         ex=TTL_ALERTE)
                n_alertes += 1
        pipe.execute()
    r.expire(cle_top, 7 * 24 * 3600)              # classement conservé une semaine
    return {"demi_heures": m.horodatage.nunique(), "mesures": len(m), "alertes": n_alertes}


def etat_reseau(r, jour: str, n: int = 10) -> dict:
    top = r.zrevrange(f"top:conso:{pd.Timestamp(jour):%Y-%m-%d}", 0, n - 1, withscores=True)
    coupures = {k.split(":")[-1]: int(r.get(k)) for k in r.scan_iter("coupures:en_cours:*")}
    alertes = sorted(r.scan_iter("alerte:surconso:*"))
    return {
        "top": pd.DataFrame(top, columns=["id_compteur", "kwh_jour"]).assign(
            rang=lambda d: range(1, len(d) + 1)),
        "coupures_en_cours": {z: v for z, v in sorted(coupures.items()) if v > 0},
        "alertes": pd.DataFrame([{"cle": k, "ttl_s": r.ttl(k), **json.loads(r.get(k))}
                                 for k in alertes[:50]]),
        "nb_alertes": len(alertes),
    }
