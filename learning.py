"""
Aprendizaje persistente del agente.

Dos piezas:
  * Solver: calcula el valor esperado (EV) de pedir / plantarse / doblar / dividir
    a partir de un modelo de la mesa (proporción de cartas + reglas).
  * Memory: guarda lo observado en cada ronda, por sitio, y afina ese modelo:
    si el crupier pide o se planta con 17 blando y con qué frecuencia sale cada carta.

Aprender el *modelo* de la mesa necesita decenas o cientos de rondas. Aprender
solo de "gané / perdí con esta jugada" necesita millones, y con pocas manos
empeora al agente porque confunde suerte con acierto; por eso los resultados se
registran para informar, pero no cambian las jugadas.

Las cartas se representan por su valor: 2..10 (10, J, Q, K) y 11 (As).
"""
import json
import os
import re
import time
from collections import Counter
from functools import lru_cache

VALUES = tuple(range(2, 12))
FAIR = {v: (4 / 13 if v == 10 else 1 / 13) for v in VALUES}


def add_card(total, soft, v):
    total += v
    aces = int(soft) + (v == 11)
    while total > 21 and aces:
        total -= 10
        aces -= 1
    return total, aces > 0


def total_of(vals):
    t, s = 0, False
    for v in vals:
        t, s = add_card(t, s, v)
    return t, s


def tilt(probs, tc):
    """Ajusta las proporciones según el True Count Hi-Lo (bajas 2-6, altas 10-A)."""
    f = {v: 1 - tc / 40 if v <= 6 else 1 + tc / 40 if v >= 10 else 1 for v in VALUES}
    w = {v: probs[v] * f[v] for v in VALUES}
    s = sum(w.values())
    return {v: x / s for v, x in w.items()}


class Solver:
    """EV de cada acción, por unidad apostada, sabiendo que el crupier no tiene Blackjack."""

    def __init__(self, probs, h17=False, das=True):
        self.p, self.h17, self.das = probs, h17, das
        self.draw = lru_cache(None)(self._draw)
        self.dealer = lru_cache(None)(self._dealer)
        self.stand = lru_cache(None)(self._stand)
        self.hit = lru_cache(None)(self._hit)
        self.double = lru_cache(None)(self._double)
        self.split = lru_cache(None)(self._split)

    def _draw(self, t, s):
        """Distribución del total final del crupier (22 = se pasa)."""
        if t > 21:
            return {22: 1.0}
        if t > 17 or (t == 17 and not (s and self.h17)):
            return {t: 1.0}
        out = Counter()
        for v, p in self.p.items():
            for k, q in self.draw(*add_card(t, s, v)).items():
                out[k] += p * q
        return out

    def _dealer(self, up):
        # Con As o 10 a la vista, la oculta no completa Blackjack.
        bj = {11: 10, 10: 11}.get(up)
        norm = 1 - (self.p[bj] if bj else 0)
        out = Counter()
        for v, p in self.p.items():
            if v != bj:
                for k, q in self.draw(*add_card(up, up == 11, v)).items():
                    out[k] += p / norm * q
        return out

    def _stand(self, t, up):
        if t > 21:
            return -1.0
        return sum(q * (1 if k == 22 or t > k else 0 if t == k else -1)
                   for k, q in self.dealer(up).items())

    def _hit(self, t, s, up):
        ev = 0.0
        for v, p in self.p.items():
            t2, s2 = add_card(t, s, v)
            ev += p * (-1 if t2 > 21 else self.stand(t2, up) if t2 == 21
                       else max(self.stand(t2, up), self.hit(t2, s2, up)))
        return ev

    def _double(self, t, s, up):
        return 2 * sum(p * self.stand(add_card(t, s, v)[0], up) for v, p in self.p.items())

    def _split(self, card, up):
        ace = card == 11

        def after(v):
            t, s = add_card(card, ace, v)
            if ace or t == 21:  # Ases divididos: una sola carta
                return self.stand(t, up)
            return max(self.stand(t, up), self.hit(t, s, up),
                       self.double(t, s, up) if self.das else -9)
        vals = {v: after(v) for v in VALUES}
        one = sum(self.p[v] * vals[v] for v in VALUES)
        if not ace:  # volver a dividir una vez si sale otra igual
            one += self.p[card] * max(0, 2 * one - vals[card])
        return 2 * one

    def evs(self, vals, up, can_double=True, can_split=True):
        t, s = total_of(vals)
        out = {"S": self.stand(t, up), "H": self.hit(t, s, up)}
        if can_double and len(vals) == 2:
            out["D"] = self.double(t, s, up)
        if can_split and len(vals) == 2 and vals[0] == vals[1]:
            out["P"] = self.split(vals[0], up)
        return out


# --------------------------------------------------------------------------
# Memoria
# --------------------------------------------------------------------------
PRIOR_CARDS = 500     # peso (en cartas) de la suposición "mazo normal"
MIN_CARDS = 300       # antes de esto no se juzga el mazo
CHI2_LIMIT = 33.7     # chi² con 9 g.l.: p < 0,0001 de que el mazo sea normal
MIN_GAIN = 0.008      # solo se aparta de la tabla si el EV mejora más que esto


def soft17_evidence(dealer):
    """'H' si el crupier pidió con 17 blando, 'S' si se plantó, None si no se dio el caso."""
    for i in range(2, len(dealer) + 1):
        if total_of(dealer[:i]) == (17, True):
            return "H" if i < len(dealer) else "S"
    return None


def profile_name(url):
    host = re.sub(r"^[a-z]+://", "", url.lower()).split("/")[0]
    return re.sub(r"[^a-z0-9.-]", "_", host).strip(".") or "archivo-local"


class Memory:
    """Lo aprendido en una mesa. Un perfil por sitio: las reglas de uno no valen para otro."""

    def __init__(self, name="local", folder="memory", h17=False, das=True):
        self.name, self.folder, self.default_h17, self.das = name, folder, h17, das
        self.cards = Counter()
        self.soft17 = Counter()
        self.results = Counter()
        self.rounds, self.units = 0, 0.0
        self._solvers, self._cache, self._model = {}, {}, None
        if folder and os.path.exists(self.path):
            with open(self.path, encoding="utf-8") as f:
                d = json.load(f)
            self.cards.update({int(k): n for k, n in d["cards"].items()})
            self.soft17.update(d["soft17"])
            self.results.update(d["results"])
            self.rounds, self.units = d["rounds"], d["units"]

    @property
    def path(self):
        return os.path.join(self.folder, self.name + ".json")

    # --- modelo de la mesa ---
    @property
    def h17(self):
        h, s = self.soft17["H"], self.soft17["S"]
        return self.default_h17 if h == s else h > s

    def chi2(self):
        n = sum(self.cards.values())
        return sum((self.cards[v] - n * FAIR[v]) ** 2 / (n * FAIR[v]) for v in VALUES) if n else 0.0

    def odd_deck(self):
        return sum(self.cards.values()) >= MIN_CARDS and self.chi2() > CHI2_LIMIT

    def probs(self):
        if not self.odd_deck():
            return FAIR
        n = sum(self.cards.values()) + PRIOR_CARDS
        return {v: (self.cards[v] + PRIOR_CARDS * FAIR[v]) / n for v in VALUES}

    # --- decisión ---
    def choose(self, vals, up, can_double, can_split, tc, base):
        """Mejor acción según el modelo. `base(h17)` da la jugada de la tabla."""
        if self._model is None:
            self._model = (self.h17, self.probs())
            self._solvers, self._cache = {}, {}
        h17, probs = self._model
        tcb = max(-8, min(8, round(tc)))
        key = (tuple(sorted(vals)), up, can_double, can_split, tcb)
        if key not in self._cache:
            if tcb not in self._solvers:
                self._solvers[tcb] = Solver(tilt(probs, tcb), h17, self.das)
            ev = self._solvers[tcb].evs(vals, up, can_double, can_split)
            b, best = base(h17), max(ev, key=ev.get)
            self._cache[key] = best if ev[best] - ev[b] > MIN_GAIN else b
        return self._cache[key]

    # --- aprendizaje ---
    def learn(self, cards, dealer, dealer_played, results, units, extra=None, save=True):
        """Incorpora una ronda y devuelve la lista de cosas nuevas aprendidas (texto)."""
        h_before, odd_before = self.h17, self.odd_deck()
        self.cards.update(cards)
        ev = soft17_evidence(dealer) if dealer_played else None
        first = ev and not self.soft17
        if ev:
            self.soft17[ev] += 1
        self.results.update(results)
        self.rounds += 1
        self.units += units
        if self.h17 != h_before or self.odd_deck() or odd_before:
            self._model = None  # recalcular la estrategia
        news = []
        if first or self.h17 != h_before:
            news.append("el crupier " + ("PIDE" if self.h17 else "se PLANTA") + " con 17 blando")
        if self.odd_deck() and not odd_before:
            news.append("las cartas NO salen como en un mazo normal: o el juego usa otro mazo, "
                        "o los selectores leen mal alguna carta (compruébalo)")
        if save and self.folder:
            self.save()
            with open(os.path.join(self.folder, self.name + ".jsonl"), "a", encoding="utf-8") as f:
                f.write(json.dumps({"t": time.strftime("%Y-%m-%dT%H:%M:%S"), "dealer": dealer,
                                    "results": results, "units": units, **(extra or {})}) + "\n")
        return news

    def save(self):
        os.makedirs(self.folder, exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"rounds": self.rounds, "units": self.units, "results": self.results,
                       "soft17": self.soft17, "cards": {v: self.cards[v] for v in VALUES}}, f, indent=1)
        os.replace(tmp, self.path)  # nunca deja el archivo a medias

    def report(self):
        n = sum(self.cards.values())
        r = self.results
        h, s = self.soft17["H"], self.soft17["S"]
        rule = "pide (H17)" if self.h17 else "se planta (S17)"
        L = [f"=== MEMORIA '{self.name}' ===",
             f"Rondas aprendidas : {self.rounds}  (manos: {r['win'] + r['blackjack']} ganadas, "
             f"{r['loss']} perdidas, {r['push']} empates)",
             f"Resultado         : {self.units:+.1f} apuestas"
             + (f" ({100 * self.units / self.rounds:+.1f}% por ronda)" if self.rounds else ""),
             f"17 blando         : {rule}" + (f", visto {max(h, s)} de {h + s} veces" if h + s
                                              else ", supuesto: aún no se ha visto"),
             f"Mazo              : {n} cartas vistas; " + (
                 "ANORMAL, estrategia adaptada a lo observado" if self.odd_deck()
                 else "compatible con un mazo normal" if n >= MIN_CARDS
                 else f"faltan {MIN_CARDS - n} para poder juzgarlo")]
        if self.rounds and self.rounds < 10000:
            L.append(f"Nota: con {self.rounds} rondas el azar pesa ±{115 / self.rounds ** .5:.0f}% "
                     "en ese resultado; no mide si el agente juega mejor.")
        return "\n".join(L)
