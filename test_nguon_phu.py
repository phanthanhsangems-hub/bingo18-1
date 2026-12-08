"""P306: nguon phu Minh Ngoc khi Vietlott khong tra loi + VIETLOTT_PROXY."""
import os, sys
from datetime import datetime
from unittest import mock
os.environ.setdefault('DATABASE_URL', '')
os.environ.pop('VIETLOTT_PROXY', None)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sync_to_supabase as S
DAT = HONG = 0
def kiem(t, ok, ct=''):
    global DAT, HONG
    if ok: DAT += 1
    else: HONG += 1
    print(f"  {'DAT ' if ok else 'HONG'} {t}" + ('' if ok else f" -> {ct}"))

def khoi(dn, nums, tong=None, ngay='03/12/2026'):
    tong = sum(nums) if tong is None else tong
    return (f'<article class="vk vk-niemyet vk-nhanh vkt-bingo18"><header class="vk-dai"><div class="vk-ten">'
            f'<h2><a>Xổ số Bingo18</a></h2><p>Mở thưởng thứ năm ngày {ngay}</p></div>'
            f'<a class="vk-kyve"><small>Kỳ vé</small><b>#{dn}</b></a></header>'
            f'<div class="vk-so"><p>3 số trúng thưởng</p><ul class="vk-bong">'
            + ''.join(f'<li>{n}</li>' for n in nums) +
            f'</ul><p class="vk-jp"><span>Tổng 3 số: {tong}, lẻ</span><strong>Hòa</strong></p></div></article>')
DANG_QUAY = ('<article class="vk vk-niemyet vk-nhanh vkt-bingo18"><header class="vk-dai"><div class="vk-ten">'
             '<h2><a>Xổ số Bingo18</a></h2></div><a class="vk-kyve"><small>Kỳ vé</small><b>#199135</b></a></header>'
             '<div class="vk-so"><p>3 số trúng thưởng</p><ul class="vk-bong"><li>1</li><li>8</li><li>2</li></ul></div></article>')
html = '<html><body>' + DANG_QUAY + khoi(199134, [6, 2, 3]) + khoi(199133, [5, 2, 4]) + '</body></html>'

print("=== 1. parse ===")
kq = S.parse_nguon_phu(html)
kiem("bo ky dang quay, lay 2 ky da quay", [r['draw_id'] for r in kq] == [199134, 199133], kq)
kiem("so + tong + ngay", kq[0]['numbers'] == [6, 2, 3] and kq[0]['total'] == 11 and kq[0]['draw_date'] == '2026-12-03', kq[0])
kiem("tong ghi tren trang sai -> bo", S.parse_nguon_phu('<html>' + khoi(1, [1, 2, 3], tong=9) + '</html>') == [])
kiem("so ngoai 1-6 -> bo", S.parse_nguon_phu('<html>' + khoi(1, [1, 2, 7]) + '</html>') == [])
kiem("HTML rac -> []", S.parse_nguon_phu('<html><body>doi giao dien</body></html>') == [])

print("=== 2. fetch_nguon_phu ===")
class R:
    def __init__(s, code, text=''): s.status_code = code; s.text = text
with mock.patch('requests.get', return_value=R(200, html)):
    kiem("200 -> 2 ky", len(S.fetch_nguon_phu()) == 2)
with mock.patch('requests.get', return_value=R(503)):
    kiem("503 -> []", S.fetch_nguon_phu() == [])
import requests
with mock.patch('requests.get', side_effect=requests.exceptions.ReadTimeout('x')):
    kiem("timeout -> [] (khong nem loi)", S.fetch_nguon_phu() == [])

print("=== 3. get_new_since dung nguon phu dung luc ===")
phu = [{'draw_id': 199134, 'numbers': [6, 2, 3]}, {'draw_id': 199135, 'numbers': [1, 4, 4]}, {'draw_id': 199136, 'numbers': [2, 2, 2]}]
NGOAI_GIO = datetime(2026, 12, 8, 16, 0)   # 23:00 VN: game nghi, lich khong doi ky nao (P308)
def chay(home, detail, last=199134, nghi=0.0):
    S._NGUON_PHU['luc'] = nghi
    with mock.patch.object(S, 'fetch_homepage', return_value=home), \
         mock.patch.object(S, 'fetch_detail', return_value=detail), \
         mock.patch.object(S, 'fetch_nguon_phu', return_value=phu) as fp:
        return S.get_new_since(last, bay_gio_utc=NGOAI_GIO), fp
kq, fp = chay([], None)
kiem("Vietlott rong -> lay ky MOI hon last_id tu nguon phu", [r['draw_id'] for r in kq] == [199135, 199136] and fp.call_count == 1, (kq, fp.call_count))
kq, fp = chay([{'draw_id': 199134}], None)
kiem("Vietlott co ky nhung chua co ky moi -> KHONG dung nguon phu", kq == [] and fp.call_count == 0, fp.call_count)
kq, fp = chay([{'draw_id': 199135, 'numbers': [1, 1, 1]}], None)
kiem("Vietlott co ky moi -> dung Vietlott", [r['draw_id'] for r in kq] == [199135] and fp.call_count == 0)
S._NGUON_PHU['luc'] = 0.0
with mock.patch.object(S, 'fetch_homepage', return_value=[]), \
     mock.patch.object(S, 'fetch_detail', side_effect=[{'draw_id': 199135, 'numbers': [1, 2, 3]}, None, None]), \
     mock.patch.object(S, 'fetch_nguon_phu', return_value=phu) as fp:
    kq = S.get_new_since(199134, bay_gio_utc=NGOAI_GIO)
kiem("trang chu loi nhung trang ky do duoc -> dung trang ky, khong nguon phu", len(kq) == 1 and fp.call_count == 0, (kq, fp.call_count))
kq, fp = chay([], None, nghi=S.time.time())
kiem("hoi nguon phu toi da 1 lan/60s", kq == [] and fp.call_count == 0)

print("=== 4. VIETLOTT_PROXY ===")
kiem("khong dat -> khong co proxy rieng", S._tao_phien_vl().proxies == {})
with mock.patch.object(S, 'VIETLOTT_PROXY', 'http://127.0.0.1:3128'):
    ph = S._tao_phien_vl()
kiem("dat -> http + https di qua proxy", ph.proxies.get('https') == 'http://127.0.0.1:3128' and ph.proxies.get('http') == 'http://127.0.0.1:3128', ph.proxies)
kiem("phien moi giu header", ph.headers.get('User-Agent') == S.HEADERS['User-Agent'])
src = open('sync_to_supabase.py', encoding='utf-8').read()
kiem("phien lam moi (P305) cung qua proxy", '_session = _tao_phien_vl()' in src[src.index('def _vl_loi_mang'):src.index('def _vl_ok')])
print(f"\nDAT: {DAT}   HONG: {HONG}")
sys.exit(1 if HONG else 0)
