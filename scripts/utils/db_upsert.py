"""Idempotentní zápis DataFrame do PostgreSQL.

Jediná cesta, kudy se v projektu zapisuje do databáze — ``INSERT … ON
CONFLICT DO UPDATE``, takže opakovaný běh je no-op a spadlý běh se dá prostě
zopakovat.

🔴 **Datetime sloupce se převádějí na `date`.** Timestamp se tedy **usekne**
na datum. Kdo potřebuje uložit čas (např. `captured_at` v `l0.odds_upcoming`,
kde je součástí primárního klíče), musí ho poslat jako **text** — Postgres si
ho přetypuje sám. Bez toho se append-only tabulka tiše zhroutí na „jeden
snímek na den".

⚠️ Funkce pracuje na **kopii** vstupu; do 24. 8. 2026 mutovala rámec volajícího.
"""

from sqlalchemy import create_engine, text
import pandas as pd
import logging
from datetime import datetime, date

logger = logging.getLogger(__name__)


def upsert_dataframe_to_postgres(
    df: pd.DataFrame,
    table_name: str,
    primary_key: list[str],
    schema: str,
    conn_string: str,
    add_timestamps: bool = True
):
    """
    Univerzální UPSERT funkce: vloží/aktualizuje data z pandas DataFrame do PostgreSQL tabulky.

    :param df: Pandas DataFrame s daty k nahrání
    :param table_name: Název tabulky (např. "GAME_LIST")
    :param primary_key: Název primárního klíče (např. "game_id"), popřípadě list PK
    :param schema: Název schématu (např. "L0")
    :param conn_string: PostgreSQL connection string (např. postgresql+psycopg2://user:pass@localhost:5432/db)
    :param add_timestamps: Pokud True, přidá created_at / updated_at timestampy
    """

    if df.empty:
        print("DataFrame je prázdný, nic se nevkládá.")
        return

    # Pracujeme na kopii. Dřív se převod datumů i sloupce created_at/updated_at
    # zapisovaly rovnou do předaného DataFrame, takže volající dostal zpátky
    # jiný objekt, než poslal — datetime sloupce převedené na `date` a dva
    # sloupce navíc. V notebooku, kde se s tím rámcem počítá dál, to je tichá
    # změna dat pod rukama.
    df = df.copy()

    # Připojení
    engine = create_engine(conn_string)

    # 💡 KONZISTENTNÍ PŘEVOD DATOVÝCH TYPŮ
    for col in df.columns:
        # Pokud je sloupec datetime → převést na date
        if pd.api.types.is_datetime64_any_dtype(df[col]):
            df[col] = df[col].dt.date
        # Pokud je sloupec typu object a obsahuje Timestamp → převést ručně
        elif df[col].apply(lambda x: isinstance(x, pd.Timestamp)).any():
            df[col] = df[col].apply(lambda x: x.date() if isinstance(x, pd.Timestamp) else x)

    # Přidání timestampů
    if add_timestamps:
        now = datetime.utcnow()
        if "created_at" not in df.columns:
            df["created_at"] = now
        df["updated_at"] = now

    # Sloupce
    columns = df.columns.tolist()
    #update_columns = [col for col in columns if col not in [primary_key, "created_at", "updated_at"]]
    update_columns = [
        col for col in columns
        if col not in primary_key and col not in ["created_at", "updated_at"]
    ]

    pk_cols = ", ".join(primary_key)
    # SQL části
    update_assignments = ", ".join([f"{col} = EXCLUDED.{col}" for col in update_columns])
    update_conditions = " OR ".join([f"{table_name}.{col} IS DISTINCT FROM EXCLUDED.{col}" for col in update_columns])

    sql = f"""
    INSERT INTO {schema}.{table_name} ({", ".join(columns)})
    VALUES ({", ".join([f":{col}" for col in columns])})
    ON CONFLICT ({pk_cols})
    DO UPDATE SET
        {update_assignments},
        updated_at = now()
    WHERE {update_conditions};
    """

    # Ladicí výpisy jen na úrovni DEBUG — jinak by se obsah DB tiskl do
    # výstupů notebooků a odtud i do repozitáře.
    # Zapnutí: logging.basicConfig(level=logging.DEBUG)
    logger.debug("SQL:\n%s", sql)
    if logger.isEnabledFor(logging.DEBUG):
        logger.debug("Vzorek dat:\n%s", df.head(1).to_dict(orient="records"))

    with engine.begin() as conn:
        conn.execute(text(sql), df.to_dict(orient="records"))

    print(f"Nahráno {len(df)} záznamů do {schema}.{table_name}")