import json
import os
import random
import sys
import types

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import blackjack_agent as B  # noqa: E402
from learning import FAIR, VALUES, Memory, Solver, profile_name, soft17_evidence, tilt  # noqa: E402


def name(v):
    return "A" if v == 11 else str(v)


@pytest.mark.parametrize("h17", [False, True])
def test_tabla_coincide_con_el_solver(h17):
    """Ninguna celda de la tabla pierde más de 0,008 respecto al EV calculado."""
    s = Solver(FAIR, h17)
    for a in VALUES:
        for b in range(a, 12):
            for up in VALUES:
                if a + b != 21:
                    ev = s.evs([a, b], up)
                    act = B.basic_strategy([name(a), name(b)], name(up), h17=h17)
                    assert max(ev.values()) - ev[act] < 0.008, (a, b, up, act, ev)


@pytest.mark.parametrize("raw,rank", [
    ("card back", None), ("card hidden", None), ("", None), ("Ten of hearts", "10"), ("Two of spades", "2"),
    ("card_7 hearts", "7"), ("10♠", "10"), ("KH", "K"), ("As de picas", "A"), ("card card-q", "Q")])
def test_parse_rank(raw, rank):
    assert B.parse_rank(raw) == rank


def test_conteo_no_duplica_al_dividir():
    c = B.LiveCount(6, False)
    c.new_round()
    c.scan(["6", None], [["8", "8"]])
    c.scan(["6", None], [["8", "3"], ["8", "10"]])
    assert (c.seen, c.rc) == (5, 1)


def test_evidencia_17_blando():
    assert soft17_evidence([11, 6]) == "S"
    assert soft17_evidence([11, 6, 10]) == "H"
    assert soft17_evidence([10, 7]) is None
    assert soft17_evidence([6, 10, 11]) is None  # 17 duro


def test_settle():
    assert B.settle([["A", "K"]], ["9", "10"]) == (["blackjack"], 1.5)
    assert B.settle([["5", "6", "10"], ["10", "9"]], ["10", "10"], {0}) == (["win", "loss"], 1)
    assert B.settle([["7", "7", "7"]], ["A", "K"]) == (["loss"], -1)


def args(folder, **k):
    return types.SimpleNamespace(policy=None, no_memory=False, memory=str(folder), **k)


def test_aprende_h17_y_persiste(tmp_path):
    g = B.Game(1e9, 6, 1, h17=True)
    mem = B.attach_memory(g, args(tmp_path), "sitio")
    assert B.memory_decider(mem)(["6", "5"], "A", True, False, 0) == "H"
    for _ in range(300):
        g.play_round(1)
    again = Memory("sitio", str(tmp_path))
    assert again.h17 and again.rounds == 300 and again.cards == mem.cards
    assert B.memory_decider(again)(["6", "5"], "A", True, False, 0) == "D"
    assert len(open(tmp_path / "sitio.jsonl").readlines()) == 300


def feed(mem, probs, n, rng):
    news = []
    for _ in range(n):
        cards = rng.choices(VALUES, [probs[v] for v in VALUES], k=6)
        news += mem.learn(cards, [10, 10], True, ["push"], 0, save=False)
    return news


def test_mazo_normal_no_cambia_la_estrategia():
    for seed in range(20):
        mem = Memory(folder=None)
        assert feed(mem, FAIR, 1000, random.Random(seed)) == []
        assert mem.probs() is FAIR


def test_detecta_mazo_sin_dieces():
    """Mazo español (sin 10): 48 cartas."""
    spanish = {v: (3 if v == 10 else 1) / 12 for v in VALUES}
    mem = Memory(folder=None)
    news = feed(mem, spanish, 1000, random.Random(3))
    assert any("mazo normal" in x for x in news)
    assert abs(mem.probs()[10] - 0.25) < 0.02


def test_desviaciones_clasicas_por_conteo():
    d = B.memory_decider(Memory(folder=None))
    assert d(["10", "6"], "10", True, False, -2) == "H" and d(["10", "6"], "10", True, False, 3) == "S"
    assert d(["10", "2"], "3", True, False, 0) == "H" and d(["10", "2"], "3", True, False, 5) == "S"
    assert abs(sum(tilt(FAIR, 5).values()) - 1) < 1e-9


def test_perfil_por_sitio():
    assert profile_name("https://Juego.com/mesa?x=1") == "juego.com"
    assert profile_name("file:///a/b.html") == "archivo-local"


# --- modo online completo contra tests/mesa.html ---
def online(tmp_path, monkeypatch, query, rounds, **cfg_extra):
    api = pytest.importorskip("playwright.sync_api")
    cfg = dict(B.EXAMPLE_CONFIG, url=f"file://{ROOT}/tests/mesa.html?{query}", headless=True,
               user_data_dir=str(tmp_path / "nav"), poll_seconds=0.02, action_delay_seconds=[0, 0],
               action_timeout_seconds=5, **cfg_extra)
    (tmp_path / "site.json").write_text(json.dumps(cfg))
    finals, answers = [], iter([""] + ["10", "s"] * rounds + ["q"])
    orig = B.Table.__init__

    def spy(self, page, c):
        orig(self, page, c)
        self.page = page
        finals.append(page)
    monkeypatch.setattr(B.Table, "__init__", spy)
    truth = []

    def fake_input(prompt=""):
        x = next(answers)
        if x == "q":
            truth.extend(finals[0].evaluate("finals"))
        return x
    monkeypatch.setattr("builtins.input", fake_input)
    B.mode_online(args(tmp_path / "mem", config=str(tmp_path / "site.json"), url=None,
                       advice_only=False, check=False))
    log = [json.loads(x) for x in open(tmp_path / "mem" / "archivo-local.jsonl")]
    val = lambda h: [B.card_val(c) for c in h]
    assert [(r["dealer"], r["hands"]) for r in log] == [(val(t["D"]), [val(h) for h in t["H"]]) for t in truth]
    return log, Memory("archivo-local", str(tmp_path / "mem"))


@pytest.mark.parametrize("seed", [7, 8, 9])
def test_online_lee_exactamente_lo_jugado(tmp_path, monkeypatch, seed):
    log, mem = online(tmp_path, monkeypatch, f"seed={seed}&h17=1", 40)
    assert len(log) == mem.rounds == 40 and not mem.soft17["S"]


def test_online_manos_divididas_iguales(tmp_path, monkeypatch):
    # 8,8 vs 6 -> dividir; reparto: a la 2ª mano 10, a la 1ª 10 -> dos manos [8,10] idénticas
    log, _ = online(tmp_path, monkeypatch, "seed=1&rig=8,6,8,10,10,10,10", 1)
    assert log[0]["hands"] == [[8, 10], [8, 10]] and log[0]["results"] == ["win", "win"]
