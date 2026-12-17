import math
import unittest
from datetime import datetime, timedelta
import pandas as pd
import live_engine as le


class LiveEngineTest(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 17, 11, 0, 10, tzinfo=le.IST)

    def sample_quote(self):
        return dict(last_trade_time=str(int(self.now.timestamp()*1000)),
                    last_price=106, prev_close_price=100, volume=500000,
                    ohlc=dict(open=105, high=108, low=104))

    def test_map_equity_only_and_no_ambiguity(self):
        def item(s,k,typ="EQ"):
            return dict(segment="NSE_EQ", instrument_type=typ, trading_symbol=s, instrument_key=k)
        self.assertEqual(le.instrument_map([item("A","NSE_EQ|1"), item("A","NSE_EQ|2"),
                                           item("B","NSE_EQ|3"),item("C","NSE_EQ|4","BE")]), {"B":"NSE_EQ|3"})

    def test_quote_checks_age_and_previous_close(self):
        q=self.sample_quote()
        self.assertAlmostEqual(le.quote_row(q,self.now)["Change%"],6)
        q["last_trade_time"]=str(int((self.now-timedelta(days=1)).timestamp()*1000))
        self.assertIsNone(le.quote_row(q,self.now))
        q=self.sample_quote();q["last_trade_time"]=str(int((self.now-timedelta(minutes=4)).timestamp()*1000))
        self.assertIsNone(le.quote_row(q,self.now))

    def test_liquidity_and_reference(self):
        frame=pd.DataFrame([dict(Symbol="A",Nifty500=True,IPO=False,IPOQualified=False,
            Price=100,ADR20=4,AvgVolume=300000,TurnoverCr=6,ActionWarning=False,RS=75,Score=70)])
        u=le.prepare_universe(frame)
        result=le.build_rows(u,{"A":"NSE_EQ|1"},{"NSE_EQ|1":self.sample_quote()},self.now)
        self.assertEqual(len(result),1)
        self.assertAlmostEqual(result[0]["Volume / avg day"],5/3)
        self.assertEqual(le.build_rows(u,{"A":"NSE_EQ|1"},{"NSE_EQ|1":self.sample_quote()},self.now,5),[])
        u.loc["A","Price"]=90
        self.assertEqual(le.build_rows(u,{"A":"NSE_EQ|1"},{"NSE_EQ|1":self.sample_quote()},self.now),[])

    def candles(self, date, volume=100, count=4):
        start=pd.Timestamp(date+" 09:15:00",tz=le.IST)
        return le.candle_frame([[(start+pd.Timedelta(minutes=15*i)).isoformat(),100,101,99,100,volume,0] for i in range(count)])

    def test_completed_and_same_slot_rvol(self):
        today=self.candles("2026-12-17",200,8)
        complete=le.completed(today,self.now)
        self.assertEqual(len(complete),7)
        prior=pd.concat([self.candles(f"2026-12-{d:02d}",100,8) for d in range(7,12)],ignore_index=True)
        self.assertAlmostEqual(le.same_time_rvol(complete,prior),2)
        self.assertTrue(math.isnan(le.same_time_rvol(complete.iloc[1:],prior)))
        self.assertTrue(math.isnan(le.same_time_rvol(complete,prior[prior.ts.dt.day==7])))
        self.assertEqual(len(le.hourly(complete)),1)

    def test_ipo_cheat_closed_and_side(self):
        start=pd.Timestamp("2026-12-17 09:15:00",tz=le.IST)
        prices=[(102,104,101,103,100),(103,104,102,103,90),
                (103,103.5,102.5,103,80),(103.5,105,103.5,104.5,150)]
        c=le.candle_frame([[(start+pd.Timedelta(minutes=15*i)).isoformat(),*p,0] for i,p in enumerate(prices)])
        self.assertEqual(le.ipo_cheat(c,"ALDH",100,4),(104.,101.))
        self.assertIsNone(le.ipo_cheat(c,"BLDH",103,4))
        self.assertIsNone(le.ipo_cheat(c.iloc[:-1],"ALDH",100,4))

    def test_volume_confirmation_not_from_partial_day_ratio(self):
        q=le.quote_row(self.sample_quote(),self.now)
        q.update(IPO="",ADR20=4)
        r=pd.Series({"VCP":False,"DayHigh":103})
        observed=le.signals_for(q,r)
        self.assertIn(("Momentum burst","Price candidate"),[(x["Strategy"],x["State"]) for x in observed])
        confirmed=le.signals_for(q,r,rv=3)
        self.assertIn(("Momentum burst","Volume confirmed"),[(x["Strategy"],x["State"]) for x in confirmed])

if __name__=="__main__":
    unittest.main()
