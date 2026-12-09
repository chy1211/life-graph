"""Deterministic, read-only life-graph views. No network or model clients."""
import hashlib
import json
import os
import re
import sqlite3
from calendar import isleap
from collections import Counter, defaultdict
from contextlib import closing
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo


SYNONYMS = {
    '素食': ['吃素', '蔬食', '純素', '素的'],
    '騎車': ['機車', '摔車', '重機', '騎機車'],
    '人際界線': ['界線', '界限', '邊界', '拒絕'],
    '遠距工作': ['遠端工作', '居家工作', '在家工作', 'remote work', 'wfh'],
}
MILESTONES = {
    '學業': re.compile(r'入學(?!校)|畢業(?!專題|照片?|影片|合照|出遊|旅行|聚餐|餐會|典禮|條件|門檻|去向|生)|錄取(?!者|分數|資料|新?工作)|加入實驗室'),
    '車輛': re.compile(r'換車(?!騎|去|來|回|載|燈|殼|胎|輪|油|牌|鎖|電池|零件)|買車(?!票|險|位|庫|燈|殼|胎|輪|牌|鎖|電池|零件)|賣車(?!票|位|庫|燈|殼|胎|輪|牌|鎖|電池|零件)|(?:購入|買了|賣掉|換了).{0,8}(?:汽車|機車|重機)(?!燈|殼|胎|輪|油|牌|鎖|電池|零件|保險)|牽新車(?!去|到|回|出|進|送|維修|保養)|領(?:新車)?牌'),
    '事故傷病': re.compile(r'摔車|車禍|住院|開刀|骨折|重大傷病'),
    '旅行': re.compile(r'出國(?!泰|防部)|返國|旅行(?!前|行程|計畫|規劃|安排|保險|資訊|影片|網站|文章|連結|活動)|旅遊(?!大亨|行程|計畫|規劃|安排|保險|資訊|影片|網站|文章|連結|活動)|搭機|航班'),
    '關係轉折': re.compile(r'開始交往|正式交往|在一起了|分手|結婚|離婚'),
}
# Reject plans, hypothetical mentions, and stories about someone else unless the
# source explicitly identifies the owner. False negatives are preferable here.
import sys
from pathlib import Path as _Path
_ROOT = _Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))
from src.config import Config as _Config

def _self_words_re():
    names = sorted({n for n in _Config.load().all_self_names if n}, key=len, reverse=True)
    return re.compile('|'.join(re.escape(n) for n in names)) if names else re.compile(r'(?!x)x')

SELF_WORDS = _self_words_re()
OTHER_SUBJECT = re.compile(r'他|她|你|朋友|同學|對方|討論|提及|提到|聊到|詢問|聽說|轉述|看到|如何|幫|陪|祝')
NON_ACTUAL = re.compile(r'如果|假如|假設|打算|計[劃畫]|想要|希望|準備|考慮|可能|預計|將會|明年|下個月|尚未|還沒|沒有|未曾|不會|沒(?:有)?(?:入學|畢業|錄取|換車|買車|摔車|車禍|住院|開刀|旅行|分手)')
# Vehicle actions need an unambiguous owner declaration; bare "牽車" also means
# retrieving/moving a parked vehicle, and "換車騎" means borrowing another one.
VEHICLE_OWNER = re.compile(r'(?:(?:表示|回說|說|回覆|回應|回答|確認|告知|透露|宣布|自己|本人|也|則|已經|已|剛剛|剛|終於|順利|成功|正式|當天|今天|又|再))*')
# Scope these exclusions to the owner/action gap. A later question in the same
# sentence must not erase an earlier explicit, completed owner event.
NON_EVENT_GAP = re.compile(
    r'猜測|建議|提議|邀|問|談|聊|怕|擔心|查找|上傳|傳送|傳來|貼出|列出|提供|整理|補充|提醒|替|協助|轉交|的制服|分享一(?:則|篇|個)|'
    r'是否|是不是|能否|差點|險些|未(?:被)?|沒(?:有)?$|即將|將要|要去|要$|想再|想去|想把|只想|有機會|等|會搭|'
    r'奶奶|阿嬤|外婆|母親|媽媽|父親|爸爸|一位|有人|男方|女方|解出內容|保持安靜就|價格|開銷')


def month_index(value):
    return int(value[:4]) * 12 + int(value[5:7]) - 1


def month_text(value):
    y, m = divmod(value, 12)
    return f'{y:04d}-{m+1:02d}'


def parse_period(period):
    p = (period or '').strip()
    if re.fullmatch(r'[0-9]{4}', p):
        y = int(p); a, b = y * 12, y * 12 + 11
    elif re.fullmatch(r'[0-9]{4}-[0-9]{2}(?:~[0-9]{4}-[0-9]{2})?', p):
        ends = p.split('~')
        for end in ends:
            date(int(end[:4]), int(end[5:7]), 1)
        a, b = month_index(ends[0]), month_index(ends[-1])
    elif re.fullmatch(r'[0-9]{4}[春夏秋冬](?:天|季)?', p):
        y = int(p[:4]); m = {'春': 3, '夏': 6, '秋': 9, '冬': 12}[p[4]]
        a, b = y * 12 + m - 1, y * 12 + m + 1
    else:
        raise ValueError('period 請給 YYYY、YYYY-MM、YYYY-MM~YYYY-MM 或 2021秋（冬為該年12月至次年2月）')
    if a > b or a < 1901 * 12 or b >= 9999 * 12:
        raise ValueError('日期範圍請由早到晚，年份限1901～9998')
    return month_text(a), month_text(b)


class Views:
    def __init__(self, api, tk, fc, resolve, out, clip, hidden, max_out):
        self.api, self.tk, self.fc = api, tk, fc
        self.resolve, self.out, self.clip = resolve, out, clip
        self.hidden, self.max_out = hidden, max_out
        self._rank_key = self._group_key = self._search_key = self._monthly_key = None
        self._cites, self._groups, self._search_cache = set(), {}, {}

    def safe(self, value, limit=200):
        text = str(value or '')
        # Check before truncation, including each evidence string independently.
        return self.hidden if self.fc.SECRET.search(text) else self.clip(text, limit)

    def finish(self, lines):
        # Clip on line boundaries so the MAX_OUT truncation never splits a quote
        # or drops the tail of an individual's evidence line.
        result = []
        used = 0
        for line in lines:
            if used + len(line) + 1 > self.max_out - 60:
                result.append('…（已達輸出上限；請縮小範圍或每年件數）')
                break
            result.append(line); used += len(line) + 1
        return self.out('\n'.join(result))

    def _stamp(self, path):
        try:
            s = os.stat(path)
            return [s.st_size, s.st_mtime_ns]
        except OSError:
            return None

    def _db(self, path):
        c = sqlite3.connect(f'file:{path}?mode=ro', uri=True)
        c.execute('PRAGMA query_only=ON')
        return closing(c)

    def _cited(self, res):
        files = [self.api.L2_PERSONS, self.api.L2_YEARS, self.api.L15]
        key = (id(res), *(str(self._stamp(f)) for f in files))
        if self._rank_key != key:
            l2 = self.api._load_l2()
            text = json.dumps(l2, ensure_ascii=False)
            self._cites = set(self.api.EVENT_ID_RE.findall(text)) & res['by_id'].keys()
            self._rank_key = key
        return self._cites

    def rank(self, e, cited):
        # Lexicographic, deterministic ranking. No invented semantic score.
        return (-int(e['id'] in cited), -len(e['evidence']), -len(e['tags']), e['date'], e['id'])

    def event_people(self, e, include_owner=False):
        st = self.api._load_static()
        found = {e['person']} if include_owner and e['person'] else set()
        for p in e['people']:
            if p.get('type') in self.api.NOT_PEOPLE:
                continue
            k = self.api._key(p.get('name', ''))
            who = st['mention_index'].get(k) or self.api._confirmed(
                st['confirmed'].get(k), e['date'], e['person'], e['where'])
            if who and who != 'SELF':
                found.add(who)
        return found

    def _message_rows(self):
        """Use a separately built aggregate index only while its source matches."""
        index = os.path.join(self.api.PROC, 'life_mcp_index.db')
        if os.path.exists(index):
            try:
                with self._db(index) as c:
                    meta = dict(c.execute('SELECT key,value FROM meta'))
                    if json.loads(meta.get('corpus_stamp', 'null')) == self._stamp(self.api.CORPUS):
                        return (c.execute('SELECT * FROM message_month').fetchall(),
                                c.execute('SELECT * FROM group_senders').fetchall())
            except (sqlite3.Error, ValueError):
                pass
        with self._db(self.api.CORPUS) as c:
            monthly = c.execute('SELECT thread_id,substr(ts_local,1,7),count(*),sum(is_self),'
                                'min(ts_local),max(ts_local) FROM messages GROUP BY 1,2').fetchall()
            senders = c.execute('SELECT m.thread_id,substr(m.ts_local,1,7),m.sender_key,m.sender_name,'
                                'count(*),min(m.ts_local),max(m.ts_local) FROM messages m JOIN threads t '
                                'ON m.thread_id=t.thread_id WHERE t.is_group=1 AND m.is_self=0 '
                                'GROUP BY 1,2,3,4').fetchall()
        return monthly, senders

    def message_months(self):
        """Context needs DM counts only, so avoid resolving all group senders."""
        key = str(self._stamp(self.api.CORPUS))
        if self._monthly_key == key:
            return self._monthly
        index = os.path.join(self.api.PROC, 'life_mcp_index.db')
        rows = None
        if os.path.exists(index):
            try:
                with self._db(index) as c:
                    meta = dict(c.execute('SELECT key,value FROM meta'))
                    if json.loads(meta.get('corpus_stamp','null')) == self._stamp(self.api.CORPUS):
                        rows = c.execute('SELECT * FROM message_month').fetchall()
            except (sqlite3.Error,ValueError):
                pass
        if rows is None:
            with self._db(self.api.CORPUS) as c:
                rows=c.execute('SELECT thread_id,substr(ts_local,1,7),count(*),sum(is_self),'
                               'min(ts_local),max(ts_local) FROM messages GROUP BY 1,2').fetchall()
        self._monthly_key,self._monthly = key,rows
        return rows

    def groups(self):
        st = self.api._load_static()
        source_key = (id(st), str(self._stamp(self.api.CORPUS)))
        if source_key == self._group_key:
            return self._groups, self._monthly
        monthly, senders = self._message_rows()
        groups = {}
        for tid, t in st['threads'].items():
            if not t['is_group'] or t['folder'] == 'posts':
                continue
            members = set()
            for p in json.loads(t['participants'] or '[]'):
                if isinstance(p, dict):
                    who = st['reg']['accounts'].get(f"{t['platform']}:{p.get('id')}")
                else:
                    who = st['mention_index'].get(self.api._key(p))
                if who and who != 'SELF' and who in st['reg']['persons']:
                    members.add(who)
            groups[tid] = {'title': t['title'], 'members': members, 'months': [], 'observed': defaultdict(list)}
        for tid, m, n, sn, first, last in monthly:
            if tid in groups:
                groups[tid]['months'].append((m, n, sn or 0, first, last))
        for tid, m, key, name, n, first, last in senders:
            if tid not in groups:
                continue
            who = st['reg']['accounts'].get(key) or st['mention_index'].get(self.api._key(name))
            if not who:
                who = self.api._confirmed(st['confirmed'].get(self.api._key(name)), first, None, groups[tid]['title'])
            if who and who != 'SELF' and who in st['reg']['persons']:
                groups[tid]['members'].add(who)
                groups[tid]['observed'][who].append((m, n, first, last))
        self._group_key, self._groups, self._monthly = source_key, groups, monthly
        return groups, monthly

    def _health(self, a, b):
        ia, ib = month_index(a), month_index(b)
        if not os.path.exists(self.tk.health_db()):
            return '睡眠、靜息心率、步數均無資料'
        with self._db(self.tk.health_db()) as c:
            rows = c.execute('SELECT substr(date,1,7),avg(sleep_h),avg(resting_hr),avg(steps) '
                             'FROM daily WHERE date>=? AND date<? GROUP BY 1 ORDER BY 1',
                             (month_text(ia-3)+'-01', month_text(ib+4)+'-01')).fetchall()
        parts = []
        for col, label, threshold, sign, unit in [(1, '睡眠', .1, 1, 'h'), (2, '靜息', .05, -1, ''), (3, '步數', .1, 1, '')]:
            def avg(lo, hi):
                vals = [r[col] for r in rows if lo <= month_index(r[0]) <= hi and r[col] is not None]
                return sum(vals)/len(vals) if vals else None, len(vals)
            current, _ = avg(ia, ib)
            if current is None:
                parts.append(label+'無資料'); continue
            comparisons = []
            for name, lo, hi in [('前',ia-3,ia-1),('後',ib+1,ib+3)]:
                base, n = avg(lo,hi)
                if n < 3 or not base:
                    comparisons.append(name+'不足'); continue
                delta = (current/base-1)*sign
                state = '持平' if abs(delta) <= threshold else '較好' if delta > 0 else '較差'
                comparisons.append(f'{name}{base:.1f}{state}' if col == 1 else f'{name}{base:.0f}{state}')
            val = f'{current:.1f}' if col == 1 else f'{current:.0f}'
            parts.append(f"{label}{val}{unit}({ '/'.join(comparisons) })")
        return '月均再平均；'+'；'.join(parts)

    def context(self, period):
        try:
            a, b = parse_period(period)
        except ValueError as e:
            return str(e)
        res = self.api._load_results(); cited = self._cited(res)
        evs = sorted([e for e in res['events'] if a <= e['date'][:7] <= b], key=lambda e:self.rank(e,cited))[:5]
        # Six compact sections, with fixed budgets including source labels.
        sections = []
        def section(label, text, source, budget):
            prefix, suffix = label+'：', f'〔{source}〕'
            sections.append(prefix+self.safe(text,budget-len(prefix)-len(suffix))+suffix)
        event_text = '；'.join(e['date'][5:]+' '+self.safe(e['title'],13) for e in evs) or '無事件'
        section('①核心',event_text,'life_timeline',126)
        interests = []
        if os.path.exists(self.tk.google_db()):
            with self._db(self.tk.google_db()) as c:
                interests = c.execute('SELECT month,summary,topics FROM interests_monthly WHERE month BETWEEN ? AND ? ORDER BY month',(a,b)).fetchall()
        topics = Counter(w for _,_,ts in interests for w in json.loads(ts or '[]'))
        summary = self.safe('；'.join('；'.join(json.loads(s or '[]')) for _,s,_ in interests),24)
        concern = summary+'；詞：'+'、'.join(self.safe(w,7) for w,_ in topics.most_common(4)) if interests else '無月摘要'
        section('②關注', concern, 'life_interests', 70)
        st = self.api._load_static(); monthly = self.message_months()
        counts = Counter()
        for tid,m,n,_,_,_ in monthly:
            if a <= m <= b and st['thread_person'].get(tid):
                counts[st['thread_person'][tid]] += n
        section('③密聊', '、'.join(f'{self.safe(p,9)}{n}則' for p,n in counts.most_common(3)) or '無私訊', 'life_messages', 65)
        section('④身心', self._health(a,b), 'life_health', 155)
        import music_api
        if os.path.exists(music_api.DB):
            with self._db(music_api.DB) as c:
                n = c.execute('SELECT sum(plays) FROM monthly WHERE month BETWEEN ? AND ?',(a,b)).fetchone()[0] or 0
                if n:
                    late = c.execute('SELECT sum(plays) FROM hour_profile WHERE month BETWEEN ? AND ? AND hour_local BETWEEN 0 AND 5',(a,b)).fetchone()[0] or 0
                    artists = c.execute('SELECT artist,sum(plays) FROM artist_month WHERE month BETWEEN ? AND ? GROUP BY 1 ORDER BY 2 DESC,1 LIMIT 2',(a,b)).fetchall()
                    section('⑤音樂','Top '+'、'.join(self.safe(p,9) for p,_ in artists)+f'；0–5時{late/n:.0%}(≥30秒)','life_music',60)
        trips = [t for t in self.tk.trips_all() if t['start'][:7] <= b and t['end'][:7] >= a]
        if trips:
            section('⑥旅行','、'.join(t['start'][5:]+' '+self.safe(t['place'],8) for t in trips),'life_trips',45)
        # The fully populated layout is <= 600 characters; no section gets cut off.
        heading = f'【{a}～{b}】引用優先→證據數→情緒標籤數。'
        result = heading+'\n'+'\n'.join(sections)
        assert len(result) <= 600, len(result)
        return self.out(result)

    def shared(self, people, year='', limit=15):
        if not isinstance(people,list) or not 2 <= len(people) <= 5:
            return 'people 請給2～5個不同人的名字'
        if year and not re.fullmatch(r'[0-9]{4}',year):
            return 'year 請給YYYY或空白'
        names, errors = [], []
        for name in people:
            who, cands = self.resolve(name)
            if not who:
                errors.append(f'「{self.safe(name,40)}」有多個候選：'+ '、'.join(self.safe(x,40) for x in cands)+'，請先確認' if cands else f'找不到「{self.safe(name,40)}」，可用life_find_person')
            else:
                names.append(who)
        if errors:
            return self.finish(errors)
        if len(set(names)) != len(names):
            return '解析後有重複的人，請給2～5個不同的人'
        targets = set(names); limit = max(1,min(int(limit),30))
        res = self.api._load_results(); cited = self._cited(res)
        evs = [e for e in res['events'] if not year or e['date'].startswith(year)]
        common = [e for e in evs if targets <= self.event_people(e)]
        groups,_ = self.groups(); gs=[]
        for tid,g in groups.items():
            ms = [r for r in g['months'] if (not year or r[0].startswith(year)) and r[2]>0]
            if targets <= g['members'] and ms:
                gs.append((tid,g,ms))
        gs.sort(key=lambda row:(-sum(r[2] for r in row[2]),row[0]))
        out = [f"【共同脈絡】{'、'.join(self.safe(n,40) for n in names)}｜{year or '全期'}",
               '同群＝匯出名單或可解析發言者；月份／訊息量是本人有發言的月份，不證明同時在線或當年已入群。',
               '【①同群】'+(f'{len(gs)}群，列前{limit}' if gs else '沒有可確認群組')]
        group_budget=8000
        for tid,g,ms in gs[:limit]:
            members = sorted(g['members'])
            group_id=hashlib.sha256(tid.encode()).hexdigest()[:16]
            line=(f"- {self.safe(g['title'],70)} [群組:{group_id}]｜可解析成員{len(members)}人（最多列40人）："+
                       '、'.join(self.safe(n,35) for n in members[:40])+('…' if len(members)>40 else '')+
                       '｜本人發言月份：'+'、'.join(f'{m}(全群{n}/自己{sn})' for m,n,sn,_,_ in ms))
            if group_budget<150:
                out.append('…同群清單已達篇幅上限，可縮小year或limit');break
            line=self.clip(line,min(2000,group_budget))
            out.append(line);group_budget-=len(line)
        out.append(f'【②people欄同時提及的事件】{len(common)}件（按代表性列前{limit}）')
        for e in sorted(common,key=lambda e:self.rank(e,cited))[:limit]:
            out.append(f"- {e['date']} [{e['id']}] {self.safe(e['title'],100)}")
        # An edge needs >=2 distinct events/groups; one group contributes once,
        # regardless of messages/months. Exclude SELF, which is the hub of all DMs.
        edges = {p:Counter() for p in targets}
        proof = {p:defaultdict(list) for p in targets}
        for e in evs:
            ps = self.event_people(e,True)-{self.api.SELF,'SELF'}
            for p in targets & ps:
                for q in ps-targets:
                    edges[p][q]+=1; proof[p][q].append(f"事件{e['date']}[{e['id']}]")
        for tid,g in groups.items():
            if not any(sn>0 and (not year or m.startswith(year)) for m,_,sn,_,_ in g['months']):
                continue
            for p in targets & g['members']:
                for q in g['members']-targets-{self.api.SELF,'SELF'}:
                    edges[p][q]+=1; proof[p][q].append('同群'+self.safe(g['title'],25))
        intersection = set.intersection(*(set(q for q,n in edges[p].items() if n>=2) for p in names))
        out.append('【③交集的人／2-hop線索】每人每條邊≥2個不同事件或群組；不代表介紹人。')
        edge_budget=8000
        for q in sorted(intersection,key=lambda q:(-min(edges[p][q] for p in names),q))[:limit]:
            line='- '+self.safe(q,40)+'：'+'；'.join(self.safe(p,30)+f'↔{edges[p][q]}次，'+proof[p][q][0] for p in names)
            if len(line)>edge_budget:
                out.append('…交集清單已達篇幅上限，可縮小year或limit');break
            out.append(line);edge_budget-=len(line)
        if not intersection:
            out.append('沒有達門檻的共同對象')
        clues = [(e['date'],f"事件[{e['id']}] {self.safe(e['title'],90)}") for e in common if len(e['date'])==10]
        undated_groups=[]
        for _,g,ms in gs:
            active={r[0] for r in ms}
            observed=[{r[0] for r in g['observed'].get(p,[])} for p in names]
            together=set.intersection(active,*observed)
            if together:
                first_month=min(together)
                first=max(min(r[2][:10] for r in g['observed'][p] if r[0]==first_month) for p in names)
                clues.append((first,'群組'+self.safe(g['title'],70)+'（截至此日，指定的人在該月各自有發言；不表示同日同框或相識）'))
            else:
                undated_groups.append(self.safe(g['title'],60))
        out.append('【④首次共同出現線索】')
        if clues:
            d,where = min(clues)
            out.append(f'{d} {where}；可能是同框線索，不能據此斷言透過誰認識。')
        else:
            out.append('沒有可確認日期或場合；無法推定如何認識。')
        if undated_groups:
            out.append('只有匯出同群名單、沒有可確認共同發言日期：'+'、'.join(undated_groups[:5]))
        return self.finish(out)

    def terms(self, topic, synonyms):
        topic = (topic or '').strip()
        extras = [s.strip() for s in re.split(r'[,，、;；\s]+', synonyms or '') if s.strip()]
        if not topic or len(topic)>80 or len(extras)>20 or any(len(t)>80 for t in extras):
            raise ValueError('topic請給1～80字；synonyms以逗號或空白分隔，最多20詞、每詞80字')
        return list(dict.fromkeys([topic,*SYNONYMS.get(topic,[]),*extras]))

    def search_counts(self, terms):
        key = str(self._stamp(self.tk.google_db()))
        if key != self._search_key:
            self._search_key, self._search_cache = key, {}
        cache_key = tuple(terms)
        if cache_key in self._search_cache:
            return self._search_cache[cache_key]
        if not os.path.exists(self.tk.google_db()):
            return {},False
        # instr treats % and _ literally. Count a search only once even when
        # several synonyms match. Do not count visited websites or YouTube.
        with self._db(self.tk.google_db()) as c:
            cond = ' OR '.join('instr(lower(text),lower(?))>0' for _ in terms)
            counts = dict(c.execute("SELECT substr(date,1,4),count(*) FROM activity WHERE product='Search' AND kind='search' AND ("+cond+') GROUP BY 1',terms))
        value = (counts,True)
        if len(self._search_cache)>=32:
            self._search_cache.clear()
        self._search_cache[cache_key]=value
        return value

    def topic(self, topic, synonyms='', limit_per_year=3):
        try:
            terms = self.terms(topic,synonyms)
        except ValueError as e:
            return str(e)
        limit = max(1,min(int(limit_per_year),5))
        res = self.api._load_results(); cited = self._cited(res)
        years=defaultdict(list)
        for e in res['events']:
            text = '\n'.join([e['title'],e['summary'],e['self'],*e['evidence']]).casefold()
            if any(t.casefold() in text for t in terms) and re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}',e['date']):
                years[e['date'][:4]].append(e)
        searches,available = self.search_counts(terms)
        all_events = [e for es in years.values() for e in es]
        dates = sorted(e['date'] for e in all_events)
        out = [f'【主題】{self.safe(topic,80)}｜比對詞：'+ '、'.join(self.safe(t,80) for t in terms),
               '範圍：L1標題／摘要／本人立場／證據；字面包含任一詞。搜尋只計Google Search/search，每筆去重。',
               f"【總覽】首次{dates[0] if dates else '無'}；最近{dates[-1] if dates else '無'}；事件{len(all_events)}件。",
               '年份｜事件數｜搜尋數']
        for y in sorted(set(years)|set(searches)):
            out.append(f"{y}｜{len(years[y])}｜{searches.get(y,0) if available else '無資料'}")
        if not years and not searches:
            out.append('沒有符合事件或搜尋紀錄。')
        out.append('【各年代表事件】被L1.5/L2引用優先→證據數→情緒標籤數→日期；只是可查證的轉折候選。')
        for y,events in sorted(years.items()):
            out.append(f'【{y}】')
            for e in sorted(events,key=lambda e:self.rank(e,cited))[:limit]:
                who = e['person'] or e['where'] or '對象未記'
                quote = next((q for q in e['evidence'] if any(t.casefold() in q.casefold() for t in terms)),next(iter(e['evidence']),''))
                out.append(f"- {e['date']} [{e['id']}] 對象：{self.safe(who,70)}｜{self.safe(e['title'],60)}；{self.safe(e['summary'],110)}")
                out.append('  語句／立場：'+self.safe(e['self'],80) if e['self'] else '  語句／立場：未記')
                out.append('  evidence：「'+self.safe(quote,120)+'」' if quote else '  evidence：未收錄引文')
        out.append('【變化（只比事實）】')
        if len(years)<2 or len(all_events)<3:
            out.append('資料不足以描述演變；字面命中不代表贊同、親身經歷或想法改變。')
        else:
            ys=sorted(years); peak=max(ys,key=lambda y:(len(years[y]),y))
            out.append(f'{ys[0]}年首次有記錄；{peak}年命中最多({len(years[peak])}件)；{ys[-1]}年有{len(years[ys[-1]])}件。')
            for y in [ys[0],ys[-1]]:
                peers=Counter(e['person'] for e in years[y] if e['person'])
                out.append(f'{y}主要私訊對象：'+('、'.join(self.safe(p,30)+f'({n}件)' for p,n in peers.most_common(3)) or '沒有私訊對象'))
            out.append('以上只描述紀錄頻率與對象差異；匯出量不同會影響件數，不能推定心理原因。')
        return self.finish(out)

    def milestone(self, e):
        text=e['title']+'。'+e['summary']
        # Positive first-person subject and completed-looking, nonhypothetical
        # clause are mandatory. Evidence can corroborate but not create a date.
        for clause in re.split(r'[。！？\n]',text):
            if not SELF_WORDS.search(clause) or NON_ACTUAL.search(clause):
                continue
            for kind,pattern in MILESTONES.items():
                for hit in pattern.finditer(clause):
                    owners=list(SELF_WORDS.finditer(clause[:hit.start()]))
                    if not owners:
                        continue
                    gap=clause[owners[-1].end():hit.start()]
                    if len(gap)<=12 and not OTHER_SUBJECT.search(gap) and not NON_EVENT_GAP.search(gap):
                        if kind == '車輛' and not VEHICLE_OWNER.fullmatch(gap):
                            continue
                        # A named third party between the owner and action is
                        # not an owner event, even when the clause is very short.
                        others=[e.get('person','')]+[p.get('name','') for p in e.get('people',[]) if p.get('type') not in self.api.NOT_PEOPLE]
                        if any(name and not SELF_WORDS.search(name) and name in gap for name in others):
                            # In "owner 與 partner 開始交往", the named partner
                            # is the object, while the owner remains the subject.
                            if kind != '關係轉折' or not re.fullmatch(r'(?:已|剛|自己|本人|表示|說|也|則)*(?:與|和)[^，；。]{1,8}',gap):
                                continue
                        # A certificate discussion is not graduation; receipt is.
                        if kind == '學業' and clause[hit.end():].startswith('證書') and not gap.endswith('領取'):
                            continue
                        if kind == '學業' and (clause[hit.end():].startswith(('與口試加油','相關安排','潮')) or gap.endswith('同意')):
                            continue
                        if kind == '旅行' and (clause[hit.end():].startswith(('時要','能不能')) or '忙減重' in gap):
                            continue
                        if kind == '旅行' and '是人生' in clause[hit.end():hit.end()+16]:
                            continue
                        return kind
        return ''

    def anniversaries(self, value='', window_days=3, years_back=12):
        today=datetime.now(ZoneInfo('Asia/Taipei')).date()
        value=(value or '').strip()
        try:
            if not value:
                anchor=today
            elif re.fullmatch(r'[0-9]{2}-[0-9]{2}',value):
                m,d=map(int,value.split('-')); date(2000,m,d)
                # MM-DD Feb29 stays valid in non-leap current years.
                anchor=None
            elif re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}',value):
                anchor=date.fromisoformat(value)
            else:
                raise ValueError()
        except ValueError:
            return 'date請給有效的MM-DD或YYYY-MM-DD；空白用台灣今天'
        window,back=int(window_days),int(years_back)
        if not 0<=window<=31 or not 1<=back<=50:
            return 'window_days限0～31；years_back限1～50'
        ay,am,ad=(anchor.year,anchor.month,anchor.day) if anchor else (today.year,m,d)
        # Only a yearless Feb29 uses a midpoint in non-leap historical years.
        # Full YYYY-MM-DD input retains its existing actual-date-only behavior.
        yearless_feb29 = anchor is None and (am,ad) == (2,29)
        def in_window(ds):
            try:
                dd=date.fromisoformat(ds)
            except ValueError:
                return False
            if not 1<=ay-dd.year<=back:
                return False
            for cy in [dd.year-1,dd.year,dd.year+1]:
                if yearless_feb29 and not isleap(cy):
                    # Half-day precision keeps both sides symmetric; ±0 has no
                    # actual date in non-leap years, rather than becoming Feb28.
                    distance=abs(2*(dd-date(cy,2,28)).days-1)
                    if distance<=2*window:
                        return True
                else:
                    try:
                        if abs((dd-date(cy,am,ad)).days)<=window:
                            return True
                    except ValueError:
                        pass
            return False
        res=self.api._load_results(); cited=self._cited(res)
        buckets=defaultdict(list)
        for e in res['events']:
            if in_window(e['date']):
                buckets[int(e['date'][:4])].append(e)
        baseline=f'{ay:04d}-{am:02d}-{ad:02d}'
        policy='每個事件的N年前按實際年份計；跨年照實際月日計，2/29不移到2/28。'
        if yearless_feb29:
            if not isleap(ay):
                baseline=f'02-29（{ay}年無此日）'
            policy='每個事件的N年前按實際年份計；2/29視窗以各歷史年份的實際2/29為中心，非閏年以2/28與3/1之間為中心（±0日無事件）。'
        out=[f'【歷史上的這週】基準{baseline}（Asia/Taipei）；±{window}日，前{back}年（不含基準年）',
             policy,
             '排序：保守里程碑優先→L1.5/L2引用→證據數→情緒標籤數；每年最多3件。']
        for y,events in sorted(buckets.items(),reverse=True):
            out.append(f'【{ay-y}年前｜{y}】')
            for e in sorted(events,key=lambda e:(-bool(self.milestone(e)),*self.rank(e,cited)))[:3]:
                mark=self.milestone(e)
                out.append(f"- {e['date']} [{e['id']}] {self.safe(e['title'],90)}｜{self.safe(e['summary'],140)}"+(f'〔里程碑候選：{mark}〕' if mark else ''))
        if not buckets:
            out.append('這個日期範圍沒有L1事件。')
        out.append('【里程碑】只收明示本人且無計畫／假設／否定詞的學業、車輛、事故傷病、旅行、關係轉折；仍需本人確認。')
        # Trusted trips and flight dates are independent of L1 coverage.
        trips=self.tk.trips_all()
        for t in trips:
            if in_window(t['start']) or in_window(t['end']):
                y=int(t['start'][:4])
                out.append(f"- {ay-y}年前 {t['start']}～{t['end']} 旅行：{self.safe(t['place'],70)}（{self.safe(t['status'],45)}）〔life_trips〕")
        if os.path.exists(self.tk.google_db()):
            with self._db(self.tk.google_db()) as c:
                flights=c.execute('SELECT date,flight,origin,dest FROM flights ORDER BY date').fetchall()
            for d,f,o,to in flights:
                if in_window(d):
                    out.append(f'- {ay-int(d[:4])}年前 {d} 航班：{self.safe(f,20)} {self.safe(o,30)}→{self.safe(to,30)}〔life_trips〕')
        # L2/L3 changes only nominate currently valid, dated L1 evidence. Never
        # output whole objects (relation labels / blind-test answers / tokens).
        nominations=[]
        l2=self.api._load_l2()
        for story in l2['persons'].values():
            nominations += [('L2',p.get('event_ids',[])) for p in story.get('turning_points',[]) if isinstance(p,dict)]
        final=(self.api._read_ok(self.api.L3_FINAL).get('manual') or {}).get('result') or {}
        nominations += [('L3',p.get('event_ids',[])) for p in final.get('changes',[]) if isinstance(p,dict)]
        seen=set()
        for source,ids in nominations:
            for eid in ids:
                e=res['by_id'].get(eid)
                if e and eid not in seen and in_window(e['date']) and self.milestone(e):
                    seen.add(eid)
                    out.append(f"- {ay-int(e['date'][:4])}年前 {e['date']} [{eid}] {self.safe(e['title'],90)}〔{source}引用的L1里程碑候選〕")
        out.append('無明確資料就不推定里程碑；關鍵詞可能漏掉事件。旅行與L2/L3線索另列，不計每年3件L1限額。')
        return self.finish(out)
