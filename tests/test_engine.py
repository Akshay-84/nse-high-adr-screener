import io, unittest, zipfile
import pandas as pd
import engine

class EngineTests(unittest.TestCase):
    def test_parse_udiff(self):
        columns=['TradDt','SctySrs','TckrSymb','OpnPric','HghPric','LwPric','ClsPric','TtlTradgVol','TtlTrfVal','PrvsClsgPric']
        rows=[['2026-12-14','EQ',f'SYMB{i}',100,105,95,102,100000,10200000,101] for i in range(150)]
        rows.append(['2026-12-14','BE','IGNORED',100,105,95,102,100000,10200000,101])
        b=io.BytesIO()
        with zipfile.ZipFile(b,'w') as z:z.writestr('bhavcopy.csv',pd.DataFrame(rows,columns=columns).to_csv(index=False).encode())
        out=engine.parse(b.getvalue(),'2026-12-14')
        self.assertEqual(len(out),150)
        self.assertNotIn('IGNORED',out.symbol.tolist())

    def test_adr_excludes_latest_session(self):
        dates=pd.date_range('2026-09-01',periods=280,freq='B').strftime('%Y-%m-%d')
        rows=[dict(date=d,open=100,high=(150 if i==279 else 103),low=100,close=101,volume=300000,turnover=30300000,prev=101,delivery=50) for i,d in enumerate(dates)]
        m=engine.metrics(pd.DataFrame(rows))
        self.assertAlmostEqual(m['ADR20'],3.0,places=6)
        self.assertGreater(m['Consumed'],100)
        self.assertEqual(m['Trend'],'Neutral')

if __name__=='__main__':unittest.main()
