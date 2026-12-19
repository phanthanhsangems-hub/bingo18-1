"""P308: watcher phat hien MAT MANG, canh gac "khong co vong thanh cong", thu lai ket noi.

Boi canh: 18/12 21:00-22:08 va 19/12 16:37-17:40 may nha mat mang (DNS/timeout) trong khi
watcher van "chay" — watchdog cu chi bat vong lap DUNG, khong bat vong lap quay ma loi.
"""
import inspect, os, sys
from unittest import mock
os.environ.setdefault('DATABASE_URL', '')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import psycopg2
import giam_sat_mang as G

DAT = HONG = 0
def kiem(t, ok, ct=''):
    global DAT, HONG
    if ok: DAT += 1
    else: HONG += 1
    print(f"  {'DAT ' if ok else 'HONG'} {t}" + ('' if ok else f" -> {ct}"))

class Dongho:
    def __init__(s, t=1000.0): s.t = t
    def __call__(s): return s.t
    def tien(s, g): s.t += g

print("=== 1. TheoDoiMang: vao / ra trang thai mat mang ===")
d = Dongho(); m = G.TheoDoiMang(dong_ho=d)
kiem("luc dau khong mat mang", not m.mat_mang())
d.tien(60);  kiem("loi 60s: chua tinh la mat mang", m.ghi_loi() is False and not m.mat_mang())
d.tien(70);  kiem("loi 130s: vao trang thai mat mang (tra True 1 lan)", m.ghi_loi() is True and m.mat_mang())
d.tien(55);  kiem("loi tiep: khong bao lai", m.ghi_loi() is False and m.mat_mang())
kiem("do dai mat mang tinh tu lan thanh cong cuoi", m.giay_mat() == 185, m.giay_mat())
d.tien(15);  kiem("thanh cong tra ve so giay da mat (200)", m.ghi_thanh_cong() == 200)
kiem("sau khi ve: het mat mang", not m.mat_mang())
kiem("thanh cong tiep theo: 0 (khong co dot mat nao)", m.ghi_thanh_cong() == 0)

print("=== 2. cho chap chon ngan khong tinh la mat mang ===")
d = Dongho(); m = G.TheoDoiMang(dong_ho=d)
d.tien(30); m.ghi_loi(); d.tien(30); m.ghi_loi()
d.tien(10); kiem("loi 70s roi ve: tra 0 (khong bu, khong bao)", m.ghi_thanh_cong() == 0)
d.tien(10); kiem("loi le khong lam 'mat mang' khi truoc do vua thanh cong",
                  m.ghi_loi() is False and not m.mat_mang())

print("=== 3. canh gac: khong co vong thanh cong >10 phut ===")
d = Dongho(); m = G.TheoDoiMang(dong_ho=d)
thong = lambda: True
mat = lambda: False
d.tien(599); kiem("599s: chua lam gi", m.hanh_dong_canh_gac(thong) == 'khong')
d.tien(2);   kiem("601s, mang thong: khoi dong lai (tien trinh ket)", m.hanh_dong_canh_gac(thong) == 'khoi_dong_lai')
kiem("601s, mang that su dut: CHO, khong khoi dong lai (vo ich)", m.hanh_dong_canh_gac(mat) == 'cho_mang')
m.ghi_thanh_cong()
kiem("co vong thanh cong: het canh bao", m.hanh_dong_canh_gac(mat) == 'khong')
d.tien(2000); m.hoan(900)
kiem("dang cho co chu dich (lui dan sai mat khau): bo qua", m.hanh_dong_canh_gac(thong) == 'khong')
d.tien(901)
kiem("het han hoan: canh gac hoat dong lai", m.hanh_dong_canh_gac(thong) == 'khoi_dong_lai')
m.ghi_thanh_cong()
kiem("thanh cong xoa han hoan", m.hoan_den == 0)

print("=== 4. mang_thong: DNS + TCP toi DB ===")
with mock.patch('socket.create_connection', side_effect=OSError('Name or service not known')):
    kiem("DNS hong -> False", G.mang_thong('h', 6543) is False)
with mock.patch('socket.create_connection', return_value=mock.MagicMock()) as cc:
    kiem("noi duoc -> True", G.mang_thong('h', 6543) is True and cc.call_count == 1)
kiem("khong host -> False (khong nem loi)", G.mang_thong('', 5432) is False)

print("=== 5. phan loai loi: tam thoi hay xac thuc ===")
kiem("bat tay Supavisor la tam thoi", G.loi_tam_thoi(psycopg2.OperationalError("server didn't return client encoding")))
kiem("timeout la tam thoi", G.loi_tam_thoi(psycopg2.OperationalError('connection to server failed: timeout expired')))
kiem("DNS la tam thoi", G.loi_tam_thoi(psycopg2.OperationalError('could not translate host name "x" to address: Name or service not known')))
kiem("het slot la tam thoi", G.loi_tam_thoi(psycopg2.OperationalError('FATAL: (EMAXCONNSESSION) max clients reached')))
kiem("sai mat khau KHONG tam thoi", not G.loi_tam_thoi(psycopg2.OperationalError('password authentication failed')))
kiem("circuit breaker KHONG tam thoi", not G.loi_tam_thoi(psycopg2.OperationalError('FATAL: (ECIRCUITBREAKER) too many auth errors')))
kiem("loi_xac_thuc doi nghich", G.loi_xac_thuc(psycopg2.OperationalError('Tenant or user not found')))

print("=== 6. thu_ket_noi_lai (dung cho --mode gaps / bulk / test) ===")
het = psycopg2.OperationalError("server didn't return client encoding")
ngu = []
kq = G.thu_ket_noi_lai(mock.Mock(side_effect=[het, het, 'CONN']), lan_thu=5, ngu=ngu.append)
kiem("loi tam thoi 2 lan roi duoc", kq == 'CONN')
kiem("cho 2s roi 4s", ngu == [2, 4], ngu)
ngu = []; f = mock.Mock(side_effect=het)
try: G.thu_ket_noi_lai(f, lan_thu=4, ngu=ngu.append); ok = False
except psycopg2.OperationalError: ok = f.call_count == 4
kiem("loi mai mai: thu du 4 lan roi nem loi goc", ok, f.call_count)
kiem("lan cuoi khong ngu them", ngu == [2, 4, 8], ngu)
f = mock.Mock(side_effect=psycopg2.OperationalError('password authentication failed'))
try: G.thu_ket_noi_lai(f, lan_thu=5, ngu=lambda s: None); ok = False
except psycopg2.OperationalError: ok = f.call_count == 1
kiem("sai mat khau: nem ngay, khong thu lai (tranh khoa Supabase)", ok, f.call_count)
f = mock.Mock(side_effect=ValueError('x'))
try: G.thu_ket_noi_lai(f, lan_thu=5, ngu=lambda s: None); ok = False
except ValueError: ok = f.call_count == 1
kiem("loi khac (khong phai OperationalError): nem ngay", ok)

print("=== 7. noi vao sync_to_supabase ===")
import sync_to_supabase as S
kiem("co THEO_DOI dung chung", isinstance(S.THEO_DOI, G.TheoDoiMang))
with mock.patch.object(S.psycopg2, 'connect', side_effect=[het, het, mock.MagicMock()]) as c, \
     mock.patch('time.sleep'):
    S.get_conn_thu_lai()
    kiem("get_conn_thu_lai thu lai khi bat tay hong", c.call_count == 3)
for ten in ('mode_test', 'mode_bulk', 'mode_gaps'):
    src = inspect.getsource(getattr(S, ten))
    kiem(f"{ten} dung get_conn_thu_lai", 'get_conn_thu_lai()' in src and 'get_conn()' not in src)
w = inspect.getsource(S.mode_watch)
kiem("mode_watch ghi thanh cong sau get_last_draw_id", 'THEO_DOI.ghi_thanh_cong()' in w)
kiem("mode_watch ghi loi o nhanh loi ket noi DB", 'THEO_DOI.ghi_loi()' in w)
kiem("mode_watch bu ngay khi mang ve (last_fill_time = 0)", 'last_fill_time = 0' in w)
kiem("mode_watch hoan canh gac khi lui dan xac thuc", 'THEO_DOI.hoan(' in w)
kiem("luong canh gac goi _canh_gac_mang", '_canh_gac_mang()' in inspect.getsource(S._canh_gac))
kiem("nguong canh gac moi nho hon cu", G.NGUONG_CANH_GAC < S.WATCHDOG_GIAY)

print("=== 8. _canh_gac_mang hanh vi ===")
def chay(mang, watchdog, troi=700):
    dh = Dongho(); th = G.TheoDoiMang(dong_ho=dh); dh.tien(troi)
    env = {'BINGO_WATCHDOG': '1'} if watchdog else {}
    with mock.patch.object(S, 'THEO_DOI', th), \
         mock.patch.dict(os.environ, env, clear=False), \
         mock.patch.object(G, 'mang_thong', return_value=mang), \
         mock.patch.object(S.os, '_exit') as ex, mock.patch.object(S.logging, 'shutdown'), \
         mock.patch.object(S.logger, 'error') as le:
        if not watchdog: os.environ.pop('BINGO_WATCHDOG', None)
        S._CANH_GAC_MANG['luc_bao'] = 0.0
        S._canh_gac_mang()
        return ex, le
ex, le = chay(mang=True, watchdog=True)
kiem("mang thong + 10 phut khong DB + BINGO_WATCHDOG=1: thoat ma 75", ex.call_count == 1 and ex.call_args[0][0] == 75)
ex, le = chay(mang=False, watchdog=True)
kiem("mang that su dut: KHONG thoat, chi ghi MAT MANG", ex.call_count == 0 and 'MAT MANG' in le.call_args[0][0])
ex, le = chay(mang=True, watchdog=False)
kiem("chay tay (khong BINGO_WATCHDOG): KHONG thoat, chi ghi loi", ex.call_count == 0 and le.call_count == 1)
ex, le = chay(mang=True, watchdog=True, troi=100)
kiem("duoi 10 phut: im lang", ex.call_count == 0 and le.call_count == 0)

print("=== 9. mo phong vong watch: mat mang 200s roi ve -> bu ky NGAY ===")
dh = Dongho(1000.0); th = G.TheoDoiMang(dong_ho=dh)
goi_fill = []; goi_vl = []; tin = []
def gld(conn):
    if 1100 <= dh() < 1300: raise psycopg2.OperationalError('could not translate host name "x": Name or service not known')
    return 100
def gns(last):
    if dh() > 1500: raise KeyboardInterrupt
    return []
class TH:
    def __init__(s, target=None, args=(), kwargs=None, daemon=None, name=None): s.t, s.a = target, args
    def start(s):
        if s.t is S._bao_mang_ve: s.t(*s.a)       # chay dong bo de thu tin
with mock.patch.object(S, 'THEO_DOI', th), \
     mock.patch.object(S, 'get_conn', return_value=mock.MagicMock()), \
     mock.patch.object(S, 'get_last_draw_id', side_effect=gld), \
     mock.patch.object(S, 'get_new_since', side_effect=gns), \
     mock.patch.object(S, 'thu_gui_lai_tin_cho'), mock.patch.object(S, 'sua_gio_le'), \
     mock.patch.object(S, 'fill_gaps', side_effect=lambda c, lookback=0: goi_fill.append(dh()) or 0), \
     mock.patch.object(S, 'va_lo_hong_tu_vietlott', side_effect=lambda c, k, lookback=300, toi_da=10: goi_vl.append((dh(), toi_da)) or []), \
     mock.patch.object(S, '_tg_send', side_effect=lambda t: tin.append(t) or True), \
     mock.patch.object(S.threading, 'Thread', TH), \
     mock.patch.object(S.time, 'sleep', side_effect=dh.tien), \
     mock.patch.object(S.time, 'time', side_effect=dh):
    S.mode_watch()
kiem("fill_gaps chay luc khoi dong (t=1000)", goi_fill and goi_fill[0] == 1000, goi_fill)
sau = [t for t in goi_fill if 1300 <= t < 1400]
kiem("fill_gaps chay NGAY sau khi mang ve (trong 100s), khong cho toi t=1600", len(sau) == 1, goi_fill)
kiem("hoi Vietlott toi 40 ky ngay luc do, 10 ky khi binh thuong",
     any(t < 1400 and n == 40 for t, n in goi_vl) and goi_vl[0][1] == 10, goi_vl)
kiem("khong tin Telegram khi mat < 5 phut", tin == [], tin)

with mock.patch.object(S, '_tg_send') as tg:
    S._bao_mang_ve(1500)
    kiem("tin 'mang da ve' co so phut mat", tg.call_count == 1 and '25 phút' in tg.call_args[0][0], tg.call_args)
with mock.patch.object(S, '_tg_send', side_effect=RuntimeError('x')):
    try: S._bao_mang_ve(600); ok = True
    except Exception: ok = False
    kiem("Telegram loi khong lam chet luong bao", ok)

print("=== 10. nhip tim cho dich vu ngoai may ===")
class THS:
    def __init__(s, target=None, **k): s.t = target
    def start(s): s.t()
def ping(url, vl_loi=0, cach=999):
    S._VL_LOI['lien_tiep'] = vl_loi
    S._NHIP_TIM['luc'] = S.time.time() - cach
    with mock.patch.object(S, 'HEARTBEAT_URL', url), \
         mock.patch.object(S.threading, 'Thread', THS), \
         mock.patch.object(S.requests, 'get') as g:
        S._ping_nhip_tim()
        n = g.call_count
    S._VL_LOI['lien_tiep'] = 0
    return n
kiem("khong dat HEARTBEAT_URL: khong gui gi", ping('') == 0)
kiem("co URL, binh thuong: gui 1 lan", ping('https://hc.example/x') == 1)
kiem("gui chua toi 60s: bo qua", ping('https://hc.example/x', cach=30) == 0)
kiem("Vietlott dang loi mang lien tiep: KHONG gui nhip (de dich vu ngoai bao)", ping('https://hc.example/x', vl_loi=3) == 0)
with mock.patch.object(S, 'HEARTBEAT_URL', 'https://hc.example/x'), mock.patch.object(S.threading, 'Thread', THS), \
     mock.patch.object(S.requests, 'get', side_effect=OSError('down')):
    S._NHIP_TIM['luc'] = 0
    try: S._ping_nhip_tim(); ok = True
    except Exception: ok = False
    kiem("loi mang khi ping khong lam chet watcher", ok)
kiem("mode_watch goi _ping_nhip_tim", '_ping_nhip_tim()' in inspect.getsource(S.mode_watch))

print(f"\nDAT: {DAT}   HONG: {HONG}")
sys.exit(1 if HONG else 0)
