"""P308: DB dung #199961 08/12 (thieu 7 ky) + ky #199957 bi nhay qua.
Lop 1 chi nhan ky LIEN TIEP · lop 2 nguon phu khi Vietlott tra trang cu · lop 5 bu ky thieu."""
import os, sys, time, json, tempfile
from datetime import datetime
from unittest import mock
os.environ.setdefault('DATABASE_URL', '')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sync_to_supabase as S
import gio_ky as G
DAT = HONG = 0
def kiem(t, ok, ct=''):
    global DAT, HONG
    if ok: DAT += 1
    else: HONG += 1
    print(f"  {'DAT ' if ok else 'HONG'} {t}" + ('' if ok else f" -> {ct}"))
def d(n, nums=(1, 2, 3)):
    return {'draw_id': n, 'numbers': list(nums)}
def ids(kq): return [x['draw_id'] for x in kq]

print("=== 1. chon_ky_lien_tiep: khong nhay qua ky lo (loi #199957) ===")
co = {199956: d(199956), 199958: d(199958), 199959: d(199959)}      # thieu #199957
hoi = []
def lay_khong(i): hoi.append(i); return None
cho = {}
kq = S.chon_ky_lien_tiep(199955, dict(co), lay_khong, now=1000.0, cho=cho)
kiem("chi lay #199956, DUNG o #199957", ids(kq) == [199956], ids(kq))
kiem("da hoi dung ky thieu #199957", hoi == [199957], hoi)
kiem("ghi nho luc dau thay thieu", cho.get(199957) == 1000.0, cho)
kq = S.chon_ky_lien_tiep(199956, dict(co), lay_khong, now=1000.0 + S.GAP_CHO_GIAY - 1, cho=cho)
kiem("chua het GAP_CHO_GIAY -> van cho, khong nhan #199958", kq == [], ids(kq))
kq = S.chon_ky_lien_tiep(199956, dict(co), lambda i: d(i, (4, 5, 6)) if i == 199957 else None, now=1010.0, cho=cho)
kiem("vong sau lay duoc #199957 -> nhan lien tuc #199957-#199959", ids(kq) == [199957, 199958, 199959], ids(kq))
kiem("xoa moc cho cua ky da lay", 199957 not in cho, cho)
cho = {199957: 1000.0}
kq = S.chon_ky_lien_tiep(199956, dict(co), lay_khong, now=1000.0 + S.GAP_CHO_GIAY, cho=cho)
kiem("cho du GAP_CHO_GIAY -> bo qua #199957, nhan #199958-#199959", ids(kq) == [199958, 199959], ids(kq))
kiem("khong ky nao thieu (Vietlott dung ky nay khong co that) -> khong chan mai mai", 199957 not in cho)
kq = S.chon_ky_lien_tiep(199955, dict(co), lambda i: S.LIMIT, now=1.0, cho={})
kiem("lay_ky tra LIMIT (loi mang) -> dung, khong nhay", ids(kq) == [199956], ids(kq))
cho = {199957: 1.0}
kq = S.chon_ky_lien_tiep(199956, {}, lambda i: None, now=1.0 + 99999, cho=cho)
kiem("khong co ky nao sau do -> khong bo qua (chua chung minh ky do khong ton tai)", kq == [] and 199957 in cho, (kq, cho))
n = []
def dem(i): n.append(i); return None
S.chon_ky_lien_tiep(100, {}, dem, now=1.0, cho={})
kiem("poll khong co gi: 1 lan hoi", n == [101], n)
n = []
def lay_het(i): n.append(i); return d(i)
kq = S.chon_ky_lien_tiep(100, {}, lay_het, now=1.0, cho={})
kiem("tran so lan hoi moi vong (HOI_TOI_DA_MOI_VONG)", len(n) == S.HOI_TOI_DA_MOI_VONG and len(kq) == S.HOI_TOI_DA_MOI_VONG, (len(n), len(kq)))

print("=== 2. get_new_since: trang chu co ky nhung THIEU o giua ===")
S._KY_LO.clear()
home = [d(199956), d(199958), d(199959)]
with mock.patch.object(S, 'fetch_homepage', return_value=home), \
     mock.patch.object(S, 'fetch_detail', return_value=None) as fd, \
     mock.patch.object(S, 'fetch_nguon_phu', return_value=[]):
    kq = S.get_new_since(199955, bay_gio_utc=datetime(2026, 12, 8, 16, 0))
kiem("chi tra #199956 (chan tai #199957)", ids(kq) == [199956], ids(kq))
kiem("hoi trang ky #199957", fd.call_args_list[0].args[0] == 199957, fd.call_args_list)
S._KY_LO.clear()

print("=== 3. lop 2: Vietlott song nhung CU -> nguon phu ===")
BAY_GIO = datetime(2026, 12, 8, 8, 36)         # 15:36 VN: ky le ra da co = #199966 (DB dung #199961)
kiem("lich: le ra da co #199966, DB thieu 5 ky", G.ky_nen_co(BAY_GIO) == 199966 and G.so_ky_tre(BAY_GIO, 199961) == 5)
kiem("ngoai gio quay -> khong tinh tre", G.so_ky_tre(datetime(2026, 12, 8, 16, 30), 199961) == 0)
kiem("DB da theo lich -> 0", G.so_ky_tre(BAY_GIO, 199966) == 0 and G.so_ky_tre(BAY_GIO, 199970) == 0)
phu = [d(n, (n % 6 + 1, 2, 3)) for n in range(199960, 199967)]
cu = [d(199961)]                                  # trang chu van chi toi #199961
S._KY_LO.clear(); S._NGUON_PHU['luc'] = 0.0; S._TU_NGUON_PHU.clear()
with mock.patch.object(S, 'fetch_homepage', return_value=cu), \
     mock.patch.object(S, 'fetch_detail', return_value=None), \
     mock.patch.object(S, 'fetch_nguon_phu', return_value=phu) as fp:
    kq = S.get_new_since(199961, bay_gio_utc=BAY_GIO)
kiem("trang chu cu -> hoi nguon phu, nhan #199962-#199966", ids(kq) == [199962, 199963, 199964, 199965, 199966] and fp.call_count == 1, (ids(kq), fp.call_count))
kiem("danh dau nguon phu", all(x.get('nguon_du_lieu') == 'phu' for x in kq))
kiem("nho de doi chieu khi Vietlott song lai", sorted(S._TU_NGUON_PHU) == [199962, 199963, 199964, 199965, 199966], S._TU_NGUON_PHU)
S._NGUON_PHU['luc'] = 0.0
with mock.patch.object(S, 'fetch_homepage', return_value=cu), \
     mock.patch.object(S, 'fetch_detail', return_value=None), \
     mock.patch.object(S, 'fetch_nguon_phu', return_value=phu) as fp:
    kq = S.get_new_since(199966, bay_gio_utc=BAY_GIO)
kiem("DB da theo lich -> KHONG hoi nguon phu", kq == [] and fp.call_count == 0, fp.call_count)
S._NGUON_PHU['luc'] = 0.0
phu_lo = [d(199962), d(199964), d(199965)]
with mock.patch.object(S, 'fetch_homepage', return_value=cu), \
     mock.patch.object(S, 'fetch_detail', return_value=None), \
     mock.patch.object(S, 'fetch_nguon_phu', return_value=phu_lo):
    kq = S.get_new_since(199961, bay_gio_utc=BAY_GIO)
kiem("nguon phu cung khong nhay qua ky thieu (#199963)", ids(kq) == [199962], ids(kq))
S._KY_LO.clear()

print("=== 4. doi chieu nguon phu khi Vietlott song lai ===")
class Cur:
    def __init__(s): s.sql = []
    def execute(s, q, p=None): s.sql.append((q, p))
class Conn:
    def __init__(s): s.c = Cur(); s.commits = 0
    def cursor(s): return s.c
    def commit(s): s.commits += 1
    def rollback(s): pass
S._TU_NGUON_PHU.clear(); S._TU_NGUON_PHU.update({199962: [1, 2, 3], 199963: [4, 5, 6], 199990: [1, 1, 1]})
S._HOME_GAN_NHAT.update(luc=time.time(), ky={199962: [1, 2, 3], 199963: [4, 5, 5]})
cn = Conn(); tg = []
with mock.patch.object(S, '_tg_html', side_effect=lambda t: tg.append(t) or True):
    sai = S.doi_chieu_nguon_phu(cn)
kiem("phat hien #199963 khac so", sai == [(199963, [4, 5, 6], [4, 5, 5])], sai)
kiem("sua DB theo Vietlott (so, nhom, tong)", len(cn.c.sql) == 1 and cn.c.sql[0][1] == ('[4, 5, 5]', 'LON', 14, 199963), cn.c.sql)
kiem("bao Telegram", len(tg) == 1 and '199963' in tg[0], tg)
kiem("ky khop thi bo khoi danh sach cho doi chieu, ky chua co tren trang chu van giu", sorted(S._TU_NGUON_PHU) == [199990], S._TU_NGUON_PHU)
S._HOME_GAN_NHAT.update(luc=time.time() - 9999)
S._TU_NGUON_PHU[1] = [1, 1, 1]
kiem("trang chu da cu (>2 phut) -> khong doi chieu", S.doi_chieu_nguon_phu(Conn()) == [])
S._TU_NGUON_PHU.clear()

print("=== 5. lop 5: va_lo_hong bu tu nguon phu khi Vietlott chan ===")
class Cur2:
    def execute(s, sql, params=None): pass
    def fetchone(s): return (100,)
    def fetchall(s): return [(x,) for x in range(-200, 101) if x not in (95, 96)]
class Conn2:
    def cursor(s): return Cur2()
    def rollback(s): pass
S._VIETLOTT_NGHI[0] = 0.0
ins = []
with mock.patch.object(S, 'fetch_detail', return_value=S.LIMIT), \
     mock.patch.object(S, 'fetch_nguon_phu', return_value=[d(95), d(96)]) as fp, \
     mock.patch.object(S, 'gio_noi_suy', return_value=None), \
     mock.patch.object(S, 'insert_draw', side_effect=lambda c, x: ins.append(x['draw_id']) or True), \
     mock.patch('time.sleep'):
    kq = S.va_lo_hong_tu_vietlott(Conn2(), set())
kiem("Vietlott LIMIT -> bu 2 ky tu nguon phu", [x[0] for x in kq] == [95, 96] and ins == [95, 96], (kq, ins))
kiem("nguon phu chi hoi 1 lan", fp.call_count == 1, fp.call_count)
kiem("nho de doi chieu", sorted(S._TU_NGUON_PHU) == [95, 96], S._TU_NGUON_PHU)
S._TU_NGUON_PHU.clear()
S._VIETLOTT_NGHI[0] = time.time() + 600
with mock.patch.object(S, 'fetch_detail') as fd, \
     mock.patch.object(S, 'fetch_nguon_phu', return_value=[d(95)]), \
     mock.patch.object(S, 'gio_noi_suy', return_value=None), \
     mock.patch.object(S, 'insert_draw', return_value=True), mock.patch('time.sleep'):
    kq = S.va_lo_hong_tu_vietlott(Conn2(), set())
kiem("dang nghi 429: khong hoi Vietlott, van bu duoc ky co o nguon phu (#95), dung o #96", fd.call_count == 0 and [x[0] for x in kq] == [95], (fd.call_count, kq))
S._VIETLOTT_NGHI[0] = 0.0
S._TU_NGUON_PHU.clear()
with mock.patch.object(S, 'fetch_detail', return_value=None), \
     mock.patch.object(S, 'insert_draw', return_value=False) as ins2, mock.patch('time.sleep'):
    khong = set(); S.va_lo_hong_tu_vietlott(Conn2(), khong)
kiem("Vietlott noi khong co -> van blacklist nhu cu (P271)", khong == {95, 96}, khong)
tg = []
with mock.patch.object(S, '_tg_send', side_effect=lambda t: tg.append(t) or True):
    S.bao_da_bu([(95, [1, 2, 3], 6), (97, [6, 6, 6], 18)], nguon='file GitHub')
kiem("tin gom: khoang ky + nguon + trip", '#95 đến #97' in tg[0] and 'file GitHub' in tg[0] and 'TRIP' in tg[0], tg)

print("=== 6. nhip tim + cho gac khong co ky ===")
f = os.path.join(tempfile.mkdtemp(), 'nhip.json')
S._NHIP_KY[0] = 12345.0
S.ghi_nhip(199961, file=f)
v = S.doc_nhip(f)
kiem("ghi nhip: pid, luc, ky_cuoi, ky_moi_luc", v and v['pid'] == os.getpid() and v['ky_cuoi'] == 199961 and v['ky_moi_luc'] == 12345.0 and abs(v['luc'] - time.time()) < 5, v)
kiem("doc nhip file khong co -> None", S.doc_nhip(f + '.khong') is None)
class Thoat(Exception): pass
def chay(env, ky_cu_giay, bay_gio):
    S._NHIP[0] = time.time()
    S._NHIP_KY[0] = bay_gio.timestamp() - ky_cu_giay
    with mock.patch.dict(os.environ, env, clear=False), \
         mock.patch.object(S.time, 'sleep', side_effect=[None, Thoat()]), \
         mock.patch.object(S, 'datetime') as dt, \
         mock.patch.object(S.os, '_exit', side_effect=SystemExit) as ex:
        dt.now.return_value = bay_gio
        dt.fromtimestamp = datetime.fromtimestamp
        try:
            S._canh_gac(); kq = 'chay tiep'
        except SystemExit:
            kq = 'thoat'
        except Thoat:
            kq = 'chay tiep'
    return kq, ex
from datetime import timezone
TRONG = datetime(2026, 12, 8, 8, 36, tzinfo=timezone.utc)    # 15:36 VN
NGOAI = datetime(2026, 12, 8, 16, 30, tzinfo=timezone.utc)   # 23:30 VN
kq, _ = chay({'BINGO_WATCHDOG': '1'}, 40 * 60, TRONG)
kiem("co bat, 40 phut khong ky trong gio quay -> thoat (start_watcher.bat chay lai)", kq == 'thoat', kq)
kq, _ = chay({'BINGO_WATCHDOG': '1'}, 10 * 60, TRONG)
kiem("10 phut khong ky -> chua thoat", kq == 'chay tiep', kq)
kq, _ = chay({'BINGO_WATCHDOG': '1'}, 40 * 60, NGOAI)
kiem("ngoai gio quay -> khong thoat", kq == 'chay tiep', kq)
kq, _ = chay({'BINGO_WATCHDOG': '0'}, 40 * 60, TRONG)
kiem("chay tay (khong co bat) -> khong tu tat", kq == 'chay tiep', kq)
print(f"\nDAT: {DAT}   HONG: {HONG}")
sys.exit(1 if HONG else 0)
