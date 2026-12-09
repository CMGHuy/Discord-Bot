"""Guard for data_store._normalize_columns: a yfinance MultiIndex frame is flattened
to its first level. Added by v268 (V268-15): this branch had only incidental
coverage through unrelated scan tests."""
import pandas as pd

from swingbot.core.marketdata.data_store import _normalize_columns


def test_multiindex_columns_flatten_to_the_first_level():
    cols = pd.MultiIndex.from_tuples([("Close", "AAPL"), ("Volume", "AAPL")])
    df = pd.DataFrame([[1.0, 10], [2.0, 20]], columns=cols)
    assert list(_normalize_columns(df).columns) == ["Close", "Volume"]


def test_flat_columns_are_left_alone():
    df = pd.DataFrame({"Close": [1.0]})
    assert _normalize_columns(df) is df and list(df.columns) == ["Close"]
