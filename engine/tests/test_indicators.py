"""Indicator math against independent implementations (irrm-indicators SKILL.md)."""
import unittest

import helpers  # noqa: F401
import numpy as np
import pandas as pd

from irrm import indicators as ind


class TestFiveMinute(unittest.TestCase):
    def setUp(self):
        rng = np.random.default_rng(7)
        c = 100 + np.cumsum(rng.normal(0, 0.3, 500))
        self.df = pd.DataFrame({"t": pd.date_range("2026-12-01 14:30", periods=500, freq="5min", tz="UTC"),
                                "o": c, "h": c + 0.2, "l": c - 0.2, "c": c})

    def test_macd_ema_match_pandas(self):
        r = ind.five_minute(self.df)
        s = self.df["c"]
        e = lambda x, n: x.ewm(alpha=2 / (n + 1), adjust=False).mean()
        macd = e(s, 12) - e(s, 26)
        sig = e(macd, 9)
        self.assertAlmostEqual(r["macd"], macd.iloc[-1], places=10)
        self.assertAlmostEqual(r["signal"], sig.iloc[-1], places=10)
        self.assertAlmostEqual(r["ema200"], e(s, 200).iloc[-1], places=10)
        self.assertEqual(r["cross"], bool(macd.iloc[-2] <= sig.iloc[-2] and macd.iloc[-1] > sig.iloc[-1]))

    def test_rsi_wilder_by_hand(self):
        c = self.df["c"].to_numpy()
        d = np.diff(c)
        ag, al = np.mean(np.clip(d[:14], 0, None)), np.mean(np.clip(-d[:14], 0, None))
        for x in d[14:]:
            ag = (ag * 13 + max(x, 0)) / 14
            al = (al * 13 + max(-x, 0)) / 14
        self.assertAlmostEqual(ind.five_minute(self.df)["rsi14"], 100 - 100 / (1 + ag / al), places=10)

    def test_atr_simple_mean_of_14(self):
        df = self.df
        tr = [max(df.h[i] - df.l[i], abs(df.h[i] - df.c[i - 1]), abs(df.l[i] - df.c[i - 1])) for i in range(len(df) - 14, len(df))]
        self.assertAlmostEqual(ind.five_minute(df)["atr14"], sum(tr) / 14, places=10)

    def test_needs_400_bars(self):
        self.assertIsNone(ind.five_minute(self.df.iloc[:399]))


class TestDaily(unittest.TestCase):
    def test_daily_definitions(self):
        closes = np.array([100 + (i % 7) for i in range(300)], float)
        daily = pd.DataFrame({"d": range(300), "o": closes, "h": closes + 1, "l": closes - 2, "c": closes})
        m1 = pd.DataFrame({"t": range(3), "o": [99.0, 98.5, 98.0], "h": [99.5, 99.0, 98.4],
                           "l": [98.4, 97.9, 97.5], "c": [98.6, 98.1, 97.9]})
        r = ind.daily(daily, m1)
        P = 97.9
        self.assertAlmostEqual(r["gap"], 99.0 / closes[-1] - 1)
        self.assertAlmostEqual(r["ret20"], closes[-1] / closes[-21] - 1)
        self.assertAlmostEqual(r["ibs"], (P - 97.5) / (99.5 - 97.5))
        self.assertAlmostEqual(r["sma3"], (closes[-2] + closes[-1] + P) / 3)
        self.assertAlmostEqual(r["sma5"], (closes[-4:].sum() + P) / 5)
        w = np.append(closes[-17:], P)
        self.assertAlmostEqual(r["z18"], (P - w.mean()) / w.std())
        self.assertAlmostEqual(r["low5"], (closes[-5:] - 2).min())
        self.assertIsNotNone(r["rsi2"])

    def test_ibs_flat_day(self):
        daily = pd.DataFrame({"d": range(5), "o": [1.0] * 5, "h": [1.0] * 5, "l": [1.0] * 5, "c": [1.0] * 5})
        m1 = pd.DataFrame({"t": [0], "o": [2.0], "h": [2.0], "l": [2.0], "c": [2.0]})
        self.assertEqual(ind.daily(daily, m1)["ibs"], 0.5)


if __name__ == "__main__":
    unittest.main()
