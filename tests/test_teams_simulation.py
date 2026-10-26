"""Číselník týmů a losování sezón pro simulace."""

import numpy as np
import pandas as pd

from scripts.utils import simulation as sim
from scripts.utils import teams


def test_zkratky_na_plne_nazvy_a_nezname_zkratky():
    vstup = pd.DataFrame({"home": ["BOS", "Boston Bruins"]})
    vystup = teams.normalize_team_names(vstup, ["home"])
    assert list(vystup["home"]) == ["Boston Bruins", "Boston Bruins"]
    assert list(vstup["home"]) == ["BOS", "Boston Bruins"]      # vrací kopii
    assert teams.unknown_abbreviations(["BOS", "XYZ", "Boston Bruins", None]) == {"XYZ"}


def test_sezona_se_losuje_po_celych_dnech_a_orizne_na_pocet_sazek():
    # Dva hrací dny se 4 a 5 sázkami; zisk sázky nese číslo dne, ať jde poznat,
    # odkud pochází. Na 6 sázek je potřeba vždy oříznout druhý vylosovaný den.
    sazky = pd.DataFrame({
        "date_et": ["d1"] * 4 + ["d2"] * 5,
        "profit": [1.0] * 4 + [2.0] * 5,
        "model_prob_under": [0.6] * 9,
        "real_book_under": [1.8] * 9,
    })
    bloky = sim.day_blocks(sazky)
    assert sorted(len(b[0]) for b in bloky) == [4, 5]

    for seed in range(20):
        zisk, prob, kurz = sim.sample_season(bloky, 6, np.random.default_rng(seed))
        assert len(zisk) == len(prob) == len(kurz) == 6
        # první vylosovaný den je celý: 4× jednička, nebo 5× dvojka
        prvni = zisk[0]
        assert (zisk[: 4 if prvni == 1.0 else 5] == prvni).all()
