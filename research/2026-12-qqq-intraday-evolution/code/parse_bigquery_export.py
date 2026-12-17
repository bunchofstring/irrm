"""Parse BigQuery exports (saved MCP query results) into data/qqq5.pkl and data/qqq_daily.pkl.

5-minute bars, one query per ~8-month window (ts ranges), project irrm-515119:

  WITH b AS (
    SELECT DATE(ts,'America/Los_Angeles') d, TIMESTAMP_SECONDS(DIV(UNIX_SECONDS(ts),300)*300) t5, ts, open, high, low, close
    FROM `irrm-515119.irrm_market_data.minute_bars` WHERE symbol='QQQ' AND ts >= @start AND ts < @end),
  f AS (
    SELECT d, t5, ARRAY_AGG(open ORDER BY ts LIMIT 1)[OFFSET(0)] o, MAX(high) h, MIN(low) l,
           ARRAY_AGG(close ORDER BY ts DESC LIMIT 1)[OFFSET(0)] c, COUNT(*) n FROM b GROUP BY d, t5)
  SELECT d, STRING_AGG(FORMAT('%s,%d,%d,%d,%d,%d', FORMAT_TIMESTAMP('%H%M', t5, 'America/Los_Angeles'),
         CAST(ROUND(o*100) AS INT64), CAST(ROUND(h*100) AS INT64), CAST(ROUND(l*100) AS INT64),
         CAST(ROUND(c*100) AS INT64), n), ';' ORDER BY t5) bars
  FROM f GROUP BY d ORDER BY d

Daily bars:
  SELECT STRING_AGG(FORMAT('%t,%.4f,%.4f,%.4f,%.4f', date, open, high, low, close), ';' ORDER BY date) d
  FROM `irrm-515119.irrm_market_data.daily_bars` WHERE symbol='QQQ' AND date >= '2019-01-01'

Set D and `files` below to wherever the query results were saved.
"""
import json,glob,sys
import pandas as pd, numpy as np
D='/root/.claude/projects/-home-user-irrm/8fd380c6-f889-5f8b-9e2e-1ce25c84f152/tool-results/'
files=['mcp-Google_Cloud_BigQuery-execute_sql_readonly-1797525727283-b5tob5.txt','mcp-Google_Cloud_BigQuery-execute_sql_readonly-1797525731041-e4612a.txt','mcp-Google_Cloud_BigQuery-execute_sql_readonly-1797525734826-ibcx8i.txt','mcp-Google_Cloud_BigQuery-execute_sql_readonly-1797525738512-5xzoyz.txt','mcp-Google_Cloud_BigQuery-execute_sql_readonly-1797525742244-dusjze.txt','mcp-Google_Cloud_BigQuery-execute_sql_readonly-1797525746104-hkfmn7.txt','mcp-Google_Cloud_BigQuery-execute_sql_readonly-1797525749688-sajzjo.txt','mcp-Google_Cloud_BigQuery-execute_sql_readonly-1797525753386-n0tyua.txt','mcp-Google_Cloud_BigQuery-execute_sql_readonly-1797525757367-z4jms6.txt']
rec=[]
for f in files:
    j=json.load(open(D+f)); assert j['jobComplete'] and 'pageToken' not in j, f
    assert int(j['totalRows'])==len(j['rows'])
    for r in j['rows']:
        d=r['f'][0]['v']
        for b in r['f'][1]['v'].split(';'):
            t,o,h,l,c,n=b.split(',')
            rec.append((d,t,int(o)/100,int(h)/100,int(l)/100,int(c)/100,int(n)))
df=pd.DataFrame(rec,columns=['date','t','o','h','l','c','n']).drop_duplicates(['date','t']).sort_values(['date','t'])
df.to_pickle('data/qqq5.pkl')
print(len(df), df.date.nunique(), df.date.min(), df.date.max())
cnt=df.groupby('date').size(); print(cnt.value_counts().head(10))
print('bars with n<5:', (df.n<5).sum())
j=json.load(open(D+'toolu_012Fn82BLZt1xXffPTams2wN.txt'))
dd=pd.DataFrame([x.split(',') for x in j['rows'][0]['f'][0]['v'].split(';')],columns=['date','o','h','l','c'])
for k in 'ohlc': dd[k]=dd[k].astype(float)
dd.to_pickle('data/qqq_daily.pkl'); print(len(dd), dd.date.min(), dd.date.max())
