import unittest
import pandas as pd
from ipo_base import ipo_base

def sample(below=False):
    dates=pd.bdate_range('2026-11-02',periods=6).strftime('%Y-%m-%d')
    highs=[100,114,116,111,110,109.5]
    lows=[90,101,103,105,106,107]
    closes=[98,112,110,109,108,109]
    opens=[95,103,111,108,108,108]
    if below:
        for arr in (highs,lows,closes,opens):
            for i in range(1,6): arr[i]-=20
    return pd.DataFrame(dict(date=dates,symbol='TEST',high=highs,low=lows,close=closes,open=opens,volume=[2000000,800000,800000,300000,280000,220000],turnover=[200000000,80000000,80000000,30000000,28000000,22000000],prev=[95]+closes[:-1]))

class IPOBaseTests(unittest.TestCase):
    def test_aldh(self):
        g=sample()
        f=ipo_base(g,pd.Timestamp(g.date.iloc[0]),g.date.iloc[-1])
        self.assertEqual(f['IPOType'],'ALDH')
        self.assertEqual(f['IPOLDH'],100)
        self.assertTrue(f['IPOInside'])
        self.assertEqual(f['IPOPivot'],110)
        self.assertEqual(f['IPOStop'],107)
        self.assertTrue(f['IPOQualified'])
    def test_bldh(self):
        g=sample(True)
        f=ipo_base(g,pd.Timestamp(g.date.iloc[0]),g.date.iloc[-1])
        self.assertEqual(f['IPOType'],'BLDH')
        self.assertGreater(f['IPOLDHRoomR'],0)
        self.assertTrue(f['IPOQualified'])
    def test_missing_listing_day(self):
        g=sample()
        self.assertIsNone(ipo_base(g.iloc[1:],pd.Timestamp(g.date.iloc[0]),g.date.iloc[-1]))
    def test_old_listing(self):
        g=sample()
        self.assertIsNone(ipo_base(g,pd.Timestamp('2025-01-01'),g.date.iloc[-1]))
    def test_illiquid(self):
        g=sample()
        g['volume']=1000
        g['turnover']=100000
        f=ipo_base(g,pd.Timestamp(g.date.iloc[0]),g.date.iloc[-1])
        self.assertFalse(f['IPOQualified'])
