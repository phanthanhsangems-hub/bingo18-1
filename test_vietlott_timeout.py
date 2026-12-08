"""P305: Vietlott timeout lien tuc -> lui nhip, lam moi phien HTTP, khong blacklist ky."""
import os, sys
from unittest import mock
os.environ.setdefault('DATABASE_URL', '')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import requests
import sync_to_supabase as S
DAT = HONG = 0
def kiem(t, ok, ct=''):
    global DAT, HONG
    if ok: DAT += 1
    else: HONG += 1
    print(f"  {'DAT ' if ok else 'HONG'} {t}" + ('' if ok else f" -> {ct}"))
class R:
    def __init__(s, code, text=''): s.status_code = code; s.text = text
def reset():
    S._VL_LOI.update(lien_tiep=0, tu=0.0)
    S._VL_BAO.update(loai=None, luc=0.0)
TO = requests.exceptions.ReadTimeout('timed out')

print("=== 1. nhip hoi lui dan khi loi mang lien tiep ===")
kiem("0-2 loi: giu 10s", [S.cho_sau_loi(n) for n in (0, 1, 2)] == [10, 10, 10])
kiem("3,4,5 loi: 20/40/80s", [S.cho_sau_loi(n) for n in (3, 4, 5)] == [20, 40, 80])
kiem("tran 120s", S.cho_sau_loi(6) == 120 and S.cho_sau_loi(50) == 120)
kiem("tran nho hon watchdog", S.CHO_TOI_DA * 3 < S.WATCHDOG_GIAY)

print("=== 2. homepage timeout: dem loi, lam moi phien o lan thu 3 ===")
reset()
cu = S._session
with mock.patch.object(S, '_session') as ss:
    ss.get.side_effect = TO
    kq = [S.fetch_homepage() for _ in range(2)]
    kiem("2 loi: tra [] va dem = 2", kq == [[], []] and S._VL_LOI['lien_tiep'] == 2, S._VL_LOI)
    kiem("2 loi: chua lam moi phien", S._session is ss)
    S.fetch_homepage()
    kiem("lan 3: dem = 3 va da thay phien", S._VL_LOI['lien_tiep'] == 3 and S._session is not ss)
    ss.close.assert_called_once()
kiem("phien moi giu header", S._session.headers.get('User-Agent') == S.HEADERS['User-Agent'])
S._session = cu
kiem("timeout dung (ket noi, doc)", S.VL_TIMEOUT == (6, 12))

print("=== 3. Vietlott tra loi (ke ca HTTP loi) -> xoa bo dem ===")
reset(); S._VL_LOI['lien_tiep'] = 5
with mock.patch.object(S, '_session') as ss:
    ss.get.return_value = R(503)
    S.fetch_homepage()
kiem("503 van la mang thong -> dem = 0", S._VL_LOI['lien_tiep'] == 0, S._VL_LOI)

print("=== 4. trang ky timeout -> LIMIT, KHONG None (khong blacklist) ===")
reset()
with mock.patch.object(S, '_session') as ss:
    ss.get.side_effect = TO
    kq = S.fetch_detail(5, tries=1)
kiem("tra LIMIT", kq == S.LIMIT, kq)
with mock.patch.object(S, '_session') as ss:
    ss.get.side_effect = ValueError('x')
    kiem("ValueError -> None", S.fetch_detail(5, tries=1) is None)

print("=== 5. va_lo_hong: timeout khong ghi 'Vietlott khong co' ===")
reset()
class Cur:
    def __init__(s): s.q = 0
    def execute(s, *a): s.q += 1
    def fetchone(s): return (100,)
    def fetchall(s): return [(100,)]
class Conn:
    def cursor(s): return Cur()
khong_co = set(); S._VIETLOTT_NGHI[0] = 0.0
with mock.patch.object(S, 'fetch_detail', return_value=S.LIMIT), mock.patch('time.sleep'):
    kq = S.va_lo_hong_tu_vietlott(Conn(), khong_co, lookback=3)
kiem("khong_co van rong", khong_co == set(), khong_co)
kiem("nghi 30 phut", S._VIETLOTT_NGHI[0] > 0)
S._VIETLOTT_NGHI[0] = 0.0

print("=== 6. get_new_since: homepage loi mang -> chi do 1 trang ky ===")
reset()
def home_loi():
    S._VL_LOI['lien_tiep'] += 1
    return []
with mock.patch.object(S, 'fetch_homepage', side_effect=home_loi), \
     mock.patch.object(S, 'fetch_nguon_phu', return_value=[]), \
     mock.patch.object(S, 'fetch_detail', return_value=None) as fd:
    S.get_new_since(10)
kiem("chi 1 lan fetch_detail", fd.call_count == 1, fd.call_count)
reset()
with mock.patch.object(S, 'fetch_homepage', return_value=[]), \
     mock.patch.object(S, 'fetch_nguon_phu', return_value=[]), \
     mock.patch.object(S, 'fetch_detail', return_value=None) as fd:
    S.get_new_since(10)
kiem("homepage rong (khong loi mang) -> P308: dung o ky thieu dau tien (1 lan hoi)", fd.call_count == 1, fd.call_count)

print("=== 7. vong watch ===")
src = open('sync_to_supabase.py', encoding='utf-8').read()
i = src.index('def mode_watch'); j = src.index('def mode_backfill', i)
mw = src[i:j]
kiem("ngu theo cho_sau_loi, khong con FETCH_INTERVAL co dinh", 'time.sleep(cho_sau_loi(' in mw and 'time.sleep(FETCH_INTERVAL)' not in mw)
kiem("log 'khong tra loi' thay vi 'khong co ky moi' khi loi mang", 'Vietlott không trả lời' in mw)
kiem("fill_gaps (GitHub) khong nam trong nhanh elif", mw.index('fill_gaps(conn') > mw.index('Vietlott không trả lời'))
print(f"\nDAT: {DAT}   HONG: {HONG}")
sys.exit(1 if HONG else 0)
