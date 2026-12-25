"""P308: Vietlott doi giao dien 25/12/2026 — trang ket qua moi + DrawPopup + canh bao khi parser rong.

HTML mau dung dung cau truc quan sat duoc tren vietlott.vn ngay 25/12/2026 (hang <tr> cua trang
ket-qua.html, noi dung o chi tiet DrawPopup). Khong goi mang."""
import os, sys
from unittest import mock
os.environ.setdefault('DATABASE_URL', '')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sync_to_supabase as S
DAT = HONG = 0
def kiem(t, ok, ct=''):
    global DAT, HONG
    if ok: DAT += 1
    else: HONG += 1
    print(f"  {'DAT ' if ok else 'HONG'} {t}" + ('' if ok else f" -> {ct}"))
class R:
    def __init__(s, code, text=''): s.status_code = code; s.text = text


def hang(ma, so, ngay='Thứ 6<br>Ngày 25.12.2026<i aria-hidden="true"></i>11h:11', tong=None, kieu='LỚN', trung=''):
    """Mot <tr> cua trang ket qua (giong het HTML quan sat duoc)."""
    qua = ''.join(f'<span class="bgs-ball bgs-ball--xs">{n}</span>' for n in so)
    t = sum(so) if tong is None else tong
    sum_html = (f'<p class="bg-kqp__sum"><span>{kieu}</span><span>TỔNG {t}</span>{trung}</p>' if so else '')
    return (f'<tr data-bg-draw-url="/vi/Bingo18/DrawPopup?drawCode={ma}"> <th scope="row">#{ma}</th> '
            f'<td>{ngay}</td> <td><div class="bg-kqp__balls" aria-label="Kỳ #{ma}">{qua}</div> {sum_html}</td> '
            f'<td><button class="mg-kq__more" type="button" data-bg-draw-url="/vi/Bingo18/DrawPopup?drawCode={ma}">'
            f'<img alt="" src="x.svg"></button></td> </tr>')


def trang(*hangs):
    return '<html><body><main><table><tbody>' + ''.join(hangs) + '</tbody></table></main></body></html>'


print("=== 1. trang ket qua moi ===")
html = trang(
    hang('0202628', []),                                                    # ky dang quay
    hang('0202627', [2, 5, 5], trung='<span>TRÙNG 2 SỐ 5</span>'),
    hang('0202626', [1, 4, 5], ngay='Thứ 6<br>Ngày 25.12.2026<i></i>11h:05', kieu='HÒA'),
    hang('0202625', [1, 6, 7]),                                             # so ngoai 1-6
    hang('0202624', [3, 5, 5], tong=14),                                    # tong ghi sai
)
kq = S._parse_ket_qua(html)
kiem("chi lay 2 ky hop le, moi nhat truoc", [r['draw_id'] for r in kq] == [202627, 202626], kq)
kiem("so, tong, size", kq[0]['numbers'] == [2, 5, 5] and kq[0]['total'] == 12 and kq[0]['size'] == 'LỚN', kq[0])
kiem("HOA", kq[1]['numbers'] == [1, 4, 5] and kq[1]['total'] == 10 and kq[1]['size'] == 'HÒA', kq[1])
kiem("gio VN 11:11 -> 04:11 UTC", kq[0]['draw_date'] == '2026-12-25 04:11:00', kq[0]['draw_date'])
kiem("gio VN 11:05 -> 04:05 UTC", kq[1]['draw_date'] == '2026-12-25 04:05:00', kq[1]['draw_date'])
kq = S._parse_ket_qua(trang(hang('0201304', [1, 2, 4], ngay='Thứ 5<br>Ngày 17.12.2026<i></i>06h:05', kieu='NHỎ')))
kiem("06:05 VN sang ngay truoc theo UTC", kq[0]['draw_date'] == '2026-12-16 23:05:00', kq)
kiem("ngay/gio dinh lien nhau (textContent) van doc duoc",
     S._parse_ket_qua(trang(hang('0202627', [2, 5, 5], ngay='Thứ 6Ngày 25.12.202611h:11')))[0]['draw_date'] == '2026-12-25 04:11:00')
kiem("HTML rac -> []", S._parse_ket_qua('<html><body>doi giao dien</body></html>') == [])
kiem("_parse_bingo18 dung parser moi", [r['draw_id'] for r in S._parse_bingo18(html)] == [202627, 202626])

print("=== 2. giao dien cu van con la du phong ===")
cu = ('<html><table><tr><td>24/12/2026</td><td><a href="x?id=0199999">#199999</a></td>'
      '<td><div class="CssDivBingo"><span class="bong_tron_bingo">3</span><span class="bong_tron_bingo">4</span>'
      '<span class="bong_tron_bingo">5</span></div></td></tr></table></html>')
kq = S._parse_bingo18(cu)
kiem("khong co hang moi -> doc kieu cu", len(kq) == 1 and kq[0]['draw_id'] == 199999 and kq[0]['numbers'] == [3, 4, 5], kq)

print("=== 3. o chi tiet DrawPopup ===")
def popup(ma, so_html, tong, ngay='Thứ 6, ngày 25/12/2026', gio='11h11', kieu='LỚN'):
    return (f'<div class="bg-pop"><h3>KỲ QUAY: #{ma}</h3><p>{ngay}{gio}</p>'
            f'<div class="balls">{so_html}</div><p><span>{kieu}</span><span>TỔNG {tong}</span><span>TRÙNG 2 SỐ 5</span></p>'
            f'<table><tr><th>Cửa đặt</th><th>Số lượng</th></tr><tr><td>Tổng 12</td><td>169</td></tr></table></div>')
tach = ''.join(f'<span>{n}</span>' for n in (2, 5, 5))
d = S._parse_chi_tiet(popup('0202627', tach, 12), 202627)
kiem("3 qua bong tach roi", d and d['draw_id'] == 202627 and d['numbers'] == [2, 5, 5] and d['total'] == 12, d)
kiem("gio quay that -> UTC", d and d['draw_date'] == '2026-12-25 04:11:00', d)
d = S._parse_chi_tiet(popup('0202627', '255', 12), 202627)
kiem("3 so dinh lien nhau '255'", d and d['numbers'] == [2, 5, 5], d)
d = S._parse_chi_tiet(popup('0201304', '124', 7, ngay='Thứ 5, ngày 17/12/2026', gio='06h05', kieu='NHỎ'), 201304)
kiem("ky cu #201304 (ky thieu tu 17/12)", d and d['numbers'] == [1, 2, 4] and d['draw_date'] == '2026-12-16 23:05:00', d)
kiem("so ky khac so da hoi -> None", S._parse_chi_tiet(popup('0202627', tach, 12), 202628) is None)
kiem("tong sai -> None", S._parse_chi_tiet(popup('0202627', tach, 13), 202627) is None)
kiem("so ngoai 1-6 -> None", S._parse_chi_tiet(popup('0202627', '257', 14), 202627) is None)
kiem("thieu 1 so -> None", S._parse_chi_tiet(popup('0202627', '25', 7), 202627) is None)
kiem("trang rong / 'Dang cap nhat' -> None", S._parse_chi_tiet('<html><body>Đang cập nhật</body></html>', 202627) is None)

print("=== 4. fetch_detail goi DrawPopup, khong con duong dan cu ===")
with mock.patch.object(S, '_session') as ss:
    ss.get.return_value = R(200, popup('0202576', tach, 12))
    kq = S.fetch_detail(202576, tries=1)
url = ss.get.call_args[0][0]
kiem("URL DrawPopup?drawCode=0202576", url == 'https://vietlott.vn/vi/Bingo18/DrawPopup?drawCode=0202576', url)
kiem("tra ve ky", kq and kq['draw_id'] == 202576, kq)
with mock.patch.object(S, '_session') as ss:
    ss.get.return_value = R(404)
    kiem("404 -> None", S.fetch_detail(202576, tries=1) is None)
with mock.patch.object(S, '_session') as ss:
    ss.get.return_value = R(200, '<html>chua co</html>')
    kiem("200 nhung khong doc duoc -> None", S.fetch_detail(202576, tries=1) is None)
src = open('sync_to_supabase.py', encoding='utf-8').read()
kiem("khong con dong ma nao dung duong dan cu view-detail-bingo18-result",
     not [l for l in src.splitlines() if 'view-detail-bingo18-result' in l and not l.lstrip().startswith('#')])
kiem("DETAIL_URL / KET_QUA_URL la trang moi", S.DETAIL_URL.endswith('/vi/Bingo18/DrawPopup') and S.KET_QUA_URL.endswith('/vi/san-pham/bingo-18/ket-qua.html'))

print("=== 5. fetch_homepage / trang tiep theo ===")
S._VL_RONG.update(tu=0.0, da_bao=False)
with mock.patch.object(S, '_session') as ss:
    ss.get.return_value = R(200, html)
    kq1 = S.fetch_homepage()
    p1 = ss.get.call_args
    S.fetch_ket_qua_trang(3)
    p3 = ss.get.call_args
kiem("trang 1 doc duoc 2 ky, khong tham so page", len(kq1) == 2 and p1[0][0] == S.KET_QUA_URL and not p1[1].get('params'), p1)
kiem("trang 3 -> ?page=3", p3[1].get('params') == {'page': 3}, p3)

print("=== 6. bat kip nhieu trang ===")
def ky(i): return {'draw_id': i, 'numbers': [1, 2, 3]}
def trang_n(n):  # trang n co 10 ky: trang 1 = 202618..202627, trang 2 = 202608..202617...
    hi = 202627 - 10 * (n - 1)
    return [ky(i) for i in range(hi, hi - 10, -1)]
with mock.patch.object(S, 'fetch_homepage', return_value=trang_n(1)), \
     mock.patch.object(S, 'fetch_ket_qua_trang', side_effect=lambda n: trang_n(n)) as ft, \
     mock.patch.object(S.time, 'sleep'):
    kq = S.get_new_since(202575)
ids = [r['draw_id'] for r in kq]
kiem("lay du 52 ky #202576-#202627 qua 6 trang", ids == list(range(202576, 202628)), (len(ids), ids[:2], ids[-2:]))
kiem("dung o trang 6 (khi da cham last_id+1)", ft.call_count == 5, ft.call_count)
with mock.patch.object(S, 'fetch_homepage', return_value=trang_n(1)), \
     mock.patch.object(S, 'fetch_ket_qua_trang', side_effect=lambda n: trang_n(n)) as ft, \
     mock.patch.object(S.time, 'sleep'):
    kq = S.get_new_since(202000)
kiem("tran MAX_TRANG_BAT_KIP trang", ft.call_count == S.MAX_TRANG_BAT_KIP - 1 and len(kq) == 10 * S.MAX_TRANG_BAT_KIP, (ft.call_count, len(kq)))
with mock.patch.object(S, 'fetch_homepage', return_value=trang_n(1)), \
     mock.patch.object(S, 'fetch_ket_qua_trang', return_value=[]) as ft, \
     mock.patch.object(S.time, 'sleep'):
    kq = S.get_new_since(202575)
kiem("trang 2 loi/429 -> van giu 10 ky da co, dung ngay", len(kq) == 10 and ft.call_count == 1, (len(kq), ft.call_count))
with mock.patch.object(S, 'fetch_homepage', return_value=trang_n(1)), \
     mock.patch.object(S, 'fetch_ket_qua_trang') as ft:
    kq = S.get_new_since(202626)
kiem("chi thieu 1 ky (khong co lo) -> khong doc them trang", len(kq) == 1 and ft.call_count == 0, (len(kq), ft.call_count))

print("=== 7. canh bao khi parser rong lien tuc ===")
S._VL_RONG.update(tu=0.0, da_bao=False)
t0 = 1_000_000.0
with mock.patch.object(S, '_tg_send', return_value=True) as tg, mock.patch.object(S.time, 'time') as tm:
    tm.return_value = t0;                      S._theo_doi_rong(False, 128124)
    tm.return_value = t0 + 600;                S._theo_doi_rong(False, 128124)
    kiem("rong 10 phut -> chua bao", tg.call_count == 0, tg.call_count)
    tm.return_value = t0 + S.CANH_BAO_RONG_GIAY + 1; S._theo_doi_rong(False, 128124)
    kiem("rong >15 phut -> bao 1 lan", tg.call_count == 1 and 'KHÔNG ĐỌC ĐƯỢC' in tg.call_args[0][0] and '128124' in tg.call_args[0][0], tg.call_args)
    tm.return_value = t0 + 2000;               S._theo_doi_rong(False, 128124)
    kiem("khong bao lap", tg.call_count == 1, tg.call_count)
    S._theo_doi_rong(True)
    kiem("doc lai duoc -> bao hoi phuc 1 lan", tg.call_count == 2 and '✅' in tg.call_args[0][0], tg.call_args)
    S._theo_doi_rong(True)
    kiem("doc binh thuong khong bao them", tg.call_count == 2, tg.call_count)
    tm.return_value = t0 + 3000;               S._theo_doi_rong(False, 1)
    tm.return_value = t0 + 3300;               S._theo_doi_rong(True)
    kiem("rong ngan roi hoi phuc -> khong bao", tg.call_count == 2, tg.call_count)
S._VL_RONG.update(tu=0.0, da_bao=False)
with mock.patch.object(S, '_session') as ss, mock.patch.object(S, '_tg_send', return_value=True) as tg, \
     mock.patch.object(S.time, 'time') as tm:
    ss.get.return_value = R(200, '<html>doi giao dien</html>')
    tm.return_value = 1e6;        S.fetch_homepage()
    tm.return_value = 1e6 + 1000; S.fetch_homepage()
kiem("fetch_homepage rong 2 lan cach 1000s -> da gui canh bao", tg.call_count == 1, tg.call_count)
S._VL_RONG.update(tu=0.0, da_bao=False)
with mock.patch.object(S, '_session') as ss, mock.patch.object(S, '_tg_send', return_value=True) as tg, \
     mock.patch.object(S.time, 'time', return_value=1e6 + 5000):
    S._VL_RONG.update(tu=1e6, da_bao=False)
    ss.get.return_value = R(200, '<html>doi giao dien</html>')
    S.fetch_ket_qua_trang(2)
kiem("trang >=2 rong khong tinh vao canh bao", tg.call_count == 0 and S._VL_RONG['da_bao'] is False, tg.call_count)

print(f"\nDAT: {DAT}   HONG: {HONG}")
sys.exit(1 if HONG else 0)
