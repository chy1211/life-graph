"""Spotify export -> private SQLite. Standard library only; no model/network calls."""
import json
import os
import sqlite3
import stat
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / 'data/raw/spotify_20261019'
DEST = ROOT / 'data/processed/spotify_v2.db'
TAIPEI = ZoneInfo('Asia/Taipei')
COLS = ('ts_utc ts_local date_local hour_local ms_played kind track artist album uri show '
        'platform_class country reason_start reason_end shuffle skipped offline counted').split()


def platform_class(value):
    value = (value or '').lower()
    if 'ios' in value or 'iphone' in value or 'ipad' in value:
        return 'ios'
    if 'android' in value:
        return 'android'
    if 'windows' in value:
        return 'windows'
    if 'web' in value or 'browser' in value:
        return 'web'
    return '其他'


def flag(row, key):
    v = row.get(key)
    if v is None:
        return None
    assert type(v) is bool
    return int(v)


def text(row, key):
    v = row.get(key)
    assert v is None or isinstance(v, str)
    return v or ''


def normalized(row, video):
    assert type(row['ms_played']) is int and row['ms_played'] >= 0
    dt = datetime.fromisoformat(row['ts'].replace('Z', '+00:00'))
    assert dt.tzinfo is not None and dt.utcoffset().total_seconds() == 0
    local = dt.astimezone(TAIPEI)
    episode = bool(row.get('spotify_episode_uri') or row.get('episode_name'))
    # No audiobook data is silently mislabelled as music.
    assert not any(row.get(k) for k in ('audiobook_uri', 'audiobook_chapter_uri'))
    kind = 'video' if video else ('episode' if episode else 'track')
    return (dt.astimezone(timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z'),
            local.replace(tzinfo=None).isoformat(timespec='seconds'), local.date().isoformat(), local.hour,
            row['ms_played'], kind,
            text(row, 'episode_name') if episode else text(row, 'master_metadata_track_name'),
            text(row, 'master_metadata_album_artist_name'), text(row, 'master_metadata_album_album_name'),
            text(row, 'spotify_episode_uri') if episode else text(row, 'spotify_track_uri'),
            text(row, 'episode_show_name'), platform_class(text(row, 'platform')),
            text(row, 'conn_country'), text(row, 'reason_start'), text(row, 'reason_end'),
            flag(row, 'shuffle'), flag(row, 'skipped'), flag(row, 'offline'), int(row['ms_played'] >= 30000))


def main():
    assert not DEST.exists(), 'Refuse to overwrite existing DB'
    tmp = DEST.with_suffix('.db.building')
    assert not tmp.exists()
    os.umask(0o077)
    c = sqlite3.connect(tmp)
    c.execute('PRAGMA temp_store=MEMORY')
    c.execute('''CREATE TABLE plays (
        id INTEGER PRIMARY KEY, ts_utc TEXT NOT NULL, ts_local TEXT NOT NULL,
        date_local TEXT NOT NULL, hour_local INTEGER NOT NULL CHECK(hour_local BETWEEN 0 AND 23),
        ms_played INTEGER NOT NULL CHECK(ms_played >= 0), kind TEXT NOT NULL CHECK(kind IN ('track','episode','video')),
        track TEXT NOT NULL, artist TEXT NOT NULL, album TEXT NOT NULL, uri TEXT NOT NULL, show TEXT NOT NULL,
        platform_class TEXT NOT NULL CHECK(platform_class IN ('ios','android','windows','web','其他')),
        country TEXT NOT NULL, reason_start TEXT NOT NULL, reason_end TEXT NOT NULL,
        shuffle INTEGER, skipped INTEGER, offline INTEGER,
        counted INTEGER NOT NULL CHECK(counted = (ms_played >= 30000)))''')
    c.execute('CREATE TEMP TABLE staging AS SELECT ' + ','.join(COLS) + ' FROM plays WHERE 0')
    stats = {'raw_audio': 0, 'raw_video': 0, 'excluded_incognito': 0,
             'excluded_incognito_audio': 0, 'excluded_incognito_video': 0}
    for category in ('Audio', 'Video'):
        files = sorted(RAW.rglob(f'Streaming_History_{category}_*.json'))
        assert files
        for file in files:
            with file.open(encoding='utf-8') as f:
                rows = json.load(f)
            stats['raw_' + category.lower()] += len(rows)
            batch = []
            for row in rows:
                assert row.get('incognito_mode') in (True, False, None)
                if row.get('incognito_mode') is True:
                    stats['excluded_incognito'] += 1
                    stats['excluded_incognito_' + category.lower()] += 1
                    continue
                batch.append(normalized(row, category == 'Video'))
            c.executemany('INSERT INTO staging VALUES (' + ','.join('?' for _ in COLS) + ')', batch)
    c.execute('INSERT INTO plays (' + ','.join(COLS) + ') SELECT DISTINCT ' + ','.join(COLS) + ' FROM staging')
    c.execute('DROP TABLE staging')
    c.executescript('''
        CREATE INDEX plays_date ON plays(date_local);
        CREATE INDEX plays_artist ON plays(artist);
        CREATE INDEX plays_track ON plays(track);
        CREATE INDEX plays_counted_month ON plays(substr(date_local,1,7)) WHERE counted=1;
        CREATE TABLE monthly AS SELECT substr(date_local,1,7) month, count(*) plays,
          sum(ms_played)/3600000.0 hours, count(DISTINCT nullif(artist,'')) artists
          FROM plays WHERE counted=1 GROUP BY 1;
        CREATE UNIQUE INDEX monthly_pk ON monthly(month);
        CREATE TABLE artist_month AS SELECT substr(date_local,1,7) month, artist, count(*) plays,
          sum(ms_played)/60000.0 minutes FROM plays WHERE counted=1 AND artist<>'' GROUP BY 1,2;
        CREATE UNIQUE INDEX artist_month_pk ON artist_month(month,artist);
        CREATE INDEX artist_month_artist ON artist_month(artist);
        CREATE TABLE artist_first_last AS SELECT artist, min(date_local) first_date, max(date_local) last_date,
          count(*) plays, sum(ms_played)/60000.0 minutes FROM plays WHERE counted=1 AND artist<>'' GROUP BY artist;
        CREATE UNIQUE INDEX artist_first_last_pk ON artist_first_last(artist);
        CREATE TABLE track_totals AS SELECT track,artist, count(*) plays, sum(ms_played)/60000.0 minutes,
          min(date_local) first_date FROM plays WHERE counted=1 AND show='' AND track<>'' GROUP BY track,artist;
        CREATE UNIQUE INDEX track_totals_pk ON track_totals(track,artist);
        CREATE TABLE hour_profile AS SELECT substr(date_local,1,7) month,hour_local,count(*) plays
          FROM plays WHERE counted=1 GROUP BY 1,2;
        CREATE UNIQUE INDEX hour_profile_pk ON hour_profile(month,hour_local);
        CREATE TABLE metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL);
    ''')
    total, counted, first, last = c.execute('SELECT count(*),sum(counted),min(date_local),max(date_local) FROM plays').fetchone()
    stats.update(total=total, counted=counted, counted_ratio=counted/total, date_first=first, date_last=last,
                 imported_audio=c.execute("SELECT count(*) FROM plays WHERE kind<>'video'").fetchone()[0],
                 imported_video=c.execute("SELECT count(*) FROM plays WHERE kind='video'").fetchone()[0])
    stats['deduplicated'] = stats['raw_audio'] + stats['raw_video'] - stats['excluded_incognito'] - total
    metadata = dict(stats, timezone='Asia/Taipei', counted_threshold_ms=30000,
                    imported_at_local=datetime.now(TAIPEI).isoformat(),
                    deduplication='Exact equality of every retained column; original IP/device details are discarded.')
    c.executemany('INSERT INTO metadata VALUES (?,?)', [(k,json.dumps(v,ensure_ascii=False)) for k,v in metadata.items()])
    c.commit()
    assert c.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
    c.close()
    os.chmod(tmp, stat.S_IMODE((ROOT/'data/processed/google_v2.db').stat().st_mode))
    tmp.replace(DEST)
    stats.update(db_path=str(DEST), db_bytes=DEST.stat().st_size, db_mode=oct(stat.S_IMODE(DEST.stat().st_mode)))
    (ROOT/'logs/spotify_20261019_import.json').write_text(json.dumps(stats,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(stats))


if __name__ == '__main__':
    main()
