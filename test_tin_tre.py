"""P307: tin Telegram ghi độ trễ + nhãn nguồn phụ; cảnh báo khi quá lâu không có kỳ mới."""
import os, sys
from datetime import datetime, timedelta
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

# Kỳ #193354 là kỳ đầu ngày 28/10/2026: 06:06 VN = 23:06 UTC hôm trước.
DN = 193354 + 10                     # vị trí 10 -> 06:06 + 60' = 07:06 VN = 00:06 UTC 28/10
QUAY_UTC = datetime(2026, 10, 28, 0, 6)

print("=== 1. tre_tin ===")
kiem("đúng giờ quay -> 07:06, trễ 0", G.tre_tin(DN, QUAY_UTC) == ('07:06', 0), G.tre_tin(DN, QUAY_UTC))
kiem("trễ 13 phút", G.tre_tin(DN, QUAY_UTC + timedelta(minutes=13)) == ('07:06', 13))
kiem("sớm 1 phút (lịch lệch nhẹ) -> trễ 0", G.tre_tin(DN, QUAY_UTC - timedelta(minutes=1)) == ('07:06', 0))
kiem("sớm 10 phút (lịch sai) -> None", G.tre_tin(DN, QUAY_UTC - timedelta(minutes=10)) is None)
kiem("kỳ cũ hơn neo -> None", G.tre_tin(100, QUAY_UTC) is None)
kiem("trễ quá 1 ngày -> None", G.tre_tin(DN, QUAY_UTC + timedelta(days=2)) is None)

print("\n=== 2. dòng độ trễ trong tin ===")
dl = {'ky': [], 'du_doan': {}, 'trail': []}
html, _ = S.soan_tin_ky(DN, [1, 2, 3], dl, tre=('07:06', 1))
kiem("trễ nhỏ: dòng ⏱ bình thường", '⏱ Kỳ quay 07:06 · tin gửi sau 1 phút' in html and 'TRỄ' not in html, html)
html, _ = S.soan_tin_ky(DN, [1, 2, 3], dl, tre=('07:06', 13))
kiem("trễ >12 phút: cảnh báo ~2 kỳ", 'TIN TRỄ 13 phút' in html and '~2 kỳ' in html, html)
html, _ = S.soan_tin_ky(DN, [1, 2, 3], dl, tre=('07:06', 0), nguon_phu=True)
kiem("nguồn phụ: có nhãn", 'nguồn phụ' in html, html)
html, _ = S.soan_tin_ky(DN, [1, 2, 3], dl)
kiem("không truyền gì -> tin như cũ", '⏱' not in html and 'nguồn phụ' not in html, html)

print("\n=== 3. gui_tin_ky truyền độ trễ + nguồn phụ ===")
class _Conn:
    def cursor(s): return s
    def execute(s, *a, **k): pass
    def commit(s): pass
    def rollback(s): pass
gui = []
fake_now = QUAY_UTC + timedelta(minutes=14)
class _D(datetime):
    @classmethod
    def now(cls, tz=None): return fake_now.replace(tzinfo=tz)
with mock.patch.object(S, '_tg_html', side_effect=lambda t: gui.append(t) or True), \
     mock.patch.object(S, 'doc_du_lieu_tin_ky', return_value=dl), \
     mock.patch.object(S, '_ghi_nhat_ky_tin'), mock.patch.object(S, 'datetime', _D):
    S.gui_tin_ky(_Conn(), {'draw_id': DN, 'numbers': [1, 2, 3], 'nguon_du_lieu': 'phu'})
kiem("tin có TRỄ 14 phút và nguồn phụ", gui and 'TIN TRỄ 14 phút' in gui[0] and 'nguồn phụ' in gui[0], gui)
gui.clear()
with mock.patch.object(S, '_tg_html', side_effect=lambda t: gui.append(t) or True), \
     mock.patch.object(S, 'doc_du_lieu_tin_ky', side_effect=RuntimeError('db chet')), \
     mock.patch.object(S, '_ghi_nhat_ky_tin'), mock.patch.object(S, 'datetime', _D):
    S.gui_tin_ky(_Conn(), {'draw_id': DN, 'numbers': [1, 2, 3]})
kiem("soạn hỏng -> tin tối thiểu vẫn có độ trễ", gui and 'TIN TRỄ 14 phút' in gui[0], gui)

print("\n=== 4. get_new_since gắn nhãn nguồn phụ ===")
phu = [{'draw_id': DN, 'numbers': [1, 2, 3]}]
with mock.patch.object(S, 'fetch_homepage', return_value=[]), \
     mock.patch.object(S, 'fetch_detail', return_value=None), \
     mock.patch.object(S, 'fetch_nguon_phu', return_value=phu):
    S._NGUON_PHU['luc'] = 0.0
    kq = S.get_new_since(DN - 1)
kiem("kỳ từ nguồn phụ có nguon_du_lieu='phu'", kq and kq[0].get('nguon_du_lieu') == 'phu', kq)
with mock.patch.object(S, 'fetch_homepage', return_value=[{'draw_id': DN, 'numbers': [1, 2, 3]}]):
    kq = S.get_new_since(DN - 1)
kiem("kỳ từ Vietlott không có nhãn", kq and 'nguon_du_lieu' not in kq[0], kq)

print("\n=== 5. phut_khong_co_ky: chỉ đếm trong giờ quay ===")
vn = lambda h, m: datetime(2026, 10, 28, h, m) - timedelta(hours=7)      # giờ VN -> UTC naive
kiem("giữa ngày: 12 phút", G.phut_khong_co_ky(vn(10, 12), vn(10, 0)) == 12)
kiem("tối qua có kỳ, 06:10 sáng chỉ đếm từ 06:06 -> 4", G.phut_khong_co_ky(vn(6, 10), vn(21, 54) - timedelta(days=1)) == 4)
kiem("trước 06:06 -> 0", G.phut_khong_co_ky(vn(5, 30), vn(21, 54) - timedelta(days=1)) == 0)
kiem("sau 22:00 -> 0", G.phut_khong_co_ky(vn(22, 30), vn(21, 54)) == 0)

print("\n=== 6. canh_bao_ket_ky ===")
gui = []
bi_chan = lambda n, tu: mock.patch.dict(S._VL_LOI, {'lien_tiep': n, 'tu': tu})
with mock.patch.object(S, '_tg_html', side_effect=lambda t: gui.append(t) or True):
    ket = S.tao_trang_thai_ket(vn(10, 0)); ket['last_id'] = 777
    with bi_chan(0, 0.0):
        kiem("9 phút -> chưa báo", not S.canh_bao_ket_ky(ket, vn(10, 9)) and not gui)
        kiem("10 phút -> báo, vietlott vẫn trả lời", S.canh_bao_ket_ky(ket, vn(10, 10)) and '#777' in gui[0]
             and 'vẫn trả lời' in gui[0], gui)
        kiem("không báo lặp trong 30 phút", not S.canh_bao_ket_ky(ket, vn(10, 30)) and len(gui) == 1)
        kiem("sau 30 phút kể từ lần báo -> nhắc lại", S.canh_bao_ket_ky(ket, vn(10, 41)) and len(gui) == 2)
    ket = S.tao_trang_thai_ket(vn(11, 0)); gui.clear()
    with bi_chan(5, datetime(2026, 10, 28, 4, 0).replace(tzinfo=__import__('datetime').timezone.utc).timestamp()):
        S.canh_bao_ket_ky(ket, vn(11, 12))
    kiem("Vietlott lỗi mạng -> nói rõ + gợi ý proxy", gui and 'không trả lời 5 lần' in gui[0]
         and 'từ 11:00' in gui[0] and 'VIETLOTT_PROXY' in gui[0], gui)
    gui.clear()
    S.ghi_nhan_co_ky(ket, 888, vn(11, 20))
    kiem("có kỳ mới sau khi báo -> tin hết kẹt, đặt lại", gui and '#888' in gui[0] and '20 phút' in gui[0]
         and not ket['da_bao'] and ket['co_ky_luc'] == vn(11, 20), gui)
    gui.clear()
    S.ghi_nhan_co_ky(ket, 889, vn(11, 26))
    kiem("chưa báo kẹt thì có kỳ mới KHÔNG gửi gì", not gui)
    ket = S.tao_trang_thai_ket(vn(23, 0) - timedelta(hours=2))
    kiem("ngoài giờ quay không báo", not S.canh_bao_ket_ky(ket, vn(22, 50)))
with mock.patch.object(S, '_tg_html', return_value=False):
    ket = S.tao_trang_thai_ket(vn(10, 0))
    kiem("Telegram hỏng -> không đánh dấu đã báo (vòng sau thử lại)",
         not S.canh_bao_ket_ky(ket, vn(10, 15)) and not ket['da_bao'] and ket['bao_luc'] is None)

print(f"\nDAT: {DAT}   HONG: {HONG}")
sys.exit(1 if HONG else 0)
