"""P308: giam_sat_watcher — quyet dinh bat lai watcher tu file nhip tim."""
import os, sys, json, tempfile, time
from datetime import datetime, timezone
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import giam_sat_watcher as G
DAT = HONG = 0
def kiem(t, ok, ct=''):
    global DAT, HONG
    if ok: DAT += 1
    else: HONG += 1
    print(f"  {'DAT ' if ok else 'HONG'} {t}" + ('' if ok else f" -> {ct}"))
NOW = datetime(2026, 12, 8, 8, 36, tzinfo=timezone.utc).timestamp()      # 15:36 VN (trong gio quay)
def nhip(tuoi=5, ky_cu_phut=3): return {'pid': 4242, 'luc': NOW - tuoi, 'ky_cuoi': 199961, 'ky_moi_luc': NOW - ky_cu_phut * 60}

print("=== 1. quyet_dinh ===")
kiem("nhip moi, co ky gan day -> khong lam gi", G.quyet_dinh(nhip(), NOW, False, 0, 3)[0] == 'khong')
kiem("nhip cu 11 phut -> bat lai", G.quyet_dinh(nhip(660), NOW, False, 0, 3)[0] == 'bat_lai')
kiem("nhip cu 9 phut -> chua", G.quyet_dinh(nhip(540), NOW, False, 0, 3)[0] == 'khong')
kiem("khong co file nhip -> bat lai", G.quyet_dinh(None, NOW, False, 0, None)[0] == 'bat_lai')
kiem("nhip tot nhung 31 phut khong co ky trong gio quay -> bat lai", G.quyet_dinh(nhip(5), NOW, False, 0, 31)[0] == 'bat_lai')
kiem("29 phut khong ky -> chua", G.quyet_dinh(nhip(5), NOW, False, 0, 29)[0] == 'khong')
kiem("nguoi dung tat co chu dich -> KHONG dong vao", G.quyet_dinh(nhip(9999), NOW, True, 0, 99)[0] == 'khong')
kiem("vua bat lai 3 phut truoc -> cho", G.quyet_dinh(nhip(9999), NOW, False, NOW - 180, 99)[0] == 'khong')
kiem("bat lai 11 phut truoc, nhip van cu -> bat lai tiep", G.quyet_dinh(nhip(9999), NOW, False, NOW - 660, 99)[0] == 'bat_lai')
kiem("khong co ky: nghi lau hon (20 phut truoc chua du 30)", G.quyet_dinh(nhip(5), NOW, False, NOW - 1200, 40)[0] == 'khong')
kiem("khong co ky: 31 phut truoc -> bat lai", G.quyet_dinh(nhip(5), NOW, False, NOW - 1900, 40)[0] == 'bat_lai')

kiem("da bat lai 3 lan lien tiep ma van hong -> nghi lau (6x)", G.quyet_dinh(nhip(9999), NOW, False, NOW - 3000, 99, so_lan=3)[0] == 'khong'
     and G.quyet_dinh(nhip(9999), NOW, False, NOW - 4000, 99, so_lan=3)[0] == 'bat_lai')

print("=== 2. chay() end-to-end voi file gia ===")
tmp = tempfile.mkdtemp()
G.NHIP_FILE = os.path.join(tmp, 'nhip.json'); G.TRANG_THAI_FILE = os.path.join(tmp, 'tt.json'); G.CO_TAT_FILE = os.path.join(tmp, 'tat.flag')
nhat = []
def tat(n): nhat.append(('tat', n and n.get('pid')))
def bat(): nhat.append(('bat',))
tgs = []
def chay(song, bay_gio=NOW):
    del nhat[:]; del tgs[:]
    return G.chay(bay_gio, tat=tat, bat=bat, con_song=lambda: song, tg=lambda t: tgs.append(t) or True)
json.dump(nhip(900), open(G.NHIP_FILE, 'w'))
kiem("nhip cu + vong lap con song: tat dung PID, KHONG mo them cua so", chay(True) == 'bat_lai' and nhat == [('tat', 4242)], nhat)
kiem("gui Telegram co ly do", len(tgs) == 1 and 'nhịp tim cũ' not in tgs[0] and 'nhip tim cu' in tgs[0], tgs)
kiem("ghi trang thai bat lai", json.load(open(G.TRANG_THAI_FILE))['bat_lai_luc'] == NOW)
kiem("chay lai ngay sau do -> cho, khong bat lai nua", chay(True, NOW + 60) == 'khong' and not nhat and not tgs, (nhat, tgs))
os.remove(G.TRANG_THAI_FILE)
kiem("vong lap chet: tat PID roi mo lai start_watcher.bat", chay(False) == 'bat_lai' and nhat == [('tat', 4242), ('bat',)], nhat)
os.remove(G.TRANG_THAI_FILE)
open(G.CO_TAT_FILE, 'w').close()
kiem("co watcher_tat.flag -> khong lam gi", chay(False) == 'khong' and not nhat and not tgs)
os.remove(G.CO_TAT_FILE)
json.dump(nhip(5, ky_cu_phut=45), open(G.NHIP_FILE, 'w'))
kiem("nhip tot, 45 phut khong ky -> bat lai", chay(True) == 'bat_lai' and 'khong co ky moi' in tgs[0], tgs)
os.remove(G.TRANG_THAI_FILE)
sang = datetime(2026, 12, 7, 23, 30, tzinfo=timezone.utc).timestamp()          # 06:30 VN, ky cuoi la toi qua
json.dump({'pid': 1, 'luc': sang - 5, 'ky_cuoi': 1, 'ky_moi_luc': sang - 9 * 3600}, open(G.NHIP_FILE, 'w'))
kiem("06:30 sang: ky cuoi la toi qua khong bi tinh la 'khong co ky 9 tieng' (chi dem tu 06:06)", chay(True, sang) == 'khong', nhat)
json.dump({'bat_lai_luc': NOW - 100, 'so_lan': 2}, open(G.TRANG_THAI_FILE, 'w'))
json.dump(nhip(5), open(G.NHIP_FILE, 'w'))
chay(True)
kiem("watcher khoe lai -> dat so_lan ve 0", json.load(open(G.TRANG_THAI_FILE))['so_lan'] == 0)
print("=== 3. .env + telegram ===")
envf = os.path.join(tmp, '.env'); open(envf, 'w', encoding='utf-8-sig').write('# c\nTELEGRAM_BOT_TOKEN="abc"\nTELEGRAM_CHAT_ID=123\n')
e = G.doc_env(envf)
kiem("doc .env (BOM, ngoac kep, comment)", e == {'TELEGRAM_BOT_TOKEN': 'abc', 'TELEGRAM_CHAT_ID': '123'}, e)
kiem("thieu token -> False, khong nem loi", G.gui_telegram('x', env={}) is False or os.environ.get('TELEGRAM_BOT_TOKEN'))
print(f"\nDAT: {DAT}   HONG: {HONG}")
sys.exit(1 if HONG else 0)
