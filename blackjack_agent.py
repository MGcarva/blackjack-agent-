#!/usr/bin/env python3
"""
Blackjack: motor local + agente de Estrategia Básica + modo online asistido.

Modos:
  python blackjack_agent.py step                      # partida paso a paso (tú eliges la apuesta)
  python blackjack_agent.py sim -n 10000 --bet 10     # simulación rápida
  python blackjack_agent.py online --config site.json # agente que juega TUS manos en una URL

Reglas del motor: 6 mazos, crupier se planta en 17 blando (S17), BJ paga 3:2,
Hit/Stand/Double (cualquier 2 cartas, también tras split)/Split (hasta 4 manos,
Ases sin re-dividir y con una sola carta). Sin rendición ni seguro.

IMPORTANTE (modo online): el agente NUNCA apuesta solo. Antes de cada mano
pregunta por consola el monto y espera tu confirmación. Solo ejecuta las
decisiones de juego (pedir/plantarse/doblar/dividir) con la estrategia básica.
Revisa los términos de uso del sitio: muchos prohíben automatización.
"""
import argparse
import json
import random
import re
import sys
from collections import Counter
from dataclasses import dataclass, field

# --------------------------------------------------------------------------
# Estrategia básica (S17, 4-8 mazos, DAS). Columnas: crupier 2..9,10,A
# --------------------------------------------------------------------------
UP = ["2", "3", "4", "5", "6", "7", "8", "9", "10", "A"]


def _row(s):
    s = s.split()
    assert len(s) == 10, s
    return dict(zip(UP, s))


HARD = {
    17: _row("S S S S S S S S S S"),
    16: _row("S S S S S H H H H H"),
    15: _row("S S S S S H H H H H"),
    14: _row("S S S S S H H H H H"),
    13: _row("S S S S S H H H H H"),
    12: _row("H H S S S H H H H H"),
    11: _row("D D D D D D D D D D"),
    10: _row("D D D D D D D D H H"),
    9: _row("H D D D D H H H H H"),
    8: _row("H H H H H H H H H H"),
}
SOFT = {  # total blando (A,9 = 20 ...)
    20: _row("S S S S S S S S S S"),
    19: _row("S S S S Ds S S S S S"),
    18: _row("Ds Ds Ds Ds Ds S S H H H"),
    17: _row("H D D D D H H H H H"),
    16: _row("H H D D D H H H H H"),
    15: _row("H H D D D H H H H H"),
    14: _row("H H H D D H H H H H"),
    13: _row("H H H D D H H H H H"),
}
PAIRS = {  # valor de cada carta (A=11, figuras=10)
    11: _row("P P P P P P P P P P"),
    10: _row("S S S S S S S S S S"),
    9: _row("P P P P P S P P S S"),
    8: _row("P P P P P P P P P P"),
    7: _row("P P P P P P H H H H"),
    6: _row("P P P P P H H H H H"),
    5: _row("D D D D D D D D H H"),
    4: _row("H H H P P H H H H H"),
    3: _row("P P P P P P H H H H"),
    2: _row("P P P P P P H H H H"),
}

RANK_VALUE = {"A": 11, "2": 2, "3": 3, "4": 4, "5": 5, "6": 6, "7": 7, "8": 8, "9": 9,
              "10": 10, "J": 10, "Q": 10, "K": 10}
HILO = {**{r: 1 for r in "2 3 4 5 6".split()}, **{r: 0 for r in "7 8 9".split()},
        **{r: -1 for r in "10 J Q K A".split()}}


def card_val(c):
    return RANK_VALUE[c]


def hand_total(cards):
    """(total, es_blando)"""
    t = sum(card_val(c) for c in cards)
    aces = sum(1 for c in cards if c == "A")
    while t > 21 and aces:
        t -= 10
        aces -= 1
    return t, aces > 0


def up_key(card):
    return "A" if card == "A" else str(card_val(card))


def basic_strategy(cards, dealer_up, can_double=True, can_split=True):
    """Devuelve 'H','S','D' o 'P'."""
    up = up_key(dealer_up)
    total, soft = hand_total(cards)
    act = None
    if len(cards) == 2 and card_val(cards[0]) == card_val(cards[1]) and can_split:
        act = PAIRS[card_val(cards[0])][up]
        if act == "D":  # 5,5 -> tratar como duro 10
            act = HARD[10][up]
    if act is None:
        if soft and total <= 20:
            act = SOFT[max(13, total)][up] if total >= 13 else "H"
        else:
            act = HARD[17 if total >= 17 else max(8, total)][up]
    if act == "P" and not can_split:
        act = HARD[17 if total >= 17 else max(8, total)][up] if not soft else SOFT.get(total, HARD[17])[up]
    if act == "D":
        act = "D" if can_double else "H"
    if act == "Ds":
        act = "D" if can_double else "S"
    return act


# --------------------------------------------------------------------------
# Motor
# --------------------------------------------------------------------------
# --------------------------------------------------------------------------
# Aprendizaje: desviaciones de la estrategia básica según el True Count
# --------------------------------------------------------------------------
import math


def state_key(cards, up, tc):
    t, soft = hand_total(cards)
    tcb = max(-4, min(4, math.floor(tc)))
    return f"{'s' if soft else 'h'}{t}|{up_key(up)}|{tcb}"


def policy_action(cards, up, can_d, can_s, tc, overrides):
    base = basic_strategy(cards, up, can_d, can_s)
    if overrides and base != "P":
        a = overrides.get(state_key(cards, up, tc))
        if a and (a != "D" or can_d):
            return a
    return base


def make_decider(overrides):
    if not overrides:
        return None
    return lambda c, u, d, sp, tc, h: policy_action(c, u, d, sp, tc, overrides)


def load_policy(path):
    if not path:
        return None
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)["overrides"]
    except FileNotFoundError:
        sys.exit(f"No existe la política {path}. Créala con: python blackjack_agent.py learn")


def base_for_key(key):
    """Acción de estrategia básica (con doble permitido) para un estado hard/soft|crupier|tc."""
    st, up, _ = key.split("|")
    kind, t = st[0], int(st[1:])
    if kind == "s":
        if not 13 <= t <= 20:
            return None
        cards = ["A", str(t - 11)]
    else:
        if t < 9 or t > 20:
            return None
        cards = ["2", str(t - 2)] if t <= 11 else ["10", str(t - 10)]
    return basic_strategy(cards, up if up != "A" else "A", True, False)


class Learner:
    """Aprende por Monte Carlo el valor medio de H/S/D en cada (mano, crupier, TC)."""

    def __init__(self, eps=0.1, seed=None, warm=5):
        self.Q, self.eps, self.warm = {}, eps, warm
        self.rng = random.Random(seed)

    def decide(self, cards, up, can_d, can_s, tc, h):
        base = basic_strategy(cards, up, can_d, can_s)
        if base == "P":
            return "P"
        q = self.Q.setdefault(state_key(cards, up, tc), {})
        acts = ["H", "S"] + (["D"] if can_d else [])
        untried = [x for x in acts if q.get(x, [0])[0] < self.warm]
        if untried:
            return self.rng.choice(untried)
        if not h.explored and self.rng.random() < self.eps:
            h.explored = True
            return self.rng.choice(acts)
        return max(acts, key=lambda x: q[x][1] / q[x][0])

    def update(self, decisions, units):
        for key, a in decisions:
            e = self.Q.setdefault(key, {}).setdefault(a, [0, 0.0, 0.0])
            e[0] += 1
            e[1] += units
            e[2] += units * units

    def overrides(self, min_n=100, zmin=3.0):
        out = {}
        for key, q in self.Q.items():
            base = base_for_key(key)
            if base not in q or q[base][0] < min_n:
                continue

            def stats(a):
                n, sm, sq = q[a]
                m = sm / n
                return m, max(sq / n - m * m, 1e-9) / n, n
            mb, vb, _ = stats(base)
            best, bz = None, zmin
            for a in q:
                if a == base or q[a][0] < min_n:
                    continue
                m, v, _ = stats(a)
                z = (m - mb) / math.sqrt(v + vb)
                if z >= bz:
                    best, bz = a, z
            if best:
                out[key] = {"action": best, "base": base, "gain": stats(best)[0] - mb, "z": bz,
                            "n": q[best][0]}
        return out


def evaluate(n, seed, decks, decider):
    """EV por unidad apostada (apuesta fija = 1) y error estándar, más EV por True Count."""
    g = Game(1e12, decks, seed, True)
    g.decider = decider
    s = s2 = 0.0
    tcs = {}
    for _ in range(n):
        k = max(-3, min(3, math.floor(g.shoe.true_count())))
        b = g.bankroll
        g.play_round(1)
        d = g.bankroll - b
        s += d
        s2 += d * d
        a = tcs.setdefault(k, [0, 0.0])
        a[0] += 1
        a[1] += d
    m = s / n
    return m, math.sqrt(max(s2 / n - m * m, 0) / n), tcs


def suggest_units(tc):
    """Rampa de apuesta SUGERIDA (solo informativa; la apuesta la decides tú)."""
    return 1 if tc < 2 else min(8, math.floor(tc))


def mode_learn(a):
    L = Learner(a.eps, a.seed)
    g = Game(1e12, a.decks, a.seed, True)
    g.decider, g.on_result = L.decide, L.update
    per = a.n // a.epochs
    print(f"Entrenando {a.n:,} manos en {a.epochs} épocas (exploración {a.eps:.0%})...")
    for e in range(1, a.epochs + 1):
        for _ in range(per):
            g.play_round(1)
        ov = L.overrides(a.min_n, a.zmin)
        print(f"  época {e}/{a.epochs}: {e*per:>9,} manos | estados vistos {len(L.Q):>5} | "
              f"desviaciones significativas encontradas: {len(ov)}")
    ov = L.overrides(a.min_n, a.zmin)
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump({"overrides": {k: v["action"] for k, v in ov.items()}, "detail": ov}, f, indent=1)
    print(f"\nPolítica guardada en {a.out} ({len(ov)} desviaciones).")
    names = {"H": "PEDIR", "S": "PLANTARSE", "D": "DOBLAR"}
    for k, v in sorted(ov.items(), key=lambda kv: -kv[1]["gain"])[:25]:
        st, up, tcb = k.split("|")
        print(f"  {'blanda' if st[0]=='s' else 'dura  '} {st[1:]:>2} vs {up:>2} con TC {int(tcb):+d}: "
              f"{names[v['base']]} -> {names[v['action']]}  (+{v['gain']:.3f} u/mano, z={v['z']:.1f}, n={v['n']})")
    print(f"\nValidando con {a.eval:,} manos NUEVAS cada una (semillas distintas)...")
    m0, e0, t0 = evaluate(a.eval, (a.seed or 0) + 101, a.decks, None)
    m1, e1, t1 = evaluate(a.eval, (a.seed or 0) + 202, a.decks, make_decider({k: v["action"] for k, v in ov.items()}))
    print(f"  Estrategia básica : EV {m0*100:+.3f}% ± {e0*100:.3f}%")
    print(f"  Agente aprendido  : EV {m1*100:+.3f}% ± {e1*100:.3f}%")
    diff, se = m1 - m0, math.hypot(e0, e1)
    print(f"  Diferencia        : {diff*100:+.3f}% ± {se*100:.3f}%  "
          f"({'mejora estadísticamente clara' if diff/se > 2 else 'dentro del ruido: no se puede afirmar mejora'})")
    print("\nEV por True Count (agente aprendido, apuesta fija) y apuesta SUGERIDA:")
    for k in sorted(t1):
        c, sm = t1[k]
        print(f"  TC {k:+d}{'+' if k==3 else ' '}: {c:7d} manos, EV {sm/c*100:+6.2f}%  -> sugerencia {suggest_units(k)} unidad(es)")
    print("Para usarla: --policy", a.out)



class Shoe:
    def __init__(self, decks=6, penetration=0.75, rng=None):
        self.decks, self.pen = decks, penetration
        self.rng = rng or random.Random()
        self.running = 0
        self._reshuffle()

    def _reshuffle(self):
        ranks = ["A", "2", "3", "4", "5", "6", "7", "8", "9", "10", "J", "Q", "K"]
        self.cards = ranks * 4 * self.decks
        self.rng.shuffle(self.cards)
        self.total = len(self.cards)
        self.running = 0
        self.reshuffled = True

    def need_shuffle(self):
        return len(self.cards) < self.total * (1 - self.pen)

    def draw(self, visible=True):
        c = self.cards.pop()
        if visible:
            self.running += HILO[c]
        return c

    def true_count(self):
        return self.running / max(len(self.cards) / 52, 0.25)


@dataclass
class Hand:
    cards: list = field(default_factory=list)
    bet: float = 0
    doubled: bool = False
    from_split: bool = False
    split_aces: bool = False
    done: bool = False
    decisions: list = field(default_factory=list)
    explored: bool = False


class Game:
    def __init__(self, bankroll=1000, decks=6, seed=None, counting=False, verbose=False):
        self.bankroll = bankroll
        self.shoe = Shoe(decks, rng=random.Random(seed))
        self.counting = counting
        self.verbose = verbose
        self.decider = None      # f(cards, up, can_d, can_s, tc, hand) -> acción
        self.on_result = None    # f(decisiones, unidades_netas) -> None

    def log(self, *a):
        if self.verbose:
            print(*a)

    def play_round(self, bet):
        """Juega una ronda completa; devuelve lista de resultados [(res, neto)]."""
        sh = self.shoe
        if sh.need_shuffle():
            sh._reshuffle()
            self.log("  -- barajando --")
        self.bankroll -= bet
        p = Hand([sh.draw()], bet)
        d_up = sh.draw()
        p.cards.append(sh.draw())
        d_hole = sh.draw(visible=False)
        dealer = [d_up, d_hole]
        self.log(f"  Crupier: {d_up} [?]   Tú: {p.cards} ({hand_total(p.cards)[0]})")
        if self.counting:
            self.log(f"  Conteo: RC={sh.running} TC={sh.true_count():.1f}")

        p_bj = hand_total(p.cards)[0] == 21
        d_bj = hand_total(dealer)[0] == 21
        if p_bj or d_bj:
            sh.running += HILO[d_hole]
            self.log(f"  Crupier: {dealer}")
            if p_bj and d_bj:
                self.bankroll += bet
                return [("push", 0)]
            if p_bj:
                self.bankroll += bet * 2.5
                self.log("  ¡Blackjack!")
                return [("blackjack", bet * 1.5)]
            self.log("  Crupier tiene Blackjack")
            return [("loss", -bet)]

        hands = [p]
        i = 0
        while i < len(hands):
            h = hands[i]
            if h.from_split:
                h.cards.append(sh.draw())
                if h.split_aces:
                    h.done = True
            while not h.done:
                tot, _ = hand_total(h.cards)
                if tot >= 21:
                    break
                can_dbl = len(h.cards) == 2 and self.bankroll >= h.bet
                can_spl = (len(h.cards) == 2 and len(hands) < 4 and not h.split_aces
                           and card_val(h.cards[0]) == card_val(h.cards[1])
                           and self.bankroll >= h.bet)
                tc_now = sh.true_count()
                a = (self.decider(h.cards, d_up, can_dbl, can_spl, tc_now, h) if self.decider
                     else basic_strategy(h.cards, d_up, can_dbl, can_spl))
                if self.on_result is not None and a in ("H", "S", "D"):
                    h.decisions.append((state_key(h.cards, d_up, tc_now), a))
                self.log(f"  Mano {i+1} {h.cards} ({tot}) vs {d_up} -> {a}")
                if a == "H":
                    h.cards.append(sh.draw())
                elif a == "S":
                    break
                elif a == "D":
                    self.bankroll -= h.bet
                    h.bet *= 2
                    h.doubled = True
                    h.cards.append(sh.draw())
                    break
                elif a == "P":
                    self.bankroll -= h.bet
                    c2 = h.cards.pop()
                    aces = c2 == "A"
                    h.from_split = True
                    h.split_aces = aces
                    nh = Hand([c2], h.bet, from_split=True, split_aces=aces)
                    hands.insert(i + 1, nh)
                    h.cards.append(sh.draw())
                    if aces:
                        h.done = True
            i += 1

        sh.running += HILO[d_hole]
        live = any(hand_total(h.cards)[0] <= 21 for h in hands)
        if live:
            while True:
                t, soft = hand_total(dealer)
                if t >= 17:  # S17: se planta en 17 duro y blando
                    break
                dealer.append(sh.draw())
        dt = hand_total(dealer)[0]
        self.log(f"  Crupier: {dealer} ({dt})")

        out = []
        for h in hands:
            pt = hand_total(h.cards)[0]
            if pt > 21:
                res, net = "loss", -h.bet
            elif dt > 21 or pt > dt:
                res, net = "win", h.bet
            elif pt == dt:
                res, net = "push", 0
            else:
                res, net = "loss", -h.bet
            self.bankroll += h.bet + net
            if self.on_result is not None and h.decisions:
                self.on_result(h.decisions, net / bet)
            self.log(f"  Mano {pt}: {res} ({net:+.2f})")
            out.append((res, net))
        return out


# --------------------------------------------------------------------------
# Simulación y estadísticas
# --------------------------------------------------------------------------
def simulate(n, bet, bankroll, decks, seed, counting, decider=None):
    g = Game(bankroll, decks, seed, counting)
    g.decider = decider
    stats = Counter()
    wagered = 0.0
    curve = [bankroll]
    tc_stats = {}
    for _ in range(n):
        if g.bankroll < bet:
            print("Saldo insuficiente; fin de la simulación.")
            break
        tc = round(g.shoe.true_count()) if counting else 0
        before = g.bankroll
        res = g.play_round(bet)
        stats["rounds"] += 1
        for r, net in res:
            stats[r] += 1
        net_round = g.bankroll - before
        wagered += bet
        if counting:
            k = max(-3, min(3, tc))
            a = tc_stats.setdefault(k, [0, 0.0])
            a[0] += 1
            a[1] += net_round
        curve.append(g.bankroll)
    return g, stats, wagered, curve, tc_stats


def print_summary(g, stats, wagered, start, curve, tc_stats):
    hands = stats["win"] + stats["loss"] + stats["push"] + stats["blackjack"]
    n = max(stats["rounds"], 1)
    net = g.bankroll - start
    print("\n=== RESUMEN ===")
    print(f"Rondas jugadas : {stats['rounds']}  (manos totales con splits: {hands})")
    print(f"Victorias      : {stats['win'] + stats['blackjack']} "
          f"({100*(stats['win']+stats['blackjack'])/max(hands,1):.1f}%)  de ellas BJ: {stats['blackjack']}")
    print(f"Derrotas       : {stats['loss']} ({100*stats['loss']/max(hands,1):.1f}%)")
    print(f"Empates        : {stats['push']} ({100*stats['push']/max(hands,1):.1f}%)")
    print(f"Saldo          : {start:.2f} -> {g.bankroll:.2f}  (neto {net:+.2f})")
    print(f"Mín/Máx saldo  : {min(curve):.2f} / {max(curve):.2f}")
    if wagered:
        ev = net / wagered
        print(f"EV observado   : {ev*100:+.2f}% por unidad apostada ({net/n:+.3f} por ronda)")
        print("EV teórico     : ~ -0.4% a -0.5% (estrategia básica, 6 mazos, S17, BJ 3:2)")
    if len(curve) > 1:
        step = max(len(curve) // 10, 1)
        print("Evolución      :", " ".join(f"{c:.0f}" for c in curve[::step]))
    if tc_stats:
        print("\nEV por True Count (solo estadístico, apuesta fija):")
        for k in sorted(tc_stats):
            cnt, s = tc_stats[k]
            lab = f"{k:+d}" + ("+" if k == 3 else "-" if k == -3 else " ")
            print(f"  TC {lab}: {cnt:6d} rondas, EV {s/cnt:+.3f} por ronda")


def ask_float(prompt, default=None):
    while True:
        s = input(prompt).strip()
        if not s and default is not None:
            return default
        try:
            v = float(s)
            if v > 0:
                return v
        except ValueError:
            pass
        print("Valor inválido.")


def mode_step(a):
    g = Game(a.bankroll, a.decks, a.seed, a.counting, verbose=True)
    g.decider = make_decider(load_policy(a.policy))
    start = g.bankroll
    stats, curve, wagered = Counter(), [g.bankroll], 0.0
    print(f"Saldo inicial: {g.bankroll}. Escribe 'q' para salir.")
    while g.bankroll > 0:
        s = input(f"\nApuesta (saldo {g.bankroll:.2f}) [{a.bet}]: ").strip().lower()
        if s == "q":
            break
        try:
            bet = float(s) if s else a.bet
        except ValueError:
            print("Valor inválido.")
            continue
        if bet <= 0 or bet > g.bankroll:
            print("Apuesta fuera de rango.")
            continue
        for r, _ in g.play_round(bet):
            stats[r] += 1
        stats["rounds"] += 1
        wagered += bet
        curve.append(g.bankroll)
    print_summary(g, stats, wagered, start, curve, {})


def mode_sim(a):
    g, stats, wagered, curve, tc = simulate(a.n, a.bet, a.bankroll, a.decks, a.seed, a.counting, make_decider(load_policy(a.policy)))
    print_summary(g, stats, wagered, a.bankroll, curve, tc)


# --------------------------------------------------------------------------
# Modo online (Playwright). Todo lo específico del sitio va en el JSON.
# --------------------------------------------------------------------------
EXAMPLE_CONFIG = {
    "url": "https://TU-SITIO/blackjack",
    "headless": False,
    "user_data_dir": "./browser_profile",
    "selectors": {
        "bet_input": "input.bet",
        "deal_button": "button.deal",
        "dealer_cards": ".dealer .card",
        "player_hands": ".player .hand",
        "hand_cards": ".card",
        "active_hand": ".player .hand.active",
        "hit": "button.hit",
        "stand": "button.stand",
        "double": "button.double",
        "split": "button.split",
        "round_over": ".result, .round-over",
    },
    "card_source": "text",
    "poll_seconds": 0.5,
    "action_timeout_seconds": 60,
    "max_bet": 100,
    "decks": 6,
    "action_delay_seconds": [0.8, 1.8],
    "_notas": "card_source: text | aria-label | alt | title | class. "
              "Las cartas deben resolverse a A,2-10,J,Q,K."
}


def parse_rank(raw):
    if not raw:
        return None
    raw = raw.strip().upper()
    m = re.search(r"\b(10|[2-9]|A|J|Q|K)\b", raw) or re.search(r"(10|[2-9]|A|J|Q|K)", raw)
    if m:
        return m.group(1)
    for w, r in (("ACE", "A"), ("KING", "K"), ("QUEEN", "Q"), ("JACK", "J"), ("TEN", "10")):
        if w in raw:
            return r
    return None


def mode_online(a):
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        sys.exit("Falta Playwright: pip install playwright && playwright install chromium")
    import time
    cfg = json.load(open(a.config, encoding="utf-8"))
    if a.url:
        cfg["url"] = a.url
    S = cfg["selectors"]
    src = cfg.get("card_source", "text")
    poll = cfg.get("poll_seconds", 0.5)
    tmo = cfg.get("action_timeout_seconds", 60)
    max_bet = cfg.get("max_bet", 100)
    dmin, dmax = cfg.get("action_delay_seconds", [0.8, 1.8])

    def read_card(el):
        if src == "text":
            v = el.inner_text()
        elif src == "class":
            v = el.get_attribute("class")
        else:
            v = el.get_attribute(src)
        return parse_rank(v)

    def read_cards(loc):
        out = []
        for i in range(loc.count()):
            r = read_card(loc.nth(i))
            if r:
                out.append(r)
        return out

    decks = cfg.get("decks", 6)
    overrides = load_policy(a.policy)
    counted = set()          # (ronda, zona, índice) ya contados
    cnt = {"rc": 0, "seen": 0, "round": 0}

    def scan(page):
        """Cuenta (Hi-Lo) toda carta visible nueva: crupier y todas las manos."""
        zones = [("d", page.locator(S["dealer_cards"]))]
        hands = page.locator(S["player_hands"])
        for h in range(hands.count()):
            zones.append((f"h{h}", hands.nth(h).locator(S["hand_cards"])))
        for z, loc in zones:
            for i in range(loc.count()):
                k = (cnt["round"], z, i)
                if k in counted:
                    continue
                r = read_card(loc.nth(i))
                if r:
                    counted.add(k)
                    cnt["rc"] += HILO[r]
                    cnt["seen"] += 1

    def count_line():
        left = max(decks * 52 - cnt["seen"], 13) / 52
        return (f"Conteo Hi-Lo: RC={cnt['rc']:+d}  TC={cnt['rc']/left:+.1f}  "
                f"(cartas vistas {cnt['seen']}, ~{left:.1f} mazos restantes)")

    with sync_playwright() as pw:
        ctx = pw.chromium.launch_persistent_context(cfg.get("user_data_dir", "./browser_profile"),
                                                    headless=cfg.get("headless", False))
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto(cfg["url"])
        print("\nInicia sesión / abre la mesa en el navegador. Cuando estés listo, vuelve aquí.")
        input("ENTER para continuar... ")

        rounds = 0
        while True:
            # --- APUESTA: siempre la decides tú -------------------------------
            print("\n" + count_line())
            s = input(f"Apuesta para la ronda {rounds+1} (número, 'r' = barajaron/reiniciar conteo, 'q' salir): ").strip().lower()
            if s == "q":
                break
            if s == "r":
                cnt["rc"] = cnt["seen"] = 0
                print("Conteo reiniciado.")
                continue
            try:
                bet = float(s)
            except ValueError:
                print("Valor inválido.")
                continue
            if bet <= 0 or bet > max_bet:
                print(f"Fuera de rango (max_bet={max_bet} en tu config).")
                continue
            if input(f"¿Confirmas apostar {bet}? (s/N): ").strip().lower() != "s":
                continue
            if S.get("bet_input"):
                page.fill(S["bet_input"], str(bet))
            page.click(S["deal_button"])
            rounds += 1
            cnt["round"] += 1

            # --- JUEGO: decisiones de estrategia básica -----------------------
            t0 = time.time()
            last_state = None
            while time.time() - t0 < tmo:
                time.sleep(poll)
                scan(page)
                if S.get("round_over") and page.locator(S["round_over"]).count() > 0 \
                        and page.locator(S["round_over"]).first.is_visible():
                    scan(page)
                    print("Ronda terminada:", page.locator(S["round_over"]).first.inner_text()[:120])
                    break
                dealer = read_cards(page.locator(S["dealer_cards"]))
                hand_loc = page.locator(S.get("active_hand") or S["player_hands"]).first
                if hand_loc.count() == 0 or not dealer:
                    continue
                mine = read_cards(hand_loc.locator(S["hand_cards"]))
                if len(mine) < 2:
                    continue
                state = (tuple(dealer), tuple(mine))
                if state == last_state:
                    continue
                if hand_total(mine)[0] >= 21:
                    last_state = state
                    continue
                can_d = S.get("double") and page.locator(S["double"]).count() > 0 \
                    and page.locator(S["double"]).first.is_enabled()
                can_s = S.get("split") and page.locator(S["split"]).count() > 0 \
                    and page.locator(S["split"]).first.is_enabled()
                tc_live = cnt["rc"] / (max(decks * 52 - cnt["seen"], 13) / 52)
                act = policy_action(mine, dealer[0], bool(can_d), bool(can_s), tc_live, overrides)
                key = {"H": "hit", "S": "stand", "D": "double", "P": "split"}[act]
                print(f"Crupier {dealer[0]} | Tú {mine} ({hand_total(mine)[0]}) -> {key.upper()}   [RC {cnt['rc']:+d}]")
                time.sleep(random.uniform(dmin, dmax))
                if a.advice_only:
                    input("  (modo consejo) haz la jugada tú y pulsa ENTER... ")
                else:
                    page.click(S[key])
                last_state = state
                scan(page)
            else:
                print("Tiempo agotado esperando el fin de la ronda.")
        ctx.close()
    print(f"Rondas jugadas: {rounds}")


def mode_casa(a):
    """El agente (a.bankroll) juega contra la casa (a.house). La apuesta la pones TÚ cada ronda."""
    g = Game(a.bankroll, a.decks, a.seed, True, verbose=True)
    g.decider = make_decider(load_policy(a.policy))
    start, house0 = g.bankroll, a.house
    stats, wagered, curve = Counter(), 0.0, [g.bankroll]
    m = lambda x: f"${x:,.0f}"
    print(f"=== MESA === Agente: {m(g.bankroll)} | Casa: {m(house0)} | "
          f"Límites {m(a.min_bet)}-{m(a.max_bet)} | {a.decks} mazos, S17, BJ 3:2")
    print("Escribe un monto (ej: 5000), 'monto xN' para repetir N rondas (ej: 5000 x20), 'q' para salir.")
    while True:
        house = house0 - (g.bankroll - start)
        if g.bankroll < a.min_bet:
            print("\nEl agente quebró."); break
        if house <= 0:
            print("\n¡Se quebró la casa!"); break
        sh = g.shoe
        print(f"\n[Agente {m(g.bankroll)} | Casa {m(house)}] RC={sh.running:+d} TC={sh.true_count():+.1f} "
              f"cartas restantes {len(sh.cards)}")
        print(f"  Sugerencia informativa: {suggest_units(sh.true_count())} x apuesta mínima "
              f"({m(a.min_bet*suggest_units(sh.true_count()))}). Tú decides.")
        txt = input("Apuesta: ").strip().lower()
        if txt == "q":
            break
        mt = re.fullmatch(r"(\d+(?:\.\d+)?)(?:\s*x\s*(\d+))?", txt)
        if not mt:
            print("Formato inválido."); continue
        bet, times = float(mt.group(1)), int(mt.group(2) or 1)
        if not (a.min_bet <= bet <= min(a.max_bet, g.bankroll, house / 1.5)):
            print(f"Apuesta fuera de límites ({m(a.min_bet)}-{m(a.max_bet)}, saldo del agente/casa)."); continue
        if input(f"¿Confirmas {m(bet)} x {times} ronda(s)? (s/N): ").strip().lower() != "s":
            continue
        for i in range(times):
            if g.bankroll < bet or house0 - (g.bankroll - start) <= 0:
                break
            print(f"\n--- Ronda {stats['rounds']+1} | apuesta {m(bet)} ---")
            before = g.bankroll
            for r, _ in g.play_round(bet):
                stats[r] += 1
            stats["rounds"] += 1
            wagered += bet
            curve.append(g.bankroll)
            print(f"  Resultado ronda: {g.bankroll-before:+,.0f}")
    house = house0 - (g.bankroll - start)
    print(f"\nSaldo final -> Agente {m(g.bankroll)} | Casa {m(house)}")
    print_summary(g, stats, wagered, start, curve, {})


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="mode", required=True)
    for name in ("step", "sim"):
        p = sub.add_parser(name)
        p.add_argument("--bankroll", type=float, default=1000)
        p.add_argument("--bet", type=float, default=10)
        p.add_argument("--decks", type=int, default=6)
        p.add_argument("--seed", type=int, default=None)
        p.add_argument("--counting", action="store_true", help="Hi-Lo (solo estadístico)")
        p.add_argument("--policy", help="JSON de 'learn' con desviaciones aprendidas")
        if name == "sim":
            p.add_argument("-n", type=int, default=10000)
    c = sub.add_parser("casa", help="agente vs la casa, apuestas por consola")
    c.add_argument("--bankroll", type=float, default=1_000_000)
    c.add_argument("--house", type=float, default=10_000_000)
    c.add_argument("--min-bet", type=float, default=1000)
    c.add_argument("--max-bet", type=float, default=100_000)
    c.add_argument("--decks", type=int, default=6)
    c.add_argument("--policy", help="JSON de 'learn' con desviaciones aprendidas")
    c.add_argument("--seed", type=int, default=None)
    l = sub.add_parser("learn", help="entrena al agente simulando manos")
    l.add_argument("-n", type=int, default=3_000_000)
    l.add_argument("--epochs", type=int, default=6)
    l.add_argument("--eval", type=int, default=1_000_000)
    l.add_argument("--eps", type=float, default=0.1)
    l.add_argument("--zmin", type=float, default=3.0)
    l.add_argument("--min-n", type=int, default=100)
    l.add_argument("--decks", type=int, default=6)
    l.add_argument("--seed", type=int, default=None)
    l.add_argument("--out", default="learned_policy.json")
    o = sub.add_parser("online")
    o.add_argument("--config", default="site.json")
    o.add_argument("--policy", help="JSON de 'learn' con desviaciones aprendidas")
    o.add_argument("--url", help="sobrescribe la url del config")
    o.add_argument("--advice-only", action="store_true", help="solo recomienda; tú haces clic")
    o.add_argument("--init", action="store_true", help="escribe un site.json de ejemplo y sale")
    a = ap.parse_args(sys.argv[1:] or ["casa"])  # sin argumentos: mesa contra la casa
    if a.mode == "online" and a.init:
        json.dump(EXAMPLE_CONFIG, open(a.config, "w", encoding="utf-8"), indent=2)
        print(f"Config de ejemplo escrito en {a.config}")
        return
    {"step": mode_step, "sim": mode_sim, "casa": mode_casa, "learn": mode_learn, "online": mode_online}[a.mode](a)


if __name__ == "__main__":
    main()
