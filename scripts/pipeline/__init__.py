"""Produkční pipeline — jediný zdroj pravdy pro denní běh.

Notebooky ve `scripts/prototypes/` i `main.py` volají **tenhle** kód; ani jeden
z nich si logiku nedrží sám. Je to jediná podoba, ve které dává „notebook a
.py jsou 1:1" ověřitelný smysl: dvě kopie téhož kódu se totiž rozejdou a nic
to neohlásí — přesně tak srazilo useknuté ``poisson.pmf`` referenční ROI
znatelně dolů, protože backtest a produkce počítaly každý jinak.

Rozdělení:

``season``
    která sezóna právě běží a pojistka, že se nesází na den mimo ni
``l2_production``
    denní predikce a výběr sázek (varianta A) — krok za krokem i najednou
"""
