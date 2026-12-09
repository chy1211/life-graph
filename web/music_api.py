"""Spotify statistics shared by the owner's site and read-only MCP. No model calls."""
import calendar
import os
import re
import sqlite3
import math
from contextlib import closing
from datetime import date, datetime, timedelta
from functools import lru_cache
from zoneinfo import ZoneInfo

import sys
from pathlib import Path
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))
from src.config import Config

def _db_path():
    return str(Config.load().data_dir / 'processed' / 'spotify_v2.db')

DB = _db_path()


def _month(index):
    y, m = divmod(index, 12)
    return f'{y:04d}-{m+1:02d}-01'


def _period(period):
    if not period:
        today = datetime.now(ZoneInfo(Config.load().tz_name))
        end = today.year*12 + today.month
        return _month(end-12), _month(end), _month(end-24), '最近 12 個月（含本月）'
    if not re.fullmatch(r'[0-9]{4}(?:-[0-9]{2})?', period):
        raise ValueError('period 請給 YYYY 或 YYYY-MM')
    y = int(period[:4])
    if not 1901 <= y <= 9998:
        raise ValueError('年份請介於 1901 與 9998')
    if len(period) == 4:
        return f'{y}-01-01', f'{y+1}-01-01', f'{y-1}-01-01', period
    m = int(period[5:])
    if not 1 <= m <= 12:
        raise ValueError('月份請介於 01 與 12')
    start = y*12 + m-1
    return _month(start), _month(start+1), _month(start-1), period


def _rows(c, sql, args=()):
    return [dict(r) for r in c.execute(sql, args)]


def _connect():
    c = sqlite3.connect(f'file:{_db_path()}?mode=ro', uri=True, timeout=0.1)
    c.row_factory = sqlite3.Row
    c.execute('PRAGMA query_only=ON')
    return c


def summary(period='', artist='', track='', limit=10, *, date_from='', date_to=''):
    period, artist, track = period.strip(), artist.strip(), track.strip()
    start, end, prev_start, label = _period(period)
    if date_from or date_to:
        try:
            a, b = date.fromisoformat(date_from), date.fromisoformat(date_to)
            if not (1901 <= a.year <= b.year <= 9998) or b < a:
                raise ValueError
            start, end = a.isoformat(), (b + timedelta(days=1)).isoformat()
            prev_start = (a - (b - a + timedelta(days=1))).isoformat()
            label = f'{date_from}～{date_to}'
        except (ValueError, OverflowError):
            raise ValueError('日期請給有效的 YYYY-MM-DD 起訖區間') from None
    limit = min(20, max(1, int(limit or 10)))
    if len(artist) > 256 or len(track) > 256:
        raise ValueError('歌手或歌名請縮短到 256 字以內')
    db = _db_path()
    if not os.path.exists(db):
        return {'error': '還沒有 Spotify 資料'}
    with closing(_connect()) as c:
        bounds = c.execute('SELECT min(month),max(month) FROM monthly').fetchone()
        filters, args = '', []
        for col, value in (('artist', artist), ('track', track)):
            if value:
                filters += f' AND instr(lower({col}),lower(?))>0'
                args.append(value)
        where = 'counted=1 AND date_local>=? AND date_local<?' + filters
        vals = [start,end,*args]
        if not filters and not date_from:
            totals = c.execute('SELECT coalesce(sum(plays),0),coalesce(sum(hours),0)*3600000 FROM monthly WHERE month>=? AND month<?',
                               (start[:7],end[:7])).fetchone()
            prev = c.execute('SELECT coalesce(sum(plays),0),coalesce(sum(hours),0)*3600000 FROM monthly WHERE month>=? AND month<?',
                             (prev_start[:7],start[:7])).fetchone()
            late = c.execute('SELECT coalesce(sum(plays),0) FROM hour_profile WHERE month>=? AND month<? AND hour_local BETWEEN 0 AND 5',
                             (start[:7],end[:7])).fetchone()[0]
            artists = _rows(c, '''SELECT artist,sum(plays) plays,sum(minutes) minutes FROM artist_month
                WHERE month>=? AND month<? GROUP BY artist ORDER BY plays DESC,artist LIMIT ?''', (start[:7],end[:7],limit))
        else:
            totals = c.execute(f'SELECT count(*),coalesce(sum(ms_played),0) FROM plays WHERE {where}',vals).fetchone()
            prev = c.execute(f'SELECT count(*),coalesce(sum(ms_played),0) FROM plays WHERE {where}',[prev_start,start,*args]).fetchone()
            late = c.execute(f'SELECT count(*) FROM plays WHERE {where} AND hour_local BETWEEN 0 AND 5',vals).fetchone()[0]
            artists = _rows(c,f'''SELECT artist,count(*) plays,sum(ms_played)/60000.0 minutes FROM plays WHERE {where}
                AND artist<>'' GROUP BY artist ORDER BY plays DESC,artist LIMIT ?''',[*vals,limit])
        songs = _rows(c,f'''SELECT track,artist,count(*) plays,sum(ms_played)/60000.0 minutes FROM plays WHERE {where}
            AND show='' AND track<>'' GROUP BY track,artist ORDER BY plays DESC,track,artist LIMIT ?''',[*vals,limit])
        shows = _rows(c,f'''SELECT show,count(*) plays,sum(ms_played)/60000.0 minutes FROM plays WHERE {where}
            AND show<>'' GROUP BY show ORDER BY plays DESC,show LIMIT ?''',[*vals,limit])
        if date_from:
            months = _rows(c, f'''SELECT substr(date_local,1,7) month,count(*) plays,
                sum(ms_played)/3600000.0 hours,count(DISTINCT nullif(artist,'')) artists
                FROM plays WHERE {where} GROUP BY 1 ORDER BY 1''', vals)
        else:
            months = _rows(c,'SELECT month,plays,hours,artists FROM monthly WHERE month>=? AND month<? ORDER BY month',(start[:7],end[:7])) if not filters else []
        out = dict(period=label,start=start,end_exclusive=end,previous_start=prev_start,previous_end_exclusive=start,
                   data_first=bounds[0],data_last=bounds[1],plays=totals[0],hours=totals[1]/3600000,
                   previous_plays=prev[0],previous_hours=prev[1]/3600000,late_plays=late,
                   late_ratio=late/totals[0] if totals[0] else 0,artists=artists,tracks=songs,shows=shows,months=months,
                   artist_filter=artist,track_filter=track)
        if artist:
            out['history'] = _rows(c,'''SELECT artist,first_date,last_date,plays,minutes FROM artist_first_last
                WHERE instr(lower(artist),lower(?))>0 ORDER BY plays DESC,artist LIMIT ?''',(artist,limit))
            out['artist_years'] = _rows(c,'''SELECT substr(month,1,4) year,sum(plays) plays,sum(minutes) minutes
                FROM artist_month WHERE instr(lower(artist),lower(?))>0 GROUP BY 1 ORDER BY 1''',(artist,))
            out['representative_tracks'] = _rows(c,'''SELECT track,artist,plays,minutes,first_date FROM track_totals
                WHERE instr(lower(artist),lower(?))>0 ORDER BY plays DESC,track,artist LIMIT ?''',(artist,limit))
        return out


def music(q):
    """Private owner page; only aggregates, never raw events or device details."""
    try:
        out = summary((q.get('period') or [''])[0], date_from=(q.get('from') or [''])[0], date_to=(q.get('to') or [''])[0])
        if 'error' not in out:
            with closing(_connect()) as c:
                out['years'] = [r[0] for r in c.execute('SELECT DISTINCT substr(month,1,4) FROM monthly ORDER BY 1')]
        return out
    except ValueError as e:
        return {'error': str(e)}
    except (sqlite3.Error, OSError):
        return {'error': 'Spotify 資料暫時無法讀取'}


@lru_cache(maxsize=12)
def _timeline_year(year, db_path, stamp):
    """Cache aggregates only; a replaced/updated DB invalidates the key automatically."""
    out = summary(year, limit=5)
    if 'error' in out:
        return {'status': 'unavailable', 'message': 'Spotify 資料暫時無法讀取'}, {}
    months = {r['month']: r for r in out['months']}
    out['months'] = [months.get(f'{year}-{m:02d}', {'month': f'{year}-{m:02d}', 'plays': None, 'hours': None}) for m in range(1,13)]
    if not out['plays']:
        return {**out, 'status': 'empty', 'message': f'這一年沒有 Spotify 紀錄（資料涵蓋 {out["data_first"]}～{out["data_last"]}；未匯出不代表沒有聽歌）。'}, {}
    with closing(_connect()) as c:
        # Both the daily scan and coverage bounds use the existing plays_date index.
        first = c.execute('SELECT min(date_local) FROM plays').fetchone()[0]
        last = c.execute('SELECT max(date_local) FROM plays').fetchone()[0]
        daily = dict(c.execute('''SELECT date_local,count(*) FROM plays
            WHERE counted=1 AND date_local>=? AND date_local<? GROUP BY date_local''', (out['start'],out['end_exclusive'])))
    a = max(date.fromisoformat(out['start']), date.fromisoformat(first))
    b = min(date.fromisoformat(out['end_exclusive'])-timedelta(days=1),date.fromisoformat(last))
    covered_days = (b-a).days+1
    average = out['plays']/covered_days
    out.update(status='ok', coverage_start=a.isoformat(), coverage_end=b.isoformat(), covered_days=covered_days,
               daily_average=average, hint_daily_threshold=math.ceil(max(30,1.5*average)),
               change_ratio=(out['plays']/out['previous_plays']-1) if out['previous_plays'] else None,
               change_plays=out['plays']-out['previous_plays'] if out['previous_plays'] else None)
    return out, daily


def _event_range(event):
    """Skip imprecise/month-only dates and broad narrative ranges, rather than guessing."""
    try:
        start = event.get('date', '')
        end = event.get('end') or start
        if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', start) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', end):
            return None
        a, b = date.fromisoformat(start), date.fromisoformat(end)
        days = (b-a).days+1
        return (a,b,days) if 1 <= days <= 7 else None
    except (ValueError, TypeError):
        return None


def timeline_music(year, events, previous_events=()):
    """Optional timeline enrichment; no event mutation and no failure can break the timeline."""
    try:
        if not re.fullmatch(r'[0-9]{4}', year or ''):
            return {'status': 'unavailable', 'message': '這一年沒有可用的 Spotify 年度資料', 'event_hints': {}}
        db = _db_path()
        stat = os.stat(db)
        cached, daily = _timeline_year(year, db, (stat.st_mtime_ns,stat.st_size,stat.st_ino))
        out = {**cached, 'event_hints': {}}
        if out['status'] != 'ok':
            return out
        def candidate(event):
            span = _event_range(event)
            if not span:
                return None
            a,b,days = span
            if a.isoformat() < out['coverage_start'] or b.isoformat() > out['coverage_end']:
                return None
            plays = sum(daily.get((a+timedelta(days=i)).isoformat(),0) for i in range(days))
            return (a,b,days,plays) if plays >= out['hint_daily_threshold']*days else None
        # Avoid repeating a high-listening day across cards or pagination boundaries.
        occupied = set()
        for event in previous_events:
            span = candidate(event)
            if span:
                occupied.update(span[0]+timedelta(days=i) for i in range(span[2]))
        candidates = [(span,event) for event in events if (span := candidate(event))]
        candidates.sort(key=lambda x: (-x[0][3]/x[0][2],x[0][0],x[1]['id']))
        cap = min(10,math.ceil(len(events)/8))
        for (a,b,days,plays),event in candidates:
            dates = {a+timedelta(days=i) for i in range(days)}
            if dates & occupied:
                continue
            # Reuse the exact same date-range queries and artist tie ordering as #/music.
            stats = summary(year, limit=2, date_from=a.isoformat(),date_to=b.isoformat())
            if not stats.get('artists'):
                continue
            out['event_hints'][event['id']] = dict(start=a.isoformat(),end=b.isoformat(),days=days,plays=plays,
                                                 artists=stats['artists'])
            occupied.update(dates)
            if len(out['event_hints']) >= cap:
                break
        return out
    except Exception:
        # Do not expose paths/SQLite messages or turn optional enrichment into an API failure.
        return {'status': 'unavailable', 'message': 'Spotify 資料暫時無法讀取；其他時間軸內容照常顯示。', 'event_hints': {}}


ROUTES = {'music': music}
